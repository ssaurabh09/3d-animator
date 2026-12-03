"""Retarget Mixamo FBX clips onto a rig through a frozen bone map and write an action library (spec §7.6).

  blender -b -Y <character>.blend -P retarget.py -- --map maps/mixamo__<rig>.json --clips clips.json \
      --out-library <lib>.blend --report report.json [--sheet-dir dir]

clips.json: [{"action_id", "variant", "fbx" (FBX, glTF or BVH path), optional "source_action", optional "map",
optional "seat" {height, clearance} (lands a sit on a surface of that height)}]. Each clip becomes action BODY-<action_id>__v<variant> with one slot,
keyed on the map's target controls at 24 fps, resampled from the clip's own rate (the FBX importer sets the scene to
the file's fps and keeps its frame numbers, so the source is read at fractional frames). Always
writes --report; problems go in errors[] (per clip) and the rest still runs.
"""

import argparse
import json
import math
import os
import sys
import traceback

import bpy
from mathutils import Matrix, Quaternion, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import assert_version, log, script_args, write_json  # noqa: E402

FPS = 24
LOOP_MAX_DEG = 5.0
MAX_PASSES = 12  # correction passes per frame until controls converge
CONVERGED_DEG = 0.01  # first and last frames this close on every control: the clip loops cleanly


def smooth_action(act, slot, sigma):
    """Gaussian low-pass on every key of the source clip (generated motion carries frame-to-frame jitter). Quaternion
    channels are made sign-continuous first and renormalized after, so the filter never averages q with -q."""
    import numpy as np
    bag = act.layers[0].strips[0].channelbag(slot)
    r = max(1, int(3 * sigma))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()

    def blur(v):
        return np.convolve(np.pad(v, r, mode="edge"), k, mode="valid")

    groups = {}
    for fc in bag.fcurves:
        groups.setdefault(fc.data_path, {})[fc.array_index] = fc
    for path, fcs in groups.items():
        n = len(next(iter(fcs.values())).keyframe_points)
        if any(len(fc.keyframe_points) != n for fc in fcs.values()) or n < 3:
            continue
        vals = {i: np.array([kp.co[1] for kp in fc.keyframe_points]) for i, fc in fcs.items()}
        if path.endswith("rotation_quaternion") and len(vals) == 4:
            q = np.stack([vals[i] for i in range(4)], axis=1)
            for j in range(1, n):
                if np.dot(q[j], q[j - 1]) < 0:
                    q[j] = -q[j]
            q = np.stack([blur(q[:, i]) for i in range(4)], axis=1)
            q /= np.linalg.norm(q, axis=1, keepdims=True)
            vals = {i: q[:, i] for i in range(4)}
        else:
            vals = {i: blur(v) for i, v in vals.items()}
        for i, fc in fcs.items():
            for kp, v in zip(fc.keyframe_points, vals[i]):
                kp.co[1] = float(v)
                kp.handle_left_type = kp.handle_right_type = "AUTO_CLAMPED"
            fc.update()


def import_clip(path, source_action=None, facing=None, smooth=0.0):
    """Import an FBX, glTF or BVH clip file; `source_action` picks one action out of a multi-action file; `facing`
    ({left, right} bone names) turns the source about Z so its left side points to +X, as the characters stand."""
    before = set(bpy.data.objects)
    if path.lower().endswith((".glb", ".gltf")):
        bpy.ops.import_scene.gltf(filepath=path)
    elif path.lower().endswith(".bvh"):  # centimetres; the importer sets the scene to the file's frame rate
        bpy.ops.import_anim.bvh(filepath=path, global_scale=0.01, use_fps_scale=False, update_scene_fps=True,
                                update_scene_duration=False, rotate_mode="QUATERNION")
    else:
        bpy.ops.import_scene.fbx(filepath=path, use_anim=True, use_image_search=False, ignore_leaf_bones=False)
    new = [o for o in bpy.data.objects if o not in before]
    arms = [o for o in new if o.type == "ARMATURE"]
    if len(arms) != 1:
        raise ValueError(f"{os.path.basename(path)}: expected one armature, found {len(arms)}")
    src = arms[0]
    if source_action:
        act = bpy.data.actions.get(source_action)
        if act is None:
            raise ValueError(f"{os.path.basename(path)}: no action {source_action!r}")
        ad = src.animation_data or src.animation_data_create()
        for t in list(ad.nla_tracks):  # importers may stash every action on NLA tracks; play only this one
            ad.nla_tracks.remove(t)
        ad.action = act
        ad.action_slot = act.slots[0]
    act = src.animation_data.action if src.animation_data else None
    if act is None:
        raise ValueError(f"{os.path.basename(path)}: no animation")
    if smooth > 0:
        smooth_action(act, src.animation_data.action_slot, smooth)
    if facing:
        lw = src.matrix_world @ src.data.bones[facing["left"]].head_local
        rw = src.matrix_world @ src.data.bones[facing["right"]].head_local
        side = lw - rw
        src.matrix_world = Matrix.Rotation(-math.atan2(side.y, side.x), 4, "Z") @ src.matrix_world
        bpy.context.view_layer.update()
    first, last = (int(round(v)) for v in act.frame_range)
    scene = bpy.context.scene
    src_fps = scene.render.fps / scene.render.fps_base  # the importer switched the scene to the file's rate
    scene.render.fps, scene.render.fps_base = FPS, 1.0
    return src, new, act, first, last, src_fps


def source_times(first, last, src_fps):
    """Source frame (fractional) for each 24 fps target frame covering the clip's duration."""
    n = int(round((last - first) / src_fps * FPS)) + 1
    return [first + k * src_fps / FPS for k in range(n)]


def goto(t):
    bpy.context.scene.frame_set(int(math.floor(t)), subframe=t - math.floor(t))


def depth(pbone):
    d, p = 0, pbone.parent
    while p:
        d, p = d + 1, p.parent
    return d


def basis_rotation(pb):
    return pb.rotation_quaternion.copy() if pb.rotation_mode == "QUATERNION" else pb.rotation_euler.to_quaternion()


def set_basis_rotation(pb, q):
    q = q.normalized()
    if pb.rotation_mode == "QUATERNION":
        pb.rotation_quaternion = q
    elif pb.rotation_mode == "AXIS_ANGLE":
        axis, angle = q.to_axis_angle()
        pb.rotation_axis_angle = (angle, *axis)
    else:
        pb.rotation_euler = q.to_euler(pb.rotation_mode, pb.rotation_euler)


def rot_world(obj, m):
    return (obj.matrix_world @ m).to_quaternion().normalized()


def source_rests(src, tgt, pairs, rmap):
    """World rest rotation of each source bone. With rmap align_rest (source rest pose differs, e.g. arms down vs a
    T-pose), each is first swung so the bone points along its target's rest direction."""
    out = {}
    for s, t in pairs:
        q = rot_world(src, src.data.bones[s].matrix_local)
        if rmap.get("align_rest"):
            sb, tb = src.data.bones[s], tgt.data.bones[t]
            sd = src.matrix_world.to_3x3() @ (sb.tail_local - sb.head_local)
            td = tgt.matrix_world.to_3x3() @ (tb.tail_local - tb.head_local)
            if sd.length > 1e-6 and td.length > 1e-6:
                q = sd.rotation_difference(td) @ q
        out[s] = q
    return out


def bone_dir(obj, pb):
    return (obj.matrix_world.to_3x3() @ (pb.tail - pb.head)).normalized()


def source_wants(src, pairs, s_rest, t_rest, swing):
    """World rotation each target control should have: the source bone's turn away from its rest, applied to the
    target's rest. Bones in `swing` copy only the change of direction (no twist about the bone): BVH end joints such as
    SprongMotion's ankles carry no reliable roll, and copying it twisted the feet."""
    out = {}
    for s, t in pairs:
        if s in swing:
            sb = src.data.bones[s]
            rest_dir = (src.matrix_world.to_3x3() @ (sb.tail_local - sb.head_local)).normalized()
            out[t] = rest_dir.rotation_difference(bone_dir(src, src.pose.bones[s])) @ t_rest[t]
        else:
            out[t] = rot_world(src, src.pose.bones[s].matrix) @ s_rest[s].inverted() @ t_rest[t]
    return out


def body_capsules(tgt, coll):
    """{bone: radius} for every bone some limb avoids: each radius is the 75th-percentile distance of the vertices weighted
    mostly to that bone from its axis, measured on the rest mesh (so no per-rig numbers are needed)."""
    import numpy as np
    out = {}
    meshes = [o for o in bpy.data.objects if o.type == "MESH"
              and any(m.type == "ARMATURE" and m.object == tgt for m in o.modifiers)]
    for name in sorted({b for limb in coll["limbs"].values() for b in limb["avoid"]}):
        b = tgt.data.bones.get(name)
        if b is None:
            continue
        a = np.array(tgt.matrix_world @ b.head_local)
        d = np.array(tgt.matrix_world @ b.tail_local) - a
        dists = []
        for o in meshes:
            g = o.vertex_groups.get(name)
            if g is None:
                continue
            m = np.array(o.matrix_world)
            for v in o.data.vertices:
                if any(e.group == g.index and e.weight > 0.5 for e in v.groups):
                    w = m[:3, :3] @ np.array(v.co) + m[:3, 3]
                    t = np.clip(np.dot(w - a, d) / max(np.dot(d, d), 1e-9), 0, 1)
                    dists.append(np.linalg.norm(w - (a + t * d)))
        if dists:
            out[name] = float(np.percentile(dists, 75))
    return out


def _closest_on_segment(p, a, b):
    d = b - a
    t = max(0.0, min(1.0, (p - a).dot(d) / max(d.length_squared, 1e-9)))
    return a + d * t


def resolve_collisions(tgt, coll, caps):
    """Swing each limb's root control (upper arm, thigh) until its points (forearm, hand; shin, foot) clear the
    capsules it avoids (torso, head; the other leg) by `margin_m`. Returns {control: world rotation applied} for the
    limb chain, so fidelity can account for it."""
    margin = float(coll.get("margin_m", 0.01))
    mw = tgt.matrix_world
    applied = {}
    for limb in coll["limbs"].values():
        upper = tgt.pose.bones[limb["chain"][0]]
        avoid = [(c, caps[c]) for c in limb["avoid"] if c in caps]
        total = Quaternion()
        for _ in range(6):
            worst, fix = 0.0, None
            for pname in limb["points"]:
                pb = tgt.pose.bones[pname]
                for p in (mw @ pb.head, mw @ pb.tail):
                    for cname, r in avoid:
                        cb = tgt.pose.bones[cname]
                        c = _closest_on_segment(p, mw @ cb.head, mw @ cb.tail)
                        pen = r + margin - (p - c).length
                        if pen > worst:
                            n = p - c
                            if n.length < 1e-6:
                                n = Vector((1, 0, 0))
                            worst, fix = pen, (p, n.normalized() * pen)
            if fix is None:
                break
            pivot = mw @ upper.head
            v0, v1 = fix[0] - pivot, fix[0] + fix[1] - pivot
            if v0.length < 1e-6 or v1.length < 1e-6:
                break
            rq = v0.rotation_difference(v1)
            cur = rot_world(tgt, upper.matrix)
            set_basis_rotation(upper, basis_rotation(upper) @ cur.inverted() @ (rq @ cur))
            total = rq @ total
            bpy.context.view_layer.update()
        if total.angle > 1e-6:
            for c in limb["chain"]:
                applied[c] = total
    return applied


def sit_offsets(src, root_s, times, scale, seat):
    """Per-frame root lift that lands a generated sit on a real surface. The model sits on an invisible seat of its
    own height; frames are weighted by how far the pelvis has dropped from standing (0 standing .. 1 seated) and the
    seated pelvis is moved to seat height + clearance. Returns (dz per frame, info)."""
    zs, xy = [], []
    for t_src in times:
        goto(t_src)
        w = src.matrix_world @ src.pose.bones[root_s].head
        zs.append(w.z * scale)
        xy.append((w.x * scale, w.y * scale))
    srt = sorted(zs)
    stand, low = srt[int(0.9 * (len(srt) - 1))], srt[int(0.05 * (len(srt) - 1))]
    if stand - low < 0.12:
        return [0.0] * len(times), {"seated": False, "reason": "the pelvis never drops: no sit in this take"}
    target = float(seat["height"]) + float(seat["clearance"])
    weights = [max(0.0, min(1.0, (stand - z) / (stand - low))) for z in zs]
    sat = [i for i, w in enumerate(weights) if w > 0.9]
    px = sum(xy[i][0] for i in sat) / len(sat) - xy[0][0]
    py = sum(xy[i][1] for i in sat) / len(sat) - xy[0][1]
    return [w * (target - low) for w in weights], {"seated": True, "seated_frames": len(sat),
                                                   "pelvis_xy": [round(px, 4), round(py, 4)],
                                                   "lift_m": round(target - low, 4)}


def bake(src, tgt, rmap, times, seat=None):
    """Per frame and target control: the source bone's world rotation away from its rest, applied to the target's
    rest. Returns {target_bone: [(quat, loc_or_None) per frame]} plus the leg-length scale used for the root."""
    pre = rmap["source_prefix"]
    pairs = [(pre + s, t) for s, t in rmap["bones"].items()]
    root_s, root_t = pre + rmap["root"]["source"], rmap["root"]["target"]
    pairs = [(root_s, root_t)] + pairs
    missing = [s for s, t in pairs if s not in src.pose.bones] + [t for s, t in pairs if t not in tgt.pose.bones]
    pairs = [(s, t) for s, t in pairs if s in src.pose.bones and t in tgt.pose.bones]
    s_rest = source_rests(src, tgt, pairs, rmap)
    t_rest = {t: rot_world(tgt, tgt.data.bones[t].matrix_local) for _, t in pairs}
    s_root0 = src.matrix_world @ src.data.bones[root_s].head_local
    t_root0 = tgt.matrix_world @ tgt.data.bones[root_t].head_local
    # Leg length from the rest skeleton itself: BVH rests (SprongMotion) put the pelvis at the origin with the feet
    # below it, while their motion stands on z = 0 like every other source and the characters.
    s_low = min((src.matrix_world @ b.head_local).z for b in src.data.bones)
    leg_s = s_root0.z
    if s_low < 0:  # the rest skeleton ends at the ankles; add how high they sit above the floor while standing
        floor = []
        for t_src in times[::max(1, len(times) // 12)]:
            goto(t_src)
            floor.append(min((src.matrix_world @ pb.head).z for pb in src.pose.bones))
        leg_s = s_root0.z - s_low + max(0.0, min(floor))
    leg_t = t_root0.z
    scale = leg_t / leg_s if leg_s > 1e-6 else 1.0
    levels = {}
    for s, t in pairs:
        levels.setdefault(depth(tgt.pose.bones[t]), []).append((s, t))
    out = {t: [] for _, t in pairs}
    swing = {pre + b for b in rmap.get("swing_only", [])}
    coll = rmap.get("collision")
    caps = body_capsules(tgt, coll) if coll else {}
    if coll:
        log(f"collision capsules {[(c, round(r, 3)) for c, r in caps.items()]}")
    adjust = []
    lift, sit = (sit_offsets(src, root_s, times, scale, seat) if seat else ([0.0] * len(times), None))
    tw_inv = tgt.matrix_world.inverted()
    for k, t_src in enumerate(times):
        goto(t_src)
        sr = src.matrix_world @ src.pose.bones[root_s].head
        root_pos = Vector((t_root0.x + (sr.x - s_root0.x) * scale, t_root0.y + (sr.y - s_root0.y) * scale,
                           sr.z * scale + lift[k]))
        wants = source_wants(src, pairs, s_rest, t_rest, swing)
        # Parent depth misses constraint links (CloudRig: toes follow feet, hinge bones follow clavicles), so a control
        # can be set before what it follows has moved; repeat until every control sits on its target.
        root_pb = tgt.pose.bones[root_t]
        root_pb.matrix = tw_inv @ (Matrix.Translation(root_pos) @ wants[root_t].to_matrix().to_4x4())
        if k == 0:  # cold start; later frames start from the previous frame's solution (frames differ little)
            for d in sorted(levels):
                for s, t in levels[d]:
                    pb = tgt.pose.bones[t]
                    pos = (tgt.matrix_world @ pb.matrix).to_translation()
                    pb.matrix = tw_inv @ (Matrix.Translation(pos) @ wants[t].to_matrix().to_4x4())
                bpy.context.view_layer.update()
        else:
            bpy.context.view_layer.update()
        # The matrix setter ignores a bone's own constraints (an ARMATURE constraint acting as its parent), so correct
        # the basis directly: final = P @ basis, hence basis_new = basis_old @ final^-1 @ want, whatever P is.
        for _ in range(MAX_PASSES):  # one update per pass: a child corrected against a moving parent settles next pass
            worst = 0.0
            for s, t in pairs:
                pb = tgt.pose.bones[t]
                cur = rot_world(tgt, pb.matrix)
                a = cur.rotation_difference(wants[t]).angle
                off = math.degrees(min(a, 2 * math.pi - a))
                worst = max(worst, off)
                if off >= CONVERGED_DEG:
                    set_basis_rotation(pb, basis_rotation(pb) @ cur.inverted() @ wants[t])
            if worst < CONVERGED_DEG:
                break
            bpy.context.view_layer.update()
        adjust.append(resolve_collisions(tgt, coll, caps) if caps else {})
        for _, t in pairs:
            pb = tgt.pose.bones[t]
            q = pb.rotation_quaternion.copy() if pb.rotation_mode == "QUATERNION" else pb.rotation_euler.to_quaternion()
            out[t].append((q, pb.location.copy() if t == root_t else None))
    return out, missing, scale, adjust, sit


def write_action(tgt, name, baked, first):
    """Bulk-write the baked controls into a new slotted action (channelbag fcurves, one key per frame)."""
    if name in bpy.data.actions:
        bpy.data.actions.remove(bpy.data.actions[name])
    act = bpy.data.actions.new(name)
    act.use_fake_user = True
    slot = act.slots.new(id_type="OBJECT", name=tgt.name)
    bag = act.layers.new("Layer").strips.new(type="KEYFRAME").channelbag(slot, ensure=True)
    for bone, frames in baked.items():
        pb = tgt.pose.bones[bone]
        quat_mode = pb.rotation_mode == "QUATERNION"
        n = 4 if quat_mode else 3
        path = "rotation_quaternion" if quat_mode else "rotation_euler"
        prev = None
        values = []
        for q, _ in frames:  # keep quaternion sign continuity, and Euler continuity in the bone's own order
            if quat_mode:
                q = q.copy()
                if prev is not None and q.dot(prev) < 0:
                    q.negate()
                prev = q
                values.append(tuple(q))
            else:
                e = q.to_euler(pb.rotation_mode, prev) if prev is not None else q.to_euler(pb.rotation_mode)
                prev = e
                values.append(tuple(e))
        for i in range(n):
            fc = bag.fcurves.new(f'pose.bones["{bone}"].{path}', index=i)
            fc.keyframe_points.add(len(values))
            fc.keyframe_points.foreach_set("co", [c for k, v in enumerate(values) for c in (first + k, v[i])])
            fc.update()
        if frames[0][1] is not None:
            for i in range(3):
                fc = bag.fcurves.new(f'pose.bones["{bone}"].location', index=i)
                fc.keyframe_points.add(len(frames))
                fc.keyframe_points.foreach_set("co", [c for k, (_, loc) in enumerate(frames) for c in (first + k, loc[i])])
                fc.update()
    return act, slot


def reset_pose(arm):
    for pb in arm.pose.bones:
        pb.location = (0, 0, 0)
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.rotation_euler = (0, 0, 0)


def fidelity(src, tgt, rmap, act, slot, times, adjust=None):
    """Assign the baked action and measure, at a few frames, how far each target control's world rotation lands
    from the source-derived target rotation (degrees). Near 0 means the bake is faithful."""
    pre = rmap["source_prefix"]
    pairs = [(pre + rmap["root"]["source"], rmap["root"]["target"])] + [(pre + s, t) for s, t in rmap["bones"].items()]
    pairs = [(s, t) for s, t in pairs if s in src.pose.bones and t in tgt.pose.bones]
    s_rest = source_rests(src, tgt, pairs, rmap)
    t_rest = {t: rot_world(tgt, tgt.data.bones[t].matrix_local) for _, t in pairs}
    ad = tgt.animation_data or tgt.animation_data_create()
    ad.action, ad.action_slot = act, slot
    worst: dict = {}
    for k in sorted({0, len(times) // 2, len(times) - 1}):
        goto(times[k])  # source pose at its time
        wants = source_wants(src, pairs, s_rest, t_rest, {pre + b for b in rmap.get("swing_only", [])})
        for t, q in ((adjust or [{}] * len(times))[k]).items():  # collision swings are intended, not errors
            if t in wants:  # chain controls the map leaves unmapped (SprongMotion hands) are not measured
                wants[t] = q @ wants[t]
        bpy.context.scene.frame_set(1 + k)  # target's baked key for the same moment
        for s, t in pairs:
            got = rot_world(tgt, tgt.pose.bones[t].matrix)
            err = math.degrees(wants[t].rotation_difference(got).angle)
            err = min(err, 360.0 - err)  # q and -q are the same rotation
            worst[t] = max(worst.get(t, 0.0), err)
    ad.action = None
    reset_pose(tgt)
    top = sorted(worst.items(), key=lambda kv: -kv[1])
    return round(top[0][1], 3) if top else 0.0, {k: round(v, 2) for k, v in top[:5]}


def render_sheet(tgt, clips_done, out_dir):
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = 8
    scene.render.resolution_x, scene.render.resolution_y = 256, 384
    scene.render.image_settings.media_type = "IMAGE"
    scene.render.image_settings.file_format = "PNG"
    cam = bpy.data.objects.new("sheet_cam", bpy.data.cameras.new("sheet_cam"))
    # Orthographic, sized to the rig, so every character fills its tile (Ellie is 1.3 m, Aarav 1.9 m).
    h = max(tgt.dimensions.z, 0.5)
    cam.data.type, cam.data.ortho_scale = "ORTHO", h * 1.35
    scene.collection.objects.link(cam)
    cam.location, cam.rotation_euler = (0, -6.0, h * 0.5), (math.radians(90), 0, 0)
    scene.camera = cam
    sun = bpy.data.objects.new("sheet_sun", bpy.data.lights.new("sheet_sun", "SUN"))
    sun.data.energy = 3
    sun.rotation_euler = (math.radians(55), 0, math.radians(-25))
    scene.collection.objects.link(sun)
    os.makedirs(out_dir, exist_ok=True)
    ad = tgt.animation_data or tgt.animation_data_create()
    tiles = []
    for i, (name, act, slot, first, last) in enumerate(clips_done):
        ad.action, ad.action_slot = act, slot
        for j, f in enumerate((first, (first + last) // 2, last)):
            scene.frame_set(f)
            scene.render.filepath = os.path.join(out_dir, f"{i:02d}_{j}_{name}.png")
            bpy.ops.render.render(write_still=True)
            tiles.append(scene.render.filepath)
    ad.action = None
    return tiles


def mute_runtime_layers(tgt, rmap):
    """Mute certification's aim layers (Damped Track / Limit Rotation on mapped controls) while baking, so the clip
    is captured on its own; they blend on top again at render time. Returns the constraints to unmute."""
    targets = set(rmap["bones"].values()) | {rmap["root"]["target"]}
    muted = [c for b in targets if b in tgt.pose.bones for c in tgt.pose.bones[b].constraints
             if c.type in ("DAMPED_TRACK", "LIMIT_ROTATION") and not c.mute]
    for c in muted:
        c.mute = True
    return muted


def set_properties(tgt, props):
    for bone, values in props.items():
        pb = tgt.pose.bones.get(bone)
        for k, v in (values.items() if pb else []):
            pb[k] = v
    tgt.update_tag()  # a Python-set custom property does not re-run the drivers that read it until the ID is tagged
    bpy.context.view_layer.update()


def main():
    assert_version()
    p = argparse.ArgumentParser()
    p.add_argument("--map", required=True)
    p.add_argument("--clips", required=True)
    p.add_argument("--out-library", required=True)
    p.add_argument("--report", required=True)
    p.add_argument("--sheet-dir", default="")
    args = script_args(p)
    report = {"blender_version": bpy.app.version_string, "clips": [], "errors": []}
    try:
        with open(args.map, encoding="utf-8") as fh:
            rmap = json.load(fh)
        with open(args.clips, encoding="utf-8") as fh:
            clips = json.load(fh)
        maps = {args.map: rmap}  # a clip may name its own map (one per source skeleton, same target rig)
        tgt = bpy.data.objects.get(rmap["target_armature"])
        if tgt is None:
            raise ValueError(f"target armature {rmap['target_armature']!r} not in this file")
        scene = bpy.context.scene
        scene.render.fps, scene.render.fps_base = FPS, 1.0
        set_properties(tgt, rmap.get("properties", {}))
        reset_pose(tgt)  # files can ship a hidden pose on controls (Rain: its left FK limbs); bake from the rest pose
        muted = mute_runtime_layers(tgt, rmap)
        # Baking only needs the skeleton: keep meshes (shape-key drivers, subdivision) out of the many per-frame
        # depsgraph updates by disabling them in the viewport; restored before the contact sheet renders.
        scene_objs_before = set(bpy.data.objects)
        hidden = [o for o in bpy.context.scene.objects if o is not tgt and not o.hide_viewport]
        for o in hidden:
            o.hide_viewport = True
        bpy.context.view_layer.update()
        done = []
        for clip in clips:
            rec = {"action_id": clip["action_id"], "variant": clip["variant"], "fbx": clip["fbx"], "error": None}
            created = []
            acts_before, objs_before = set(bpy.data.actions), set(bpy.data.objects)
            try:
                cmap_path = clip.get("map") or args.map
                if cmap_path not in maps:
                    with open(cmap_path, encoding="utf-8") as fh:
                        maps[cmap_path] = json.load(fh)
                cmap = maps[cmap_path]
                if cmap["target_armature"] != rmap["target_armature"]:
                    raise ValueError(f"map {cmap_path} targets {cmap['target_armature']}, not {rmap['target_armature']}")
                src, created, src_act, first, last, src_fps = import_clip(clip["fbx"], clip.get("source_action"), cmap.get("facing"),
                                                                              float(cmap.get("smooth_sigma_frames", 0)))
                times = source_times(first, last, src_fps)
                baked, missing, scale, adjust, sit = bake(src, tgt, cmap, times, clip.get("seat"))
                swings = [max((math.degrees(q.angle) for q in a.values()), default=0.0) for a in adjust]
                coll_stats = {"collision_frames": sum(1 for x in swings if x > 0),
                              "collision_max_deg": round(max(swings, default=0.0), 2)}
                name = f"BODY-{clip['action_id']}__v{clip['variant']}"
                act, slot = write_action(tgt, name, baked, 1)
                reset_pose(tgt)
                rec.update(action=name, frame_start=1, frame_end=len(times), frames=len(times), source_fps=src_fps,
                           source_frames=last - first + 1, duration_s=round((len(times) - 1) / FPS, 3),
                           missing_bones=missing, root_scale=round(scale, 4),
                           )
                rec["max_error_deg"], rec["worst_bones"] = fidelity(src, tgt, cmap, act, slot, times, adjust)
                rec.update(coll_stats)
                if sit:
                    rec["sit"] = sit
                ends = [math.degrees(fr[0][0].rotation_difference(fr[-1][0]).angle) for fr in baked.values()]
                rec["end_mismatch_deg"] = round(max(min(a, 360 - a) for a in ends), 2)
                rec["loopable"] = rec["end_mismatch_deg"] <= LOOP_MAX_DEG
                done.append((name, act, slot, 1, len(times)))
            except Exception as exc:
                rec["error"] = f"{type(exc).__name__}: {exc}"[:400]
                log(traceback.format_exc())
            finally:
                for ob in [o for o in bpy.data.objects if o not in objs_before]:  # even when import_clip raised
                    bpy.data.objects.remove(ob, do_unlink=True)
                for a in [a for a in bpy.data.actions if a not in acts_before and not a.name.startswith("BODY-")]:
                    bpy.data.actions.remove(a)  # every action the import brought in (multi-action files hold dozens)
            report["clips"].append(rec)
            log(f"clip {len(report['clips'])}/{len(clips)} {rec.get('action') or rec['action_id']}: "
                f"{'error ' + rec['error'] if rec['error'] else str(rec.get('frames')) + ' frames'}")
        for c in muted:
            c.mute = False
        for o in hidden:
            o.hide_viewport = False
        report["leftover_objects"] = [o.name for o in bpy.data.objects if o not in scene_objs_before]
        acts = {a for _, a, *_ in done}
        if acts:
            tmp = args.out_library + ".tmp.blend"
            bpy.data.libraries.write(tmp, acts, fake_user=True, compress=True)
            os.replace(tmp, args.out_library)
            report["library"] = args.out_library
        if args.sheet_dir and done:
            report["sheet_tiles"] = render_sheet(tgt, done, args.sheet_dir)
    except Exception as exc:
        report["errors"].append(f"{type(exc).__name__}: {exc}"[:400])
        log(traceback.format_exc())
    write_json(args.report, report)


if __name__ == "__main__":
    main()

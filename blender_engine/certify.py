"""Certification, face step for bone faces (spec §7.4 step 4, face.type pose_actions).

Each channel becomes a single-key Action FACE-<channel> on its own NLA track (COMBINE, slot set, only
strip.influence keyed). The file is saved, then an optional contact sheet renders every channel through those tracks.
Always writes --report and exits 0; problems go in errors[] and the orchestrator maps them to exit codes.

  blender -b -Y <character>.blend -P certify.py -- --map face_map.json --out-blend out.blend --report r.json
"""

import argparse
import json
import math
import os
import sys
import traceback

import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import assert_version, log, script_args, write_json  # noqa: E402

FRAME = 1
PATHS = {"loc": ("location", 1.0), "rot": ("rotation_euler", math.pi / 180)}


def check_bones(arm, channels, extras=None):
    problems = []
    ex = extras or {}
    for bone in ([ex.get("head_bone"), ex.get("head_deform_bone"), ex.get("eye_target_bone")]
                 + list(ex.get("eye_bones", [])) + list((ex.get("hand_bones") or {}).values())):
        if bone and bone not in arm.pose.bones:
            problems.append(f"extras: bone {bone!r} not in {arm.name}")
    for ch, pose in channels.items():
        for bone, tr in pose.items():
            pb = arm.pose.bones.get(bone)
            if pb is None:
                problems.append(f"{ch}: bone {bone!r} not in {arm.name}")
            elif "rot" in tr and pb.rotation_mode in ("QUATERNION", "AXIS_ANGLE"):
                problems.append(f"{ch}: bone {bone!r} uses {pb.rotation_mode}; rot needs an Euler bone")
    return problems


def build_channel(arm, channel, pose, strip_frames):
    """FACE-<channel> Action plus its NLA track; returns the strip (influence keyed at 0)."""
    name = f"FACE-{channel}"
    if name in bpy.data.actions:
        bpy.data.actions.remove(bpy.data.actions[name])
    act = bpy.data.actions.new(name)
    slot = act.slots.new(id_type="OBJECT", name=arm.name)
    bag = act.layers.new("Layer").strips.new(type="KEYFRAME").channelbag(slot, ensure=True)
    for bone, tr in pose.items():
        for key, (path, scale) in PATHS.items():
            for i, v in enumerate(tr.get(key, ())):
                if v:
                    bag.fcurves.new(f'pose.bones["{bone}"].{path}', index=i).keyframe_points.insert(FRAME, v * scale)
    ad = arm.animation_data or arm.animation_data_create()
    for t in [t for t in ad.nla_tracks if t.name == name]:
        ad.nla_tracks.remove(t)
    track = ad.nla_tracks.new()
    track.name = name
    strip = track.strips.new(name, FRAME, act)
    strip.action_slot = slot  # a strip without a slot silently does nothing (spec §7.6)
    strip.blend_type = "COMBINE"
    strip.extrapolation = "HOLD"
    # Influence curves run in strip time; a 1-frame strip clamps them, freezing the face after frame 2.
    strip.frame_end_ui = FRAME + strip_frames
    strip.use_animated_influence = True
    strip.influence = 0.0
    strip.keyframe_insert("influence", frame=FRAME)
    return strip


def set_influence(strip, value):
    strip.fcurves[0].keyframe_points[0].co[1] = value
    strip.fcurves[0].update()


def deformed_meshes(arm):
    return [o for o in bpy.context.scene.objects if o.type == "MESH" and not o.hide_render
            and any(m.type == "ARMATURE" and m.object == arm for m in o.modifiers)]


def vertex_positions(meshes):
    dg = bpy.context.evaluated_depsgraph_get()
    out = []
    for o in meshes:
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        co = np.empty(len(me.vertices) * 3, dtype=np.float64)
        me.vertices.foreach_get("co", co)
        ev.to_mesh_clear()
        out.append(co.reshape(-1, 3))
    return out


def max_move_mm(base, now):
    return round(max((float(np.abs(a - b).max()) if a.shape == b.shape and a.size else 0.0)
                     for a, b in zip(base, now)) * 1000, 2) if base else 0.0


# --------------------------------------------------------------------------- extras (spec §7.4 step 5)
def bone_world(arm, name, end="head"):
    pb = arm.pose.bones[name]
    return arm.matrix_world @ (pb.head if end == "head" else pb.tail)


def forward_axis(arm, bone):
    """The bone's local axis (±X/±Z) that points most along world -Y (the contract's facing) at rest."""
    m = (arm.matrix_world @ arm.data.bones[bone].matrix_local).to_3x3().normalized()
    cols = {"X": m.col[0], "Z": m.col[2]}
    best = max(((s * cols[a].dot(Vector((0, -1, 0))), a, s) for a in cols for s in (1, -1)))
    _, axis, sign = best
    return axis, sign, (cols[axis] * sign).normalized()


def new_empty(name, location, parent_arm=None, bone=None, size=0.03):
    if name in bpy.data.objects:
        bpy.data.objects.remove(bpy.data.objects[name])
    ob = bpy.data.objects.new(name, None)
    ob.empty_display_size = size
    bpy.context.scene.collection.objects.link(ob)
    if parent_arm is not None:
        ob.parent = parent_arm
        ob.parent_type = "BONE"
        ob.parent_bone = bone
        bpy.context.view_layer.update()
        # Identity local rotation at rest, so LOCAL-space limits measure from the rest pose.
        ob.matrix_parent_inverse = ob.matrix_world.inverted()
    ob.matrix_basis = Matrix.Translation(location)
    bpy.context.view_layer.update()
    return ob


def limit_rotation(owner, limits_xyz):
    c = owner.constraints.new("LIMIT_ROTATION")
    c.owner_space = "LOCAL"
    for axis, lim in zip("xyz", limits_xyz):
        setattr(c, f"use_limit_{axis}", True)
        setattr(c, f"min_{axis}", -math.radians(lim))
        setattr(c, f"max_{axis}", math.radians(lim))
    return c


def eye_dir(arm, bone):
    return (bone_world(arm, bone, "tail") - bone_world(arm, bone)).normalized()


def angle_deg(a, b):
    return math.degrees(a.angle(b)) if a.length and b.length else 180.0


def head_top(meshes, head_bone):
    """Highest rest vertex weighted mostly to the head (groups named like head_bone, e.g. DEF-Head, DEF-Head_Top), so
    a ponytail or hat rigged to its own bones does not count; falls back to the meshes' bounding boxes."""
    top = None
    for o in meshes:
        groups = {g.index for g in o.vertex_groups if g.name.startswith(head_bone)}
        if not groups:
            continue
        m = o.matrix_world
        for v in o.data.vertices:
            if any(g.group in groups and g.weight > 0.5 for g in v.groups):
                z = (m @ v.co).z
                top = z if top is None or z > top else top
    if top is None:
        dg = bpy.context.evaluated_depsgraph_get()
        top = max(max((o.matrix_world @ Vector(c)).z for c in o.evaluated_get(dg).bound_box) for o in meshes)
    return top


def build_extras(arm, ex, prefix, meshes, report):
    """Eye/head aim targets with limits, sockets and rest heights; then the §7.5 gaze/head contract checks."""
    eyes = ex["eye_bones"]
    eye_mid = sum((bone_world(arm, b) for b in eyes), Vector()) / len(eyes)
    tracker_dist = 0.7
    if ex.get("eye_target_bone"):
        tracker_dist = (bone_world(arm, ex["eye_target_bone"]) - eye_mid).length
    # Head aim: Damped Track on the head control, partial influence, clamped in local space.
    head = ex["head_bone"]
    axis, sign, fwd = forward_axis(arm, head)
    head_pivot = bone_world(arm, head)
    head_target = new_empty(f"{prefix}.head_target", head_pivot + fwd * 1.0, size=0.08)
    hb = arm.pose.bones[head]
    dt = hb.constraints.new("DAMPED_TRACK")
    dt.target, dt.track_axis = head_target, f"TRACK_{'NEGATIVE_' if sign < 0 else ''}{axis}"
    dt.influence = float(ex.get("head_aim_influence", 0.6))
    hl = ex["head_limits_deg"]
    limit_rotation(hb, [hl["pitch"], hl["yaw"], 0] if axis == "Z" else [0, hl["yaw"], hl["pitch"]])
    # Gaze: a pivot on the head tracks eye_target with limits; the eyes look at its clamped point.
    eye_target = new_empty(f"{prefix}.eye_target", eye_mid + Vector((0, -tracker_dist, 0)), size=0.05)
    frame = new_empty(f"{prefix}.gaze_frame", eye_mid, arm, ex["head_deform_bone"], size=0.02)
    # Object LOCAL space ignores matrix_parent_inverse, so the limited pivot hangs off a world-aligned frame with
    # identity matrices; its local rotation is then zero when looking straight ahead.
    pivot = new_empty(f"{prefix}.gaze_pivot", Vector(), size=0.02)
    pivot.parent = frame
    pivot.matrix_parent_inverse = Matrix.Identity(4)
    pivot.matrix_basis = Matrix.Identity(4)
    bpy.context.view_layer.update()
    pt = pivot.constraints.new("DAMPED_TRACK")
    pt.target, pt.track_axis = eye_target, "TRACK_NEGATIVE_Y"
    gl = ex["gaze_limits_deg"]
    limit_rotation(pivot, [gl["pitch"], 0, gl["yaw"]])
    point = new_empty(f"{prefix}.gaze_point", eye_mid + Vector((0, -tracker_dist, 0)), size=0.02)
    point.parent = pivot
    point.matrix_parent_inverse = pivot.matrix_world.inverted()
    if ex.get("eye_target_bone"):
        c = arm.pose.bones[ex["eye_target_bone"]].constraints.new("COPY_LOCATION")
        c.target = point
    else:
        for b in eyes:
            c = arm.pose.bones[b].constraints.new("DAMPED_TRACK")
            c.target, c.track_axis = point, "TRACK_Y"
    for o in (head_target, eye_target, frame, pivot, point):
        o.hide_render = True
    # Sockets and heights (rest pose).
    top = head_top(meshes, ex["head_deform_bone"])
    sockets = {f"hand_{s}": new_empty(f"{prefix}.socket.hand_{s}", bone_world(arm, b), arm, b)
               for s, b in ex["hand_bones"].items()}
    hd = bone_world(arm, ex["head_deform_bone"])
    sockets["head_top"] = new_empty(f"{prefix}.socket.head_top", Vector((hd.x, hd.y, top)), arm,
                                    ex["head_deform_bone"])
    for o in sockets.values():
        o.hide_render = True
    report["extras"] = {"eye_target": eye_target.name, "head_target": head_target.name,
                        "sockets": {k: o.name for k, o in sockets.items()},
                        "heights_m": {"eye": round(eye_mid.z, 4), "head_top": round(top, 4)},
                        "head_forward_axis": dt.track_axis, "checks": contract_checks(arm, ex, eye_target,
                                                                                      head_target, fwd)}


def contract_checks(arm, ex, eye_target, head_target, rest_fwd):
    """Gaze reaches a target inside the limits; head and gaze stay within their limits for one far outside."""
    scene = bpy.context.scene
    eyes = ex["eye_bones"]
    eye_rest, head_rest = eye_target.matrix_world.copy(), head_target.matrix_world.copy()
    eye_mid = sum((bone_world(arm, b) for b in eyes), Vector()) / len(eyes)

    def place(p):
        eye_target.matrix_world = Matrix.Translation(p)
        head_target.matrix_world = Matrix.Translation(p)
        scene.frame_set(FRAME)
        bpy.context.view_layer.update()

    def head_yaw():
        m = (arm.matrix_world @ arm.pose.bones[ex["head_bone"]].matrix).to_3x3().normalized()
        axis, sign, _ = forward_axis(arm, ex["head_bone"])
        f = m.col[0 if axis == "X" else 2] * sign
        return math.degrees(math.atan2(f.x, -f.y))  # + = towards the character's left (+X)

    # Stylised rigs splay the eyes on purpose (Ellie: 5° outward at rest), so each eye's error is measured relative
    # to its own rest offset from a straight-ahead target.
    ahead = eye_mid + Vector((0, -1.6, 0))
    place(ahead)
    splay = {b: angle_deg(eye_dir(arm, b), ahead - bone_world(arm, b)) for b in eyes}
    inside = eye_mid + Vector((0.5, -1.6, 0.1))
    place(inside)
    gaze_err = max(abs(angle_deg(eye_dir(arm, b), inside - bone_world(arm, b)) - splay[b]) for b in eyes)
    yaw_inside = head_yaw()
    far = eye_mid + Vector((3.0, 0.0, 0.0))
    place(far)
    yaw_far = head_yaw()
    eye_yaw_far = sum(math.degrees(math.atan2(eye_dir(arm, b).x, -eye_dir(arm, b).y)) for b in eyes) / len(eyes)
    eye_target.matrix_world, head_target.matrix_world = eye_rest, head_rest
    scene.frame_set(FRAME)
    return {"gaze_error_deg": round(gaze_err, 2), "eye_rest_splay_deg": round(max(splay.values()), 2),
            "head_yaw_inside_deg": round(yaw_inside, 2),
            "head_yaw_far_deg": round(yaw_far, 2), "eye_yaw_rel_head_far_deg": round(eye_yaw_far - yaw_far, 2)}


# --------------------------------------------------------------------------- normalize (spec §7.4 step 2)
def root_collection(arm):
    """The top-level collection holding the armature (created when the armature sits in the scene root)."""
    scene = bpy.context.scene
    tops = list(scene.collection.children)

    def contains(coll, ob):
        return ob.name in coll.objects or any(contains(c, ob) for c in coll.children)

    return next((c for c in tops if contains(c, arm)), None)


def normalize_udim(im, max_px, udim_dir, scaled):
    """Check, downscale and pack a UDIM image. Its filepath holds a literal <UDIM> token, one file per tile; oversized
    tiles are scaled into udim_dir (never next to the source) and the image is repointed there before packing."""
    pattern = bpy.path.abspath(im.filepath)
    paths = {t.number: pattern.replace("<UDIM>", str(t.number)) for t in im.tiles}
    missing = [os.path.basename(f) for f in paths.values() if not os.path.isfile(f)]
    if missing:
        return [f"UDIM image {im.name!r} is missing tiles {missing} ({im.filepath})"]
    tiles = [bpy.data.images.load(f, check_existing=False) for f in paths.values()]
    try:
        if any(max(t.size) > max_px for t in tiles):
            os.makedirs(udim_dir, exist_ok=True)
            for t, f in zip(tiles, paths.values()):
                w, h = t.size
                if max(w, h) > max_px:
                    k = max_px / max(w, h)
                    t.scale(max(1, round(w * k)), max(1, round(h * k)))
                    scaled.append(f"{os.path.basename(f)} {w}x{h}->{t.size[0]}x{t.size[1]}")
                t.filepath_raw = os.path.join(udim_dir, os.path.basename(f))
                t.save()
            im.filepath = os.path.join(udim_dir, os.path.basename(pattern))
            im.reload()
    finally:
        for t in tiles:
            bpy.data.images.remove(t)
    im.pack()
    return []


def normalize(arm, meshes, prefix, max_px, feet_tol, report, udim_dir):
    scene = bpy.context.scene
    root = root_collection(arm)
    if root is None:  # loose objects: gather the rig and everything it deforms into a new collection
        root = bpy.data.collections.new(prefix)
        scene.collection.children.link(root)
        for ob in [arm, *meshes]:
            for c in list(ob.users_collection):
                c.objects.unlink(ob)
            root.objects.link(ob)
    root.name = prefix
    for ob in [o for o in bpy.data.objects if o.name.startswith(prefix + ".")]:
        for c in list(ob.users_collection):
            c.objects.unlink(ob)
        root.objects.link(ob)
    arm["character_id"] = prefix[len("CHR-"):]
    cleared = [pb.name for pb in arm.pose.bones if pb.location.length > 1e-6 or any(abs(v) > 1e-6 for v in
               (pb.rotation_euler if pb.rotation_mode != "QUATERNION" else pb.rotation_quaternion[1:]))]
    for pb in arm.pose.bones:  # §7.4 step 2 rest pose: a stored pose (Rain's hidden left FK limbs) breaks FK use
        pb.location, pb.rotation_euler, pb.rotation_quaternion, pb.scale = (0, 0, 0), (0, 0, 0), (1, 0, 0, 0), (1, 1, 1)
    scaled, problems = [], []
    for im in bpy.data.images:
        if im.source not in ("FILE", "TILED") or im.users == 0:
            continue
        if im.source == "TILED" and not im.packed_file:
            problems += normalize_udim(im, max_px, udim_dir, scaled)
            continue
        if not im.packed_file:
            path = bpy.path.abspath(im.filepath)
            if not os.path.isfile(path):
                problems.append(f"image {im.name!r} is missing ({im.filepath})")
                continue
            im.pack()
        w, h = im.size
        if im.source == "FILE" and max(w, h) > max_px:
            k = max_px / max(w, h)
            im.scale(max(1, round(w * k)), max(1, round(h * k)))
            im.pack()
            scaled.append(f"{im.name} {w}x{h}->{im.size[0]}x{im.size[1]}")
    ident = (arm.location.length < 1e-4 and Vector(arm.rotation_euler).length < 1e-4
             and all(abs(s - 1) < 1e-4 for s in arm.scale))
    if not ident:
        problems.append(f"{arm.name} must sit at the origin with no rotation and scale 1 (apply transforms)")
    dg = bpy.context.evaluated_depsgraph_get()
    feet = min(min((o.matrix_world @ Vector(c)).z for c in o.evaluated_get(dg).bound_box) for o in meshes)
    if abs(feet) > feet_tol:
        problems.append(f"feet at z={feet:.3f} m; the origin must be at the feet (±{feet_tol} m)")
    report["normalize"] = {"collection": root.name, "textures_scaled": scaled, "feet_z_m": round(feet, 4),
                           "pose_cleared": cleared,
                           "images_packed": sum(1 for im in bpy.data.images if im.packed_file)}
    report["errors"] += problems


def apply_render_settings(scene, rs):
    ee = scene.eevee
    if "use_raytracing" in rs:
        ee.use_raytracing = bool(rs["use_raytracing"])
    if "use_fast_gi" in rs:
        ee.use_fast_gi = bool(rs["use_fast_gi"])
    if "trace_max_roughness" in rs:
        ee.ray_tracing_options.trace_max_roughness = float(rs["trace_max_roughness"])


def save_copy(path):
    tmp = path + ".tmp.blend"
    bpy.ops.wm.save_as_mainfile(filepath=tmp, copy=True, compress=True)
    os.replace(tmp, path)


def render_sheet(strips, cfg, out_dir, size):
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = 16
    scene.render.resolution_x = scene.render.resolution_y = size
    scene.render.resolution_percentage = 100
    scene.render.image_settings.media_type = "IMAGE"  # 5.x: media_type before file_format
    scene.render.image_settings.file_format = "PNG"
    cam_data = bpy.data.cameras.new("sheet_cam")
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = float(cfg["ortho_scale"])
    cam = bpy.data.objects.new("sheet_cam", cam_data)
    scene.collection.objects.link(cam)
    cx, cy, cz = cfg["center"]
    cam.location = (cx, cy - 2.0, cz)  # contract: the character faces -Y
    cam.rotation_euler = (math.radians(90), 0, 0)
    scene.camera = cam
    sun = bpy.data.objects.new("sheet_sun", bpy.data.lights.new("sheet_sun", "SUN"))
    sun.data.energy = 3.0
    sun.rotation_euler = (math.radians(60), 0, math.radians(-20))
    scene.collection.objects.link(sun)
    os.makedirs(out_dir, exist_ok=True)
    tiles = []
    for i, (ch, strip) in enumerate(strips.items()):
        for s in strips.values():
            set_influence(s, 1.0 if s is strip else 0.0)
        scene.frame_set(FRAME)
        scene.render.filepath = os.path.join(out_dir, f"{i:02d}_{ch}.png")
        bpy.ops.render.render(write_still=True)
        tiles.append(scene.render.filepath)
    for s in strips.values():
        set_influence(s, 0.0)
    return tiles


def certify(args, report):
    with open(args.map, encoding="utf-8") as fh:
        fmap = json.load(fh)
    arm = bpy.data.objects.get(fmap["armature"])
    if arm is None or arm.type != "ARMATURE":
        report["errors"].append(f"armature {fmap['armature']!r} not found")
        return
    channels = fmap["channels"]
    problems = check_bones(arm, channels, fmap.get("extras"))
    if problems:
        report["errors"] += problems
        return
    scene = bpy.context.scene
    meshes = deformed_meshes(arm)
    scene.frame_set(FRAME)
    base = vertex_positions(meshes)
    strips = {ch: build_channel(arm, ch, pose, args.strip_frames) for ch, pose in channels.items()}
    for ch, strip in strips.items():
        set_influence(strip, 1.0)
        scene.frame_set(FRAME)
        report["channels"][ch] = {"bones": len(channels[ch]), "fcurves": len(strip.action.layers[0].strips[0]
                                                                              .channelbag(strip.action_slot).fcurves),
                                  "moved_mm": max_move_mm(base, vertex_positions(meshes))}
        set_influence(strip, 0.0)
    scene.frame_set(FRAME)
    report["rest_moved_mm"] = max_move_mm(base, vertex_positions(meshes))
    if fmap.get("extras"):  # after the rest check: generic eye tracking converges the eyes slightly at rest
        build_extras(arm, fmap["extras"], args.prefix, meshes, report)
    apply_render_settings(scene, fmap.get("render_settings") or {})
    report["meshes"] = [o.name for o in meshes]
    normalize(arm, meshes, args.prefix, args.max_texture_px, args.feet_tolerance_m, report,
              os.path.join(os.path.dirname(args.out_blend), "udim"))
    if report["errors"]:
        return
    save_copy(args.out_blend)
    report["saved"] = args.out_blend
    if args.sheet_dir:
        report["sheet_tiles"] = render_sheet(strips, fmap["contact_sheet"], args.sheet_dir, args.sheet_size)


def main():
    assert_version()
    p = argparse.ArgumentParser()
    p.add_argument("--map", required=True)
    p.add_argument("--out-blend", required=True)
    p.add_argument("--report", required=True)
    p.add_argument("--sheet-dir", default="")
    p.add_argument("--sheet-size", type=int, default=320)
    p.add_argument("--strip-frames", type=int, required=True)
    p.add_argument("--prefix", required=True)
    p.add_argument("--max-texture-px", type=int, required=True)
    p.add_argument("--feet-tolerance-m", type=float, required=True)
    args = script_args(p)
    report = {"blender_version": bpy.app.version_string, "autoexec_fail": bpy.app.autoexec_fail,
              "auto_run_texts": [t.name for t in bpy.data.texts if t.use_module], "channels": {}, "errors": []}
    try:
        certify(args, report)
    except Exception as exc:
        report["errors"].append(f"{type(exc).__name__}: {exc}"[:400])
        log(traceback.format_exc())
    write_json(args.report, report)


if __name__ == "__main__":
    main()

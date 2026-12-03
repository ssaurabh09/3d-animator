"""Build stage (spec §4.9, C§1 stage 12): set + characters + body/face animation + camera -> scenes/<fmt>.blend.

  blender -b -Y --factory-startup <set.blend> -P build_scene.py -- --spec build_<fmt>.json --out scene.blend
        --report report.json

build_<fmt>.json (made by orchestrator/episode.py from the trace): {fps, frame_count, format {id, width, height},
render {engine, samples, raytracing, fast_gi, render_settings}, lighting {sun_*}, camera {location, look_target,
lens_mm}, frames_dir, characters [{character_id, blend, collection, armature, marker [x, y, facing_deg],
properties {bone: {prop: value}}, body_library, body [{action, frame_start, frame_end, blend_in}],
face {channel: [value per frame]}, head {yaw_deg, pitch_deg}, gaze {yaw_deg, pitch_deg}, head_bone, eye_bones,
head_aim_influence, look_at [x, y, z]}]}. Frame 1 is the first frame; arrays hold frame_count values.
"""

import argparse
import json
import math
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

from common import assert_version, log, script_args, set_view_transform, write_json  # noqa: E402
from make_set import apply_lighting  # noqa: E402


def direction(yaw, pitch):
    """World direction for yaw/pitch in degrees; yaw 0 looks along -Y, + yaw turns towards +X."""
    y, p = math.radians(yaw), math.radians(pitch)
    return Vector((math.sin(y) * math.cos(p), -math.cos(y) * math.cos(p), math.sin(p)))


def angles_to(v):
    return math.degrees(math.atan2(v.x, -v.y)), math.degrees(math.atan2(v.z, math.hypot(v.x, v.y)))


def append_collection(blend, name):
    with bpy.data.libraries.load(blend, link=False) as (src, dst):
        if name not in src.collections:
            raise ValueError(f"{os.path.basename(blend)} has no collection {name!r}")
        dst.collections = [name]
    coll = dst.collections[0]
    bpy.context.scene.collection.children.link(coll)
    return coll


def append_actions(blend, names):
    with bpy.data.libraries.load(blend, link=False) as (src, dst):
        missing = [n for n in names if n not in src.actions]
        if missing:
            raise ValueError(f"{os.path.basename(blend)} lacks actions {missing}")
        dst.actions = list(names)
    return {a.name: a for a in dst.actions}


def marker_matrix(marker):
    x, y, facing = marker[:3]
    return Matrix.Translation((x, y, 0)) @ Matrix.Rotation(math.radians(facing), 4, "Z")


def place(coll, arm, marker):
    """Move the character to its marker. Root objects of the collection move together, so free-standing Empties
    (eye/head targets) keep their offsets from the rig."""
    m = marker_matrix(marker)
    for ob in coll.all_objects:
        if ob.parent is None:
            ob.matrix_world = m @ ob.matrix_world


def key_placements(coll, prefix, placements):
    """Per-segment character placement (a reel puts each take at its own marker, e.g. in front of a seat): the root
    objects jump with constant keys. The aim targets are keyed per frame by build_aim instead."""
    base = {ob: ob.matrix_world.copy() for ob in coll.all_objects if ob.parent is None
            and not ob.name.startswith((f"{prefix}.eye_target", f"{prefix}.head_target"))}
    m0inv = marker_matrix(placements[0]["marker"]).inverted()
    for pl in placements:
        m = marker_matrix(pl["marker"]) @ m0inv
        for ob, b in base.items():
            ob.matrix_world = m @ b
            ob.keyframe_insert("location", frame=pl["frame"])
            ob.keyframe_insert("rotation_euler", frame=pl["frame"])
    for ob in base:
        if ob.animation_data and ob.animation_data.action:
            for layer in ob.animation_data.action.layers:
                for strip in layer.strips:
                    for bag in strip.channelbags:
                        for fc in bag.fcurves:
                            for kp in fc.keyframe_points:
                                kp.interpolation = "CONSTANT"


def set_properties(arm, props):
    for bone, values in props.items():
        pb = arm.pose.bones.get(bone)
        if pb is None:
            raise ValueError(f"{arm.name}: property bone {bone!r} missing")
        for k, v in values.items():
            pb[k] = v
    arm.update_tag()  # CloudRig IK/FK drivers re-run only after a tag


def build_body(arm, ch, n):
    """Clips on two alternating NLA tracks so each can cross-fade over the previous one (spec §4.7 blend_in)."""
    acts = append_actions(ch["body_library"], sorted({b["action"] for b in ch["body"]}))
    ad = arm.animation_data or arm.animation_data_create()
    ad.action = None
    tracks = [ad.nla_tracks.new(), ad.nla_tracks.new()]
    tracks[0].name, tracks[1].name = "BODY-A", "BODY-B"
    for i, b in enumerate(ch["body"]):
        act = acts[b["action"]]
        first, last = act.frame_range
        strip = tracks[i % 2].strips.new(f"{b['action']}#{i}", int(b["frame_start"]), act)
        strip.action_slot = act.slots[0]  # a strip without a slot silently does nothing (spec §7.6)
        span = b["frame_end"] - b["frame_start"]
        strip.repeat = max(0.05, span / max(1.0, last - first))
        strip.blend_type = "REPLACE"
        strip.extrapolation = "HOLD_FORWARD" if i == len(ch["body"]) - 1 else "NOTHING"
        strip.blend_in = min(float(b.get("blend_in", 0)), span / 2) if i else 0.0
        strip.use_auto_blend = False
    return len(ch["body"])


def build_face(arm, ch, n):
    strips = {t.name[5:]: t.strips[0] for t in arm.animation_data.nla_tracks if t.name.startswith("FACE-")}
    unknown = sorted(set(ch["face"]) - set(strips))
    if unknown:
        raise ValueError(f"{arm.name}: no FACE track for {unknown}")
    for name, s in strips.items():
        fc = s.fcurves.find("influence")
        if fc:
            fc.keyframe_points.clear()
        vals = ch["face"].get(name)
        if vals is None:
            s.influence = 0.0
            s.keyframe_insert("influence", frame=1)
            continue
        for f, v in enumerate(vals[:n]):
            s.influence = max(0.0, min(1.0, float(v)))
            s.keyframe_insert("influence", frame=f + 1)


def build_aim(arm, ch, prefix, n):
    """Head and gaze targets: look at `look_at`, plus the performance offsets (C§3.3b)."""
    bpy.context.view_layer.update()
    eye_t, head_t = bpy.data.objects[f"{prefix}.eye_target"], bpy.data.objects[f"{prefix}.head_target"]
    m_first = marker_matrix(ch["marker"]).inverted() @ arm.matrix_world  # rig in its marker's frame
    eye_l = sum((m_first @ arm.pose.bones[b].head for b in ch["eye_bones"]), Vector()) / len(ch["eye_bones"])
    piv_l = m_first @ arm.pose.bones[ch["head_bone"]].head
    places = sorted(ch.get("placements") or [{"frame": 1, "marker": ch["marker"]}], key=lambda p: p["frame"])
    look = Vector(ch["look_at"])
    infl = float(ch.get("head_aim_influence", 0.6))
    for f in range(n):
        mk = marker_matrix(next(p for p in reversed(places) if p["frame"] <= f + 1 or p is places[0])["marker"])
        eye_mid, pivot = mk @ eye_l, mk @ piv_l
        by, bp = angles_to(look - pivot)
        ey, ep = angles_to(look - eye_mid)
        dist = (look - eye_mid).length
        hy, hp = ch["head"]["yaw_deg"][f], ch["head"]["pitch_deg"][f]
        # The head constraint runs at partial influence, so the target is pushed out to land the intended angle.
        head_t.location = pivot + direction(by + hy / infl, bp + hp / infl)
        head_t.keyframe_insert("location", frame=f + 1)
        gy, gp = ch["gaze"]["yaw_deg"][f], ch["gaze"]["pitch_deg"][f]
        eye_t.location = eye_mid + direction(ey + hy + gy, ep + hp + gp) * dist
        eye_t.keyframe_insert("location", frame=f + 1)


def camera(scene, cam_cfg):
    cd = bpy.data.cameras.new("CAM-main")
    cd.lens = float(cam_cfg["lens_mm"])
    cd.sensor_fit = "AUTO"
    cd.clip_end = 300
    cam = bpy.data.objects.new("CAM-main", cd)
    scene.collection.objects.link(cam)
    loc, tgt = Vector(cam_cfg["location"]), Vector(cam_cfg["look_target"])
    cam.location = loc
    cam.rotation_euler = (tgt - loc).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam
    return cam


def follow(scene, cam, cfg, n):
    """Dolly the camera with the character (spec §4.8: follows track a smoothed target, never the raw bone): the
    root control's ground position is sampled, smoothed over cfg smooth_s and added to the camera's start position."""
    arm = bpy.data.objects[cfg["armature"]]
    pb = arm.pose.bones[cfg["bone"]]
    step = 3
    samples = {}
    hidden = [o for o in scene.objects if o.type == "MESH" and not o.hide_viewport]
    for o in hidden:  # only the skeleton is needed; keeps the per-frame evaluation cheap
        o.hide_viewport = True
    for f in list(range(1, n + 1, step)) + [n]:
        scene.frame_set(f)
        w = arm.matrix_world @ pb.head
        samples[f] = (w.x, w.y)
    for o in hidden:
        o.hide_viewport = False
    keys = sorted(samples)

    def at(f):
        i = max(k for k in keys if k <= f)
        j = min((k for k in keys if k >= f), default=i)
        t = 0.0 if j == i else (f - i) / (j - i)
        return [samples[i][c] * (1 - t) + samples[j][c] * t for c in (0, 1)]

    raw = [at(f) for f in range(1, n + 1)]
    half = max(1, int(cfg.get("smooth_s", 1.0) * scene.render.fps / 2))
    base = Vector(cam.location)
    x0, y0 = raw[0]
    cuts = sorted(set(int(c) - 1 for c in cfg.get("cuts", []) if 1 < int(c) <= n))  # never smooth across a cut
    for f in range(n):
        lo = max([0] + [c for c in cuts if c <= f])
        hi = min([n] + [c for c in cuts if c > f])
        win = raw[max(lo, f - half):min(hi, f + half + 1)]
        x = sum(v[0] for v in win) / len(win)
        y = sum(v[1] for v in win) / len(win)
        cam.location = base + Vector((x - x0, y - y0, 0))
        cam.keyframe_insert("location", frame=f + 1)
    for fc in cam.animation_data.action.layers[0].strips[0].channelbags[0].fcurves:
        for kp in fc.keyframe_points:
            if int(round(kp.co[0])) - 1 in cuts:
                kp.interpolation = "CONSTANT"
    scene.frame_set(1)


def configure_render(scene, spec):
    r, rs, fmt = scene.render, spec["render"], spec["format"]
    r.engine = rs.get("engine", "BLENDER_EEVEE")
    r.resolution_x, r.resolution_y = fmt["width"], fmt["height"]
    r.resolution_percentage = int(rs.get("resolution_percentage", 100))
    r.fps, r.fps_base = spec["fps"], 1.0
    scene.frame_start, scene.frame_end = 1, spec["frame_count"]
    e = scene.eevee
    e.taa_render_samples = int(rs.get("samples", 16))
    e.use_raytracing = bool(rs.get("raytracing", True))
    e.use_fast_gi = bool(rs.get("fast_gi", True))
    e.use_shadows = True
    for k, v in (rs.get("render_settings") or {}).items():
        if k == "trace_max_roughness":
            e.ray_tracing_options.trace_max_roughness = float(v)
    img = r.image_settings
    img.media_type = "IMAGE"  # 5.x: media_type before file_format
    img.file_format, img.color_mode, img.color_depth = "PNG", "RGB", "8"
    r.filepath = os.path.join(spec["frames_dir"], "f_######")
    r.use_file_extension = True
    r.use_overwrite = False  # spec §4.9 resume: existing frames are kept
    set_view_transform(scene, "AgX")


def build(args, report):
    with open(args.spec, encoding="utf-8") as fh:
        spec = json.load(fh)
    scene = bpy.context.scene
    n = int(spec["frame_count"])
    apply_lighting(scene, spec["lighting"])
    report["characters"] = []
    for ch in spec["characters"]:
        coll = append_collection(ch["blend"], ch["collection"])
        arm = bpy.data.objects.get(ch["armature"])
        if arm is None or arm.type != "ARMATURE":
            raise ValueError(f"{ch['character_id']}: armature {ch['armature']!r} not found")
        place(coll, arm, ch["marker"])
        if ch.get("placements"):
            key_placements(coll, ch["collection"], sorted(ch["placements"], key=lambda p: p["frame"]))
        set_properties(arm, ch.get("properties") or {})
        strips = build_body(arm, ch, n) if ch.get("body") else 0
        build_face(arm, ch, n)
        build_aim(arm, ch, ch["collection"], n)
        report["characters"].append({"character_id": ch["character_id"], "body_strips": strips,
                                     "face_channels": len(ch["face"])})
    cam = camera(scene, spec["camera"])
    configure_render(scene, spec)
    if spec["camera"].get("follow"):
        follow(scene, cam, spec["camera"]["follow"], n)
    bpy.ops.wm.save_as_mainfile(filepath=args.out, compress=True)
    report["saved"] = args.out


def main():
    assert_version()
    p = argparse.ArgumentParser()
    p.add_argument("--spec", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--report", required=True)
    args = script_args(p)
    report = {"blender_version": bpy.app.version_string, "errors": []}
    try:
        build(args, report)
    except Exception as exc:
        report["errors"].append(f"{type(exc).__name__}: {exc}"[:400])
        log(traceback.format_exc())
    write_json(args.report, report)


if __name__ == "__main__":
    main()

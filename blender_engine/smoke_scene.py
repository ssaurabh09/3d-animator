"""P0 smoke test: build a tiny procedural scene and render a short EEVEE PNG sequence headless.

Usage (via orchestrator.blender_runner):
  blender -b -Y --factory-startup -P smoke_scene.py -- --out-dir DIR --report JSON
        --width 1280 --height 720 --fps 24 --frames 48 --samples 16 [--raytracing] [--fast-gi]
"""

import argparse
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402

from common import assert_version, clear_scene, gpu_info, log, script_args, set_view_transform, write_json  # noqa: E402


def material(name, color, roughness=0.5, sss=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    if sss:
        bsdf.inputs["Subsurface Weight"].default_value = sss
    return mat


def add(obj, mat):
    obj.data.materials.append(mat)
    for poly in getattr(obj.data, "polygons", []):
        poly.use_smooth = True
    return obj


def build(args):
    scene = bpy.context.scene
    clear_scene()

    skin = material("skin", (0.85, 0.55, 0.40), 0.45, sss=0.15)
    shirt = material("shirt", (0.95, 0.75, 0.10), 0.6)
    white = material("eye_white", (0.95, 0.95, 0.95), 0.2)
    dark = material("pupil", (0.03, 0.02, 0.02), 0.1)
    floor_m = material("floor", (0.55, 0.42, 0.30), 0.7)
    wall_m = material("wall", (0.90, 0.80, 0.65), 0.9)

    bpy.ops.mesh.primitive_plane_add(size=12, location=(0, 0, 0))
    add(bpy.context.object, floor_m)
    bpy.ops.mesh.primitive_plane_add(size=12, location=(0, 4, 6), rotation=(math.radians(90), 0, 0))
    add(bpy.context.object, wall_m)

    # Stylized placeholder character: body + big head + eyes (Pixar-ish proportions).
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.45, location=(0, 0, 0.75), segments=48, ring_count=24)
    body = add(bpy.context.object, shirt)
    body.scale = (1.0, 0.8, 1.25)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.42, location=(0, 0, 1.75), segments=64, ring_count=32)
    head = add(bpy.context.object, skin)
    head.name = "head"
    for side in (-1, 1):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.11, location=(0.15 * side, -0.36, 1.82))
        eye = add(bpy.context.object, white)
        eye.parent = head
        eye.matrix_parent_inverse = head.matrix_world.inverted()
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.05, location=(0.15 * side, -0.46, 1.82))
        pupil = add(bpy.context.object, dark)
        pupil.parent = head
        pupil.matrix_parent_inverse = head.matrix_world.inverted()

    # Head bob + turn so frames differ (freeze/black detection must not trigger).
    for f, rz, dz in ((1, -12, 0.0), (args.frames // 2, 12, 0.06), (args.frames, -6, 0.0)):
        head.rotation_euler = (0, 0, math.radians(rz))
        head.location.z = 1.75 + dz
        head.keyframe_insert("rotation_euler", frame=f)
        head.keyframe_insert("location", frame=f)

    # Three-point lighting with area lights.
    for name, loc, energy, size, color in (
        ("key", (-2.5, -3.0, 3.5), 900, 2.0, (1.0, 0.92, 0.82)),
        ("fill", (3.0, -2.5, 2.0), 300, 3.0, (0.85, 0.9, 1.0)),
        ("rim", (0.5, 2.5, 3.0), 700, 1.5, (1.0, 0.95, 0.9)),
    ):
        light_data = bpy.data.lights.new(name, "AREA")
        light_data.energy, light_data.size, light_data.color = energy, size, color
        light = bpy.data.objects.new(name, light_data)
        light.location = loc
        scene.collection.objects.link(light)
        track = light.constraints.new("TRACK_TO")
        track.target = head

    # Camera tracks the head with a slow dolly-in.
    cam_data = bpy.data.cameras.new("cam")
    cam_data.lens = 50
    cam = bpy.data.objects.new("cam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    track = cam.constraints.new("DAMPED_TRACK")
    track.target = head
    track.track_axis = "TRACK_NEGATIVE_Z"
    for f, y in ((1, -6.0), (args.frames, -5.0)):
        cam.location = (0.6, y, 1.9)
        cam.keyframe_insert("location", frame=f)

    world = scene.world or bpy.data.worlds.new("world")
    scene.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.05, 0.06, 0.08, 1.0)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.6
    return scene


def configure_render(scene, args):
    r = scene.render
    r.engine = "BLENDER_EEVEE"
    r.resolution_x, r.resolution_y, r.resolution_percentage = args.width, args.height, 100
    r.fps, r.fps_base = args.fps, 1.0
    scene.frame_start, scene.frame_end = 1, args.frames
    e = scene.eevee
    e.taa_render_samples = args.samples
    e.use_raytracing = args.raytracing
    e.use_fast_gi = args.fast_gi
    e.use_shadows = True
    img = r.image_settings
    img.media_type = "IMAGE"          # 5.x: set media_type before file_format
    img.file_format = "PNG"
    img.color_mode = "RGB"
    img.color_depth = "8"
    r.filepath = os.path.join(args.out_dir, "f_######")
    r.use_file_extension = True
    return set_view_transform(scene, "AgX")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out-dir", required=True)
    p.add_argument("--report", required=True)
    p.add_argument("--width", type=int, default=1280)
    p.add_argument("--height", type=int, default=720)
    p.add_argument("--fps", type=int, default=24)
    p.add_argument("--frames", type=int, default=48)
    p.add_argument("--samples", type=int, default=16)
    p.add_argument("--raytracing", action="store_true")
    p.add_argument("--fast-gi", action="store_true")
    p.add_argument("--save-blend", default="")
    args = script_args(p)
    assert_version()
    os.makedirs(args.out_dir, exist_ok=True)

    scene = build(args)
    view = configure_render(scene, args)
    if args.save_blend:
        bpy.ops.wm.save_as_mainfile(filepath=args.save_blend)
    log(f"rendering {args.frames} frames {args.width}x{args.height} @ {args.samples} samples")
    t0 = time.monotonic()
    bpy.ops.render.render(animation=True)
    secs = time.monotonic() - t0
    frames = sorted(f for f in os.listdir(args.out_dir) if f.startswith("f_") and f.endswith(".png"))
    write_json(args.report, {
        "blender": bpy.app.version_string,
        "engine": scene.render.engine,
        "view_transform": view,
        "gpu": gpu_info(),
        "frames_rendered": len(frames),
        "render_seconds": round(secs, 2),
        "seconds_per_frame": round(secs / max(1, len(frames)), 3),
    })
    log(f"done: {len(frames)} frames in {secs:.1f}s")


if __name__ == "__main__":
    main()

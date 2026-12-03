"""Render stage (spec §4.9, C§1 stage 14): render scenes/<fmt>.blend into its PNG sequence.

  blender -b -Y --factory-startup <scene.blend> -P render.py -- --report render.json [--first F] [--last L]

The scene carries its own output path and settings (build_scene.py). Existing frames are kept (use_overwrite False),
so a rerun resumes; the runner deletes truncated PNGs first.
"""

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402

from common import assert_version, gpu_info, log, script_args, write_json  # noqa: E402


def main():
    assert_version()
    p = argparse.ArgumentParser()
    p.add_argument("--report", required=True)
    p.add_argument("--first", type=int, default=0)
    p.add_argument("--last", type=int, default=0)
    args = script_args(p)
    scene = bpy.context.scene
    if args.first:
        scene.frame_start = args.first
    if args.last:
        scene.frame_end = args.last
    out_dir = os.path.dirname(bpy.path.abspath(scene.render.filepath))
    os.makedirs(out_dir, exist_ok=True)
    log(f"rendering frames {scene.frame_start}-{scene.frame_end} into {out_dir}")
    t0 = time.monotonic()
    bpy.ops.render.render(animation=True)
    secs = time.monotonic() - t0
    frames = sorted(f for f in os.listdir(out_dir) if f.startswith("f_") and f.endswith(".png"))
    n = scene.frame_end - scene.frame_start + 1
    write_json(args.report, {"blender": bpy.app.version_string, "engine": scene.render.engine,
                             "autoexec_fail": bpy.app.autoexec_fail, "gpu": gpu_info(), "frames_on_disk": len(frames),
                             "frames_requested": n, "render_seconds": round(secs, 2),
                             "seconds_per_frame": round(secs / max(1, n), 3)})


if __name__ == "__main__":
    main()

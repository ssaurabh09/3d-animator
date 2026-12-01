"""Shared helpers for blender_engine scripts. Pure bpy + stdlib (numpy allowed: bundled with Blender)."""

import argparse
import json
import os
import re
import sys

import bpy

DEFAULT_VERSION = "5.2"  # the orchestrator passes settings.yaml blender.required_version as STUDIO_BLENDER_VERSION
EXIT_CONFIG = 78  # C§2: wrong binary or version


def script_args(parser: argparse.ArgumentParser) -> argparse.Namespace:
    """Parse arguments after the `--` separator on Blender's command line."""
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    return parser.parse_args(argv)


def required_version() -> tuple:
    """(major, minor[, patch]) from STUDIO_BLENDER_VERSION, e.g. "5.2" or "5.2.5"; default 5.2."""
    raw = os.environ.get("STUDIO_BLENDER_VERSION", "").strip() or DEFAULT_VERSION
    parts = tuple(int(x) for x in re.findall(r"\d+", raw))[:3]
    if len(parts) < 2:
        log(f"STUDIO_BLENDER_VERSION={raw!r} is not a version like 5.2")
        sys.exit(EXIT_CONFIG)
    return parts


def assert_version(required=None) -> None:
    """Exit 78 (CONFIG) unless the running Blender matches; Blender passes sys.exit(<int>) through as its rc."""
    required = tuple(required or required_version())
    if tuple(bpy.app.version[:len(required)]) != required:
        log(f"Blender {'.'.join(map(str, required))} required, running {bpy.app.version_string}. "
            "Pin the same LTS on every machine.")
        sys.exit(EXIT_CONFIG)


def log(msg: str) -> None:
    print(f"[engine] {msg}", flush=True)


def write_json(path: str, data) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)


def clear_scene() -> None:
    """Remove every object and orphan data so imports start from an empty scene."""
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.cameras, bpy.data.lights,
                 bpy.data.armatures, bpy.data.images, bpy.data.actions):
        for block in list(coll):
            if block.users == 0:
                coll.remove(block)


def set_view_transform(scene, name: str = "AgX") -> str:
    try:
        scene.view_settings.view_transform = name
    except TypeError:
        pass
    return scene.view_settings.view_transform


def gpu_info() -> dict:
    try:
        import gpu
        return {"vendor": gpu.platform.vendor_get(), "renderer": gpu.platform.renderer_get(),
                "version": gpu.platform.version_get(), "backend": gpu.platform.backend_type_get()}
    except Exception as exc:  # GPU module can be unavailable before a render context exists
        return {"error": f"{type(exc).__name__}: {exc}"}

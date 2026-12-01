"""P0 exit gate: headless EEVEE render -> H.264 MP4 with Devanagari ASS subtitle + test audio -> QC."""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from . import exitcodes
from . import ffmpeg_tools as ff
from .blender_runner import check_blender, run_blender
from .exitcodes import StageError
from .settings import Settings


def run_smoke_test(settings: Settings, keep_frames: bool = False) -> dict:
    cfg = settings.section("smoke_test")
    profile = settings.format_profile(cfg["format_profile"])
    preset = settings.render_preset(cfg["render_preset"])
    fps = profile["fps"]
    frames = int(round(cfg["seconds"] * fps))

    # Fail fast (CONFIG, 78) on a wrong toolchain, before spending time on the render.
    blender = check_blender(settings)
    ffinfo = ff.check_ffmpeg(settings)
    if not settings.ffprobe_bin.is_file():
        raise StageError(f"ffprobe not found at {settings.ffprobe_bin}. Set FFPROBE_BIN.", exitcodes.CONFIG)
    sub = settings.section("subtitles")
    if not (settings.fonts_dir / sub["font_file"]).is_file():
        raise StageError(f"Subtitle font missing: {settings.fonts_dir / sub['font_file']}", exitcodes.CONFIG)

    job_id = time.strftime("smoke_%Y%m%d_%H%M%S")
    job_dir = settings.jobs_dir / job_id
    logs = job_dir / "logs"
    frames_dir = job_dir / "frames"
    logs.mkdir(parents=True, exist_ok=True)

    report_json = job_dir / "render_report.json"
    args = ["--out-dir", frames_dir, "--report", report_json, "--width", profile["width"],
            "--height", profile["height"], "--fps", fps, "--frames", frames, "--samples", preset["samples"],
            "--save-blend", job_dir / "smoke_scene.blend"]
    if preset.get("raytracing"):
        args.append("--raytracing")
    if preset.get("fast_gi"):
        args.append("--fast-gi")
    br = run_blender(settings, "smoke_scene.py", args, log_dir=logs, name="blender_smoke")
    render = json.loads(report_json.read_text(encoding="utf-8"))

    ff.make_test_tone(settings, job_dir / "audio.wav", cfg["seconds"], logs)
    ff.write_ass(job_dir / "subs.ass", [ff.Cue(0.0, cfg["seconds"], cfg["subtitle_text"])], profile,
                 sub["font_name"])
    fonts_link = job_dir / "fonts"
    if not fonts_link.exists():
        fonts_link.symlink_to(settings.fonts_dir, target_is_directory=True)

    settings.output_dir.mkdir(parents=True, exist_ok=True)
    out = settings.output_dir / f"{job_id}.mp4"
    ff.encode_frames(settings, work_dir=job_dir, frames_glob_dir="frames", fps=fps, audio_name="audio.wav",
                     ass_name="subs.ass", out_path=out, log_dir=logs, frames=frames)
    qc = ff.basic_video_qc(settings, out, expected_frames=frames, fps=fps, width=profile["width"],
                           height=profile["height"], log_dir=logs)
    font_ok, font_detail = ff.subtitle_font_check(logs / "ffmpeg_encode.log", sub["font_file"])
    qc.add("subtitle_font", font_ok, font_detail)
    still = ff.extract_frame(settings, out, cfg["seconds"] / 2, job_dir / "subtitle_check.png", logs)

    if not keep_frames:
        shutil.rmtree(frames_dir, ignore_errors=True)

    result = {
        # C§1 QC shape first; the rest is smoke-test detail.
        "stage": "smoke",
        "format": profile["id"],
        "status": "pass" if qc.passed else "fail",
        "checks": qc.checks,
        "tool_versions": {"blender": blender, "ffmpeg": ffinfo["version"]},
        "job_id": job_id,
        "passed": qc.passed,
        "output": str(out),
        "subtitle_check_frame": str(still),
        "blender": blender,
        "blender_wall_seconds": round(br.seconds, 1),
        "render": render,
        "ffmpeg": ffinfo["version"],
        "logs": str(logs),
    }
    (job_dir / "smoke_result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result

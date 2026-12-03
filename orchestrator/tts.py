"""TTS stage (spec §4.5, C§1 stage 6): resolve voices, run an engine worker in its own venv, read LineResults.

generate_batch(settings, specs, work_dir) -> list[dict]. One subprocess per batch and engine, JSONL in and out.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from . import exitcodes
from .exitcodes import StageError
from .settings import REPO_ROOT, Settings
from .worker_runner import run_worker

VOICES_FILE = REPO_ROOT / "config" / "voices.yaml"
LINE_FIELDS = ("line_id", "tts_text", "voice_id", "emotion", "intensity", "delivery", "seed", "ref_wav", "ref_text",
               "out_wav")


def load_voices(path: Path | None = None) -> dict:
    path = path or VOICES_FILE
    if not path.is_file():
        raise StageError(f"Voice table missing: {path}", exitcodes.CONFIG)
    return (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("voices") or {}


def resolve_line(voice_id: str, voices: dict) -> dict:
    """Engine fields for one line: {engine, builtin_voice} or {engine, ref_wav, ref_text} (C§3.4 LineSpec)."""
    v = voices.get(voice_id)
    if not v:
        raise StageError(f"voice_id {voice_id!r} is not in config/voices.yaml", exitcodes.INVALID_INPUT)
    if v.get("reference"):
        ref = REPO_ROOT / v["reference"]["wav"]
        return {"engine": v["engine"], "ref_wav": str(ref), "ref_text": v["reference"]["text"],
                "lang_code": v.get("lang", "hi")}
    if not v.get("builtin_voice"):
        raise StageError(f"voice {voice_id!r} needs builtin_voice or reference in config/voices.yaml",
                         exitcodes.CONFIG)
    return {"engine": v["engine"], "builtin_voice": v["builtin_voice"], "lang_code": v.get("lang", "hi")}


def generate_batch(settings: Settings, specs: list[dict], work_dir: Path, attempt: int = 1) -> list[dict]:
    """Run each engine's worker on its lines; returns LineResults in input order."""
    voices = load_voices()
    by_engine: dict[str, list[dict]] = {}
    for spec in specs:
        missing = [f for f in ("line_id", "tts_text", "voice_id", "seed", "out_wav") if spec.get(f) in (None, "")]
        if missing:
            raise StageError(f"LineSpec {spec.get('line_id')!r} lacks {missing}", exitcodes.INVALID_INPUT)
        line = {**{k: spec.get(k) for k in LINE_FIELDS}, **resolve_line(spec["voice_id"], voices)}
        line["out_wav"] = str(Path(spec["out_wav"]).resolve())
        by_engine.setdefault(line.pop("engine"), []).append(line)
    results: dict[str, dict] = {}
    for engine, lines in by_engine.items():
        for r in _run_worker(settings, engine, lines, work_dir, attempt):
            results[r["line_id"]] = r
    return [results[s["line_id"]] for s in specs]


def _run_worker(settings: Settings, engine: str, lines: list[dict], work_dir: Path, attempt: int) -> list[dict]:
    cfg = (settings.section("tts").get("engines") or {}).get(engine)
    if not cfg:
        raise StageError(f"TTS engine {engine!r} is not configured (settings.yaml tts.engines)", exitcodes.CONFIG)
    return run_worker(cfg, lines, work_dir, "tts", engine, attempt, ["--attempt", str(attempt)])

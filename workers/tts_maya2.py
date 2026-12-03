"""TTS worker: Maya 2 Native through mlx-audio (spec §4.5, C§1 stage 6, C§3.4). Runs in venvs/tts_maya2 only.

  venvs/tts_maya2/bin/python -I workers/tts_maya2.py --in lines.jsonl --out results.jsonl --revision <sha>

Reads one LineSpec per JSONL line and writes one LineResult per line (48 kHz mono s16 WAV). A failing line gets
`error` set and the batch continues. Imports nothing from orchestrator.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import traceback
import wave
from pathlib import Path

REPO_ID = "maya-research/maya2-native"
OUT_RATE = 48000
EXIT_CONFIG = 78  # C§2: the model cannot be loaded (missing weights or venv)


def to_s16_48k(audio, rate: int):
    """float waveform at `rate` -> int16 mono at 48 kHz."""
    import numpy as np
    from scipy.signal import resample_poly

    x = np.asarray(audio, dtype=np.float64).reshape(-1)
    if rate != OUT_RATE:
        g = np.gcd(OUT_RATE, rate)
        x = resample_poly(x, OUT_RATE // g, rate // g)
    return (np.clip(x, -1.0, 1.0) * 32767.0).round().astype(np.int16)


def write_wav_atomic(path: Path, pcm) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(OUT_RATE)
        w.writeframes(pcm.tobytes())
    os.replace(tmp, path)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_model(revision: str):
    from huggingface_hub import snapshot_download
    from mlx_audio.tts.utils import load

    import mlx.core as mx

    local = snapshot_download(REPO_ID, revision=revision, local_files_only=True)
    model = load(local)
    # The first generation in a process differs from later ones with the same seed (lazy init); warm up once so a
    # line's audio depends only on its text, voice and seed, not on its position in the batch.
    mx.random.seed(0)
    next(model.generate("नमस्ते।", voice="Ahana", lang_code="hi"))
    return model


def synth(model, spec: dict):
    import mlx.core as mx

    mx.random.seed(int(spec["seed"]) % (2 ** 32))
    kw = {"lang_code": spec.get("lang_code") or "hi"}
    if spec.get("ref_wav"):
        kw.update(ref_audio=spec["ref_wav"], ref_text=spec.get("ref_text") or "")
    else:
        kw["voice"] = spec["builtin_voice"]
    result = next(model.generate(spec["tts_text"], **kw))
    return result.audio, result.sample_rate


def run(specs: list[dict], revision: str, attempt: int) -> list[dict]:
    try:
        model = load_model(revision)
    except Exception as exc:
        print(f"cannot load {REPO_ID}@{revision}: {exc}. Download it into the HF cache first.", file=sys.stderr)
        sys.exit(EXIT_CONFIG)
    results = []
    for spec in specs:
        rec = {"line_id": spec.get("line_id"), "wav": spec.get("out_wav"), "duration_s": None, "sample_rate": OUT_RATE,
               "engine": "maya2", "model_revision": revision, "seed": spec.get("seed"), "attempt": attempt,
               "sha256": None, "error": None}
        try:
            if not spec.get("ref_wav") and not spec.get("builtin_voice"):
                raise ValueError("needs builtin_voice or ref_wav")
            t0 = time.monotonic()
            audio, rate = synth(model, spec)
            pcm = to_s16_48k(audio, rate)
            rec["sha256"] = write_wav_atomic(Path(spec["out_wav"]), pcm)
            rec["duration_s"] = round(len(pcm) / OUT_RATE, 4)
            rec["gen_s"] = round(time.monotonic() - t0, 3)
        except Exception as exc:
            rec["error"] = f"{type(exc).__name__}: {exc}"[:400]
            traceback.print_exc()
        results.append(rec)
    return results


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--in", dest="inp", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--revision", required=True)
    p.add_argument("--attempt", type=int, default=1)
    args = p.parse_args()
    specs = [json.loads(line) for line in Path(args.inp).read_text(encoding="utf-8").splitlines() if line.strip()]
    results = run(specs, args.revision, args.attempt)
    out = Path(args.out)
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in results), encoding="utf-8")
    os.replace(tmp, out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

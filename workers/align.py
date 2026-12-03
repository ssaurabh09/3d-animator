"""Alignment worker (spec §4.6, C§1 stage 8, C§3.3). Runs in venvs/align only (CPU).

  venvs/align/bin/python -I workers/align.py --in items.jsonl --out results.jsonl --revision <sha>

Each input line: {line_id, wav, text, out_json}. Writes lipsync/<line_id>.json per line and one result per line;
a failing line gets `error` and the batch continues. Imports nothing from orchestrator.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import traceback
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I drops the script dir; lipsync_core lives beside us
import lipsync_core as lc  # noqa: E402

REPO_ID = "Harveenchadha/vakyansh-wav2vec2-hindi-him-4200"
EXIT_CONFIG = 78
HZ = 100
WORD_TAIL_S = 0.25  # longest a word may run past its last character onset (C§3.3 timing)
BLANK = "<s>"  # this fairseq-converted model emits <s> as its CTC blank (seen between every character)
# Only these are downloaded: safetensors weights plus configs (no pickled .bin, no unused KenLM files).
MODEL_FILES = ["model.safetensors", "config.json", "vocab.json", "preprocessor_config.json", "tokenizer_config.json",
               "special_tokens_map.json"]


def load_model(revision: str):
    import torch
    from huggingface_hub import snapshot_download
    from transformers import Wav2Vec2FeatureExtractor, Wav2Vec2ForCTC

    local = snapshot_download(REPO_ID, revision=revision, local_files_only=True, allow_patterns=MODEL_FILES)
    vocab = json.loads((Path(local) / "vocab.json").read_text(encoding="utf-8"))
    # config.json omits vocab_size (transformers would assume 32); the CTC head has one output per vocab entry.
    model = Wav2Vec2ForCTC.from_pretrained(local, use_safetensors=True, vocab_size=len(vocab),
                                           pad_token_id=vocab[BLANK]).eval()  # safetensors only: never unpickle
    extractor = Wav2Vec2FeatureExtractor.from_pretrained(local)
    torch.set_num_threads(max(1, (os.cpu_count() or 2) // 2))
    return model, extractor, vocab


def read_wav(path: str):
    import numpy as np

    with wave.open(path) as w:
        if w.getsampwidth() != 2 or w.getnchannels() != 1:
            raise ValueError(f"{path}: expected mono 16-bit WAV")
        rate = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    return x, rate


def emissions(model, extractor, audio, rate):
    import numpy as np
    import torch
    from scipy.signal import resample_poly

    g = np.gcd(16000, rate)
    x16 = resample_poly(audio, 16000 // g, rate // g).astype(np.float32)
    inputs = extractor(x16, sampling_rate=16000, return_tensors="pt")
    with torch.no_grad():
        logits = model(inputs.input_values).logits[0]
    return torch.log_softmax(logits.double(), dim=-1).tolist()


def rms_per_frame(audio, rate: int, fps: int) -> list[float]:
    import numpy as np

    hop = rate / fps
    n = int(np.ceil(len(audio) / hop))
    return [float(np.sqrt(np.mean(audio[int(i * hop):int((i + 1) * hop)] ** 2) or 0.0)) for i in range(n)]


def align_one(model, extractor, vocab, epi, item: dict, fps: int, lead: int, offset_s: float) -> dict:
    audio, rate = read_wav(item["wav"])
    duration = len(audio) / rate
    chars, dropped = lc.normalize_text(item["text"], set(vocab))
    logp = emissions(model, extractor, audio, rate)
    frame_s = duration / len(logp)
    spans = lc.ctc_align(logp, [vocab[c] for c in chars], blank=vocab[BLANK])
    groups, cur = [], []
    for ch, sp in zip(chars + [lc.WORD], spans + [None]):
        if ch != lc.WORD:
            cur.append((ch, sp[0], sp[1], sp[2]))
        elif cur:
            groups.append(cur)
            cur = []
    segs, words = [], []
    cap = round(WORD_TAIL_S / frame_s)
    for i, cur in enumerate(groups):
        word = "".join(c for c, *_ in cur)
        nxt = groups[i + 1][0][1] if i + 1 < len(groups) else None
        end = lc.word_end_frame(cur[-1][2], nxt, cap, len(logp))
        graph = [(t[2], t[3]) for t in epi.word_to_tuples(word)]
        segs += lc.phone_segments([(c, a, b) for c, a, b, _ in cur],
                                  lc.resolve_schwa(graph, epi.transliterate(word)), frame_s, end)
        words.append({"word": word, "start_s": round(cur[0][1] * frame_s, 3), "end_s": round(end * frame_s, 3),
                      "mean_logp": round(sum(x[3] for x in cur) / len(cur), 3)})
    segs = [(v, max(0.0, a - offset_s), max(0.0, b - offset_s)) for v, a, b in segs]  # CTC spikes trail the sound
    for w in words:
        w["start_s"], w["end_s"] = round(max(0.0, w["start_s"] - offset_s), 3), round(max(0.0, w["end_s"] - offset_s), 3)
    vis = lc.to_fps(lc.viseme_curves(segs, duration, HZ), HZ, fps, lead)
    rms = rms_per_frame(audio, rate, fps)
    rms += [0.0] * max(0, len(vis["sil"]) + lead - len(rms))
    rms = rms[:len(vis["sil"])]
    led = rms[lead:] + [0.0] * lead  # the jaw at frame f shows the sound of frame f + lead, like the visemes
    return {"line_id": item["line_id"], "fps": fps, "lead_frames": lead, "start_frame_rel": 0, "source": "vakyansh",
            "wav_sha256": hashlib.sha256(Path(item["wav"]).read_bytes()).hexdigest(), "duration_s": round(duration, 4),
            "channels": lc.channels_from_visemes(vis, lc.jaw_channel(vis, led)), "rms": [round(r, 5) for r in rms],
            "words": words, "dropped_chars": dropped,
            "segments": [{"viseme": v, "start_s": round(a, 3), "end_s": round(b, 3)} for v, a, b in segs]}


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--in", dest="inp", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--revision", required=True)
    p.add_argument("--fps", type=int, default=24)
    p.add_argument("--lead-frames", type=int, default=1)
    p.add_argument("--ctc-offset-s", type=float, default=0.0)
    args = p.parse_args()
    items = [json.loads(x) for x in Path(args.inp).read_text(encoding="utf-8").splitlines() if x.strip()]
    try:
        import epitran

        model, extractor, vocab = load_model(args.revision)
        epi = epitran.Epitran("hin-Deva")
    except Exception as exc:
        print(f"cannot load the aligner ({REPO_ID}@{args.revision}): {exc}", file=sys.stderr)
        return EXIT_CONFIG
    results = []
    for item in items:
        rec = {"line_id": item.get("line_id"), "json": item.get("out_json"), "sha256": None, "frames": None,
               "error": None}
        try:
            data = align_one(model, extractor, vocab, epi, item, args.fps, args.lead_frames, args.ctc_offset_s)
            out = Path(item["out_json"])
            out.parent.mkdir(parents=True, exist_ok=True)
            tmp = out.with_name(out.name + ".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, out)
            rec.update(sha256=hashlib.sha256(out.read_bytes()).hexdigest(), frames=len(data["channels"]["VIS_sil"]))
        except Exception as exc:
            rec["error"] = f"{type(exc).__name__}: {exc}"[:400]
            traceback.print_exc()
        results.append(rec)
    out = Path(args.out)
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in results), encoding="utf-8")
    os.replace(tmp, out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

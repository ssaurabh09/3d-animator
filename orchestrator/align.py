"""Alignment stage (spec §4.6, C§1 stage 8): run the align worker, then lipsync_qc on each lipsync/<line_id>.json."""

from __future__ import annotations

import json
import math
from pathlib import Path

from . import exitcodes
from .exitcodes import StageError
from .settings import REPO_ROOT, Settings
from .worker_runner import run_worker

GATES_FILE = REPO_ROOT / "config" / "quality_gates.yaml"


def align_lines(settings: Settings, items: list[dict], work_dir: Path) -> list[dict]:
    """items: {line_id, wav, text}. Writes <work_dir>/lipsync/<line_id>.json; returns worker results in order."""
    cfg = settings.section("align")
    lipsync = work_dir / "lipsync"
    jobs = [{"line_id": i["line_id"], "wav": str(Path(i["wav"]).resolve()), "text": i["text"],
             "out_json": str((lipsync / f"{i['line_id']}.json").resolve())} for i in items]
    return run_worker(cfg, jobs, work_dir, "align", "vakyansh",
                      extra_args=["--fps", str(cfg.get("fps", 24)), "--lead-frames", str(cfg.get("lead_frames", 1)),
                                  "--ctc-offset-s", str(cfg.get("ctc_offset_s", 0.0))])


def _pearson(a: list[float], b: list[float]) -> float:
    n = min(len(a), len(b))
    if n < 3:
        return 0.0
    a, b = a[:n], b[:n]
    ma, mb = sum(a) / n, sum(b) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    va, vb = sum((x - ma) ** 2 for x in a), sum((y - mb) ** 2 for y in b)
    return cov / math.sqrt(va * vb) if va > 0 and vb > 0 else 0.0


def lipsync_qc(data: dict, gates: dict) -> list[dict]:
    """C§1 check records for one lipsync JSON (spec §10 lipsync_qc)."""
    fps, lead, ch = data["fps"], data["lead_frames"], data["channels"]
    n = len(ch["VIS_sil"])
    checks = []

    def add(cid, ok, value, threshold, detail):
        checks.append({"id": cid, "status": "pass" if ok else "fail", "value": value, "threshold": threshold,
                       "detail": detail})

    pps = [s for s in data.get("segments", []) if s["viseme"] == "PP"]
    closed = [s for s in pps if max(ch["VIS_PP"][max(0, round(s["start_s"] * fps) - lead - 1):
                                                 min(n, round(s["end_s"] * fps) + 1)] or [0]) >= 0.9]
    frac = len(closed) / len(pps) if pps else 1.0
    add("bilabial_closure", frac >= gates.get("bilabial_closure_min", 1.0), round(frac, 3),
        gates.get("bilabial_closure_min", 1.0), f"{len(closed)}/{len(pps)} प/ब/म closures reach 0.9")
    short = [w["word"] for w in data.get("words", []) if (w["end_s"] - w["start_s"]) * fps < gates.get("min_word_frames", 2)]
    add("word_frames", not short, len(short), 0, f"words shorter than {gates.get('min_word_frames', 2)} frames: {short}")
    low = [w["word"] for w in data.get("words", []) if w["mean_logp"] < gates.get("min_word_logp", -3.0)]
    add("word_alignment", not low, len(low), gates.get("min_word_logp", -3.0),
        f"words the aligner barely hears (mispronounced or wrong text): {low}")
    rms, jaw, span = data.get("rms", []), ch["JAW_open"], int(gates.get("jaw_lag_search_frames", 6))
    r_at = {lag: (_pearson(jaw[:max(0, n - lag)], rms[lag:]) if lag >= 0 else _pearson(jaw[-lag:], rms))
            for lag in range(-span, span + 1)}
    best_lag = max(r_at, key=r_at.get)
    in_window = max(r_at[lag] for lag in range(lead - 1, lead + 2))
    add("jaw_rms_r", in_window >= gates.get("jaw_rms_r_min", 0.2), round(in_window, 3), gates.get("jaw_rms_r_min", 0.2),
        "jaw opening follows loudness within the lead ±1 frame (Hindi nasals are loud with closed lips, so r is modest)")
    add("jaw_sync", abs(best_lag - lead) <= 1, best_lag, [lead - 1, lead + 1],
        f"correlation peaks at lag {best_lag} frames (searched ±{span}); outside the lead ±1 = audio and mouth drift")
    vis = [k for k in ch if k.startswith("VIS_")]
    dom = [max(vis, key=lambda k: ch[k][f]) for f in range(n)]
    rate = sum(1 for a, b in zip(dom, dom[1:]) if a != b) / max(data.get("duration_s") or n / fps, 1e-6)
    add("viseme_rate", rate <= gates.get("max_changes_per_s", 12), round(rate, 2), gates.get("max_changes_per_s", 12),
        "dominant mouth-shape changes per second (above this the mouth chatters)")
    return checks


def run_lipsync_qc(work_dir: Path, line_ids: list[str], gates: dict | None = None) -> dict:
    """Write qc/lipsync_qc.json for the given lines; returns it (status fail if any line fails)."""
    import yaml

    gates = gates if gates is not None else (yaml.safe_load(GATES_FILE.read_text(encoding="utf-8")) or {})["lipsync"]
    checks = []
    for lid in line_ids:
        path = work_dir / "lipsync" / f"{lid}.json"
        if not path.is_file():
            raise StageError(f"lipsync JSON missing for line {lid}: {path}", exitcodes.QC_FAIL)
        for c in lipsync_qc(json.loads(path.read_text(encoding="utf-8")), gates):
            checks.append({**c, "id": f"{lid}.{c['id']}"})
    qc = {"stage": "lipsync_qc", "format": None, "status": "fail" if any(c["status"] == "fail" for c in checks)
          else "pass", "checks": checks, "tool_versions": {}}
    out = work_dir / "qc" / "lipsync_qc.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_text(json.dumps(qc, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(out)
    return qc

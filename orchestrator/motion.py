"""Generated body motion (decision #44): a scene's segments -> prompt blocks -> one continuous BVH take -> retargeted
onto the character's rig as a single action.

motion_blocks(segments, fps, ...) is pure (tested); generate_take(...) runs the SprongMotion worker and the
retargeter. Kimodo replaces the worker on the LOQ; the blocks, BVH and retarget stay the same.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import yaml

from . import exitcodes
from .blender_runner import run_blender
from .character_check import _sha256
from .exitcodes import StageError
from .settings import REPO_ROOT, Settings

PROMPTS_FILE = REPO_ROOT / "config" / "motion_prompts.yaml"
MAPS_DIR = REPO_ROOT / "maps"


def load_prompts(path: Path = PROMPTS_FILE) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def prompt_for(kind: str, key: str, emotion: str, prompts: dict) -> str:
    if kind == "gesture":
        p = (prompts.get("gestures") or {}).get(key)
    else:
        table = prompts.get(kind) or {}
        p = table.get(emotion) or table.get("neutral")
    if not p:
        raise StageError(f"No motion prompt for {kind} {key!r} in {PROMPTS_FILE.name}", exitcodes.INVALID_INPUT)
    return p


def motion_blocks(segments: list[dict], fps: int, max_s: float, min_s: float, seed: int) -> list[dict]:
    """segments [{prompt, frames}] covering the scene back to back -> blocks [{seconds, seed, prompt}] whose seconds
    sum exactly to the scene. Long segments are split into near-equal pieces of at most max_s; a too-short segment
    is merged into its neighbour (the model needs at least min_s per block)."""
    merged: list[dict] = []
    carry = 0
    for s in segments:
        f = s["frames"] + carry
        carry = 0
        if f <= 0:
            continue
        if f / fps < min_s:
            if merged:
                merged[-1]["frames"] += f
            else:
                carry = f
            continue
        merged.append({"prompt": s["prompt"], "frames": f})
    if carry:
        merged.append({"prompt": segments[-1]["prompt"], "frames": carry})
    blocks = []
    for s in merged:
        k = max(1, -(-s["frames"] // int(max_s * fps)))
        base, extra = divmod(s["frames"], k)
        for i in range(k):
            f = base + (1 if i < extra else 0)
            blocks.append({"seconds": f / fps, "seed": (seed + len(blocks)) % (2 ** 31), "prompt": s["prompt"]})
    return blocks


def _worker(settings: Settings) -> tuple[Path, Path]:
    cfg = settings.section("motion")
    binary, model = REPO_ROOT / cfg["sprong_bin"], REPO_ROOT / cfg["sprong_model"]
    if not binary.is_file() or not model.is_file():
        raise StageError(f"SprongMotion is not installed ({binary}, {model}); see HANDOFF.md 'motion' setup",
                         exitcodes.CONFIG)
    if _sha256(model) != cfg["sprong_model_sha256"]:
        raise StageError(f"{model.name} does not match motion.sprong_model_sha256", exitcodes.CONFIG)
    return binary, model


def generate_take(settings: Settings, blocks: list[dict], character: dict, work: Path, name: str) -> dict:
    """Blocks -> work/<name>.bvh -> work/<name>.blend holding action BODY-<name>__v1 on the character's rig."""
    return generate_takes(settings, [{"name": name, "blocks": blocks}], character, work, name)[0]


def generate_takes(settings: Settings, takes: list[dict], character: dict, work: Path, library: str) -> list[dict]:
    """Each take [{name, blocks}] -> work/<name>.bvh; all are retargeted in one Blender run into work/<library>.blend
    (actions BODY-<name>__v1). Returns one record per take, in order."""
    binary, model = _worker(settings)
    cfg = settings.section("motion")
    work.mkdir(parents=True, exist_ok=True)
    logs = work / "logs"
    logs.mkdir(exist_ok=True)
    rig = Path(character["rig"]["retarget_map"]).stem.split("__", 1)[1]
    rmap = MAPS_DIR / f"sprongmotion__{rig}.json"
    if not rmap.is_file():
        raise StageError(f"No SprongMotion map for rig {rig}: {rmap}", exitcodes.CONFIG)
    clips = []
    for t in takes:
        name = t["name"]
        tsv, bvh = work / f"{name}.tsv", work / f"{name}.bvh"
        tsv.write_text("".join(f"{b['seconds']:.4f}\t{b['seed']}\t{b['prompt']}\n" for b in t["blocks"]), "utf-8")
        try:
            proc = subprocess.run([str(binary), str(model), str(tsv), str(bvh)], capture_output=True, text=True,
                                  timeout=int(cfg.get("timeout_s", 300)))
        except subprocess.TimeoutExpired as exc:
            raise StageError(f"motion worker timed out ({name})", exitcodes.TRANSIENT) from exc
        (logs / f"{name}.motion.stdout.log").write_text(proc.stdout, encoding="utf-8")
        (logs / f"{name}.motion.stderr.log").write_text(proc.stderr, encoding="utf-8")
        if proc.returncode != 0:
            code = proc.returncode if proc.returncode in (exitcodes.CONFIG, exitcodes.QC_FAIL) else exitcodes.QC_FAIL
            raise StageError(f"motion worker failed for {name}: {proc.stderr.strip()[:300]}", code)
        clip = {"action_id": name, "variant": 1, "fbx": str(bvh), "map": str(rmap)}
        if t.get("seat"):
            clip["seat"] = t["seat"]
        clips.append(clip)
    clips_json = work / f"{library}_clips.json"
    clips_json.write_text(json.dumps(clips), "utf-8")
    report_path, lib = work / f"{library}_retarget.json", work / f"{library}.blend"
    run_blender(settings, "retarget.py", ["--map", rmap, "--clips", clips_json, "--out-library", lib, "--report",
                                          report_path], log_dir=logs, name=f"retarget_{library}",
                blend_file=REPO_ROOT / character["blend"])
    rep = json.loads(report_path.read_text(encoding="utf-8"))
    max_err = float(settings.section("animation").get("max_error_deg", 1.0))
    by_id = {c["action_id"]: c for c in rep.get("clips") or []}
    out = []
    for t in takes:
        clip = by_id.get(t["name"], {})
        if rep.get("errors") or clip.get("error") or clip.get("max_error_deg", 99) > max_err:
            raise StageError(f"retarget of {t['name']} failed: "
                             f"{rep.get('errors') or clip.get('error') or clip.get('max_error_deg')}", exitcodes.QC_FAIL)
        out.append({"name": t["name"], "library": str(lib), "action": f"BODY-{t['name']}__v1", "frames": clip["frames"],
                    "bvh": str(work / f"{t['name']}.bvh"), "max_error_deg": clip["max_error_deg"],
                    "sit": clip.get("sit"), "collision_frames": clip.get("collision_frames", 0)})
    return out

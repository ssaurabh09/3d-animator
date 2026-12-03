"""Sets (spec §7.7): build a set .blend from a kit layout and register it.

make_set(settings, environment_id) -> report. Reads config/sets/<id>.yaml and the kit zip it names; writes
assets/environments/<id>/<id>.blend, config/registry/environments/<id>.yaml, a licence entry and
workspace/sets/<id>/ (layout.json, report, preview, logs).
"""

from __future__ import annotations

import json
import math
import random
from pathlib import Path

import yaml

from . import exitcodes
from .blender_runner import run_blender
from .certify_character import record_licence
from .character_check import _safe_extract, _sha256
from .exitcodes import StageError
from .settings import REPO_ROOT, Settings

SETS_DIR = REPO_ROOT / "config" / "sets"
ENV_REGISTRY_DIR = REPO_ROOT / "config" / "registry" / "environments"
LICENCES_FILE = REPO_ROOT / "config" / "licences.yaml"


def scatter(cfg: dict) -> list[list]:
    """Seeded small-plant placements in a ring around the stage, avoiding spot_A and the path."""
    rng = random.Random(int(cfg["seed"]))
    r0, r1 = cfg["radius_m"]
    clear, path = float(cfg["keep_clear_m"]), cfg.get("keep_clear_path")
    out = []
    while len(out) < int(cfg["count"]):
        r, a = math.sqrt(rng.uniform(r0 * r0, r1 * r1)), rng.uniform(0, 2 * math.pi)
        x, y = r * math.cos(a), r * math.sin(a)
        piece, scale = rng.choice(cfg["pieces"])
        rot, k = rng.uniform(0, 360), rng.uniform(0.8, 1.2)
        if math.hypot(x, y) < clear:
            continue
        if path and abs(x - path["x"]) < path["half_width_m"] and path["y"][0] <= y <= path["y"][1]:
            continue
        out.append([piece, round(x, 3), round(y, 3), round(rot, 1), round(scale * k, 3)])
    return out


def load_layout(environment_id: str) -> tuple[Path, dict]:
    path = SETS_DIR / f"{environment_id}.yaml"
    if not path.is_file():
        raise StageError(f"No set layout {path}", exitcodes.USAGE)
    cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if cfg.get("environment_id") != environment_id:
        raise StageError(f"{path.name}: environment_id must be {environment_id!r}", exitcodes.INVALID_INPUT)
    for row in cfg.get("pieces", []):
        if len(row) != 5 or not isinstance(row[0], str):
            raise StageError(f"{path.name}: piece rows are [name, x, y, rot_z_deg, scale], got {row!r}",
                             exitcodes.INVALID_INPUT)
    return path, cfg


def make_set(settings: Settings, environment_id: str) -> dict:
    path, cfg = load_layout(environment_id)
    zpath = REPO_ROOT / cfg["kit"]["zip"]
    if not zpath.is_file():
        raise StageError(f"Kit zip missing: {zpath} (named in {path.name})", exitcodes.INVALID_INPUT)
    work = settings.workspace_dir / "sets" / environment_id
    kit_root = settings.workspace_dir / "sets" / "_kits" / cfg["source"]
    folder = cfg["kit"]["folder"]
    if not any(kit_root.rglob("*.gltf")):
        _safe_extract(zpath, kit_root, settings.section("character_check"), {}, prefix=folder)
    kit_dirs = {p.parent for p in kit_root.rglob("*.gltf")}
    if len(kit_dirs) != 1:
        raise StageError(f"{zpath.name}: expected one folder of glTF pieces under {folder}, found {len(kit_dirs)}",
                         exitcodes.INVALID_INPUT)
    kit_dir = kit_dirs.pop()
    placements = list(cfg.get("pieces", [])) + (scatter(cfg["scatter"]) if cfg.get("scatter") else [])
    missing = sorted({p[0] for p in placements if not (kit_dir / f"{p[0]}.gltf").is_file()})
    if missing:
        raise StageError(f"{path.name}: pieces not in the kit: {missing}", exitcodes.INVALID_INPUT)
    work.mkdir(parents=True, exist_ok=True)
    layout = {"environment_id": environment_id, "kit_dir": str(kit_dir), "ground": cfg["ground"], "sky": cfg["sky"],
              "lighting_presets": cfg["lighting_presets"], "markers": cfg["markers"], "placements": placements,
              "max_texture_px": int(settings.section("certify").get("max_texture_px", 2048))}
    (work / "layout.json").write_text(json.dumps(layout, indent=1), encoding="utf-8")
    dest = settings.assets_dir / "environments" / environment_id / f"{environment_id}.blend"
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.stem + ".tmp.blend")
    report_path = work / "make_set_report.json"
    run_blender(settings, "make_set.py", ["--layout", work / "layout.json", "--out", tmp, "--report", report_path],
                log_dir=work / "logs", name="make_set", timeout_s=int(settings.section("blender").get("timeout_s", 3600)))
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if report["errors"]:
        raise StageError(f"make-set {environment_id} failed: {'; '.join(report['errors'])} (logs: {work / 'logs'})",
                         exitcodes.QC_FAIL)
    tmp.replace(dest)
    sha = _sha256(dest)
    entry = {"environment_id": environment_id, "title": cfg.get("title", environment_id),
             "blend": str(dest.relative_to(REPO_ROOT)) if dest.is_relative_to(REPO_ROOT) else str(dest),
             "sha256": sha, "collection": f"SET-{environment_id}", "markers": cfg["markers"],
             "seats": report.get("seats", {}),
             "lighting_presets": sorted(cfg["lighting_presets"]), "lighting": cfg["lighting_presets"],
             "scatter_seed": (cfg.get("scatter") or {}).get("seed"), "pieces": report["pieces"],
             "faces": report["faces"], "licence": cfg["licence"], "source": cfg["source"]}
    ENV_REGISTRY_DIR.mkdir(parents=True, exist_ok=True)
    reg = ENV_REGISTRY_DIR / f"{environment_id}.yaml"
    reg_tmp = reg.with_suffix(".yaml.tmp")
    reg_tmp.write_text("# Generated by make-set (spec §7.7). Edit config/sets/<id>.yaml and rebuild instead.\n"
                       + yaml.safe_dump(entry, allow_unicode=True, sort_keys=False), encoding="utf-8")
    reg_tmp.replace(reg)
    record_licence(LICENCES_FILE, environment_id, {"licence": cfg["licence"], "source": cfg["source"],
                                                   "sha256": sha, "modified": True})
    return {**report, "blend": str(dest), "registry": str(reg), "sha256": sha}

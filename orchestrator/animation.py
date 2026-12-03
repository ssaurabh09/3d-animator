"""Body clip library (spec §7.6): retarget the user's Mixamo FBX downloads onto a certified character's rig.

retarget_clips(settings, character_id) -> report. Reads config/registry/characters/<id>.yaml (blend, rig, retarget
map) and assets/raw/mixamo/*.fbx; writes assets/animations/<rig>/body_library.blend, the catalog
config/registry/actions.yaml and workspace/animations/<id>/ (report, contact sheet, logs).
"""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from pathlib import Path

import yaml

from . import exitcodes
from .blender_runner import run_blender
from .character_check import _sha256
from .exitcodes import StageError
from .settings import REPO_ROOT, Settings

REGISTRY_DIR = REPO_ROOT / "config" / "registry" / "characters"
CATALOG_FILE = REPO_ROOT / "config" / "registry" / "actions.yaml"
CLIP_SOURCES_DIR = REPO_ROOT / "config" / "clip_sources"
MAPS_DIR = REPO_ROOT / "maps"
FILE_RE = re.compile(r"([a-z][a-z0-9_]*?)(?:_([a-z]))?")  # talk_b -> (talk, b); idle_happy stays one id
VARIANT_SUFFIX = {"talk"}  # ids whose last _<letter> is a variant, per docs/MIXAMO_CLIPS.md
SITTING = ("sit_idle", "sit_talk", "stand_to_sit", "sit_to_stand")
FBX_MAGIC = b"Kaydara FBX Binary"
MIXAMO_LICENCE = "Mixamo (Adobe): commercial use allowed; no redistribution of raw files; no ML training"


def parse_clip_name(stem: str) -> tuple[str, int]:
    """'talk_b' -> ('talk', 2); 'idle_happy' -> ('idle_happy', 1)."""
    m = FILE_RE.fullmatch(stem)
    if not m:
        raise StageError(f"clip file {stem!r}: use lowercase names from docs/MIXAMO_CLIPS.md", exitcodes.INVALID_INPUT)
    base, letter = m.group(1), m.group(2)
    if letter and base in VARIANT_SUFFIX:
        return base, ord(letter) - ord("a") + 1
    return stem, 1


def collect_clips(folder: Path, max_mb: int = 200) -> list[dict]:
    """Every *.fbx in folder, validated as binary FBX and size-limited (downloads are untrusted)."""
    if not folder.is_dir():
        raise StageError(f"No clip folder {folder}; download clips as docs/MIXAMO_CLIPS.md says", exitcodes.INVALID_INPUT)
    clips, problems = [], []
    for f in sorted(folder.glob("*.fbx")):
        if f.is_symlink() or not f.is_file():
            problems.append(f"{f.name}: not a regular file")
            continue
        if f.stat().st_size > max_mb * 1024 * 1024:
            problems.append(f"{f.name}: larger than {max_mb} MB")
            continue
        with f.open("rb") as fh:
            if not fh.read(len(FBX_MAGIC)) == FBX_MAGIC:
                problems.append(f"{f.name}: not a binary FBX (download with Format: FBX Binary)")
                continue
        action_id, variant = parse_clip_name(f.stem)
        clips.append({"action_id": action_id, "variant": variant, "fbx": str(f.resolve()), "file": f.name})
    if problems:
        raise StageError("Bad clip files: " + "; ".join(problems), exitcodes.INVALID_INPUT)
    if not clips:
        raise StageError(f"No .fbx clips in {folder}", exitcodes.INVALID_INPUT)
    return clips


def collect_pack_clips(settings: Settings, rig: str, work: Path, max_mb: int) -> list[dict]:
    """Clips listed in config/clip_sources/*.yaml, extracted from the user's packs in assets/raw/<source>/. Only the
    exact listed zip members are read (no traversal, size-limited); a source whose zip or map is missing is skipped."""
    import zipfile

    clips = []
    for cfg_path in sorted(CLIP_SOURCES_DIR.glob("*.yaml")):
        cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
        source = cfg["source"]
        rmap = MAPS_DIR / f"{source}__{rig}.json"
        if not rmap.is_file():
            continue
        files = {}
        for key, f in cfg["files"].items():
            zpath = settings.assets_dir / "raw" / source / f["zip"]
            if not zpath.is_file():
                continue
            member = f["member"]
            if member.startswith("/") or ".." in Path(member).parts:
                raise StageError(f"{cfg_path.name}: unsafe member path {member!r}", exitcodes.CONFIG)
            out = work / "packs" / source / Path(member).name
            with zipfile.ZipFile(zpath) as zf:
                info = zf.getinfo(member)
                if info.file_size > max_mb * 1024 * 1024:
                    raise StageError(f"{zpath.name}: {member} is larger than {max_mb} MB", exitcodes.INVALID_INPUT)
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(zf.read(member))
            files[key] = out
        for key, action, action_id, variant, posture in cfg["clips"]:
            if not isinstance(action, str) or not isinstance(action_id, str):
                raise StageError(f"{cfg_path.name}: action names must be text, got {action!r} / {action_id!r} "
                                 "(quote words like Yes, No, On, Off: YAML reads them as booleans)", exitcodes.CONFIG)
            if key in files:
                clips.append({"action_id": action_id, "variant": int(variant), "fbx": str(files[key]),
                              "source_action": action, "map": str(rmap), "file": f"{files[key].name}:{action}",
                              "source": source, "licence": cfg["licence"], "posture": posture})
    return clips


def load_character(character_id: str) -> dict:
    path = REGISTRY_DIR / f"{character_id}.yaml"
    if not path.is_file():
        raise StageError(f"{character_id} is not certified (no {path})", exitcodes.INVALID_INPUT)
    entry = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not (entry.get("rig") or {}).get("retarget_map"):
        raise StageError(f"{character_id}: registry has no rig.retarget_map (set retarget_map in its face map and "
                         "re-certify)", exitcodes.CONFIG)
    return entry


def update_catalog(path: Path, rig: str, library: Path, sha: str, clips: list[dict]) -> None:
    """Replace this rig's entries in actions.yaml with the new clips; other rigs' entries are kept."""
    data = (yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else None) or {}
    actions = [a for a in data.get("actions", []) if a.get("rig") != rig]
    for c in clips:
        actions.append({"action_id": c["action_id"], "variant": c["variant"], "rig": rig, "action": c["action"],
                        "library": str(library.relative_to(REPO_ROOT)) if library.is_relative_to(REPO_ROOT)
                        else str(library), "library_sha256": sha, "frames": c["frames"],
                        "duration_s": c["duration_s"],
                        "posture": c.get("posture") or ("sit" if c["action_id"] in SITTING else "stand"),
                        "loopable": bool(c.get("loopable")), "source": c.get("source", "mixamo"),
                        "source_file": c["file"], "licence": c.get("licence", MIXAMO_LICENCE),
                        "max_error_deg": c["max_error_deg"]})
    actions.sort(key=lambda a: (a["rig"], a["action_id"], a["variant"]))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("# Body clip catalog (spec §7.6), generated by retarget-clips. One entry per rig x action x variant.\n"
                   + yaml.safe_dump({"actions": actions}, allow_unicode=True, sort_keys=False), encoding="utf-8")
    tmp.replace(path)


def retarget_clips(settings: Settings, character_id: str) -> dict:
    entry = load_character(character_id)
    cfg = settings.section("animation")
    rmap_path = REPO_ROOT / entry["rig"]["retarget_map"]
    rmap = json.loads(rmap_path.read_text(encoding="utf-8"))
    rig = rmap["target_rig"]
    max_mb = int(cfg.get("max_clip_mb", 200))
    mixamo_dir = settings.assets_dir / "raw" / "mixamo"
    clips = collect_clips(mixamo_dir, max_mb) if any(mixamo_dir.glob("*.fbx")) else []
    for c in clips:
        c.update(map=str(rmap_path), source="mixamo", licence=MIXAMO_LICENCE)
    work = settings.workspace_dir / "animations" / character_id
    clips += collect_pack_clips(settings, rig, work, max_mb)
    if not clips:
        raise StageError("No clips: add Mixamo FBX files to assets/raw/mixamo/ or packs to assets/raw/quaternius/",
                         exitcodes.INVALID_INPUT)
    keys = [(c["action_id"], c["variant"]) for c in clips]
    dupes = sorted({k for k in keys if keys.count(k) > 1})
    if dupes:
        raise StageError(f"Two clips claim the same action and variant: {dupes}", exitcodes.INVALID_INPUT)
    blend = REPO_ROOT / entry["blend"]
    if not blend.is_file() or _sha256(blend) != entry["blend_sha256"]:
        raise StageError(f"{blend} is missing or differs from its registry sha256; re-certify {character_id}",
                         exitcodes.CONFIG)
    shutil.rmtree(work / "tiles", ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)
    clips_json, report_path = work / "clips.json", work / "retarget_report.json"
    clips_json.write_text(json.dumps(clips, ensure_ascii=False, indent=1), encoding="utf-8")
    report_path.unlink(missing_ok=True)
    library = settings.assets_dir / "animations" / rig / "body_library.blend"
    library.parent.mkdir(parents=True, exist_ok=True)
    run_blender(settings, "retarget.py", ["--map", rmap_path, "--clips", clips_json, "--out-library", library,
                                          "--report", report_path, "--sheet-dir", work / "tiles"],
                log_dir=work / "logs", name="retarget", blend_file=blend, allow_autoexec=False,
                timeout_s=int(cfg.get("timeout_s", 3600)))
    if not report_path.is_file():
        raise StageError(f"retarget.py wrote no report; see {work / 'logs'}", exitcodes.INTERNAL)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if report["errors"]:
        raise StageError("Retarget failed: " + "; ".join(report["errors"]), exitcodes.QC_FAIL)
    max_err = float(cfg.get("max_error_deg", 1.0))
    by_key = {(c["action_id"], c["variant"]): c for c in clips}
    good, bad = [], []
    for r in report["clips"]:
        meta = by_key[(r["action_id"], r["variant"])]
        r.update({k: meta[k] for k in ("file", "source", "licence") if k in meta})
        r.setdefault("posture", meta.get("posture"))
        (bad if r["error"] or r["max_error_deg"] > max_err else good).append(r)
    if good:
        update_catalog(CATALOG_FILE, rig, library, _sha256(library), good)
    if report.get("sheet_tiles"):
        _tile(settings, report["sheet_tiles"], work / "contact_sheet.png")
        report["contact_sheet"] = str(work / "contact_sheet.png")
    report.update(character_id=character_id, rig=rig, good=len(good), bad=[
        {"file": r["file"], "error": r["error"], "max_error_deg": r.get("max_error_deg")} for r in bad])
    return report


def _tile(settings: Settings, tiles: list[str], out: Path) -> None:
    rows = math.ceil(len(tiles) / 9)
    tmp = out.with_name(out.stem + ".tmp.png")
    subprocess.run([str(settings.ffmpeg_bin), "-v", "error", "-y", "-pattern_type", "glob", "-i", "*.png",
                    "-vf", f"tile=9x{rows}", "-frames:v", "1", str(tmp)],
                   cwd=Path(tiles[0]).parent, check=True, capture_output=True, timeout=120)
    tmp.replace(out)

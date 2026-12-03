"""certify-character (spec §7.4), face step: a checked A/B .blend with a bone face gets its FACE-* pose actions.

Inputs: assets/incoming/<name>/ (must have passed check-character, unchanged since) and config/face_maps/<map>.yaml.
Outputs in workspace/certify/<name>/: <name>_certified.blend, face_report.json, contact_sheet.png, logs/.
Normalize, skeleton, extras, look and registry (§7.4 steps 2, 3, 5, 6, 8) are later P1 work.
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
from .character_check import _sha256, face_names
from .exitcodes import StageError
from .settings import REPO_ROOT, Settings

FACE_MAPS_DIR = REPO_ROOT / "config" / "face_maps"
REGISTRY_DIR = REPO_ROOT / "config" / "registry" / "characters"
LICENCES_FILE = REPO_ROOT / "config" / "licences.yaml"
CERTIFIABLE_TIERS = ("A", "B")
CHARACTER_ID_RE = re.compile(r"[a-z][a-z0-9]*_(dl|rain|snow|mpfb)_v[0-9]+")  # spec §7.4 step 8


def _vec3(value, where: str) -> list[float]:
    if (not isinstance(value, list) or len(value) != 3
            or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in value)):
        raise StageError(f"{where}: expected 3 numbers, got {value!r}", exitcodes.INVALID_INPUT)
    return [float(v) for v in value]


def load_face_map(path: Path) -> dict:
    """Read and validate a face map: pose_actions only, exactly the §7.5 channels, loc/rot as 3 numbers."""
    if not path.is_file():
        raise StageError(f"Face map not found: {path}", exitcodes.CONFIG)
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if data.get("face_type") != "pose_actions":
        raise StageError(f"{path.name}: face_type must be 'pose_actions' (shape_keys faces are not built yet)",
                         exitcodes.INVALID_INPUT)
    if not isinstance(data.get("armature"), str) or not data["armature"]:
        raise StageError(f"{path.name}: set 'armature' to the rig object's name", exitcodes.INVALID_INPUT)
    sheet = data.get("contact_sheet") or {}
    _vec3(sheet.get("center"), f"{path.name}: contact_sheet.center")
    if not isinstance(sheet.get("ortho_scale"), (int, float)) or sheet["ortho_scale"] <= 0:
        raise StageError(f"{path.name}: contact_sheet.ortho_scale must be a positive number", exitcodes.INVALID_INPUT)
    channels = data.get("channels") or {}
    missing = [c for c in face_names.FACE_CHANNELS if c not in channels]
    extra = [c for c in channels if c not in face_names.FACE_CHANNELS]
    if missing or extra:
        raise StageError(f"{path.name}: channels must be exactly the spec §7.5 list; missing {missing}, "
                         f"unknown {extra}", exitcodes.INVALID_INPUT)
    clean = {}
    for ch in face_names.FACE_CHANNELS:
        pose = channels[ch] or {}
        if not isinstance(pose, dict):
            raise StageError(f"{path.name}: {ch} must map bone names to {{loc, rot}}", exitcodes.INVALID_INPUT)
        clean[ch] = {}
        for bone, tr in pose.items():
            if not isinstance(tr, dict) or not tr or set(tr) - {"loc", "rot"}:
                raise StageError(f"{path.name}: {ch}.{bone} needs only 'loc' and/or 'rot'", exitcodes.INVALID_INPUT)
            clean[ch][str(bone)] = {k: _vec3(v, f"{path.name}: {ch}.{bone}.{k}") for k, v in tr.items()}
    extras = data.get("extras")
    if extras is not None:
        _check_extras(extras, path.name)
    return {**data, "channels": clean}


def _check_extras(ex: dict, where: str) -> None:
    def bad(msg: str) -> StageError:
        return StageError(f"{where}: extras.{msg}", exitcodes.INVALID_INPUT)

    for key in ("head_bone", "head_deform_bone"):
        if not isinstance(ex.get(key), str) or not ex[key]:
            raise bad(f"{key} must be a bone name")
    eyes = ex.get("eye_bones")
    if not isinstance(eyes, list) or not eyes or not all(isinstance(b, str) and b for b in eyes):
        raise bad("eye_bones must list the eye bones")
    if not isinstance(ex.get("hand_bones"), dict) or set(ex["hand_bones"]) != {"L", "R"}:
        raise bad("hand_bones must be {L: <bone>, R: <bone>}")
    for key in ("gaze_limits_deg", "head_limits_deg"):
        lim = ex.get(key) or {}
        if not all(isinstance(lim.get(a), (int, float)) and 0 < lim[a] < 90 for a in ("yaw", "pitch")):
            raise bad(f"{key} needs yaw and pitch between 0 and 90")
    inf = ex.get("head_aim_influence", 0.6)
    if not isinstance(inf, (int, float)) or not 0 < inf <= 1:
        raise bad("head_aim_influence must be in (0, 1]")


def _checked_blend(settings: Settings, name: str) -> tuple[Path, dict]:
    """The intake .blend and its check report; it must be tier A/B and byte-identical to what was checked."""
    intake = settings.incoming_dir / name
    blends = sorted(p for p in intake.glob("*.blend") if p.is_file()) if intake.is_dir() else []
    if len(blends) != 1:
        raise StageError(f"{intake} must hold exactly one .blend to certify (found {len(blends)})",
                         exitcodes.INVALID_INPUT)
    report_path = settings.workspace_dir / "character_checks" / name / "report.json"
    if not report_path.is_file():
        raise StageError(f"No check report for '{name}'. Run: check-character {intake}", exitcodes.INVALID_INPUT)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if report.get("final_tier") not in CERTIFIABLE_TIERS:
        raise StageError(f"'{name}' graded {report.get('final_tier')}; only {'/'.join(CERTIFIABLE_TIERS)} can be "
                         f"certified (see {report_path})", exitcodes.INVALID_INPUT)
    page = next((c for c in report.get("checks") or [] if c.get("id") == "licence_page"), {})
    if page.get("status") != "pass":  # decision #15: a licence screenshot is required at certification
        raise StageError(f"'{name}' has no licence-page screenshot. Save one as {intake / 'licence_page.png'} "
                         f"(or .jpg/.pdf), then re-run: check-character {intake}", exitcodes.INVALID_INPUT)
    sha = _sha256(blends[0])
    if (report.get("sha256") or {}).get(blends[0].name) != sha:
        raise StageError(f"{blends[0].name} changed since it was checked. Re-run: check-character {intake}",
                         exitcodes.INVALID_INPUT)
    facts_path = Path(report.get("facts_file") or report_path.with_name("facts.json"))
    facts = json.loads(facts_path.read_text(encoding="utf-8")) if facts_path.is_file() else {}
    best = max(facts.get("armatures") or [{}], key=lambda a: (a.get("humanoid") or {}).get("score", 0))
    return blends[0], {**report, "blend_sha256": sha, "rig_type": best.get("rig_type")}


def _tile_sheet(settings: Settings, tiles: list[str], out: Path) -> None:
    tile_dir = Path(tiles[0]).parent
    cols = 6
    rows = math.ceil(len(tiles) / cols)
    tmp = out.with_name(out.stem + ".tmp.png")
    subprocess.run([str(settings.ffmpeg_bin), "-v", "error", "-y", "-pattern_type", "glob", "-i", "*.png",
                    "-vf", f"tile={cols}x{rows}", "-frames:v", "1", str(tmp)],
                   cwd=tile_dir, check=True, capture_output=True, timeout=120)
    tmp.replace(out)


def certify(settings: Settings, name: str, face_map: str, character_id: str, name_hi: str) -> dict:
    if not CHARACTER_ID_RE.fullmatch(character_id):
        raise StageError(f"--id {character_id!r} must look like <name>_<dl|rain|snow|mpfb>_v<n>, e.g. meera_dl_v1",
                         exitcodes.USAGE)
    if not name_hi.strip() or not any("\u0900" <= ch <= "\u097f" for ch in name_hi):
        raise StageError(f"--name-hi {name_hi!r} must be the character's name in Devanagari, e.g. मीरा", exitcodes.USAGE)
    blend, check = _checked_blend(settings, name)
    fmap = load_face_map(FACE_MAPS_DIR / f"{face_map}.yaml")
    work = settings.workspace_dir / "certify" / name
    work.mkdir(parents=True, exist_ok=True)
    map_json = work / "face_map.json"
    map_json.write_text(json.dumps(fmap, indent=1), encoding="utf-8")
    report_path, out_blend, tiles_dir = work / "face_report.json", work / f"{name}_certified.blend", work / "tiles"
    report_path.unlink(missing_ok=True)
    shutil.rmtree(tiles_dir, ignore_errors=True)
    cfg = settings.section("certify")
    run_blender(settings, "certify.py",
                ["--map", map_json, "--out-blend", out_blend, "--report", report_path, "--sheet-dir", tiles_dir,
                 "--sheet-size", cfg.get("sheet_tile_px", 320),
                 "--strip-frames", cfg.get("face_strip_frames", 100000), "--prefix", f"CHR-{character_id}",
                 "--max-texture-px", cfg.get("max_texture_px", 2048),
                 "--feet-tolerance-m", cfg.get("feet_tolerance_m", 0.02)],
                log_dir=work / "logs", name="certify_face", blend_file=blend, allow_autoexec=False,
                timeout_s=int(cfg.get("timeout_s", 1800)))
    if not report_path.is_file():
        raise StageError(f"certify.py wrote no report; see {work / 'logs'}", exitcodes.INTERNAL)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if report["errors"]:
        raise StageError(f"Face build failed for '{name}' (fix {face_map}.yaml or the rig): "
                         + "; ".join(report["errors"][:5]), exitcodes.INVALID_INPUT)
    min_mm = float(cfg.get("min_channel_move_mm", 0.5))
    still = [ch for ch, r in report["channels"].items() if fmap["channels"][ch] and r["moved_mm"] < min_mm]
    if still or report.get("rest_moved_mm", 0) > min_mm:
        raise StageError(f"'{name}': channels {still} move the face < {min_mm} mm, or the face does not return to "
                         f"rest ({report.get('rest_moved_mm')} mm); check the bone axes in {face_map}.yaml",
                         exitcodes.QC_FAIL)
    if fmap.get("extras"):
        _check_contract(report["extras"]["checks"], fmap["extras"], cfg, name)
    sheet = work / "contact_sheet.png"
    _tile_sheet(settings, report["sheet_tiles"], sheet)
    report.update(name=name, character_id=character_id, face_map=face_map, blend=str(blend), blend_sha256=check["blend_sha256"],
                  tier=check["final_tier"], credit_line=check.get("credit_line"),
                  requires_autoexec=False, autoexec_texts=report["auto_run_texts"], contact_sheet=str(sheet))
    _write_atomic(report_path, json.dumps(report, ensure_ascii=False, indent=2))
    report["registry"] = str(register(settings, report, check, fmap, name_hi))
    return report


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def register(settings: Settings, report: dict, check: dict, fmap: dict, name_hi: str) -> Path:
    """S§7.4 step 8: copy the certified .blend into assets/characters/<id>/, write the registry entry and licence."""
    cid = report["character_id"]
    dest = settings.assets_dir / "characters" / cid / f"{cid}.blend"
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    shutil.copyfile(report["saved"], tmp)
    tmp.replace(dest)
    src, ex = check.get("source") or {}, report.get("extras") or {}
    entry = {
        "character_id": cid, "display_name_hi": name_hi, "status": "certified", "tier": report["tier"],
        "age_group": src.get("age_group"), "gender": src.get("gender"), "voice_id": None,  # set after the TTS bake-off
        "blend": str(dest.relative_to(settings.assets_dir.parent)) if dest.is_relative_to(settings.assets_dir.parent)
        else str(dest),
        "blend_sha256": _sha256(dest), "source_sha256": report["blend_sha256"],
        "collection": report["normalize"]["collection"], "armature": fmap["armature"],
        "rig": {"type": (check.get("rig_type") or "unknown"), "retarget_map": fmap.get("retarget_map")},  # S§7.6
        "face": {"type": fmap["face_type"], "map": report["face_map"], "action_prefix": "FACE-",
                 "channels": list(report["channels"])},
        "eye_target": ex.get("eye_target"), "head_target": ex.get("head_target"), "sockets": ex.get("sockets", {}),
        "heights_m": {**ex.get("heights_m", {}), "seated_eye": None},
        "render_settings": fmap.get("render_settings") or {}, "variants": [],
        "requires_autoexec": report["requires_autoexec"], "autoexec_texts": report["autoexec_texts"],
        "licence": {"canonical": (check.get("licence") or {}).get("canonical"), "credit_line": report["credit_line"],
                    "title": src.get("title"), "url": src.get("url"), "author": src.get("author")},
        "certified": {"blender_version": report["blender_version"], "checker_version": check.get("checker_version"),
                      "contract_checks": ex.get("checks")},
    }
    path = REGISTRY_DIR / f"{cid}.yaml"
    _write_atomic(path, "# Generated by certify-character (spec §7.4 step 8). Edit voice_id/variants by hand.\n"
                  + yaml.safe_dump(entry, allow_unicode=True, sort_keys=False))
    record_licence(LICENCES_FILE, cid, {"url": src.get("url"), "licence": entry["licence"]["canonical"],
                                        "attribution": report["credit_line"], "sha256": report["blend_sha256"],
                                        "modified": True})
    return path


def record_licence(path: Path, asset_id: str, info: dict) -> None:
    """Set assets.<asset_id> in licences.yaml, keeping the file's comments; `assets:` must be the last top-level key."""
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    start = next((i for i, ln in enumerate(lines) if ln.startswith("assets:")), None)
    if start is None or any(ln[:1].isalpha() for ln in lines[start + 1:]):
        raise StageError(f"{path}: 'assets:' must be the last top-level key", exitcodes.CONFIG)
    assets = (yaml.safe_load(text) or {}).get("assets") or {}
    assets[asset_id] = info
    body = yaml.safe_dump({"assets": assets}, allow_unicode=True, sort_keys=True)
    _write_atomic(path, "".join(lines[:start]) + body)


def _check_contract(checks: dict, ex: dict, cfg: dict, name: str) -> None:
    """Spec §7.5: the gaze reaches the addressee; head and eyes turn towards it and stay inside their limits."""
    tol = float(cfg.get("limit_tolerance_deg", 1.0))
    problems = []
    if checks["gaze_error_deg"] > float(cfg.get("gaze_max_error_deg", 5.0)):
        problems.append(f"gaze misses the target by {checks['gaze_error_deg']} deg")
    if checks.get("eye_rest_splay_deg", 0) > float(cfg.get("max_eye_splay_deg", 8.0)):
        problems.append(f"eyes splay {checks['eye_rest_splay_deg']} deg off a straight-ahead target at rest")
    if checks["head_yaw_inside_deg"] <= 0:
        problems.append("head does not turn towards a target inside its limits")
    if not 0 < checks["head_yaw_far_deg"] <= ex["head_limits_deg"]["yaw"] + tol:
        problems.append(f"head yaw {checks['head_yaw_far_deg']} deg breaks its {ex['head_limits_deg']['yaw']} deg limit")
    if not 0 < checks["eye_yaw_rel_head_far_deg"] <= ex["gaze_limits_deg"]["yaw"] + tol:
        problems.append(f"eye yaw {checks['eye_yaw_rel_head_far_deg']} deg breaks its "
                        f"{ex['gaze_limits_deg']['yaw']} deg limit")
    if problems:
        raise StageError(f"'{name}' fails the gaze/head contract: " + "; ".join(problems), exitcodes.QC_FAIL)

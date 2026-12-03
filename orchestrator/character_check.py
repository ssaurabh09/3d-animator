"""Grade downloaded characters for the cast (spec v2 §7.2-7.3, CONTRACTS.md C§4).

  A           lip-sync ready: humanoid rig + speech set + blink + eyes + brows + mouth interior
  B           usable after one-time automated face/rig setup by Claude Code
  C           limited (jaw-only, creature, or no face controls) - not for main speaking roles
  PENDING     technically graded, but the licence is not allowlisted (yet)
  FAIL        cannot be used (licence denied, import failed, missing images/libraries, too heavy)
  INCOMPLETE  Blender timed out or crashed - re-run
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import shutil
import stat
import traceback
import zipfile
import zlib
from pathlib import Path

import yaml

from . import exitcodes
from .blender_runner import ENGINE_DIR, check_blender, run_blender
from .exitcodes import StageError
from .licences import LicenceVerdict, check_source, credit_line, source_licence_text
from .settings import Settings

CHECKER_VERSION = "p0.2"
# Preference order: self-contained formats first, because a separate-texture FBX often loses its textures.
MODEL_EXTS = [".blend", ".glb", ".gltf", ".vrm", ".fbx", ".usdz", ".usdc", ".usd", ".usda", ".obj"]
TIER_ORDER = {"A": 3, "B": 2, "C": 1, "FAIL": 0}
NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,30}$")
VERSION_SUFFIX_RE = re.compile(r"_v\d+$")
DEFAULT_TIERS = {"a_min_speech": 10, "b_min_vrm": 4, "b_min_oculus": 5, "b_min_arkit_lip": 4, "b_min_cc": 5,
                 "b_min_face_bones": 10, "humanoid_min_slots": 14}


def _load_face_names():
    """blender_engine/face_names.py (no bpy): the name lists shared with the inspector (C§4.3)."""
    spec = importlib.util.spec_from_file_location("studio_face_names", ENGINE_DIR / "face_names.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


face_names = _load_face_names()

SOURCE_TEMPLATE = """# Fill this in from the download page and keep it next to the model.
# Quote any value that contains ': ' (common in titles), e.g. title: "Dadi: Old Indian Woman".
title: ""               # model title on the site
url: ""                 # page you downloaded it from
author: ""
licence: ""             # exactly as shown, e.g. CC0, CC Attribution, CC-BY-4.0, Royalty Free
# optional
age_group: ""           # child | teen | adult | elder
gender: ""              # female | male
intended_role: ""       # lead | supporting | extra
tags: []                # tags from the page (AI / fan-art / franchise tags fail the check)
notes: ""
"""


# --------------------------------------------------------------------------- archives
def _bad_zip(zip_path: Path, why: str) -> StageError:
    return StageError(f"Cannot use {zip_path.name}: {why}", exitcodes.INVALID_INPUT)


def _safe_extract(zip_path: Path, dest: Path, cfg: dict, budget: dict, prefix: str = "") -> None:
    """Extract an untrusted zip after checking every header (spec §2.5, C§4.4).

    Rejects absolute or '..' members, symlinks, encryption, more than max_members entries, more than
    max_unzipped_mb in total (shared through `budget` with nested archives), a member compressed more than
    max_ratio:1, or not enough free disk. Every problem is a StageError(INVALID_INPUT) for this item only.
    With `prefix`, only members whose path contains that folder (e.g. "glTF/") are checked and extracted.
    """
    max_bytes = int(cfg.get("max_unzipped_mb", 4096)) << 20
    max_members = int(cfg.get("max_members", 20000))
    max_ratio = float(cfg.get("max_ratio", 200))
    try:
        with zipfile.ZipFile(zip_path) as zf:
            infos = [i for i in zf.infolist() if not prefix or f"/{prefix}" in f"/{i.filename}"]
            budget["members"] = budget.get("members", 0) + len(infos)
            budget["bytes"] = budget.get("bytes", 0) + sum(i.file_size for i in infos)
            if budget["members"] > max_members:
                raise _bad_zip(zip_path, f"{budget['members']} entries (limit {max_members})")
            if budget["bytes"] > max_bytes:
                raise _bad_zip(zip_path, f"expands to {budget['bytes'] >> 20} MB (limit {max_bytes >> 20} MB)")
            dest.mkdir(parents=True, exist_ok=True)
            root = dest.resolve()
            for info in infos:
                name = info.filename
                target = (dest / name).resolve()
                if name.startswith(("/", "\\")) or (target != root and root not in target.parents):
                    raise _bad_zip(zip_path, f"unsafe path {name!r}")
                if stat.S_ISLNK(info.external_attr >> 16):
                    raise _bad_zip(zip_path, f"symlink entry {name!r}")
                if info.flag_bits & 0x1:
                    raise _bad_zip(zip_path, "password-protected; extract it yourself and check the folder")
                ratio = info.file_size / max(info.compress_size, 1)
                if info.file_size >= (1 << 20) and ratio > max_ratio:
                    raise _bad_zip(zip_path, f"{name!r} is compressed {ratio:.0f}:1 (limit {max_ratio:g}:1) "
                                             "- looks like a zip bomb")
            free = shutil.disk_usage(dest).free
            if budget["bytes"] > 0.8 * free:
                raise _bad_zip(zip_path, f"needs {budget['bytes'] >> 20} MB but only {free >> 20} MB are free")
            zf.extractall(dest, members=infos)
    except StageError:
        raise
    except (zipfile.BadZipFile, zipfile.LargeZipFile, RuntimeError, NotImplementedError, EOFError, OSError,
            zlib.error, ValueError) as exc:
        raise _bad_zip(zip_path, f"{type(exc).__name__}: {exc} (re-download it, or unzip it yourself)") from exc


def _is_zip(p: Path) -> bool:
    return p.is_file() and p.suffix.lower() == ".zip" and not p.name.startswith("._")


def _extract_all(zips: list[Path], extract: Path, cfg: dict) -> None:
    """Extract each zip into extract/<zip name>/, then any zip inside those once more (one nesting level)."""
    shutil.rmtree(extract, ignore_errors=True)
    budget: dict = {}
    for z in zips:
        _safe_extract(z, extract / z.name, cfg, budget)
    for inner in sorted(p for p in extract.rglob("*") if _is_zip(p) and "__MACOSX" not in p.parts):
        _safe_extract(inner, inner.with_name(inner.name + ".d"), cfg, budget)


# --------------------------------------------------------------------------- locating models
def _usable(p: Path) -> bool:
    return p.is_file() and "__MACOSX" not in p.parts and not p.name.startswith("._")


def _find_models(folder: Path) -> list[Path]:
    found = [p for p in folder.rglob("*") if p.suffix.lower() in MODEL_EXTS and _usable(p)]
    rank = {e: i for i, e in enumerate(MODEL_EXTS)}
    return sorted(found, key=lambda p: (rank[p.suffix.lower()], -p.stat().st_size, str(p)))


def intake_name(target: Path) -> str:
    return target.name if target.is_dir() else target.stem


def locate(target: Path, work_dir: Path, cfg: dict | None = None) -> dict:
    """Return {name, model, rigged, others, root} for a folder, model file or .zip.

    `root` is the folder the model may read files from: the intake folder, the extracted archive or, for a
    loose model file, its own folder. Anything outside it is reported as an outside path.
    """
    cfg = cfg or {}
    extract = work_dir / "extracted"
    if _is_zip(target):
        _extract_all([target], extract, cfg)
        models, root = _find_models(extract), extract
    elif target.is_dir():
        models, root = _find_models(target), target
        if not models:
            zips = sorted(p for p in target.iterdir() if _is_zip(p))
            if zips:
                _extract_all(zips, extract, cfg)
                models, root = _find_models(extract), extract
    elif target.is_file() and target.suffix.lower() in MODEL_EXTS:
        models, root = [target], target.parent
        rigged_sibling = [p for p in target.parent.iterdir() if p.stem.lower() == "rigged"
                          and p.suffix.lower() in MODEL_EXTS and p != target and _usable(p)]
        models += rigged_sibling[:1]
    elif target.is_file() and target.suffix.lower() == ".dae":
        raise StageError("Blender 5.x cannot import Collada .dae; download the FBX or glTF/GLB version instead.",
                         exitcodes.INVALID_INPUT)
    else:
        raise StageError(f"Not a model, folder or .zip: {target}", exitcodes.INVALID_INPUT)
    # A Mixamo auto-rig result saved as rigged.* supplies the body rig; the original keeps the face shapes.
    rigged = next((m for m in models if m.stem.lower() == "rigged"), None)
    models = [m for m in models if m != rigged]
    if not models and rigged:
        models, rigged = [rigged], None
    if not models:
        searched = [d for d in (target, extract) if d.is_dir()]
        if any(p.suffix.lower() == ".dae" and _usable(p) for d in searched for p in d.rglob("*")):
            raise StageError("Only a Collada .dae model was found; Blender 5.x cannot import .dae. "
                             "Download the FBX or glTF/GLB version instead.", exitcodes.INVALID_INPUT)
        raise StageError(f"No supported model file in {target} (supported: {', '.join(MODEL_EXTS)})",
                         exitcodes.INVALID_INPUT)
    return {"name": intake_name(target), "model": models[0], "rigged": rigged,
            "others": [str(m) for m in models[1:6]], "root": root}


def _model_like(p: Path) -> bool:
    return _usable(p) and (p.suffix.lower() in MODEL_EXTS or p.suffix.lower() == ".zip")


def input_hashes(target: Path, work_dir: Path) -> dict[str, str]:
    """sha256 of every model file and zip of this item, keyed by relative path (C§4.2)."""
    if target.is_dir():
        base, files = target, [p for p in target.rglob("*") if _model_like(p)]
    else:
        base, files = target.parent, [target] + [p for p in target.parent.iterdir()
                                                  if p.stem.lower() == "rigged" and _model_like(p) and p != target]
    out = {str(p.relative_to(base)): _sha256(p) for p in sorted(files)}
    extract = work_dir / "extracted"
    if extract.is_dir():
        out.update({str(p.relative_to(extract)): _sha256(p) for p in sorted(extract.rglob("*"))
                    if _usable(p) and p.suffix.lower() in MODEL_EXTS})
    return out


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------------- source.yaml
def _yaml_in(folder: Path, stem: str) -> Path | None:
    return next((folder / f"{stem}.{ext}" for ext in ("yaml", "yml") if (folder / f"{stem}.{ext}").is_file()), None)


def find_source(target: Path) -> tuple[Path | None, Path | None]:
    """(existing source file, where a template goes) for this target (C§4.1).

    A folder uses its own source.yaml. A model file or zip uses '<stem>.source.yaml' next to it; the folder's
    source.yaml counts only when that folder holds exactly this one model or zip (plus an optional rigged.*),
    so loose downloads never inherit another model's licence.
    """
    if target.is_dir():
        return _yaml_in(target, "source"), target / "source.yaml"
    own = _yaml_in(target.parent, f"{target.stem}.source")
    if own:
        return own, own
    items = [p for p in target.parent.iterdir() if _model_like(p) and p.stem.lower() != "rigged"]
    shared = _yaml_in(target.parent, "source") if items == [target] else None
    return shared, (shared or target.parent / f"{target.stem}.source.yaml")


def find_licence_page(source_path: Path) -> tuple[Path | None, Path]:
    """(existing licence-page screenshot, where it should go) next to the source.yaml in use (C§4.1).

    'source.yaml' pairs with licence_page.png|jpg|pdf, '<stem>.source.yaml' with '<stem>.licence_page.*'; the US
    spelling license_page also counts.
    """
    prefix = re.sub(r"source\.ya?ml$", "", source_path.name)
    names = [f"{prefix}{base}{ext}" for base in ("licence_page", "license_page") for ext in (".png", ".jpg", ".jpeg",
                                                                                              ".pdf")]
    found = next((source_path.parent / n for n in names if (source_path.parent / n).is_file()), None)
    return found, source_path.parent / f"{prefix}licence_page.png"


def load_source(path: Path | None) -> tuple[dict, str | None]:
    """Parse source.yaml. Returns (data, problem); a problem leaves data empty so the licence is PENDING."""
    if path is None:
        return {}, None
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        return {}, f"cannot read {path.name}: {exc}"
    except yaml.YAMLError as exc:
        first = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
        return {}, f"{path.name} is not valid YAML ({first}); put quotes around values that contain ': '"
    if data is None:
        return {}, None
    if not isinstance(data, dict):
        return {}, f"{path.name} must be 'key: value' lines"
    return data, None


# --------------------------------------------------------------------------- grading helpers
def _canon(name) -> str:
    """'mouthPressLeft', 'mouthPress_L' and 'MouthPressL' all become 'mouthpressl'."""
    n = re.sub(r"[^a-z0-9]", "", str(name).lower())
    return re.sub(r"left$", "l", re.sub(r"right$", "r", n))


def speech_set(oculus: list, arkit_lip: list, min_keys: int = 10) -> str | None:
    """C§4.4: Oculus >= min_keys incl. PP FF aa O U, or ARKit-lip >= min_keys incl. jawOpen, mouthClose,
    mouthFunnel, mouthPucker and mouthPressL/R or mouthRollLower/Upper. Returns 'Oculus', 'ARKit' or None."""
    o = {_canon(x) for x in oculus}
    if len(o) >= min_keys and all(_canon(k) in o for k in face_names.OCULUS_SPEECH_REQUIRED):
        return "Oculus"
    a = {_canon(x) for x in arkit_lip}
    if (len(a) >= min_keys and all(_canon(k) in a for k in face_names.ARKIT_SPEECH_REQUIRED)
            and any(all(_canon(k) in a for k in pair) for pair in face_names.ARKIT_SPEECH_EITHER)):
        return "ARKit"
    return None


def _num(v) -> int:
    """A count that older facts may store as a list of names."""
    return len(v) if isinstance(v, (list, tuple)) else int(v or 0)


def _face_facts(facts: dict) -> dict:
    """Face evidence from facts.json; tolerates the older inspector fields (no brows, counts only)."""
    sk = facts.get("shape_keys") or {}
    arms = facts.get("armatures") or []

    def names(group: str, field: str = "matched") -> list[str] | None:
        v = (sk.get(group) or {}).get(field)
        return [str(x) for x in v] if isinstance(v, list) else None

    def count(group: str, lst: list | None, field: str = "count") -> int:
        return len(lst) if lst is not None else int((sk.get(group) or {}).get(field) or 0)

    arkit = names("arkit") or []
    lip = names("arkit", "lipsync_matched")
    if lip is None and names("arkit") is not None:
        lip = [n for n in arkit if _canon(n) in {_canon(k) for k in face_names.ARKIT_LIPSYNC}]
    oculus, vrm, ccv = names("oculus"), names("vrm_vowels"), names("cc_visemes")
    brows = sk.get("brows") if isinstance(sk.get("brows"), dict) else {}
    ark_brows = {_canon(k) for k in face_names.ARKIT_BROWS}
    brow_arkit = int(brows.get("arkit", sum(1 for n in arkit if _canon(n) in ark_brows)) or 0)
    brow_named = int(brows.get("named", sum(1 for n in (sk.get("names_sample") or []) if "brow" in str(n).lower()))
                     or 0)
    blink_arkit = any(_canon(n) in ("eyeblinkl", "eyeblinkr") for n in arkit)
    return {
        "arkit_all": count("arkit", names("arkit")), "arkit_lip": count("arkit", lip, "lipsync_count"),
        "lip_names": lip or [], "oculus": count("oculus", oculus), "oculus_names": oculus or [],
        "vrm": count("vrm_vowels", vrm), "cc": count("cc_visemes", ccv),
        "blink": bool(sk.get("blink_keys")) or blink_arkit,
        "brow_arkit": brow_arkit, "brow_named": brow_named,
        "brow_bones": max((_num(a.get("brow_bones")) for a in arms), default=0),
        "eyes": bool(facts.get("eye_parts")) or any(a.get("eye_bones") for a in arms),
        "interior": list(facts.get("mouth_interior") or []),
        "jaw": any(a.get("jaw_bones") for a in arms),
        "face_bones": max((_num(a.get("face_control_bones")) for a in arms), default=0),
        "mouth_key": sk.get("mouth_open_key"),
        "static_ignored": int(sk.get("static_ignored") or 0),
    }


def _cap(tier: str, cap: str) -> str:
    return tier if TIER_ORDER[tier] <= TIER_ORDER[cap] else cap


# --------------------------------------------------------------------------- grading
def grade(facts: dict, source: dict, cfg: dict, *, incomplete: str | None = None,
          source_problem: str | None = None, rules: dict | None = None) -> dict:
    """Grade one character from inspector facts + source.yaml. `incomplete` = why Blender did not finish."""
    tiers = {**DEFAULT_TIERS, **(cfg.get("tiers") or {})}
    checks: list[dict] = []
    user_steps: list[str] = []
    claude_steps: list[str] = []

    def add(cid, status, detail, value=None, threshold=None):
        checks.append({"id": cid, "status": status, "value": value, "threshold": threshold, "detail": detail})

    # Licence (spec §11)
    lic = check_source(source, rules)
    if source_problem and lic.status != "deny":
        lic = LicenceVerdict("unknown", "", source_problem, fix=f"Fix source.yaml: {source_problem}.")
    shown = source_licence_text(source) or "(empty)"
    verdict = {"allow": "allowed", "deny": "denied", "unknown": "PENDING"}[lic.status]
    add("licence", {"allow": "pass", "deny": "fail", "unknown": "warn"}[lic.status],
        f"{shown} -> {verdict}: {lic.reason}", lic.status)
    if lic.fix:
        user_steps.append(lic.fix)

    def final_of(tech: str) -> str:
        if lic.status == "deny" or tech == "FAIL":
            return "FAIL"
        if tech == "INCOMPLETE":
            return "INCOMPLETE"
        return "PENDING" if lic.status == "unknown" else tech

    def done(tech: str) -> dict:
        return _result(final_of(tech), tech, lic, checks, user_steps, claude_steps, source)

    if incomplete:
        add("inspect", "incomplete", incomplete)
        user_steps.append("Re-run the check. If Blender keeps timing out or crashing, try the FBX or GLB download.")
        return done("INCOMPLETE")
    if not facts.get("import_ok"):
        add("import", "fail", facts.get("import_error", "import failed"))
        user_steps.append("Download the model as FBX or glTF/GLB.")
        return done("FAIL")
    add("import", "pass", f"{facts.get('format')} - {facts.get('import_note', '')}".strip(" -"))

    tech = "A"
    if (facts.get("objects") or {}).get("meshes", 0) == 0:
        add("meshes", "fail", "no visible meshes")
        return done("FAIL")
    unmeasured = [k for k in ("mesh_stats", "textures", "shape_keys") if not facts.get(k)]  # analysis failed
    if unmeasured:
        add("facts", "incomplete", f"the inspector did not measure {', '.join(unmeasured)}")
        tech = "INCOMPLETE"

    # Geometry and textures
    ms = facts.get("mesh_stats") or {}
    tris, base = int(ms.get("tris", 0) or 0), ms.get("tris_base")
    tri_note = f" ({int(base):,} before modifiers)" if base is not None and int(base) != tris else ""
    tri_note += " (estimated)" if ms.get("tris_estimated") else ""
    tri_fail, tri_warn = int(cfg.get("max_tris_fail", 2_000_000)), int(cfg.get("max_tris_warning", 300_000))
    if tris > tri_fail:
        add("triangles", "fail", f"{tris:,} tris at render level{tri_note}", tris, tri_fail)
        tech = "FAIL"
    elif tris > tri_warn:
        add("triangles", "warn", f"{tris:,} tris{tri_note} - will be decimated during certification", tris, tri_warn)
        claude_steps.append("Decimate to the render budget (keep the face dense).")
    else:
        add("triangles", "pass", f"{tris:,} tris{tri_note}", tris, tri_warn)
    tex = facts.get("textures") or {}
    missing_all = tex.get("missing_count", 0)
    # Older facts have no split: treat every missing image as the character's.
    missing_char = tex.get("missing_character_count", missing_all)
    if missing_char or tex.get("libraries_missing"):
        add("textures", "fail", f"{missing_char} missing image(s) used by the character, "
                                f"{len(tex.get('libraries_missing') or [])} missing linked .blend(s)")
        user_steps.append("Re-download including textures (Sketchfab: the glTF/GLB download embeds them).")
        tech = "FAIL"
    elif missing_all and "textures" not in unmeasured:
        add("textures", "warn", f"{missing_all} missing image(s) not used by the character (e.g. a world HDRI) "
                                "- ignored; the studio uses its own sets and lighting")
    elif "textures" not in unmeasured:
        add("textures", "pass", f"{tex.get('images', 0)} image(s), {tex.get('packed', 0)} embedded")

    # Body rig (C§4.4: humanoid = >= humanoid_min_slots of 16 slots)
    arms = facts.get("armatures") or []
    best = max(arms, key=lambda a: (a.get("humanoid") or {}).get("score", 0), default=None)
    if best is None:
        body = "B"
        add("body_rig", "warn", "no armature - needs the free Mixamo auto-rigger (T- or A-pose required)")
        user_steps.append("Upload the model to mixamo.com > Auto-Rigger, download FBX 'With Skin', save it in "
                          "the same folder as rigged.fbx, and re-run the check.")
        claude_steps.append("Transfer the Mixamo skeleton + weights onto the original mesh so shape keys survive.")
    else:
        h = best.get("humanoid") or {}
        score, need = int(h.get("score", 0)), int(tiers["humanoid_min_slots"])
        detail = (f"{best.get('rig_type', '?')} rig, {best.get('bone_count', '?')} bones, humanoid "
                  f"{score}/{h.get('max', 16)}, rest pose {best.get('rest_pose', '?')}, "
                  f"fingers {best.get('finger_bones', 0)}")
        if score >= need and best.get("skinned_meshes"):
            body = "A"
            add("body_rig", "pass", detail, score, need)
            if best.get("rig_type") != "mixamo":
                claude_steps.append(f"Build a bone map {best.get('rig_type')} -> Mixamo skeleton for the clip library.")
        elif score >= need:
            body = "B"
            add("body_rig", "warn", detail + " - meshes not skinned to it", score, need)
            claude_steps.append("Bind meshes to the armature (automatic weights) and test deformation.")
        else:
            body = "C"
            add("body_rig", "warn", detail + f" - not humanoid (missing {', '.join((h.get('missing') or [])[:6])})",
                score, need)
            claude_steps.append("Non-humanoid rig: usable as a creature/extra with custom animation only.")

    # Face (C§4.4)
    f = _face_facts(facts)
    speech = speech_set(f["oculus_names"], f["lip_names"], int(tiers["a_min_speech"]))
    brows = f["brow_arkit"] >= 2 or f["brow_named"] >= 1 or f["brow_bones"] >= 2
    needs = {"blink": f["blink"], "eyes": f["eyes"], "brows": brows, "mouth interior": bool(f["interior"])}
    missing = [k for k, ok in needs.items() if not ok]
    counts = (f"ARKit lip {f['arkit_lip']}/16 (all {f['arkit_all']}/52), Oculus {f['oculus']}/15, "
              f"VRM vowels {f['vrm']}/5, CC visemes {f['cc']}, face bones {f['face_bones']}")
    partial = (f["vrm"] >= tiers["b_min_vrm"] or f["oculus"] >= tiers["b_min_oculus"]
               or f["arkit_lip"] >= tiers["b_min_arkit_lip"] or f["cc"] >= tiers["b_min_cc"]
               or f["face_bones"] >= tiers["b_min_face_bones"])
    if speech and not missing:
        face, why = "A", f"{speech} speech set, blink, eyes, brows, mouth interior"
        claude_steps.append("Map shapes to the Oculus-15 viseme set + emotion presets; run the face contract test.")
    elif speech:
        face, why = "B", f"{speech} speech set, but missing {', '.join(missing)}"
        claude_steps.append(f"Add {', '.join(missing)} during certification.")
    elif partial:
        face, why = "B", "partial face controls, no full speech set"
        claude_steps.append("Build the viseme pose library from the existing face controls.")
    elif f["mouth_key"] or f["jaw"]:
        face, why = "C", f"only a mouth-open {'shape' if f['mouth_key'] else 'jaw bone'} - jaw-only lip-sync"
    else:
        face, why = "C", "no face controls found - jaw-only at best"
    add("face", "pass" if face == "A" else "warn", f"tier {face}: {why}", face)
    add("speech_set", "pass" if speech else "warn", speech or f"none ({counts})", max(f["arkit_lip"], f["oculus"]),
        int(tiers["a_min_speech"]))
    add("blink", "pass" if f["blink"] else "warn", "blink shape found" if f["blink"] else "no blink shape")
    add("brows", "pass" if brows else "warn",
        f"ARKit brow keys {f['brow_arkit']}, keys named brow {f['brow_named']}, brow bones {f['brow_bones']}")
    add("eyes", "pass" if f["eyes"] else "warn",
        ", ".join((facts.get("eye_parts") or [])[:5]) or ("eye bones" if f["eyes"] else "no eye meshes/bones found"))
    add("mouth_interior", "pass" if f["interior"] else "warn", ", ".join(f["interior"][:5])
        or "no teeth/tongue objects found by name - check face_mouth_open.png")
    if f["static_ignored"]:
        add("static_shape_keys", "warn", f"{f['static_ignored']} shape key(s) move no vertices and were ignored")
    if tech not in ("FAIL", "INCOMPLETE"):
        tech = _cap(_cap(tech, body), face)  # technical tier = the lower of body and face

    # Scale and orientation
    lo, hi = (cfg.get("height_range_m") or [0.3, 3.0])[:2]
    hgt = (facts.get("dimensions_m") or {}).get("height", 0) or 0
    if facts.get("orientation") == "lying":
        add("orientation", "warn", f"model is lying down ({facts.get('orientation_note', 'height axis is not Z')})")
        claude_steps.append("Rotate the model to Z-up, then re-check the scale.")
    elif not (lo <= hgt <= hi):
        add("scale", "warn", f"height {hgt} m (expected {lo}-{hi} m) - scale will be normalised", hgt, [lo, hi])
        claude_steps.append("Normalise scale/units and apply transforms.")
    else:
        add("scale", "pass", f"height {hgt} m, facing {facts.get('facing', '?')}", hgt, [lo, hi])
    if facts.get("transforms_unapplied"):
        claude_steps.append("Apply object transforms.")

    # Untrusted content (spec §2.5): reported, never executed
    sc = facts.get("scripts") or {}
    # Simple-expression drivers evaluate without Python, so -Y does not block them; only complex ones matter.
    auto, drivers = sc.get("auto_run_texts") or [], int(sc.get("python_drivers_complex") or 0)
    if auto or drivers or sc.get("autoexec_fail"):
        add("embedded_scripts", "warn",
            f"{len(auto)} auto-run text(s), {drivers} python-only driver(s)"
            f"{', auto-run blocked' if sc.get('autoexec_fail') else ''} - NOT executed; audit before certification")
        claude_steps.append("Audit embedded scripts/drivers; bake them away or record requires_autoexec.")
    if sc.get("linked_libraries"):
        libs = ", ".join(map(str, sc["linked_libraries"][:3]))
        add("linked_libraries", "warn", f"{len(sc['linked_libraries'])} linked .blend(s): {libs} - make local "
                                        "at certification")
    if sc.get("outside_paths"):
        add("outside_paths", "warn", f"{len(sc['outside_paths'])} file path(s) outside the model folder: "
                                     f"{', '.join(map(str, sc['outside_paths'][:3]))} - certification FAILs on these")
        user_steps.append("Put every texture/library the model uses inside its folder (or pack them into the .blend).")
    if facts.get("errors"):
        add("inspector_errors", "warn", "; ".join(map(str, facts["errors"]))[:300])

    if final_of(tech) == "C":
        user_steps.append("Fine for extras/creatures; look for a version with face shape keys for speaking roles.")
    return done(tech)


def _result(final, tech, lic, checks, user_steps, claude_steps, source) -> dict:
    return {
        "final_tier": final,
        "technical_tier": tech,
        "licence": {"status": lic.status, "canonical": lic.canonical, "reason": lic.reason,
                    "attribution_required": lic.attribution_required},
        "credit_line": credit_line(source, lic),
        "checks": checks,
        "next_steps_user": list(dict.fromkeys(user_steps)),
        "next_steps_claude": list(dict.fromkeys(claude_steps)),
    }


def exit_code(results: list[dict]) -> int:
    """C§4.2: 0 when every item is A/B/C, 66 on any FAIL/INCOMPLETE, else 65 (PENDING); 2 when empty."""
    tiers = [r.get("final_tier") for r in results]
    if not tiers:
        return exitcodes.USAGE
    if any(t not in ("A", "B", "C", "PENDING") for t in tiers):
        return exitcodes.QC_FAIL
    return exitcodes.INVALID_INPUT if "PENDING" in tiers else exitcodes.OK


# --------------------------------------------------------------------------- reporting
ICON = {"pass": "ok  ", "warn": "warn", "fail": "FAIL", "incomplete": "inc "}


def render_markdown(report: dict) -> str:
    lines = [f"# Character check: {report['name']}", "",
             f"**Verdict: {report['final_tier']}** (technical tier {report['technical_tier']}, "
             f"licence {report['licence']['status']})", "",
             f"Model: `{report.get('model') or '-'}`", "", "| Check | Status | Detail |", "|---|---|---|"]
    lines += [f"| {c['id']} | {c['status']} | {str(c['detail']).replace('|', '/')} |" for c in report["checks"]]
    if report.get("credit_line"):
        lines += ["", f"Credit line for video descriptions: {report['credit_line']}"]
    if report["next_steps_user"]:
        lines += ["", "## Your steps"] + [f"- {s}" for s in report["next_steps_user"]]
    if report["next_steps_claude"]:
        lines += ["", "## Setup Claude Code will do during certification"] + [
            f"- {s}" for s in report["next_steps_claude"]]
    previews = {k: v for k, v in (report.get("previews") or {}).items() if k != "mouth_key_used"}
    if previews:
        lines += ["", "## Previews"] + [f"- {k}: `{v}`" for k, v in previews.items()]
    if report.get("others"):
        lines += ["", "Other model files found (not checked): " + ", ".join(f"`{o}`" for o in report["others"])]
    blender = str(report.get("blender_version") or "?")
    lines += ["", f"Checker {report['checker_version']}, Blender {blender.removeprefix('Blender ')}"]
    return "\n".join(lines) + "\n"


def _read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


BLEND_UNREADABLE = ("File format is not supported", "Failed to read blend file", "Cannot read file",
                    "Unable to open", "not a blend file")


def _inspect(settings: Settings, model: Path, root: Path, work: Path, tag: str,
             cfg: dict) -> tuple[dict, str | None]:
    """Run blender_engine/inspect_character.py on `model`. Returns (facts, incomplete_reason).

    A missing or wrong Blender (CONFIG) is raised: it is a toolchain problem, not a verdict on the asset.
    """
    facts_path = work / f"facts{tag}.json"
    facts_path.unlink(missing_ok=True)  # never grade a previous run's facts
    preview_dir = work / f"previews{tag}"
    shutil.rmtree(preview_dir, ignore_errors=True)
    args = ["--model", model, "--report", facts_path, "--preview-dir", preview_dir,
            "--preview-width", cfg.get("preview_width", 768), "--preview-height", cfg.get("preview_height", 1024),
            "--min-shape-delta-rel", cfg.get("min_shape_delta_rel", 0.0005), "--root", root]
    is_blend = model.suffix.lower() == ".blend"
    try:
        run_blender(settings, "inspect_character.py", args, log_dir=work / "logs", name=f"inspect{tag}",
                    blend_file=model if is_blend else None, allow_autoexec=False,
                    timeout_s=int(cfg.get("timeout_s", 900)))
    except StageError as exc:
        if exc.code == exitcodes.CONFIG:
            raise
        facts = _read_json(facts_path)
        if facts is not None and not facts.get("import_ok"):
            return facts, None  # the inspector recorded an import failure before exiting
        log = exc.log_path.read_text(encoding="utf-8", errors="replace") if exc.log_path else ""
        if facts is None and is_blend and any(m in log for m in BLEND_UNREADABLE):
            return {"import_ok": False, "import_error": "Blender cannot open this .blend (corrupt, truncated or "
                                                        "not a .blend)"}, None
        return facts or {}, str(exc).splitlines()[0]
    facts = _read_json(facts_path)
    if facts is None:
        return {}, "the inspector exited without writing facts.json"
    return facts, None


def _name_check(target: Path, name: str) -> dict | None:
    if not target.is_dir() or (NAME_RE.fullmatch(name) and not VERSION_SUFFIX_RE.search(name)):
        return None
    hint = VERSION_SUFFIX_RE.sub("", re.sub(r"[^a-z0-9_]+", "_", name.lower()).strip("_")) or "name"
    if not hint[0].isalpha():
        hint = "c_" + hint
    return {"id": "intake_name", "status": "warn", "value": name, "threshold": NAME_RE.pattern,
            "detail": f"folder name '{name}' should be lowercase letters/digits/_ (2-31 chars, no _v1 suffix), "
                      f"e.g. '{hint[:31]}'"}


def check_one(settings: Settings, target: Path, work: Path, blender: str = "") -> dict:
    cfg = settings.section("character_check")
    name = intake_name(target)
    work.mkdir(parents=True, exist_ok=True)

    source_path, template_path = find_source(target)
    source, problem = load_source(source_path)
    if source_path is None and template_path is not None:
        try:
            template_path.write_text(SOURCE_TEMPLATE, encoding="utf-8")
            source_path = template_path
        except OSError:
            pass

    facts: dict = {}
    located: dict = {}
    try:
        located = locate(target, work, cfg)
    except StageError as exc:
        result = grade({"import_ok": False, "import_error": str(exc)}, source, cfg, source_problem=problem)
        for c in result["checks"]:
            c["id"] = "locate" if c["id"] == "import" else c["id"]
    else:
        facts, incomplete = _inspect(settings, Path(located["model"]), located["root"], work, "", cfg)
        if located.get("rigged") and not incomplete and facts.get("import_ok") and not facts.get("armatures"):
            rig_facts, rig_incomplete = _inspect(settings, Path(located["rigged"]), located["root"], work,
                                                 "_rigged", cfg)
            incomplete = rig_incomplete and f"rigged.* {rig_incomplete}"
            if rig_facts.get("armatures"):
                facts["armatures"] = rig_facts["armatures"]
                facts["rig_from"] = str(located["rigged"])
                facts["import_note"] = (facts.get("import_note", "") +
                                        f"; body rig taken from {Path(located['rigged']).name}")
        result = grade(facts, source, cfg, incomplete=incomplete, source_problem=problem)
        if facts.get("rig_from"):
            result["next_steps_claude"].insert(
                0, "Transfer the skeleton + weights from rigged.* onto the original mesh (keeps face shape keys).")
    name_check = _name_check(target, name)
    if name_check:
        result["checks"].insert(0, name_check)
    if source.get("name") not in (None, "", name):  # C§4.1: no name field; the folder name is the intake name
        result["checks"].insert(0, {"id": "source_name", "status": "warn", "value": source.get("name"),
                                    "threshold": name, "detail": f"source.yaml says name '{source.get('name')}' "
                                    f"but this item is '{name}' - is it the right source.yaml?"})
    if source_path:  # C§4.1: a warning now, required at certification
        page, want = find_licence_page(source_path)
        at = next((i + 1 for i, c in enumerate(result["checks"]) if c["id"] == "licence"), len(result["checks"]))
        result["checks"].insert(at, {"id": "licence_page", "status": "pass" if page else "warn",
                                     "value": str(page) if page else None, "threshold": None,
                                     "detail": page.name if page else f"no {want.name} (required at certification)"})
        if not page and result["licence"]["status"] != "deny":
            result["next_steps_user"].append(f"Save a screenshot of the licence on the download page as {want}.")
    if result["licence"]["status"] != "allow" and source_path:
        result["next_steps_user"].insert(0, f"Edit {source_path} (title, url, author, licence as on the page).")

    report = {"name": name, "target": str(target), "model": str(located.get("model") or "") or None,
              "source": source, "source_file": str(source_path) if source_path else None, **result,
              "previews": facts.get("previews", {}), "sha256": input_hashes(target, work),
              "checker_version": CHECKER_VERSION,
              "blender_version": facts.get("blender_version") or facts.get("blender") or blender or None,
              "others": located.get("others", []), "facts_file": str(work / "facts.json") if facts else None}
    (work / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    md = render_markdown(report)
    (work / "report.md").write_text(md, encoding="utf-8")
    if target.is_dir():
        try:
            (target / "CHECK_RESULT.md").write_text(md, encoding="utf-8")
        except OSError:
            pass
    report["report_md"] = str(work / "report.md")
    return report


def _work_dir(settings: Settings, target: Path, used: dict[str, Path]) -> Path:
    """workspace/character_checks/<name>; a second target with the same name in one run gets '<name>-<hash>'."""
    name = intake_name(target)
    if name in used and used[name] != target:
        name = f"{name}-{hashlib.sha1(str(target).encode()).hexdigest()[:8]}"
    used[name] = target
    return settings.workspace_dir / "character_checks" / name


def check_many(settings: Settings, targets: list[Path]) -> list[dict]:
    """Check every target; StageError(CONFIG) before grading anything when Blender is missing or wrong."""
    blender = check_blender(settings)
    results, used = [], {}
    for t in targets:
        print(f"\n=== {t.name} ===")
        work = _work_dir(settings, t, used)
        try:
            r = check_one(settings, t, work, blender)
        except StageError as exc:
            if exc.code == exitcodes.CONFIG:
                raise
            r = {"name": intake_name(t), "final_tier": "INCOMPLETE", "error": str(exc)}
        except Exception as exc:  # a checker bug must not stop the batch or turn into an asset verdict
            work.mkdir(parents=True, exist_ok=True)
            (work / "checker_error.log").write_text(traceback.format_exc(), encoding="utf-8")
            r = {"name": intake_name(t), "final_tier": "INCOMPLETE",
                 "error": f"internal checker error {type(exc).__name__}: {exc} (see {work / 'checker_error.log'})"}
        if "error" in r:  # replace any report from an earlier run
            work.mkdir(parents=True, exist_ok=True)
            (work / "report.json").write_text(json.dumps(dict(r, target=str(t), checker_version=CHECKER_VERSION),
                                                         ensure_ascii=False, indent=2), encoding="utf-8")
        results.append(r)
        if "error" in r:
            print(f"  {r['final_tier']}: {r['error']}")
            continue
        print(f"  verdict: {r['final_tier']}  (technical {r['technical_tier']}, licence {r['licence']['status']})")
        for c in r["checks"]:
            print(f"  [{ICON.get(c['status'], c['status'])}] {c['id']:<17} {c['detail']}")
        for s in r["next_steps_user"]:
            print(f"  you   : {s}")
        print(f"  report: {r['report_md']}")
    if len(results) > 1:
        print("\nSummary: " + ", ".join(f"{r['name']}={r['final_tier']}" for r in results))
    return results

"""run-plan: a hand-written plan (C§3.0 subset) -> TTS -> align -> timeline -> performance -> trace -> build ->
render -> mix -> subtitles -> encode, per format (spec §3.1; P1 monologue and P2 slice).

run_plan(settings, plan_path, formats=None, preset="mac") -> report. Job folder: workspace/jobs/<episode_id>/ with
the C§1 layout (tts/, lipsync/, timeline.json, performance.json, resolved_trace.json, scenes/, frames/<fmt>/,
audio/, subs/, out/, qc/, logs/). One scene, standing cast, lines and gestures; moves and sitting come later.
"""

from __future__ import annotations

import json
import math
import random
import re
import struct
import wave
from pathlib import Path

import yaml

from . import exitcodes
from . import ffmpeg_tools as ff
from .align import align_lines, run_lipsync_qc
from .blender_runner import run_blender
from .character_check import _sha256
from .exitcodes import StageError
from .performance import EMOTIONS, line_seed, perform_line
from .settings import REPO_ROOT, Settings
from .motion import generate_take, generate_takes, load_prompts, motion_blocks, prompt_for
from .tts import generate_batch, load_voices

CHAR_REGISTRY = REPO_ROOT / "config" / "registry" / "characters"
ENV_REGISTRY = REPO_ROOT / "config" / "registry" / "environments"
CATALOG_FILE = REPO_ROOT / "config" / "registry" / "actions.yaml"
FACE_MAPS_DIR = REPO_ROOT / "config" / "face_maps"
SAMPLE_RATE = 48000
IDLE_VARIANTS = {"idle": [1], "talk": [1]}  # idle v3/v4 lean on a rail / hold a lantern: they need props


# --------------------------------------------------------------------------- pure planning steps
def plan_timeline(line_frames: list[int], pauses_ms: list[int], fps: int, lead_in_s: float, tail_s: float
                  ) -> tuple[list[int], int]:
    """Lines play in order (C§3.1 timing): returns each line's 1-based start frame and the total frame count."""
    starts, cursor = [], 1 + round(lead_in_s * fps)
    for n, pause in zip(line_frames, pauses_ms):
        starts.append(cursor)
        cursor += n + round(pause / 1000 * fps)
    return starts, cursor - 1 + round(tail_s * fps)


def scene_lipsync(lipsyncs: list[dict], starts: list[int], n: int, fps: int) -> dict:
    """One speaker's lines laid on the scene timeline as a single lipsync dict (silence between lines), so blinks,
    brows, nods and sway run continuously across gaps."""
    names = list(lipsyncs[0]["channels"])
    ch = {k: [1.0 if k == "VIS_sil" else 0.0] * n for k in names}
    rms, words = [0.0] * n, []
    for ls, s in zip(lipsyncs, starts):
        off = s - 1
        for k in names:
            vals = ls["channels"][k]
            ch[k][off:off + len(vals)] = vals[:max(0, n - off)]
        r = ls.get("rms", [])
        rms[off:off + len(r)] = r[:max(0, n - off)]
        words += [{**w, "start_s": w["start_s"] + off / fps, "end_s": w["end_s"] + off / fps}
                  for w in ls.get("words", [])]
    return {"fps": fps, "channels": ch, "rms": rms, "words": words}


def body_plan(lines: list[dict], n: int, pick, blend: int, gesture_lead: int) -> list[dict]:
    """Strips for one character: idle between lines, an optional gesture landing just before its line, talk
    during the line. `lines`: [{start, end, gesture}] (frames, 1-based, end exclusive); `pick(action_id)` returns
    (action name, length in frames) or None. Each strip after the first starts `blend` frames early and fades in."""
    segs, cursor = [], 1
    for ln in sorted(lines, key=lambda x: x["start"]):
        start, end = ln["start"], ln["end"]
        g = pick(ln["gesture"]) if ln.get("gesture") not in (None, "none") else None
        if ln.get("gesture") not in (None, "none") and g is None:
            raise StageError(f"No body clip for gesture {ln['gesture']!r} on this rig (run retarget-clips)",
                             exitcodes.INVALID_INPUT)
        g_start = max(cursor, start - gesture_lead) if g else start
        if g_start > cursor:
            segs.append(["idle", cursor, g_start])
        cur = g_start
        if g:
            segs.append([ln["gesture"], cur, min(n + 1, cur + g[1])])
            cur = segs[-1][2]
        if cur < end:
            segs.append(["talk", cur, end])
            cur = end
        cursor = max(cursor, cur)
    if cursor <= n:
        segs.append(["idle", cursor, n + 1])
    strips = []
    for i, (aid, a, b) in enumerate(segs):
        name = pick(aid)
        if name is None:
            raise StageError(f"No body clip for action {aid!r} on this rig (run retarget-clips)", exitcodes.INVALID_INPUT)
        fs = a if i == 0 else max(1, a - blend)
        strips.append({"action_id": aid, "action": name[0], "frame_start": fs, "frame_end": b,
                       "blend_in": 0 if i == 0 else a - fs})
    return strips


def camera_for(cfg: dict, eye_h: float, marker: list[float]) -> dict:
    """A locked-off medium close-up on a speaker standing at `marker` [x, y, facing_deg], scaled by eye height."""
    x, y, facing = marker
    a = math.radians(facing)

    def world(dx, dy, z):
        return [round(x + dx * math.cos(a) - dy * math.sin(a), 4), round(y + dx * math.sin(a) + dy * math.cos(a), 4),
                round(z, 4)]

    d = cfg["distance_per_m"] * eye_h
    return {"preset": cfg.get("name", "mcu"), "lens_mm": cfg["lens_mm"], "location": world(cfg["side_m"], -d, eye_h * cfg["height_ratio"]),
            "look_target": world(0, 0, eye_h * cfg["target_ratio"])}


# --------------------------------------------------------------------------- audio
def read_wav(path: Path) -> list[int]:
    with wave.open(str(path), "rb") as w:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, SAMPLE_RATE):
            raise StageError(f"{path.name}: expected 48 kHz mono s16", exitcodes.QC_FAIL)
        raw = w.readframes(w.getnframes())
    return list(struct.unpack(f"<{len(raw) // 2}h", raw))


def mix_dialogue(clips: list[tuple[Path, int]], n_frames: int, fps: int, out: Path) -> Path:
    """Sample-accurate dialogue stem: each wav starts at its 1-based frame; exactly n_frames / fps seconds."""
    total = n_frames * SAMPLE_RATE // fps
    buf = [0] * total
    for path, frame in clips:
        off = (frame - 1) * SAMPLE_RATE // fps
        for i, v in enumerate(read_wav(path)[:max(0, total - off)]):
            buf[off + i] = max(-32768, min(32767, buf[off + i] + v))
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(struct.pack(f"<{total}h", *buf))
    return out


def loudnorm(settings: Settings, src: Path, out: Path, n_frames: int, fps: int, cfg: dict, log_dir: Path) -> dict:
    """Two-pass EBU R128 to episode_lufs (spec §4.10), padded/trimmed to exactly n_frames / fps seconds."""
    target = f"I={cfg['episode_lufs']}:TP={cfg['true_peak_db']}:LRA={cfg['lra']}"

    def measure(path: Path, tag: str) -> dict:
        err = ff._run([str(settings.ffmpeg_bin), "-hide_banner", "-nostats", "-i", str(path), "-af",
                       f"loudnorm={target}:print_format=json", "-f", "null", "-"], log_dir / f"ffmpeg_loudnorm_{tag}.log")
        return json.loads(re.findall(r"\{[^{}]+\}", err)[-1])

    m = measure(src, "measure")
    gain = float(cfg["episode_lufs"]) - float(m["input_i"])
    limited = None
    tp_max = float(cfg["true_peak_db"])
    if float(m["input_tp"]) + gain > tp_max - 0.5:
        # Speech peaks are too high for a linear gain: raise it and limit the peaks first (else loudnorm silently
        # switches to dynamic mode). Limiting lowers loudness, so the gain grows until the rest fits linearly.
        limit = 10 ** ((tp_max - 1.5) / 20)
        orig, limited = src, src.with_name(src.stem + "_limited.wav")
        for attempt in range(6):
            ff._run([str(settings.ffmpeg_bin), "-hide_banner", "-nostats", "-y", "-i", str(orig), "-af",
                     f"volume={gain:.2f}dB,alimiter=limit={limit:.4f}:level=0:attack=5:release=60",
                     "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(limited)], log_dir / "ffmpeg_limit.log")
            m = measure(limited, f"measure_limited{attempt}")
            short = float(cfg["episode_lufs"]) - float(m["input_i"])
            if float(m["input_tp"]) + short <= tp_max - 0.2:
                break
            gain += short
        src = limited
    total = n_frames * SAMPLE_RATE // fps
    af = (f"loudnorm={target}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
          f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true:print_format=json,"
          f"aresample={SAMPLE_RATE},apad=whole_len={total},atrim=end_sample={total}")
    err = ff._run([str(settings.ffmpeg_bin), "-hide_banner", "-nostats", "-y", "-i", str(src), "-af", af,
                   "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le", str(out)], log_dir / "ffmpeg_loudnorm2.log")
    m2 = json.loads(re.findall(r"\{[^{}]+\}", err)[-1])
    if m2.get("normalization_type") != "linear":
        raise StageError(f"loudnorm fell back to {m2.get('normalization_type')} normalization (spec §4.10 needs linear)",
                         exitcodes.QC_FAIL)
    return {"pre_gain_db": round(gain, 2) if limited else 0.0, "first_pass": m, "second_pass": m2}


# --------------------------------------------------------------------------- helpers
def _yaml(path: Path) -> dict:
    if not path.is_file():
        raise StageError(f"Missing {path}", exitcodes.INVALID_INPUT)
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _write_json(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)
    return path


def _clean_frames(frames: Path) -> int:
    """Spec §4.9 resume: drop PNGs without an IEND chunk and the newest one; returns the first missing frame."""
    pngs = sorted(frames.glob("f_*.png"))
    for p in pngs:
        if not p.read_bytes()[-12:].startswith(b"\x00\x00\x00\x00IEND"):
            p.unlink()
    pngs = sorted(frames.glob("f_*.png"))
    if pngs:
        pngs[-1].unlink()
        pngs = pngs[:-1]
    have = {int(p.stem[2:]) for p in pngs}
    f = 1
    while f in have:
        f += 1
    return f


def _picker(catalog: list[dict], rig: str, rng: random.Random):
    by_id: dict[str, list[dict]] = {}
    for c in catalog:
        if c.get("rig") == rig:
            by_id.setdefault(c["action_id"], []).append(c)
    chosen: dict[str, tuple[str, int] | None] = {}

    def pick(action_id: str):
        if action_id not in chosen:
            opts = sorted(by_id.get(action_id, []), key=lambda c: c["variant"])
            allowed = IDLE_VARIANTS.get(action_id)
            opts = [c for c in opts if not allowed or c["variant"] in allowed] or opts
            c = rng.choice(opts) if opts else None
            chosen[action_id] = (c["action"], int(c["frames"])) if c else None
        return chosen[action_id]
    return pick


def generated_body(settings: Settings, body_lines: list[dict], n: int, fps: int, mcfg: dict, cfg: dict, seed: int,
                   reg: dict, work: Path, name: str) -> dict:
    """One continuous generated take for a character's whole scene (decision #44): the same idle / gesture / talk
    timing as the clip plan, each segment turned into a text prompt."""
    prompts = load_prompts()
    gesture_frames = round(float(mcfg.get("gesture_s", 2.0)) * fps)
    plan = body_plan(body_lines, n, lambda aid: (aid, gesture_frames), 0, int(cfg["gesture_lead_frames"]))
    segments = []
    for st in plan:
        line = next((ln for ln in body_lines if ln["start"] - gesture_frames <= st["frame_start"] < ln["end"]),
                    body_lines[-1] if body_lines else {"emotion": "neutral"})
        kind = st["action_id"] if st["action_id"] in ("idle", "talk") else "gesture"
        emotion = "neutral" if kind == "idle" and not body_lines else line["emotion"]
        segments.append({"prompt": prompt_for(kind, st["action_id"], emotion, prompts),
                         "frames": st["frame_end"] - st["frame_start"]})
    blocks = motion_blocks(segments, fps, float(mcfg["max_block_s"]), float(mcfg["min_block_s"]), seed)
    take = generate_take(settings, blocks, reg, work, name)
    return {**take, "blocks": blocks}


# --------------------------------------------------------------------------- the run
def run_plan(settings: Settings, plan_path: Path, formats: list[str] | None = None, preset: str = "mac") -> dict:
    plan = _yaml(plan_path) if plan_path.suffix in (".yaml", ".yml") else json.loads(plan_path.read_text("utf-8"))
    cfg = settings.section("episode")
    ep = plan["episode_id"]
    if len(plan.get("scenes", [])) != 1:
        raise StageError("run-plan builds one scene for now", exitcodes.INVALID_INPUT)
    scene = plan["scenes"][0]
    fmts = formats or [plan["format_profile_id"], *plan.get("also_render", [])]
    profiles = {f: settings.format_profile(f) for f in fmts}
    fps = profiles[fmts[0]]["fps"]
    job = settings.jobs_dir / ep
    logs = job / "logs"
    env = _yaml(ENV_REGISTRY / f"{scene['environment_id']}.yaml")
    set_blend = REPO_ROOT / env["blend"]
    if _sha256(set_blend) != env["sha256"]:
        raise StageError(f"{set_blend.name} changed since make-set (sha256 mismatch)", exitcodes.CONFIG)
    cast = {c["character_id"]: {**c, "reg": _yaml(CHAR_REGISTRY / f"{c['character_id']}.yaml")} for c in scene["cast"]}
    voices = load_voices()
    voice_of = {v["character_id"]: vid for vid, v in voices.items() if v.get("character_id")}
    lines = [e for e in scene["timeline"] if e["type"] == "line"]
    for ln in lines:
        if ln["speaker"] not in cast:
            raise StageError(f"line {ln['id']}: speaker {ln['speaker']} is not in the cast", exitcodes.INVALID_INPUT)
        if ln["speaker"] not in voice_of:
            raise StageError(f"No voice for {ln['speaker']} in config/voices.yaml", exitcodes.INVALID_INPUT)
        if ln.get("emotion", "neutral") not in EMOTIONS:
            raise StageError(f"line {ln['id']}: unknown emotion {ln.get('emotion')!r}", exitcodes.INVALID_INPUT)

    # TTS and alignment (stages 6, 8)
    specs = [{"line_id": ln["id"], "tts_text": ln["tts_text"], "voice_id": voice_of[ln["speaker"]],
              "seed": line_seed(ep, ln["id"], "1") % (2 ** 31), "out_wav": str(job / "tts" / f"{ln['id']}.wav")}
             for ln in lines]
    todo = [s for s in specs if not Path(s["out_wav"]).is_file()]
    if todo:
        bad = [r for r in generate_batch(settings, todo, job) if r.get("error")]
        if bad:
            raise StageError(f"TTS failed: {[(r['line_id'], r['error']) for r in bad]}", exitcodes.QC_FAIL)
    if any(not (job / "lipsync" / f"{ln['id']}.json").is_file() for ln in lines):
        align_lines(settings, [{"line_id": ln["id"], "wav": job / "tts" / f"{ln['id']}.wav", "text": ln["tts_text"]}
                               for ln in lines], job)
    lqc = run_lipsync_qc(job, [ln["id"] for ln in lines])
    lips = {ln["id"]: json.loads((job / "lipsync" / f"{ln['id']}.json").read_text("utf-8")) for ln in lines}

    # Timeline (stage 9)
    lengths = [len(lips[ln["id"]]["channels"]["VIS_sil"]) for ln in lines]
    starts, n = plan_timeline(lengths, [int(ln.get("pause_after_ms", 0)) for ln in lines], fps,
                              float(cfg["lead_in_s"]), float(cfg["tail_s"]))
    timeline = {"fps": fps, "frame_count": n, "lines": [
        {"line_id": ln["id"], "speaker": ln["speaker"], "frame_start": s, "frame_end": s + k,
         "subtitle_text": ln["subtitle_text"]} for ln, s, k in zip(lines, starts, lengths)]}
    _write_json(job / "timeline.json", timeline)

    # Performance and body (stage 10)
    catalog = (_yaml(CATALOG_FILE).get("actions") or []) if CATALOG_FILE.is_file() else []
    perf_out, chars = {}, []
    for cid, c in cast.items():
        mine = [(ln, s, k) for ln, s, k in zip(lines, starts, lengths) if ln["speaker"] == cid]
        seed = line_seed(ep, scene["scene_id"], "face", cid)
        silent = {"fps": fps, "channels": {k: [1.0 if k == "VIS_sil" else 0.0] * n for k in lips[lines[0]["id"]]["channels"]}}
        full = scene_lipsync([lips[ln["id"]] for ln, _, _ in mine], [s for _, s, _ in mine], n, fps) if mine else silent
        perf = perform_line(full, "neutral", 0.0, seed)
        face = {k: v for k, v in full["channels"].items() if k != "VIS_sil"}
        face["JAW_open"] = [round(v * float(cfg["jaw_gain"]), 4) for v in face["JAW_open"]]
        face.update(perf["channels"])
        for ln, s, k in mine:  # emotion per line, masked under its own visemes (C§3.3b)
            emo = ln.get("emotion", "neutral")
            if emo == "neutral":
                continue
            p = perform_line(lips[ln["id"]], emo, float(ln.get("intensity", 0.7)), line_seed(ep, scene["scene_id"], ln["id"], cid))
            track = face.setdefault(f"EMO_{emo}", [0.0] * n)
            for i, v in enumerate(p["channels"][f"EMO_{emo}"]):
                if s - 1 + i < n:
                    track[s - 1 + i] = max(track[s - 1 + i], v)
        reg = c["reg"]
        rig = Path(reg["rig"]["retarget_map"]).stem.split("__", 1)[1]
        body_lines = [{"start": s, "end": s + k, "gesture": ln.get("gesture_hint"), "emotion": ln.get("emotion", "neutral")}
                      for ln, s, k in mine]
        mcfg = settings.section("motion")
        library = None
        if mcfg.get("engine"):
            take = generated_body(settings, body_lines, n, fps, mcfg, cfg, seed, reg, job / "motion", f"{scene['scene_id']}_{cid.split('_')[0]}")
            body, library = [{"action_id": "generated", "action": take["action"], "frame_start": 1, "frame_end": n + 1,
                              "blend_in": 0}], take["library"]
            perf_out[cid] = {"seed": seed, "events": perf["events"], "body": body, "motion": take}
        else:
            pick = _picker(catalog, rig, random.Random(seed))
            body = body_plan(body_lines, n, pick, int(cfg["body_blend_frames"]), int(cfg["gesture_lead_frames"]))
            perf_out[cid] = {"seed": seed, "events": perf["events"], "body": body}
        fmap = _yaml(FACE_MAPS_DIR / f"{reg['face']['map']}.yaml")
        ex = fmap["extras"]
        rmap = json.loads((REPO_ROOT / reg["rig"]["retarget_map"]).read_text("utf-8"))
        library = library or next((str(REPO_ROOT / e["library"]) for e in catalog if e.get("rig") == rig), "")
        chars.append({"character_id": cid, "blend": str(REPO_ROOT / reg["blend"]), "collection": reg["collection"],
                      "armature": reg["armature"], "marker": env["markers"][c["initial_marker"]],
                      "properties": rmap.get("properties", {}), "body_library": library,
                      "body": body, "face": face, "head": perf["head"], "gaze": perf["gaze"],
                      "head_bone": ex["head_bone"], "eye_bones": ex["eye_bones"],
                      "head_aim_influence": ex.get("head_aim_influence", 0.6), "eye_h": reg["heights_m"]["eye"],
                      "addressee": next((ln.get("addressee") for ln, _, _ in mine), "camera")})
    _write_json(job / "performance.json", perf_out)

    # Cameras per format and the trace (stages 11, 11b)
    speaker = lines[0]["speaker"]
    sp = next(ch for ch in chars if ch["character_id"] == speaker)
    cams = {f: camera_for(settings.section("cameras")[profiles[f]["camera_preset_set"]]["mcu"], sp["eye_h"], sp["marker"])
            for f in fmts}
    trace = {"schema_version": "trace.1", "episode_id": ep, "fps": fps, "frame_count": n,
             "formats": {f: {"width": profiles[f]["width"], "height": profiles[f]["height"]} for f in fmts},
             "assets": {"set": {"environment_id": scene["environment_id"], "blend": env["blend"], "sha256": env["sha256"]},
                        "characters": [{"character_id": ch["character_id"], "blend": cast[ch["character_id"]]["reg"]["blend"],
                                        "sha256": cast[ch["character_id"]]["reg"]["blend_sha256"],
                                        "collection": ch["collection"], "face_type": "pose_actions"} for ch in chars]},
             "scenes": [{"scene_id": scene["scene_id"], "frame_start": 1, "frame_end": n,
                         "lighting_preset": scene["lighting_preset"],
                         "characters": [{"character_id": ch["character_id"],
                                         "initial": {"marker": cast[ch["character_id"]]["initial_marker"], "posture": "stand"},
                                         "body": ch["body"], "moves": [],
                                         "face": {"lipsync": [{"line_id": ln["id"], "file": f"lipsync/{ln['id']}.json",
                                                               "frame_start": s} for ln, s in zip(lines, starts)
                                                              if ln["speaker"] == ch["character_id"]]}} for ch in chars],
                         "cameras": {f: [{"camera_id": f"{f}_c1", **cams[f], "frame_start": 1}] for f in fmts},
                         "cuts": {f: [{"frame": 1, "camera_id": f"{f}_c1"}] for f in fmts}}],
             "render": {"preset": preset}}
    _write_json(job / "resolved_trace.json", trace)

    # Mix (stage 16): one stem for every format (spec P2: identical mix sha256 across formats)
    stem = mix_dialogue([(job / "tts" / f"{ln['id']}.wav", s) for ln, s in zip(lines, starts)], n, fps,
                        job / "audio" / "dialogue_stem.wav")
    loud = loudnorm(settings, stem, job / "audio" / "episode_mix.wav", n, fps, cfg, logs)
    _write_json(job / "audio" / "loudnorm.json", loud)
    fonts_link = job / "fonts"
    if not fonts_link.exists():
        fonts_link.symlink_to(settings.fonts_dir, target_is_directory=True)

    rp = settings.render_preset(preset)
    sub = settings.section("subtitles")
    out = {"episode_id": ep, "frame_count": n, "lipsync_qc": lqc["status"], "formats": {}}
    for f in fmts:
        prof = profiles[f]
        spec = {"fps": fps, "frame_count": n, "format": {"id": f, "width": prof["width"], "height": prof["height"]},
                "render": {**rp, "render_settings": cast[speaker]["reg"].get("render_settings") or {}},
                "lighting": env["lighting"][scene["lighting_preset"]], "camera": cams[f],
                "frames_dir": str(job / "frames" / f),
                "characters": [{**{k: v for k, v in ch.items() if k not in ("eye_h", "addressee")},
                                "look_at": cams[f]["location"]} for ch in chars]}
        _write_json(job / "scenes" / f"build_{f}.json", spec)
        scene_blend = job / "scenes" / f"{f}.blend"
        brep = job / "qc" / f"build_{f}.json"
        run_blender(settings, "build_scene.py", ["--spec", job / "scenes" / f"build_{f}.json", "--out", scene_blend,
                                                 "--report", brep], log_dir=logs, name=f"build_{f}", blend_file=set_blend)
        b = json.loads(brep.read_text("utf-8"))
        if b["errors"]:
            raise StageError(f"build {f} failed: {'; '.join(b['errors'])} (logs: {logs})", exitcodes.QC_FAIL)
        frames = job / "frames" / f
        frames.mkdir(parents=True, exist_ok=True)
        first = _clean_frames(frames)
        if first <= n:
            run_blender(settings, "render.py", ["--report", job / "qc" / f"render_{f}.json", "--first", first,
                                                "--last", n], log_dir=logs, name=f"render_{f}", blend_file=scene_blend,
                        timeout_s=int(settings.section("blender").get("timeout_s", 3600)) * 4)
        cues = [ff.Cue((t["frame_start"] - 1) / fps, (t["frame_end"] - 1) / fps + 0.25, t["subtitle_text"])
                for t in timeline["lines"]]
        (job / "subs").mkdir(parents=True, exist_ok=True)
        ff.write_ass(job / "subs" / f"{f}.ass", cues, prof, sub["font_name"])
        mp4 = job / "out" / f"{ep}_{f}.mp4"
        mp4.parent.mkdir(parents=True, exist_ok=True)
        ff.encode_frames(settings, work_dir=job, frames_glob_dir=f"frames/{f}", fps=fps,
                         audio_name="audio/episode_mix.wav", ass_name=f"subs/{f}.ass", out_path=mp4, log_dir=logs,
                         frames=n)
        pct = int(rp.get("resolution_percentage", 100))
        qc = ff.basic_video_qc(settings, mp4, expected_frames=n, fps=fps, width=prof["width"] * pct // 100,
                               height=prof["height"] * pct // 100, log_dir=logs)
        _write_json(job / "qc" / f"final_qc_{f}.json", {"stage": "final_qc", "format": f,
                                                         "status": "pass" if qc.passed else "fail", "checks": qc.checks,
                                                         "tool_versions": {}})
        out["formats"][f] = {"mp4": str(mp4), "qc": "pass" if qc.passed else "fail",
                             "failed": [c["id"] for c in qc.checks if c["status"] != "pass"]}
    _write_json(job / "run_report.json", out)
    return out


def make_reel(settings: Settings, reel_path: Path, preset: str = "mac", fmt: str = "landscape_1920x1080") -> dict:
    """Motion reel: each take is generated and retargeted separately, then played back to back on one character with
    a caption, wide locked-off camera, silent audio. A QC tool for body motion (decision #44)."""
    reel = _yaml(reel_path)
    rid, cid = reel["reel_id"], reel["character_id"]
    prof = settings.format_profile(fmt)
    fps = prof["fps"]
    job = settings.jobs_dir / rid
    logs = job / "logs"
    reg = _yaml(CHAR_REGISTRY / f"{cid}.yaml")
    env = _yaml(ENV_REGISTRY / f"{reel['environment_id']}.yaml")
    set_blend = REPO_ROOT / env["blend"]
    if _sha256(set_blend) != env["sha256"]:
        raise StageError(f"{set_blend.name} changed since make-set (sha256 mismatch)", exitcodes.CONFIG)
    seed = int(reel.get("seed", 0))
    rmap = json.loads((REPO_ROOT / reg["rig"]["retarget_map"]).read_text("utf-8"))
    rig = Path(reg["rig"]["retarget_map"]).stem.split("__", 1)[1]
    gen_map = json.loads((REPO_ROOT / "maps" / f"sprongmotion__{rig}.json").read_text("utf-8"))
    takes = []
    for i, row in enumerate(reel["takes"]):
        cap, sec, prompt = row[:3]
        place = row[3] if len(row) > 3 else "spot_A"
        t = {"name": f"r{i:02d}", "caption": cap, "seconds": float(sec), "place": place,
             "blocks": [{"seconds": float(sec), "seed": (seed + i) % (2 ** 31), "prompt": prompt}]}
        if place == "floor" or place.startswith("seat_"):  # sit on the ground or on whatever the seat marker is on
            height = 0.0 if place == "floor" else float(env.get("seats", {})[place])
            t["seat"] = {"height": height, "clearance": float(gen_map.get("seat_clearance_m", 0.12))}
        takes.append(t)
    made = generate_takes(settings, takes, reg, job / "motion", "reel")
    body, cues, placements, cursor = [], [], [], 1
    for t, m in zip(takes, made):
        frames = round(t["seconds"] * fps)
        body.append({"action_id": t["name"], "action": m["action"], "frame_start": cursor, "frame_end": cursor + frames,
                     "blend_in": 0})
        cues.append(ff.Cue((cursor - 1) / fps, (cursor - 1 + frames) / fps, t["caption"]))
        mk = list(env["markers"]["spot_A" if t["place"] == "floor" else t["place"]])
        if t["place"].startswith("seat_") and (m.get("sit") or {}).get("seated"):
            # stand where the seated pelvis will land on the seat: the take's seated pelvis offset, turned to the seat
            px, py = m["sit"]["pelvis_xy"]
            a = math.radians(mk[2])
            mk = [mk[0] - (px * math.cos(a) - py * math.sin(a)), mk[1] - (px * math.sin(a) + py * math.cos(a)), mk[2]]
        placements.append({"frame": cursor, "marker": mk})
        cursor += frames
    n = cursor - 1
    fmap = _yaml(FACE_MAPS_DIR / f"{reg['face']['map']}.yaml")
    ex = fmap["extras"]
    silent = {"fps": fps, "channels": {"VIS_sil": [1.0] * n, "JAW_open": [0.0] * n}}
    perf = perform_line(silent, "neutral", 0.0, line_seed(rid, cid))
    marker = env["markers"]["spot_A"]
    cam = camera_for({**settings.section("cameras")[prof["camera_preset_set"]]["wide"], "name": "wide"},
                     reg["heights_m"]["eye"], marker)
    cam["follow"] = {"armature": reg["armature"], "bone": rmap["root"]["target"], "smooth_s": 1.0,
                     "cuts": [p["frame"] for p in placements[1:]]}
    rp = settings.render_preset(preset)
    spec = {"fps": fps, "frame_count": n, "format": {"id": fmt, "width": prof["width"], "height": prof["height"]},
            "render": {**rp, "render_settings": reg.get("render_settings") or {}},
            "lighting": env["lighting"][reel["lighting_preset"]], "camera": cam, "frames_dir": str(job / "frames"),
            "characters": [{"character_id": cid, "blend": str(REPO_ROOT / reg["blend"]), "collection": reg["collection"],
                            "armature": reg["armature"], "marker": placements[0]["marker"],
                            "placements": placements, "properties": rmap.get("properties", {}),
                            "body_library": made[0]["library"], "body": body, "face": perf["channels"],
                            "head": perf["head"], "gaze": perf["gaze"], "head_bone": ex["head_bone"],
                            "eye_bones": ex["eye_bones"], "head_aim_influence": ex.get("head_aim_influence", 0.6),
                            "look_at": cam["location"]}]}
    _write_json(job / "build.json", spec)
    _write_json(job / "takes.json", [{**{k: t.get(k) for k in ("name", "caption", "seconds", "place", "seat", "blocks")},
                                     "sit": m.get("sit"), "collision_frames": m.get("collision_frames")}
                                    for t, m in zip(takes, made)])
    brep = job / "build_report.json"
    run_blender(settings, "build_scene.py", ["--spec", job / "build.json", "--out", job / "reel.blend", "--report", brep],
                log_dir=logs, name="build", blend_file=set_blend)
    b = json.loads(brep.read_text("utf-8"))
    if b["errors"]:
        raise StageError(f"reel build failed: {'; '.join(b['errors'])} (logs: {logs})", exitcodes.QC_FAIL)
    frames = job / "frames"
    frames.mkdir(parents=True, exist_ok=True)
    first = _clean_frames(frames)
    if first <= n:
        run_blender(settings, "render.py", ["--report", job / "render.json", "--first", first, "--last", n],
                    log_dir=logs, name="render", blend_file=job / "reel.blend",
                    timeout_s=int(settings.section("blender").get("timeout_s", 3600)) * 4)
    mix_dialogue([], n, fps, job / "audio" / "silence.wav")
    ff.write_ass(job / "captions.ass", cues, prof, settings.section("subtitles")["font_name"])
    fonts_link = job / "fonts"
    if not fonts_link.exists():
        fonts_link.symlink_to(settings.fonts_dir, target_is_directory=True)
    mp4 = job / f"{rid}.mp4"
    ff.encode_frames(settings, work_dir=job, frames_glob_dir="frames", fps=fps, audio_name="audio/silence.wav",
                     ass_name="captions.ass", out_path=mp4, log_dir=logs, frames=n)
    return {"reel_id": rid, "mp4": str(mp4), "frames": n, "takes": len(takes)}

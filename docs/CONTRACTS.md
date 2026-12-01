# Spec v2 contracts (normative companion)

Companion to `Automated 3D Animation Studio - Spec v2.md`, which cites it as **C§n**. The spec states intent and policy; this file fixes the exact names, fields, values and exit codes that code must match. Change both together.

## 1. Stage I/O

Paths are relative to `workspace/jobs/<job_id>/` (`job_id = episode_id`). Stages 11-15 and 17-19 run per format. Fail codes are from C§2.

| # | Code | Reads | Writes | Fail |
|---|---|---|---|---|
| 1 | `llm/ideas.py` | bible, `genres.yaml`, registry, DB fingerprints | `idea.json` | No survivor after 2 regenerations: 66, hold slot |
| 2-3 | `llm/writer.py`, `llm/critic.py` | idea, bible | `script_v<n>.txt`, `critique_v<n>.json` | Any score <7 after 2 refines: 66, hold; quota: 75 |
| 4 | `llm/planner.py`, `validators.py` | final script, critique, registry enums | `episode_plan.json`, `qc/plan_qc.json` | Invalid after 3 repairs and the fallback chain: 65 |
| 5 | `resolver.py` | plan, registry, `voices.yaml`, settings | `resolved_plan.json` | Unknown id: 65 |
| 6 | TTS worker (`venvs/tts_<engine>`) | resolved plan, voice references | `tts/<line_id>.wav` (48 kHz mono s16), `tts/results.jsonl` | OOM or timeout: 75; engine error: 66 |
| 7 | `qc/tts_qc.py` (`venvs/asrqc`) | `tts/*` | `qc/tts_qc.json` | 66 |
| 8 | `align/` (`venvs/align`) | `tts/*.wav`, `tts_text` | `lipsync/<line_id>.json`, `qc/lipsync_qc.json` | 66 → Rhubarb → hold |
| 9 | `timeline.py` | resolved plan, `results.jsonl` | `timeline.json` | Duration outside window: 65 with line_ids; the runner sends them to stage 2 in refine mode and reruns 3-9 for the changed lines only (≤2 rounds) |
| 10 | `performance.py` | timeline, clip catalog | `performance.json` | No clip for an action on this rig: 65 |
| 11 | `editor.py` (per format) | timeline, performance, set metadata, profile | `cameras_<fmt>.json` | No valid camera: 66 |
| 11b | `trace.py` (once) | outputs of 9-11, registry | `resolved_trace.json` (holds `cameras.<fmt>`) | 65 |
| 12 | `blender_engine/build_scene.py` | trace, lipsync, asset `.blend`s | `scenes/<fmt>.blend` | 3, 75 or 78 |
| 13 | `blender_engine/qc_scene.py --qc-only` | `scenes/<fmt>.blend` | `qc/blender_qc_<fmt>.json` | 66 |
| 14 | `blender_engine/render.py` | `scenes/<fmt>.blend` | `frames/<fmt>/f_000001.png…`, `qc/render_<fmt>.json` | 75, then resume |
| 15 | `qc/frame_qc.py` | frames | `qc/frame_qc_<fmt>.json`, `qc/contact_<fmt>.png` | 66, or a VLM flag → hold |
| 16 | `mix.py` | timeline, tts, audio assets | `audio/episode_mix.wav`, `audio/loudnorm.json` | 66 |
| 17 | `subtitles.py` | timeline | `subs/<fmt>.ass`, `subs/episode.srt`, `qc/subtitle_qc_<fmt>.json` | 66 |
| 18 | `encode.py` | frames, mix, ASS, fonts | `out/<episode_id>_<fmt>.mp4` | 75 |
| 19 | `qc/final_qc.py` | MP4, frames | `qc/final_qc_<fmt>.json` | 66 |
| 20 | `package.py`, `credits.py` | trace, registry, `licences.yaml` | `package.json`, `credits.txt`, `thumbs/<fmt>.png`, `qc/package_qc.json` | 66 |
| 21 | `review.py` | package, holds | `review.json` | Waits |
| 22 | `publish.py` | package, review | `publish.json` | Quota: 75 |

- **Atomic writes.** Each attempt writes into `.tmp/<stage>_<attempt>/` using the final relative paths, moves each file into place with `os.replace`, and only then commits `stage_runs.status='done'`. That DB row is the completion marker; files without one are overwritten. (A whole directory cannot be `os.replace`d onto a shared `qc/`.)
- **Logs:** `logs/<stage>_<attempt>.<tool>.{stdout,stderr}.log`.
- **QC JSON shape (every stage):**

  ```
  {"stage", "format", "status": "pass|fail|incomplete",
   "checks": [{"id", "status": "pass|warn|fail|incomplete", "value", "threshold", "detail"}],
   "tool_versions": {}}
  ```

- **Smoke outputs [P0-Mac]:** `workspace/jobs/smoke_<YYYYmmdd_HHMMSS>/{smoke_result.json, render_report.json, subtitle_check.png, logs/}` and `$OUTPUT_DIR/smoke_<ts>.mp4`; exit 0 on pass, 66 on fail. Checks: streams, h264 High, yuv420p, bt709 tags, resolution, 24/1, 48 frames, AAC 48 kHz, A/V sync, no black frames, peak < -0.5 dBFS.
- **Episode outputs:** MP4s stay in `jobs/<id>/out/`; `package` hard-links them to `$OUTPUT_DIR/<episode_id>/`.

## 2. Exit codes and mapping

| Code | `exitcodes.py` name | Meaning | Runner action |
|---|---|---|---|
| 0 | OK | Pass | Next stage |
| 2 | USAGE | Bad CLI args, nothing to check | None |
| 3 | BLENDER_PYTHON_ERROR | Uncaught exception in `blender_engine` (`--python-exit-code 3`) | Fail fast, keep logs |
| 65 | INVALID_INPUT | Plan or input fails validation; licence PENDING | Plan: re-plan with the errors verbatim (≤2), then fail. Other input: fail |
| 66 | QC_FAIL | A QC check failed, or was INCOMPLETE (`error_class=incomplete`) | Fail: re-seed or regenerate (≤2), then fallback engine, then hold. INCOMPLETE: hold at once, no re-seed |
| 70 | INTERNAL | Uncaught orchestrator exception | Fail fast |
| 75 | TRANSIENT | Timeout, OOM, network, quota, GPU gate not met | Back off and retry (≤3); quota waits for its reset |
| 78 | CONFIG | Missing or wrong binary or version, ffmpeg missing a filter, asset sha256 mismatch, `autoexec_fail` on a certified rig, NVIDIA not used | Fail fast; `doctor` explains |

- `blender_runner` passes 0, 3, 65, 66, 75 and 78 through unchanged. rc 1 becomes 70. A negative rc (killed by a signal) becomes 75 the first time, then 70.
- Blender scripts exit only with `sys.exit(<int>)`: in Blender 5.2.5, `sys.exit(65)` inside a `-P` script reaches the caller as 65, but `raise SystemExit("msg")` exits 1. `assert_version()` logs the problem, then calls `sys.exit(78)`.
- `main()` returns a `StageError`'s own code; any other exception logs the traceback and returns 70.
- `check_ffmpeg()` failures, missing binaries, wrong versions, sha256 mismatches and `autoexec_fail` on a certified rig are 78, never 75.

## 3. Plan and trace schemas

### 3.0 Example plan (`episode_plan.json`)

```json
{
  "schema_version": "2.0", "episode_id": "ep_0001", "series_id": "s1", "bible_version": 1,
  "idea_id": "idea_0001", "language": "hi", "genre": "entertainment", "story_template_id": "misunderstanding",
  "logline": "...", "outcome_summary": "...", "target_duration_s": 55,
  "format_profile_id": "shorts_1080x1920", "also_render": ["landscape_1920x1080"],
  "audience": {"kids_directed": false, "signals": []},
  "facts": [],
  "scenes": [{
    "scene_id": "sc1", "environment_id": "kitchen_indian_v1", "lighting_preset": "warm_morning",
    "ambience_id": "kitchen_morning", "music_cue": {"mood": "upbeat", "intensity": 0.4},
    "cast": [{"character_id": "dadi_mpfb_v1", "variant_id": "cream_saree", "initial_marker": "chair_1", "initial_posture": "sit"},
             {"character_id": "rohan_dl_v1", "variant_id": "default", "initial_marker": "spot_A", "initial_posture": "stand"}],
    "timeline": [
      {"type": "line", "id": "l1", "speaker": "dadi_mpfb_v1", "addressee": "rohan_dl_v1",
       "subtitle_text": "बेटा, आज सुबह इतनी जल्दी कैसे उठ गए?", "tts_text": "बेटा, आज सुबह इतनी जल्दी कैसे उठ गए?",
       "emotion": "happy", "intensity": 0.6, "delivery": "normal",
       "emphasis_word_indices": [3], "pause_after_ms": 300, "gesture_hint": "none"},
      {"type": "beat", "id": "b1", "character": "rohan_dl_v1", "reaction_id": "shrug", "pause_after_ms": 0},
      {"type": "move", "id": "e1", "character": "rohan_dl_v1", "kind": "walk_to", "to_marker": "spot_B",
       "anchor": {"event": "b1", "edge": "end", "offset_ms": 0}},
      {"type": "sfx", "id": "e2", "sfx_id": "kettle_whistle", "anchor": {"event": "l1", "edge": "start", "offset_ms": 200}}],
    "coverage": [{"covers": ["l1"], "intent": "establish"}, {"covers": ["b1"], "intent": "reaction"}]
  }],
  "packaging": {"title_hi": "...", "description_hi": "...", "tags": [],
                "thumbnail": {"character": "dadi_mpfb_v1", "expression": "surprised"}}
}
```

### 3.1 Enum sources, ranges and ids

| Field | Source |
|---|---|
| genre, story_template_id | `genres.yaml` |
| format_profile_id, also_render | settings `format_profiles` (minus `smoke_*`/`golden_*`), filtered by the genre's `allowed_formats`; `also_render` ≤1 entry, different from `format_profile_id` |
| character_id, variant_id | Registry; a speaker is tier A/B, or C within spec §7.3 limits |
| addressee | A cast `character_id`, `"camera"` (presenter genres) or null |
| environment_id, lighting_preset, markers | `registry/environments/<id>.yaml` |
| emotion, thumbnail.expression | neutral, happy, sad, angry, surprised, scared |
| delivery | normal, soft, loud, fast, slow |
| reaction_id, gesture_hint | `actions.yaml` (gesture_hint also allows `none`) |
| move.kind | walk_to, sit_down, stand_up, turn_to |
| sfx_id, ambience_id, music mood | `sfx.yaml`, `music.yaml` |
| coverage.intent | establish, dialogue, reaction, emphasis, insert |
| audience.signals, rule_ids | `audience_rules.yaml` (the same ids the critic emits) |
| review | `status`: pending, held, approved, rejected, rerolled; `decision`: approve, reroll, reject or null; `holds[]`: `{reason: ambiguous_audience\|policy_flag\|uncertain_fact\|vlm_flag\|qc_incomplete, stage, detail}` |

- **Ranges:** intensity 0-1; `pause_after_ms` 0-2000. `emphasis_word_indices` are 0-based over `tts_text` split on whitespace after removing punctuation.
- **Timing:** every event has an `id`. `line` and `beat` events play in array order, each starting after the previous one ends plus its `pause_after_ms`. `move`, `sfx` and `gesture` are overlays with `"anchor": {"event", "edge": "start|end", "offset_ms"}` and never advance the clock.
- **Coverage:** each event appears in at most one coverage entry; uncovered events default to `dialogue`.
- **Facts:** `facts[]` items are `{fact_id, claim_hi, line_ids[]}`; confidence lives in the critique file.
- **Markers:** Empties `spot_<A-Z>` and `chair_<n>`, each chair with a child `chair_<n>.seat`. Plans use `spot_A` and `chair_1`; `sit` requires a `chair_*` marker.
- **Ids:** `ep_\d{4}`, `idea_\d{4}`; character `^[a-z][a-z0-9]*_(dl|rain|snow|mpfb)_v\d+$`; environment `^[a-z][a-z0-9_]*_v\d+$`; voice `^hi_[fm]_[a-z]+_[a-z]+_v\d+$`; events `l\d+`, `b\d+`, `e\d+`; scenes `sc\d+`; smoke jobs `smoke_YYYYmmdd_HHMMSS` [P0-Mac].
- **Seeds:** `int(sha1(f"{episode_id}:{line_id}:{attempt}").hexdigest()[:8], 16)`; performance and camera seeds use `episode_id:scene_id:event_id:character_id`.

### 3.2 `resolved_trace.json`

Pydantic model `orchestrator/models/trace.py`; generated schema `schemas/resolved_trace.v1.schema.json`. `blend` paths are repo-relative.

```
{"schema_version": "trace.1", "episode_id", "fps": 24, "frame_count": N,
 "formats": {"<fmt>": {"width", "height"}},
 "assets": {
   "set": {"environment_id", "blend", "sha256"},
   "characters": [{"character_id", "variant_id", "blend", "sha256", "collection": "CHR-<id>", "face_type"}]},
 "scenes": [{
   "scene_id", "frame_start", "frame_end", "lighting_preset",
   "characters": [{
     "character_id",
     "initial": {"marker", "posture"},
     "body": [{"action_id", "variant", "frame_start", "frame_end", "blend_in", "speed", "mirror"}],
     "moves": [{"kind", "to_marker", "frame_start", "frame_end"}],
     "face": {
       "lipsync": [{"line_id", "file": "lipsync/<id>.json", "sha256", "frame_start"}],
       "channels": {"<channel>": [[frame, value], ...]}}}],
   "cameras": {"<fmt>": [{"camera_id", "preset", "lens_mm", "frame_start", "location", "look_target", "dof_target"}]},
   "cuts": {"<fmt>": [{"frame", "camera_id"}]}}],
 "render": {"preset": "final"}}
```

### 3.3 `lipsync/<line_id>.json`

```
{"line_id", "fps": 24, "lead_frames": 1, "start_frame_rel": 0, "source": "vakyansh|rhubarb",
 "wav_sha256", "channels": {"VIS_PP": [...], ..., "JAW_open": [...]}}
```

Each channel holds one value in 0-1 per frame. Channel ids are spec §7.5's.

### 3.4 Resolved block and TTS records

The resolver adds this block to `resolved_plan.json`; orchestrator-only fields never come from the LLM.

```json
"resolved": {
  "audience": {"made_for_kids": false, "rule_ids": ["no_kids_signals"], "ambiguous": false},
  "formats": {"shorts_1080x1920": {"camera_preset_set": "vert_v1"}, "landscape_1920x1080": {"camera_preset_set": "land_v1"}},
  "voices": {"dadi_mpfb_v1": "hi_f_elder_family_v1", "rohan_dl_v1": "hi_m_young_user_v1"},
  "seeds": {"l1": 2914408731}, "novelty": {"max_cosine": 0.71, "nearest": "ep_0007"},
  "synthetic_media": {"ai_music": true},
  "review": {"mode": "approve_first_n", "required": true, "holds": [], "status": "pending", "decision": null, "decided_at": null},
  "hashes": {"registry": "…", "tools": "…"}
}
```

- `LineSpec`: `line_id, tts_text, voice_id, emotion, intensity, delivery, seed, ref_wav, ref_text, out_wav`.
- `LineResult`: `line_id, wav, duration_s, sample_rate, engine, model_revision, seed, attempt, sha256, error`.

## 4. `check-character`

### 4.1 Input

- One or more PATHs (folder, model file or `.zip`), or `--all` (sub-folders of `assets/incoming/` only).
- The folder name is the intake name, `^[a-z][a-z0-9_]{1,30}$`, with no version suffix.
- Formats in priority order: `.blend`, `.fbx`, `.glb`, `.gltf`, `.vrm` (imported as glTF, VRM metadata ignored), `.usd*`, `.obj`. `.dae` is a FAIL (removed in 5.x). `rigged.*` is the Mixamo body-rig donor.
- `source.yaml`: required `title, url, author, licence`; optional `age_group: child|teen|adult|elder`, `gender: female|male`, `intended_role: lead|supporting|extra`, `tags: []`, `notes`. No `name` field. If the file is missing, a template is written and the licence is PENDING.
- `licence_page.png|jpg|pdf`: a warning at check time, required at certification.

### 4.2 Output and exit codes

- `workspace/character_checks/<name>/{report.json, report.md, facts.json, previews/{full_body,face_neutral,face_mouth_open}.png, logs/}`; `report.md` is copied to `assets/incoming/<name>/CHECK_RESULT.md`. `face_mouth_open.png` is rendered only when a mouth-open key exists.
- `report.json`: `name, model, source, final_tier` (A, B, C, PENDING, FAIL or INCOMPLETE), `technical_tier`, `licence{status, canonical, reason, attribution_required}`, `credit_line`, `checks[]` (C§1 shape), `next_steps_user[]`, `next_steps_claude[]`, `previews{}`, `sha256{relpath: hex}` for every model and zip, `checker_version`, `blender_version`.

| Result | Exit |
|---|---|
| All items A, B or C | 0 |
| Any PENDING and no FAIL | 65 |
| Any FAIL or INCOMPLETE | 66 |
| Blender missing or wrong version | 78, before grading |
| Nothing to check | 2 |

### 4.3 Detection rules

Names are lowercased with non-alphanumerics removed. The lists live in `blender_engine/face_names.py`, which has no `bpy` import and is used by both the inspector and the orchestrator.

| Check | Rule |
|---|---|
| ARKit-52 | Apple's 52 names. A key matches if its normalized name ends with the ARKit name; `Left`/`Right` also match `L`/`R` (e.g. `mouthSmile_L`). ARKit-lip subset (16): jawOpen, mouthClose, mouthFunnel, mouthPucker, mouthSmileL/R, mouthPressL/R, mouthRollLower/Upper, mouthLowerDownL/R, mouthUpperUpL/R, mouthStretchL/R |
| Oculus-15 | `sil PP FF TH DD kk CH SS nn RR aa E I O U`; match `(^\|[^a-z])(viseme\|v)[_.\s-]?<name>$`, ignoring case, with aliases ih→I, oh→O, ou→U |
| VRM vowels | VRM 0.x `A I U E O`; VRM 1.0 `aa ih ou ee oh`; VRoid `Fcl_MTH_A…O`; `あいうえお`; `(mth\|mouth\|vrm\|blendshape\|vowel)[_.\s-]*[aiueo]$` |
| CC/iClone visemes | V_Open, V_Explosive, V_Dental_Lip, V_Tight_O, V_Tight, V_Wide, V_Affricate, V_Lip_Open |
| Blink | ARKit eyeBlink*, or a name containing blink, eyeclose, eyesclosed, closeeye or まばたき |
| Brows | ≥2 ARKit brow keys, "brow" in a key name, or ≥2 brow bones |
| Mouth interior | teeth, tooth, tongue, gum, mouthinner, innermouth or oralcavity in object or material names |
| Eyes | eyeball, iris, pupil, cornea or sclera; or "eye" not followed by brow, lash or lid; or an eye bone |
| Keys must move | A key counts only if its maximum vertex offset from its `relative_key` is ≥ `min_shape_delta_rel` (0.0005) × model height, read with `foreach_get` and numpy |
| `rig_type` | `mixamo`: a `mixamorig*` bone; `vrm_humanoid`: `J_Bip_*`; `character_creator`: `CC_Base_*`; `cloudrig`: DEF- and ORG- bones plus CTR- or MSTR- bones, or "cloudrig" in armature properties or text names; `rigify`: DEF- and ORG-, not cloudrig; otherwise `generic` or `none` |
| Humanoid | ≥14 of 16 slots: hips, spine, neck, head, and L/R upper_arm, forearm, hand, thigh, shin, foot |
| Rest pose | Upper-arm elevation <15° is T-pose; 15-60° is A-pose |
| Scale | Height within `height_range_m` [0.3, 3.0] |

### 4.4 Tiers

- **Technical tier = the lower of body and face.**
  - Body A: a humanoid rig with skinned meshes. Body B: no rig (Mixamo needed), or a humanoid rig with no skinned meshes. Body C: a non-humanoid rig.
  - Face A: a speech set plus blink, eyes, brows and mouth interior. Face B: a speech set missing any of those, or partial controls (VRM ≥4, Oculus ≥5, ARKit-lip ≥4, CC ≥5, or ≥10 face bones). Face C: a mouth-open key or jaw bone only, or nothing.
- **Speech set:** Oculus ≥10 including PP, FF, aa, O and U; or ARKit-lip ≥10 including jawOpen, mouthClose, mouthFunnel, mouthPucker, and either mouthPressL/R or mouthRollLower/Upper.
- **Overrides:** FAIL on import failure, 0 meshes, more triangles than `max_tris_fail`, a missing image used by the character's own materials (`textures.missing_character_count`), or a missing linked library; other missing images (e.g. a world HDRI on the author's disk) are a warning only; licence denied: FAIL; licence unknown: PENDING (the technical tier is kept); Blender timeout or crash: INCOMPLETE, not FAIL.
- **Settings keys** (`settings.yaml: character_check`): `tiers: {a_min_speech: 10, b_min_vrm: 4, b_min_oculus: 5, b_min_arkit_lip: 4, b_min_cc: 5, b_min_face_bones: 10, humanoid_min_slots: 14}`, `min_shape_delta_rel: 0.0005`, `height_range_m: [0.3, 3.0]`, `timeout_s: 900`, `max_tris_warning: 300000`, `max_tris_fail: 2000000`, archive limits `max_unzipped_mb: 4096`, `max_members: 20000`, `max_ratio: 200` (one nesting level).

### 4.5 Test fixture

`tests/fixtures/make_test_characters.py` [P0-Mac] must produce, and a `blender`-marked test must assert: `synth_a_arkit` A, `synth_b_vrm` B, `synth_c_static` C, `synth_nc` FAIL, `synth_mixamo` A. Add `blend_char` and `zipped_char` (they have results under `workspace/character_checks/` but are not in the fixture's docstring).

## 5. Settings and config keys

- **`format_profiles.<id>`:** `width, height, fps, duration_s: [min, max]`, `safe_zone: {top, bottom, left, right}` (fractions), `subtitle: {alignment: 2, margin_v, font_size, max_lines: 2, max_chars_per_line, max_cps: 20}`, `camera_preset_set`. Shorts: safe zone 0.10/0.27/0.05/0.13, 20 characters per line. Landscape: 0.05 on every side, 38 characters per line. Test profiles: `smoke_1280x720`, `golden_320x180`, `golden_180x320`.
- **Format camera rules:** lenses (start): Shorts 24-28 mm wides, 35-50 mm singles, 50-65 mm CU; landscape 24-28, 35, 50 and 65-85 mm. Composition: Shorts singles dominate, eyes in the upper middle of the safe zone, no side-by-side wides; landscape Toric two-shots with A at x=0.33 and B at x=0.67.
- **ffmpeg self-check (`check_ffmpeg()`):** the version line matches `ffmpeg version n?9.1`; filters `ass, loudnorm, ebur128, blackdetect, freezedetect, silencedetect, sidechaincompress, libvmaf` exist; `-version` lists `--enable-libass` and `--enable-libharfbuzz`. Any miss is 78.
- **`genres.<id>`:** `templates[], allowed_formats[], default_format, duration_s{min, max, default}, max_lines, weight, music_moods[]`. For "Either", default to Shorts if ≤60 s.
- **`render_presets`:** keep `smoke`, `preview` and `final`; add `resolution_scale`, plus `mac_preview` (0.5, 16 samples), `fallback_final` (0.667, 32) and `thumbnail` (CYCLES, 256, OptiX). The [P0-Mac] tag on `final` covers only engine, samples, raytracing and fast_gi.
- **`isolation`:** `{gpu_lock: workspace/locks/gpu.lock, render_slots: 1, vram_tolerance_mb: 100, min_free_ram_gb: 8, gpu_baseline_file: workspace/gpu_baseline.json}`. GPU gate: pass when `nvidia-smi --query-compute-apps=pid --format=csv,noheader` prints nothing, `memory.used` ≤ baseline + tolerance and `MemAvailable` ≥ the RAM floor; otherwise wait and return 75. `doctor --record-gpu-baseline` writes the baseline.
- **Other keys:** `render.monthly_frame_budget`, `review.{mode, first_n, ypp_accepted}`, `cast.c_tier_max_lines`, `llm.kids_directed_route`, `lipsync.lead_frames: 1`.
- **`config/licences.yaml`:** `rf_hosts` (blenderkit.com, cgtrader.com, turbosquid.com, fab.com), `trusted_script_sources` (studio.blender.org), `denied_ip_terms`, `denied_tags` (createdwithai, meshy, tripo, ai-generated, fanart).
- **`config/quality_gates.yaml`** (one starting value per spec §10 range):

  | Key | Start |
  |---|---|
  | `tts.cer_max` | 0.12 (fail only if both ASRs exceed it) |
  | `tts.max_insertion_run` | 3 words |
  | `tts.ecapa_min` | 0.60 |
  | `tts.duration_ratio` | [0.6, 1.6] |
  | `tts.vad_edge_max_ms` | 300 |
  | `lipsync.jaw_rms_r_min` | 0.5 (lag within lead ±1 frame) |
  | `lipsync.max_changes_per_s` | 12 |
  | `frame.magenta_max_frac` | 0.001 |
  | `final.av_sync_max_s` | 1/24 (R§4.11) |
  | `final.vmaf_min` | 95, against the PNG sequence before frames are deleted |
  | `final.lufs` | [-14.5, -13.5] |
  | `final.true_peak_max` | -1.0 |
  | `timeline.pre_tts` | [-0.13, +0.03] of `target_duration_s` |
  | `timeline.post_tts` | [-0.17, +0.03] of `target_duration_s`, and ≤ every rendered format's maximum |

## 6. Code gaps in the P0-Mac code

**Closed on 2026-12-02** (34 reproduced review findings + the check-character gaps): exit codes 2/70/78 and the C§2
runner mapping; `STUDIO_BLENDER_VERSION` version gate (exit 78); minimal Blender env; C§1 check records; `face_names.py`;
vertex-delta "keys must move"; VRM 1.0 names, brows, speech-set rule; script/driver/library/outside-path audit;
archive limits; per-item `source.yaml` resolution; closed licence allowlist + `config/licences.yaml`; INCOMPLETE,
`sha256`, `checker_version`; ffmpeg self-check, freeze/silence QC, font check; `pyproject.toml` markers, `tools/ci.sh`.

**Still open (P1):**
- Linked `.blend` libraries are read by Blender when the file opens, before the inspector runs, and importers may
  open referenced files during import (OBJ `mtllib`, FBX/glTF image lookups). These are recorded
  (`scripts.linked_libraries`, `scripts.outside_paths`) and outside images are blanked before previews, but not
  blocked. Certification must FAIL on any outside path.
- A negative Blender rc maps to 75 on attempt 1 and 70 after (C§2), but P0 has no runner/DB to count attempts.
- Bone matching does not support MMD Japanese or `mmd_tools` English names; VRM expression presets are not aliased.
- C§5 keys not yet in `settings.yaml`: render_presets additions, `isolation`, `review`, `cast`, `llm`, `lipsync`;
  `basic_video_qc` does not read `quality_gates.final.av_sync_max_s` yet; pyright runs only if installed.
- Keep concurrent inspections to about 4 (16 parallel Metal preview renders crashed once).

## 7. Repository layout

`[P0]` marks what is implemented in P0 (Mac). Everything else is planned.

```text
3d-gen-auto/
├── Automated 3D Animation Studio - Claude Code Spec.md   # v1, superseded
├── Automated 3D Animation Studio - Spec v2.md            # the spec
├── Research - Open-Source Landscape and Plan Review.md   # report (R§)
├── .gitignore  .env.example  requirements-core.txt       # [P0]  (.env local, ignored)
├── pyproject.toml  requirements-<venv>.txt/.lock
├── config/
│   ├── settings.yaml        # [P0] per-OS paths, format profiles, render presets, check thresholds
│   ├── genres.yaml audience_rules.yaml quality_gates.yaml licences.yaml voices.yaml hindi_lexicon.yaml
│   └── face_maps/  registry/{characters/,environments/,actions.yaml,sfx.yaml,music.yaml}
├── schemas/                 # generated: episode_plan.v2, resolved_trace.v1
├── series/                  # bible.yaml, rotation state
├── orchestrator/
│   ├── __init__ main settings exitcodes blender_runner ffmpeg_tools smoke_test character_check licences  # [P0]
│   ├── db cache runner gpu_lock validators resolver timeline trace text_norm performance editor mix subtitles encode
│   ├── models/ llm/ tts/ align/ qc/
│   └── certify_character voice_check novelty variety credits package review publish
├── workers/                 # one entry module per venv; imports nothing from orchestrator
├── blender_engine/          # pure bpy + stdlib + bundled numpy
│   ├── common smoke_scene inspect_character                                                   # [P0]
│   └── face_names build_scene characters animation facial cameras lighting render qc_scene certify
├── tools/                   # ci.sh, sync_assets.sh, retarget_library.py, ffmpeg-n9.1/ (Ubuntu), sign renderer
├── maps/                    # frozen retarget maps
├── assets/                  # git-ignored binaries (fonts excepted)
│   ├── fonts/  incoming/<name>/                                                               # [P0]
│   ├── characters/ environments/ animations/ audio/{music,sfx,ambience,ir}/
│   ├── raw/mixamo/          # never committed
│   └── voices/<voice_id>/   # recordings + transcripts + consent.yaml, never committed
├── docs/                    # [P0] CHARACTER_INTAKE.md, CONTRACTS.md; P0 (pending) VOICE_RECORDING.md, RUBRIC.md, BAKEOFF.md
├── tests/                   # [P0] unit tests, fixtures/make_test_characters.py; later goldens
├── venvs/                   # git-ignored engine venvs
└── workspace/               # git-ignored: jobs/, character_checks/, locks/, tts_store/, cache/, output/, production.sqlite
```

## 8. Command lines

```
# build and render; -y only as spec §2.5 allows, otherwise -Y; render.py asserts (5, 2) and checks bpy.app.autoexec_fail
$BLENDER_BIN -b --factory-startup -y --python-exit-code 3 --log-level info <set>.blend \
  -P blender_engine/build_scene.py -- --trace <job>/resolved_trace.json --format <fmt> --out <job>/scenes/<fmt>.blend
$BLENDER_BIN -b --factory-startup -y --python-exit-code 3 <job>/scenes/<fmt>.blend \
  -P blender_engine/render.py -- --out <job>/frames/<fmt> --first <first_missing> --last <N> --report <job>/qc/render_<fmt>.json
```

Encode (run with the job folder as the working directory; `fonts` is a symlink to `assets/fonts`; the mix is already exactly N/24 s):

```
-framerate 24 -start_number 1 -i frames/<fmt>/f_%06d.png -i audio/episode_mix.wav -map 0:v:0 -map 1:a:0
-vf "ass=subs/<fmt>.ass:fontsdir=fonts:shaping=complex,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709"
-c:v libx264 -profile:v high -preset slow -crf 18 -tune animation -g 12 -keyint_min 12 -sc_threshold 0 -bf 2 -flags +cgop
-colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv
-c:a aac -b:a 384k -ar 48000 -frames:v <N> -movflags +faststart
```

`setparams` is required because ffmpeg 9 carries over the PNG's sRGB tag.

## 9. Tests and CI

- Markers `unit`, `ffmpeg`, `blender`, `gpu`, `e2e` are registered in `pyproject.toml`. The default run is `pytest -m unit`; `blender` and `ffmpeg` tests skip when `doctor` fails.
- Syrupy snapshots; Hypothesis for timeline maths; golden plans rendered in `golden_320x180` and `golden_180x320` (metadata within 1e-4, SSIM ≥0.97, per-platform goldens); the synthetic-character fixture (C§4.5).
- CI is `tools/ci.sh`: pyright with fake-bpy-module-5.2, then `pytest -m "unit or ffmpeg or blender"`. Run it on the Mac before push and on the LOQ after pull.

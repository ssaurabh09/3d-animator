# Automated Hindi 3D Animation Studio: Build Spec v2

> **Status:** master build spec for Claude Code, 2026-12-02. v1 (`Automated 3D Animation Studio - Claude Code Spec.md`) is superseded; never implement from it.
> **Companions:** `Research - Open-Source Landscape and Plan Review.md` (evidence, links, alternatives), cited as **R§n**; `docs/CONTRACTS.md` (exact stage I/O, exit codes, schemas, detection rules, config keys, repo layout, code gaps), cited as **C§n**.
> **Target:** 30 automated Hindi Pixar-style 3D videos a month at Level-2 YouTube quality, in two native formats (Shorts 9:16, landscape 16:9) and mixed genres, with zero routine manual editing.
> **Core principle:** certified reusable 3D assets, deterministic Python orchestration and isolated subprocess stages. AI picks *intent* from validated enums; code does the rest.

Conventions: "est." marks an estimate to be measured. **[P0-Mac]** means implemented in P0 (Mac) and present in the repo; C§6 lists where that code still differs from this spec. R§3.n = item n of report §3; R§1.n = bottom-line item n. "Decision n" = the user's 2026-12-02 answer to R§11 question n.

---

## 1. Scope and success criteria

- **Output:** 30 episodes a month with Hindi audio, burned Devanagari subtitles and an SRT sidecar; one `format_profile_id` plus optional `also_render` each (§5); genres per §6.
- **Level 2:** passes `docs/RUBRIC.md` (written in P0 with 3 reference clips per format; each criterion scored 1-5 against them; pass = every criterion ≥3 and mean ≥4): consistent characters, readable lip-sync, correct eyelines and framing, natural Hindi, clean loudness, no clipping, pops or T-poses.
- **Human time:** one-time: characters, recordings, Mixamo/set/music downloads and curation, native-speaker tests and a bible skim (§13); recurring: about 5 min per episode while the review gate asks, plus holds.
- **Out of scope until P6:** generative video (R§4.13), ComfyUI or generative textures, runtime cloth, and any LLM-written `bpy` or Python.

---

## 2. Hardware, versions and portability

### 2.1 Machines

| | Dev: MacBook Pro M1 Pro | Prod: Lenovo LOQ |
|---|---|---|
| Spec | 16 GB unified, Metal/MLX, no CUDA | Ryzen 7 250, RTX 5050 Laptop 8 GB (Blackwell sm_120), 24 GB RAM, 1 TB, Ubuntu 24.04 |
| Only here | `certify-character`, Blender MCP, TTS dev on the mlx-audio port (outputs tagged `runtime=mlx`), previews (`--dev` outputs are never published) | Production TTS (CUDA, same model id), render, mix, encode, final QC, publish, nightly queue, `production.sqlite` |
| Never run | Kimodo, GEM-X, WanGP, Audio2Face, TRELLIS.2, LongCat | Blender MCP |

Both machines run `check-character`, tests (per-platform goldens), alignment, timeline, performance and cameras with identical results. Render all formats of an episode on one machine (Metal and NVIDIA output differ). Code moves by git; certified assets and the registry move by `tools/sync_assets.sh` (`rsync --checksum`) and are sha256-verified on the LOQ (78 on mismatch).

### 2.2 Pinned versions

| Component | Pin | Notes |
|---|---|---|
| Blender | 5.2 LTS, 5.2.5 (supported to July 2028; Python 3.13) | Mac `/Applications/Blender.app/Contents/MacOS/Blender` [P0-Mac]. Ubuntu `/opt/blender-5.2.5/blender`, official tarball (apt ships 4.0.2) |
| Core Python | 3.12 via uv (`.venv`) | [P0-Mac] |
| ffmpeg | 9.1 | Mac: keg-only Homebrew `ffmpeg-full` (the plain formula lacks libass) [P0-Mac]. Ubuntu: BtbN n9.1 in `tools/ffmpeg-n9.1/` |
| NVIDIA driver | Open modules, ≥580-open | Avoid 615.78.08 (R§5) |
| Libraries | pysubs2 1.9.1, epitran 1.35.3, torchaudio 2.11, libass ≥0.16, mlx-audio ≥0.6.9, `pynini==2.1.6.post1`, fake-bpy-module-5.2 | Requirements files hold ranges; `uv pip compile` writes committed `.lock` files for `uv pip sync` |
| Blender extras | MPFB2 2.0.18, CloudRig, Retarget 6.0.1, Wiggle 2 2.4.0 | Any compiled wheels must be cp313 |
| LLM ids | §4.2 | Not `gemini-3.1-flash-lite` (shuts down 2027-05-07) |

### 2.3 Portability rules (mandatory)

1. **Blender version:** the runner checks `blender --version` against `settings.yaml: blender.required_version` before launch (78 on mismatch) and passes `STUDIO_BLENDER_VERSION=5.2`, which every `blender_engine/` entry script asserts.
2. **No hardcoded paths;** use `pathlib.Path`. Precedence [P0-Mac]: process environment > `.env` > `binaries.<tool>.<darwin|linux>` (if the file exists) > `PATH`. Variables: `BLENDER_BIN`, `FFMPEG_BIN`, `FFPROBE_BIN`, `ASSETS_DIR`, `WORKSPACE_DIR`, `OUTPUT_DIR` [P0-Mac], and `GEMINI_API_KEY` (placeholder until P4). The TTS engine is set per voice in `voices.yaml`, never globally.
3. Every `.blend` uses relative or packed paths; certification enforces this.
4. **Dependencies:** `requirements-core.txt` never includes torch [P0-Mac]. Heavy tools get `venvs/{tts_maya2, tts_chatterbox, tts_zonos3, tts_voxcpm2, align, asrqc, vlm, embed}`, plus `textnorm` for pynini/NeMo unless `pynini==2.1.6.post1` installs cleanly in core on both OSes (decide in P1). Workers live in a top-level `workers/` package that imports nothing from `orchestrator`, run as `venvs/<n>/bin/python -I -m workers.<n> --in <jsonl> --out <jsonl>`. Never pip-install into Blender's Python.
5. **ffmpeg self-check:** `check_ffmpeg()` runs in `doctor` and once per process before any ffmpeg stage, and exits 78 unless ffmpeg is 9.1 with libass, HarfBuzz and every filter the pipeline uses (C§5).

### 2.4 Process, VRAM and RAM isolation (R§3.9)

- Every heavy stage is a subprocess in its own process group, killed as a group on timeout [P0-Mac for Blender].
- **GPU lock:** an exclusive `fcntl.flock` around TTS, QC models, local LLMs and Blender on both machines, with `render_slots: 1`; raise to 2 only if the P0 benchmark shows a gain.
- **LOQ GPU gate** (C§5): no compute apps in `nvidia-smi`, VRAM within 100 MB of the recorded baseline, `MemAvailable` ≥ 8 GB; otherwise wait and return 75. The Mac applies only the lock and the RAM floor.
- **NVIDIA assert:** on Linux, exit 78 unless `qc/render_<fmt>.json: gpu.vendor` contains "NVIDIA" (the P0 smoke records it; Mac: `Apple M1 Pro`/`METAL`). Hybrid-GPU notes in R§5.
- Never run Kimodo (about 16 GB of RAM) or other RAM-heavy tools alongside Blender.

### 2.5 Untrusted files and auto-exec (R§3.13)

- **Inspection:** `check-character` and the asset audit open files with `-b -Y --factory-startup` (auto-exec off), read data only [P0-Mac], and run in a scrubbed environment (`PATH, HOME, TMPDIR, LANG`; no API keys) with a 900-s timeout. They record `bpy.app.autoexec_fail`, `use_module` texts, Python drivers, linked libraries and absolute or out-of-folder paths; extraction rejects absolute paths, `..`, symlinks and zip bombs (C§4.4). A library or image outside the intake folder warns at check time and FAILs certification.
- **`-y` in production** only when `autoexec_allowed(paths)` holds: before launch, the runner has verified that every `.blend` the job opens or links (characters, sets, props) is in `config/registry/` with `requires_autoexec: true` and a whole-file sha256 equal to the `blend_sha256` recorded at certification. This needs no pre-open, catches any edit and covers assets copied to the LOQ; callers cannot force it.
- **Build check:** a build that loads a `requires_autoexec` asset asserts `autoexec_fail is False` and that each module in `registry.<id>.autoexec_texts` ran, else `sys.exit(78)`. Rain and Snow need their rig scripts, so a blanket `--disable-autoexec` runner would silently break them.
- **Baking scripts away** is accepted only if every vertex stays within 1e-4 m of the scripted result on the contract-test frames; otherwise keep the scripts and set `requires_autoexec: true`.

### 2.6 Blender MCP, development only (R§3.14)

- **Primary:** the Blender Lab MCP (5.1+), installed from source (pip-name collision); use `*_for_cli` and `search_api_docs`. **Fallback:** `uvx mcp-for-blender` with `DISABLE_TELEMETRY=true` and `BLENDER_MCP_SAFE_MODE=1` (`blender-mcp` is a stale 2.0.0).
- **Dev Mac and trusted files only;** the MCP runs unguarded code. `doctor` fails if Blender's user prefs enable `use_scripts_auto_execute`. Open a download in the MCP only if its check report shows no auto-run texts or Python drivers, or it comes from a `trusted_script_sources` host. Every working MCP operation becomes a deterministic script; production never depends on the MCP.

---

## 3. Architecture

### 3.1 Pipeline

```text
ONE-TIME:  assets/incoming/<name>/ ─► check-character ─► certify-character ─► config/registry/ (certified only)
           assets/voices/<voice_id>/ ─► check-voice ─► config/voices.yaml
           series/bible.yaml (AI-written, skimmed once)          │ enums, cast, sets, voices, history
PER EPISODE (nightly queue)                                      ▼
 [1] Idea generator (genre rotation + bible + history) ─► idea.json  (novelty + variety gates)
 [2] Writer: free-text Hindi ─► [3] Critic: rubric JSON ──refine ≤2──► [2]
 [4] Planner: schema v2 JSON + validators (≤3 repairs, fallback chain) ─► episode_plan.json
 [5] Resolver: ids, voices, seeds, text norm, audience, formats ─► resolved_plan.json
 [6] TTS (engine venv, GPU lock) ─► [7] TTS QC
 [8] Alignment + visemes + jaw (CPU) ─► lipsync/*.json
 [9] Master timeline ──outside window: offending lines──► [2] refines them; [3]-[9] rerun for those lines (≤2)
[10] Performance generator (face layers, gestures, body)
[11] Camera/editor per format ─► [11b] resolved_trace.json (Blender's only scene input)
     ┌──── for format_profile_id and each also_render entry ────────────────────────────┐
[12] Blender build ─► [13] geometric QC ─► [14] preview + final render ─► [15] frame QC
     └──────────────────────────────────────────────────────────────────────────────────┘
[16] Mix once (48 kHz)  [17] ASS per format + one SRT  [18] encode per format ─► [19] final QC
[20] Package + credits ─► [21] optional approve gate (review.mode) ─► [22] publish
```

### 3.2 Stages, exit codes and failure taxonomy

- **Stage I/O** (code, reads, writes and fail code per stage) is in C§1. Paths are relative to `workspace/jobs/<episode_id>/`; stages 11-15 and 17-19 run per format; every QC stage writes `qc/<stage>[_<fmt>].json` in one shared shape.
- **Atomic writes:** each attempt writes into `.tmp/<stage>_<attempt>/`, `os.replace`s each file into place, then commits `stage_runs.status='done'`, the completion marker. Logs: `logs/<stage>_<attempt>.<tool>.{stdout,stderr}.log`.
- **`resolved_trace.json`** (C§3.2) is Blender's only scene input, plus the lipsync JSON it references by sha256; only stage 11b writes it. **`resolved_plan.json`** records every random draw, so the same inputs and versions give the same outputs.
- **Exit codes** (`orchestrator/exitcodes.py` [P0-Mac]; table and runner mapping in C§2): 0 OK; 2 usage; 3 Blender Python error; 65 invalid plan or input, or licence PENDING (plans are re-planned with the errors verbatim, ≤2); 66 QC fail (re-seed or regenerate ≤2, fallback engine, hold) or INCOMPLETE (hold at once); 70 internal; 75 transient, including the GPU gate (retry ≤3); 78 configuration or asset error such as a wrong binary, sha256 mismatch or `autoexec_fail` (fail fast). Blender scripts exit only with `sys.exit(<int>)`.
- Soft flags go to review. A check that cannot measure reports INCOMPLETE, never PASS.

### 3.3 Orchestrator, cache, CLI and tests (R§4.12)

- **Runner:** custom Python 3.12 over SQLite in WAL mode (`workspace/production.sqlite`). Tables: `jobs`, `stage_runs(job, stage, attempt, status, input_hash, heartbeat_at, exit_code, error_class, log_path)`, `artifacts`, `qc_results`, `motion_usage`, `episode_fingerprints`, `ideas`, `reviews`, `quota_usage`. A startup reaper clears stale rows.
- **Cache:** the key is sha256(stage version + config subset + upstream hashes + tool versions). TTS uses a cross-job content-addressed store. `also_render` reuses stages 1-10 and 16.
- **CLI:** `python -m orchestrator.main <subcommand>` (argparse; Typer may replace it with the same names). [P0-Mac]: `doctor`, `smoke-test [--keep-frames]` (alias `--smoke-test`), `check-character PATH... | --all`. P1: `certify-character <name> --id <character_id>`, `check-voice <dir>`. P3: `new --genre <g> [--format <fmt>]`, `run --next | --job <id> [--from-stage <n>]`, `status [--job]`, `qc --job <id> [--stage]`, `cache gc [--older-than-days 30]`. P4: `bible`, `ideas --dry-run`, `review`, `audit --month YYYY-MM`. P6: `publish`.
- **Scheduling:** a nightly systemd timer on the LOQ, with suspend off and thermal and disk monitoring.
- **Tests and CI** (C§9): pytest markers (default `-m unit`), snapshots, Hypothesis for timeline maths, golden plans in both orientations and the synthetic-character fixture; `tools/ci.sh` runs pyright and pytest on the Mac before push and on the LOQ after pull.

---

## 4. Component specifications

### 4.1 Series bible and idea generator (decision 3)

The user writes no premises. This AI path and the §12 gates replace the report's per-episode human premise (policy context in §12).

- **Series bible** (`series/bible.yaml`): written once by the writer model in P4, after the first cast is certified; the user skims it once, then each later diff. It binds recurring characters to certified `character_id`s (age, gender, relationships, आप/तुम/तू register, speech habits, `voice_id`) and places to `environment_id`s, sets tone per genre, and lists forbidden content (brands, real people, medical/legal/financial advice, animals in exaggerated distress, repetitive violence or loss). Changes bump `bible_version`, which every plan records.
- **Idea generator** (one call per episode): inputs are genre rotation (`config/genres.yaml` weights adjusted for variety deficits), the bible, `episode_fingerprints`, certified cast and sets, format quotas and the remaining render budget (§13). It returns 5-8 candidates with `logline`, `outcome_summary`, `genre`, `story_template_id`, cast, set, `format_profile_id`, optional `also_render` and a `kids_directed` guess, which code copies into the plan.
- **Filters:** novelty (Qwen3-Embedding-0.6B, cosine < 0.85 against **all** past episodes on logline and on outcome) and the §12 variety rules. The critic scores the survivors and the best is kept; if nothing survives 2 regenerations, the slot is held.

### 4.2 Writer, critic and planner (R§3.3, R§4.2)

`LLMProvider` exposes `text()` and `json(schema)`, with a fallback chain per role, quota accounting and retries. **Never send `temperature`, `top_p` or `top_k` to Gemini 3.x/4.**

| Role | Primary | Fallbacks |
|---|---|---|
| Idea, writer, bible | A/B `gemini-3.8-flash` vs `gemini-4-hydrogen` (P0 blind test) | `gemma-4-31b-it`, then local Qwen3.8-27B |
| Critic (different model family) | `gemma-4-31b-it` | local Gemma 4 26B-A4B |
| Planner + repair | `gemini-3.5-flash-lite` | Groq `qwen/qwen3.8-27b` `strict: true`, then llama.cpp `json_schema` + Gemma 4 12B QAT |
| Embeddings | Qwen3-Embedding-0.6B (local) | — |

If the writer runs on `gemma-4-31b-it`, the critic switches to `gemini-3.5-flash-lite`, so the families still differ.

- **Free tier** (decision 6): one Google project (more trigger `403 FREE_TIER_VERIFICATION_REQUIRED`); unpublished quotas (R§4.2) reset at midnight Pacific; no grounding or Batch. Prompts may be used for training, so send fiction and public facts only, never personal data or recordings.
- **Kids-directed ideas:** Gemini's terms bar use in a service "directed towards … individuals under the age of 18", so the default `llm.kids_directed_route: local` sends those ideas through the local chain only (no Gemini, Gemini-API Gemma or Groq): writer Qwen3.8-27B, critic Gemma 4 26B-A4B, planner llama.cpp + Gemma 4 12B QAT. If the resolver later finds `made_for_kids=true` or ambiguous for an episode written on the cloud route, it is rewritten locally or held. This is a cautious default, not legal advice.
- **Writer:** free-text Hindi, never JSON: बोलचाल की हिंदी, ≤12 words per sentence, numbers as words, ≤1-2 loanwords per line, no brands, real people or advice. The prompt gives each character's gender, age and relationship for agreement and आप/तुम/तू. Length = target duration × measured words per second (start at 100-130 words per 60 s, est.).
- **Facts** (education, quick_fact): stable, well-known facts only, since there is no grounding. The critique marks each `facts[]` claim `confident` or `uncertain`; uncertain claims are cut or the episode is held.
- **Critic:** rubric JSON (hook in 3-5 s, clarity, naturalness, agreement, distinct voices, cultural specificity, payoff, pacing, originality, genre fit, format fit), policy flags and `audience_signals`. Refine at most twice while any score is below 7 (8 for kids-directed ideas).
- **Planner:** schema v2 (§9), with enums from certified registry entries restricted to the episode's cast, set, actions and SFX, because Gemini ignores `minLength`/`maxLength`/`uniqueItems` and rejects large schemas.

### 4.3 Validators, resolver and master timeline (R§3.5)

- **Validators** (Pydantic plus semantic): main speakers are tier A/B and C-tier lines follow §7.3 limits; markers exist and are unique; actions suit the rig and posture; asset ids exist; genre, template and formats are compatible (§5 duration rules); `tts_text` is Devanagari only; estimated duration is within −13%/+3% of `target_duration_s` (52-62 s at 60 s, R§4.2) and never above the hard maximum of the primary or any `also_render` format. Errors go back verbatim for ≤3 repairs, then to the fallback chain, then exit 65.
- **Resolver:** adds voice ids, seeds (C§3.1), normalized text, expanded format profiles, the audience result (§6), review fields (§12) and hashes.
- **Timeline:** after TTS, absolute times come from measured WAV durations, pauses, beats and moves (C§3.1). If the measured total is outside −17%/+3% of `target_duration_s` (50-62 s at 60 s, R§4.2) or above that hard maximum, only the offending lines go back to the refiner (≤2 rounds, then 65).
- **One continuous performance per scene,** one set per episode (§9); cameras cut over it with `TimelineMarker.camera`, with no per-shot renders.

### 4.4 Hindi text normalization (R§4.4)

Each line has `subtitle_text` (natural) and `tts_text` (Devanagari only; loanwords transliterated; numbers, dates and currency spelled out). The validator rejects `[A-Za-z0-9]` in `tts_text` and repairs with indic-numtowords and NeMo-text-processing `hi`, then `config/hindi_lexicon.yaml`, then the engine's normalizer. The identical NFC string, with ZWJ/ZWNJ stripped, goes to TTS and the aligner.

### 4.5 TTS (R§3.2, R§4.3)

- **Interface:** `generate_batch(list[LineSpec]) -> list[LineResult]` (fields in C§3.4); one worker per engine venv, JSONL in and out, under the GPU lock.
- **P0 bake-off on the LOQ** (40 lines, protocol in R§4.3): Maya 2 Native (favourite; credit Kyutai Mimi), Chatterbox-hi (8 GB-safe), ZONOS3-Mini and VoxCPM2. Metrics: blind native preference, two-ASR CER, ECAPA consistency, VRAM/RAM peaks, RTF, cloning fidelity and emotion transfer from the user's clips. **Winner:** the highest blind preference among engines with CER ≤12%, peak VRAM ≤7.0 GB, RTF ≤1.0 on the LOQ and ECAPA ≥0.60; results in `docs/BAKEOFF.md`.
- **Rules:** develop on the engine you ship (mlx-audio on the Mac); never mix engines within one character; use `max_seats=1` and a pre-generated interjection bank (अरे!, हाँ); edge-tts only in smoke tests; Gemini TTS is optional and never gets the user's recordings.

### 4.6 Alignment, visemes and jaw (R§3.4, R§4.5)

CPU only, outside Blender, identical on both machines. Pipeline (parameters in R§4.5): `vakyansh-wav2vec2-hindi-him-4200` (MIT) emissions → `torchaudio.functional.forced_align` against the known text → epitran `hin-Deva` G2P → Oculus-15 visemes (bilabials PP ≥0.9 for at least a frame) → coarticulation at 100 Hz, sampled at 24 fps with a 1-frame lead → a separate jaw channel, openness × (0.6 + 0.4 × RMS) → `lipsync/<line_id>.json` (C§3.3).

- **Fallbacks:** Rhubarb 1.14 `-r phonetic`, then OpenFaceFX fed with timed IPA.
- **Licence guard:** the loader refuses weights that are `cc-by-nc*`, unknown, or not in `config/licences.yaml`. Banned: WhisperX alignment, MMS aligners, Qwen3-ForcedAligner, and `ctc-forced-aligner`'s default model.

### 4.7 Performance generator (deterministic, seeded; R§4.5, R§4.7)

- **Face:** blinks (exponential 1.5-7 s, forced at gaze shifts and line starts), gaze and head aim on the addressee via smoothed look-at Empties with saccades, brow raises on F0 peaks, nods on phrase-final falls, listener backchannels, and emotion at 0.6-0.9 influence masked under rounded visemes.
- **Gestures:** prominence = z(RMS) + z(F0); strokes 1.2-2.0 s apart, landing 2-4 frames before the word; optional `gesture_hint`; procedural head wobble.
- **Body:** stand, sit on `chair_<n>.seat`, in-place walk cycles along marker paths with a foot-lock pass, props attached with Child Of.
- **Variety:** a seed of hash(episode_id, scene_id, event_id, character_id) picks the variant, offset, speed and mirroring; variants used in the last 5 videos are penalized (`motion_usage`).

### 4.8 Camera/editor engine (deterministic; R§4.8)

LLMs still misplace cameras, so the planner gives only an intent per event: `establish | dialogue | reaction | emphasis | insert`.

- **Geometry:** the axis comes from the markers plus an `axis_A_B` Empty, one side per scene; framing uses `camera_fit_coords` over the whole shot and a Toric solver for two-shots and OTS; positions outside the format's safe-zone Empties or with a blocked face `ray_cast` are rejected. Cameras are locked off by default; follows track a smoothed `look_target`, never the raw head bone.
- **Cutting:** open on a wide or two-shot (vertical: `v_wide_tall`/`v_depth_two_shot`) unless the genre's camera style says otherwise; cut to the speaker on the same side of the line; minimum shot 36 frames; no preset twice in a row; ≥30° angle change; a reaction cutaway at about 60% of lines over 4 s; J/L cuts of 4-6 frames; rack focus over 10-14 frames; lens, height and angle seeded per episode.
- **Formats:** each format has its own presets and safe zones (§5); `also_render` recomputes cameras over the same timeline. Vendor AnyShot `camera/camrig.py` (MIT); the fallback is hand-placed camera Empties.

### 4.9 Blender build and render (R§3.8, R§4.8)

`blender_engine/` is pure `bpy` plus the stdlib and the bundled numpy; data arrives as JSON paths after `--`. Command lines are in C§8: every call uses `-b --factory-startup --python-exit-code 3` and absolute job paths, with `-y` only as §2.5 allows (otherwise `-Y`). `build_scene.py` opens `<set>.blend` and writes `scenes/<fmt>.blend`; `render.py` asserts (5, 2), checks `bpy.app.autoexec_fail` and renders `--first <first_missing> --last <N>` into `frames/<fmt>/`.

- **Rendering:** one process per episode and format (shaders compile once), a resumable PNG sequence, one encode. `render.py` calls `bpy.ops.render.render(animation=True)` as `smoke_scene.py` does [P0-Mac]; its report records GPU vendor, renderer, backend, per-frame times and frame count.
- **Resume:** `build_scene.py` sets `render.use_overwrite = False`. Before each attempt the runner deletes any PNG without an IEND chunk plus the newest PNG (it may be truncated), then starts at the first missing frame.
- **Final preset** (full table in R§4.8; [P0-Mac] covers engine, samples, ray tracing and Fast GI): 1080p, 24 fps, 64 samples, screen ray tracing, Fast GI, AgX, DOF on the head bone, light-linked character lights, baked probes, textures ≤2K.
- **Other presets** (C§5): 480p 4-sample QC previews (R§4.8), 540p at 16 samples on the Mac, 720p at 32 samples as the fallback final. Cycles + OptiX is for thumbnails only; enable OptiX in the script, because `--factory-startup` resets preferences.

### 4.10 Mix, subtitles and encode (R§3.11, R§4.9, R§4.10)

- **Mix** once per episode at 48 kHz (chain in R§4.9): sample-accurate per-speaker stems, lines at about -16 LUFS, BGM ducked 10-12 dB, two-pass `loudnorm=I=-14:TP=-1.5:LRA=11:linear=true` (assert `normalization_type=linear`), padded or trimmed to exactly N/24 s. Verify -14 ±0.5 LU and ≤ -1.0 dBTP after AAC.
- **Subtitles:** pysubs2 writes `subs/<fmt>.ass` and `subs/episode.srt` from the same events; always pass `fontsdir`. Override tags go only at spaces, because a tag inside a word breaks conjuncts. Fonts (OFL): Noto Sans Devanagari [P0-Mac], later Mukta or Hind for landscape and Baloo 2 for Shorts. Baloo 2 ships as a variable font; make static instances with `fontTools.varLib.instancer` (R§4.10).
- **Encode** once per format with the C§8 chain [P0-Mac]: libx264 High, CRF 18 (17-18 allowed), `-tune animation`, closed 12-frame GOPs, ASS burn-in with `shaping=complex`, BT.709 tags plus `setparams`, AAC 384k, exactly N frames, `+faststart`. Test `-use_editlist 0`; the fallback encoder is `h264_nvenc`.

### 4.11 Packaging and publishing

- **`package.json`:** title, description and tags from the plan; credits for the assets used (§11); `selfDeclaredMadeForKids` (§6); `containsSyntheticMedia=true` whenever AI music is in the mix; a 256-sample Cycles thumbnail per format. MP4s are hard-linked into `$OUTPUT_DIR/<episode_id>/`.
- **Publish** through YouTube Data API `videos.insert` (its own 100/day bucket), on a schedule from an approved buffer. Never publish an episode with an open hold.

---

## 5. Format profiles (decision 1)

The idea generator proposes `format_profile_id` and `also_render` from the genre defaults (§6), format quotas and the frame budget; the planner copies them, validators enforce §6 and the duration rules below, and the resolver drops `also_render` first when the budget is tight. `also_render` (at most one entry, not the primary) re-renders the same timeline with that format's cameras, subtitles and safe zones, roughly doubling render cost (§13). Both formats render natively; **never crop 16:9 to 9:16**. Profiles: `settings.yaml: format_profiles` [P0-Mac; keys, lenses and composition in C§5].

| Field | `shorts_1080x1920` | `landscape_1920x1080` |
|---|---|---|
| Resolution, fps | 1080×1920, 24 | 1920×1080, 24 |
| Default for | Jokes, quick facts | Stories, education |
| `duration_s` | 20-60 s; hard maximum 60 s in v2 (re-check YouTube's limit before raising) | 60-180 s (est.; limited by the budget) |
| Safe zone (spec placeholders, not from the report; calibrate in P2) | No faces or text in the top 10%, bottom 27%, left 5% or right 13% (Shorts UI) | 5% on each side |
| Subtitles | Bottom-centre (ASS Alignment 2) within the safe zone: `MarginL`/`MarginR` ≈ 54/140 px, `MarginV` 520 px, size 64; ≤2 lines of ≤20 characters | Bottom-centre, `MarginV` 70 px, size 54; ≤2 lines of ~38 characters |
| Camera presets | `vert_v1`: v_wide_tall, v_depth_two_shot (staggered in depth), v_ots_a/b, v_mcu_a/b, v_cu_a/b, v_insert; singles dominate | `land_v1`: wide, two_shot, ots_a/b, mcu_a/b, cu_a/b, insert; Toric two-shots |

**Duration rules.** Duration windows apply to the primary `format_profile_id`. An `also_render` copy reuses the primary timeline unchanged, so `shorts_1080x1920` may appear in `also_render` only when the measured total is ≤ its `duration_s` maximum (60 s in v2). A landscape copy of a Short has no minimum: it is allowed, but weak as long-form (R§11 Q1). Validators reject estimates that break these rules; if the measured total does, the violating `also_render` entry is dropped instead of failing the episode.

Subtitle QC in both formats: shaped width ≤90% of the safe width and ≤20 characters per second. Calibrate the Shorts safe zone in P2 against a Shorts player screenshot. Sets need safe-zone Empties for both formats.

---

## 6. Genres and audience (decision 2)

Genres live in `config/genres.yaml` (keys in C§5); the list can grow. Starting values:

| `genre` | Content | Templates | Pacing | Camera | Music | Format | Duration (default) |
|---|---|---|---|---|---|---|---|
| `joke` | One-gag comic exchange | setup_punchline_tag, misunderstanding, role_reversal | Fast, ≤8 lines, beat before the punchline | Tight singles, reaction CU | Playful, sting | Shorts | 20-45 s (30) |
| `quick_fact` | One stable fact | hook_question, myth_vs_fact | Brisk, hook ≤3 s | Presenter MCU plus inserts | Curious | Shorts | 30-60 s (45) |
| `education` | Concept taught through a small story | hook_question, question_explain_recap, mini_mystery | Moderate, ends with a recap | Stable two-shots, inserts | Curious, warm | Landscape | 90-180 s (120) |
| `story` | Narrative with a turn and a payoff | folk_tale_twist, kindness_callback, mini_mystery, role_reversal | Measured | Establishing wides, reaction cutaways | Warm, folk | Landscape | 90-180 s (120) |
| `entertainment` | Slice of life, family sketches | misunderstanding, role_reversal, hook_question | Medium-fast | More angle variety | Upbeat | Either (Shorts ≤60 s; landscape 60-120 s) | 45-120 s (60) |

- **Audience:** viewers can be anyone. `made_for_kids` is decided per episode by **content**, as YouTube does, not by intent: `config/audience_rules.yaml` combines the critic's `audience_signals` (`child_protagonist`, `simple_moral_young`, `nursery_style`, `toy_play_theme`, `young_child_language`) with genre and template into `true`, `false` or `ambiguous`, and ambiguous episodes are always held. Re-check the rules against YouTube's guidance before P6. A wrong setting risks FTC penalties of up to $53,088 per violation, and MFK disables personalized ads and comments (R§7).

---

## 7. Cast: character intake and certification

### 7.1 Strategy (decision 4)

- **Primary:** characters the user downloads (about 1 h each), certified by Claude Code through scripts and the MCP. **Fallbacks:** Rain v4 (5.2; bone face with teeth and tongue, no visemes), MPFB2 2.0.18 (CC0 elders, kids, extras; semi-realistic), and Snow v4 after a 5.2 test. Ellie (kept only as a face-pose template) and `rain_elder` are dropped. STYLIZE and shared lighting reduce mixed looks across authors; contract tests catch variable rigs.
- **Indian identity** comes from the downloads themselves (search terms in Appendix B), MPFB2's CC0 Indian skins (skins01), `variant_id` swaps and, optionally, Claude Code binding Sketchfab CC-BY garments (saree, kurta, dhoti) with Surface Deform or weight transfer (R§4.6; quality unverified; a P5 stretch). Material swaps alone are not enough (R§1.6), so the contact-sheet look includes a cultural-fit check.
- **Never use** fan-made copies of Pixar, Disney or other franchise characters, real people, or AI-generated meshes for speaking faces.

### 7.2 Intake: `check-character` [P0-Mac]

The user puts the download as-is (a `.zip` is fine) in `assets/incoming/<name>/` (lowercase, no version suffix) with a `source.yaml` (`title`, `url`, `author`, `licence` exactly as on the page; optional `age_group`, `gender`, `intended_role`, `tags`, `notes`) and a licence-page screenshot, then runs `python -m orchestrator.main check-character PATH... | --all`. `docs/CHARACTER_INTAKE.md` [P0-Mac] is the user guide, including the Mixamo round trip; exact inputs, outputs and exit codes are in C§4. The check:

1. **Licence** against §11 (`orchestrator/licences.py`).
2. **Headless import** under §2.5 (`blender_engine/inspect_character.py`) of `.blend`, `.fbx`, `.glb`/`.gltf`, `.vrm` (read as plain glTF: morph targets kept, VRM extensions ignored; a full VRM add-on is optional and needs licence vetting), `.usd*` or `.obj`; `.dae` FAILs. VRoid's anime style is a poor fit (R§4.6).
3. **Detection** (C§4.3): rig type (Mixamo, Rigify, CloudRig, VRM humanoid, Character Creator, generic) or a riggable T/A-pose mesh; face controls (ARKit-52, Oculus-15, VRM vowels, CC visemes, blink, brows, jaw and eye bones), counting only shape keys that move vertices; mouth interior, eyes, missing textures, triangles and scale.
4. **Output:** previews (full body, face neutral, face mouth-open), `report.json` with per-file sha256, and `CHECK_RESULT.md` in the intake folder.

### 7.3 Tiers

| Grade | Meaning | Typical evidence | Roles |
|---|---|---|---|
| **A** | Lip-sync ready | Oculus-15 or a mappable ARKit mouth set; blinks, brows, teeth, tongue, eyes; full textures | Any, including lead speaker |
| **B** | Usable after one-time automated face setup by Claude Code | Partial ARKit, VRM vowels plus blink, or a bone face rig (like Rain); may need rigging | Any, once certified to the same contract as A |
| **C** | Jaw-only or limited, or a creature | Only a jaw bone or `jawOpen`; no mouth interior | Extras, background, far shots; may speak minor lines (≤ `cast.c_tier_max_lines`, default 2) only in wide or two-shots, never MCU/CU, and never as a main speaker |
| **PENDING** | Licence not recognised | Technical tier kept | None; treated as denied (§11) until `source.yaml` names an allowed licence |
| **FAIL** | Reject | Licence denied, import failed, no meshes, missing images or libraries, over 2M triangles; fan copies and AI meshes by policy | None |
| **INCOMPLETE** | Blender timed out or crashed | — | Re-run |

The technical tier is the lower of the body and face tiers (C§4.4). Thresholds are starting values in `settings.yaml: character_check`; calibrate them on the first 5 downloads.

### 7.4 Certification (`certify-character`, P1)

1. **Audit** (§2.5): record `blend_sha256`, `requires_autoexec` and `autoexec_texts`.
2. **Normalize:** metres, origin at the feet, Z up, facing −Y, transforms applied, T/A rest pose, relative or packed paths, textures ≤2K, object `CHR-<character_id>`.
3. **Skeleton** (Mixamo is canonical): unrigged models go through the Mixamo auto-rigger, always with the same skeleton option so bone sets match (record the option name; verify it). Mixamo may drop shape keys, so the armature and weights move back onto the original mesh. Rigify/CloudRig rigs (Rain) keep their rig with a frozen retarget map (§7.6); VRM and generic humanoids get a bone-map JSON.
4. **Face mapping** to the §7.5 channels: ARKit → Oculus-15 via `config/face_maps/arkit_to_oculus15.yaml` plus an expressions table; VRM vowels → aa/I/U/E/O, with consonants synthesized (unverified, §17). `face.type: shape_keys` bakes each channel into a shape key of that exact name (`shape_key_add(from_mix=True)`). `face.type: pose_actions` (bone faces) makes each channel a **single-key** Action `FACE-<channel>` on its own NLA track (`blend_type='COMBINE'`, `use_animated_influence=True`, only `strip.influence` keyed, `action_slot` set), templated on the Ellie pose library v2.0.0 (CC-BY) plus MBP, FV and L.
5. **Extras:** eye-target Empty with gaze limits, a head/neck aim target with limits, hand_L/R and head_top sockets, measured standing and seated eye/head heights, sit calibration.
6. **Look:** the shared STYLIZE node group plus `variant_id` swaps (materials, colours, accessories).
7. **Contract tests** (§7.5) and a contact sheet (action × character × key camera, both formats) for one human look, including the cultural-fit check.
8. **Registry:** `config/registry/characters/<character_id>.yaml` (tier, face type and map, rig, retarget map, heights, sockets, variants, voice, credit, hashes, auto-exec fields) plus a `config/licences.yaml` entry; only certified entries reach planner enums. Ids: `<name>_<dl|rain|snow|mpfb>_v<n>`, e.g. `meera_dl_v1`.

### 7.5 Character contract

Face channels: `VIS_sil VIS_PP VIS_FF VIS_TH VIS_DD VIS_kk VIS_CH VIS_SS VIS_nn VIS_RR VIS_aa VIS_E VIS_I VIS_O VIS_U JAW_open BLINK_L BLINK_R BROW_up BROW_down EMO_neutral EMO_happy EMO_sad EMO_angry EMO_surprised EMO_scared`.

| Item | Requirement | Test |
|---|---|---|
| Licence and credit | Allowlisted; credit line; source sha256 | Licence guard |
| Transforms | Metres, origin at the feet, Z up, facing −Y | Bounding-box and axis checks |
| Skeleton | Mixamo, or rig plus a frozen retarget map | Every action_id plays; no T-pose frames |
| Visemes, jaw, emotions | 15 `VIS_*`, a separate `JAW_open`, six `EMO_*` | PP closes the lips; jaw/RMS test line; contact sheet |
| Blinks, brows, eyes, aim | `BLINK_L/R` close fully; `BROW_up/down`; eye target with limits; head/neck aim control with yaw/pitch limits | Eyelid gap 0; gaze ray hits the addressee; head turns to the addressee within limits |
| Sockets, heights, postures | hand_L/R, head_top; eye/head heights; stand and sit | Prop attach; seat contact with no clipping |
| Look | STYLIZE; no missing images; textures ≤2K; triangles within budget | Audit |
| Metadata | `display_name_hi`, age_group, gender, tier, default `voice_id` | Schema |

### 7.6 Body animation library (R§3.7, R§4.7)

- **Size:** about 40 `action_id`s × 3-5 variants (idle, listen, talking gestures, laugh, nod, surprise, sit, walk, namaste, shrug, …).
- **Mixamo is the main source:** about 80-120 clips downloaded by hand (no scrapers). Commercial use is allowed; redistribution and ML training are not. Raw FBX stays in the git-ignored `assets/raw/mixamo/`.
- **Applying clips:** Mixamo-skeleton characters share one library with no bone retargeting. Every clip is still resampled 30→24 fps (slerp), hip translation is scaled per character by leg-length ratio, and the result is bulk-written into a slotted action through channelbags (R§4.7). Contract tests check foot slide and hand-body penetration. CloudRig/Rigify rigs are retargeted offline (`tools/retarget_library.py`, maps in `maps/mixamo__<rig>.json`, prototyped in the Retarget extension, then frozen).
- **Slotted actions:** every action sets `NlaStrip.action_slot`, because a clip without a slot silently does nothing. Wiggle 2 bakes secondary motion.
- **Extras:** 100STYLE, Quaternius UAL, ACCAD; Kimodo as optional LOQ-only gap-filling. Every clip is catalogued (action_id, variant, rig, source, licence, posture, loopable, stroke frames, contacts, emotion tags, mirrorable).

### 7.7 Sets and props (R§4.6)

- **Sources:** Sketchfab CC-BY Indian modules, BlenderKit free (RF/CC0), Poly Haven, ambientCG and Kenney (CC0), under the character licence gate (§11); also reject stock re-uploads, and archive the downloads.
- **Per set, once:** the §2.5 audit (opened with `-Y`) and a registry entry `config/registry/environments/<environment_id>.yaml` with its sha256, lighting presets and markers, before any `-y` build uses it. Markers are Empties `spot_<A-Z>` and `chair_<n>`, each chair with a child `chair_<n>.seat`; add an `axis_A_B` Empty, safe-zone Empties for both formats, baked probes and STYLIZE. Devanagari signs are rendered to PNG with HarfBuzz. AI props (R§4.6) are optional and never used for faces.

---

## 8. Voice cast (decision 5)

- **References:** the user's consented recordings (Appendix A): per voiced character, 3-5 clean 10-20-s clips per emotion with exact Devanagari transcripts, kept in the git-ignored `assets/voices/<voice_id>/` with `consent.yaml` and never sent to cloud services.
- **`check-voice` (P1):** sample rate, length, clipping, noise, VAD lead/tail, transcript CER and embedding consistency, plus similarity between characters voiced by the same person, so they stay distinct.
- **Children and elders:** consented family recordings (a parent consents for a child), or voice design (VoxCPM2/ZONOS3) plus Parselmouth/WORLD pitch and formant shaping of the user's recordings (children: formant ratio about 1.12-1.18, F0 about 280-320 Hz; elders by ear). Approved results are frozen as reference WAV plus transcript; if a voice drifts, train Applio/RVC on 20-30 min of approved output.
- **`config/voices.yaml`** per voice: engine, per-emotion references, seed policy, model revision, ECAPA centroid, consent reference, credit.
- **Fallbacks:** without recordings, adults use the winning engine's Hindi built-in voices (blind test). If cloning loses to the built-ins in the bake-off, use built-ins for adults and keep the recordings for designing child and elder voices.

---

## 9. Plan schema v2

The LLM writes **intent**; `fps`, resolution and `voice_id` never appear in its plan. The annotated example plan (a 55-s `entertainment` Short with `also_render: ["landscape_1920x1080"]`), enum sources, timing semantics, ids, ranges, the trace schema and the resolver's `resolved` block are in C§3.

- **One set per episode:** all scenes share one `environment_id`, because the build opens `<set>.blend` as its main file. Multi-set episodes (VSE scene strips) wait until P5.
- `made_for_kids` is set by the resolver's rules, never by the LLM.
- `schemas/episode_plan.v2.schema.json` and `schemas/resolved_trace.v1.schema.json` are generated from Pydantic models, with enums from certified registry entries only.

---

## 10. QC stages (R§3.12, R§4.11)

Starting values (one per range) live in `config/quality_gates.yaml` (C§5); calibrate them.

| Stage | Checks | On fail |
|---|---|---|
| `check-character`, contract tests, `check-voice` | §7.2-7.3, §7.5 plus contact sheet, §8 | Grade (FAIL rejects); fix the setup; re-record the clip |
| `plan_qc` | Schema, semantics, duration, novelty, variety, policy flags, audience, fact confidence | Repair (65), new idea, or hold |
| `tts_qc` | Two-ASR CER (MIT IndicConformer-600M + Whisper large-v3) after NFC + IndicNormalizer with names masked; fail if both exceed ~8-15% or any insertion run is 3+ words; ECAPA ≥ ~0.55-0.70; duration 0.6-1.6×; VAD lead/tail ≤300 ms | Re-seed ×2, fallback engine, review |
| `lipsync_qc` | CTC log-prob per word; **100% of bilabials closed**; words ≥2 frames; jaw/RMS r ≥ ~0.5 with lag within the lead ±1 frame; ≤12 viseme changes/s | Rhubarb, then review |
| `blender_qc` (per format) | BVHTree overlaps (allow-list), head/eyes inside **that format's** safe zone, face occlusion via `ray_cast`, camera in mesh, NLA coverage and T-pose, missing images, lip gap during silences, bone-acceleration pops, foot slide | Regenerate (66) or fail |
| `frame_qc` (per format) | Magenta >0.1%, unplanned black/white, flicker, Qwen3.5 contact-sheet questions | VLM flags → review hold |
| `subtitle_qc` (per format) | cmap coverage, width ≤90% of safe width, ≤2 lines, ≤20 cps, inside safe zone, no tags inside words | Re-layout or fail |
| `final_qc` (per format) | h264 High, yuv420p, bt709, 24/1, `nb_read_frames == N`, abs(A−V) ≤ 1/24 s, black/freeze/silence, -14 ±0.5 LU, ≤ -1.0 dBTP, VMAF ≥95 against the PNGs before deletion | Fix the stage |
| `package_qc` | Credits cover used assets; MFK and `containsSyntheticMedia` set | Fail fast |

- **Mutation fixtures:** every detector must fire on its fixture: lavfi black and freeze clips, clipped audio, a magenta frame and a T-posed rig.
- **Never use as gates:** DOVER, FAST-VQA, NISQA, UTMOS/SQUIM as absolute scores, or SyncNet.

---

## 11. Licence policy and credits (R§8)

`config/licences.yaml` records the URL, licence, attribution, sha256 and a `modified` flag for every asset, weight file and tool. CI, the runtime guard and `check-character` fail on denylisted items, unknown licences, NC/ND/SA/Editorial terms, AI, fan-art, brand, celebrity or IP tags and title terms (`denied_tags`, `denied_ip_terms`), and `cc-by-nc*` or unlicensed weights.

| Allowed | Items |
|---|---|
| Assets | CC0; CC-BY 3.0/4.0 with credit (other versions PENDING; an unversioned "CC Attribution" counts as 4.0 only on sketchfab.com); BlenderKit Royalty-Free; Sketchfab/Fab Standard; Quaternius; a bare "royalty free" only from `rf_hosts` (BlenderKit, CGTrader, TurboSquid, Fab), else PENDING; never redistribute |
| Code and weights | MIT, Apache, BSD; NVIDIA Open Model License; OpenMDW-1.1; OpenRAIL++ |
| Revenue-capped | Stability Community (register; under $1M), fine for an individual owner (decision 7). LTX-2.x is capped, gated and R&D-only, so it stays out. BONES-SEED stays out (R§4.7 avoid list; its terms address entities under $1M) |
| Services | Gemini API, YouTube Audio Library, Mixamo (no redistribution, no ML training) |

- **Denied:** NC, ND, SA, Editorial and unknown licences, plus the R§8 deny table (VibeVoice-Hindi, edge-tts output, the blocked TTS, motion, image, video and audio models, and raw Mixamo files in any repo).
- **Credits:** `credits.py` lists only the assets actually used (from `resolved_trace.json`) as `"<Title>" by <Author> (<URL>), licensed under <Licence>[, modified]`, in the description and `credits.txt`. Rain uses "Rain Rig (CC) Blender Foundation | studio.blender.org". Add Kyutai Mimi if Maya2 is used. Keep the Llama 3 licence acceptance on record if Kimodo is used (R§8).

---

## 12. YouTube policy gates

YouTube's "inauthentic content" policy (renamed 15 July 2025) targets templated storylines, characters repeatedly put in the same situation with the same outcome, and AI content from generic templates, with possible channel-wide enforcement; a recurring cast with distinct storylines is allowed (R§7). Fully automated ideation removes the per-episode human premise the report relied on, so the residual risk is higher; these gates and the optional approve gate reduce it but cannot guarantee YPP acceptance.

| Gate | Rule (starting values, est.) |
|---|---|
| G1 Novelty | Cosine < 0.85 against all past episodes, on logline and on outcome |
| G2 Variety (rolling 10) | No genre above 40%; no template more than twice, or twice in a row; no cast pair more than 3 times; no set more than 4 times; format mix within the configured ratio |
| G3 Titles | Cosine < 0.9 against the last 30 titles |
| G4 Policy flags | Brands, real people, animals in exaggerated distress, repetitive violence or loss, uncertain facts: cut or hold |
| G5 Audience | MFK from the content rules; ambiguous always holds |
| G6 Disclosure | `containsSyntheticMedia=true` with AI music; not needed for animation or AI scripts |
| G7 Content ID | Audio Library "attribution not required" tracks; never register AI cues; no Pixabay shield tracks; Freesound CC0 only, provenance logged |
| G8 Approve gate | `review.mode = auto \| approve_first_n \| always`; `review.first_n` defaults to 40 published episodes. Reaching it before `review.ypp_accepted: true` does not switch the gate off: the CLI warns and keeps asking until the user raises `first_n`, sets `ypp_accepted`, or chooses `auto` |
| G9 Monthly audit | `audit --month` counts genre, format, cast, set and template use. Failures re-weight the idea generator; repeated failures lower the cadence |

- **Recommended:** `approve_first_n` with 30-50 episodes until YouTube Partner Program acceptance; `auto` afterwards is the user's choice. Holds (ambiguous audience, policy flag, uncertain fact, VLM flag, INCOMPLETE QC) override every mode. Review actions: approve, re-roll (new seed or idea) or reject, which stores the fingerprint so the idea is not repeated.

---

## 13. Throughput, storage and quota budget (R§6)

The estimate is **2-5 s/frame for 1080p EEVEE** with real rigs on the RTX 5050 Laptop; vertical output has the same pixel count. All figures are estimates until the P0 benchmark.

| Scenario per month | Final frames | Final render | Other stages | Total | Share of 720 h |
|---|---|---|---|---|---|
| A. 30 × 60 s, one format (report baseline) | 43,200 | 24-60 h | 10-23 h | 34-83 h | 5-12% |
| B. 30 × 60 s, all also rendered in the other format | 86,400 | 48-120 h | 16-36 h | 64-156 h | 9-22% |
| C. 15 Shorts × 45 s + 15 landscape × 120 s, `also_render` to landscape on 10 of the Shorts | 70,200 | 39-98 h | 14-32 h | 53-130 h | 7-18% |
| D. Unguarded worst: 30 × 180 s landscape (no Shorts copy), 5 s/frame | 129,600 | 180 h | ~57 h | ~237 h | ~33% |

Method, from R§6's stage table: per episode, LLM 2-5 min; per 60 s of audio, TTS + TTS QC + alignment 6-14 min; per format, build + geometric QC 3-6 min, plus preview, frame QC, subtitles, encode and final QC at 9-20 min per 60 s. This reproduces R§6's 20-45 min of non-render time per 60-s video.

- **Budget guard.** Scenario D would fit (~33%), but thermals become the risk, and the guard blocks it anyway: `render.monthly_frame_budget` (start: 90,000) caps final render at 50-125 h a month and feeds the idea generator, which cuts `also_render` first, then long durations. If a re-check raises the Shorts cap, 30 × 180 s in both formats would be 259,200 frames, ~360 h of render and ~450 h in total (~62%), which only the guard prevents. The optional P6 hybrid adds 60-90 h (R§6).
- **Storage:** 3-6 GB of transient PNG per 60 s per format (deleted after final QC), 40-90 MB of MP4 per 60 s, 100-150 GB of weights; 1 TB is enough.
- **LLM quota:** about 6-10 calls per episode, which fits the reported free limits at one episode a day. Generate plans a day ahead.
- **Human time (est.).** One-time: ~1 h per character; ~30 min of recording per voiced character; hand-downloading ~80-120 Mixamo clips (no scrapers, R§4.7); downloading 3-5 sets; curating 50-100 Audio Library tracks and the ACE-Step cues by ear (R§4.9); native-speaker blind tests (P0 TTS bake-off of 40 lines, P0 LLM A/B of 10 prompts, P4 check of 5 scripts) and MFK labels for the 20 P4 ideas; one contact-sheet look per character; a 15-min bible skim, plus a skim of each later bible diff. Recurring: ~5 min per reviewed episode (2.5-4 h across the first 30-50), plus every hold, in any mode.

---

## 14. Repository layout

The full tree with [P0] markers is in C§7: `config/`, `schemas/`, `series/`, `orchestrator/` (including `validators`, `trace` and `models/`), `workers/`, `blender_engine/`, `tools/`, `maps/`, `docs/` (`CHARACTER_INTAKE.md` and `CONTRACTS.md` [P0]; `VOICE_RECORDING.md`, `RUBRIC.md` and `BAKEOFF.md` P0 (pending)), `tests/`, and the git-ignored `assets/` (fonts excepted), `venvs/` and `workspace/`.

---

## 15. Roadmap P0-P6

The biggest quality risks come first. Every phase has a measurable exit gate.

### P0: bring-up and decisions

- [x] **Done on the Mac:** repo skeleton, `.env.example`, requirements and settings; Blender 5.2.5, `ffmpeg-full` 9.1 and uv with Python 3.12; the P0 modules and exit codes; Noto Sans Devanagari; tests with the synthetic-character fixture; `doctor`; `smoke-test` (a headless 2-s EEVEE clip → H.264 with a burned Devanagari ASS subtitle and test audio → ffprobe/blackdetect QC); `check-character` and its intake guide.
- [ ] Mac: install the Blender Lab MCP from source; add द्ध (शुद्ध) and a reph (कर्म) to `smoke_test.subtitle_text`.
- [ ] LOQ setup (R§5): driver and hybrid-GPU mode, Blender 5.2.5 tarball, ffmpeg n9.1, uv with Python 3.12, headless EEVEE over SSH (OpenGL vs Vulkan), and the smoke test.
- [ ] Render benchmark: a 30-min soak with Rain v4 and the first checked download, if one exists by then, at 720p and 1080p in both orientations, plus the 2-instance test.
- [ ] The user records bake-off clips for 1-2 voices (Appendix A; checked by hand until `check-voice` lands in P1); `docs/VOICE_RECORDING.md` with the Hindi lines is a P0 deliverable.
- [ ] TTS bake-off with cloning from those clips; LLM Hindi blind A/B (10 prompts); `docs/RUBRIC.md` with 3 reference clips per format.
- **Exit:** the smoke MP4 passes on both machines (the Mac half is done); a subtitle-only frame (the ASS over `color=black`, 1280×720) has SSIM ≥0.98 against `tests/goldens/<platform>/subs_devanagari.png`, approved by eye once; a TTS winner by §4.5's rule; measured s/frame for both formats, written into §13; a chosen writer model.

### P1: first certified characters and the face pipeline

- Close the C§6 code gaps.
- The user downloads 3-5 candidates (Appendix B) and `check-character` grades them. Certify the best 1-2 at tier A or B; Rain v4 is the fallback and benchmark.
- About 20 Mixamo clips; one set with markers, axis and safe zones for both formats.
- Text normalization, aligner, visemes and face layers, plus the emission-model benchmark.
- The user records the first character's references, and `check-voice` passes them.
- **Exit:** contract tests pass; a 10-s Hindi monologue rendered natively in both formats passes the rubric; `lipsync_qc` shows 100% bilabial closure and jaw/RMS r ≥0.5; blinks, gaze, head motion and one timed gesture are visible.

### P2: two-character vertical slice (hand-written v2 plan)

- Build the master timeline, performance generator, camera/editor (`land_v1`, `vert_v1`), mix, ASS/SRT per format, encode and `also_render`. Calibrate the Shorts safe zone and subtitle placement.
- **Exit:** a 30-60 s scene passes the rubric and `blender_qc`, `subtitle_qc` and `final_qc` in both formats, with no pops at cuts, correct eyelines, faces and subtitles inside each safe zone, and an identical mix sha256 across formats.

### P3: QC and orchestration (production moves to the LOQ)

- SQLite runner, cache, GPU lock, reaper, all §10 stages, mutation fixtures, golden plans (both formats and platforms), and the licence registry with credits.
- **Exit:** every detector fires on its fixture; goldens reproduce; test-episode credits list exactly the assets used; after `kill -9` at about N/2, `run --job` finishes with N frames and ≤2 frames rendered twice; VRAM is at baseline ±100 MB before every render.

### P4: AI story pipeline

- Bible, idea generator, writer, critic, refiner, planner, validators, duration loop, novelty guard, variety audit, genres, audience rules and the `review` CLI.
- **Exit:** 20 consecutive automatic plans across all 5 genres and both formats are 100% valid within the repair budget; all pairs have cosine < 0.85 and G2 passes; MFK agrees with the user's labels on ≥18 of 20 ideas, with no kids-directed idea marked not-MFK; 5 scripts score ≥7 in a native-speaker check.

### P5: cast expansion and pilot

- 6-8 certified characters (MPFB2 for elders or kids not found as downloads), a complete voice cast, about 40 action_ids × 3-5 variants, 3-5 sets, music (Audio Library plus curated ACE-Step 1.5 cues) and SFX.
- An 8-episode pilot covering every genre and both formats, with `review.mode=always`.
- **Exit:** all 8 pass the rubric with no manual Blender edits; per-episode time ≤ measured s/frame × frames × 1.2; zero OOM errors.

### P6: scale

- 30 episodes a month on the nightly queue, published through the Data API, with `approve_first_n` (30-50) until YPP acceptance and the monthly audit.
- Optional, each behind its own gate: Kimodo, GEM-X, Audio2Face and hybrid AI close-ups (R§4.13).
- **Exit:** one month at 30 episodes, with fewer than 10% needing more than one automated re-roll and no hold older than 48 h.

---

## 16. Guardrails for Claude Code

1. **Check the Blender version first, and assert 5.2.** Know the 5.x API breaks (R§4.8):
   - `action.fcurves`, `groups` and `id_root` are gone. Use `bpy_extras.anim_utils.action_ensure_channelbag_for_slot(action, slot).fcurves.ensure(...)` and set `NlaStrip.action_slot`.
   - The engine id is `BLENDER_EEVEE`, and `scene.node_tree` is now `scene.compositing_node_group`.
   - Set `media_type` before `file_format`. Bloom is now the Glare node in Bloom mode; the Z pass is now Depth.
   - GN modifier inputs are in `modifier.properties.inputs`. The log format changed in 5.0, and user site-packages are ignored since 5.1.
   - Lint with fake-bpy-module-5.2 and pyright.
2. **`blender_engine/` is pure** `bpy` + stdlib + bundled numpy, takes data only as JSON paths after `--`, and exits only with `sys.exit(<int>)`.
3. **The LLM never writes or runs code**; it picks from enums built from **certified** registry entries. Never guess asset, bone or shape-key names; read the registry or inspect the file.
4. **Mandatory rules elsewhere:** §2.4-2.5, §3.2 (INCOMPLETE is never PASS), §4.2, §4.4, §4.5, §5 and §11 (never commit assets, recordings or raw Mixamo files).
5. **Determinism:** seed and record every draw; pin model and tool versions in cache keys; pin the Blender build hash (R§4.12).
6. **No ComfyUI or generative textures/video before P6;** keep the CLI and `smoke-test` working.

---

## 17. Open and unverified items (R§12)

- RTX 5050 speeds, Maya2's VRAM peak, headless EEVEE without a display (EGL/Vulkan), and MUX control from Linux.
- Shorts safe area and length limit, YouTube Kids AI limits, and disclosure rules for cloned voices.
- Mixamo shape-key survival and the Mixamo FAQ wording (R§12); ARKit→Oculus quality; the quality of script-authored viseme and expression poses on tier-B bone-face rigs; consonant visemes "synthesized" for VRM-vowel models (FF and PP cannot be derived from vowels); cloning from phone recordings; vakyansh accuracy on TTS output.
- Snow v4 on 5.2 and its face controls, Wiggle baking under `-b`, a full VRM add-on's licence, real Gemini quotas, and Hydrogen's creative quality.

---

## Appendix A: Voice recording guide

`docs/VOICE_RECORDING.md` (P0) holds the Hindi lines.

1. **Room and phone:** a small, soft-furnished room, fans and AC off, do-not-disturb on; a recorder app saving **48 kHz WAV** (or its best quality); the phone 15-25 cm away, slightly to one side, at a fixed distance.
2. **Per character:** 3-5 clips of 10-20 s for neutral, happy, sad and angry (surprised and scared optional).
3. **Read the lines exactly** (they cover प ब म फ़ श ष क्ष ज्ञ, nasal vowels and spoken numbers); after a slip, re-record or fix the transcript.
4. **Stay in character:** the same age, pitch and energy every time; clearly different voices for different characters; no whispering or shouting unless the line asks.
5. **Silence and level:** 0.5-1 s of silence at each end; peaks well below clipping.
6. **Files:** `assets/voices/<voice_id>/<emotion>_<nn>.wav` plus a matching UTF-8 Devanagari `.txt` and `consent.yaml` (who, consent to use as a TTS reference for this channel, date). Each family member consents for themselves, a parent for a child. Files stay on your machines.
7. **Children and elders:** record consenting family members, or yourself for the pipeline to shape; you approve the result once and it is frozen.
8. **Check** with `check-voice` (from P1) and re-record only the flagged clips.

---

## Appendix B: Where to find characters

Full checklist: `docs/CHARACTER_INTAKE.md`.

- **Sketchfab:** filters Downloadable, CC0/CC Attribution and Rigged; search "blendshapes", "ARKit", "visemes", "stylized character", plus "saree", "kurta", "dhoti", "Indian boy/girl", "dadi". Skip AI-tagged models and stock re-uploads.
- **BlenderKit (free):** Royalty-Free or CC0. **MPFB2:** CC0 elders, kids and extras. **CGTrader/TurboSquid (free):** royalty-free licence only, no Editorial, never redistribute.
- **Blender Studio:** Rain v4 (CC-BY with credit; bone face, tier B) and Snow v4 after a 5.2 test (face controls unverified, R§12).
- **Avoid:** VRoid (anime), MetaHuman (photoreal), AccuRIG (Windows only), AI meshes for speaking faces, and fan-made copies of franchise characters.

Most free "Pixar-style" models have no face shape keys, which means tier C. Look for "ARKit 52", "visemes" or "blendshapes", modelled teeth, tongue and eyes, and included textures; save a licence-page screenshot; prefer `.blend`, then `.fbx`, then `.glb`/`.gltf`. Run unrigged models through Mixamo's auto-rigger first (intake guide).

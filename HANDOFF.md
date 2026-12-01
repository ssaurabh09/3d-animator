# Handoff: Automated Hindi 3D Animation Studio

**Last updated:** 2026-12-02 (end of session 1). **Phase:** P0 Mac half done; waiting on the user's character downloads.
**Rule:** update the *Status* and *Next steps* sections after every completed task. Record decisions in
`DECISIONS.md`.

---

## 1. Read these first (in order)

1. This file, then `DECISIONS.md` (every decision so far, with reasons).
2. `Automated 3D Animation Studio - Spec v2.md`: the master build spec. Sections §7 (cast), §15 (roadmap) and §16 (guardrails) matter most right now.
3. `docs/CONTRACTS.md`: exact interfaces, exit codes, detection rules and config keys. §6 lists the open code gaps.
4. `docs/CHARACTER_INTAKE.md`: the user-facing guide for downloading characters.
5. Only when needed: `Research - Open-Source Landscape and Plan Review.md`, the verified tool research. The spec cites it as R§n.
6. Do not edit the v1 spec (`Automated 3D Animation Studio - Claude Code Spec.md`) or the research report. They are records.

---

## 2. The user and how they want to work

- They are building a fully automated generator for Hindi, Pixar-style 3D animated videos for YouTube, aiming at 30 videos a month.
- **Hard constraint: $0.** Use only open-source/open-weight tools, local tools, or genuinely free tiers.
- **Quality over "anything generated".** Every recommended tool must allow commercial use, because the channel will be monetized. Flag non-commercial weights.
- **Their decisions, and every technical decision so far, are in `DECISIONS.md`.** Read it before acting.
- **Style:** answer first and keep replies short. They often ask "is X ready?", so give a one-line status.
  - Confirm before installs, long multi-step jobs or anything outward-facing.
  - Don't commit to git unless asked. Nothing has been committed yet.
- Don't use the `gh` CLI for github.com: it is logged in to a private enterprise host. For public GitHub use `curl` on raw.githubusercontent.com; for model metadata use `https://huggingface.co/api/models/<id>`.

---

## 3. Status (verified 2026-12-02)

**Mac (M1 Pro) toolchain:**
- Blender 5.2.5 LTS is at `/Applications/Blender.app`, checksum verified.
- Homebrew `ffmpeg-full` 9.1 (keg-only, with libass and harfbuzz) is at `/opt/homebrew/opt/ffmpeg-full/bin`.
- The core venv is `.venv` (uv, Python 3.12, PyYAML and pytest).
- The font is Noto Sans Devanagari (OFL), in `assets/fonts/`.

**Working and tested:**

| Command | Result |
|---|---|
| `.venv/bin/python -m orchestrator.main doctor` | exit 0 |
| `.venv/bin/python -m orchestrator.main --smoke-test` (also works as `python orchestrator/main.py --smoke-test`) | PASS, 15 QC checks. Headless EEVEE renders 48 frames at 720p in about 0.5 s/frame on Metal; H.264 with a burned Devanagari ASS subtitle, checked by eye: conjuncts shape correctly |
| `.venv/bin/python -m orchestrator.main check-character --all` (or a path) | Grades downloads A/B/C/PENDING/FAIL/INCOMPLETE and renders full-body, face and mouth-open previews |
| `.venv/bin/python -m pytest -q tests -o addopts=` | 234 passed, including the Blender end-to-end fixture tiers |

**Fixture grades:** synth_a_arkit=A, synth_b_vrm=B, synth_c_static=C, synth_nc=FAIL, synth_mixamo=A, blend_char=A, zipped_char=B. Rebuild them with `Blender -b -Y --factory-startup -P tests/fixtures/make_test_characters.py -- --out workspace/test_fixtures`.

**Review history:**
- Two independent reviewers found 34 problems and reproduced each one: 18 on the bpy side, 16 on the orchestrator side.
- All 34 were fixed and re-verified against those reproductions.
- After the review, one rule changed: a missing image that the character's own materials don't use (for example a world HDRI) is now a warning, not a FAIL.

**Waiting on the user:**
- **Character downloads:** 3-5 candidates into `assets/incoming/<name>/`, each with the download, a `source.yaml` and `licence_page.png`.
- **Voice recordings:** bake-off clips for 1-2 voices (Spec Appendix A).

---

## 4. Next steps (do in this order)

1. **If the user reports downloads:**
   - Run `check-character --all` and open every preview PNG with Read.
   - Rank the candidates for cast roles: lead, supporting, extra. Consider age, gender and Indian cultural fit.
   - Explain any PENDING or FAIL in plain words, with the user's next action.
2. **Not blocked on the user (P0 leftovers, Spec §15):**
   - Write `docs/VOICE_RECORDING.md`: the Hindi lines to record for the TTS bake-off. This is a P0 deliverable.
   - Add द्ध (शुद्ध) and a reph (कर्म) to `smoke_test.subtitle_text`.
   - Add the subtitle-only golden test: the ASS over `color=black`, 1280×720, SSIM ≥0.98 against `tests/goldens/darwin/subs_devanagari.png`. Approve the golden by eye once.
   - Write `docs/RUBRIC.md`, the Level-2 quality rubric, with 3 reference clips per format.
   - Write `docs/LOQ_SETUP.md`, a step-by-step setup for the Ubuntu RTX 5050 machine, from R§5 and Spec §2. The user must run it on that machine.
3. **P1 `certify-character`** (Spec §7.4 and §7.5): build it on the best A/B download, with Blender Studio's Rain v4 as the fallback and benchmark.
   - The Blender Lab MCP is a P0 open item: install it from source on the Mac, after asking the user.
   - Steps: normalize, map the skeleton (Mixamo is canonical), map the face to the `VIS_*`/`JAW_open`/`BLINK_*`/`BROW_*`/`EMO_*` channels, add extras, run contract tests, write the registry entry under `config/registry/characters/`.
4. **Needs the user or the LOQ:**
   - TTS bake-off: Maya2 Native vs Chatterbox-hi vs ZONOS3-Mini vs VoxCPM2, with cloning from the user's clips (Spec §4.5).
   - LLM Hindi blind A/B. This needs `GEMINI_API_KEY` in `.env`.
   - Render benchmark on the LOQ.
5. Then P1 → P2 as in Spec §15. Close the remaining code gaps in CONTRACTS §6 during P1.

---

## 5. How the work was done (keep doing this)

- **Research:** verify every tool claim against primary sources: the repo LICENSE file, the HF licence tag, the model card. Check code and weights licences separately. Mark anything unverified "(unverified)". The open-source landscape changes monthly.
- **Code:**
  1. Implement.
  2. Test against the real Blender 5.2.5 headless.
  3. Have independent reviewers who must *reproduce* each finding before reporting it.
  4. Fix, giving each fixer **its own files**. In session 1 an agent edited files outside its brief, so state ownership explicitly.
  5. Run an integration pass that re-runs every reproduction plus the full test suite.
- **Multi-agent workflows** were used because the user opted in (ultracode). In a new session, use them only if the user opts in again. Otherwise work inline and suggest a review pass for substantive changes.
- **Network outages:** "ENOTFOUND" agent errors happened twice. Resume the workflow with `resumeFromRunId`, and first check that no file was left half-edited.

---

## 6. Gotchas learned (Blender 5.2, ffmpeg 9)

**Blender 5.2:**
- The engine id is `BLENDER_EEVEE`.
- Set `image_settings.media_type` *before* `file_format`.
- Collada import was removed: grade `.dae` as FAIL.
- `shape_key_add()` creates keys with value 1.0; set it to 0.
- Add-on properties live in `bl_system_properties_get()`, not `keys()`.
- `sys.exit(n)` in a `-P` script passes n through as Blender's exit code. `SystemExit("msg")` gives 1, and an uncaught exception gives 3 (with `--python-exit-code 3`).
- `-Y` blocks auto-run texts *and* Python drivers.
- Always open untrusted `.blend` files with `-Y`, and import FBX with `use_image_search=False, use_anim=False`.
- Linked libraries are read when the file opens, so they can only be recorded, not blocked.

**ffmpeg 9:**
- PNG frames carry an sRGB transfer tag into the output; stamp BT.709 with `setparams`.
- Burn subtitles with `ass=<file>:fontsdir=fonts:shaping=complex`, using names relative to `cwd` so nothing needs filter escaping.
- Homebrew's plain `ffmpeg` lacks libass; use `ffmpeg-full`.

**Other:**
- Metal crashed once when 16 preview renders ran in parallel. Keep inspections to 4 or fewer at a time.
- Treat downloaded files as untrusted. Give each download its own directory, pass paths as arguments, and run Python that reads them with `-I`. `check-character` already sandboxes zips: path traversal, size, member count and compression ratio are all checked.

---

## 7. File map

| Path | What |
|---|---|
| `orchestrator/main.py` | CLI: `doctor`, `smoke-test` / `--smoke-test`, `check-character [--all]` |
| `orchestrator/settings.py` | Loads `config/settings.yaml` + `.env` and resolves per-OS paths. No hardcoded machine paths elsewhere |
| `orchestrator/blender_runner.py` | Isolated Blender subprocess: minimal env, process-group kill, logs, C§2 exit mapping |
| `orchestrator/ffmpeg_tools.py` | ffmpeg self-check, ASS writer, encode, QC (ffprobe, black, freeze, silence, clipping, font) |
| `orchestrator/character_check.py` | Intake: locate model / zip / `rigged.*`, `source.yaml`, grading, reports |
| `orchestrator/licences.py` + `config/licences.yaml` | Closed allowlist licence gate, rf_hosts, denied tags and IP terms, credit lines |
| `orchestrator/exitcodes.py` | 0 / 2 / 3 / 65 / 66 / 70 / 75 / 78 (CONTRACTS C§2) |
| `blender_engine/inspect_character.py` | Pure bpy inspector: rig, face shapes (must move), textures, scripts, previews |
| `blender_engine/face_names.py` | ARKit-52, Oculus-15, VRM and CC name rules (no bpy; shared) |
| `blender_engine/smoke_scene.py`, `common.py` | Smoke render; version gate via `STUDIO_BLENDER_VERSION` (exit 78) |
| `config/quality_gates.yaml` | QC thresholds (CONTRACTS C§5) |
| `tests/` | Unit and Blender tests; `tests/fixtures/make_test_characters.py` builds the synthetic characters |
| `workspace/` (git-ignored) | `jobs/`, `output/`, `character_checks/<name>/`, `test_fixtures/` |
| `assets/incoming/` (git-ignored except README) | The user's character drop folder |

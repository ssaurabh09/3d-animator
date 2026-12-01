# Hindi 3D Animation Studio

Fully automated Hindi, Pixar-style 3D animated videos for YouTube: LLM plan → Hindi TTS → lip-sync → headless
Blender 5.2 → ffmpeg → QC.

**Goal (never deviate):** automated, good-quality, $0 Hindi 3D videos for YouTube, as specified in Spec v2. Work
only on what moves that goal forward, in the roadmap order. No side projects, extra features or speculative work.
If a request or idea drifts from the goal or contradicts a recorded decision, stop and ask the user.

**Start every session by reading `HANDOFF.md` and `DECISIONS.md`.** Continue from the handoff's "Next steps".

## Session rules

- **Always update `HANDOFF.md`** (Status + Next steps) after every completed task, not only at the end of the
  session.
- **Record every decision in `DECISIONS.md`**: the user's choices and technical choices alike, with date, decision,
  why and who decided. Never silently change a recorded decision; add a new row that supersedes it.

## Hard rules

- **$0 only:** open-source, local or genuinely free tiers. Everything must allow **commercial use** (monetized
  YouTube). Check code and weights licences separately.
- The build spec is `Automated 3D Animation Studio - Spec v2.md`; interfaces are in `docs/CONTRACTS.md`. Do not
  edit the v1 spec or the research report.
- Blender is pinned to **5.2 LTS** on every machine. `blender_engine/` is pure bpy + stdlib (+ bundled numpy).
  Pass data in through JSON file paths.
- Downloaded assets are untrusted. Open `.blend` files with auto-exec disabled (`-Y`). Never run code from downloads.
- Every heavy stage runs as its own subprocess, with logs under `workspace/jobs/<job>/logs/`.
- Confirm with the user before installs, long jobs or anything outward-facing. Don't commit unless asked.
- Keep replies short and lead with the answer.

## Coding standards

**Python (orchestrator, tools, tests)**
- Python 3.12 in `.venv`, created with uv. Start each module with `from __future__ import annotations`. Type-hint
  public functions. Use `pathlib.Path` for every path. Max line length is 120.
- No hardcoded machine paths, versions or thresholds. They belong in `config/settings.yaml`,
  `config/quality_gates.yaml` or `config/licences.yaml`, resolved through `orchestrator/settings.py`, with
  `.env`/environment overrides.
- Errors: raise `StageError(message, code)` with a code from `orchestrator/exitcodes.py`, following CONTRACTS C§2.
  The message names the file or setting the user must fix. Fail fast and never swallow exceptions silently.
- Subprocesses: always an argv list, never `shell=True`. Always set a timeout and capture logs to
  `workspace/jobs/<job>/logs/`. Blender runs only through `blender_runner.run_blender`, which gives it its own
  process group, a minimal env and exit-code mapping. ffmpeg gets file names relative to `cwd`, so filtergraphs
  need no escaping.
- Writes are atomic: write to a temp file or folder, then `os.replace`. Read YAML only with `yaml.safe_load`. Never
  use `eval`/`exec` or pickle on data.
- Untrusted input (downloads, archives, `source.yaml`): extract with the safe-extract checks for traversal, size,
  member count and ratio. Never execute anything from a download.

**Blender scripts (`blender_engine/`)**
- Pure `bpy` + stdlib + Blender's bundled numpy; no pip packages. Inputs arrive as CLI args after `--`, parsed with
  `common.script_args`. Outputs are JSON files written with `common.write_json`.
- Call `common.assert_version()` first. It exits 78 on a version mismatch.
- Always write the output JSON, even on partial failure: record problems in `errors[]` instead of crashing. Read
  vertex data with `foreach_get` and numpy, not Python loops, for anything large.
- Before using an API, check it against Blender **5.2**: there are 5.x breaks such as slotted Actions,
  `media_type` before `file_format`, and removed Collada (Spec §16). Prove a new API call with a small headless
  probe (`blender -b -Y --factory-startup -P probe.py`) before relying on it.
- Name lists and pure logic shared with the orchestrator go in modules that do not import bpy, like `face_names.py`.

**Tests and verification**
- Test what can break the goal, and nothing else:
  - **Must have:** licence gate, grading tiers, exit codes, QC detectors (each with a fixture proving it fires),
    untrusted-input safety, timeline/sync maths, and every Blender API path the pipeline depends on.
  - **Never add:** duplicates of existing cases, tests of trivial getters or private implementation details, or
    tests that only restate the code.
  - Before adding a test, ask: would it catch a real regression that no existing test catches?
- Every bug fix comes with a test that failed before the fix.
- pytest markers: `unit` (default), `ffmpeg`, `blender`, `gpu`, `e2e`. Every test gets one.
- Test assets are synthetic, built by scripts like `tests/fixtures/make_test_characters.py`. Never commit
  third-party models.
- Before saying "done", run `tools/ci.sh --full` and the smoke test. For bpy changes, also run the real Blender
  path end to end. Report failures with their output and never claim a pass you did not see.

**Dependencies and style**
- Before adding a dependency, check its licence (commercial use), whether it runs on macOS arm64 and Ubuntu, and
  whether it is maintained. Pin it in the right requirements file. Engine or ML deps get their own venv, never the
  core one.
- Keep it simple: small functions, no speculative abstractions, and no new files when an existing module fits.
- No unnecessary comments. Never restate what the code does. Comment only a non-obvious *why*: a workaround, a
  Blender/ffmpeg quirk, a contract reference. Keep docstrings to one or two lines on modules and public functions.
- Determinism: record every seed and random draw in the job's outputs, so a rerun reproduces the result.

## Commands

```bash
.venv/bin/python -m orchestrator.main doctor
.venv/bin/python -m orchestrator.main --smoke-test
.venv/bin/python -m orchestrator.main check-character --all      # grades assets/incoming/<name>/
.venv/bin/python -m pytest -q tests -o addopts=                   # all tests incl. Blender
```

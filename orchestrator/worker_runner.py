"""Run a JSONL worker in its own venv (spec §2.3 rule 4): isolated Python, minimal env, own process group, timeout."""

from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
from pathlib import Path

from . import exitcodes
from .exitcodes import StageError
from .settings import REPO_ROOT

ENV_KEEP = ("PATH", "HOME", "TMPDIR", "LANG", "HF_HOME")


def run_worker(cfg: dict, items: list[dict], work_dir: Path, stage: str, name: str, attempt: int = 1,
               extra_args: list[str] | None = None) -> list[dict]:
    """Write items to <work_dir>/<stage>/<name>_in.jsonl, run cfg's worker, return its JSONL results.

    cfg: {venv, worker, revision, timeout_s}. Exit 78 from the worker -> CONFIG; timeout or a signal -> TRANSIENT;
    any other failure -> QC_FAIL (C§1: engine error 66).
    """
    python = REPO_ROOT / cfg["venv"] / "bin" / "python"
    worker = REPO_ROOT / cfg["worker"]
    if not python.is_file() or not worker.is_file():
        raise StageError(f"{name}: {python} or {worker} missing; install it from its requirements-*.txt",
                         exitcodes.CONFIG)
    stage_dir, logs = work_dir / stage, work_dir / "logs"
    stage_dir.mkdir(parents=True, exist_ok=True)
    logs.mkdir(parents=True, exist_ok=True)
    inp, out = stage_dir / f"{name}_in.jsonl", stage_dir / f"{name}_results.jsonl"
    inp.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in items), encoding="utf-8")
    out.unlink(missing_ok=True)
    # -I: the worker cannot import orchestrator code; HF_HUB_OFFLINE: model weights come from the cache only.
    argv = [str(python), "-I", str(worker), "--in", str(inp), "--out", str(out), "--revision", str(cfg["revision"]),
            *(extra_args or [])]
    env = {k: os.environ[k] for k in ENV_KEEP if os.environ.get(k)} | {"HF_HUB_OFFLINE": "1"}
    stem = logs / f"{stage}_{attempt}.{name}"
    with open(f"{stem}.stdout.log", "w") as so, open(f"{stem}.stderr.log", "w") as se:
        proc = subprocess.Popen(argv, stdout=so, stderr=se, env=env, cwd=REPO_ROOT, start_new_session=True)
        try:
            rc = proc.wait(timeout=int(cfg.get("timeout_s", 1800)))
        except subprocess.TimeoutExpired:
            _kill_group(proc)
            raise StageError(f"{name} timed out; see {stem}.stderr.log", exitcodes.TRANSIENT) from None
        except BaseException:
            _kill_group(proc)
            raise
    if rc == exitcodes.CONFIG:
        raise StageError(f"{name} cannot load its model; see {stem}.stderr.log", exitcodes.CONFIG)
    if rc < 0:
        raise StageError(f"{name} was killed (signal {-rc}, likely out of memory)", exitcodes.TRANSIENT)
    if rc != 0 or not out.is_file():
        raise StageError(f"{name} failed (rc {rc}); see {stem}.stderr.log", exitcodes.QC_FAIL)
    return [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines() if x.strip()]


def _kill_group(proc: subprocess.Popen) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(proc.pid, signal.SIGKILL)
    proc.wait()

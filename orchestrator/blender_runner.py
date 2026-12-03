"""Run headless Blender as an isolated subprocess with full logging.

Every call writes <log_dir>/<name>.stdout.log and .stderr.log. The process runs in its own
process group so a timeout kills Blender and anything it spawned.
"""

from __future__ import annotations

import contextlib
import os
import re
import signal
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from . import exitcodes
from .exitcodes import StageError
from .settings import REPO_ROOT, Settings

ENGINE_DIR = REPO_ROOT / "blender_engine"


@dataclass
class BlenderResult:
    returncode: int
    seconds: float
    stdout_log: Path
    stderr_log: Path
    argv: list[str]


# Environment passed to Blender (spec §2.5): no API keys or other secrets from the orchestrator's environment.
ENV_KEEP = ("PATH", "HOME", "TMPDIR", "LANG")


def blender_version(settings: Settings) -> str:
    """First line of `blender --version`, e.g. 'Blender 5.2.5 LTS'."""
    try:
        out = subprocess.run([str(settings.blender_bin), "--version"], capture_output=True, text=True,
                             timeout=120, env=_minimal_env(settings))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise StageError(f"Cannot run {settings.blender_bin} --version: {exc}", exitcodes.CONFIG) from exc
    return out.stdout.splitlines()[0].strip() if out.stdout.strip() else "unknown"


def check_blender(settings: Settings) -> str:
    """Return the Blender version string; StageError(CONFIG) when the binary is missing or the wrong version."""
    if not settings.blender_bin.is_file():
        raise StageError(f"Blender not found at {settings.blender_bin}. Set BLENDER_BIN.", exitcodes.CONFIG)
    version = blender_version(settings)
    want = settings.blender_required_version
    m = re.search(r"Blender (\d+)\.(\d+)", version)
    if not m or (int(m.group(1)), int(m.group(2))) != want:
        raise StageError(f"Blender {want[0]}.{want[1]} required, {settings.blender_bin} is '{version}'. "
                         "Pin the same LTS on every machine.", exitcodes.CONFIG)
    return version


def _minimal_env(settings: Settings, extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {k: os.environ[k] for k in ENV_KEEP if os.environ.get(k)}
    major, minor = settings.blender_required_version
    env["STUDIO_BLENDER_VERSION"] = f"{major}.{minor}"
    env.update(extra or {})
    return env


def run_blender(
    settings: Settings,
    script: str | Path,
    script_args: list[str],
    *,
    log_dir: Path,
    name: str,
    blend_file: Path | None = None,
    allow_autoexec: bool = False,
    timeout_s: int | None = None,
    extra_env: dict[str, str] | None = None,
    attempt: int = 1,
) -> BlenderResult:
    """Run `blender -b [blend] -P script -- args`.

    allow_autoexec=False (default) passes -Y so embedded Python in .blend files never runs.
    Only certified assets that need rig UI scripts (e.g. Rain/Snow) may pass True.
    Raises StageError with the C§2 code: CONFIG when Blender or the script is missing, TRANSIENT on timeout,
    otherwise exitcodes.map_blender_rc(rc).
    """
    blender = settings.blender_bin
    if not blender.is_file():
        raise StageError(f"Blender not found at {blender}. Set BLENDER_BIN.", exitcodes.CONFIG)

    script_path = Path(script)
    if not script_path.is_absolute():
        script_path = ENGINE_DIR / script_path
    if not script_path.is_file():
        raise StageError(f"Blender script missing: {script_path}", exitcodes.CONFIG)

    argv = [
        str(blender),
        "-b",
        "-y" if allow_autoexec else "-Y",
        "--factory-startup",
        "--python-exit-code",
        str(exitcodes.BLENDER_PYTHON_ERROR),
    ]
    backend = settings.blender_gpu_backend
    if backend:
        argv += ["--gpu-backend", backend]
    if blend_file is not None:
        argv.append(str(blend_file))
    argv += ["-P", str(script_path), "--", *[str(a) for a in script_args]]

    log_dir.mkdir(parents=True, exist_ok=True)
    stdout_log = log_dir / f"{name}.stdout.log"
    stderr_log = log_dir / f"{name}.stderr.log"
    env = _minimal_env(settings, extra_env)
    timeout = timeout_s or int(settings.section("blender").get("timeout_s", 3600))

    t0 = time.monotonic()
    with stdout_log.open("w", encoding="utf-8") as out, stderr_log.open("w", encoding="utf-8") as err:
        out.write("# argv: " + " ".join(argv) + "\n")
        out.flush()
        try:
            proc = subprocess.Popen(argv, stdout=out, stderr=err, env=env, cwd=REPO_ROOT, start_new_session=True)
        except OSError as exc:
            raise StageError(f"Cannot start Blender ({blender}): {exc}", exitcodes.CONFIG, stdout_log) from exc
        try:
            rc = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            _kill_group(proc)
            raise StageError(
                f"Blender timed out after {timeout}s ({name}); see {stdout_log}", exitcodes.TRANSIENT, stdout_log
            ) from None
        except BaseException:  # Ctrl-C, SIGTERM (main() turns it into SystemExit), anything else
            _kill_group(proc)
            raise
    seconds = time.monotonic() - t0

    if rc != 0:
        tail = _tail(stdout_log, 25) + "\n" + _tail(stderr_log, 15)
        code = exitcodes.map_blender_rc(rc, attempt)
        raise StageError(f"Blender exited with {rc} ({name}). Log tail:\n{tail}", code, stdout_log)
    return BlenderResult(rc, seconds, stdout_log, stderr_log, argv)


def _kill_group(proc: subprocess.Popen) -> None:
    """Kill Blender and everything it spawned (it runs in its own session, so Ctrl-C never reaches it)."""
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(proc.pid, signal.SIGKILL)
    proc.wait()


def _tail(path: Path, n: int) -> str:
    try:
        return "\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines()[-n:])
    except OSError:
        return ""

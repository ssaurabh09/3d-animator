"""C§2 exit codes: Blender rc mapping, runner failures, main() and check-character results."""

import json
import os
import subprocess
import time

import pytest

from orchestrator import exitcodes, main as cli
from orchestrator.blender_runner import check_blender, run_blender
from orchestrator.exitcodes import StageError, map_blender_rc
from orchestrator.settings import load_settings

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("rc,attempt,code", [
    (0, 1, 0), (3, 1, 3), (65, 1, 65), (66, 1, 66), (75, 1, 75), (78, 1, 78),
    (1, 1, 70), (2, 1, 70), (139, 1, 70), (-9, 1, 75), (-9, 2, 70), (-11, 1, 75),
])
def test_map_blender_rc(rc, attempt, code):
    assert map_blender_rc(rc, attempt) == code


@pytest.fixture
def runner(studio_env, tmp_path):
    fake, _, _ = studio_env
    script = tmp_path / "noop.py"
    script.write_text("")
    return fake, script, load_settings()


@pytest.mark.parametrize("rc,code", [(65, 65), (66, 66), (78, 78), (3, 3), (1, 70)])
def test_run_blender_maps_script_exit_codes(runner, tmp_path, rc, code):
    fake, script, s = runner
    fake.mode(f"exit{rc}")
    with pytest.raises(StageError) as exc:
        run_blender(s, script, [], log_dir=tmp_path / "logs", name="t")
    assert exc.value.code == code


def test_run_blender_passes_a_minimal_env(runner, tmp_path, monkeypatch):
    fake, script, s = runner
    monkeypatch.setenv("GEMINI_API_KEY", "secret")
    fake.mode("exit0")
    run_blender(s, script, ["--report", tmp_path / "x.json"], log_dir=tmp_path / "logs", name="t")
    env = fake.calls()[-1]["env"]
    assert "GEMINI_API_KEY" not in env and "BLENDER_BIN" not in env
    assert env["STUDIO_BLENDER_VERSION"] == "5.2"
    assert set(env) <= {"PATH", "HOME", "TMPDIR", "LANG", "STUDIO_BLENDER_VERSION", "__CF_USER_TEXT_ENCODING"}
    argv = fake.calls()[-1]["argv"]
    assert "-Y" in argv and "--factory-startup" in argv


def test_gpu_backend_override_reaches_blender_and_typos_are_config(runner, tmp_path, monkeypatch):
    """LOQ headless EEVEE may need Vulkan (docs/LOQ_SETUP.md step 9); the runner must pass it as a CLI flag."""
    fake, script, s = runner
    fake.mode("exit0")
    monkeypatch.setenv("BLENDER_GPU_BACKEND", "vulkan")
    run_blender(s, script, [], log_dir=tmp_path / "logs", name="t")
    argv = fake.calls()[-1]["argv"]
    assert argv[argv.index("--gpu-backend") + 1] == "vulkan" and argv.index("--gpu-backend") < argv.index("-P")
    monkeypatch.setenv("BLENDER_GPU_BACKEND", "vulcan")
    with pytest.raises(StageError) as exc:
        run_blender(s, script, [], log_dir=tmp_path / "logs", name="t")
    assert exc.value.code == exitcodes.CONFIG and "BLENDER_GPU_BACKEND" in str(exc.value)


def test_missing_blender_or_script_is_config(runner, tmp_path, monkeypatch):
    fake, script, s = runner
    with pytest.raises(StageError) as exc:
        run_blender(s, tmp_path / "missing.py", [], log_dir=tmp_path / "logs", name="t")
    assert exc.value.code == exitcodes.CONFIG
    monkeypatch.setenv("BLENDER_BIN", str(tmp_path / "nope" / "blender"))
    with pytest.raises(StageError) as exc:
        run_blender(load_settings(), script, [], log_dir=tmp_path / "logs", name="t")
    assert exc.value.code == exitcodes.CONFIG


def test_wrong_blender_version_is_config(runner):
    fake, _, s = runner
    assert check_blender(s).startswith("Blender 5.2")
    fake.version("Blender 4.2.3 LTS")
    with pytest.raises(StageError) as exc:
        check_blender(s)
    assert exc.value.code == exitcodes.CONFIG


def _dead(pid: int) -> bool:
    for _ in range(50):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.05)
    return False


def test_timeout_kills_blender_and_is_transient(runner, tmp_path):
    fake, script, s = runner
    fake.mode("sleep")
    with pytest.raises(StageError) as exc:
        run_blender(s, script, [], log_dir=tmp_path / "logs", name="t", timeout_s=1)
    assert exc.value.code == exitcodes.TRANSIENT
    assert _dead(int((fake.dir / "pid").read_text()))


def test_ctrl_c_kills_blender(runner, tmp_path, monkeypatch):
    fake, script, s = runner
    fake.mode("sleep")
    real_wait = subprocess.Popen.wait

    def interrupted_wait(self, timeout=None):
        if timeout is None:
            return real_wait(self)
        while not (fake.dir / "pid").exists():
            time.sleep(0.02)
        raise KeyboardInterrupt

    monkeypatch.setattr(subprocess.Popen, "wait", interrupted_wait)
    with pytest.raises(KeyboardInterrupt):
        run_blender(s, script, [], log_dir=tmp_path / "logs", name="t")
    assert _dead(int((fake.dir / "pid").read_text()))


# --------------------------------------------------------------------------- main()
def test_main_usage_errors():
    assert cli.main(["--no-such-flag"]) == exitcodes.USAGE
    assert cli.main([]) == exitcodes.USAGE


def test_main_internal_error_is_70(monkeypatch, capsys):
    def boom(settings):
        raise ValueError("bug")

    monkeypatch.setattr(cli, "cmd_doctor", boom)
    assert cli.main(["doctor"]) == exitcodes.INTERNAL
    assert "ValueError: bug" in capsys.readouterr().err


def test_main_returns_stage_error_code(monkeypatch):
    def fail(settings):
        raise StageError("ffmpeg missing", exitcodes.CONFIG)

    monkeypatch.setattr(cli, "cmd_doctor", fail)
    assert cli.main(["doctor"]) == exitcodes.CONFIG


def _incoming(assets, name, licence="CC0", model="model.fbx", **extra):
    folder = assets / "incoming" / name
    folder.mkdir(parents=True)
    (folder / model).write_bytes(b"fbx")
    src = {"title": name, "url": f"https://sketchfab.com/3d-models/{name}", "author": "a", "licence": licence, **extra}
    (folder / "source.yaml").write_text(json.dumps(src))  # JSON is valid YAML
    return folder


def test_check_character_exit_codes(studio_env):
    fake, assets, ws = studio_env
    assert cli.main(["check-character"]) == exitcodes.USAGE
    good = _incoming(assets, "meera")
    assert cli.main(["check-character", str(good)]) == exitcodes.OK
    pending = _incoming(assets, "rohan", licence="Free to use")
    assert cli.main(["check-character", str(good), str(pending)]) == exitcodes.INVALID_INPUT
    denied = _incoming(assets, "dadi", licence="CC-BY-NC-4.0")
    assert cli.main(["check-character", "--all"]) == exitcodes.QC_FAIL
    assert cli.main(["check-character", str(assets / "incoming" / "missing")]) == exitcodes.USAGE
    report = json.loads((ws / "character_checks" / "dadi" / "report.json").read_text())
    assert report["final_tier"] == "FAIL" and denied.joinpath("CHECK_RESULT.md").exists()


def test_check_character_report_fields(studio_env):
    fake, assets, ws = studio_env
    _incoming(assets, "meera")
    assert cli.main(["check-character", "--all"]) == exitcodes.OK
    r = json.loads((ws / "character_checks" / "meera" / "report.json").read_text())
    for key in ("name", "model", "source", "final_tier", "technical_tier", "licence", "credit_line", "checks",
                "next_steps_user", "next_steps_claude", "previews", "sha256", "checker_version", "blender_version"):
        assert key in r, key
    assert r["checker_version"] == "p0.2" and list(r["sha256"]) == ["model.fbx"]
    assert all({"id", "status", "detail"} <= set(c) for c in r["checks"])
    assert {c["id"]: c["status"] for c in r["checks"]}["licence_page"] == "warn"  # C§4.1: no screenshot yet
    (assets / "incoming" / "meera" / "licence_page.png").write_bytes(b"png")
    assert cli.main(["check-character", "--all"]) == exitcodes.OK
    r = json.loads((ws / "character_checks" / "meera" / "report.json").read_text())
    assert {c["id"]: c["status"] for c in r["checks"]}["licence_page"] == "pass"
    argv = fake.calls()[-1]["argv"]
    assert argv[argv.index("--min-shape-delta-rel") + 1] == "0.0005"


def test_blender_missing_is_78_before_grading(studio_env, monkeypatch, tmp_path):
    fake, assets, ws = studio_env
    _incoming(assets, "meera")
    monkeypatch.setenv("BLENDER_BIN", str(tmp_path / "none" / "blender"))
    assert cli.main(["check-character", "--all"]) == exitcodes.CONFIG
    assert not (ws / "character_checks" / "meera" / "report.json").exists()
    monkeypatch.setenv("BLENDER_BIN", str(fake.bin))
    fake.version("Blender 4.2.0")
    assert cli.main(["check-character", "--all"]) == exitcodes.CONFIG


def test_blender_crash_is_incomplete(studio_env):
    fake, assets, ws = studio_env
    _incoming(assets, "meera")
    fake.mode("exit1")
    assert cli.main(["check-character", "--all"]) == exitcodes.QC_FAIL
    r = json.loads((ws / "character_checks" / "meera" / "report.json").read_text())
    assert r["final_tier"] == "INCOMPLETE"


def test_import_failure_recorded_by_inspector_is_fail(studio_env, facts_factory):
    fake, assets, ws = studio_env
    _incoming(assets, "meera")
    fake.facts({"import_ok": False, "import_error": "RuntimeError: bad FBX", "errors": []})
    assert cli.main(["check-character", "--all"]) == exitcodes.QC_FAIL
    r = json.loads((ws / "character_checks" / "meera" / "report.json").read_text())
    assert r["final_tier"] == "FAIL"


def test_loose_zip_does_not_inherit_neighbour_licence(studio_env, tmp_path):
    """Reviewer repro: rohan_cc_by_nc.zip next to dadi's CC0 source.yaml graded A. Now PENDING."""
    import zipfile

    fake, assets, ws = studio_env
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    for n in ("dadi", "rohan_cc_by_nc"):
        with zipfile.ZipFile(downloads / f"{n}.zip", "w") as zf:
            zf.writestr("char/model.fbx", b"fbx")
    (downloads / "source.yaml").write_text("title: dadi\nurl: https://sketchfab.com/3d-models/dadi\n"
                                           "author: a\nlicence: CC0\n")
    assert cli.main(["check-character", str(downloads / "rohan_cc_by_nc.zip")]) == exitcodes.INVALID_INPUT
    r = json.loads((ws / "character_checks" / "rohan_cc_by_nc" / "report.json").read_text())
    assert (r["final_tier"], r["licence"]["status"]) == ("PENDING", "unknown")
    assert (downloads / "rohan_cc_by_nc.source.yaml").exists()  # template for this file only

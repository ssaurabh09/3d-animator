"""settings.py: .env parsing, directory overrides, binary resolution, format profiles."""

import pytest

from orchestrator import exitcodes
from orchestrator.exitcodes import StageError
from orchestrator.settings import REPO_ROOT, _load_dotenv, load_settings

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for key in ("BLENDER_BIN", "FFMPEG_BIN", "FFPROBE_BIN", "ASSETS_DIR", "WORKSPACE_DIR", "OUTPUT_DIR"):
        monkeypatch.delenv(key, raising=False)


def test_dotenv_inline_comments_export_and_quotes(tmp_path):
    env = tmp_path / ".env"
    env.write_text(
        "# comment\n"
        "\n"
        "BLENDER_BIN=/opt/blender-5.2.5/blender                            # Ubuntu default\n"
        "export FFMPEG_BIN=/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg   # macOS default (keg-only)\n"
        "OUTPUT_DIR=\"/data/out #1\"   # quoted values keep their '#'\n"
        "ASSETS_DIR='/mnt/assets'\n"
        "WORKSPACE_DIR=/mnt/ws#notacomment\n"
        "GEMINI_API_KEY=\n"
        "not a pair\n", encoding="utf-8")
    assert _load_dotenv(env) == {
        "BLENDER_BIN": "/opt/blender-5.2.5/blender",
        "FFMPEG_BIN": "/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg",
        "OUTPUT_DIR": "/data/out #1",
        "ASSETS_DIR": "/mnt/assets",
        "WORKSPACE_DIR": "/mnt/ws#notacomment",
        "GEMINI_API_KEY": "",
    }


def test_env_example_lines_work_when_uncommented(tmp_path):
    lines = [ln[2:] for ln in (REPO_ROOT / ".env.example").read_text().splitlines() if ln.startswith("# BLENDER_BIN")]
    (tmp_path / ".env").write_text("\n".join(lines) + "\n")
    values = _load_dotenv(tmp_path / ".env")
    assert values["BLENDER_BIN"] in {"/Applications/Blender.app/Contents/MacOS/Blender", "/opt/blender-5.2.5/blender"}


def test_assets_and_workspace_dirs_move_their_children(tmp_path, monkeypatch):
    monkeypatch.setenv("ASSETS_DIR", str(tmp_path / "assets"))
    monkeypatch.setenv("WORKSPACE_DIR", str(tmp_path / "ws"))
    s = load_settings()
    assert s.incoming_dir == tmp_path / "assets" / "incoming"
    assert s.fonts_dir == tmp_path / "assets" / "fonts"
    assert s.output_dir == tmp_path / "ws" / "output"
    monkeypatch.setenv("OUTPUT_DIR", str(tmp_path / "out"))
    assert load_settings().output_dir == tmp_path / "out"


def test_defaults_stay_in_the_repo():
    s = load_settings()
    assert s.incoming_dir == REPO_ROOT / "assets" / "incoming"
    assert s.output_dir == REPO_ROOT / "workspace" / "output"


def test_bare_binary_name_is_looked_up_on_path(tmp_path, monkeypatch):
    fake = tmp_path / "bin" / "myffmpeg"
    fake.parent.mkdir()
    fake.write_text("#!/bin/sh\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake.parent}:/usr/bin:/bin")
    monkeypatch.setenv("FFMPEG_BIN", "myffmpeg")
    assert load_settings().ffmpeg_bin == fake
    monkeypatch.setenv("FFMPEG_BIN", "not-on-path-ffmpeg")
    assert str(load_settings().ffmpeg_bin) == "not-on-path-ffmpeg"


def test_bad_settings_file_is_config_error(tmp_path):
    bad = tmp_path / "settings.yaml"
    bad.write_text("paths: [unclosed\n")
    with pytest.raises(StageError) as exc:
        load_settings(bad, tmp_path / ".env")
    assert exc.value.code == exitcodes.CONFIG


def test_format_profiles_follow_c5():
    s = load_settings()
    shorts = s.format_profile("shorts_1080x1920")
    assert shorts["safe_zone"] == {"top": 0.10, "bottom": 0.27, "left": 0.05, "right": 0.13}
    assert shorts["subtitle"]["max_chars_per_line"] == 20 and shorts["camera_preset_set"] == "vert_v1"
    land = s.format_profile("landscape_1920x1080")
    assert set(land["safe_zone"].values()) == {0.05} and land["subtitle"]["max_chars_per_line"] == 38
    for pid in ("smoke_1280x720", "golden_320x180", "golden_180x320"):
        p = s.format_profile(pid)
        keys = {"alignment", "margin_v", "font_size", "max_lines", "max_chars_per_line", "max_cps"}
        assert keys <= set(p["subtitle"])
    cc = s.section("character_check")
    assert cc["tiers"]["humanoid_min_slots"] == 14 and cc["min_shape_delta_rel"] == 0.0005
    assert (cc["max_unzipped_mb"], cc["max_members"], cc["max_ratio"], cc["timeout_s"]) == (4096, 20000, 200, 900)
    assert s.blender_required_version == (5, 2)

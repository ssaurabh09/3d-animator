"""ffmpeg helpers: self-check (C§5), ASS layout, QC parsing; real-ffmpeg tests are marked `ffmpeg`."""

import subprocess

import pytest

from orchestrator import exitcodes
from orchestrator import ffmpeg_tools as ff
from orchestrator.exitcodes import StageError
from orchestrator.settings import load_settings

FAKE_FF = """#!/bin/sh
case "$*" in
  *-version*) echo "ffmpeg version 6.1.1-3ubuntu5"; echo "configuration: --enable-gpl --enable-libx264";;
  *-filters*) echo " .. loudnorm  A->A  x";;
esac
"""


@pytest.mark.unit
def test_check_ffmpeg_reports_every_miss_as_config(tmp_path, monkeypatch):
    fake = tmp_path / "ffmpeg"
    fake.write_text(FAKE_FF)
    fake.chmod(0o755)
    monkeypatch.setenv("FFMPEG_BIN", str(fake))
    s = load_settings()
    info = ff.ffmpeg_info(s)
    assert any("9.1 required" in p for p in info["problems"])
    assert any("libvmaf" in p for p in info["problems"]) and any("ebur128" in p for p in info["problems"])
    assert any("--enable-libass" in p for p in info["problems"])
    with pytest.raises(StageError) as exc:
        ff.check_ffmpeg(s)
    assert exc.value.code == exitcodes.CONFIG
    monkeypatch.setenv("FFMPEG_BIN", str(tmp_path / "missing" / "ffmpeg"))
    with pytest.raises(StageError) as exc:
        ff.check_ffmpeg(load_settings())
    assert exc.value.code == exitcodes.CONFIG


@pytest.mark.unit
@pytest.mark.parametrize("line,ok", [("ffmpeg version 9.1 Copyright", True), ("ffmpeg version n9.1-2-g1", True),
                                     ("ffmpeg version 9.10", False), ("ffmpeg version 8.0", False)])
def test_version_pattern(line, ok):
    assert bool(ff.FFMPEG_VERSION_RE.match(line)) is ok


@pytest.mark.unit
def test_run_errors_become_stage_errors(tmp_path):
    with pytest.raises(StageError) as exc:
        ff._run([str(tmp_path / "nope")], tmp_path / "logs" / "a.log")
    assert exc.value.code == exitcodes.CONFIG
    with pytest.raises(StageError) as exc:
        ff._run(["sleep", "5"], tmp_path / "logs" / "b.log", timeout=1)
    assert exc.value.code == exitcodes.TRANSIENT and (tmp_path / "logs" / "b.log").exists()


@pytest.mark.unit
def test_ass_uses_nested_subtitle_keys_and_safe_zone(tmp_path):
    s = load_settings()
    shorts = s.format_profile("shorts_1080x1920")
    ff.write_ass(tmp_path / "s.ass", [ff.Cue(0, 1, "नमस्ते")], shorts, "Noto Sans Devanagari")
    style = next(ln for ln in (tmp_path / "s.ass").read_text().splitlines() if ln.startswith("Style:"))
    f = style.split(",")
    assert (f[2], f[18], f[19], f[20], f[21]) == ("64", "2", "54", "140", "520")  # size, align, L, R, V
    old = {"width": 1280, "height": 720, "subtitle_font_size": 44, "subtitle_margin_v": 50}
    ff.write_ass(tmp_path / "o.ass", [], old, "X")
    assert ",44," in (tmp_path / "o.ass").read_text()


@pytest.mark.unit
def test_subtitle_font_check(tmp_path):
    log = tmp_path / "enc.log"
    log.write_text("[Parsed_ass_0 @ 0x1] fontselect: (Noto Sans Devanagari, 400, 0) -> NotoSansDevanagari-Regular, 0, "
                   "NotoSansDevanagari-Regular\n")
    assert ff.subtitle_font_check(log, "NotoSansDevanagari-Regular.ttf")[0]
    log.write_text("fontselect: (Noto Sans Devanagri, 400, 0) -> /System/Library/Fonts/Helvetica.ttc, -1, Helvetica\n"
                   "Glyph 0x928 not found, selecting one more font for (Noto Sans Devanagri, 400, 0)\n")
    ok, detail = ff.subtitle_font_check(log, "NotoSansDevanagari-Regular.ttf")
    assert not ok and "Helvetica" in detail and "0x928" in detail
    log.write_text("no subtitles\n")
    assert not ff.subtitle_font_check(log, "NotoSansDevanagari-Regular.ttf")[0]


@pytest.mark.unit
def test_frozen_seconds():
    assert ff._frozen_seconds("lavfi.freezedetect.freeze_start: 0\n", 2.0) == 2.0
    log = "freeze_start: 1.0\nfreeze_duration: 2\nfreeze_end: 3.0\nfreeze_start: 8.5\n"
    assert ff._frozen_seconds(log, 10.0) == 3.5


@pytest.mark.unit
def test_qc_records_use_c1_shape():
    qc = ff.QCResult(passed=True)
    qc.add("x", False, "detail", 1, 2)
    assert qc.checks == [{"id": "x", "status": "fail", "value": 1, "threshold": 2, "detail": "detail"}]
    assert not qc.passed


# --------------------------------------------------------------------------- real ffmpeg
@pytest.fixture
def real_ff():
    s = load_settings()
    try:
        ff.check_ffmpeg(s)
    except StageError as exc:
        pytest.skip(f"pinned ffmpeg not available: {exc}")
    return s


def _clip(s, work, *, moving: bool, silent: bool, frames=48):
    (work / "frames").mkdir(parents=True)
    src = "testsrc2=s=320x180:r=24" if moving else "color=c=gray:s=320x180:r=24"
    subprocess.run([str(s.ffmpeg_bin), "-v", "error", "-f", "lavfi", "-i", src, "-frames:v", str(frames),
                    str(work / "frames" / "f_%06d.png")], check=True)
    audio = "anullsrc=r=48000:cl=stereo" if silent else "sine=frequency=440:sample_rate=48000"
    subprocess.run([str(s.ffmpeg_bin), "-v", "error", "-f", "lavfi", "-i", audio, "-t", str(frames / 24), "-ac", "2",
                    "-c:a", "pcm_s16le", str(work / "audio.wav")], check=True)
    out = work / "out.mp4"
    ff.encode_frames(s, work_dir=work, frames_glob_dir="frames", fps=24, audio_name="audio.wav", ass_name=None,
                     out_path=out, log_dir=work / "logs", frames=frames)
    return out


@pytest.mark.ffmpeg
def test_encode_and_qc_pass_on_a_good_clip(real_ff, tmp_path):
    out = _clip(real_ff, tmp_path, moving=True, silent=False)
    argv = (tmp_path / "logs" / "ffmpeg_encode.log").read_text().splitlines()[0]
    assert "-keyint_min 12 -sc_threshold 0" in argv and "-frames:v 48" in argv
    qc = ff.basic_video_qc(real_ff, out, expected_frames=48, fps=24, width=320, height=180, log_dir=tmp_path / "logs")
    assert qc.passed, [c for c in qc.checks if c["status"] != "pass"]


@pytest.mark.ffmpeg
def test_qc_fails_frozen_silent_clip(real_ff, tmp_path):
    out = _clip(real_ff, tmp_path, moving=False, silent=True)
    qc = ff.basic_video_qc(real_ff, out, expected_frames=48, fps=24, width=320, height=180, log_dir=tmp_path / "logs")
    failed = {c["id"] for c in qc.checks if c["status"] == "fail"}
    assert {"audio_not_silent", "no_frozen_video"} <= failed


@pytest.mark.ffmpeg
def test_extract_frame_with_percent_in_path(real_ff, tmp_path):
    out = _clip(real_ff, tmp_path / "clip", moving=True, silent=False)
    target = tmp_path / "ws 50%d" / "still.png"
    target.parent.mkdir()
    ff.extract_frame(real_ff, out, 1.0, target, tmp_path / "logs")
    assert target.is_file()

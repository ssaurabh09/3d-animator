"""FFmpeg/ffprobe helpers: test audio, ASS subtitles (Devanagari-safe), YouTube-ready encode, basic QC.

Filter arguments reference files by name relative to `cwd` so paths never need filtergraph escaping.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from . import exitcodes
from .exitcodes import StageError
from .settings import Settings


def _run(argv: list[str], log_path: Path, cwd: Path | None = None, timeout: int = 3600) -> str:
    """Run ffmpeg/ffprobe, log argv + output, return stderr. Failures raise StageError (missing binary: CONFIG)."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    header = "# argv: " + " ".join(argv) + "\n"
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, cwd=cwd, timeout=timeout)
    except (FileNotFoundError, PermissionError) as exc:
        log_path.write_text(header + f"cannot run: {exc}\n", encoding="utf-8")
        raise StageError(f"Cannot run {argv[0]}: {exc}", exitcodes.CONFIG, log_path) from exc
    except subprocess.TimeoutExpired as exc:
        log_path.write_text(header + f"timed out after {timeout}s\n", encoding="utf-8")
        raise StageError(f"{Path(argv[0]).name} timed out after {timeout}s; see {log_path}",
                         exitcodes.TRANSIENT, log_path) from exc
    log_path.write_text(header + proc.stdout + "\n--- stderr ---\n" + proc.stderr, encoding="utf-8")
    if proc.returncode != 0:
        tail = "\n".join(proc.stderr.splitlines()[-20:])
        raise StageError(f"{Path(argv[0]).name} failed ({proc.returncode}); see {log_path}\n{tail}",
                         exitcodes.TRANSIENT, log_path)
    return proc.stderr


FFMPEG_VERSION_RE = re.compile(r"^ffmpeg version n?9\.1(?![0-9])")
REQUIRED_FILTERS = ["ass", "loudnorm", "ebur128", "blackdetect", "freezedetect", "silencedetect",
                    "sidechaincompress", "libvmaf"]
REQUIRED_BUILD_FLAGS = ["--enable-libass", "--enable-libharfbuzz"]


def ffmpeg_info(settings: Settings) -> dict[str, object]:
    """Version, filters and build flags of the configured ffmpeg, plus `problems` (empty when usable; C§5)."""
    ff = settings.ffmpeg_bin
    if not ff.is_file():
        return {"version": "missing", "filters": {}, "flags": {},
                "problems": [f"ffmpeg not found at {ff}. On macOS: brew install ffmpeg-full"]}

    def out(*args: str) -> str:
        try:
            return subprocess.run([str(ff), "-hide_banner", *args], capture_output=True, text=True, timeout=60).stdout
        except (OSError, subprocess.TimeoutExpired) as exc:
            return f"error: {exc}"

    ver = out("-version")
    listing = out("-filters")
    names = {line.split()[1] for line in listing.splitlines() if len(line.split()) > 2 and line.startswith(" ")}
    version = ver.splitlines()[0] if ver.strip() else "unknown"
    filters = {n: (n in names) for n in REQUIRED_FILTERS}
    flags = {f: (f in ver) for f in REQUIRED_BUILD_FLAGS}
    problems = []
    if not FFMPEG_VERSION_RE.match(version):
        problems.append(f"ffmpeg 9.1 required, found '{version}'")
    problems += [f"filter '{n}' missing" for n, ok in filters.items() if not ok]
    problems += [f"built without {f}" for f, ok in flags.items() if not ok]
    return {"version": version, "filters": filters, "flags": flags,
            "libass": flags["--enable-libass"], "libharfbuzz": flags["--enable-libharfbuzz"], "problems": problems}


def check_ffmpeg(settings: Settings) -> dict[str, object]:
    """ffmpeg_info(), raising StageError(CONFIG) on any miss (C§2, C§5)."""
    info = ffmpeg_info(settings)
    if info["problems"]:
        raise StageError("ffmpeg is not usable: " + "; ".join(info["problems"]), exitcodes.CONFIG)
    return info


# --------------------------------------------------------------------------- audio
def make_test_tone(settings: Settings, out_wav: Path, seconds: float, log_dir: Path) -> Path:
    sr = int(settings.section("encode").get("sample_rate", 48000))
    _run([str(settings.ffmpeg_bin), "-hide_banner", "-y", "-f", "lavfi",
          "-i", f"sine=frequency=440:sample_rate={sr}:duration={seconds}",
          "-af", "volume=-18dB", "-ac", "2", "-c:a", "pcm_s16le", str(out_wav)],
         log_dir / "ffmpeg_tone.log")
    return out_wav


# --------------------------------------------------------------------------- subtitles
@dataclass
class Cue:
    start: float
    end: float
    text: str


def _ass_time(t: float) -> str:
    cs = int(round(t * 100))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, cs = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def write_ass(path: Path, cues: list[Cue], profile: dict, font_name: str) -> Path:
    """Write a minimal ASS file. No override tags inside words: libass shapes each run as a whole.

    Size, alignment and MarginV come from profile.subtitle; MarginL/R keep the text inside profile.safe_zone.
    """
    w, h = profile["width"], profile["height"]
    sub = profile.get("subtitle") or {}
    safe = profile.get("safe_zone") or {}
    size = sub.get("font_size", profile.get("subtitle_font_size", 48))
    margin_v = sub.get("margin_v", profile.get("subtitle_margin_v", 60))
    alignment = sub.get("alignment", 2)
    margin_l = round(float(safe.get("left", 0)) * w) if safe else 60
    margin_r = round(float(safe.get("right", 0)) * w) if safe else 60
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {w}",
        f"PlayResY: {h}",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
        "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,{font_name},{size},&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,"
        f"3,1,{alignment},{margin_l},{margin_r},{margin_v},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for c in cues:
        text = c.text.replace("\n", "\\N").replace("{", "(").replace("}", ")")
        lines.append(f"Dialogue: 0,{_ass_time(c.start)},{_ass_time(c.end)},Default,,0,0,0,,{text}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


# --------------------------------------------------------------------------- encode
def encode_frames(
    settings: Settings,
    *,
    work_dir: Path,
    frames_glob_dir: str,
    fps: int,
    audio_name: str,
    ass_name: str | None,
    out_path: Path,
    log_dir: Path,
    frames: int | None = None,
) -> Path:
    """Encode work_dir/<frames_glob_dir>/f_%06d.png + audio into a YouTube-ready MP4 (C§8 command line).

    `audio_name` and `ass_name` are file names inside work_dir (used as ffmpeg cwd). `frames` pins the output
    to exactly N video frames.
    """
    enc = settings.section("encode")
    vf = []
    if ass_name:
        vf.append(f"ass={ass_name}:fontsdir=fonts:shaping=complex")
    vf.append("scale=out_color_matrix=bt709:out_range=tv")
    vf.append(f"format={enc.get('pix_fmt', 'yuv420p')}")
    # PNG frames carry an sRGB transfer tag that ffmpeg 9 propagates; stamp BT.709 on the frames themselves.
    vf.append("setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709")
    argv = [
        str(settings.ffmpeg_bin), "-hide_banner", "-y",
        "-framerate", str(fps), "-start_number", "1", "-i", f"{frames_glob_dir}/f_%06d.png",
        "-i", audio_name,
        "-map", "0:v:0", "-map", "1:a:0",
        "-vf", ",".join(vf),
        "-c:v", enc.get("vcodec", "libx264"), "-profile:v", enc.get("profile", "high"),
        "-preset", enc.get("preset", "slow"), "-crf", str(enc.get("crf", 18)), "-tune", enc.get("tune", "animation"),
        "-g", str(enc.get("gop", 12)), "-keyint_min", str(enc.get("gop", 12)), "-sc_threshold", "0",
        "-bf", "2", "-flags", "+cgop",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
        "-c:a", enc.get("acodec", "aac"), "-b:a", str(enc.get("audio_bitrate", "384k")),
        "-ar", str(enc.get("sample_rate", 48000)),
        *(["-frames:v", str(frames)] if frames else []),
        "-movflags", "+faststart",
        str(out_path),
    ]
    _run(argv, log_dir / "ffmpeg_encode.log", cwd=work_dir)
    return out_path


def extract_frame(settings: Settings, video: Path, at_s: float, out_png: Path, log_dir: Path) -> Path:
    # -update 1: write one plain file, so a '%' in the path is never read as an image-sequence pattern.
    _run([str(settings.ffmpeg_bin), "-hide_banner", "-y", "-ss", f"{at_s:.3f}", "-i", str(video),
          "-frames:v", "1", "-update", "1", str(out_png)], log_dir / "ffmpeg_extract_frame.log")
    return out_png


# --------------------------------------------------------------------------- QC
@dataclass
class QCResult:
    passed: bool
    checks: list[dict] = field(default_factory=list)
    probe: dict = field(default_factory=dict)

    def add(self, name: str, ok: bool, detail: str, value=None, threshold=None) -> None:
        """Append a C§1 check record {id, status, value, threshold, detail}."""
        self.checks.append({"id": name, "status": "pass" if ok else "fail", "value": value,
                            "threshold": threshold, "detail": detail})
        self.passed = self.passed and bool(ok)


def ffprobe(settings: Settings, path: Path) -> dict:
    argv = [str(settings.ffprobe_bin), "-v", "error", "-count_frames", "-show_streams", "-show_format",
            "-of", "json", str(path)]
    try:
        out = subprocess.run(argv, capture_output=True, text=True, timeout=600)
    except (FileNotFoundError, PermissionError) as exc:
        raise StageError(f"Cannot run ffprobe ({settings.ffprobe_bin}): {exc}", exitcodes.CONFIG) from exc
    except subprocess.TimeoutExpired as exc:
        raise StageError(f"ffprobe timed out on {path}", exitcodes.TRANSIENT) from exc
    if out.returncode != 0:
        raise StageError(f"ffprobe failed on {path}: {out.stderr[-500:]}", exitcodes.QC_FAIL)
    return json.loads(out.stdout)


def subtitle_font_check(encode_log: Path, font_file: str) -> tuple[bool, str]:
    """True when libass used `font_file` for every subtitle run and found every glyph (read from the encode log).

    A misspelled font name silently falls back to a system font (or tofu boxes on Linux), so check the log.
    """
    try:
        text = encode_log.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return False, f"cannot read {encode_log}: {exc}"
    want = Path(font_file).stem.lower()
    picks = re.findall(r"fontselect: \((.*?)\) -> (.*)", text)
    wrong = sorted({target.strip() for _, target in picks if want not in target.lower()})
    missing = re.findall(r"Glyph (0x[0-9A-Fa-f]+) not found", text)
    if not picks:
        return False, "libass selected no font (subtitles not rendered?)"
    if wrong or missing:
        return False, f"fallback font(s) {wrong[:3]}; missing glyphs {sorted(set(missing))[:5]}"
    return True, f"{Path(font_file).stem} for every run"


def basic_video_qc(settings: Settings, path: Path, *, expected_frames: int, fps: int, width: int, height: int,
                   log_dir: Path) -> QCResult:
    """final_qc subset for P0: container/stream facts, frame count, A/V sync, black frames, clipping."""
    qc = QCResult(passed=True)
    if not path.is_file() or path.stat().st_size == 0:
        qc.add("file_exists", False, f"{path} missing or empty")
        return qc
    probe = ffprobe(settings, path)
    qc.probe = probe
    v = next((s for s in probe["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in probe["streams"] if s["codec_type"] == "audio"), None)
    qc.add("video_stream", v is not None, "h264 stream present" if v else "no video stream")
    qc.add("audio_stream", a is not None, "audio stream present" if a else "no audio stream")
    if v is None or a is None:
        return qc
    qc.add("codec", v.get("codec_name") == "h264" and v.get("profile") == "High",
           f"{v.get('codec_name')} / {v.get('profile')}")
    qc.add("pix_fmt", v.get("pix_fmt") == "yuv420p", str(v.get("pix_fmt")))
    qc.add("colour_tags", v.get("color_space") == "bt709" and v.get("color_primaries") == "bt709"
           and v.get("color_transfer") == "bt709", f"{v.get('color_space')}/{v.get('color_primaries')}/"
           f"{v.get('color_transfer')}")
    qc.add("resolution", (v.get("width"), v.get("height")) == (width, height), f"{v.get('width')}x{v.get('height')}")
    qc.add("frame_rate", Fraction(v.get("r_frame_rate", "0/1")) == fps, str(v.get("r_frame_rate")))
    n = int(v.get("nb_read_frames", -1))
    qc.add("frame_count", n == expected_frames, f"{n} (expected {expected_frames})")
    qc.add("audio_format", a.get("codec_name") == "aac" and int(a.get("sample_rate", 0)) == 48000,
           f"{a.get('codec_name')} {a.get('sample_rate')} Hz")
    vd, ad = float(v.get("duration", 0)), float(a.get("duration", 0))
    qc.add("av_sync", abs(vd - ad) <= 1.0 / fps + 0.03, f"video {vd:.3f}s audio {ad:.3f}s")

    err = _run([str(settings.ffmpeg_bin), "-hide_banner", "-nostats", "-i", str(path),
                "-vf", "blackdetect=d=0.05:pix_th=0.10,freezedetect=n=0.001:d=1",
                "-af", "astats=metadata=0:reset=0", "-f", "null", "-"], log_dir / "ffmpeg_qc_detect.log")
    blacks = re.findall(r"black_start:([\d.]+)", err)
    qc.add("no_black_frames", not blacks, "none" if not blacks else f"black at {blacks[:5]}")
    frozen = _frozen_seconds(err, vd)
    qc.add("no_frozen_video", frozen <= 0.5 * vd, f"{frozen:.2f}s of {vd:.2f}s frozen", round(frozen, 3),
           round(0.5 * vd, 3))
    levels = re.findall(r"Peak level dB:\s*(-?[\d.]+|-inf)", err)
    rms = [float(x) for x in re.findall(r"RMS level dB:\s*(-?[\d.]+|-inf)", err) if x != "-inf"]
    loudest_rms = max(rms) if rms else float("-inf")
    qc.add("audio_not_silent", loudest_rms >= -60.0, f"RMS {loudest_rms:.2f} dBFS", loudest_rms
           if rms else None, -60.0)
    peaks = [float(x) for x in levels if x != "-inf"]
    peak = max(peaks) if peaks else -120.0
    qc.add("no_audio_clipping", peak < -0.5, f"peak {peak:.2f} dBFS", peak, -0.5)
    return qc


def _frozen_seconds(log: str, duration: float) -> float:
    """Total frozen time from freezedetect output; a freeze still open at EOF runs to `duration`."""
    starts = [float(x) for x in re.findall(r"freeze_start: ([\d.]+)", log)]
    ends = [float(x) for x in re.findall(r"freeze_end: ([\d.]+)", log)]
    return sum((ends[i] if i < len(ends) else duration) - st for i, st in enumerate(starts))

"""run-plan maths (timeline, body plan, mix, resume) and make-set scatter: the parts that break sync or determinism."""

import struct
import wave
import zipfile

import pytest

from orchestrator import episode, exitcodes, sets
from orchestrator.character_check import _safe_extract
from orchestrator.exitcodes import StageError
from orchestrator.settings import load_settings


@pytest.mark.unit
def test_lines_follow_each_other_with_their_pauses():
    starts, n = episode.plan_timeline([40, 30], [500, 0], fps=24, lead_in_s=0.5, tail_s=1.0)
    assert starts == [13, 65] and n == 65 + 30 - 1 + 24  # 13 + 40 + 12 (0.5 s pause) = 65


@pytest.mark.unit
def test_scene_lipsync_places_lines_and_shifts_words():
    ls = {"channels": {"VIS_sil": [0.0, 0.0], "VIS_aa": [1.0, 1.0], "JAW_open": [0.5, 0.5]}, "rms": [0.3, 0.3],
          "words": [{"word": "a", "start_s": 0.0, "end_s": 0.08}]}
    full = episode.scene_lipsync([ls], [4], n=6, fps=24)
    assert full["channels"]["VIS_aa"] == [0, 0, 0, 1, 1, 0] and full["channels"]["VIS_sil"] == [1, 1, 1, 0, 0, 1]
    assert full["words"][0]["start_s"] == pytest.approx(3 / 24) and full["rms"][3] == 0.3


def _pick(aid):
    return {"idle": ("BODY-idle__v1", 61), "talk": ("BODY-talk__v1", 71), "namaste": ("BODY-namaste__v1", 30)}.get(aid)


@pytest.mark.unit
def test_gesture_lands_before_its_line_and_clips_cross_fade():
    strips = episode.body_plan([{"start": 20, "end": 80, "gesture": "namaste"}], n=100, pick=_pick, blend=8,
                               gesture_lead=3)
    assert [(s["action_id"], s["frame_start"], s["frame_end"], s["blend_in"]) for s in strips] == [
        ("idle", 1, 17, 0), ("namaste", 9, 47, 8), ("talk", 39, 80, 8), ("idle", 72, 101, 8)]


@pytest.mark.unit
def test_missing_body_clip_is_invalid_input():
    with pytest.raises(StageError) as exc:
        episode.body_plan([{"start": 5, "end": 9, "gesture": "juggle"}], n=20,
                          pick=lambda a: None if a == "juggle" else _pick(a), blend=4, gesture_lead=3)
    assert exc.value.code == exitcodes.INVALID_INPUT and "juggle" in str(exc.value)


def _wav(path, samples):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return path


@pytest.mark.unit
def test_dialogue_mix_is_sample_accurate_and_exactly_n_frames_long(tmp_path):
    a = _wav(tmp_path / "a.wav", [1000] * 10)
    out = episode.mix_dialogue([(a, 3)], n_frames=5, fps=24, out=tmp_path / "mix.wav")
    data = episode.read_wav(out)
    assert len(data) == 5 * 2000 and data[3999] == 0 and data[4000:4010] == [1000] * 10 and data[4010] == 0


@pytest.mark.unit
def test_resume_drops_truncated_and_newest_frames(tmp_path):
    good = b"\x89PNG" + b"x" * 20 + b"\x00\x00\x00\x00IEND\xaeB`\x82"
    for i in (1, 2, 3):
        (tmp_path / f"f_{i:06d}.png").write_bytes(good)
    (tmp_path / "f_000004.png").write_bytes(good[:-12])  # truncated: no IEND
    assert episode._clean_frames(tmp_path) == 3  # 4 truncated, 3 newest complete one is redone too
    assert sorted(p.name for p in tmp_path.iterdir()) == ["f_000001.png", "f_000002.png"]


@pytest.mark.unit
def test_scatter_is_seeded_and_keeps_the_stage_and_path_clear():
    cfg = {"seed": 7, "count": 200, "radius_m": [1, 10], "keep_clear_m": 2.0,
           "keep_clear_path": {"x": 0, "half_width_m": 1, "y": [-5, 5]}, "pieces": [["Grass", 0.3], ["Fern", 0.4]]}
    a, b = sets.scatter(cfg), sets.scatter(cfg)
    assert a == b and len(a) == 200
    assert all((x * x + y * y) ** 0.5 >= 2.0 and not (abs(x) < 1 and -5 <= y <= 5) for _, x, y, _, _ in a)


@pytest.mark.unit
def test_kit_extract_takes_only_the_named_folder(tmp_path):
    z = tmp_path / "kit.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("Kit/glTF/Tree.gltf", "{}")
        zf.writestr("Kit/FBX/Tree.fbx", "x")
        zf.writestr("Kit/License.txt", "CC0")
    _safe_extract(z, tmp_path / "out", load_settings().section("character_check"), {}, prefix="glTF/")
    assert sorted(str(p.relative_to(tmp_path / "out")) for p in (tmp_path / "out").rglob("*") if p.is_file()) == [
        "Kit/glTF/Tree.gltf"]


@pytest.mark.ffmpeg
def test_loud_speech_peaks_are_limited_so_loudnorm_stays_linear(tmp_path):
    s = load_settings()
    if not s.ffmpeg_bin.is_file():
        pytest.skip("ffmpeg not available")
    import math
    # Quiet speech-like bursts with sharp peaks (ep_0001: -27 LUFS, -10 dBTP) made loudnorm fall back to dynamic.
    rng = __import__("random").Random(3)
    amps = [rng.uniform(0.2, 1.0) if rng.random() > 0.25 else 0.0 for _ in range(48)]  # 0.2 s syllables, pauses
    sig = [int(amps[i // 9600] * (1200 * math.sin(i / 7 + math.sin(i / 300)) + (9000 if i % 2400 < 12 else 0)))
           for i in range(48000 * 8)]
    src = _wav(tmp_path / "stem.wav", sig)
    cfg = {"episode_lufs": -14, "true_peak_db": -1.5, "lra": 11}
    r = episode.loudnorm(s, src, tmp_path / "mix.wav", n_frames=192, fps=24, cfg=cfg, log_dir=tmp_path)
    assert r["second_pass"]["normalization_type"] == "linear" and r["pre_gain_db"] > 0
    assert len(episode.read_wav(tmp_path / "mix.wav")) == 192 * 2000


@pytest.mark.unit
def test_motion_blocks_cover_the_scene_exactly_and_respect_model_limits():
    from orchestrator.motion import motion_blocks
    segs = [{"prompt": "idle", "frames": 12}, {"prompt": "namaste", "frames": 53}, {"prompt": "talk", "frames": 400},
            {"prompt": "idle", "frames": 10}]
    blocks = motion_blocks(segs, fps=24, max_s=8.0, min_s=0.6, seed=5)
    assert sum(round(b["seconds"] * 24) for b in blocks) == 475  # every frame of the scene, no more
    assert all(0.6 <= b["seconds"] <= 8.0 for b in blocks)
    assert [b["prompt"] for b in blocks] == ["namaste", "talk", "talk", "talk"]  # short idles merged into neighbours
    assert [b["seed"] for b in blocks] == [5, 6, 7, 8]

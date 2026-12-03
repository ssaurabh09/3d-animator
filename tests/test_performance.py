"""Performance layer (spec §4.7): blink timing, emphasis, nods, emotion masking, gaze limits and determinism."""

import pytest

from orchestrator import performance as perf

pytestmark = pytest.mark.unit
FPS = 24


def lipsync(seconds=8.0, pp_frames=()):
    n = int(seconds * FPS)
    ch = {k: [0.0] * n for k in ("VIS_sil", "VIS_PP", "VIS_U", "VIS_O", "VIS_FF", "VIS_aa")}
    for f in pp_frames:
        ch["VIS_PP"][f] = 1.0
    rms = [0.2] * n
    words = [{"word": "पहला", "start_s": 0.2, "end_s": 0.8}, {"word": "ज़ोर", "start_s": 0.85, "end_s": 1.4},
             {"word": "अंत", "start_s": 1.45, "end_s": 2.0},            # phrase 1 ends at 2.0 s
             {"word": "फिर", "start_s": 3.0, "end_s": 3.6}]               # phrase 2 after a 1-s pause
    for f in range(int(0.85 * FPS), int(1.4 * FPS)):
        rms[f] = 1.0                                                     # 'ज़ोर' is the loud word
    return {"fps": FPS, "channels": ch, "rms": rms, "words": words}


def test_blinks_open_the_line_and_keep_natural_gaps():
    times = perf.blink_times(60.0, perf.random.Random(5))
    assert times[0] <= 0.25
    gaps = [b - a for a, b in zip(times, times[1:])]
    assert gaps and all(1.5 - 1e-3 <= g <= 7.0 + 1e-3 for g in gaps)  # times are stored to the millisecond


def test_same_seed_same_performance_new_seed_new_one():
    a, b = perf.perform_line(lipsync(), "happy", 0.7, 11), perf.perform_line(lipsync(), "happy", 0.7, 11)
    c = perf.perform_line(lipsync(), "happy", 0.7, 12)
    assert a == b and a["channels"]["BLINK_L"] != c["channels"]["BLINK_L"]
    assert perf.line_seed("ep1", "s1", "l1", "meera_rain_v1") == perf.line_seed("ep1", "s1", "l1", "meera_rain_v1")


def test_brows_rise_on_the_loud_word_and_head_nods_at_phrase_ends():
    p = perf.perform_line(lipsync(), "neutral", 0.7, 3)
    brow, pitch = p["channels"]["BROW_up"], p["head"]["pitch_deg"]
    assert max(brow[int(0.85 * FPS):int(1.4 * FPS)]) > 0.4 > max(brow[int(0.2 * FPS):int(0.6 * FPS)])
    assert [e["word"] for e in p["events"] if e["kind"] == "emphasis"][0] == "ज़ोर"
    assert min(pitch[int(1.9 * FPS):int(2.4 * FPS)]) < -2.0  # nod after phrase 1
    assert sum(e["kind"] == "nod" for e in p["events"]) == 2


def test_emotion_eases_off_under_closures_and_stays_in_range():
    p = perf.perform_line(lipsync(pp_frames=range(48, 54)), "happy", 0.8, 1)
    emo = p["channels"]["EMO_happy"]
    assert all(0 <= v <= 1 for v in emo)
    assert max(emo[48:54]) < 0.5 < min(emo[:40])
    assert "EMO_neutral" not in perf.perform_line(lipsync(), "neutral", 0.8, 1)["channels"]
    with pytest.raises(ValueError):
        perf.perform_line(lipsync(), "bored")


def test_head_and_gaze_stay_small_and_inside_rig_limits():
    p = perf.perform_line(lipsync(30.0), "neutral", 0.7, 9)
    assert max(abs(v) for v in p["head"]["yaw_deg"]) <= 3 and max(abs(v) for v in p["head"]["pitch_deg"]) <= 8
    assert max(abs(v) for v in p["gaze"]["yaw_deg"]) <= 35 and any(abs(v) > 1.5 for v in p["gaze"]["yaw_deg"])

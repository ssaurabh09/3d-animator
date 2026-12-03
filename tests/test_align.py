"""lipsync_qc detectors (spec §10; each with a fixture proving it fires) and the real TTS -> align -> QC chain."""

import copy
import json

import pytest

from orchestrator import align, tts
from orchestrator.settings import load_settings
from tests.test_tts import _maya2_ready

GATES = {"jaw_rms_r_min": 0.2, "jaw_lag_search_frames": 6, "max_changes_per_s": 12, "bilabial_closure_min": 1.0, "min_word_frames": 2,
         "min_word_logp": -3.0}


def clean() -> dict:
    """48 frames: 'माँ' = closure (frames 3-5) then an open vowel whose loudness rises and falls."""
    n = 48
    pp = [1.0 if 3 <= f <= 5 else 0.0 for f in range(n)]
    loud = [0.0] * 6 + [min(1.0, (f - 5) / 8) if f < 30 else max(0.0, (40 - f) / 10) for f in range(6, n)]
    aa = [0.0 if pp[f] else loud[f] for f in range(n)]
    ch = {f"VIS_{v}": [0.0] * n for v in ("sil", "PP", "FF", "TH", "DD", "kk", "CH", "SS", "nn", "RR", "aa", "E",
                                          "I", "O", "U")}
    ch["VIS_PP"], ch["VIS_aa"] = pp, aa
    ch["VIS_sil"] = [round(1 - pp[f] - aa[f], 4) for f in range(n)]
    ch["JAW_open"] = aa
    return {"fps": 24, "lead_frames": 1, "duration_s": 2.0, "channels": ch, "rms": [0.0] + aa[:-1],
            "words": [{"word": "माँ", "start_s": 0.15, "end_s": 1.7, "mean_logp": -0.2}],
            "segments": [{"viseme": "PP", "start_s": 0.17, "end_s": 0.25}, {"viseme": "aa", "start_s": 0.25,
                                                                           "end_s": 1.7}]}


def statuses(data):
    return {c["id"]: c["status"] for c in align.lipsync_qc(data, GATES)}


@pytest.mark.unit
def test_clean_lipsync_passes_every_check():
    assert set(statuses(clean()).values()) == {"pass"}


def _open_lips(d):
    d["channels"]["VIS_PP"] = [min(v, 0.5) for v in d["channels"]["VIS_PP"]]


def _one_frame_word(d):
    d["words"].append({"word": "न", "start_s": 1.7, "end_s": 1.72, "mean_logp": -0.1})


def _garbled_word(d):
    d["words"][0]["mean_logp"] = -6.0


def _jaw_against_loudness(d):
    d["channels"]["JAW_open"] = [1 - v for v in d["channels"]["JAW_open"]]


def _audio_drift(d):  # mouth 5 frames behind the sound: the correlation peak leaves the lead window
    d["channels"]["JAW_open"] = [0.0] * 5 + d["channels"]["JAW_open"][:-5]


def _chatter(d):
    for f in range(48):
        k = "VIS_E" if f % 2 else "VIS_O"
        d["channels"][k][f] = 2.0


@pytest.mark.unit
@pytest.mark.parametrize("mutate,check", [(_open_lips, "bilabial_closure"), (_one_frame_word, "word_frames"),
                                          (_garbled_word, "word_alignment"), (_jaw_against_loudness, "jaw_rms_r"), (_audio_drift, "jaw_sync"),
                                          (_chatter, "viseme_rate")])
def test_each_lipsync_detector_fires(mutate, check):
    d = copy.deepcopy(clean())
    mutate(d)
    assert statuses(d)[check] == "fail"


@pytest.mark.gpu
@pytest.mark.skipif(not _maya2_ready(), reason="TTS venv or weights missing")
def test_meera_line_through_tts_align_and_qc(tmp_path):
    s = load_settings()
    text = "नमस्ते! मेरा नाम मीरा है। आज मैं आपको एक छोटी-सी कहानी सुनाने वाली हूँ।"
    [r] = tts.generate_batch(s, [{"line_id": "l1", "tts_text": text, "voice_id": "meera", "seed": 1234,
                                  "out_wav": str(tmp_path / "tts" / "l1.wav")}], tmp_path)
    [a] = align.align_lines(s, [{"line_id": "l1", "wav": r["wav"], "text": text}], tmp_path)
    assert a["error"] is None
    qc = align.run_lipsync_qc(tmp_path, ["l1"])
    assert qc["status"] == "pass", [c for c in qc["checks"] if c["status"] != "pass"]
    data = json.loads((tmp_path / "lipsync" / "l1.json").read_text())
    assert [w["word"] for w in data["words"]][:3] == ["नमस्ते", "मेरा", "नाम"]

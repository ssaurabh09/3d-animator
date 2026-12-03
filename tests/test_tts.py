"""TTS stage (C§1 stage 6, C§3.4): voice resolution, the worker JSONL contract, exit-code mapping, real Maya 2."""

import json
import os
import sys
import wave

import pytest
import yaml

from orchestrator import exitcodes, tts
from orchestrator.exitcodes import StageError
from orchestrator.settings import REPO_ROOT, Settings, load_settings

FAKE_WORKER = """
import json, os, sys, time
args = sys.argv[sys.argv.index("--in") + 1], sys.argv[sys.argv.index("--out") + 1]
lines = [json.loads(l) for l in open(args[0], encoding="utf-8") if l.strip()]
mode = os.environ.get("HF_HUB_OFFLINE") and open(os.path.join(os.path.dirname(__file__), "mode.txt")).read().strip()
if mode == "sleep": time.sleep(30)
if mode.startswith("exit"): sys.exit(int(mode[4:]))
with open(args[1], "w", encoding="utf-8") as fh:
    for l in reversed(lines):
        fh.write(json.dumps({"line_id": l["line_id"], "wav": l["out_wav"], "voice": l.get("builtin_voice"),
                             "env": sorted(os.environ), "isolated": sys.flags.isolated, "error": None}) + "\\n")
"""


@pytest.fixture
def fake_engine(tmp_path, monkeypatch):
    venv = tmp_path / "venv" / "bin"
    venv.mkdir(parents=True)
    (venv / "python").symlink_to(sys.executable)
    worker = tmp_path / "fake_worker.py"
    worker.write_text(FAKE_WORKER)
    (tmp_path / "mode.txt").write_text("ok")
    voices = tmp_path / "voices.yaml"
    voices.write_text(yaml.safe_dump({"voices": {"meera": {"engine": "fake", "builtin_voice": "Vaidehi"}}}))
    monkeypatch.setattr(tts, "VOICES_FILE", voices)
    section = Settings.section
    engine = {"venv": str(tmp_path / "venv"), "worker": str(worker), "revision": "r1", "timeout_s": 3}
    monkeypatch.setattr(Settings, "section", lambda self, key: {"engines": {"fake": engine}}
                        if key == "tts" else section(self, key))
    monkeypatch.setenv("GEMINI_API_KEY", "secret")
    return tmp_path


def specs(tmp_path, *ids, voice="meera"):
    return [{"line_id": i, "tts_text": "नमस्ते", "voice_id": voice, "seed": 7, "out_wav": str(tmp_path / f"{i}.wav")}
            for i in ids]


@pytest.mark.unit
def test_batch_resolves_voices_and_keeps_input_order_in_an_isolated_env(fake_engine):
    res = tts.generate_batch(load_settings(), specs(fake_engine, "l1", "l2"), fake_engine / "job")
    assert [r["line_id"] for r in res] == ["l1", "l2"] and res[0]["voice"] == "Vaidehi"
    assert res[0]["isolated"] == 1 and "GEMINI_API_KEY" not in res[0]["env"] and "HF_HUB_OFFLINE" in res[0]["env"]


@pytest.mark.unit
@pytest.mark.parametrize("mode,code", [("exit78", exitcodes.CONFIG), ("exit3", exitcodes.QC_FAIL),
                                       ("sleep", exitcodes.TRANSIENT)])
def test_worker_failures_map_to_contract_codes(fake_engine, mode, code):
    (fake_engine / "mode.txt").write_text(mode)
    with pytest.raises(StageError) as exc:
        tts.generate_batch(load_settings(), specs(fake_engine, "l1"), fake_engine / "job")
    assert exc.value.code == code


@pytest.mark.unit
def test_unknown_voice_is_invalid_input(fake_engine):
    with pytest.raises(StageError) as exc:
        tts.generate_batch(load_settings(), specs(fake_engine, "l1", voice="nobody"), fake_engine / "job")
    assert exc.value.code == exitcodes.INVALID_INPUT


@pytest.mark.unit
def test_voice_table_points_at_a_configured_engine():
    s = load_settings()
    engines = s.section("tts")["engines"]
    for vid, v in tts.load_voices().items():
        assert v["engine"] in engines, vid
        assert tts.resolve_line(vid, tts.load_voices())["engine"] == v["engine"]


# --------------------------------------------------------------------------- real engine (Mac, MLX)
def _maya2_ready() -> bool:
    cfg = load_settings().section("tts")["engines"]["maya2"]
    snap = os.path.expanduser(f"~/.cache/huggingface/hub/models--maya-research--maya2-native/snapshots/{cfg['revision']}")
    return (REPO_ROOT / cfg["venv"] / "bin" / "python").is_file() and os.path.isdir(snap)


@pytest.mark.gpu
@pytest.mark.skipif(not _maya2_ready(), reason="venvs/tts_maya2 or the pinned Maya 2 weights are not installed")
def test_maya2_writes_48k_mono_s16_and_is_reproducible(tmp_path):
    lines = specs(tmp_path, "a", "b")  # same text, voice and seed: must be byte-identical (warm-up fix)
    res = tts.generate_batch(load_settings(), lines, tmp_path / "job")
    assert all(r["error"] is None for r in res) and res[0]["sha256"] == res[1]["sha256"]
    with wave.open(res[0]["wav"]) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (48000, 1, 2)
        assert 0.3 < w.getnframes() / 48000 < 5
    assert json.loads((tmp_path / "job" / "tts" / "maya2_results.jsonl").read_text().splitlines()[0])["engine"] == "maya2"

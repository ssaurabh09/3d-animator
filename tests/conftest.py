import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from orchestrator.character_check import face_names  # noqa: E402

# A stand-in for Blender: answers --version, records argv + env, then writes facts.json (or sleeps / exits).
FAKE_BLENDER = """#!{python} -I
import json, os, sys, time
from pathlib import Path
here = Path(__file__).resolve().parent
if "--version" in sys.argv:
    print((here / "version.txt").read_text().strip())
    sys.exit(0)
with (here / "calls.jsonl").open("a") as fh:
    fh.write(json.dumps({{"argv": sys.argv, "env": dict(os.environ)}}) + "\\n")
(here / "pid").write_text(str(os.getpid()))
mode = (here / "mode.txt").read_text().strip()
if mode == "sleep":
    time.sleep(60)
if mode.startswith("exit"):
    sys.exit(int(mode[4:]))
args = sys.argv[sys.argv.index("--") + 1:]
facts = json.loads((here / "facts.json").read_text())
facts["model"] = args[args.index("--model") + 1]
Path(args[args.index("--report") + 1]).write_text(json.dumps(facts))
"""


def make_facts(**over) -> dict:
    """facts.json of a tier-A character in the current inspector contract (p0.2)."""
    base = {
        "import_ok": True, "format": ".fbx", "import_note": "fbx", "blender_version": "5.2.5 LTS",
        "checker_version": "p0.2",
        "objects": {"meshes": 3, "character_meshes": 3, "armatures": 1},
        "mesh_stats": {"tris": 40_000, "tris_base": 40_000},
        "textures": {"images": 4, "packed": 4, "missing_count": 0, "libraries_missing": []},
        "armatures": [{"name": "rig", "bone_count": 65, "rig_type": "mixamo",
                       "humanoid": {"found": {}, "missing": [], "score": 16, "max": 16}, "finger_bones": 30,
                       "jaw_bones": [], "eye_bones": ["mixamorig:LeftEye"], "brow_bones": 0,
                       "face_control_bones": 0, "rest_pose": "T-pose", "skinned_meshes": ["Body"]}],
        "shape_keys": {"arkit": {"matched": list(face_names.ARKIT_52), "count": 52,
                                 "lipsync_matched": list(face_names.ARKIT_LIPSYNC), "lipsync_count": 16},
                       "oculus": {"matched": [], "count": 0}, "vrm_vowels": {"matched": [], "count": 0},
                       "cc_visemes": {"matched": [], "count": 0}, "blink_keys": ["eyeBlinkLeft"],
                       "mouth_open_key": "jawOpen", "static_ignored": 0, "brows": {"arkit": 5, "named": 5}},
        "mouth_interior": ["teeth"], "eye_parts": ["eyel"], "dimensions_m": {"height": 1.6},
        "orientation": "upright", "facing": "-Y",
        "scripts": {"texts": 0, "auto_run_texts": [], "python_drivers": 0, "autoexec_fail": False,
                    "linked_libraries": [], "outside_paths": []},
        "errors": [],
    }
    base.update(over)
    return base


class FakeBlender:
    def __init__(self, folder: Path):
        self.dir = folder
        folder.mkdir(parents=True, exist_ok=True)
        self.bin = folder / "blender"
        self.bin.write_text(FAKE_BLENDER.format(python=sys.executable), encoding="utf-8")
        self.bin.chmod(0o755)
        self.version("Blender 5.2.5 LTS")
        self.mode("ok")
        self.facts(make_facts())

    def version(self, text: str) -> None:
        (self.dir / "version.txt").write_text(text)

    def mode(self, text: str) -> None:
        (self.dir / "mode.txt").write_text(text)

    def facts(self, data: dict) -> None:
        (self.dir / "facts.json").write_text(json.dumps(data))

    def calls(self) -> list[dict]:
        p = self.dir / "calls.jsonl"
        return [json.loads(line) for line in p.read_text().splitlines()] if p.exists() else []


@pytest.fixture
def facts_factory():
    return make_facts


@pytest.fixture
def studio_env(tmp_path, monkeypatch):
    """Point the CLI at scratch dirs and a fake Blender; returns (FakeBlender, assets_dir, workspace_dir)."""
    fake = FakeBlender(tmp_path / "fakebin")
    assets, ws = tmp_path / "assets", tmp_path / "ws"
    (assets / "incoming").mkdir(parents=True)
    for key in ("BLENDER_BIN", "ASSETS_DIR", "WORKSPACE_DIR", "OUTPUT_DIR"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("BLENDER_BIN", str(fake.bin))
    monkeypatch.setenv("ASSETS_DIR", str(assets))
    monkeypatch.setenv("WORKSPACE_DIR", str(ws))
    return fake, assets, ws

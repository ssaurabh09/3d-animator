"""C§4.5: the synthetic characters from tests/fixtures/make_test_characters.py grade as documented."""

import json
import re
import struct
import subprocess

import pytest

from orchestrator import exitcodes, main as cli
from orchestrator.blender_runner import check_blender, run_blender
from orchestrator.exitcodes import StageError
from orchestrator.settings import REPO_ROOT, load_settings

pytestmark = pytest.mark.blender

FIXTURE = REPO_ROOT / "tests" / "fixtures" / "make_test_characters.py"
REQUIRED = {"synth_a_arkit": "A", "synth_b_vrm": "B", "synth_c_static": "C", "synth_nc": "FAIL", "synth_mixamo": "A"}


def documented() -> dict:
    """'<case> ... -> expect <tier>' lines of the fixture's docstring (includes blend_char / zipped_char)."""
    return dict(re.findall(r"^\s+(\w+)\s.*->\s*expect\s+(\w+)\s*$", FIXTURE.read_text(encoding="utf-8"), re.M))


@pytest.fixture(scope="module")
def fixtures(tmp_path_factory):
    s = load_settings()
    try:
        check_blender(s)
    except StageError as exc:
        pytest.skip(f"pinned Blender not available: {exc}")
    out = tmp_path_factory.mktemp("synth")
    subprocess.run([str(s.blender_bin), "-b", "-Y", "--factory-startup", "--python-exit-code", "3",
                    "-P", str(FIXTURE), "--", "--out", str(out)], check=True, capture_output=True, timeout=600)
    return out


def test_fixture_docstring_covers_c45():
    assert REQUIRED.items() <= documented().items()


def test_fixture_tiers(fixtures, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKSPACE_DIR", str(tmp_path / "ws"))
    cases = documented()
    code = cli.main(["check-character", *[str(fixtures / c) for c in cases]])
    got = {c: json.loads((tmp_path / "ws" / "character_checks" / c / "report.json").read_text())["final_tier"]
           for c in cases}
    assert got == cases
    assert code == (exitcodes.QC_FAIL if "FAIL" in cases.values() else exitcodes.OK)


def _vrm0_with_primitive_names(glb: bytes) -> bytes:
    """UniVRM 0.x layout: morph names only in primitives[].extras.targetNames, plus the VRM extension."""
    jlen = struct.unpack_from("<I", glb, 12)[0]
    gltf = json.loads(glb[20:20 + jlen])
    moved = 0
    for mesh in gltf["meshes"]:
        names = (mesh.get("extras") or {}).pop("targetNames", None)
        for prim in mesh["primitives"] if names else []:
            prim.setdefault("extras", {})["targetNames"] = names
            moved += 1
    assert moved, "the fixture GLB has no mesh-level targetNames to move"
    gltf.setdefault("extensionsUsed", []).append("VRM")
    js = json.dumps(gltf).encode()
    js += b" " * (-len(js) % 4)
    body = struct.pack("<II", len(js), 0x4E4F534A) + js + glb[20 + jlen:]
    return glb[:8] + struct.pack("<I", 12 + len(body)) + body


def test_vrm_keeps_primitive_level_morph_names(fixtures, tmp_path, monkeypatch):
    """The .vrm path (imported as glTF) keeps UniVRM 0.x morph names, so the vowels are found (grade B)."""
    item = tmp_path / "vrm_char"
    item.mkdir()
    (item / "vrm_char.vrm").write_bytes(_vrm0_with_primitive_names((fixtures / "synth_b_vrm" / "synth_b_vrm.glb")
                                                                   .read_bytes()))
    (item / "source.yaml").write_text((fixtures / "synth_b_vrm" / "source.yaml").read_text())
    monkeypatch.setenv("WORKSPACE_DIR", str(tmp_path / "ws"))
    assert cli.main(["check-character", str(item)]) == exitcodes.OK
    work = tmp_path / "ws" / "character_checks" / "vrm_char"
    assert json.loads((work / "report.json").read_text())["final_tier"] == "B"
    assert json.loads((work / "facts.json").read_text())["shape_keys"]["vrm_vowels"]["count"] == 5


def test_previews_show_shader_colours(fixtures, tmp_path, monkeypatch):
    """The body is red only in its shader; a Workbench TEXTURE preview rendered it grey (Rain v4 looked uncoloured)."""
    monkeypatch.setenv("WORKSPACE_DIR", str(tmp_path / "ws"))
    cli.main(["check-character", str(fixtures / "blend_char")])
    png = tmp_path / "ws" / "character_checks" / "blend_char" / "previews" / "full_body.png"
    rgb = subprocess.run([str(load_settings().ffmpeg_bin), "-v", "error", "-i", png.name,
                          "-vf", "crop=1:1:iw/2:ih/2", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         cwd=png.parent, check=True, capture_output=True, timeout=60).stdout
    r, g, b = rgb[:3]
    assert r > 2 * max(g, b, 10), f"body centre pixel {r, g, b} is not red"


def test_inspector_exits_78_on_a_version_mismatch(fixtures, tmp_path):
    """C§2: assert_version() exits 78 (CONFIG), facts.json still records why."""
    report = tmp_path / "facts.json"
    with pytest.raises(StageError) as exc:
        run_blender(load_settings(), "inspect_character.py",
                    ["--model", fixtures / "synth_c_static" / "synth_c_static.obj", "--report", report,
                     "--preview-dir", tmp_path / "previews"], log_dir=tmp_path / "logs", name="inspect",
                    extra_env={"STUDIO_BLENDER_VERSION": "4.2"}, timeout_s=300)
    assert exc.value.code == exitcodes.CONFIG
    assert json.loads(report.read_text())["errors"]

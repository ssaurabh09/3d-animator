"""certify-character face step (spec §7.4 step 4, §7.5): face-map validation, the A/B gate, and the Blender build."""

import json
import shutil
import subprocess

import pytest
import yaml

from orchestrator import certify_character as cc, exitcodes, main as cli
from orchestrator.character_check import face_names
from orchestrator.exitcodes import StageError
from orchestrator.settings import REPO_ROOT, Settings, load_settings

FIXTURE = REPO_ROOT / "tests" / "fixtures" / "make_test_characters.py"
SHEET = {"center": [0, 0, 1.6], "ortho_scale": 0.5}
EXTRAS = {"head_bone": "mixamorig:Head", "head_deform_bone": "mixamorig:Head",
          "eye_bones": ["mixamorig:LeftEye", "mixamorig:RightEye"],
          "hand_bones": {"L": "mixamorig:LeftHand", "R": "mixamorig:RightHand"},
          "gaze_limits_deg": {"yaw": 35, "pitch": 25}, "head_limits_deg": {"yaw": 45, "pitch": 25},
          "head_aim_influence": 0.6}


def face_map(pose, **over) -> dict:
    channels = {c: ({} if c in ("VIS_sil", "EMO_neutral") else pose) for c in face_names.FACE_CHANNELS}
    return {"face_type": "pose_actions", "armature": "rig", "contact_sheet": SHEET, "channels": channels, **over}


def write_map(folder, name, data):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.yaml").write_text(yaml.safe_dump(data))
    return folder / f"{name}.yaml"


# --------------------------------------------------------------------------- face map
@pytest.mark.unit
def test_rain_face_map_is_valid():
    fmap = cc.load_face_map(cc.FACE_MAPS_DIR / "rain_v4.yaml")
    assert list(fmap["channels"]) == face_names.FACE_CHANNELS and len(face_names.FACE_CHANNELS) == 26


@pytest.mark.unit
@pytest.mark.parametrize("mutate,needle", [
    (lambda m: m["channels"].pop("BLINK_L"), "missing ['BLINK_L']"),
    (lambda m: m["channels"].update(VIS_ah={}), "unknown ['VIS_ah']"),
    (lambda m: m["channels"]["VIS_PP"]["b"].update(loc=[0, 1]), "expected 3 numbers"),
    (lambda m: m["channels"]["VIS_PP"]["b"].update(scale=[1, 1, 1]), "only 'loc' and/or 'rot'"),
    (lambda m: m.update(face_type="shape_keys"), "face_type must be 'pose_actions'"),
    (lambda m: m.update(extras={**EXTRAS, "hand_bones": {"L": "h"}}), "hand_bones must be {L: <bone>, R: <bone>}"),
    (lambda m: m.update(extras={**EXTRAS, "gaze_limits_deg": {"yaw": 120, "pitch": 25}}), "between 0 and 90"),
])
def test_bad_face_maps_are_rejected(tmp_path, mutate, needle):
    data = face_map({"b": {"loc": [0, 0.01, 0]}})
    data["channels"] = {k: json.loads(json.dumps(v)) for k, v in data["channels"].items()}
    mutate(data)
    with pytest.raises(StageError) as exc:
        cc.load_face_map(write_map(tmp_path, "m", data))
    assert exc.value.code == exitcodes.INVALID_INPUT and needle in str(exc.value)


@pytest.mark.unit
def test_character_id_must_follow_the_spec_pattern(tmp_path, monkeypatch):
    s = _intake(tmp_path, monkeypatch)
    with pytest.raises(StageError) as exc:
        cc.certify(s, "meera", "rain_v4", "Meera-1", "मीरा")
    assert exc.value.code == exitcodes.USAGE and "meera_dl_v1" in str(exc.value)
    with pytest.raises(StageError) as exc:
        cc.certify(s, "meera", "rain_v4", "meera_dl_v1", "Meera")
    assert exc.value.code == exitcodes.USAGE and "Devanagari" in str(exc.value)


@pytest.mark.unit
def test_licence_record_keeps_comments_and_other_assets(tmp_path):
    f = tmp_path / "licences.yaml"
    f.write_text("# header comment\nrf_hosts:\n  - fab.com  # keep me\n\n# assets comment\nassets:\n"
                 "  old_v1: {licence: CC0}\n")
    cc.record_licence(f, "meera_dl_v1", {"licence": "CC-BY-4.0", "modified": True})
    text = f.read_text()
    assert "# header comment" in text and "# keep me" in text and "# assets comment" in text
    assert yaml.safe_load(text)["assets"] == {"old_v1": {"licence": "CC0"},
                                              "meera_dl_v1": {"licence": "CC-BY-4.0", "modified": True}}
    f.write_text("assets: {}\nlater: 1\n")
    with pytest.raises(StageError):
        cc.record_licence(f, "x_dl_v1", {})


# --------------------------------------------------------------------------- gate
def _intake(tmp_path, monkeypatch, tier="A", sha=None, page="pass"):
    monkeypatch.setenv("ASSETS_DIR", str(tmp_path / "assets"))
    monkeypatch.setenv("WORKSPACE_DIR", str(tmp_path / "ws"))
    s = load_settings()
    item = s.incoming_dir / "meera"
    item.mkdir(parents=True)
    (item / "meera.blend").write_bytes(b"BLENDER-v502")
    rep = s.workspace_dir / "character_checks" / "meera"
    rep.mkdir(parents=True)
    real = cc._sha256(item / "meera.blend")
    (rep / "report.json").write_text(json.dumps({"final_tier": tier, "sha256": {"meera.blend": sha or real},
                                                 "checks": [{"id": "licence_page", "status": page}]}))
    return s


@pytest.mark.unit
@pytest.mark.parametrize("tier,sha,page,needle", [("C", None, "pass", "graded C"),
                                                  ("A", "0" * 64, "pass", "changed since it was checked"),
                                                  ("A", None, "warn", "no licence-page screenshot")])
def test_only_unchanged_a_or_b_characters_are_certified(tmp_path, monkeypatch, tier, sha, page, needle):
    s = _intake(tmp_path, monkeypatch, tier, sha, page)
    with pytest.raises(StageError) as exc:
        cc._checked_blend(s, "meera")
    assert exc.value.code == exitcodes.INVALID_INPUT and needle in str(exc.value)


# --------------------------------------------------------------------------- Blender
NLA_PROBE = """
import bpy, json, sys
arm = bpy.data.objects["rig"]
out = {}
for t in arm.animation_data.nla_tracks:
    s = t.strips[0]
    out[t.name] = {"slot": bool(s.action_slot), "blend": s.blend_type, "animated": s.use_animated_influence,
                   "influence_keys": [list(k.co) for k in s.fcurves[0].keyframe_points] if s.fcurves else []}
for k in ("hand_L", "hand_R", "head_top"):
    o = bpy.data.objects["CHR-synth_dl_v1.socket." + k]
    out["socket_" + k] = [o.parent_bone, list(o.matrix_world.translation)]
# Influence keyed late in the timeline must still drive the pose (strip-local time clamps short strips).
s = arm.animation_data.nla_tracks["FACE-JAW_open"].strips[0]
for f, v in ((1, 0.0), (500, 1.0)):
    s.influence = v
    s.keyframe_insert("influence", frame=f)
bpy.context.scene.frame_set(500)
ev = arm.evaluated_get(bpy.context.evaluated_depsgraph_get())
out["late_head_y"] = ev.pose.bones["mixamorig:Head"].location.y
coll = bpy.data.collections["CHR-synth_dl_v1"]
out["normalized"] = {"root": "CHR-synth_dl_v1" in [c.name for c in bpy.context.scene.collection.children],
                     "loose": [o.name for o in bpy.context.scene.collection.objects],
                     "has_rig_and_sockets": {"rig", "CHR-synth_dl_v1.socket.head_top"} <= {o.name for o in coll.all_objects},
                     "character_id": arm.get("character_id"), "tex": list(bpy.data.images["skin_tex"].size)}
json.dump(out, open(sys.argv[-1], "w"))
"""


@pytest.fixture(scope="module")
def synth_blend(tmp_path_factory):
    s = load_settings()
    if not s.blender_bin.is_file():
        pytest.skip("pinned Blender not available")
    out = tmp_path_factory.mktemp("synth_cert")
    subprocess.run([str(s.blender_bin), "-b", "-Y", "--factory-startup", "--python-exit-code", "3", "-P",
                    str(FIXTURE), "--", "--out", str(out)], check=True, capture_output=True, timeout=600)
    return out / "blend_char"


def _certify_synth(tmp_path, monkeypatch, synth_blend, fmap):
    monkeypatch.setenv("ASSETS_DIR", str(tmp_path / "assets"))
    monkeypatch.setenv("WORKSPACE_DIR", str(tmp_path / "ws"))
    monkeypatch.setattr(cc, "FACE_MAPS_DIR", tmp_path / "maps")
    monkeypatch.setattr(cc, "REGISTRY_DIR", tmp_path / "registry")
    monkeypatch.setattr(cc, "LICENCES_FILE", tmp_path / "licences.yaml")
    shutil.copyfile(REPO_ROOT / "config" / "licences.yaml", tmp_path / "licences.yaml")
    section = Settings.section
    monkeypatch.setattr(Settings, "section", lambda self, key: {**section(self, key), "max_texture_px": 32}
                        if key == "certify" else section(self, key))
    write_map(tmp_path / "maps", "synth", fmap)
    item = load_settings().incoming_dir / "synth"
    shutil.copytree(synth_blend, item)
    (item / "licence_page.png").write_bytes(b"png")
    assert cli.main(["check-character", str(item)]) == exitcodes.OK
    return cli.main(["certify-character", "synth", "--face-map", "synth", "--id", "synth_dl_v1", "--name-hi", "सिंथ"])


@pytest.mark.blender
def test_face_channels_are_built_as_combine_nla_tracks(tmp_path, monkeypatch, synth_blend):
    assert _certify_synth(tmp_path, monkeypatch, synth_blend,
                          face_map({"mixamorig:Head": {"loc": [0, 0.01, 0]}}, extras=EXTRAS)) == exitcodes.OK
    work = tmp_path / "ws" / "certify" / "synth"
    report = json.loads((work / "face_report.json").read_text())
    assert all(report["channels"][c]["moved_mm"] >= 5 for c in face_names.FACE_CHANNELS
               if c not in ("VIS_sil", "EMO_neutral"))
    assert report["rest_moved_mm"] == 0 and (work / "contact_sheet.png").is_file()
    ex = report["extras"]  # §7.5 gaze/head contract, checked by certify itself; recorded here
    assert ex["checks"]["gaze_error_deg"] <= 5 and 0 < ex["checks"]["head_yaw_far_deg"] <= 46
    assert 0 < ex["checks"]["eye_yaw_rel_head_far_deg"] <= 36
    assert ex["heights_m"] == {"eye": pytest.approx(1.66, abs=0.01), "head_top": pytest.approx(1.8, abs=0.01)}
    probe = tmp_path / "nla.json"
    subprocess.run([str(load_settings().blender_bin), "-b", "-Y", "--factory-startup", str(work / "synth_certified.blend"),
                    "--python-expr", NLA_PROBE, "--", str(probe)], check=True, capture_output=True, timeout=300)
    tracks = json.loads(probe.read_text())
    assert tracks.pop("late_head_y") == pytest.approx(0.01, abs=1e-4)
    assert tracks.pop("normalized") == {"root": True, "loose": [], "has_rig_and_sockets": True,
                                        "character_id": "synth_dl_v1", "tex": [32, 32]}
    reg = yaml.safe_load((tmp_path / "registry" / "synth_dl_v1.yaml").read_text())
    assert reg["display_name_hi"] == "सिंथ" and reg["tier"] == "A" and reg["collection"] == "CHR-synth_dl_v1"
    assert (tmp_path / reg["blend"]).is_file() and reg["blend_sha256"] == cc._sha256(tmp_path / reg["blend"])
    assert yaml.safe_load((tmp_path / "licences.yaml").read_text())["assets"]["synth_dl_v1"]["licence"] == "CC0"
    bone, pos = tracks.pop("socket_hand_L")
    assert bone == "mixamorig:LeftHand" and pos == pytest.approx([0.70, 0, 1.38], abs=1e-3)
    assert tracks.pop("socket_hand_R")[0] == "mixamorig:RightHand"
    bone, pos = tracks.pop("socket_head_top")
    assert bone == "mixamorig:Head" and pos == pytest.approx([0, 0, 1.8], abs=1e-3)
    assert sorted(tracks) == sorted(f"FACE-{c}" for c in face_names.FACE_CHANNELS)
    assert all(t["slot"] and t["blend"] == "COMBINE" and t["animated"] and t["influence_keys"] == [[1.0, 0.0]]
               for t in tracks.values())


@pytest.mark.blender
def test_rotation_on_a_quaternion_bone_is_a_clear_error(tmp_path, monkeypatch, synth_blend, capsys):
    code = _certify_synth(tmp_path, monkeypatch, synth_blend, face_map({"mixamorig:Head": {"rot": [10, 0, 0]}}))
    assert code == exitcodes.INVALID_INPUT and "rot needs an Euler bone" in capsys.readouterr().err


LIFT_MESHES = """
import bpy
from mathutils import Matrix
for o in bpy.data.objects:
    if o.type == "MESH":
        o.data.transform(Matrix.Translation((0, 0, 0.1)))
bpy.ops.wm.save_mainfile()
"""


@pytest.mark.blender
def test_feet_above_the_origin_fail_normalize(tmp_path, monkeypatch, synth_blend, capsys):
    lifted = tmp_path / "lifted"
    shutil.copytree(synth_blend, lifted)
    subprocess.run([str(load_settings().blender_bin), "-b", "-Y", "--factory-startup", str(lifted / "blend_char.blend"),
                    "--python-expr", LIFT_MESHES], check=True, capture_output=True, timeout=300)
    code = _certify_synth(tmp_path, monkeypatch, lifted, face_map({"mixamorig:Head": {"loc": [0, 0.01, 0]}}))
    assert code == exitcodes.INVALID_INPUT and "feet at z=0.100 m" in capsys.readouterr().err


ADD_UDIM = """
import bpy, os, sys
folder = os.path.join(os.path.dirname(bpy.data.filepath), "textures")
os.makedirs(folder, exist_ok=True)
for n in (1001, 1002):
    tile = bpy.data.images.new(f"t{n}", 64, 64)
    tile.filepath_raw, tile.file_format = os.path.join(folder, f"udim_tex.{n}.png"), "PNG"
    tile.save()
im = bpy.data.images.load(os.path.join(folder, "udim_tex.1001.png"))
im.name, im.source = "udim_tex", "TILED"
im.filepath = "//textures/udim_tex.<UDIM>.png"
im.tiles.new(tile_number=1002)
mat = bpy.data.materials.new("udim_mat")
mat.use_nodes = True
mat.node_tree.nodes.new("ShaderNodeTexImage").image = im
next(o for o in bpy.data.objects if o.type == "MESH").data.materials.append(mat)
bpy.ops.wm.save_mainfile()
if sys.argv[-1] == "drop":
    os.remove(os.path.join(folder, "udim_tex.1002.png"))
"""
UDIM_PROBE = """
import bpy, json, sys
im = bpy.data.images["udim_tex"]
json.dump({"packed": len(im.packed_files), "tiles": [t.number for t in im.tiles], "size": list(im.size)},
          open(sys.argv[-1], "w"))
"""


@pytest.mark.blender
@pytest.mark.parametrize("drop", [False, True])
def test_udim_textures_are_found_downscaled_and_packed(tmp_path, monkeypatch, synth_blend, capsys, drop):
    udim = tmp_path / "udim"
    shutil.copytree(synth_blend, udim)
    run = [str(load_settings().blender_bin), "-b", "-Y", "--factory-startup"]
    subprocess.run([*run, str(udim / "blend_char.blend"), "--python-expr", ADD_UDIM, "--", "drop" if drop else "keep"],
                   check=True, capture_output=True, timeout=300)
    code = _certify_synth(tmp_path, monkeypatch, udim, face_map({"mixamorig:Head": {"loc": [0, 0.01, 0]}}))
    if drop:  # Snow's UDIM skin was reported missing because the literal <UDIM> path was tested as one file
        assert code == exitcodes.INVALID_INPUT and "missing tiles ['udim_tex.1002.png']" in capsys.readouterr().err
        return
    assert code == exitcodes.OK
    out = tmp_path / "udim.json"
    subprocess.run([*run, str(tmp_path / "ws" / "certify" / "synth" / "synth_certified.blend"), "--python-expr",
                    UDIM_PROBE, "--", str(out)], check=True, capture_output=True, timeout=300)
    assert json.loads(out.read_text()) == {"packed": 2, "tiles": [1001, 1002], "size": [32, 32]}


@pytest.mark.unit
@pytest.mark.parametrize("over,needle", [({"gaze_error_deg": 5.5}, "gaze misses the target by 5.5 deg"),
                                         ({"eye_rest_splay_deg": 9.0}, "eyes splay 9.0 deg"), ({}, None)])
def test_gaze_contract_allows_a_small_stylised_splay_only(over, needle):
    checks = {"gaze_error_deg": 1.0, "eye_rest_splay_deg": 5.0, "head_yaw_inside_deg": 10, "head_yaw_far_deg": 45,
              "eye_yaw_rel_head_far_deg": 35, **over}
    cfg = {"gaze_max_error_deg": 5.0, "limit_tolerance_deg": 1.0, "max_eye_splay_deg": 8.0}
    if needle is None:
        cc._check_contract(checks, EXTRAS, cfg, "ellie")
        return
    with pytest.raises(StageError) as exc:
        cc._check_contract(checks, EXTRAS, cfg, "ellie")
    assert needle in str(exc.value)


ADD_PONYTAIL = """
import bpy, bmesh
rig = bpy.data.objects["rig"]
me = bpy.data.meshes.new("ponytail")
bm = bmesh.new()
bmesh.ops.create_cube(bm, size=0.1)
for v in bm.verts:
    v.co.z += 2.4
bm.to_mesh(me)
ob = bpy.data.objects.new("GEO-ponytail", me)
next(o for o in bpy.data.objects if o.type == "MESH" and o is not ob).users_collection[0].objects.link(ob)
ob.vertex_groups.new(name="mixamorig:Neck").add(list(range(len(me.vertices))), 1.0, "REPLACE")
ob.modifiers.new("Armature", "ARMATURE").object = rig
ob.parent = rig
bpy.ops.wm.save_mainfile()
"""


@pytest.mark.blender
def test_head_top_ignores_hair_rigged_to_other_bones(tmp_path, monkeypatch, synth_blend):
    tall = tmp_path / "tall"
    shutil.copytree(synth_blend, tall)
    subprocess.run([str(load_settings().blender_bin), "-b", "-Y", "--factory-startup", str(tall / "blend_char.blend"),
                    "--python-expr", ADD_PONYTAIL], check=True, capture_output=True, timeout=300)
    fmap = face_map({"mixamorig:Head": {"loc": [0, 0.01, 0]}}, extras=EXTRAS)
    assert _certify_synth(tmp_path, monkeypatch, tall, fmap) == exitcodes.OK
    report = json.loads((tmp_path / "ws" / "certify" / "synth" / "face_report.json").read_text())
    # Ellie's ponytail put her head top at 1.68 m instead of 1.32 m.
    assert report["extras"]["heights_m"]["head_top"] == pytest.approx(1.8, abs=0.01)

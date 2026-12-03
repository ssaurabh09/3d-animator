"""Body clip library (spec §7.6): clip naming, untrusted-download checks, catalog, and the Blender retarget path."""

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

from orchestrator import animation, exitcodes
from orchestrator.blender_runner import run_blender
from orchestrator.exitcodes import StageError
from orchestrator.settings import REPO_ROOT, load_settings

CLIP_FIXTURE = REPO_ROOT / "tests" / "fixtures" / "make_mixamo_clip.py"
CHAR_FIXTURE = REPO_ROOT / "tests" / "fixtures" / "make_test_characters.py"


@pytest.mark.unit
@pytest.mark.parametrize("stem,want", [("talk_a", ("talk", 1)), ("talk_c", ("talk", 3)), ("idle_happy", ("idle_happy", 1)),
                                       ("nod_yes", ("nod_yes", 1)), ("walk", ("walk", 1))])
def test_clip_file_names_give_action_and_variant(stem, want):
    assert animation.parse_clip_name(stem) == want


@pytest.mark.unit
def test_bad_downloads_are_rejected(tmp_path):
    (tmp_path / "idle.fbx").write_bytes(b"Kaydara FBX Binary  \x00" + b"\x00" * 100)
    assert [c["action_id"] for c in animation.collect_clips(tmp_path)] == ["idle"]
    (tmp_path / "wave.fbx").write_text("; FBX 7.4.0 ASCII")                     # ASCII export, not binary
    (tmp_path / "laugh.fbx").symlink_to(tmp_path / "idle.fbx")                # symlinks are refused
    with pytest.raises(StageError) as exc:
        animation.collect_clips(tmp_path)
    assert exc.value.code == exitcodes.INVALID_INPUT and "wave.fbx" in str(exc.value) and "laugh.fbx" in str(exc.value)


@pytest.mark.unit
def test_catalog_replaces_only_this_rigs_clips(tmp_path):
    cat = tmp_path / "actions.yaml"
    cat.write_text(yaml.safe_dump({"actions": [{"action_id": "idle", "variant": 1, "rig": "mixamo"},
                                               {"action_id": "old", "variant": 1, "rig": "cloudrig_rain"}]}))
    clip = {"action_id": "idle", "variant": 1, "action": "BODY-idle__v1", "frames": 48, "duration_s": 1.958,
            "loopable": True, "file": "idle.fbx", "max_error_deg": 0.0}
    animation.update_catalog(cat, "cloudrig_rain", tmp_path / "lib.blend", "abc", [clip])
    got = {(a["rig"], a["action_id"]) for a in yaml.safe_load(cat.read_text())["actions"]}
    assert got == {("mixamo", "idle"), ("cloudrig_rain", "idle")}


def _pack(tmp_path, monkeypatch, member="Pack/lib.glb"):
    import zipfile
    monkeypatch.setenv("ASSETS_DIR", str(tmp_path / "assets"))
    raw = tmp_path / "assets" / "raw" / "quat"
    raw.mkdir(parents=True)
    with zipfile.ZipFile(raw / "pack.zip", "w") as zf:
        zf.writestr("Pack/lib.glb", b"glTF-bytes")
    srcs, maps = tmp_path / "sources", tmp_path / "maps"
    srcs.mkdir()
    maps.mkdir()
    (maps / "quat__rigx.json").write_text("{}")
    (srcs / "quat.yaml").write_text(yaml.safe_dump({
        "source": "quat", "licence": "CC0", "files": {"a": {"zip": "pack.zip", "member": member}},
        "clips": [["a", "Idle_Loop", "idle", 2, "stand"], ["a", "Sit", "sit_idle", 1, "sit"]]}))
    monkeypatch.setattr(animation, "CLIP_SOURCES_DIR", srcs)
    monkeypatch.setattr(animation, "MAPS_DIR", maps)
    return load_settings()


@pytest.mark.unit
def test_pack_clips_extract_only_listed_members(tmp_path, monkeypatch):
    clips = animation.collect_pack_clips(_pack(tmp_path, monkeypatch), "rigx", tmp_path / "work", 10)
    assert [(c["action_id"], c["variant"], c["source_action"], c["posture"]) for c in clips] == [
        ("idle", 2, "Idle_Loop", "stand"), ("sit_idle", 1, "Sit", "sit")]
    assert Path(clips[0]["fbx"]).read_bytes() == b"glTF-bytes" and clips[0]["map"].endswith("quat__rigx.json")
    assert animation.collect_pack_clips(load_settings(), "other_rig", tmp_path / "w2", 10) == []  # no map: skipped


@pytest.mark.unit
def test_pack_member_path_cannot_escape(tmp_path, monkeypatch):
    s = _pack(tmp_path, monkeypatch, member="../../etc/evil.glb")
    with pytest.raises(StageError) as exc:
        animation.collect_pack_clips(s, "rigx", tmp_path / "work", 10)
    assert exc.value.code == exitcodes.CONFIG


# --------------------------------------------------------------------------- Blender
MEASURE = """
import bpy, json, math, sys
lib, out, name = sys.argv[-3], sys.argv[-2], (sys.argv[-1] if sys.argv[-1].startswith("BODY-") else "BODY-wave__v1")
if not sys.argv[-1].startswith("BODY-"):
    lib, out = sys.argv[-2], sys.argv[-1]
with bpy.data.libraries.load(lib) as (src, dst):
    dst.actions = list(src.actions)
arm = bpy.data.objects["rig"]
for pb in arm.pose.bones:  # like the build stage: clips play on a clean pose (certification clears stored poses)
    pb.rotation_quaternion, pb.rotation_euler, pb.location = (1, 0, 0, 0), (0, 0, 0), (0, 0, 0)
act = bpy.data.actions[name]
ad = arm.animation_data_create()
ad.action, ad.action_slot = act, act.slots[0]
def arm_angle(f):
    bpy.context.scene.frame_set(f)
    pb = arm.pose.bones["mixamorig:LeftArm"]
    d = (arm.matrix_world @ pb.matrix).to_quaternion() @ (arm.matrix_world @ arm.data.bones[pb.name].matrix_local).to_quaternion().inverted()
    return math.degrees(min(d.angle, 2 * math.pi - d.angle))
json.dump({"first": arm_angle(1), "last": arm_angle(25), "frames": list(act.frame_range)}, open(out, "w"))
"""
STORED_POSE = """
import bpy, math
rig = bpy.data.objects["rig"]
rig.pose.bones["mixamorig:Spine1"].rotation_mode = "XYZ"
rig.pose.bones["mixamorig:Spine1"].rotation_euler = (0, math.radians(40), 0)
# A constraint the matrix setter ignores (CloudRig parents toes and hinges this way): the bake must still land on target.
c = rig.pose.bones["mixamorig:LeftHand"].constraints.new("ARMATURE")
t = c.targets.new()
t.target, t.subtarget, t.weight = rig, "mixamorig:LeftForeArm", 1.0
bpy.ops.wm.save_mainfile()
"""


@pytest.mark.blender
def test_mixamo_clip_retargets_faithfully_despite_a_stored_pose(tmp_path):
    s = load_settings()
    if not s.blender_bin.is_file():
        pytest.skip("pinned Blender not available")
    run = [str(s.blender_bin), "-b", "-Y", "--factory-startup", "--python-exit-code", "3"]
    subprocess.run([*run, "-P", str(CLIP_FIXTURE), "--", "--out", str(tmp_path)], check=True, capture_output=True,
                   timeout=300)
    subprocess.run([*run, "-P", str(CHAR_FIXTURE), "--", "--out", str(tmp_path)], check=True, capture_output=True,
                   timeout=600)
    blend = tmp_path / "blend_char" / "blend_char.blend"
    # A hidden stored pose on an unmapped parent (Rain shipped one on its left FK limbs) must not leak into the bake,
    # and a constraint-driven control (an ARMATURE constraint on the hand, like CloudRig's toes) must still converge.
    subprocess.run([*run, str(blend), "--python-expr", STORED_POSE], check=True, capture_output=True, timeout=300)
    names = ["Hips", "Spine", "Spine1", "Neck", "Head", "LeftArm", "LeftForeArm", "LeftHand", "LeftUpLeg", "LeftLeg"]
    rmap = {"schema": "retarget_map.1", "source": "mixamo", "target_rig": "synth", "target_armature": "rig",
            "source_prefix": "mixamorig:", "root": {"source": "Hips", "target": "mixamorig:Hips"},
            "bones": {n: f"mixamorig:{n}" for n in names[1:] if n != "Spine1"}, "properties": {}}
    (tmp_path / "map.json").write_text(json.dumps(rmap))
    (tmp_path / "clips.json").write_text(json.dumps([{"action_id": "wave", "variant": 1,
                                                       "fbx": str(tmp_path / "wave_test.fbx")}]))
    lib, report = tmp_path / "lib.blend", tmp_path / "report.json"
    run_blender(s, "retarget.py", ["--map", tmp_path / "map.json", "--clips", tmp_path / "clips.json",
                                   "--out-library", lib, "--report", report], log_dir=tmp_path / "logs", name="rt",
                blend_file=blend, timeout_s=600)
    [clip] = json.loads(report.read_text())["clips"]
    assert clip["error"] is None and clip["frames"] == 25 and clip["source_fps"] == 30  # 31 frames @30 -> 25 @24
    assert clip["max_error_deg"] <= 1.0 and clip["loopable"] is False and os.path.isfile(lib)
    out = tmp_path / "measure.json"
    subprocess.run([*run, str(blend), "--python-expr", MEASURE, "--", str(lib), str(out)], check=True,
                   capture_output=True, timeout=300)
    m = json.loads(out.read_text())
    assert m["first"] == pytest.approx(0, abs=1.0) and m["last"] == pytest.approx(60, abs=1.5)


@pytest.mark.blender
def test_named_actions_are_picked_out_of_a_multi_action_gltf(tmp_path):
    s = load_settings()
    if not s.blender_bin.is_file():
        pytest.skip("pinned Blender not available")
    run = [str(s.blender_bin), "-b", "-Y", "--factory-startup", "--python-exit-code", "3"]
    subprocess.run([*run, "-P", str(CLIP_FIXTURE), "--", "--out", str(tmp_path)], check=True, capture_output=True,
                   timeout=300)
    subprocess.run([*run, "-P", str(CHAR_FIXTURE), "--", "--out", str(tmp_path)], check=True, capture_output=True,
                   timeout=600)
    blend = tmp_path / "blend_char" / "blend_char.blend"
    names = ["Hips", "Spine", "Neck", "Head", "LeftArm", "LeftForeArm", "LeftHand"]
    rmap = {"schema": "retarget_map.1", "source": "test", "target_rig": "synth", "target_armature": "rig",
            "source_prefix": "mixamorig:", "root": {"source": "Hips", "target": "mixamorig:Hips"},
            "bones": {n: f"mixamorig:{n}" for n in names[1:]}, "properties": {}}
    (tmp_path / "map.json").write_text(json.dumps(rmap))
    glb = str(tmp_path / "multi_test.glb")
    clips = [{"action_id": "wave", "variant": 1, "fbx": glb, "source_action": "Wave", "map": str(tmp_path / "map.json")},
             {"action_id": "still", "variant": 1, "fbx": glb, "source_action": "Still"}]
    (tmp_path / "clips.json").write_text(json.dumps(clips))
    lib, report = tmp_path / "lib.blend", tmp_path / "report.json"
    run_blender(s, "retarget.py", ["--map", tmp_path / "map.json", "--clips", tmp_path / "clips.json",
                                   "--out-library", lib, "--report", report], log_dir=tmp_path / "logs", name="rt",
                blend_file=blend, timeout_s=600)
    got = {c["action_id"]: c for c in json.loads(report.read_text())["clips"]}
    assert all(c["error"] is None and c["max_error_deg"] <= 1.0 for c in got.values()), got
    assert not [b for b in got["wave"]["missing_bones"] if not b.endswith(("ToeBase", "Shoulder", "Spine1", "Spine2"))]
    angles = {}
    for name in ("BODY-wave__v1", "BODY-still__v1"):
        out = tmp_path / f"{name}.json"
        subprocess.run([*run, str(blend), "--python-expr", MEASURE, "--", str(lib), str(out), name], check=True,
                       capture_output=True, timeout=300)
        angles[name] = json.loads(out.read_text())["last"]
    assert angles["BODY-wave__v1"] == pytest.approx(60, abs=1.5) and angles["BODY-still__v1"] == pytest.approx(0, abs=1.0)


BVH_JOINTS = [  # name, parent, offset (cm, Y up); rest: arms hang down, facing +Z, pelvis at the origin
    ("l_hip", "pelvis", (10, -5, 0)), ("l_knee", "l_hip", (0, -40, 0)), ("l_ankle", "l_knee", (0, -42, 0)),
    ("r_hip", "pelvis", (-10, -5, 0)), ("r_knee", "r_hip", (0, -40, 0)), ("r_ankle", "r_knee", (0, -42, 0)),
    ("spine1", "pelvis", (0, 10, 0)), ("neck", "spine1", (0, 40, 0)), ("head", "neck", (0, 10, 0)),
    ("l_collar", "spine1", (5, 35, 0)), ("l_shoulder", "l_collar", (12, 0, 0)), ("l_elbow", "l_shoulder", (0, -28, 0)),
    ("l_wrist", "l_elbow", (0, -26, 0))]
BVH_ENDS = {"l_ankle": (0, 0, 12), "r_ankle": (0, 0, 12), "head": (0, 15, 0), "l_wrist": (0, -8, 0)}


def bvh_hierarchy() -> tuple[str, list[str]]:
    order, lines = [], ["HIERARCHY", "ROOT pelvis", "{", "OFFSET 0 0 0",
                        "CHANNELS 6 Xposition Yposition Zposition Zrotation Yrotation Xrotation"]

    def emit(parent):
        for name, par, off in BVH_JOINTS:
            if par != parent:
                continue
            order.append(name)
            lines.extend([f"JOINT {name}", "{", "OFFSET %g %g %g" % off, "CHANNELS 3 Zrotation Yrotation Xrotation"])
            emit(name)
            if name in BVH_ENDS:
                lines.extend(["End Site", "{", "OFFSET %g %g %g" % BVH_ENDS[name], "}"])
            lines.append("}")
    emit("pelvis")
    lines.append("}")
    return "\n".join(lines), order


@pytest.mark.blender
def test_bvh_with_arms_down_rest_lands_standing_and_aligned(tmp_path):
    # SprongMotion BVH: pelvis at the origin at rest, arms hanging down, facing +Z. The character must stand on the
    # floor (not float by the pelvis height) and an arm raised sideways must match the T-pose rest.
    s = load_settings()
    if not s.blender_bin.is_file():
        pytest.skip("pinned Blender not available")
    hierarchy, order = bvh_hierarchy()
    rows = []
    for f in range(25):
        vals = [0, 95.0, 0, 0, 0, 0] + [0.0] * 3 * len(order)
        vals[6 + 3 * order.index("l_shoulder")] = 90.0 * f / 24  # Zrotation: the arm swings from hanging to sideways
        vals[6 + 3 * order.index("l_ankle")] = 40.0 * f / 24  # Zrotation of the ankle = roll about the foot's axis
        rows.append(" ".join(f"{v:g}" for v in vals))
    (tmp_path / "gen.bvh").write_text(f"{hierarchy}\nMOTION\nFrames: 25\nFrame Time: 0.05\n" + "\n".join(rows) + "\n")
    run = [str(s.blender_bin), "-b", "-Y", "--factory-startup", "--python-exit-code", "3"]
    subprocess.run([*run, "-P", str(CHAR_FIXTURE), "--", "--out", str(tmp_path)], check=True, capture_output=True,
                   timeout=600)
    blend = tmp_path / "blend_char" / "blend_char.blend"
    bones = {"spine1": "Spine", "neck": "Neck", "head": "Head", "l_shoulder": "LeftArm", "l_elbow": "LeftForeArm",
             "l_wrist": "LeftHand", "l_hip": "LeftUpLeg", "l_knee": "LeftLeg", "r_hip": "RightUpLeg", "r_knee": "RightLeg",
             "l_ankle": "LeftFoot"}
    rmap = {"schema": "retarget_map.1", "source": "test", "target_rig": "synth", "target_armature": "rig",
            "source_prefix": "", "root": {"source": "pelvis", "target": "mixamorig:Hips"},
            "bones": {k: f"mixamorig:{v}" for k, v in bones.items()}, "align_rest": True,
            "facing": {"left": "l_hip", "right": "r_hip"}, "properties": {}, "swing_only": ["l_ankle"]}
    (tmp_path / "map.json").write_text(json.dumps(rmap))
    (tmp_path / "clips.json").write_text(json.dumps([{"action_id": "wave", "variant": 1, "fbx": str(tmp_path / "gen.bvh")}]))
    lib, report = tmp_path / "lib.blend", tmp_path / "report.json"
    run_blender(s, "retarget.py", ["--map", tmp_path / "map.json", "--clips", tmp_path / "clips.json",
                                   "--out-library", lib, "--report", report], log_dir=tmp_path / "logs", name="rt",
                blend_file=blend, timeout_s=600)
    clip = json.loads(report.read_text())["clips"][0]
    assert clip["error"] is None and clip["max_error_deg"] <= 1.0, clip
    out = tmp_path / "m.json"
    probe = MEASURE.replace('json.dump({"first"', 'bpy.context.scene.frame_set(12)\nhip = (arm.matrix_world @ '
                            'arm.pose.bones["mixamorig:Hips"].head).z\nrest = (arm.matrix_world @ '
                            'arm.data.bones["mixamorig:Hips"].head_local).z\njson.dump({"hip": hip, "rest": rest, "first"')
    probe = probe.replace("arm_angle(25)", "arm_angle(int(act.frame_range[1])), \"foot\": foot_angle()")
    probe = probe.replace("json.dump(", "def foot_angle():\n    pb = arm.pose.bones['mixamorig:LeftFoot']\n"
                          "    d = (arm.matrix_world @ pb.matrix).to_quaternion() @ (arm.matrix_world @ "
                          "arm.data.bones[pb.name].matrix_local).to_quaternion().inverted()\n"
                          "    return math.degrees(min(d.angle, 2 * math.pi - d.angle))\njson.dump(", 1)
    subprocess.run([*run, str(blend), "--python-expr", probe, "--", str(lib), str(out)], check=True,
                   capture_output=True, timeout=300)
    m = json.loads(out.read_text())
    assert m["hip"] == pytest.approx(m["rest"], abs=0.02)  # standing, not floating ~1 m up
    assert m["first"] == pytest.approx(90, abs=2) and m["last"] == pytest.approx(0, abs=2)
    assert m["foot"] == pytest.approx(0, abs=1)  # the source's ankle roll is unreliable and not copied (twisted feet)


@pytest.mark.unit
def test_sprongmotion_maps_leave_hands_to_the_forearms():
    # SprongMotion's wrist is an end joint with no real orientation; mapping it twisted the palms (ep_0001 review).
    for m in sorted((Path(__file__).resolve().parent.parent / "maps").glob("sprongmotion__*.json")):
        rmap = json.loads(m.read_text())
        assert not [b for b in rmap["bones"] if b.endswith(("_wrist", "_foot"))], m.name
        assert rmap["swing_only"] == ["l_ankle", "r_ankle"] and rmap["smooth_sigma_frames"] > 0
        assert rmap["collision"]["limbs"].keys() == {"arm_L", "arm_R", "leg_L", "leg_R"}
        assert rmap["align_rest"] and rmap["facing"] == {"left": "l_hip", "right": "r_hip"}


ADD_TORSO = """
import bpy
rig = bpy.data.objects["rig"]
bpy.ops.mesh.primitive_cylinder_add(radius=0.22, depth=0.35, location=(0, 0, 1.275), vertices=24)
torso = bpy.context.object
torso.name = "Torso"
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.subdivide(number_cuts=4)
bpy.ops.object.mode_set(mode="OBJECT")
torso.vertex_groups.new(name="mixamorig:Spine1").add(list(range(len(torso.data.vertices))), 1.0, "REPLACE")
torso.modifiers.new("Armature", "ARMATURE").object = rig
bpy.ops.wm.save_mainfile()
"""
ELBOW_PROBE = """
import bpy, json, sys
from mathutils import Vector
lib, out = sys.argv[-2], sys.argv[-1]
with bpy.data.libraries.load(lib) as (src, dst):
    dst.actions = list(src.actions)
arm = bpy.data.objects["rig"]
for pb in arm.pose.bones:
    pb.rotation_quaternion, pb.rotation_euler, pb.location = (1, 0, 0, 0), (0, 0, 0), (0, 0, 0)
act = dst.actions[0]
ad = arm.animation_data_create()
ad.action, ad.action_slot = act, act.slots[0]
bpy.context.scene.frame_set(int(act.frame_range[1]))
mw = arm.matrix_world
a, b = mw @ arm.pose.bones["mixamorig:Spine1"].head, mw @ arm.pose.bones["mixamorig:Spine1"].tail
p = mw @ arm.pose.bones["mixamorig:LeftForeArm"].head
t = max(0.0, min(1.0, (p - a).dot(b - a) / (b - a).length_squared))
json.dump({"elbow_gap": (p - (a + (b - a) * t)).length}, open(out, "w"))
"""


@pytest.mark.blender
def test_arms_are_swung_out_of_the_body_instead_of_passing_through_it(tmp_path):
    # Review of the motion reel: hands and forearms went inside the torso (the source body is narrower than the
    # character's). The bake must push the arm out to the torso surface and still pass the fidelity gate.
    s = load_settings()
    if not s.blender_bin.is_file():
        pytest.skip("pinned Blender not available")
    hierarchy, order = bvh_hierarchy()
    rows = []
    for f in range(13):
        vals = [0, 95.0, 0, 0, 0, 0] + [0.0] * 3 * len(order)
        vals[6 + 3 * order.index("l_shoulder")] = -35.0 * f / 12  # the hanging arm swings in across the belly
        rows.append(" ".join(f"{v:g}" for v in vals))
    (tmp_path / "gen.bvh").write_text(f"{hierarchy}\nMOTION\nFrames: 13\nFrame Time: 0.05\n" + "\n".join(rows) + "\n")
    run = [str(s.blender_bin), "-b", "-Y", "--factory-startup", "--python-exit-code", "3"]
    subprocess.run([*run, "-P", str(CHAR_FIXTURE), "--", "--out", str(tmp_path)], check=True, capture_output=True,
                   timeout=600)
    blend = tmp_path / "blend_char" / "blend_char.blend"
    subprocess.run([*run, str(blend), "--python-expr", ADD_TORSO], check=True, capture_output=True, timeout=300)
    bones = {"spine1": "Spine1", "l_shoulder": "LeftArm", "l_elbow": "LeftForeArm", "l_hip": "LeftUpLeg",
             "r_hip": "RightUpLeg"}
    rmap = {"schema": "retarget_map.1", "source": "test", "target_rig": "synth", "target_armature": "rig",
            "source_prefix": "", "root": {"source": "pelvis", "target": "mixamorig:Hips"},
            "bones": {k: f"mixamorig:{v}" for k, v in bones.items()}, "align_rest": True,
            "facing": {"left": "l_hip", "right": "r_hip"}, "properties": {},
            "collision": {"margin_m": 0.01,
                          "limbs": {"arm_L": {"chain": ["mixamorig:LeftArm", "mixamorig:LeftForeArm", "mixamorig:LeftHand"],
                                              "points": ["mixamorig:LeftForeArm", "mixamorig:LeftHand"],
                                              "avoid": ["mixamorig:Spine1"]}}}}
    (tmp_path / "map.json").write_text(json.dumps(rmap))
    (tmp_path / "clips.json").write_text(json.dumps([{"action_id": "cross", "variant": 1, "fbx": str(tmp_path / "gen.bvh")}]))
    lib, report = tmp_path / "lib.blend", tmp_path / "report.json"
    run_blender(s, "retarget.py", ["--map", tmp_path / "map.json", "--clips", tmp_path / "clips.json",
                                   "--out-library", lib, "--report", report], log_dir=tmp_path / "logs", name="rt",
                blend_file=blend, timeout_s=600)
    clip = json.loads(report.read_text())["clips"][0]
    assert clip["error"] is None and clip["max_error_deg"] <= 1.0 and clip["collision_frames"] > 0, clip
    out = tmp_path / "gap.json"
    subprocess.run([*run, str(blend), "--python-expr", ELBOW_PROBE, "--", str(lib), str(out)], check=True,
                   capture_output=True, timeout=300)
    assert json.loads(out.read_text())["elbow_gap"] >= 0.22  # at least the torso's radius from the spine axis


SPINE_PROBE = """
import bpy, json, math, sys
lib, out = sys.argv[-2], sys.argv[-1]
with bpy.data.libraries.load(lib) as (src, dst):
    dst.actions = list(src.actions)
arm = bpy.data.objects["rig"]
act = dst.actions[0]
ad = arm.animation_data_create()
ad.action, ad.action_slot = act, act.slots[0]
qs = []
for f in range(3, int(act.frame_range[1]) - 2):
    bpy.context.scene.frame_set(f)
    qs.append((arm.matrix_world @ arm.pose.bones["mixamorig:Spine"].matrix).to_quaternion())
steps = [math.degrees(a.rotation_difference(b).angle) for a, b in zip(qs, qs[1:])]
json.dump({"max_step": max(min(x, 360 - x) for x in steps)}, open(out, "w"))
"""


@pytest.mark.blender
def test_generated_jitter_is_smoothed_before_transfer(tmp_path):
    # Review: every generated take "vibrated". A spine that flips ±4° every frame must come out nearly still.
    s = load_settings()
    if not s.blender_bin.is_file():
        pytest.skip("pinned Blender not available")
    hierarchy, order = bvh_hierarchy()
    rows = []
    for f in range(40):
        vals = [0, 95.0, 0, 0, 0, 0] + [0.0] * 3 * len(order)
        vals[6 + 3 * order.index("spine1") + 2] = 4.0 if f % 2 else -4.0  # Xrotation: a forward/back flutter
        rows.append(" ".join(f"{v:g}" for v in vals))
    (tmp_path / "gen.bvh").write_text(f"{hierarchy}\nMOTION\nFrames: 40\nFrame Time: 0.05\n" + "\n".join(rows) + "\n")
    run = [str(s.blender_bin), "-b", "-Y", "--factory-startup", "--python-exit-code", "3"]
    subprocess.run([*run, "-P", str(CHAR_FIXTURE), "--", "--out", str(tmp_path)], check=True, capture_output=True,
                   timeout=600)
    blend = tmp_path / "blend_char" / "blend_char.blend"
    rmap = {"schema": "retarget_map.1", "source": "test", "target_rig": "synth", "target_armature": "rig",
            "source_prefix": "", "root": {"source": "pelvis", "target": "mixamorig:Hips"},
            "bones": {"spine1": "mixamorig:Spine", "l_hip": "mixamorig:LeftUpLeg", "r_hip": "mixamorig:RightUpLeg"},
            "align_rest": True, "facing": {"left": "l_hip", "right": "r_hip"}, "properties": {},
            "smooth_sigma_frames": 1.5}
    (tmp_path / "map.json").write_text(json.dumps(rmap))
    (tmp_path / "clips.json").write_text(json.dumps([{"action_id": "j", "variant": 1, "fbx": str(tmp_path / "gen.bvh")}]))
    lib, report = tmp_path / "lib.blend", tmp_path / "report.json"
    run_blender(s, "retarget.py", ["--map", tmp_path / "map.json", "--clips", tmp_path / "clips.json",
                                   "--out-library", lib, "--report", report], log_dir=tmp_path / "logs", name="rt",
                blend_file=blend, timeout_s=600)
    clip = json.loads(report.read_text())["clips"][0]
    assert clip["error"] is None and clip["max_error_deg"] <= 1.0, clip
    out = tmp_path / "spine.json"
    subprocess.run([*run, str(blend), "--python-expr", SPINE_PROBE, "--", str(lib), str(out)], check=True,
                   capture_output=True, timeout=300)
    assert json.loads(out.read_text())["max_step"] < 1.5  # unsmoothed: ~8° jumps between frames


HIP_PROBE = """
import bpy, json, sys
lib, out = sys.argv[-2], sys.argv[-1]
with bpy.data.libraries.load(lib) as (src, dst):
    dst.actions = list(src.actions)
arm = bpy.data.objects["rig"]
act = dst.actions[0]
ad = arm.animation_data_create()
ad.action, ad.action_slot = act, act.slots[0]
z = {}
for f in (1, int(act.frame_range[1])):
    bpy.context.scene.frame_set(f)
    z[f] = (arm.matrix_world @ arm.pose.bones["mixamorig:Hips"].head).z
json.dump({"first": z[1], "last": z[int(act.frame_range[1])]}, open(out, "w"))
"""


@pytest.mark.blender
def test_a_generated_sit_lands_on_the_seat_height(tmp_path):
    # "Sit on anything": the model sits on an invisible seat of its own height; the bake must put the pelvis on the
    # real surface (seat height + clearance) and leave the standing frames alone.
    s = load_settings()
    if not s.blender_bin.is_file():
        pytest.skip("pinned Blender not available")
    hierarchy, order = bvh_hierarchy()
    rows = []
    for f in range(30):
        drop = min(1.0, max(0.0, (f - 8) / 12))  # stands, sits down over 12 frames, stays seated
        vals = [0, 95.0 - 45.0 * drop, 0, 0, 0, 0] + [0.0] * 3 * len(order)
        rows.append(" ".join(f"{v:g}" for v in vals))
    (tmp_path / "gen.bvh").write_text(f"{hierarchy}\nMOTION\nFrames: 30\nFrame Time: 0.05\n" + "\n".join(rows) + "\n")
    run = [str(s.blender_bin), "-b", "-Y", "--factory-startup", "--python-exit-code", "3"]
    subprocess.run([*run, "-P", str(CHAR_FIXTURE), "--", "--out", str(tmp_path)], check=True, capture_output=True,
                   timeout=600)
    blend = tmp_path / "blend_char" / "blend_char.blend"
    rmap = {"schema": "retarget_map.1", "source": "test", "target_rig": "synth", "target_armature": "rig",
            "source_prefix": "", "root": {"source": "pelvis", "target": "mixamorig:Hips"},
            "bones": {"spine1": "mixamorig:Spine", "l_hip": "mixamorig:LeftUpLeg", "r_hip": "mixamorig:RightUpLeg"},
            "align_rest": True, "facing": {"left": "l_hip", "right": "r_hip"}, "properties": {}}
    (tmp_path / "map.json").write_text(json.dumps(rmap))
    (tmp_path / "clips.json").write_text(json.dumps([{"action_id": "sit", "variant": 1, "fbx": str(tmp_path / "gen.bvh"),
                                                      "seat": {"height": 0.30, "clearance": 0.12}}]))
    lib, report = tmp_path / "lib.blend", tmp_path / "report.json"
    run_blender(s, "retarget.py", ["--map", tmp_path / "map.json", "--clips", tmp_path / "clips.json",
                                   "--out-library", lib, "--report", report], log_dir=tmp_path / "logs", name="rt",
                blend_file=blend, timeout_s=600)
    clip = json.loads(report.read_text())["clips"][0]
    assert clip["error"] is None and clip["sit"]["seated"], clip
    out = tmp_path / "hip.json"
    subprocess.run([*run, str(blend), "--python-expr", HIP_PROBE, "--", str(lib), str(out)], check=True,
                   capture_output=True, timeout=300)
    z = json.loads(out.read_text())
    assert z["first"] == pytest.approx(0.95, abs=0.02) and z["last"] == pytest.approx(0.42, abs=0.02)

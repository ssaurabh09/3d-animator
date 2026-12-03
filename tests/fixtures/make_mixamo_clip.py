"""Build a synthetic Mixamo-style clip for retarget tests (run inside Blender).

  blender -b -Y --factory-startup -P tests/fixtures/make_mixamo_clip.py -- --out DIR

Writes DIR/wave_test.fbx: a "Without Skin" armature named like Mixamo (mixamorig:*), centimetre bones under a
0.01-scaled object, odd bone rolls, 31 frames at 30 fps: LeftArm lowers 60 degrees, Head pitches 20 degrees down,
Hips move 5 cm to +X. Also DIR/multi_test.glb: the same rig with two actions, "Wave" (as above) and "Still"
(rest pose). Expected results are in the tests, derived from these numbers.
"""

import argparse
import math
import os
import sys

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "blender_engine"))
from common import clear_scene, script_args  # noqa: E402

CM = 100.0
BONES = [  # name, head (m), tail (m), parent, roll (rad)
    ("Hips", (0, 0, 0.95), (0, 0, 1.05), None, 0.3),
    ("Spine", (0, 0, 1.05), (0, 0, 1.15), "Hips", -0.4),
    ("Spine1", (0, 0, 1.15), (0, 0, 1.25), "Spine", 0.7),
    ("Spine2", (0, 0, 1.25), (0, 0, 1.38), "Spine1", 0.0),
    ("Neck", (0, 0, 1.38), (0, 0, 1.48), "Spine2", 1.1),
    ("Head", (0, 0, 1.48), (0, 0, 1.70), "Neck", -0.9),
]
for side, sx in (("Left", 1), ("Right", -1)):
    BONES += [
        (f"{side}Shoulder", (0.03 * sx, 0, 1.35), (0.13 * sx, 0, 1.35), "Spine2", 0.5 * sx),
        (f"{side}Arm", (0.13 * sx, 0, 1.35), (0.40 * sx, 0, 1.35), f"{side}Shoulder", -1.2 * sx),
        (f"{side}ForeArm", (0.40 * sx, 0, 1.35), (0.64 * sx, 0, 1.35), f"{side}Arm", 0.8),
        (f"{side}Hand", (0.64 * sx, 0, 1.35), (0.74 * sx, 0, 1.35), f"{side}ForeArm", 0.2),
        (f"{side}UpLeg", (0.09 * sx, 0, 0.93), (0.09 * sx, 0, 0.50), "Hips", 0.6),
        (f"{side}Leg", (0.09 * sx, 0, 0.50), (0.09 * sx, 0, 0.08), f"{side}UpLeg", -0.6),
        (f"{side}Foot", (0.09 * sx, 0, 0.08), (0.09 * sx, -0.12, 0.02), f"{side}Leg", 0.0),
        (f"{side}ToeBase", (0.09 * sx, -0.12, 0.02), (0.09 * sx, -0.18, 0.02), f"{side}Foot", 0.0),
    ]


def set_world_rotation(arm, name, rot_world):
    """Pose `name` so its armature-space rotation is rot_world @ rest (object has no rotation)."""
    pb = arm.pose.bones[name]
    rest = arm.data.bones[name].matrix_local
    m = rot_world.to_matrix().to_4x4() @ rest.to_3x3().to_4x4()
    m.translation = pb.matrix.translation
    pb.matrix = m
    bpy.context.view_layer.update()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", required=True)
    args = script_args(p)
    clear_scene()
    scene = bpy.context.scene
    scene.render.fps, scene.frame_start, scene.frame_end = 30, 1, 31
    data = bpy.data.armatures.new("Armature")
    arm = bpy.data.objects.new("Armature", data)
    scene.collection.objects.link(arm)
    arm.scale = (0.01, 0.01, 0.01)  # Mixamo: centimetre bones under a 0.01 object scale
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    for name, head, tail, parent, roll in BONES:
        b = data.edit_bones.new("mixamorig:" + name)
        b.head, b.tail, b.roll = Vector(head) * CM, Vector(tail) * CM, roll
        if parent:
            b.parent = data.edit_bones["mixamorig:" + parent]
    bpy.ops.object.mode_set(mode="POSE")
    from mathutils import Quaternion
    for f in (1, 31):
        scene.frame_set(f)
        k = 0.0 if f == 1 else 1.0
        for pb in arm.pose.bones:
            pb.rotation_mode = "QUATERNION"
        set_world_rotation(arm, "mixamorig:LeftArm", Quaternion((0, 1, 0), math.radians(60) * k))
        set_world_rotation(arm, "mixamorig:Head", Quaternion((1, 0, 0), math.radians(20) * k))
        hips = arm.pose.bones["mixamorig:Hips"]
        hips.location = (0, 0, 0)
        bpy.context.view_layer.update()
        m = hips.matrix.copy()
        m.translation = m.translation + Vector((5.0 * k, 0, 0))  # 5 cm in armature space
        hips.matrix = m
        bpy.context.view_layer.update()
        for pb in arm.pose.bones:
            pb.keyframe_insert("rotation_quaternion", frame=f)
            pb.keyframe_insert("location", frame=f)
    bpy.ops.object.mode_set(mode="OBJECT")
    act = arm.animation_data.action if arm.animation_data else None
    keys = sum(len(fc.keyframe_points) for lay in act.layers for st in lay.strips for cb in st.channelbags
               for fc in cb.fcurves) if act else 0
    print(f"[fixture] action {act.name if act else None} keys {keys}", flush=True)
    os.makedirs(args.out, exist_ok=True)
    scene.frame_set(1)  # the exporter writes the bind pose from the current frame: it must be the T-pose
    bpy.ops.object.select_all(action="DESELECT")
    arm.select_set(True)  # without a selection the exporter silently writes the skeleton but no animation
    bpy.ops.export_scene.fbx(filepath=os.path.join(args.out, "wave_test.fbx"), object_types={"ARMATURE"},
                             add_leaf_bones=False, bake_anim=True)
    print("[fixture] wave_test.fbx", flush=True)
    # A multi-action glTF like the Quaternius library: "Wave" (the clip above) and "Still" (rest pose throughout).
    act.name = "Wave"
    still = bpy.data.actions.new("Still")
    slot = still.slots.new(id_type="OBJECT", name=arm.name)
    bag = still.layers.new("Layer").strips.new(type="KEYFRAME").channelbag(slot, ensure=True)
    for pb in arm.pose.bones:
        for i, v in enumerate((1, 0, 0, 0)):
            fc = bag.fcurves.new(f'pose.bones["{pb.name}"].rotation_quaternion', index=i)
            fc.keyframe_points.insert(1, v)
            fc.keyframe_points.insert(31, v)
    still.use_fake_user = True
    bpy.ops.export_scene.gltf(filepath=os.path.join(args.out, "multi_test.glb"), export_format="GLB",
                              export_animation_mode="ACTIONS", use_selection=True)
    print("[fixture] multi_test.glb", flush=True)


if __name__ == "__main__":
    main()

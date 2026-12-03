"""Build a set .blend from a kit layout (spec §7.7): kit pieces, ground, sky, sun, markers.

  blender -b -Y --factory-startup -P make_set.py -- --layout layout.json --out set.blend --report report.json

layout.json: {environment_id, kit_dir, ground {size_m, color}, sky {zenith, horizon, strength},
lighting_presets {name: {sun_energy, sun_elevation_deg, sun_azimuth_deg, sun_color}}, markers {name: [x, y, facing]},
placements [[piece, x, y, rot_z_deg, scale]], max_texture_px}. Every piece is imported once and placed as linked
duplicates; images are downscaled to max_texture_px and packed so the set is self-contained.
"""

import argparse
import math
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

from common import assert_version, clear_scene, log, script_args, write_json  # noqa: E402

LIGHT_NAME = "SET-sun"


def import_piece(path, kit_coll):
    """Import one glTF piece into a hidden library collection; returns its mesh objects (joined under an empty)."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    for o in new:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        kit_coll.objects.link(o)
    meshes = [o for o in new if o.type == "MESH"]
    if not meshes:
        raise ValueError(f"{os.path.basename(path)}: no mesh")
    bpy.context.view_layer.update()
    for o in meshes:  # bake each part's world transform into its mesh so copies need only their own transform
        o.data = o.data.copy()
        o.data.transform(o.matrix_world)
        o.parent = None
        o.matrix_world = o.matrix_world.Identity(4)
    for o in [o for o in new if o.type != "MESH"]:
        bpy.data.objects.remove(o, do_unlink=True)
    return meshes


def ground(coll, size, color):
    me = bpy.data.meshes.new("SET-ground")
    h = size / 2
    me.from_pydata([(-h, -h, 0), (h, -h, 0), (h, h, 0), (-h, h, 0)], [], [(0, 1, 2, 3)])
    ob = bpy.data.objects.new("SET-ground", me)
    coll.objects.link(ob)
    mat = bpy.data.materials.new("SET-ground")
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 0.9
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 0.35
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (*[c * 0.75 for c in color], 1)
    ramp.color_ramp.elements[1].color = (*[min(1.0, c * 1.25) for c in color], 1)
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    me.materials.append(mat)
    return ob


def sky(scene, cfg):
    world = bpy.data.worlds.new("SET-world")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    bg = nt.nodes["Background"]
    bg.inputs["Strength"].default_value = float(cfg.get("strength", 1.0))
    coord = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (*cfg["horizon"], 1)
    ramp.color_ramp.elements[1].position = 0.5
    ramp.color_ramp.elements[1].color = (*cfg["zenith"], 1)
    nt.links.new(coord.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])


def apply_lighting(scene, preset):
    """Set the sun from a lighting preset; build_scene calls the same logic by preset name."""
    sun = bpy.data.objects[LIGHT_NAME]
    sun.data.energy = float(preset["sun_energy"])
    sun.data.color = preset["sun_color"]
    sun.rotation_euler = (math.radians(90 - preset["sun_elevation_deg"]), 0, math.radians(preset["sun_azimuth_deg"]))


def build(args, report):
    import json
    with open(args.layout, encoding="utf-8") as fh:
        lay = json.load(fh)
    scene = bpy.context.scene
    clear_scene()
    root = bpy.data.collections.new(f"SET-{lay['environment_id']}")
    scene.collection.children.link(root)
    kit = bpy.data.collections.new("SET-kit_library")  # import masters, excluded from the view layer
    scene.collection.children.link(kit)
    bpy.context.view_layer.layer_collection.children[kit.name].exclude = True
    ground(root, lay["ground"]["size_m"], lay["ground"]["color"])
    sky(scene, lay["sky"])
    sun = bpy.data.objects.new(LIGHT_NAME, bpy.data.lights.new(LIGHT_NAME, "SUN"))
    sun.data.angle = math.radians(3)
    root.objects.link(sun)
    presets = lay["lighting_presets"]
    apply_lighting(scene, presets[next(iter(presets))])
    masters = {}
    for piece, x, y, rot, scale in lay["placements"]:
        if piece not in masters:
            masters[piece] = import_piece(os.path.join(lay["kit_dir"], f"{piece}.gltf"), kit)
        for m in masters[piece]:
            ob = m.copy()  # linked duplicate: shares the mesh
            ob.location, ob.rotation_euler, ob.scale = (x, y, 0), (0, 0, math.radians(rot)), (scale,) * 3
            root.objects.link(ob)
    for name, (x, y, facing) in lay["markers"].items():
        e = bpy.data.objects.new(name, None)
        e.empty_display_type, e.empty_display_size = "ARROWS", 0.3
        e.location, e.rotation_euler = (x, y, 0), (0, 0, math.radians(facing))
        root.objects.link(e)
    # Seats are wherever a seat_* marker stands: its height is the surface under it (rock, bench, step, floor), found
    # by a ray straight down, so a character can sit on anything in the set.
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    seats = {}
    for name in [m for m in lay["markers"] if m.startswith("seat_")]:
        e = bpy.data.objects[name]
        hit, loc, *_ = scene.ray_cast(dg, Vector((e.location.x, e.location.y, 20.0)), Vector((0, 0, -1)))
        e.location.z = loc.z if hit else 0.0
        seats[name] = round(e.location.z, 4)
    if "spot_A" in lay["markers"] and "spot_B" in lay["markers"]:
        a, b = (Vector(lay["markers"][k][:2]) for k in ("spot_A", "spot_B"))
        axis = bpy.data.objects.new("axis_A_B", None)
        axis.location = (*((a + b) / 2), 0)
        axis.rotation_euler = (0, 0, math.atan2((b - a).y, (b - a).x))
        root.objects.link(axis)
    scaled = []
    for im in bpy.data.images:
        if im.source != "FILE" or not im.users:
            continue
        w, h = im.size
        if max(w, h) > lay["max_texture_px"]:
            k = lay["max_texture_px"] / max(w, h)
            im.scale(max(1, round(w * k)), max(1, round(h * k)))
            scaled.append(f"{im.name} {w}x{h}")
        im.pack()
    report.update(pieces=len(lay["placements"]), masters=len(masters), textures_scaled=scaled,
                  markers=sorted(lay["markers"]), seats=seats, lighting_presets=sorted(presets),
                  faces=sum(len(o.data.polygons) for o in root.objects if o.type == "MESH"))
    bpy.ops.wm.save_as_mainfile(filepath=args.out, compress=True)
    report["saved"] = args.out


def main():
    assert_version()
    p = argparse.ArgumentParser()
    p.add_argument("--layout", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--report", required=True)
    args = script_args(p)
    report = {"blender_version": bpy.app.version_string, "errors": []}
    try:
        build(args, report)
    except Exception as exc:
        report["errors"].append(f"{type(exc).__name__}: {exc}"[:400])
        log(traceback.format_exc())
    write_json(args.report, report)


if __name__ == "__main__":
    main()

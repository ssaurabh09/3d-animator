"""Inspect a downloaded character headlessly and write facts as JSON. Grading happens in the orchestrator.

Run through orchestrator.blender_runner with auto-exec DISABLED (-Y): embedded scripts in untrusted
.blend files never run. The process never saves, so it may change the loaded data freely.

  .blend  -> opened as the main file:  blender -b -Y model.blend -P inspect_character.py -- --model model.blend ...
  others  -> imported into an empty scene: blender -b -Y -P inspect_character.py -- --model model.fbx ...

facts.json is always written, also on partial failure (see "errors").
"""

import argparse
import json
import math
import os
import re
import struct
import sys
import tempfile
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

import face_names as fn  # noqa: E402
from common import assert_version, clear_scene, log, script_args, write_json  # noqa: E402

CHECKER_VERSION = "p0.2"
HUMANOID_MIN_SLOTS = 14  # C§4.3
EVAL_TRIS_CAP = 8_000_000  # above this estimate, report the estimate instead of evaluating render levels

CORE_SLOTS = {
    "hips": ("hips", "hip", "pelvis"),
    "spine": ("spine", "chest", "torso", "spine01", "abdomen", "abdomenlower", "abdomenupper", "chestlower",
              "chestupper"),
    "neck": ("neck", "necklower", "neckupper"),
    "head": ("head",),
}
SIDED_SLOTS = {
    "upper_arm": ("upperarm", "arm", "uparm", "shldr"),
    "forearm": ("forearm", "lowerarm", "elbow"),
    "hand": ("hand", "wrist"),
    "thigh": ("thigh", "upleg", "upperleg"),
    "shin": ("shin", "leg", "calf", "lowerleg", "knee"),
    "foot": ("foot", "ankle"),
}
FINGER_HINTS = ("thumb", "index", "middle", "ring", "pinky", "little")
FACE_CTRL_HINTS = ("lip", "lid", "brow", "cheek", "nose", "chin", "mouth", "tongue", "teeth")
HEAD_CHILD_HINTS = FACE_CTRL_HINTS + ("face", "jaw", "eye", "ear", "forehead", "temple", "hair", "hat")
PREFIX_RE = re.compile(
    r"^(mixamorig\d*[:_]|def[-_.]|org[-_.]|mch[-_.]|ctrl[-_.]|drv[-_.]|tgt[-_.]|cc_base_|bip\d*[ _]|b[-_])")
VARIANT_RE = re.compile(r"(bend|twist|stretch)$")  # Daz ShldrBend, CC NeckTwist01, Auto-Rig Pro arm_stretch
RIGIFY_SPINE_RE = re.compile(r"^(.*?)spine(?:\.(\d{3}))?$", re.I)  # Rigify: spine (hips), spine.001 ... (head)
AXES = {"+X": Vector((1, 0, 0)), "-X": Vector((-1, 0, 0)), "+Y": Vector((0, 1, 0)), "-Y": Vector((0, -1, 0)),
        "+Z": Vector((0, 0, 1)), "-Z": Vector((0, 0, -1))}


# --------------------------------------------------------------------------- untrusted-data helpers
def sname(x, attr="name"):
    """Read a name or path that may hold invalid UTF-8 (legacy or hostile files) without raising."""
    try:
        return getattr(x, attr)
    except UnicodeDecodeError:
        return f"nonutf8_{x.as_pointer():x}"


def _set(obj, **values):
    """Set attributes, skipping ones this build lacks or linked (read-only) data refuses."""
    for key, value in values.items():
        try:
            setattr(obj, key, value)
        except (AttributeError, TypeError, ValueError, RuntimeError):
            pass


def id_collections():
    """(name, collection) for every per-type ID collection in bpy.data (objects, meshes, node_groups ...)."""
    for attr in dir(bpy.data):
        coll = getattr(bpy.data, attr, None)
        if attr != "all_ids" and isinstance(coll, bpy.types.bpy_prop_collection):
            yield attr, coll


def iter_ids():
    """Every ID in the file plus embedded node trees (material, world, light ...), each once."""
    seen = set()
    for _, coll in id_collections():
        for idb in coll:
            for x in (idb, getattr(idb, "node_tree", None)):
                if isinstance(x, bpy.types.ID) and x.as_pointer() not in seen:
                    seen.add(x.as_pointer())
                    yield x


def sanitise_names() -> int:
    """Rename IDs, bones and shape keys whose names are not valid UTF-8 (any access to them raises)."""
    fixed = 0

    def fix(item, label):
        nonlocal fixed
        try:
            item.name
        except UnicodeDecodeError:
            try:
                item.name = label
                fixed += 1
            except Exception:  # linked data is read-only; sname() still copes
                pass

    for attr, coll in id_collections():
        for i, idb in enumerate(coll):
            fix(idb, f"nonutf8_{attr}_{i}")
    for arm in bpy.data.armatures:
        for i, b in enumerate(arm.bones):
            fix(b, f"nonutf8_bone_{i}")
    for key in bpy.data.shape_keys:
        for i, kb in enumerate(key.key_blocks):
            fix(kb, f"nonutf8_key_{i}")
    return fixed


def is_outside(path: str, root: str) -> bool:
    try:
        real, base = os.path.realpath(path), os.path.realpath(root)
        return os.path.commonpath([real, base]) != base
    except ValueError:  # different drives
        return True


# --------------------------------------------------------------------------- import
def glb_with_mesh_target_names(data: bytes) -> bytes:
    """Copy primitives[].extras.targetNames to mesh.extras.targetNames (UniVRM 0.x layout) so the stock glTF
    importer keeps the morph names. Returns the bytes unchanged when there is nothing to fix."""
    if len(data) < 20 or data[:4] != b"glTF":
        return data
    jlen, jtype = struct.unpack_from("<II", data, 12)
    if jtype != 0x4E4F534A:  # 'JSON'
        return data
    gltf = json.loads(data[20:20 + jlen].decode("utf-8"))
    changed = False
    for mesh in gltf.get("meshes") or []:
        extras = mesh.get("extras") if isinstance(mesh.get("extras"), dict) else {}
        if extras.get("targetNames"):
            continue
        for prim in mesh.get("primitives") or []:
            names = prim.get("extras", {}).get("targetNames") if isinstance(prim.get("extras"), dict) else None
            if names:
                mesh["extras"] = {**extras, "targetNames": names}
                changed = True
                break
    if not changed:
        return data
    js = json.dumps(gltf, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    js += b" " * (-len(js) % 4)
    rest = data[20 + jlen:]
    return data[:8] + struct.pack("<III", 20 + len(js) + len(rest), len(js), jtype) + js + rest


def import_model(path: str, tmp_dir: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext == ".blend":
        if not bpy.data.filepath:
            raise RuntimeError("the .blend was not opened (pass it as Blender's file argument)")
        return "opened .blend"
    clear_scene()
    if ext == ".fbx":
        # No directory walk for missing textures (it can leave the download folder), no animation tracks.
        bpy.ops.import_scene.fbx(filepath=path, use_image_search=False, use_anim=False)
    elif ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    elif ext == ".vrm":  # VRM is a glTF container; import geometry/rig/morphs, ignore VRM extensions
        tmp = os.path.join(tmp_dir, "model.glb")
        with open(path, "rb") as src, open(tmp, "wb") as dst:
            dst.write(glb_with_mesh_target_names(src.read()))
        bpy.ops.import_scene.gltf(filepath=tmp)
        return "imported .vrm as glTF (VRM extensions ignored)"
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=path)
    elif ext in (".usd", ".usda", ".usdc", ".usdz"):
        bpy.ops.wm.usd_import(filepath=path)
    elif ext == ".dae":
        raise RuntimeError("Collada (.dae) import was removed in Blender 5.x - download FBX or glTF instead")
    else:
        raise RuntimeError(f"Unsupported format {ext}")
    return f"imported {ext}"


# --------------------------------------------------------------------------- finding the character
def is_widget(obj) -> bool:
    return sname(obj).lower().startswith(("wgt", "cs_", "widget"))


def is_geom(obj) -> bool:
    return obj.type == "MESH" and not is_widget(obj) and len(obj.data.polygons) > 0


def _with_instances(objs):
    out = list(objs)
    for o in objs:
        if o.instance_type == "COLLECTION" and o.instance_collection:
            out += list(o.instance_collection.all_objects)
    return out


def _rank(objs):
    objs = _with_instances(objs)
    return sum(o.type == "ARMATURE" for o in objs), sum(is_geom(o) for o in objs)


def discover_objects():
    """Objects to analyse: the scene holding the character, with collection instances made real."""
    notes = []
    scene = bpy.context.scene
    best = max(bpy.data.scenes, key=lambda s: _rank(s.objects))
    if best != scene and _rank(best.objects) > _rank(scene.objects) and bpy.context.window:
        bpy.context.window.scene = best
        notes.append(f"character taken from scene '{sname(best)}' (active scene '{sname(scene)}' has less)")
    scene, vl = bpy.context.scene, bpy.context.view_layer

    if not any(is_geom(o) for o in _with_instances(vl.objects)):  # everything sits in excluded collections
        stack = list(vl.layer_collection.children)
        while stack:
            lc = stack.pop()
            lc.exclude = False
            stack += list(lc.children)
    for _ in range(4):  # nested instances need one pass per level
        inst = [o for o in vl.objects if o.instance_type == "COLLECTION" and o.instance_collection]
        if not inst:
            break
        for o in vl.objects:
            _set(o, hide_viewport=False)
            o.select_set(o in inst)
        vl.objects.active = inst[0]
        try:
            bpy.ops.object.duplicates_make_real(use_base_parent=False, use_hierarchy=True)
        except RuntimeError as exc:
            notes.append(f"collection instances not expanded: {exc}")
            break
        for o in inst:
            _set(o, instance_type="NONE")
        notes.append(f"expanded {len(inst)} collection instance(s)")
    if not any(is_geom(o) for o in vl.objects):  # asset file whose objects are in no scene
        orphans = [o for o in bpy.data.objects if not o.users_scene]
        for o in orphans:
            scene.collection.objects.link(o)
        if orphans:
            notes.append(f"linked {len(orphans)} object(s) that were in no scene")
    vl.update()
    return list(vl.objects), notes


def prepare_for_evaluation(objs):
    """'Disable in Viewports' objects still render but are not evaluated (stale bbox and pose), and a shipped
    pose or clip (sleeping, sitting) would distort height and orientation: evaluate the rest position."""
    for c in bpy.data.collections:
        _set(c, hide_viewport=False)
    for o in objs:
        _set(o, hide_viewport=False)
        if o.type == "ARMATURE":
            _set(o.data, pose_position="REST")
    bpy.context.view_layer.update()


# --------------------------------------------------------------------------- rig analysis
def split_side(name: str):
    """(side 'L'/'R'/None, normalised base name, True if a Bend/Twist/Stretch variant) of a bone name."""
    side = None
    m = re.match(r"^([lr])(?=[A-Z])", name)  # Daz Genesis 3/8: lShldrBend, rThighBend
    if m:
        side, name = m.group(1).upper(), name[1:]
    raw = name.lower()
    if raw.startswith(("j_bip_l_", "j_adj_l_")):
        side, raw = "L", raw[8:]
    elif raw.startswith(("j_bip_r_", "j_adj_r_")):
        side, raw = "R", raw[8:]
    elif raw.startswith(("j_bip_c_", "j_adj_c_")):
        raw = raw[8:]
    raw = re.sub(r"[._]x$", "", PREFIX_RE.sub("", raw))  # Auto-Rig Pro centre bones: head.x
    if side is None:
        for pat, s in ((r"^left[_.\s-]?", "L"), (r"^right[_.\s-]?", "R"), (r"[_.\s-]?left$", "L"),
                       (r"[_.\s-]?right$", "R"), (r"^l[_.\s-]", "L"), (r"^r[_.\s-]", "R"),
                       (r"[_.\s-]l(\.\d+)?$", "L"), (r"[_.\s-]r(\.\d+)?$", "R")):
            if re.search(pat, raw):
                side = s
                raw = re.sub(pat, "", raw)
                break
    base = re.sub(r"\d+$", "", fn.norm(raw))
    short = VARIANT_RE.sub("", base)
    return side, (short or base), short != base


def _hierarchy_fallback(found, side_of, base_of):
    """Deform-only exports (Rigify DEF-spine..DEF-spine.006): hips = common parent of the thighs,
    neck/head = the top of the unsided chain above it."""
    if all(s in found for s in ("hips", "neck", "head")) or not ("thigh.L" in found and "thigh.R" in found):
        return
    right = {p.as_pointer() for p in found["thigh.R"].parent_recursive}
    hips = next((p for p in found["thigh.L"].parent_recursive if p.as_pointer() in right), None)
    if hips is None or side_of[hips.as_pointer()] is not None:
        return
    chain = [hips]
    while True:
        kids = [c for c in chain[-1].children if side_of[c.as_pointer()] is None
                and not any(h in base_of[c.as_pointer()] for h in HEAD_CHILD_HINTS)]
        if not kids:
            break
        chain.append(max(kids, key=lambda c: len(c.children_recursive)))
    found.setdefault("hips", hips)
    if found.get("spine") == found["hips"] and len(chain) > 1:
        found["spine"] = chain[1]
    if len(chain) >= 4:
        found.setdefault("head", chain[-1])
        if found.get("spine") != chain[-2]:
            found.setdefault("neck", chain[-2])


def _spine_chain_fallback(found, bones, names):
    """Rigify names when the hierarchy does not help (deform-only exports keep DEF-spine..DEF-spine.006 but
    drop the 'neck'/'head' controls): the numbered chain runs hips -> head, the bone below the head is the neck."""
    if all(s in found for s in ("hips", "neck", "head")):
        return
    groups = {}
    for b, n in zip(bones, names):
        m = RIGIFY_SPINE_RE.match(n)
        if m and not PREFIX_RE.sub("", m.group(1).lower()):
            groups.setdefault(m.group(1), []).append((int(m.group(2) or 0), b))
    chain = [b for _, b in sorted(max(groups.values(), key=len, default=[]), key=lambda t: t[0])]
    if len(chain) < 4:
        return
    found.setdefault("hips", chain[0])
    if found.get("spine") in (None, found["hips"]):
        found["spine"] = chain[1]
    found.setdefault("head", chain[-1])
    found.setdefault("neck", chain[-2])


def _props(idb):
    """Custom plus add-on registered properties (5.x keeps bpy.props data out of ID.keys())."""
    keys = list(idb.keys())
    get = getattr(idb, "bl_system_properties_get", None)
    try:
        sysp = get() if get else None
        keys += list(sysp.keys()) if sysp else []
    except Exception:
        pass
    return keys


def rig_type_of(arm_obj, names):
    if not names:
        return "none"
    has = lambda prefix: any(n.startswith(prefix) for n in names)  # noqa: E731
    if any(n.lower().startswith("mixamorig") for n in names):
        return "mixamo"
    if any(n.lower().startswith("j_bip_") for n in names):
        return "vrm_humanoid"
    if has("CC_Base_"):
        return "character_creator"
    props = " ".join(_props(arm_obj.data) + _props(arm_obj)).lower()
    texts = " ".join(sname(t) for t in bpy.data.texts).lower()
    def_org = has("DEF-") and has("ORG-")
    if "cloudrig" in props or (def_org and (has("CTR-") or has("MSTR-") or "cloudrig" in texts)):
        return "cloudrig"
    return "rigify" if def_org else "generic"


def snap_axis(v: Vector) -> str:
    i = max(range(3), key=lambda k: abs(v[k]))
    return ("+" if v[i] >= 0 else "-") + "XYZ"[i]


def analyse_armature(arm_obj, meshes, dg=None):
    dg = dg or bpy.context.evaluated_depsgraph_get()
    bones = list(arm_obj.data.bones)
    names = [sname(b) for b in bones]
    parsed = sorted(((b, n, *split_side(n)) for b, n in zip(bones, names)), key=lambda p: p[4])  # exact first
    side_of = {b.as_pointer(): side for b, _, side, _, _ in parsed}
    base_of = {b.as_pointer(): base for b, _, _, base, _ in parsed}

    found = {}
    for slot, syns in CORE_SLOTS.items():
        b = next((b for b, _, side, base, _ in parsed if side is None and base in syns), None)
        if b:
            found[slot] = b
    for slot, syns in SIDED_SLOTS.items():
        for want in ("L", "R"):
            b = next((b for b, _, side, base, _ in parsed if side == want and base in syns), None)
            if b:
                found[f"{slot}.{want}"] = b
    _hierarchy_fallback(found, side_of, base_of)
    _spine_chain_fallback(found, bones, names)
    all_slots = list(CORE_SLOTS) + [f"{s}.{x}" for s in SIDED_SLOTS for x in ("L", "R")]
    missing = [s for s in all_slots if s not in found]

    fingers = sum(1 for _, _, side, base, _ in parsed if side and any(h in base for h in FINGER_HINTS))
    jaw = [n for _, n, _, base, _ in parsed if "jaw" in base]
    eyes = [b for b, _, _, base, _ in parsed if base in ("eye", "eyeball", "faceeye", "eyes")]
    face_ctrl = sum(1 for _, _, _, base, _ in parsed if any(h in base for h in FACE_CTRL_HINTS))
    brows = sum(1 for _, _, _, base, _ in parsed if "brow" in base)

    m3 = arm_obj.matrix_world.to_3x3()
    rest_up = AXES["+Z"]
    if "hips" in found and "head" in found:
        v = m3 @ (found["head"].head_local - found["hips"].head_local)
        if v.length > 1e-6:
            rest_up = AXES[snap_axis(v)]
    rest_pose, arm_angle = "unknown", None
    ua = found.get("upper_arm.L") or found.get("upper_arm.R")
    if ua:
        v = m3 @ (ua.tail_local - ua.head_local)
        if v.length > 1e-6:
            arm_angle = round(math.degrees(math.asin(min(1.0, abs(v.dot(rest_up)) / v.length))), 1)
            rest_pose = "T-pose" if arm_angle < 15 else ("A-pose" if arm_angle <= 60 else "other")

    skinned = []
    for m in meshes:
        uses = any(md.type == "ARMATURE" and md.object == arm_obj for md in m.modifiers)
        if uses or (m.parent == arm_obj and m.parent_type == "ARMATURE"):
            skinned.append(sname(m))

    arm_eval = arm_obj.evaluated_get(dg)

    def posed(b):  # world position of the bone head as evaluated (rest position, see prepare_for_evaluation)
        pb = arm_eval.pose.bones.get(sname(b)) if arm_eval.pose else None
        return tuple(arm_eval.matrix_world @ (pb.head if pb else b.head_local))

    return {
        "name": sname(arm_obj),
        "bone_count": len(bones),
        "rig_type": rig_type_of(arm_obj, names),
        "humanoid": {"found": {k: sname(b) for k, b in found.items()}, "missing": missing, "score": len(found),
                     "max": len(all_slots)},
        "finger_bones": fingers,
        "jaw_bones": jaw[:5],
        "eye_bones": [sname(b) for b in eyes[:4]],
        "brow_bones": brows,
        "face_control_bones": face_ctrl,
        "rest_pose": rest_pose,
        "upper_arm_angle_deg": arm_angle,
        "skinned_meshes": skinned,
        "scale": [round(s, 4) for s in arm_obj.scale],
        "_hips": posed(found["hips"]) if "hips" in found else None,
        "_head": posed(found["head"]) if "head" in found else None,
        "_eyes": [posed(b) for b in eyes[:2]],
    }


# --------------------------------------------------------------------------- geometry
def _poly_tris(me) -> int:
    lt = np.empty(len(me.polygons), np.int32)
    me.polygons.foreach_get("loop_total", lt)
    return int((lt - 2).sum())


def _modifier_factor(obj) -> int:
    f = 1
    for md in obj.modifiers:
        if not md.show_render:
            continue
        if md.type in ("SUBSURF", "MULTIRES"):
            f *= 4 ** md.render_levels
        elif md.type == "MIRROR":
            f *= 2 ** sum(md.use_axis)
        elif md.type == "ARRAY" and md.fit_type == "FIXED_COUNT":
            f *= max(1, md.count)
    return f


def tri_counts(meshes):
    """(render-level triangles with modifiers applied, base-mesh triangles, True if only estimated)."""
    base = sum(_poly_tris(m.data) for m in meshes)
    estimate = sum(_poly_tris(m.data) * _modifier_factor(m) for m in meshes)
    bpy.context.scene.render.use_simplify = False
    heavy = estimate > EVAL_TRIS_CAP
    for m in meshes:
        for md in m.modifiers:
            _set(md, show_viewport=md.show_render)
            if md.type in ("SUBSURF", "MULTIRES"):
                if heavy:  # keep the previews affordable; the estimate already fails the model
                    _set(md, render_levels=min(md.levels, md.render_levels))
                else:
                    _set(md, levels=md.render_levels)
    bpy.context.view_layer.update()
    if heavy:
        return int(estimate), base, True
    dg = bpy.context.evaluated_depsgraph_get()
    return sum(_poly_tris(m.evaluated_get(dg).data) for m in meshes), base, False


def world_bbox(objs, dg):
    pts = []
    for o in objs:
        oe = o.evaluated_get(dg)
        pts.extend(oe.matrix_world @ Vector(c) for c in oe.bound_box)
    if not pts:
        return None
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return mn, mx


def world_verts(objs, dg):
    out = []
    for o in objs:
        oe = o.evaluated_get(dg)
        me = oe.data
        co = np.empty(len(me.vertices) * 3, np.float64)
        me.vertices.foreach_get("co", co)
        mw = np.array(oe.matrix_world)
        out.append(co.reshape(-1, 3) @ mw[:3, :3].T + mw[:3, 3])
    return np.concatenate(out) if out else np.zeros((0, 3))


def extent(mn, mx, axis: Vector):
    vals = [Vector((x, y, z)).dot(axis) for x in (mn.x, mx.x) for y in (mn.y, mx.y) for z in (mn.z, mx.z)]
    return min(vals), max(vals)


def orientation(mn, mx, arm, eyes):
    """(up axis label, 'upright' | 'lying', note)."""
    if arm and arm["humanoid"]["score"] >= HUMANOID_MIN_SLOTS and arm["_hips"] and arm["_head"]:
        v = Vector(arm["_head"]) - Vector(arm["_hips"])
        if v.length > 1e-6:
            up = snap_axis(v)
            if up == "+Z":
                return up, "upright", "hips->head bone vector points +Z"
            return up, "lying", (f"hips->head bone vector points {up}, not +Z: the character is lying or rotated "
                                 "(often a Y-up/Z-up export setting); fix the orientation")
    size = mx - mn
    axis = "X" if size.x >= size.y else "Y"
    horiz = size.x if axis == "X" else size.y
    if horiz > 2 * size.z:
        centre = (mn + mx) / 2
        sign = "-" if eyes and sum(p["XYZ".index(axis)] for p in eyes) / len(eyes) < centre["XYZ".index(axis)] else "+"
        return sign + axis, "lying", (f"{axis} extent {horiz:.3g} is more than twice the Z extent {size.z:.3g}: "
                                      "the model is lying down (often a Y-up/Z-up export setting); fix the orientation")
    return "+Z", "upright", "no humanoid rig; Z extent taken as height"


def facing_axis(up: str, eyes, head_ref):
    """World axis the face points along, perpendicular to up: eyes in front of the head reference."""
    cands = [lab for lab, v in AXES.items() if abs(v.dot(AXES[up])) < 0.5]
    if eyes and head_ref is not None:
        d = sum((Vector(p) for p in eyes), Vector()) / len(eyes) - Vector(head_ref)
        best = max(cands, key=lambda lab: d.dot(AXES[lab]))
        if d.dot(AXES[best]) > 1e-6:
            return best
    if up != "+Z" and "+Z" in cands:
        return "+Z"  # lying, face unknown: assume face up
    return "-Y" if "-Y" in cands else cands[0]


def view_frame(mn, mx, arm, eyes, meshes, dg):
    """Character axes (up from the rig or bbox, facing from the eyes): (facts to merge, view for the previews)."""
    up, state, note = orientation(mn, mx, arm, eyes)
    U = AXES[up]
    head = (arm or {}).get("_head")
    eye_u = sum(Vector(p).dot(U) for p in eyes) / len(eyes) if eyes else None
    head_ref = head
    if head_ref is None and eyes:  # centre of the head slice: everything above the eyes minus 10 % of the height
        pts = world_verts(meshes, dg)
        lo, hi = extent(mn, mx, U)
        sel = pts[pts @ np.array(U) >= eye_u - 0.1 * (hi - lo)]
        if len(sel):
            head_ref = tuple((sel.min(axis=0) + sel.max(axis=0)) / 2)
    face = facing_axis(up, eyes, head_ref)
    F = AXES[face]
    X = U.cross(F)  # image right
    ext = tuple(extent(mn, mx, a) for a in (X, U, F))
    top = ext[1][1]
    if head:
        head_u, head_r = Vector(head).dot(U), Vector(head).dot(X)
    elif eyes:
        head_u, head_r = top - 2.0 * (top - eye_u), sum(Vector(p).dot(X) for p in eyes) / len(eyes)
    else:
        head_u = head_r = None
    facts = {"orientation": state, "orientation_note": note, "up_axis": up, "facing": face,
             "dimensions_m": {k: round(e[1] - e[0], 4) for k, e in zip(("width", "height", "depth"), ext)}}
    return facts, {"axes": (X, U, F), "extent": ext, "head_u": head_u, "head_r": head_r}


# --------------------------------------------------------------------------- shape keys
def key_offsets(obj):
    """{key name: largest world-space vertex offset from its relative key} for one mesh."""
    sk = obj.data.shape_keys
    ref = sk.reference_key
    n = len(ref.data)
    m3 = np.array(obj.matrix_world.to_3x3())
    rel_cache = {}

    def co(kb):
        a = np.empty(n * 3, np.float32)
        kb.data.foreach_get("co", a)
        return a.reshape(n, 3).astype(np.float64)

    out = {}
    for kb in sk.key_blocks:
        if kb == ref:
            continue
        rel = kb.relative_key if sk.use_relative else ref
        if rel is None or rel == kb:
            rel = ref
        if rel.as_pointer() not in rel_cache:
            rel_cache[rel.as_pointer()] = co(rel)
        d = (co(kb) - rel_cache[rel.as_pointer()]) @ m3.T
        off = float(np.sqrt((d * d).sum(axis=1).max())) if n else 0.0
        name = sname(kb)
        out[name] = max(out.get(name, 0.0), off)
    return out


def analyse_shape_keys(meshes, min_delta):
    """Name matching per C§4.3; only keys that move a vertex by >= min_delta (metres) count."""
    per_mesh, offsets = {}, {}
    for m in meshes:
        sk = m.data.shape_keys
        if sk and len(sk.key_blocks) > 1:
            offs = key_offsets(m)
            per_mesh[sname(m)] = len(offs)
            for n, off in offs.items():
                offsets[n] = max(offsets.get(n, 0.0), off)
    uniq = sorted(offsets)
    moving = [n for n in uniq if offsets[n] > 0 and offsets[n] >= min_delta]
    static = sorted(set(uniq) - set(moving))

    def matched(fn_name, order):
        hits = {fn_name(n) for n in moving} - {None}
        return sorted(hits, key=order.index)

    arkit = matched(fn.arkit_name, fn.ARKIT_52)
    oculus = matched(fn.oculus_name, fn.OCULUS_15)
    vowels = matched(fn.vrm_vowel, list("aiueo"))
    cc = matched(fn.cc_viseme, fn.CC_VISEMES)
    arkit_lip = [k for k in fn.ARKIT_LIPSYNC if k in arkit]

    # Shape used for the mouth-open preview, best evidence first.
    mouth_key = (next((n for n in moving if fn.arkit_name(n) == "jawOpen"), None)
                 or next((n for n in moving if fn.oculus_name(n) == "aa"), None)
                 or next((n for n in moving if fn.vrm_vowel(n) == "a"), None)
                 or next((n for n in moving if any(h in fn.norm(n) for h in fn.MOUTH_OPEN_HINTS)), None)
                 or next((n for n in moving if fn.cc_viseme(n) == "V_Open"), None))
    return {
        "total": len(uniq),
        "moving": len(moving),
        "static_ignored": len(static),
        "min_delta_m": round(min_delta, 6),
        "per_mesh": per_mesh,
        "names_sample": uniq[:300],
        "static_sample": static[:20],
        "arkit": {"matched": arkit, "count": len(arkit), "lipsync_matched": arkit_lip,
                  "lipsync_count": len(arkit_lip)},
        "oculus": {"matched": oculus, "count": len(oculus)},
        "cc_visemes": {"matched": cc, "count": len(cc)},
        "vrm_vowels": {"matched": vowels, "count": len(vowels)},
        "brows": {"arkit": sum(1 for k in fn.ARKIT_BROWS if k in arkit),
                  "named": sum(1 for n in moving if fn.is_brow(n))},
        "blink_keys": [n for n in moving if fn.is_blink(n)][:10],
        "expression_keys": [n for n in moving if fn.is_expression(n)][:20],
        "mouth_open_key": mouth_key,
    }


# --------------------------------------------------------------------------- files and scripts
def character_images(meshes):
    """Images reachable from the character meshes' materials (nested node groups included)."""
    found, seen_trees = set(), set()

    def walk(tree):
        if tree is None or tree.as_pointer() in seen_trees:
            return
        seen_trees.add(tree.as_pointer())
        for node in tree.nodes:
            img = getattr(node, "image", None)
            if img is not None:
                found.add(img.as_pointer())
            if node.type == "GROUP":
                walk(node.node_tree)

    for m in meshes:
        for slot in m.material_slots:
            if slot.material is not None:
                walk(slot.material.node_tree)
    return found


def analyse_files(root, char_images=frozenset()):
    """Textures/libraries (missing, outside root) and the images to blank before rendering.

    Missing images used by the character's own materials are split from others (e.g. a world HDRI left on
    the author's disk): only the former make the character unusable.
    """
    images, packed, missing, outside, outside_images = 0, 0, [], [], []
    for img in bpy.data.images:
        if img.type != "IMAGE":
            continue
        images += 1
        if img.packed_file:
            packed += 1
            continue
        if img.source not in ("FILE", "SEQUENCE", "TILED"):
            continue
        raw = sname(img, "filepath_raw") or sname(img, "filepath")
        path = bpy.path.abspath(raw, library=img.library)  # '//' in a linked image is relative to its library
        tiled = "<UDIM>" in path or "<UVTILE>" in path
        if is_outside(os.path.dirname(path) if tiled else path, root):
            outside.append(os.path.normpath(path))
            outside_images.append(img)
        if not tiled and not os.path.exists(path):
            missing.append({"image": sname(img), "path": raw,
                            "used_by_character": img.as_pointer() in char_images})
    libs, libs_missing = [], []
    for lib in bpy.data.libraries:
        raw = sname(lib, "filepath")
        path = bpy.path.abspath(raw, library=lib.parent)
        libs.append(raw)
        if not os.path.exists(path):
            libs_missing.append(raw)
        if is_outside(path, root):
            outside.append(os.path.normpath(path))
    for coll in (bpy.data.fonts, bpy.data.sounds, bpy.data.movieclips, bpy.data.cache_files, bpy.data.volumes):
        for idb in coll:
            raw = sname(idb, "filepath")
            if raw and raw != "<builtin>" and not getattr(idb, "packed_file", None):
                path = bpy.path.abspath(raw, library=idb.library)
                if is_outside(path, root):
                    outside.append(os.path.normpath(path))
    empty_nodes = sum(1 for mat in bpy.data.materials if mat.node_tree
                      for n in mat.node_tree.nodes if n.type == "TEX_IMAGE" and n.image is None)
    textures = {"images": images, "packed": packed, "missing": missing[:50], "missing_count": len(missing),
                "missing_character_count": sum(1 for m in missing if m["used_by_character"]),
                "empty_texture_nodes": empty_nodes, "materials": len(bpy.data.materials),
                "libraries_missing": libs_missing}
    return textures, libs, list(dict.fromkeys(outside)), outside_images


def analyse_scripts():
    texts = list(bpy.data.texts)
    scripted, full_python, samples = 0, 0, []
    for idb in iter_ids():
        ad = getattr(idb, "animation_data", None)
        if not ad:
            continue
        for fc in ad.drivers:
            drv = fc.driver
            if drv.type != "SCRIPTED":
                continue
            scripted += 1
            if not drv.is_simple_expression:  # needs the full Python interpreter (blocked by -Y)
                full_python += 1
                if len(samples) < 10:
                    samples.append(f"{sname(idb)}: {sname(drv, 'expression')[:120]}")
    return {"texts": len(texts), "auto_run_texts": [sname(t) for t in texts if t.use_module],
            "python_drivers": scripted, "python_drivers_complex": full_python, "python_driver_samples": samples}


# --------------------------------------------------------------------------- previews
def neutralise_render(scene):
    """The file's own render setup must not crop, replace or hide the previews."""
    _set(scene.render, use_border=False, use_crop_to_border=False, use_sequencer=False, use_compositing=False,
         use_multiview=False, film_transparent=False, use_stamp=False, use_motion_blur=False, use_simplify=False,
         use_freestyle=False, use_single_layer=True, resolution_percentage=100, pixel_aspect_x=1.0,
         pixel_aspect_y=1.0)
    _set(scene.view_settings, exposure=0.0, gamma=1.0, use_curve_mapping=False, look="None")
    for marker in scene.timeline_markers:  # camera-bound markers would switch away from the preview camera
        _set(marker, camera=None)
    _set(bpy.context.view_layer, use=True, use_solid=True)
    _set(scene.display.shading, light="STUDIO", color_type="TEXTURE", show_shadows=True, show_xray=False,
         show_backface_culling=False, use_dof=False)


def render_previews(out_dir, meshes, view, mouth_key, width, height):
    scene = bpy.context.scene
    # EEVEE, not Workbench: Workbench shows only the active image node, so shader colours rendered grey.
    scene.render.engine = "BLENDER_EEVEE"
    neutralise_render(scene)
    _set(scene.eevee, taa_render_samples=16)
    scene.render.resolution_x, scene.render.resolution_y = width, height
    scene.world = bpy.data.worlds.new("preview_world")
    bg = next(n for n in scene.world.node_tree.nodes if n.bl_idname == "ShaderNodeBackground")
    bg.inputs["Color"].default_value = (0.32, 0.33, 0.36, 1.0)
    bg.inputs["Strength"].default_value = 1.0
    scene.render.image_settings.media_type = "IMAGE"
    scene.render.image_settings.file_format = "PNG"

    X, U, F = view["axes"]
    for o in scene.objects:
        if o.type == "LIGHT":
            _set(o, hide_render=True)
    sun_data = bpy.data.lights.new("preview_sun", "SUN")
    sun_data.energy = 3.0
    sun = bpy.data.objects.new("preview_sun", sun_data)
    scene.collection.objects.link(sun)
    sun.rotation_euler = (-(F + U * 0.6 + X * 0.4)).to_track_quat("-Z", "Y").to_euler()
    (r0, r1), (u0, u1), (f0, f1) = view["extent"]
    size = max(r1 - r0, u1 - u0, f1 - f0)
    dist = size * 3 + 2
    cam_data = bpy.data.cameras.new("preview_cam")
    cam_data.type = "ORTHO"
    cam_data.sensor_fit = "VERTICAL"  # ortho_scale is the visible height for any aspect ratio
    cam_data.clip_start = max(1e-4, dist * 1e-4)
    cam_data.clip_end = dist + size * 2
    cam = bpy.data.objects.new("preview_cam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.rotation_euler = Matrix((X, U, F)).transposed().to_euler()  # image right, image up, towards camera
    fc = (f0 + f1) / 2

    def shoot(name, cr, cu, visible_h, visible_w):
        cam_data.ortho_scale = max(visible_h, visible_w * height / width)
        cam.location = X * cr + U * cu + F * (fc + dist)
        scene.render.filepath = os.path.join(out_dir, name)
        bpy.ops.render.render(write_still=True)
        return scene.render.filepath

    out = {"full_body": shoot("full_body.png", (r0 + r1) / 2, (u0 + u1) / 2, (u1 - u0) * 1.08, (r1 - r0) * 1.08)}
    head_h = (u1 - view["head_u"]) if view["head_u"] is not None else 0.0
    if not (0.03 * (u1 - u0) < head_h < 0.6 * (u1 - u0)):
        head_h = 0.2 * (u1 - u0)
    fz = u1 - head_h * 0.55
    fx = view["head_r"] if view["head_r"] is not None else (r0 + r1) / 2
    out["face_neutral"] = shoot("face_neutral.png", fx, fz, head_h * 1.5, head_h * 1.5)
    if mouth_key:
        touched = 0
        for m in meshes:
            sk = m.data.shape_keys
            if sk and mouth_key in sk.key_blocks:
                if sk.animation_data:  # drivers or actions would reset the value at render time
                    try:
                        sk.animation_data_clear()
                    except RuntimeError:  # linked shape keys are read-only
                        pass
                kb = sk.key_blocks[mouth_key]
                _set(kb, mute=False, slider_max=max(1.0, kb.slider_max))
                kb.value = 1.0
                touched += 1
        if touched:
            out["face_mouth_open"] = shoot("face_mouth_open.png", fx, fz, head_h * 1.5, head_h * 1.5)
            out["mouth_key_used"] = mouth_key
    return out


# --------------------------------------------------------------------------- main
def section(facts, label, func, default=None):
    """Run one analysis step; a failure is recorded in facts['errors'] and the rest still runs."""
    try:
        return func()
    except Exception as exc:
        facts["errors"].append(f"{label}: {type(exc).__name__}: {exc}"[:400])
        log(f"{label} failed:\n{traceback.format_exc()}")
        return default


def inspect(args, facts, tmp_dir):
    try:
        facts["import_note"] = import_model(args.model, tmp_dir)
        facts["import_ok"] = True
    except Exception as exc:
        facts["import_error"] = f"{type(exc).__name__}: {exc}"
        log(f"import failed: {exc}")
        return
    facts["non_utf8_renamed"] = sanitise_names()
    objs, notes = discover_objects()
    prepare_for_evaluation(objs)
    meshes_all = [o for o in objs if is_geom(o) and not o.hide_render]
    armatures = [o for o in objs if o.type == "ARMATURE"]
    skinned_any = [m for m in meshes_all if any(md.type == "ARMATURE" for md in m.modifiers)
                   or (m.parent and m.parent.type == "ARMATURE")]
    meshes = skinned_any or meshes_all
    facts["objects"] = {"meshes": len(meshes_all), "character_meshes": len(meshes), "armatures": len(armatures),
                        "mesh_names": [sname(m) for m in meshes][:40], "scene": sname(bpy.context.scene),
                        "notes": notes}
    tris, tris_base, estimated = section(facts, "triangle count", lambda: tri_counts(meshes),
                                         (sum(_poly_tris(m.data) for m in meshes),) * 2 + (True,))
    facts["mesh_stats"] = {
        "tris": tris, "tris_base": tris_base, "tris_estimated": estimated,
        "verts": sum(len(m.data.vertices) for m in meshes),
        "uv_maps_missing": [sname(m) for m in meshes if not m.data.uv_layers][:20],
    }
    facts["transforms_unapplied"] = [
        {"object": sname(o), "scale": [round(s, 4) for s in o.scale]}
        for o in meshes + armatures if any(abs(s - 1.0) > 1e-3 for s in o.scale)][:20]

    dg = bpy.context.evaluated_depsgraph_get()
    facts["armatures"] = section(facts, "armature analysis",
                                 lambda: [analyse_armature(a, meshes, dg) for a in armatures], [])
    main_arm = max(facts["armatures"], key=lambda a: a["humanoid"]["score"], default=None)
    eye_objs = [o for o in meshes_all if fn.is_eye_part(sname(o))]
    eyes = (main_arm or {}).get("_eyes") or [tuple(sum(world_bbox([o], dg), Vector()) / 2) for o in eye_objs[:2]]

    view, height = None, 0.0
    bbox = world_bbox(meshes, dg)
    if bbox:
        framed = section(facts, "orientation", lambda: view_frame(*bbox, main_arm, eyes, meshes, dg))
        if framed:
            facts.update(framed[0])
            view = framed[1]
        height = facts.get("dimensions_m", {}).get("height") or (bbox[1] - bbox[0]).z
    min_delta = args.min_shape_delta_rel * height
    facts["shape_keys"] = section(facts, "shape key analysis", lambda: analyse_shape_keys(meshes_all, min_delta), {})

    names = [fn.norm(sname(o)) for o in objs] + [fn.norm(sname(m)) for m in bpy.data.materials]
    facts["mouth_interior"] = sorted({n for n in names if fn.is_interior(n)})[:20]
    facts["eye_parts"] = sorted({n for n in names if fn.is_eye_part(n)})[:20]

    files = section(facts, "texture check", lambda: analyse_files(args.root or os.path.dirname(args.model),
                                                                  character_images(meshes)))
    textures, libs, outside, outside_images = files or ({}, [], [], [])
    facts["textures"] = textures
    facts["scripts"] = section(facts, "script audit", analyse_scripts, {})
    facts["scripts"].update(linked_libraries=libs, outside_paths=outside)

    if view:
        for img in outside_images:  # never read files outside the download for a preview
            _set(img, source="GENERATED", generated_color=(1.0, 0.0, 1.0, 1.0))
        facts["previews"] = section(facts, "preview render", lambda: render_previews(
            args.preview_dir, meshes, view, facts["shape_keys"].get("mouth_open_key"), args.preview_width,
            args.preview_height), {})


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True)
    p.add_argument("--report", required=True)
    p.add_argument("--preview-dir", required=True)
    p.add_argument("--preview-width", type=int, default=768)
    p.add_argument("--preview-height", type=int, default=1024)
    p.add_argument("--min-shape-delta-rel", type=float, default=0.0005,
                   help="a shape key counts only if it moves a vertex by this fraction of the model height")
    p.add_argument("--root", default="", help="folder the model may read files from (default: the model's folder)")
    args = script_args(p)
    t0 = time.monotonic()
    facts = {"model": args.model, "format": os.path.splitext(args.model)[1].lower(), "checker_version": CHECKER_VERSION,
             "blender": bpy.app.version_string, "blender_version": bpy.app.version_string, "errors": [],
             "import_ok": False}
    try:
        assert_version()
        os.makedirs(args.preview_dir, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="inspect_") as tmp_dir:
            inspect(args, facts, tmp_dir)
    except SystemExit:
        facts["errors"].append("Blender version check failed (exit 78), see the log")
        raise
    except Exception as exc:
        facts["errors"].append(f"fatal: {type(exc).__name__}: {exc}"[:400])
        raise
    finally:
        for a in facts.get("armatures") or []:
            for k in ("_hips", "_head", "_eyes"):
                a.pop(k, None)
        scripts = facts.setdefault("scripts", {})
        scripts["autoexec_fail"] = bool(bpy.app.autoexec_fail)
        if bpy.app.autoexec_fail:
            scripts["autoexec_fail_message"] = bpy.app.autoexec_fail_message
        facts["seconds"] = round(time.monotonic() - t0, 2)
        write_json(args.report, facts)
        log(f"inspected {args.model} in {facts['seconds']}s")


if __name__ == "__main__":
    main()

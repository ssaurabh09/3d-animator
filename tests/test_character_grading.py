"""Grading tiers (C§4.4) from facts.json + source.yaml."""

import copy

import pytest

from orchestrator import exitcodes
from orchestrator.character_check import exit_code, grade, speech_set

pytestmark = pytest.mark.unit

CFG = {"max_tris_warning": 300_000, "max_tris_fail": 2_000_000, "height_range_m": [0.3, 3.0],
       "tiers": {"a_min_speech": 10, "b_min_vrm": 4, "b_min_oculus": 5, "b_min_arkit_lip": 4, "b_min_cc": 5,
                 "b_min_face_bones": 10, "humanoid_min_slots": 14}}
CC0 = {"licence": "CC0", "title": "Boy", "url": "https://sketchfab.com/3d-models/boy", "author": "someone"}
ARKIT_SPEECH_10 = ["jawOpen", "mouthClose", "mouthFunnel", "mouthPucker", "mouthPressLeft", "mouthPressRight",
                   "mouthSmileLeft", "mouthSmileRight", "mouthStretchLeft", "mouthStretchRight"]
OCULUS_15 = ["sil", "PP", "FF", "TH", "DD", "kk", "CH", "SS", "nn", "RR", "aa", "E", "I", "O", "U"]


def tier(facts, source=CC0, cfg=CFG, **kw):
    return grade(facts, source, cfg, **kw)["final_tier"]


def with_face(f, *, arkit=None, lip=None, oculus=None, vrm=None, blink=True, brows=None):
    sk = copy.deepcopy(f["shape_keys"])
    if arkit is not None:
        sk["arkit"] = {"matched": arkit, "count": len(arkit), "lipsync_matched": lip if lip is not None else arkit,
                       "lipsync_count": len(lip if lip is not None else arkit)}
    if oculus is not None:
        sk["oculus"] = {"matched": oculus, "count": len(oculus)}
    if vrm is not None:
        sk["vrm_vowels"] = {"matched": vrm, "count": len(vrm)}
    sk["blink_keys"] = ["eyeBlinkLeft"] if blink else []
    if brows is not None:
        sk["brows"] = brows
    return dict(f, shape_keys=sk)


# --------------------------------------------------------------------------- tiers
def test_full_arkit_rigged_is_a(facts_factory):
    r = grade(facts_factory(), CC0, CFG)
    assert (r["final_tier"], r["technical_tier"]) == ("A", "A")


def test_checks_use_c1_shape(facts_factory):
    for c in grade(facts_factory(), CC0, CFG)["checks"]:
        assert set(c) == {"id", "status", "value", "threshold", "detail"}
        assert c["status"] in {"pass", "warn", "fail", "incomplete"}


def test_old_inspector_facts_still_grade(facts_factory):
    f = facts_factory()
    for key in ("blender_version", "checker_version", "orientation"):
        f.pop(key)
    f["blender"] = "5.2.5 LTS"
    f["mesh_stats"] = {"tris": 40_000}
    f["scripts"] = {"texts": 0, "auto_run_texts": [], "python_drivers": 0}
    f["armatures"][0].pop("brow_bones")
    sk = f["shape_keys"]
    sk.pop("brows"), sk.pop("static_ignored"), sk["arkit"].pop("lipsync_matched")
    sk["names_sample"] = list(sk["arkit"]["matched"])
    assert tier(f) == "A"


@pytest.mark.parametrize("lip,expect", [
    (ARKIT_SPEECH_10, "A"),
    ([k for k in ARKIT_SPEECH_10 if k != "mouthPucker"] + ["mouthRollLower", "mouthRollUpper"], "B"),  # no pucker
    (["mouthPressLeft", "mouthRollLower"] + [k for k in ARKIT_SPEECH_10 if "Press" not in k]
     + ["mouthLowerDownLeft", "mouthLowerDownRight"], "B"),          # neither press nor roll pair complete
    (ARKIT_SPEECH_10[:9], "B"),                                       # 9 keys < a_min_speech, still partial
    (["jawOpen", "mouthClose", "mouthFunnel", "mouthPucker", "mouthRollLower", "mouthRollUpper",
      "mouthSmileLeft", "mouthSmileRight", "mouthUpperUpLeft", "mouthUpperUpRight"], "A"),  # roll pair works too
    (["jawOpen", "mouthClose", "mouthFunnel"], "C"),                  # below b_min_arkit_lip, mouth-open key only
])
def test_arkit_speech_set(facts_factory, lip, expect):
    assert tier(with_face(facts_factory(), arkit=lip, lip=lip, brows={"arkit": 0, "named": 1})) == expect


def test_speech_set_counts_any_ten_keys_no_more():
    """The old grader passed any 10 ARKit-lip keys; the speech set needs the specific shapes (C§4.4)."""
    ten_without_close = [k for k in ARKIT_SPEECH_10 if k != "mouthClose"] + ["mouthUpperUpLeft"]
    assert speech_set([], ten_without_close) is None
    assert speech_set([], ARKIT_SPEECH_10) == "ARKit"
    assert speech_set([], ["mouthPress_L" if k == "mouthPressLeft" else k for k in ARKIT_SPEECH_10]) == "ARKit"


@pytest.mark.parametrize("oculus,expect", [
    (OCULUS_15, "A"),
    ([v for v in OCULUS_15 if v != "FF"], "B"),       # 14 visemes, no FF: partial only
    (["PP", "FF", "aa", "O", "U", "sil", "E", "I", "SS"], "B"),  # 9 < a_min_speech
    (["PP", "FF", "aa", "O"], "C"),
])
def test_oculus_speech_set(facts_factory, oculus, expect):
    assert tier(with_face(facts_factory(), arkit=[], lip=[], oculus=oculus, brows={"arkit": 0, "named": 1})) == expect


def test_a_needs_speech_blink_eyes_brows_and_interior(facts_factory):
    f = facts_factory()
    assert tier(with_face(f, blink=False, arkit=list(ARKIT_SPEECH_10), brows={"arkit": 0, "named": 0})) == "B"
    assert tier(with_face(f, brows={"arkit": 0, "named": 0})) == "B"
    assert tier(dict(f, mouth_interior=[])) == "B"
    no_eyes = dict(f, eye_parts=[], armatures=[dict(f["armatures"][0], eye_bones=[])])
    assert tier(no_eyes) == "B"
    r = grade(dict(f, mouth_interior=[]), CC0, CFG)
    assert "mouth interior" in next(c["detail"] for c in r["checks"] if c["id"] == "face")


@pytest.mark.parametrize("brows,brow_bones,expect", [
    ({"arkit": 2, "named": 2}, 0, "A"),
    ({"arkit": 0, "named": 1}, 0, "A"),     # a key named *brow*
    ({"arkit": 0, "named": 0}, 2, "A"),     # two brow bones
    ({"arkit": 0, "named": 0}, 1, "B"),
])
def test_brows(facts_factory, brows, brow_bones, expect):
    f = facts_factory()
    f = dict(with_face(f, brows=brows), armatures=[dict(f["armatures"][0], brow_bones=brow_bones)])
    assert tier(f) == expect


def test_vrm_vowels_is_b(facts_factory):
    f = with_face(facts_factory(), arkit=[], lip=[], vrm=["a", "i", "u", "e", "o"], brows={"arkit": 0, "named": 0})
    assert tier(f) == "B"


def test_no_face_is_c(facts_factory):
    f = with_face(facts_factory(), arkit=[], lip=[], blink=False, brows={"arkit": 0, "named": 0})
    f["shape_keys"]["mouth_open_key"] = None
    assert tier(f) == "C"


def test_thresholds_come_from_settings(facts_factory):
    f = with_face(facts_factory(), arkit=list(ARKIT_SPEECH_10))
    stricter = dict(CFG, tiers=dict(CFG["tiers"], a_min_speech=12))
    assert (tier(f), tier(f, cfg=stricter)) == ("A", "B")
    assert tier(facts_factory(), cfg=dict(CFG, max_tris_fail=30_000)) == "FAIL"


@pytest.mark.parametrize("score,skinned,expect", [(16, ["Body"], "A"), (14, ["Body"], "A"), (16, [], "B"),
                                                  (13, ["Body"], "C")])
def test_body_tiers(facts_factory, score, skinned, expect):
    f = facts_factory()
    arm = dict(f["armatures"][0], humanoid={"found": {}, "missing": ["hand.L"], "score": score, "max": 16},
               skinned_meshes=skinned)
    assert tier(dict(f, armatures=[arm])) == expect


def test_unrigged_caps_at_b_and_asks_for_mixamo(facts_factory):
    r = grade(facts_factory(armatures=[]), CC0, CFG)
    assert r["final_tier"] == "B"
    assert any("mixamo" in s.lower() for s in r["next_steps_user"])


# --------------------------------------------------------------------------- overrides
def test_render_level_triangles_fail(facts_factory):
    f = facts_factory(mesh_stats={"tris": 8_300_000, "tris_base": 65_024})
    r = grade(f, CC0, CFG)
    assert r["final_tier"] == "FAIL"
    assert "65,024 before modifiers" in next(c["detail"] for c in r["checks"] if c["id"] == "triangles")


def test_missing_textures_or_libraries_fail(facts_factory):
    tex = {"images": 4, "packed": 0, "missing_count": 2, "libraries_missing": []}
    assert tier(facts_factory(textures=tex)) == "FAIL"
    tex = {"images": 4, "packed": 4, "missing_count": 0, "libraries_missing": ["//lib.blend"]}
    assert tier(facts_factory(textures=tex)) == "FAIL"


def test_missing_image_not_used_by_character_only_warns(facts_factory):
    # e.g. a world HDRI left on the author's disk: the character itself is complete
    tex = {"images": 5, "packed": 4, "missing_count": 1, "missing_character_count": 0, "libraries_missing": []}
    assert tier(facts_factory(textures=tex)) == "A"
    tex["missing_character_count"] = 1
    assert tier(facts_factory(textures=tex)) == "FAIL"


def test_import_failure_and_no_meshes_fail(facts_factory):
    assert tier({"import_ok": False, "import_error": "boom"}) == "FAIL"
    assert tier(facts_factory(objects={"meshes": 0})) == "FAIL"


def test_blender_timeout_is_incomplete_not_fail(facts_factory):
    r = grade({}, CC0, CFG, incomplete="Blender timed out after 900s")
    assert (r["final_tier"], r["technical_tier"]) == ("INCOMPLETE", "INCOMPLETE")
    assert any(c["status"] == "incomplete" for c in r["checks"])
    # a denied licence is final whatever Blender did
    assert tier({}, {"licence": "CC-BY-NC-4.0"}, incomplete="crashed") == "FAIL"


def test_unmeasured_facts_are_incomplete(facts_factory):
    f = facts_factory()
    f.pop("textures")
    assert tier(f) == "INCOMPLETE"


def test_unknown_licence_is_pending_but_keeps_technical_tier(facts_factory):
    r = grade(facts_factory(), {}, CFG)
    assert (r["final_tier"], r["technical_tier"]) == ("PENDING", "A")


def test_cc_by_without_author_is_pending(facts_factory):
    src = {"licence": "CC-BY-4.0", "title": "Boy", "url": "https://sketchfab.com/3d-models/boy"}
    r = grade(facts_factory(), src, CFG)
    assert (r["final_tier"], r["licence"]["status"], r["credit_line"]) == ("PENDING", "unknown", None)
    assert any("author" in s for s in r["next_steps_user"])
    r = grade(facts_factory(), dict(src, author="someone"), CFG)
    assert r["final_tier"] == "A"
    assert r["credit_line"] == ('"Boy" by someone (https://sketchfab.com/3d-models/boy), licensed under CC-BY-4.0')


def test_license_spelling_and_denied(facts_factory):
    assert tier(facts_factory(), {"license": "CC0"}) == "A"
    assert tier(facts_factory(), {"licence": "CC-BY-NC"}) == "FAIL"
    assert tier(facts_factory(), dict(CC0, tags=["createdwithai"])) == "FAIL"


def test_invalid_source_yaml_is_pending(facts_factory):
    r = grade(facts_factory(), {}, CFG, source_problem="source.yaml is not valid YAML")
    assert r["final_tier"] == "PENDING"
    assert "YAML" in r["licence"]["reason"]


def test_lying_model_warns_orientation_not_scale(facts_factory):
    r = grade(facts_factory(orientation="lying", dimensions_m={"height": 0.27}), CC0, CFG)
    ids = {c["id"]: c["status"] for c in r["checks"]}
    assert ids.get("orientation") == "warn" and "scale" not in ids


def test_untrusted_content_is_reported(facts_factory):
    f = facts_factory(scripts={"texts": 2, "auto_run_texts": ["rig_ui.py"], "python_drivers": 9,
                               "python_drivers_complex": 3, "autoexec_fail": True, "linked_libraries": ["//lib.blend"],
                               "outside_paths": ["/Users/x/tex.png"]})
    r = grade(f, CC0, CFG)
    ids = {c["id"]: c for c in r["checks"]}
    assert ids["embedded_scripts"]["status"] == "warn" and "3 python-only driver" in ids["embedded_scripts"]["detail"]
    assert ids["outside_paths"]["status"] == "warn" and ids["linked_libraries"]["status"] == "warn"
    assert r["final_tier"] == "A"  # a warning at check time; certification fails on outside paths


def test_simple_expression_drivers_are_not_flagged(facts_factory):
    """Rain v4: 774 simple-expression drivers run under -Y, so they are not an untrusted-script warning."""
    f = facts_factory(scripts={"texts": 1, "auto_run_texts": [], "python_drivers": 774, "python_drivers_complex": 0})
    assert "embedded_scripts" not in {c["id"] for c in grade(f, CC0, CFG)["checks"]}


# --------------------------------------------------------------------------- exit codes (C§4.2)
@pytest.mark.parametrize("tiers,code", [
    ([], exitcodes.USAGE), (["A", "B", "C"], exitcodes.OK), (["A", "PENDING"], exitcodes.INVALID_INPUT),
    (["A", "FAIL"], exitcodes.QC_FAIL), (["INCOMPLETE"], exitcodes.QC_FAIL), (["PENDING", "FAIL"], exitcodes.QC_FAIL),
])
def test_check_character_exit_code(tiers, code):
    assert exit_code([{"final_tier": t} for t in tiers]) == code

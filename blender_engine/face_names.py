"""Face and body name lists for check-character detection (C§4.3).

No bpy import: the inspector (inside Blender) and the orchestrator (plain Python) both use this module.
Names are compared after norm(): lowercased, every non-alphanumeric removed (Unicode-aware, so Japanese
names such as まばたき survive).
"""

import re

ARKIT_52 = [
    "eyeBlinkLeft", "eyeLookDownLeft", "eyeLookInLeft", "eyeLookOutLeft", "eyeLookUpLeft", "eyeSquintLeft",
    "eyeWideLeft", "eyeBlinkRight", "eyeLookDownRight", "eyeLookInRight", "eyeLookOutRight", "eyeLookUpRight",
    "eyeSquintRight", "eyeWideRight", "jawForward", "jawLeft", "jawRight", "jawOpen", "mouthClose",
    "mouthFunnel", "mouthPucker", "mouthLeft", "mouthRight", "mouthSmileLeft", "mouthSmileRight",
    "mouthFrownLeft", "mouthFrownRight", "mouthDimpleLeft", "mouthDimpleRight", "mouthStretchLeft",
    "mouthStretchRight", "mouthRollLower", "mouthRollUpper", "mouthShrugLower", "mouthShrugUpper",
    "mouthPressLeft", "mouthPressRight", "mouthLowerDownLeft", "mouthLowerDownRight", "mouthUpperUpLeft",
    "mouthUpperUpRight", "browDownLeft", "browDownRight", "browInnerUp", "browOuterUpLeft", "browOuterUpRight",
    "cheekPuff", "cheekSquintLeft", "cheekSquintRight", "noseSneerLeft", "noseSneerRight", "tongueOut",
]
# ARKit-lip subset (16): the ARKit shapes that matter for speech.
ARKIT_LIPSYNC = [
    "jawOpen", "mouthClose", "mouthFunnel", "mouthPucker", "mouthSmileLeft", "mouthSmileRight",
    "mouthPressLeft", "mouthPressRight", "mouthRollLower", "mouthRollUpper", "mouthLowerDownLeft",
    "mouthLowerDownRight", "mouthUpperUpLeft", "mouthUpperUpRight", "mouthStretchLeft", "mouthStretchRight",
]
ARKIT_BROWS = ["browDownLeft", "browDownRight", "browInnerUp", "browOuterUpLeft", "browOuterUpRight"]

OCULUS_15 = ["sil", "PP", "FF", "TH", "DD", "kk", "CH", "SS", "nn", "RR", "aa", "E", "I", "O", "U"]
# Spec §7.5 character contract: every certified face provides exactly these channels.
FACE_CHANNELS = ([f"VIS_{v}" for v in OCULUS_15] + ["JAW_open", "BLINK_L", "BLINK_R", "BROW_up", "BROW_down"]
                 + [f"EMO_{e}" for e in ("neutral", "happy", "sad", "angry", "surprised", "scared")])
OCULUS_ALIAS = {"ih": "I", "oh": "O", "ou": "U"}
OCULUS_RE = re.compile(r"(?:^|[^a-z])(?:viseme|v)[_.\s-]?(sil|pp|ff|th|dd|kk|ch|ss|nn|rr|aa|ih|oh|ou|e|i|o|u)$")

VRM1_VOWELS = {"aa": "a", "ih": "i", "ou": "u", "ee": "e", "oh": "o"}  # VRM 1.0 expression names
JP_VOWELS = {"あ": "a", "い": "i", "う": "u", "え": "e", "お": "o"}
VRM_VOWEL_RE = re.compile(r"(?:mth|mouth|vrm|blendshape|vowel)[_.\s-]*([aiueo])$")

CC_VISEMES = ["V_Open", "V_Explosive", "V_Dental_Lip", "V_Tight_O", "V_Tight", "V_Wide", "V_Affricate",
              "V_Lip_Open"]

BLINK_HINTS = ("blink", "eyeclose", "eyesclosed", "closeeye", "まばたき")
EXPRESSION_HINTS = ("smile", "happy", "joy", "fun", "sad", "sorrow", "angry", "anger", "surprise", "frown")
MOUTH_OPEN_HINTS = ("mouthopen", "openmouth")
INTERIOR_HINTS = ("teeth", "tooth", "tongue", "gum", "mouthinner", "innermouth", "oralcavity")
EYE_PART_HINTS = ("eyeball", "iris", "pupil", "cornea", "sclera")
EYE_RE = re.compile(r"eye(?!brow|lash|lid)")

# Speech set (C§4.4): Oculus >= a_min_speech including these, or ARKit-lip >= a_min_speech including
# ARKIT_SPEECH_REQUIRED and one of the ARKIT_SPEECH_EITHER pairs.
OCULUS_SPEECH_REQUIRED = ("PP", "FF", "aa", "O", "U")
ARKIT_SPEECH_REQUIRED = ("jawOpen", "mouthClose", "mouthFunnel", "mouthPucker")
ARKIT_SPEECH_EITHER = (("mouthPressLeft", "mouthPressRight"), ("mouthRollLower", "mouthRollUpper"))

_NON_ALNUM = re.compile(r"[\W_]+")


def norm(s: str) -> str:
    """Lowercase and drop every non-alphanumeric character (Unicode letters and digits are kept)."""
    return _NON_ALNUM.sub("", s.lower())


def _arkit_forms(name: str) -> tuple:
    t = norm(name)
    if t.endswith("left"):
        return t, t[:-4] + "l"
    if t.endswith("right"):
        return t, t[:-5] + "r"
    return (t,)


_ARKIT_FORMS = {n: _arkit_forms(n) for n in ARKIT_52}


def arkit_name(key: str):
    """Canonical ARKit name a key matches (its normalised name ends with it; Left/Right also as L/R)."""
    k = norm(key)
    hits = [n for n, forms in _ARKIT_FORMS.items() if any(k.endswith(f) for f in forms)]
    return max(hits, key=len) if hits else None  # longest wins: 'mouthSmileLeft' over 'mouthLeft'


def oculus_name(key: str):
    m = OCULUS_RE.search(key.lower().strip())
    if not m:
        return None
    tok = m.group(1)
    return next((o for o in OCULUS_15 if o.lower() == tok), OCULUS_ALIAS.get(tok))


def vrm_vowel(key: str):
    """'a', 'i', 'u', 'e' or 'o' for VRM 0.x/1.0, VRoid Fcl_MTH_*, MMD あいうえお and *mouth_a style names."""
    low = key.lower().strip()
    if low in ("a", "i", "u", "e", "o"):
        return low
    if low in VRM1_VOWELS:
        return VRM1_VOWELS[low]
    if low in JP_VOWELS:
        return JP_VOWELS[low]
    m = VRM_VOWEL_RE.search(low)
    return m.group(1) if m else None


_CC = {norm(n): n for n in CC_VISEMES}


def cc_viseme(key: str):
    return _CC.get(norm(key))


def is_blink(key: str) -> bool:
    k = norm(key)
    return any(h in k for h in BLINK_HINTS)


def is_brow(name: str) -> bool:
    return "brow" in norm(name)


def is_expression(key: str) -> bool:
    k = norm(key)
    return any(h in k for h in EXPRESSION_HINTS)


def is_interior(name: str) -> bool:
    k = norm(name)
    return any(h in k for h in INTERIOR_HINTS)


def is_eye_part(name: str) -> bool:
    """Eyeball/iris/pupil/cornea/sclera, or 'eye' not followed by brow, lash or lid."""
    k = norm(name)
    return any(h in k for h in EYE_PART_HINTS) or bool(EYE_RE.search(k))


def speech_set(oculus_matched, arkit_lip_matched, a_min_speech: int = 10):
    """'oculus', 'arkit' or None: which complete speech set the matched (moving) keys form (C§4.4)."""
    ocu = set(oculus_matched or ())
    if len(ocu) >= a_min_speech and all(n in ocu for n in OCULUS_SPEECH_REQUIRED):
        return "oculus"
    ark = set(arkit_lip_matched or ())
    if (len(ark) >= a_min_speech and all(n in ark for n in ARKIT_SPEECH_REQUIRED)
            and any(all(n in ark for n in pair) for pair in ARKIT_SPEECH_EITHER)):
        return "arkit"
    return None

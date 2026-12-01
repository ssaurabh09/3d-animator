"""Licence gate (spec v2 §11): closed allowlist, deny restrictive wording, everything else unknown."""

import pytest

from orchestrator.licences import check_source, classify, credit_line, denied_terms, normalise

pytestmark = pytest.mark.unit

SKETCHFAB = "https://sketchfab.com/3d-models/boy-123"
FAB = "https://www.fab.com/listings/abc"
CGTRADER = "https://www.cgtrader.com/free-3d-models/character/boy"
BLENDERKIT = "https://www.blenderkit.com/asset-gallery-detail/abc/"
TURBOSQUID = "https://www.turbosquid.com/3d-models/boy-123"

# Every string here must never be usable for a monetized video.
DENIED = [
    "Royalty Free - educational use only",
    "Royalty free, not for commercial use",
    "Royalty-free, no commercial use",
    "Royalty Free (private use only)",
    "Royalty Free for use in Unreal Engine projects only",
    "Royalty Free - no redistribution, no YouTube",
    "Royalty Free (Non‑Commercial)",                       # U+2011 non-breaking hyphen
    "Creative Commons Attribution‑NonCommercial‑ShareAlike 4.0 (non‑commercial)",
    "Creative Commons Attribution–Non‑Commercial 4.0",  # en dash + U+2011
    "CC Attribution‑Non‑Commercial",
    "CC BY‑NC 4.0",
    "Creative Commons Namensnennung - Nicht kommerziell, mit Namensnennung",  # German 'mit' is not MIT
    "CC BY 4.0 for the textures; model itself: commercial use not permitted",
    "Public domain textures, model © author, do not sell or monetize",
    "Free for non­commercial use (CC BY)",                 # U+00AD soft hyphen
    "CC-BY-NC4.0", "CCBYNC", "CC BY-NC", "Attribution-NonCommercial 4.0 International",
    "MIT (Media Lab) - non-profit only",
    "Royalty Free Editorial", "RF - Editorial Uses Only",
    "CC-BY-NC-4.0", "CC BY-NC-SA", "CC-BY-ND", "CC-BY-SA 4.0", "CC BY NC 4.0", "Free for non commercial use",
    "CC Attribution-NonCommercial", "CC Attribution-NonCommercial-ShareAlike", "CC Attribution-NonCommercial-NoDerivs",
    "CC Attribution-ShareAlike", "CC Attribution-NoDerivs", "Editorial", "Editorial use only",
    "Royalty Free (editorial only)", "Personal use", "Fab Personal License", "For personal use only",
]

# (label, url) pairs that are on the allowlist.
ALLOWED = [
    ("CC0", None), ("CC0 1.0", None), ("CC-0", None), ("CC0 Public Domain", None), ("CC0 1.0 Universal", None),
    ("CC0 1.0 Universal (CC0 1.0) Public Domain Dedication", None), ("Ｃｃ０", None),  # fullwidth
    ("Creative Commons Zero", None),
    ("CC-BY-4.0", None), ("CC BY 4.0", None), ("CC‐BY‐4.0", None), ("CC BY 3.0", None), ("ccby4.0", None),
    ("CC Attribution 4.0", None), ("Attribution 4.0 International (CC BY 4.0)", None),
    ("Creative Commons Attribution 4.0 International License", None),
    ("CC Attribution", SKETCHFAB), ("Creative Commons - Attribution", SKETCHFAB), ("CC BY", SKETCHFAB),
    ("Free Standard", SKETCHFAB), ("Standard", SKETCHFAB), ("Fab Standard License", FAB), ("Standard License", FAB),
    ("Royalty Free License", CGTRADER), ("Royalty Free No Ai License", CGTRADER), ("Royalty Free", BLENDERKIT),
    ("BlenderKit Royalty-Free", BLENDERKIT), ("Royalty-Free", "cgtrader.com/x"),
    ("TurboSquid 3D Model License", TURBOSQUID), ("TurboSquid Standard License", TURBOSQUID),
    ("3D Model License", TURBOSQUID),
    ("Quaternius", "https://quaternius.com/packs/ultimatemodularwomen.html"),
]

UNKNOWN = [
    ("", None), (None, None), ("TODO", None), ("?", None), ("Free to use", None), ("Public Domain", None),
    ("Not CC0 - all uses require a paid licence", None),
    ("Free for personal and commercial use", None),                      # not denied, but not a known label
    ("Royalty Free. Copyright 2024 Studio X. All rights reserved.", None),
    ("CC BY 4.0 - made in USA", None),
    ("MIT", None), ("Apache-2.0", None), ("BSD 3-Clause", None),        # code licences are not asset licences
    ("CC BY 2.0", None), ("CC-BY-2.5", None), ("CC BY 1.0", None),
    ("Standard", None), ("Standard", "https://example.com/x"),
    ("CC Attribution", None), ("CC Attribution", "https://example.com/m"),  # unversioned: Sketchfab only
    ("Creative Commons Attribution", None),
    ("Royalty Free", None), ("Royalty Free", SKETCHFAB), ("Royalty Free", "https://evilcgtrader.com/x"),
    ("Royalty Free", "https://cgtrader.com.evil.io/x"), ("RF", "https://example.com"),
    ("Quaternius", "https://example.com/quaternius-pack"), ("3D Model License", CGTRADER),
]


@pytest.mark.parametrize("text", DENIED)
def test_denied(text):
    assert classify(text, SKETCHFAB).status == "deny"


@pytest.mark.parametrize("text,url", ALLOWED)
def test_allowed(text, url):
    v = classify(text, url)
    assert v.status == "allow", v.reason


@pytest.mark.parametrize("text,url", UNKNOWN)
def test_unknown(text, url):
    v = classify(text, url)
    assert v.status == "unknown", v.reason
    assert v.fix  # the user always gets a next step


def test_normalise_folds_dashes_and_invisible_characters():
    assert normalise("CC BY‑NC­​ 4.0") == "cc by-nc 4.0"
    assert normalise("ＣＣ０") == "cc0"


def test_canonical_names_and_attribution():
    v = classify("CC Attribution", SKETCHFAB)
    assert (v.canonical, v.attribution_required) == ("CC-BY-4.0", True)
    assert classify("CC BY 3.0").canonical == "CC-BY-3.0"
    assert not classify("CC0").attribution_required
    assert classify("Free Standard", SKETCHFAB).canonical == "Sketchfab Standard"
    assert classify("Standard License", FAB).canonical == "Fab Standard"
    assert classify("Royalty Free No Ai License", CGTRADER).canonical == "Royalty-Free"


def test_mit_is_not_an_asset_licence():
    assert "code licence" in classify("MIT").reason


@pytest.mark.parametrize("source,hit", [
    ({"title": "Meshy AI boy"}, "meshy"),
    ({"title": "Spider-Man suit"}, "spider-man"),
    ({"title": "Spiderman"}, "spider-man"),
    ({"title": "Boy", "tags": ["AI-Generated"]}, "ai-generated"),
    ({"title": "Boy", "tags": ["created with AI"]}, "createdwithai"),
    ({"title": "Boy", "tags": "fan art, cartoon"}, "fanart"),
    ({"title": "Chhota Bheem rig"}, "chhota bheem"),
    ({"title": "Old man", "tags": ["pixar style"]}, "pixar"),
])
def test_denied_tags_and_ip_terms(source, hit):
    assert hit in denied_terms(source)
    v = check_source(dict(source, licence="CC0"))
    assert v.status == "deny" and hit in v.reason


def test_innocent_words_are_not_denied():
    assert denied_terms({"title": "Tripod stand and camera", "tags": ["stylized", "tripod"]}) == []
    assert denied_terms({"title": "Marvelous Designer dress"}) == []


def test_check_source_cc_by_needs_title_author_url():
    v = check_source({"licence": "CC-BY-4.0", "title": "Boy"})
    assert v.status == "unknown" and "author" in v.reason and "url" in v.reason
    full = {"licence": "CC-BY-4.0", "title": "Boy", "author": "a", "url": SKETCHFAB}
    assert check_source(full).status == "allow"
    assert check_source({"license": "CC0"}).status == "allow"  # US spelling


def test_credit_line_format():
    src = {"title": "Boy", "author": "someone", "url": SKETCHFAB, "licence": "CC Attribution"}
    v = check_source(src)
    assert credit_line(src, v) == f'"Boy" by someone ({SKETCHFAB}), licensed under CC-BY-4.0'
    assert credit_line({"licence": "CC0"}, classify("CC0")) is None

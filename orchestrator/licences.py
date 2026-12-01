"""Asset licence gate for monetized YouTube use (spec v2 §11).

Closed allowlist: a licence is allowed only when its whole normalised label is a known commercial label
(CC0, CC-BY 3.0/4.0, store Royalty-Free/Standard from the right host). Restrictive wording is denied;
everything else is 'unknown' (PENDING), which the pipeline treats as denied.
"""

from __future__ import annotations

import functools
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from . import exitcodes
from .exitcodes import StageError
from .settings import REPO_ROOT

RULES_FILE = REPO_ROOT / "config" / "licences.yaml"

_INVISIBLE = re.compile("[­​-‍⁠﻿]")          # soft hyphen, zero-width chars
_DASHES = re.compile("[‐-―⁃−﹘﹣－]")  # every dash variant -> "-"
PLACEHOLDERS = {"", "?", "-", "unknown", "todo", "tbd", "n/a", "none", "fill me", "<fill me>"}

# Searched in the normalised text. Checked before the allowlist: any match denies.
DENY = [
    (r"\bnc\b|by-?nc|ccbync|non[\s-]?commercial|nicht[\s-]*kommerziell", "non-commercial"),
    (r"\b(?:not|no|without)\b[^.;,]{0,25}\bcommercial|commercial\s+use\s+(?:is\s+)?(?:not|prohibited|forbidden)",
     "commercial use not allowed"),
    (r"\bnd\b|by-?nd|ccbynd|no[\s-]?deriv|keine\s+bearbeitung", "no-derivatives (we must modify assets)"),
    (r"\bsa\b|by-?sa|ccbysa|share[\s-]?alike|gleichen\s+bedingungen", "share-alike (excluded by studio policy)"),
    (r"editorial", "editorial-only"),
    (r"^(?!.*\bcommercial\b).*\bpersonal\b", "personal use only"),
    (r"\beducation(?:al)?\b|\bacademic\b|\bprivate\s+use\b|non-?profit|\bresearch\b|\bevaluation\b",
     "education/private/research use only"),
    (r"\bdo\s+not\s+(?:sell|monetiz|use)|\bno\s+(?:monetiz|youtube|videos?\b)|\bnot\s+for\s+(?:sale|resale|monetiz)",
     "use restricted (no selling/monetizing)"),
    (r"\bonly\b", "restricted to a named use ('... only')"),
]

_LIC = r"(?: licen[cs]e)?"
_CC0 = (r"(?:(?:creative commons )?cc ?0|cc zero|creative commons zero)(?: 1\.0)?(?: universal)?(?: cc ?0 1\.0)?"
        r"(?: public domain(?: dedication)?)?" + _LIC + r"|public domain(?: dedication)? cc ?0(?: 1\.0)?")
_BY = r"(?:cc ?by|creative commons by|creative commons attribution|cc attribution|attribution)"
_SKETCHFAB = ("sketchfab.com",)
# (fullmatch pattern over the label key, canonical, attribution required, hosts the url must be on or None)
ALLOW = [
    (_CC0, "CC0", False, None),
    (_BY + r" ?(?P<ver>\d(?:\.\d)?)(?: international| unported| generic)?(?: cc ?by ?(?P=ver))?" + _LIC,
     "CC-BY", True, None),
    (_BY + _LIC, "CC-BY-4.0", True, _SKETCHFAB),  # unversioned: Sketchfab's label for CC BY 4.0
    (r"(?:(?:blenderkit|cgtrader|turbosquid|fab) )?(?:royalty ?free|rf)(?: no ai)?" + _LIC, "Royalty-Free", False,
     "rf"),
    (r"(?:(?:sketchfab|fab|turbosquid|cgtrader) )?(?:free )?standard(?: 3d model)?" + _LIC, "Standard", False,
     "rf+sketchfab"),
    (r"(?:turbosquid )?(?:standard )?3d model" + _LIC, "TurboSquid Standard", False, ("turbosquid.com",)),
    (r"quaternius(?: cc ?0)?" + _LIC, "CC0 (Quaternius)", False, ("quaternius.com", "quaternius.itch.io")),
]
CODE_LICENCES = r"(?:mit|apache(?: 2(?:\.0)?)?|bsd(?: \d clause)?|l?gpl(?: ?v?\d(?:\.\d)?)?)(?: licen[cs]e)?"


@dataclass
class LicenceVerdict:
    status: str            # allow | deny | unknown
    canonical: str
    reason: str
    attribution_required: bool = False
    fix: str = ""          # what the user should do, when there is something to do


def normalise(text) -> str:
    """NFKC, invisible characters removed, dashes folded to '-', whitespace collapsed, lowercase."""
    t = unicodedata.normalize("NFKC", str(text or ""))
    t = _DASHES.sub("-", _INVISIBLE.sub("", t))
    return re.sub(r"\s+", " ", t).strip().lower()


def _label_key(t: str) -> str:
    """Normalised text reduced to words and version numbers: 'CC-BY-4.0.' -> 'cc by 4.0'."""
    key = re.sub(r"[^a-z0-9.]+", " ", t)
    key = re.sub(r"(?<![0-9])\.|\.(?![0-9])", " ", key)
    return re.sub(r"\s+", " ", key).strip()


@functools.lru_cache(maxsize=4)
def load_rules(path: Path = RULES_FILE) -> dict:
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise StageError(f"Cannot read licence rules {path}: {exc}", exitcodes.CONFIG) from exc
    for key in ("rf_hosts", "denied_ip_terms", "denied_tags"):
        if not isinstance(data.get(key), list):
            raise StageError(f"{path}: '{key}' must be a list", exitcodes.CONFIG)
    return data


def url_host(url) -> str:
    u = str(url or "").strip()
    if u and "://" not in u:
        u = "https://" + u
    try:
        host = (urlsplit(u).hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def _on_hosts(host: str, hosts) -> bool:
    return any(host == h or host.endswith("." + h) for h in hosts)


def classify(text, url=None, rules: dict | None = None) -> LicenceVerdict:
    """Classify the licence label exactly as written on the download page."""
    original = str(text or "").strip()
    t = normalise(text)
    if t in PLACEHOLDERS:
        return LicenceVerdict("unknown", "", "licence not filled in source.yaml",
                              fix="Copy the licence exactly as shown on the download page into source.yaml.")
    for pat, why in DENY:
        if re.search(pat, t):
            return LicenceVerdict("deny", original, why)
    key = _label_key(t)
    host = url_host(url)
    for pat, canon, attrib, hosts in ALLOW:
        m = re.fullmatch(pat, key)
        if not m:
            continue
        ver = m.groupdict().get("ver")
        if ver is not None:
            if ver.split(".")[0] not in {"3", "4"}:
                return LicenceVerdict("unknown", original, f"CC-BY {ver} is not allowlisted (3.0/4.0 only)",
                                      fix="Find a CC-BY 3.0/4.0 or CC0 version, or check the terms manually.")
            canon = f"CC-BY-{ver.split('.')[0]}.0"
        if hosts is not None:
            rules = rules or load_rules()
            allowed = {"rf": tuple(rules["rf_hosts"]),
                       "rf+sketchfab": tuple(rules["rf_hosts"]) + _SKETCHFAB}.get(hosts, hosts)
            if not _on_hosts(host, allowed):
                return LicenceVerdict(
                    "unknown", original,
                    f"'{original}' counts only for downloads from {', '.join(allowed)} (url host: {host or 'none'})",
                    fix="Set url to the page you downloaded from; if it is another site, check its terms manually.")
            if canon == "Standard":
                site = "Sketchfab" if _on_hosts(host, _SKETCHFAB) else host.split(".")[-2].capitalize()
                canon = {"Turbosquid": "TurboSquid", "Cgtrader": "CGTrader", "Blenderkit": "BlenderKit"}.get(
                    site, site) + " Standard"
        return LicenceVerdict("allow", canon, "commercial use allowed", attrib)
    if re.fullmatch(CODE_LICENCES, key):
        return LicenceVerdict("unknown", original, "MIT/Apache/BSD/GPL are code licences, not valid for assets",
                              fix="Check the page: art assets need CC0, CC-BY 3.0/4.0 or a store Royalty-Free licence.")
    return LicenceVerdict("unknown", original, "licence not on the allowlist - check the terms manually",
                          fix="Write the licence exactly as the page shows it (e.g. CC0, CC-BY-4.0, Royalty Free).")


def _grams(text) -> set[str]:
    """Words of `text` plus adjacent pairs and triples joined without spaces ('spider man' -> 'spiderman')."""
    words = re.findall(r"[a-z0-9]+", normalise(text))
    return {"".join(words[i:i + n]) for n in (1, 2, 3) for i in range(len(words) - n + 1)}


def _compact(text) -> str:
    return re.sub(r"[^a-z0-9]+", "", normalise(text))


def denied_terms(source: dict, rules: dict | None = None) -> list[str]:
    """denied_tags / denied_ip_terms found in the title or tags."""
    rules = rules or load_rules()
    tags = source.get("tags") or []
    if isinstance(tags, str):
        tags = re.split(r"[,;]", tags)
    tags = [str(t) for t in tags if t is not None]
    ip_terms = {_compact(t): str(t) for t in rules["denied_ip_terms"]}
    bad_tags = {_compact(t): str(t) for t in rules["denied_tags"]}
    hits = []
    title_grams = _grams(source.get("title"))
    for c, term in ip_terms.items():
        if c in title_grams or any(c in _grams(tag) for tag in tags):
            hits.append(term)
    for c, term in bad_tags.items():
        if c in title_grams or any(_compact(tag) == c for tag in tags):
            hits.append(term)
    return hits


def source_licence_text(source: dict):
    """The licence as written in source.yaml ('licence' or the US spelling 'license')."""
    return source.get("licence") if source.get("licence") not in (None, "") else source.get("license")


def check_source(source: dict, rules: dict | None = None) -> LicenceVerdict:
    """Full licence gate for a source.yaml: denied tags/IP terms, the licence label, CC-BY credit fields."""
    hits = denied_terms(source, rules)
    if hits:
        return LicenceVerdict("deny", str(source_licence_text(source) or ""),
                              f"title/tags contain denied terms: {', '.join(hits)} (AI, fan-art or franchise IP)")
    v = classify(source_licence_text(source), source.get("url"), rules)
    if v.status == "allow" and v.attribution_required:
        missing = [k for k in ("title", "author", "url") if not str(source.get(k) or "").strip()]
        if missing:
            fields = ", ".join(missing)
            return LicenceVerdict("unknown", v.canonical, f"{v.canonical} needs {fields} for the credit line", True,
                                  fix=f"Fill in {fields} in source.yaml (needed for the CC-BY credit).")
    return v


def credit_line(source: dict, verdict: LicenceVerdict) -> str | None:
    """Spec §11 credit: "<Title>" by <Author> (<URL>), licensed under <Licence>."""
    if verdict.status != "allow" or not verdict.attribution_required:
        return None
    return (f"\"{source.get('title')}\" by {source.get('author')} ({source.get('url')}), "
            f"licensed under {verdict.canonical}")

"""Known-text Hindi lip-sync maths (spec §4.6, C§3.3). Pure stdlib, so it is unit-tested from the core venv.

Steps: normalize text to the aligner's character vocabulary -> CTC Viterbi forced alignment (character spans) ->
per-character phones with schwa deletion -> Oculus-15 visemes -> coarticulated curves at 100 Hz -> 24 fps with a
1-frame lead, plus a JAW_open channel = openness x (0.6 + 0.4 x RMS).
"""

from __future__ import annotations

import math
import unicodedata

VISEMES = ["sil", "PP", "FF", "TH", "DD", "kk", "CH", "SS", "nn", "RR", "aa", "E", "I", "O", "U"]
NUKTA_SPLIT = {chr(c): unicodedata.normalize("NFD", chr(c)) for c in range(0x0958, 0x0960)}  # क़ -> क + ़
HALANT, NUKTA, WORD = "्", "़", "|"

# IPA phone -> viseme. Longest match first; aspiration/length marks are stripped before lookup.
PHONE_VISEME = {
    "p": "PP", "b": "PP", "m": "PP",
    "f": "FF", "v": "FF", "ʋ": "FF",
    "θ": "TH", "ð": "TH",
    "t": "DD", "d": "DD", "ʈ": "DD", "ɖ": "DD", "ɽ": "DD",
    "n": "nn", "ɳ": "nn", "l": "nn", "ŋ": "kk",
    "k": "kk", "g": "kk", "ɡ": "kk", "x": "kk", "ɣ": "kk", "q": "kk", "ɦ": "kk", "h": "kk",
    "t͡ʃ": "CH", "d͡ʒ": "CH", "ʃ": "CH", "ʂ": "CH", "ʒ": "CH", "j": "CH", "ɲ": "CH",
    "s": "SS", "z": "SS",
    "r": "RR", "ɾ": "RR", "r̩": "RR",
    "ə": "aa", "a": "aa", "ɑ": "aa",
    "i": "I", "ɪ": "I", "e": "E", "ɛ": "E", "æ": "E", "o": "O", "ɔ": "O", "u": "U", "ʊ": "U",
}
STRIP = "ːʰʱ̃ʲ"  # length, aspiration, nasalization: same mouth shape
OPENNESS = {"sil": 0.0, "PP": 0.0, "FF": 0.1, "TH": 0.2, "DD": 0.25, "kk": 0.3, "CH": 0.2, "SS": 0.1, "nn": 0.2,
            "RR": 0.3, "aa": 1.0, "E": 0.6, "I": 0.35, "O": 0.7, "U": 0.35}
VOWELS = {"aa", "E", "I", "O", "U"}


# --------------------------------------------------------------------------- text
def normalize_text(text: str, vocab: set[str]) -> tuple[list[str], list[str]]:
    """(characters with '|' between words, dropped characters). Nukta letters are split as in the model vocab."""
    text = unicodedata.normalize("NFC", text)
    chars: list[str] = []
    dropped: list[str] = []
    for ch in "".join(NUKTA_SPLIT.get(c, c) for c in text):
        if ch.isspace() or ch in "-–—":
            if chars and chars[-1] != WORD:
                chars.append(WORD)
        elif ch in vocab:
            chars.append(ch)
        elif not unicodedata.category(ch).startswith("P"):
            dropped.append(ch)
    while chars and chars[-1] == WORD:
        chars.pop()
    return chars, dropped


def words_of(chars: list[str]) -> list[str]:
    return "".join(chars).split(WORD)


# --------------------------------------------------------------------------- alignment
def ctc_align(logp: list[list[float]], targets: list[int], blank: int) -> list[tuple[int, int, float]]:
    """CTC Viterbi forced alignment. logp: T x V log-probabilities. Returns (first_frame, last_frame, mean logp) per
    target token. Raises ValueError when the audio is too short for the text."""
    T, S = len(logp), 2 * len(targets) + 1
    if not targets or T < len(targets):
        raise ValueError(f"{T} frames cannot hold {len(targets)} tokens")
    ext = [blank if s % 2 == 0 else targets[s // 2] for s in range(S)]
    neg = -math.inf
    score = [neg] * S
    score[0], score[1] = logp[0][ext[0]], logp[0][ext[1]]
    back = [[0] * S for _ in range(T)]
    for t in range(1, T):
        new = [neg] * S
        row = logp[t]
        for s in range(S):
            best, arg = score[s], s
            if s >= 1 and score[s - 1] > best:
                best, arg = score[s - 1], s - 1
            if s >= 2 and ext[s] != blank and ext[s] != ext[s - 2] and score[s - 2] > best:
                best, arg = score[s - 2], s - 2
            if best > neg:
                new[s] = best + row[ext[s]]
                back[t][s] = arg
        score = new
    s = S - 1 if score[S - 1] >= score[S - 2] else S - 2
    path = [0] * T
    for t in range(T - 1, -1, -1):
        path[t] = s
        s = back[t][s]
    spans: list[list] = [[None, None, 0.0, 0] for _ in targets]
    for t, s in enumerate(path):
        if s % 2:
            sp = spans[s // 2]
            sp[0] = t if sp[0] is None else sp[0]
            sp[1] = t
            sp[2] += logp[t][ext[s]]
            sp[3] += 1
    return [(a, b, tot / n) for a, b, tot, n in spans]


# --------------------------------------------------------------------------- phones
def resolve_schwa(tuples: list[tuple[str, str]], spoken: str) -> list[tuple[str, str]]:
    """Drop the inherent 'ə' that epitran's per-grapheme tuples keep but its word transliteration deletes."""
    out, cur = [], 0
    for graph, ph in tuples:
        ph = ph.replace("<ons>", "")  # epitran's marker for a word-initial independent vowel
        if ph == "N":  # anusvara: the nasal actually spoken here (m before p/b, n before t/d, ...) or vowel nasality
            nasal = spoken[cur] if cur < len(spoken) and spoken[cur] in "mnŋɲɳ" else ""
            cur += len(nasal)
            out.append((graph, nasal))
            continue
        if ph in (HALANT, ""):
            out.append((graph, ""))
            continue
        if ph.endswith("ə") and len(ph) > 1:
            cons = ph[:-1]
            if spoken.startswith(cons, cur):
                cur += len(cons)
                if spoken.startswith("ə", cur):
                    cur += 1
                    out.append((graph, ph))
                else:
                    out.append((graph, cons))
                continue
        if spoken.startswith(ph, cur):
            cur += len(ph)
        out.append((graph, ph))
    return out


def split_phones(ph: str) -> list[str]:
    """IPA string -> phones (affricates and syllabic r kept whole; modifier marks attached)."""
    phones: list[str] = []
    i = 0
    while i < len(ph):
        for unit in ("t͡ʃ", "d͡ʒ", "r̩"):
            if ph.startswith(unit, i):
                phones.append(unit)
                i += len(unit)
                break
        else:
            if ph[i] in STRIP or unicodedata.combining(ph[i]):
                if phones:
                    phones[-1] += ph[i]
            else:
                phones.append(ph[i])
            i += 1
    return phones


def viseme_of(phone: str) -> str | None:
    base = "".join(c for c in phone if c not in STRIP)
    return PHONE_VISEME.get(base) or PHONE_VISEME.get(base[:1])


# --------------------------------------------------------------------------- timing and curves
def word_end_frame(last_frame: int, next_start: int | None, cap_frames: int, total_frames: int) -> int:
    """CTC marks onsets only: a word lasts until the next word starts (or the audio ends), at most cap_frames after
    its last character, so real pauses still return to silence."""
    limit = next_start if next_start is not None else total_frames
    return max(last_frame + 1, min(limit, last_frame + 1 + cap_frames))


def phone_segments(word_chars: list[tuple[str, int, int]], graph_phones: list[tuple[str, str]],
                   frame_s: float, end: int | None = None) -> list[tuple[str, float, float]]:
    """(viseme, start_s, end_s) per phone. word_chars: (char, first, last frame) for one word's aligned characters,
    in the same order as epitran's graphemes (a nukta letter is two aligned characters but one grapheme). `end` is the
    word's end frame (see word_end_frame); default: one frame after its last character."""
    starts = [first for ch, first, _ in word_chars if ch != NUKTA]
    end = end if end is not None else word_chars[-1][2] + 1
    if len(starts) != len(graph_phones):  # epitran split the word differently: spread its phones over the word
        phones = [p for _, ph in graph_phones for p in split_phones(ph) if viseme_of(p)]
        t0, step = starts[0] * frame_s, (end - starts[0]) * frame_s / max(1, len(phones))
        return [(viseme_of(p), t0 + i * step, t0 + (i + 1) * step) for i, p in enumerate(phones)]
    segs = []
    for k, (_, ph) in enumerate(graph_phones):
        t0 = starts[k] * frame_s
        t1 = (starts[k + 1] if k + 1 < len(starts) else end) * frame_s
        phones = [p for p in split_phones(ph) if viseme_of(p)]
        if not phones:
            continue
        if len(phones) == 2 and viseme_of(phones[1]) in VOWELS:  # consonant + vowel: give the vowel more time
            cut = t0 + 0.4 * (t1 - t0)
            segs += [(viseme_of(phones[0]), t0, cut), (viseme_of(phones[1]), cut, t1)]
        else:
            step = (t1 - t0) / len(phones)
            segs += [(viseme_of(p), t0 + i * step, t0 + (i + 1) * step) for i, p in enumerate(phones)]
    return segs


def viseme_curves(segs: list[tuple[str, float, float]], duration_s: float, hz: int = 100,
                  blend_s: float = 0.06, pp_blend_s: float = 0.03) -> dict[str, list[float]]:
    """Smoothstep coarticulation, normalized to sum 1 per sample; 'sil' fills gaps; PP stays crisp and peaks >= 0.9."""
    n = max(1, round(duration_s * hz))
    curves = {v: [0.0] * n for v in VISEMES}
    for v, a, b in segs:
        c, half = (a + b) / 2, (b - a) / 2
        reach = half + (pp_blend_s if v == "PP" else blend_s)
        for i in range(max(0, int((c - reach) * hz)), min(n, int((c + reach) * hz) + 2)):
            x = 1 - abs(i / hz - c) / reach
            if x > 0:
                curves[v][i] += x * x * (3 - 2 * x)
    for i in range(n):
        tot = sum(curves[v][i] for v in VISEMES if v != "sil")
        curves["sil"][i] = max(0.0, 1 - tot)
        tot = max(1.0, tot + curves["sil"][i])
        for v in VISEMES:
            curves[v][i] /= tot
    for v, a, b in segs:  # spec §4.6: bilabials reach >= 0.9 for at least a frame
        if v == "PP":
            i = min(n - 1, round((a + b) / 2 * hz))
            if curves["PP"][i] < 0.9:
                rest = sum(curves[u][i] for u in VISEMES if u != "PP") or 1.0
                for u in VISEMES:
                    curves[u][i] = 0.9 if u == "PP" else curves[u][i] * 0.1 / rest
    return curves


def to_fps(curves: dict[str, list[float]], hz: int, fps: int, lead_frames: int) -> dict[str, list[float]]:
    """Sample 100 Hz curves at video frames, shifted `lead_frames` earlier (mouth leads the sound). Each frame takes
    the max over its window so short closures (PP) are not lost between samples."""
    n = len(next(iter(curves.values())))
    frames = math.ceil(n / hz * fps)
    out = {}
    for v, c in curves.items():
        col = []
        for f in range(frames):
            a = max(0, int((f + lead_frames - 0.5) / fps * hz))
            b = min(n, int((f + lead_frames + 0.5) / fps * hz) + 1)  # inclusive end: a peak on the edge belongs here
            window = c[a:max(a + 1, b)] or [c[-1]]
            col.append(max(window) if v == "PP" else sum(window) / len(window))
        out[v] = col
    for f in range(frames):  # PP kept its window max; the others share the remainder so each frame sums to 1
        others = sum(out[v][f] for v in out if v != "PP")
        k = (1 - out["PP"][f]) / others if others > 0 else 0.0
        for v in out:
            out[v][f] = round(out[v][f] if v == "PP" else out[v][f] * k, 4)
    return out


def jaw_channel(vis: dict[str, list[float]], rms: list[float]) -> list[float]:
    """JAW_open = openness of the current viseme mix x (0.6 + 0.4 x RMS normalized to the line's peak)."""
    peak = max(rms) if rms and max(rms) > 0 else 1.0
    out = []
    for f in range(len(vis["sil"])):
        openness = sum(OPENNESS[v] * vis[v][f] for v in VISEMES)
        r = rms[f] / peak if f < len(rms) else 0.0
        out.append(round(min(1.0, openness * (0.6 + 0.4 * r)), 4))
    return out


def channels_from_visemes(vis: dict[str, list[float]], jaw: list[float]) -> dict[str, list[float]]:
    """C§3.3 channel ids: VIS_<viseme> (VIS_sil included) and JAW_open."""
    return {**{f"VIS_{v}": vis[v] for v in VISEMES}, "JAW_open": jaw}

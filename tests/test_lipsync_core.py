"""Known-text lip-sync maths (spec §4.6, C§3.3): text normalization, CTC alignment, schwa deletion, visemes, curves."""

import math

import pytest

from workers import lipsync_core as lc

pytestmark = pytest.mark.unit
VOCAB = {"<s>", "|", "क", "ज", "़", "र", "ू", "न", "म", "स", "्", "त", "े", "आ", "प", "ो", "ं", "ब", "ध"}


def test_text_normalization_splits_nukta_and_marks_words():
    chars, dropped = lc.normalize_text("ज़रूर, नमस्ते! 42", VOCAB)
    assert chars == ["ज", "़", "र", "ू", "र", "|", "न", "म", "स", "्", "त", "े"]
    assert dropped == ["4", "2"]  # digits must be spelled out before alignment


def _logp(frames: list[int], v: int) -> list[list[float]]:
    """Peaky emissions: frame t is token frames[t] with p=0.9, the rest share 0.1."""
    rest = math.log(0.1 / (v - 1))
    return [[math.log(0.9) if j == k else rest for j in range(v)] for k in frames]


def test_ctc_alignment_finds_each_token_and_handles_repeats():
    # tokens 1,2,2 (a repeated letter needs a blank between) over blank=0
    spans = lc.ctc_align(_logp([0, 1, 1, 0, 2, 0, 2, 0], 3), [1, 2, 2], blank=0)
    assert [(a, b) for a, b, _ in spans] == [(1, 2), (4, 4), (6, 6)]
    with pytest.raises(ValueError):
        lc.ctc_align(_logp([1], 3), [1, 2], blank=0)


@pytest.mark.parametrize("tuples,spoken,want", [
    ([("क", "kə"), ("म", "mə"), ("ल", "lə")], "kəməl", ["kə", "mə", "l"]),           # word-final schwa deleted
    ([("आ", "<ons>aː"), ("ज", "d͡ʒə")], "aːd͡ʒ", ["aː", "d͡ʒ"]),                   # <ons> tag on an initial vowel
    ([("स", "sə"), ("ं", "N"), ("ब", "bə"), ("ं", "N"), ("ध", "dʱə")], "səmbəndʱ", ["sə", "m", "bə", "n", "dʱ"]),
])
def test_schwa_deletion_and_epitran_markers(tuples, spoken, want):
    assert [p for _, p in lc.resolve_schwa(tuples, spoken)] == want


def test_phones_map_to_oculus_visemes():
    got = [lc.viseme_of(p) for p in lc.split_phones("səmbəndʱt͡ʃʰoʈiːfoːn")]
    assert got == ["SS", "aa", "PP", "PP", "aa", "nn", "DD", "CH", "O", "DD", "I", "FF", "O", "nn"]


def test_bilabials_close_and_mouth_leads_by_a_frame():
    segs = [("aa", 0.0, 0.2), ("PP", 0.2, 0.24), ("aa", 0.24, 0.5)]  # a 40 ms closure between vowels
    vis = lc.to_fps(lc.viseme_curves(segs, 0.5), 100, 24, lead_frames=1)
    assert max(vis["PP"]) >= 0.9
    peak = max(range(len(vis["PP"])), key=vis["PP"].__getitem__)
    assert peak == round(0.22 * 24) - 1  # closure centre at 0.22 s, shown one frame early
    assert all(abs(sum(vis[v][f] for v in lc.VISEMES) - 1) < 0.02 for f in range(len(vis["sil"])))


def test_jaw_follows_openness_and_loudness():
    vis = {v: [0.0, 0.0] for v in lc.VISEMES}
    vis["aa"], vis["PP"] = [1.0, 0.0], [0.0, 1.0]
    assert lc.jaw_channel(vis, [1.0, 1.0]) == [1.0, 0.0]
    assert lc.jaw_channel(vis, [0.0, 1.0])[0] == pytest.approx(0.6)  # quiet open vowel: 0.6 x openness


@pytest.mark.parametrize("last,nxt,want", [(10, 14, 14), (10, 40, 23), (10, None, 23), (98, None, 100), (10, 11, 11)])
def test_word_runs_to_the_next_word_but_pauses_close(last, nxt, want):
    assert lc.word_end_frame(last, nxt, cap_frames=12, total_frames=100) == want


def test_last_phone_of_a_word_fills_to_its_end():
    segs = lc.phone_segments([("ह", 0, 0), ("ै", 3, 3)], [("ह", "ɦə"[:1]), ("ै", "æː")], 0.02, end=12)
    assert segs[-1][0] == "E" and segs[-1][2] == pytest.approx(0.24)

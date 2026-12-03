"""Face and head performance (spec §4.7): deterministic, seeded acting layered on a line's lip-sync.

perform_line(lipsync, emotion, intensity, seed) -> {"channels": {BLINK_L, BLINK_R, BROW_up, EMO_<emotion>},
"head": {"yaw_deg", "pitch_deg"}, "gaze": {"yaw_deg", "pitch_deg"}, "events": [...]}, one value per frame.
Head and gaze angles are offsets from looking at the addressee; the build stage turns them into target positions.
"""

from __future__ import annotations

import hashlib
import math
import random

EMOTIONS = ("neutral", "happy", "sad", "angry", "surprised", "scared")
BLINK_GAP_S = (1.5, 7.0)          # spec §4.7: exponential gaps, clamped
BLINK_MEAN_S = 3.5
PAUSE_S = 0.2                     # a gap this long between words ends a phrase
MASK_VISEMES = ("VIS_PP", "VIS_U", "VIS_O", "VIS_FF")  # emotion eases off so it does not fight these shapes


def line_seed(*parts: str) -> int:
    """Spec §4.7: seed = hash(episode, scene, event, character); stable across runs and machines."""
    return int.from_bytes(hashlib.sha1(":".join(parts).encode()).digest()[:4], "big")


def _envelope(n: int, start: float, attack: float, hold: float, release: float, fps: int) -> list[float]:
    """0..1 smooth bump: rise over `attack` s from `start`, hold, fall over `release` s."""
    out = [0.0] * n
    a0, a1 = start * fps, (start + attack) * fps
    r0, r1 = a1 + hold * fps, a1 + (hold + release) * fps
    for f in range(max(0, int(a0)), min(n, int(r1) + 2)):
        if f < a1:
            x = (f - a0) / max(1e-6, a1 - a0)
        elif f <= r0:
            x = 1.0
        else:
            x = 1 - (f - r0) / max(1e-6, r1 - r0)
        x = min(1.0, max(0.0, x))
        out[f] = x * x * (3 - 2 * x)
    return out


def _smooth_noise(n: int, rng: random.Random, period_s: float, fps: int) -> list[float]:
    """Smooth random wave in [-1, 1]: cosine-interpolated random knots every `period_s`."""
    step = max(1, int(period_s * fps))
    knots = [rng.uniform(-1, 1) for _ in range(n // step + 3)]
    out = []
    for f in range(n):
        k, x = divmod(f, step)
        t = (1 - math.cos(math.pi * x / step)) / 2
        out.append(knots[k] * (1 - t) + knots[k + 1] * t)
    return out


def phrases(words: list[dict]) -> list[list[dict]]:
    groups: list[list[dict]] = []
    for w in words:
        if groups and w["start_s"] - groups[-1][-1]["end_s"] < PAUSE_S:
            groups[-1].append(w)
        else:
            groups.append([w])
    return groups


def _word_loudness(w: dict, rms: list[float], fps: int) -> float:
    seg = rms[int(w["start_s"] * fps):int(w["end_s"] * fps) + 1]
    return max(seg) if seg else 0.0


def blink_times(duration_s: float, rng: random.Random) -> list[float]:
    """A blink near the line start, then exponential gaps clamped to BLINK_GAP_S."""
    t, out = rng.uniform(0.05, 0.25), []
    while t < duration_s - 0.15:
        out.append(round(t, 3))
        t += min(BLINK_GAP_S[1], max(BLINK_GAP_S[0], rng.expovariate(1 / BLINK_MEAN_S)))
    return out


def perform_line(lipsync: dict, emotion: str = "neutral", intensity: float = 0.7, seed: int = 0) -> dict:
    if emotion not in EMOTIONS:
        raise ValueError(f"emotion {emotion!r} is not one of {EMOTIONS}")
    fps, ch = lipsync["fps"], lipsync["channels"]
    n = len(ch["VIS_sil"])
    rng = random.Random(seed)
    words, rms = lipsync.get("words", []), lipsync.get("rms", [0.0] * n)
    peak = max(rms) if rms and max(rms) > 0 else 1.0
    events: list[dict] = []

    blink = [0.0] * n
    for t in blink_times(n / fps, rng):
        env = _envelope(n, t, 0.06, 0.03, 0.12, fps)  # fast close, slower open
        blink = [max(a, b) for a, b in zip(blink, env)]
        events.append({"kind": "blink", "t": t})

    brow = [0.12 * (r / peak) for r in rms[:n]] + [0.0] * max(0, n - len(rms))
    pitch = [0.0] * n
    for group in phrases(words):
        stress = max(group, key=lambda w: _word_loudness(w, rms, fps))
        lift = rng.uniform(0.45, 0.7)
        env = _envelope(n, max(0.0, stress["start_s"] - 0.08), 0.12, max(0.0, stress["end_s"] - stress["start_s"]),
                        0.3, fps)
        brow = [max(b, lift * e) for b, e in zip(brow, env)]
        dip = _envelope(n, stress["start_s"], 0.1, 0.05, 0.2, fps)
        end = group[-1]["end_s"]
        nod = _envelope(n, max(0.0, end - 0.15), 0.18, 0.05, 0.35, fps)
        depth = rng.uniform(2.5, 4.0)
        pitch = [p - 1.5 * d - depth * m for p, d, m in zip(pitch, dip, nod)]
        events.append({"kind": "emphasis", "word": stress["word"], "t": stress["start_s"]})
        events.append({"kind": "nod", "t": end})

    sway_yaw = _smooth_noise(n, rng, 1.6, fps)
    sway_pitch = _smooth_noise(n, rng, 2.1, fps)
    yaw = [2.0 * s for s in sway_yaw]
    pitch = [p + 1.0 * s for p, s in zip(pitch, sway_pitch)]

    gaze_yaw, gaze_pitch = [0.0] * n, [0.0] * n
    t = rng.uniform(0.6, 1.2)
    while t < n / fps - 0.3:
        hold = rng.uniform(0.25, 0.6)
        dy, dp = rng.choice((-1, 1)) * rng.uniform(2.0, 4.0), rng.uniform(-1.5, 1.5)
        env = _envelope(n, t, 1 / fps, hold, 2 / fps, fps)  # saccades are near-instant
        gaze_yaw = [g + dy * e for g, e in zip(gaze_yaw, env)]
        gaze_pitch = [g + dp * e for g, e in zip(gaze_pitch, env)]
        events.append({"kind": "saccade", "t": round(t, 3), "yaw": round(dy, 2)})
        t += hold + rng.uniform(0.8, 2.5)

    base = min(0.9, max(0.6, intensity)) if emotion != "neutral" else 0.0
    drift = _smooth_noise(n, rng, 1.2, fps)
    emo = []
    for f in range(n):
        mask = min(1.0, sum(ch[k][f] for k in MASK_VISEMES if k in ch))
        emo.append(round(max(0.0, min(1.0, (base + 0.08 * drift[f]) * (1 - 0.6 * mask))), 4))

    channels = {"BLINK_L": [round(v, 4) for v in blink], "BLINK_R": [round(v, 4) for v in blink],
                "BROW_up": [round(min(1.0, v), 4) for v in brow]}
    if emotion != "neutral":
        channels[f"EMO_{emotion}"] = emo
    return {"fps": fps, "frame_count": n, "seed": seed, "emotion": emotion, "intensity": intensity,
            "channels": channels,
            "head": {"yaw_deg": [round(v, 3) for v in yaw], "pitch_deg": [round(v, 3) for v in pitch]},
            "gaze": {"yaw_deg": [round(v, 3) for v in gaze_yaw], "pitch_deg": [round(v, 3) for v in gaze_pitch]},
            "events": events}

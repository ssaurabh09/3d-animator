# Level-2 quality rubric

The bar every video must clear before it is published (spec §1, Level 2). It is scored by a person watching the
finished video, **after** every automatic QC gate has passed (spec §10). One sheet per format: a video rendered as
both landscape and Shorts is scored twice.

## 1. How to score

- Watch the whole video once at normal speed with sound, then once more for the criterion you are unsure about.
- Score each of the 10 criteria **1-5** by comparing with the reference clips (§2), using the anchors in §3.
- **Pass = every criterion ≥ 3 and the mean ≥ 4.** Anything else is a fail: fix the stage that caused it, don't
  publish.
- An automatic gate that failed makes that criterion an automatic **1** (the video should never reach scoring).
- Save the sheet (§4) as `workspace/jobs/<job>/qc/rubric_<format>.yaml`.

Scale, in plain words: **5** = as good as the top reference; **4** = clearly better than typical Hindi 3D channels;
**3** = as good as typical Hindi 3D channels, nothing distracting; **2** = noticeable problems; **1** = broken.

## 2. Reference clips

Watch these for comparison only (never download, re-use or re-upload them). Claude picked them by title and
source; it cannot watch video, so **watch each once and confirm or change its anchor score** in the last column.
Re-pick a clip if it disappears. **Confirmed by the user on 2026-12-03**; L1 and especially L2 are the
quality the channel aims for.

| Id | Format | Clip | Role | Anchor | Confirmed |
|---|---|---|---|---|---|
| L1 | Landscape | [WING IT! - Blender Open Movie](https://www.youtube.com/watch?v=u9lj-c29dxI) (Blender Studio) | Top craft: look, animation, timing, Blender + EEVEE | 5 | ✅ |
| L2 | Landscape | [Sprite Fright - Blender Open Movie](https://www.youtube.com/watch?v=_cMxraX_5RE) (Blender Studio) | Top craft with dialogue: lip-sync, eyelines, acting | 5 | ✅ |
| L3 | Landscape | [Ganesh Chaturthi … Pixar-Style 3D Animation Short Film](https://www.youtube.com/watch?v=WIO3MaMK8qM) | Typical Hindi "Pixar-style" channel | 3 | ✅ |
| S1 | Shorts | [Kind Elephant Story … Hindi Animation](https://www.youtube.com/shorts/bX7BYWs6jOs) | Typical Hindi 3D Short | 3 | ✅ |
| S2 | Shorts | [जब कृष्ण ने राधा को किया परेशान … #shorts](https://youtube.com/shorts/6_cL5SntXfg) | Typical 10-s Hindi 3D Short | 3 | ✅ |
| S3 | Shorts | [Poor Farmer Found the World's Biggest Mango … #shorts](https://youtube.com/shorts/QBnrE9qrzrI) | Typical AI-generated 3D Short (Hindi voice-over) | 2-3 | ✅ |

For Shorts, L1/L2 set the top of the scale for craft (criteria 1-3, 5, 7); judge vertical framing (criterion 4)
against what works in S1-S3 and the safe zones. All links were checked to exist on 2026-12-03.

## 3. Criteria

| # | Criterion | Look at | 5 | 3 | 1 | Automatic gates that must pass first |
|---|---|---|---|---|---|---|
| 1 | **Characters and look** | Same face, proportions, colours and clothes in every shot; lighting; render artefacts | Like L1: consistent, appealing, clean light | Consistent, plain light, no artefacts | Character changes between shots, magenta or white eyes, flicker | check-character, contract tests, `frame_qc` (magenta, flicker) |
| 2 | **Lip-sync** | Mouth matches the Hindi sounds; lips close on प ब म; no chatter in silences | Like L2: every word reads | Readable, a few soft shapes | Mouth flaps or drifts from the voice | `lipsync_qc` (100% bilabial closure, jaw/RMS r ≥ 0.5) |
| 3 | **Eyelines and acting** | Characters look at whoever they address; blinks, head turns and gestures feel alive | Like L2: glances and reactions land | Correct eyelines, some stiffness | Staring past each other, dead eyes, no blinks | `blender_qc` (gaze, occlusion), §7.5 contract |
| 4 | **Framing (this format)** | Faces and subtitles inside the safe zone; cuts follow the 180° rule; shots long enough | Natural framing for this format, as composed for it, never cropped | Safe and clear, plain shots | Heads cut off, faces under the Shorts UI, jumpy cuts | `blender_qc` (safe zone, camera in mesh), editor rules |
| 5 | **Body animation** | No T-pose frames, pops, foot sliding, hands through bodies | Like L1: weighty, smooth | Clean, a little repetitive | T-pose, pops or sliding visible | `blender_qc` (NLA coverage, pops, foot slide, overlaps) |
| 6 | **Natural Hindi** | Script sounds like real people speaking; correct gender agreement; no awkward literal phrasing | Like a good Hindi writer wrote it | Correct and clear, a bit plain | Wrong agreement, unnatural or English-shaped sentences | critic score, `plan_qc` |
| 7 | **Voices** | Natural Hindi pronunciation; the emotion matches the line; characters sound different | Indistinguishable from a good voice actor | Natural, slightly flat | Robotic, wrong words, mispronounced names | `tts_qc` (two-ASR CER ≤ 12%, ECAPA ≥ 0.60) |
| 8 | **Sound mix** | Dialogue always clear over music; even loudness; no clicks, clipping or sudden jumps | Clear, balanced, polished | Clear, plain | Dialogue buried, clipping, silence gaps | `final_qc` (-14 ± 0.5 LUFS, ≤ -1 dBTP, silence) |
| 9 | **Subtitles** | Devanagari shapes correctly (क्ष, श्र, र्म); in sync; readable; inside the safe zone | Invisible effort: always readable, never in the way | Readable, occasional long lines | Broken letters, out of sync, covering faces | `subtitle_qc` (≤ 2 lines, ≤ 20 cps, safe zone) |
| 10 | **Story and pacing** | Hook in the first 3-5 s; clear setup and payoff; no dead air; length suits the format | You want to share it | Clear and complete, predictable | Confusing, no ending, drags | critic score, timeline duration window |

## 4. Score sheet

```yaml
job: <job_id>
format: landscape_1920x1080        # or shorts_1080x1920
scorer: <name>
date: 2026-12-03
scores:                            # 1-5 each
  characters_look: 4
  lipsync: 4
  eyelines_acting: 4
  framing: 4
  body_animation: 3
  natural_hindi: 5
  voices: 4
  sound_mix: 4
  subtitles: 5
  story_pacing: 4
mean: 4.1
pass: true                         # every score >= 3 and mean >= 4
notes: "Gesture at 0:12 repeats the one at 0:05."
fix: ""                            # the stage to fix when pass is false
```

## 5. Known issues to watch (from certification)

- **मीरा (`meera_rain_v1`):** E and I with a smile look toothy, with a little red gum at the mouth corners
  (criterion 2). A light behind her head turns her eyes solid white (criterion 1): set lighting must keep back and
  rim lights off her eyes.

# Handoff: Automated Hindi 3D Animation Studio

**Last updated:** 2026-12-03 (session 2). **Phase:** Mac-only until the full pipeline works (decision #29); P0 Mac half done; P1 started: **मीरा (Meera, `meera_rain_v1`, from Rain v4) is certified and registered.**
**Rule:** update the *Status* and *Next steps* sections after every completed task. Record decisions in
`DECISIONS.md`.

---

## 1. Read these first (in order)

1. This file, then `DECISIONS.md` (every decision so far, with reasons).
2. `Automated 3D Animation Studio - Spec v2.md`: the master build spec. Sections §7 (cast), §15 (roadmap) and §16 (guardrails) matter most right now.
3. `docs/CONTRACTS.md`: exact interfaces, exit codes, detection rules and config keys. §6 lists the open code gaps.
4. `docs/CHARACTER_INTAKE.md`: the user-facing guide for downloading characters.
5. Only when needed: `Research - Open-Source Landscape and Plan Review.md`, the verified tool research. The spec cites it as R§n.
6. Do not edit the v1 spec (`Automated 3D Animation Studio - Claude Code Spec.md`) or the research report. They are records.

---

## 2. The user and how they want to work

- They are building a fully automated generator for Hindi, Pixar-style 3D animated videos for YouTube, aiming at 30 videos a month.
- **Hard constraint: $0.** Use only open-source/open-weight tools, local tools, or genuinely free tiers.
- **Quality over "anything generated".** Every recommended tool must allow commercial use, because the channel will be monetized. Flag non-commercial weights.
- **Their decisions, and every technical decision so far, are in `DECISIONS.md`.** Read it before acting.
- **Style:** answer first and keep replies short. They often ask "is X ready?", so give a one-line status.
  - Confirm before installs, long multi-step jobs or anything outward-facing.
  - Don't commit to git unless asked. Nothing has been committed yet.
- Don't use the `gh` CLI for github.com: it is logged in to a private enterprise host. For public GitHub use `curl` on raw.githubusercontent.com; for model metadata use `https://huggingface.co/api/models/<id>`.

---

## 3. Status (verified 2026-12-02)

**Mac (M1 Pro) toolchain:**
- Blender 5.2.5 LTS is at `/Applications/Blender.app`, checksum verified.
- Homebrew `ffmpeg-full` 9.1 (keg-only, with libass and harfbuzz) is at `/opt/homebrew/opt/ffmpeg-full/bin`.
- The core venv is `.venv` (uv, Python 3.12, PyYAML and pytest).
- The font is Noto Sans Devanagari (OFL), in `assets/fonts/`.

**Working and tested:**

| Command | Result |
|---|---|
| `.venv/bin/python -m orchestrator.main doctor` | exit 0 |
| `.venv/bin/python -m orchestrator.main --smoke-test` (also works as `python orchestrator/main.py --smoke-test`) | PASS, 15 QC checks. Headless EEVEE renders 48 frames at 720p in about 0.5 s/frame on Metal; H.264 with a burned Devanagari ASS subtitle, checked by eye: conjuncts shape correctly |
| `.venv/bin/python -m orchestrator.main check-character --all` (or a path) | Grades downloads A/B/C/PENDING/FAIL/INCOMPLETE and renders full-body, face and mouth-open previews |
| `.venv/bin/python -m orchestrator.main certify-character rain --face-map rain_v4 --id meera_rain_v1 --name-hi मीरा` | face, extras, normalize, registry: `config/registry/characters/meera_rain_v1.yaml`, `assets/characters/meera_rain_v1/meera_rain_v1.blend` (40 MB) |
| `.venv/bin/python -m pytest -q tests -o addopts=` | 252 passed, including the Blender end-to-end fixture tiers and certify |

**Fixture grades:** synth_a_arkit=A, synth_b_vrm=B, synth_c_static=C, synth_nc=FAIL, synth_mixamo=A, blend_char=A, zipped_char=B. Rebuild them with `Blender -b -Y --factory-startup -P tests/fixtures/make_test_characters.py -- --out workspace/test_fixtures`.

**Review history:**
- Two independent reviewers found 34 problems and reproduced each one: 18 on the bpy side, 16 on the orchestrator side.
- All 34 were fixed and re-verified against those reproductions.
- After the review, one rule changed: a missing image that the character's own materials don't use (for example a world HDRI) is now a warning, not a FAIL.

**Character intake (2026-12-02, session 2):** 4 Sketchfab CC-BY downloads are in `assets/incoming/`: `rohan`,
`cartoon_child`, `sanjay`, `indian_man_kurta`. Claude wrote each `source.yaml` from the Sketchfab API; all 4 have a
correct `license_page.png`. `check-character --all`: cartoon_child=FAIL (14 textures missing from the original-format
download; but 158 face bones, teeth, tongue, brow bones: best face potential, cartoon look), indian_man_kurta=C
(untextured FBX picked), rohan=FAIL (FBX picked, 1 texture missing; GLB has no morphs either; Ready Player Me-style
"wolf3d" mesh, so its CC-BY claim is doubtful), sanjay=C. No download has lip-sync shapes: none is lead-ready, so
Rain v4 is the lead path; these are extras.

- **Rain v4 downloaded** (user approved) to `assets/incoming/rain/rain_v4.blend` (64 MB, CC-BY-4.0), with
  `source.yaml` and `licence_page.jpg` (browser screenshot of the Rain page). Grade **B**: CloudRig, 2166 bones,
  1420 face bones, teeth, gums, tongue, eyes, brows; no speech shape keys or blink shape. Credit line: "Rain Rig
  (CC) Blender Foundation | studio.blender.org".
- **Rain audit (2026-12-02), both warnings were false alarms.** All 774 drivers are *simple expressions* (bones 519,
  shape keys 205, modifiers 29, other 21); none needs Python, so they all evaluate under `-Y`. The only auto-run text
  that matters is `rain_shading.py`, which only sets EEVEE `use_raytracing`, `use_fast_gi` and
  `ray_tracing_options.trace_max_roughness = 0.05` for eye refraction. The pipeline must set these itself for Rain.
  The grey previews come from the checker's Workbench `color_type="TEXTURE"` preview, which shows only the active
  image node. An EEVEE probe render under `-Y` shows full colour (brown hair, blue eyes, white top, blue scarf).
- **Checker fixes, done 2026-12-02, each with a test that failed before the fix:** (a) `embedded_scripts` counts
  only `python_drivers_complex` ("python-only drivers"). (b) Previews render in EEVEE (16 samples, grey world,
  one sun, the file's own lights hidden) instead of Workbench. (c) `MODEL_EXTS` order is `.blend`, `.glb`, `.gltf`,
  `.vrm`, `.fbx`, ... (CONTRACTS C§4.1 updated). Results: 237 tests pass, `ci.sh --full` exit 0, smoke test PASS.
  Re-check: rain=B (full-colour preview), rohan=C (was FAIL), sanjay=C, indian_man_kurta=C, cartoon_child=FAIL.

**Waiting on the user:**
- Optional: re-download `cartoon_child` as Sketchfab's autoconverted **GLB** (textures embedded) and re-check.
- **Voice recordings (deferred, decision #25):** clips for 1-2 voices, following `docs/VOICE_RECORDING.md` (first
  voice: `meera`). Until then development uses the TTS engine's built-in Hindi voices.

---

## 4. Next steps (do in this order)

1. **If the user reports downloads:**
   - Run `check-character --all` and open every preview PNG with Read.
   - Rank the candidates for cast roles: lead, supporting, extra. Consider age, gender and Indian cultural fit.
   - Explain any PENDING or FAIL in plain words, with the user's next action.
2. **Not blocked on the user (P0 leftovers, Spec §15):**
   - ~~Write `docs/VOICE_RECORDING.md`~~ **Done 2026-12-03**: 26 lines (5 each neutral/happy/sad/angry, 3 each
     surprised/scared), about 11-14 s each; no speaker-gendered first-person verbs, so any voice can read them;
     numbers as words; coverage checked by script (प ब म फ़ ज़ ख़ ग़ क़ श ष क्ष ज्ञ ऋ ड़ ढ़, nasals, 16 numbers). The user
     saves only WAVs; when they say the recordings are in, Claude writes each `<emotion>_<nn>.txt` from the guide's
     table (exact text, NFC) and checks the clips. The first voice_id is `meera`.
   - Add द्ध (शुद्ध) and a reph (कर्म) to `smoke_test.subtitle_text`.
   - Add the subtitle-only golden test: the ASS over `color=black`, 1280×720, SSIM ≥0.98 against `tests/goldens/darwin/subs_devanagari.png`. Approve the golden by eye once.
   - ~~Write `docs/RUBRIC.md`~~ **Done 2026-12-03** (decision #26): 10 criteria, each tied to its automatic gates;
     3 reference clips per format; the user confirmed all 6 on 2026-12-03 and named L2 (Sprite Fright) the dream target.
   - ~~Write `docs/LOQ_SETUP.md`~~ **Done 2026-12-03**: 11 steps (driver ≥580-open but not 615.78.08, MOK, `prime-select
     nvidia`, Blender 5.2.5 tarball sha256-checked, uv, git clone from the Mac over SSH, BtbN ffmpeg n9.1 into
     `tools/ffmpeg-n9.1/` (now git-ignored, with `venvs/`), doctor, smoke test on the desktop **and** over SSH, 32 GB
     swap, `ci.sh --full`). Download URLs and the sha256 were verified 2026-12-03. New `blender.gpu_backend` setting /
     `BLENDER_GPU_BACKEND` env → `--gpu-backend` (tested; real smoke with `metal` passed) for the Vulkan fallback.
     **Before the user runs it, commit the work (they must ask).** The user runs it and pastes back the 4 outputs
     listed at the end; then set the working backend and plan the render benchmark.
3. **P1 `certify-character`** (Spec §7.4 and §7.5), on Rain v4. **Face step done 2026-12-02** (C§4.6):
   `certify-character rain --face-map rain_v4` builds 26 `FACE-*` COMBINE NLA tracks into
   `workspace/certify/rain/rain_certified.blend` and a contact sheet; every channel moves the face (6.7-43 mm) and
   returns to rest. Face v1 lives in `config/face_maps/rain_v4.yaml` (controls and ranges from the rig's Action
   constraints: `ACT-Eyelid_Upper` loc Y -0.04 = closed lid; `ACT-Lip_Roll_*` rot X + = roll in;
   `ACT-Lips_Corner` loc Y up/down, Z wide/narrow, X in/out; `MSTR-Eyebrow` loc Y; `MSTR-Jaw` rot X; jaw needs only
   2-22°). Tests: `tests/test_certify.py` (map validation, A/B + sha gate, Blender NLA build, quaternion-rot error);
   247 pass, `ci.sh --full` exit 0, smoke PASS. Blender 5.2 auto-assigns a lone action slot, but the code still sets
   it (spec).
   - **Lip-sync test 2026-12-02** (`workspace/certify/rain/tests/lipsync_v1.mp4`, 3.1 s, hand-written viseme
     track for "नमस्ते, मेरा नाम मीरा है", smoothstep coarticulation normalized to sum 1, PP kept crisp, EMO_happy
     0.35 masked under O/U/PP, 2 blinks): lips close on म, vowels open, blinks clean. The throwaway script was in
     the session temp dir (not kept); the real version is S§4.6/§4.7 work.
     - **Bug found and fixed:** NLA influence curves run in strip time, and a 1-key strip spans frames 1-2, so the face
       froze after frame 2. `certify.py` now sets `strip.frame_end_ui = 1 + certify.face_strip_frames` (100000).
       Regression test: `test_face_channels_are_built_as_combine_nla_tracks` keys influence at frame 500.
     - **Lighting rule for Rain:** a light behind the head shines through her eyes and turns them solid white (front
       area, point, spot and sun lights are fine). Set lighting presets must keep back and rim lights off her eyes
       (light linking that excludes `GEO-rain-eyes`/`GEO-rain-eye_cornea`, or no back light on close-ups). Also,
       30 W area lights at about 2 m expose her correctly; 150 W washes the skin out.
     - To tune in the rubric pass: E/I plus the smile looks toothy, with a little red gum at the corners.
   - **Extras done 2026-12-02** (S§7.4 step 5, C§4.6): `certify-character rain --face-map rain_v4 --id rain_rain_v1`
     adds `CHR-rain_rain_v1.eye_target`/`.head_target` (gaze ±35° yaw/±25° pitch relative to the head; head ±45°/±25°
     at 0.6 influence on `FK-Head`), sockets `.socket.hand_L/R` (on `GRAB-Hand_Child.L/R`) and `.socket.head_top`
     (on `DEF-Head`). Heights: eye 1.4736 m, head top 1.65 m. Contract: gaze error 1.43°, head 9.9° towards a 17°
     target, a 90° target clamps to head 44.96° + eyes 35.0°. Renders look natural (look left, up-right, over the
     shoulder). Lessons: object LOCAL constraint space ignores `matrix_parent_inverse` (hence the world-aligned
     `gaze_frame`); measure eye yaw as the mean of both eyes (convergence adds about 3° to one eye). 250 tests pass.
     Seated heights and sit calibration wait for the body library.
   - **Normalize and registry done 2026-12-02** (C§4.6, decision #24): the user named her मीरा, so the id is
     `meera_rain_v1` (old `rain_rain_v1` artefacts are gone; the workspace was overwritten). Root collection
     `CHR-meera_rain_v1` holds everything (nothing loose); 5 textures went 4096 → 2048; feet z = 0.0011 m.
     Registry, licence entry and asset copy were checked by reopening the file: 26 FACE tracks, `character_id` set,
     max texture 2048, full-colour render. The synthetic fixture's body now stands at z = 0 and carries a packed FILE
     texture; `test_feet_above_the_origin_fail_normalize` proves the feet detector fires.
   - **Not yet in the registry:** `voice_id` (TTS bake-off), `retarget_map` (S§7.6), `seated_eye` and sit calibration
     (body library), `variants` and the STYLIZE look (S§7.4 step 6), Hindi-identity restyle (skin, hair, kurta).
     CC-BY credit: the registry uses the generic TASL line; Blender Studio asks for "Rain Rig (CC) Blender Foundation |
     studio.blender.org", so use that wording in video descriptions (credits module, later).
   - **Next for Meera:** the body animation path. Rain's body is CloudRig, so Mixamo clips need a frozen retarget map
     (`tools/retarget_library.py`, `maps/mixamo__cloudrig_rain.json`, S§7.6), which also needs the user's ~20 Mixamo
     clips. All P0 docs are written.
   - The Blender Lab MCP is a P0 open item: install it from source on the Mac, after asking the user.
3b. **Mac-only build order (decision #29)**, aiming at the P1 exit (a 10-s Hindi monologue by मीरा in both formats
   passing the rubric), then P2's two-character scene, all on the Mac:
   1. ~~TTS on the Mac~~ **Done 2026-12-03** (decision #30): `orchestrator/tts.py` `generate_batch()` →
      `workers/tts_maya2.py` in `venvs/tts_maya2` (`requirements-tts_maya2.txt/.lock`), voices in `config/voices.yaml`
      (meera = built-in Vaidehi). 48 kHz mono s16, about 1.1x real time, 6 GB peak, byte-reproducible (warm-up fix).
      Tests: `tests/test_tts.py` (fake-worker contract + `gpu`-marked real run; run `pytest -m gpu` by hand).
      Samples: `workspace/tts_tests/meera_vaidehi.wav`, `meera_ahana.wav`. Not yet: `tts_qc` (two-ASR CER, ECAPA),
      emotion/delivery control (Maya 2 takes inline tags like `[laughs]`; emotion is recorded but unused).
   2. ~~Forced aligner → visemes + jaw → `lipsync/<line>.json`~~ **Done 2026-12-03** (decision #31, C§3.3):
      `orchestrator/align.py` (`align_lines`, `run_lipsync_qc`) → `workers/align.py` (`venvs/align`, 914 MB) +
      `workers/lipsync_core.py` (pure maths, 16 unit tests) + `orchestrator/worker_runner.py` (shared by TTS and align).
      Calibrated on 8 Maya2 lines: every check passes except one real catch (the TTS says साढ़े like सारी).
      Demo: `workspace/tts_tests/meera_talking_v1.mp4` (real audio + lip-sync, throwaway script). Still to do for
      text: a normalization stage (digits → words before TTS and alignment), and `tts_qc` (two-ASR CER).
   3. ~~Face performance~~ **Done 2026-12-03** (decision #32, C§3.3b): `orchestrator/performance.py` (5 tests).
      Mouth v2 in `config/face_maps/rain_v4.yaml` (more jaw on vowels, lips cover teeth; Meera re-certified).
      Demo v2: `workspace/tts_tests/meera_talking_v2.mp4` (lip-sync + blinks, brows, happy 0.6, head nods/sway,
      saccades; JAW gain 0.35). The user said v1 was "not bad" and asked for better expression/jaw/movement.
      Still to do: F0 (pitch) for brow raises (spec), listener behaviour, gestures and body (needs Mixamo clips).
   4. ~~One simple set; camera presets; render; mix; subtitles; encode~~ **First pass done 2026-12-03** (decision #43,
      C§4.8-4.9): `make-set garden_v1` (`config/sets/garden_v1.yaml`, 161 pieces, seeded scatter, 2 lighting presets)
      and `run-plan config/plans/p1_meera_hello.yaml` (ep_0001: 2 lines, 8 s, namaste gesture + talk + idle, both
      formats, final QC pass) → `workspace/jobs/ep_0001/out/`. Mac preset renders at 50% size, ~1.7 s/frame.
      Open: `l2.viseme_rate` 12.2 > 12 (lipsync_qc fail is reported, not yet acted on); rubric scoring by the user;
      the P1 exit still needs the safe-zone check, `blender_qc`, and final-preset (1080p/64) renders on the LOQ.
      **User verdict on ep_0001: "body movement feels like game emotes".** Decision #44: generated motion. Built
      2026-12-03: SprongMotion-14M (Apache-2.0, CPU, 1 s per scene) in `venvs/sprongmotion/` (runtime commit
      e11fe9ae, model sha256 68fbd311…), `orchestrator/motion.py`, `config/motion_prompts.yaml`,
      `maps/sprongmotion__cloudrig_{rain,snow,ellie}.json`, BVH + rest alignment + facing + floor fix in `retarget.py`.
      ep_0001 re-rendered with one continuous generated take (landscape only so far). Quality is limited by the
      small model (vague namaste, arms sometimes passive); **the real jump is Kimodo-SOMA-RP on the LOQ**: next step
      is setting up the LOQ (Ubuntu, RTX 4060, ≥24 GB RAM) per `docs/LOQ_SETUP.md` plus Kimodo (user accepts Meta's
      Llama-3 licence on Hugging Face), then a `kimodo` worker producing the same BVH. Ideas queued: several seeds per
      block with an automatic pose-sanity pick; speech-timed hand emphasis layered on top.
      **Palms twisted** (user): SprongMotion's wrist is an end joint with no orientation, so wrists are no longer
      mapped (hands follow forearms). **Motion reel** (user asked for "many whole-body movements"): `motion-reel
      config/reels/body_reel_v1.yaml` → 16 situations (walk, jump, wave, namaste, think, worried, sad, angry, laugh,
      sit, pick up, stretch, dance, clap, jog, shrug), one generated take each, captions, wide camera
      (`cameras.land_v1.wide`) → `workspace/jobs/body_reel_v1/body_reel_v1.mp4`. Use it to compare engines.
      **Review 2 (user): ankles twisted, walking leaves the frame, body parts pass through each other.** Fixed:
      ankles copy only their swing (`swing_only`; toes unmapped), upper arms are swung out of torso/pelvis/thigh
      capsules whose radii are measured from the weighted mesh (`collision` in the map; report has
      `collision_frames`/`collision_max_deg`; fidelity counts the swings as intended), and the reel camera dollies
      with the character (`camera.follow`, smoothed 1 s).
      **Review 3 (user): bodies vibrate; also handle legs crossing, hands through the head, and sitting on anything.**
      Done: the generated clip is Gaussian-smoothed before transfer (`smooth_sigma_frames` 1.5, quaternion-safe);
      collision is per limb (`collision.limbs`: arms avoid torso/pelvis/thighs/head, each thigh avoids the other
      leg); sitting on anything: `seat_*` set markers get their height by a ray straight down onto whatever is there
      (make-set → registry `seats`), a take with `seat {height, clearance}` lifts the pelvis by how far it has
      dropped (standing frames untouched) onto that surface, and the character is placed so the seated pelvis lands
      on the marker (`sit.pelvis_xy`); `floor` sits on the ground. Reel takes can name a place; build_scene keys
      per-take placements and the follow camera never smooths across a cut. Limit: legs stay FK, so a seat much
      higher or lower than the model's own sit leaves the feet off or into the ground (needs leg IK or Kimodo
      constraints).
      **Review 4 result (reel 2026-12-03, 18 takes, `workspace/jobs/body_reel_v1/body_reel_v1.mp4`): mostly NOT
      fixed.** User observations (verbatim intent) plus Claude's own findings:
      - **Still shaking.** The σ 1.5 smoothing did not remove the visible vibration. Cause not yet found; suspects:
        jitter outside the smoothed channels (root/hips translation, or the 20→24 fps resample), the collision pass
        pushing limbs differently on neighbouring frames (it runs per frame with no temporal smoothing), or
        CloudRig drivers/constraints. Needs a frame-by-frame measurement before any fix.
      - **Ankle twists again while walking** at the point where the character turns and walks away from the camera
        (facing opposite to the camera). `swing_only` ankles still flip there; likely a quaternion/heading flip in
        the swing (minimal rotation jumps when the foot direction passes ~180°) or the root heading.
      - **Hands still go inside other body parts.** The capsule push only moves the upper arm until the forearm/hand
        points clear capsules around a few deform bones; it misses contacts (hand vs other arm, hand vs thigh/hip
        surface not covered by the capsule radius, hand vs breasts/clothes) and is not physics. The user's point:
        there is no notion that every body part is solid. A real fix needs per-part collision volumes for the whole
        body (both arms, hands, legs, torso, head) and a solver that keeps them apart over time (or a physics/IK
        cleanup pass), not a per-frame arm swing.
      - **Sit on the rock failed** (Claude): she sits beside the rock, reclined in mid-air over the stone path. The
        lift was applied but the placement from `sit.pelvis_xy` put her in the wrong spot. Sit on the floor worked.
      - The run hit the tool's 2 h limit at frame 1447/1764 and was resumed; the collision pass made the bake much
        slower. `tools/ci.sh --full` was NOT re-run after review-3 changes.
      Worked: walking stays in frame (follow camera), scratching the head stops at the head, floor sit.
      **Status: stopped here at the user's request; nothing further started.**
      **2026-12-03: development moves to the Lenovo LOQ (decision #48).** Full setup guide: `docs/LOQ_SETUP.md`
      (system, project and asset transfer, toolchain, smoke/tests, engine venvs incl. SprongMotion build, Maya2
      TTS port to CUDA (8 GB VRAM risk), Kimodo install, daily dev setup). First step on the LOQ: follow it,
      then send the Part G results to the agent. Open problems carried over are listed at its end.
   5. Body (S§7.6): **retargeter done 2026-12-03** (decision #33, C§4.7): `retarget-clips --character
      meera_rain_v1`, `blender_engine/retarget.py`, `maps/mixamo__cloudrig_rain.json`, `orchestrator/animation.py`,
      catalog `config/registry/actions.yaml`. Proven on a synthetic Mixamo clip (`tests/fixtures/make_mixamo_clip.py`):
      0.0° fidelity on Meera, 30 → 24 fps. Found and fixed: Rain ships a hidden pose on its left FK limbs (certify now
      clears stored poses; Meera re-certified); IK/FK drivers need `update_tag()`; the FBX exporter writes the bind
      pose from the current frame; the FBX importer keeps 30 fps frame numbers. **Waiting on the user:** the clips in
      `docs/MIXAMO_CLIPS.md` → `assets/raw/mixamo/`; then run `retarget-clips` and look at the contact sheet.
      **Changed 2026-12-03 (decision #34):** the body source is now **Quaternius Universal Animation Library
      (CC0)**; Mixamo is optional and by hand only. Claude cannot fetch the free Standard zip itself (itch.io's
      download needs a real click and the browser hands over at most 5 MB): **the user clicks Download on
      https://quaternius.itch.io/universal-animation-library (Standard, 15 MB, "No thanks, just take me to the
      downloads") and saves it in `assets/raw/quaternius/`.** Then: inspect its skeleton, write
      `maps/quaternius__cloudrig_rain.json`, teach `retarget-clips` the source (one file holds many actions).
   5a. **UAL contents** (free Standard): UAL1 + UAL2 = 86 actions on one 65-bone skeleton (`root, pelvis,
      spine_01-03, neck_01, Head, clavicle_l, upperarm_l, lowerarm_l, hand_l, index_01_l`...), GLB/FBX, in-place and
      root-motion (`_RM`) versions. Useful (~30): Idle, Idle_Talking, Idle_FoldArms, Idle_No, Yes, Idle_TalkingPhone,
      Walk, Walk_Formal, Jog, Walk_Carry, Sitting_Enter/Idle/Talking/Exit, PickUp_Table, Interact, Consume, Dance,
      Crouch, Fixing_Kneeling, Chest_Open, Farm_Harvest/PlantSeed/Watering, TreeChopping. Missing: emotional gestures,
      so `docs/MIXAMO_CLIPS.md` now lists only those 10 (optional, user downloads by hand).
      **Done 2026-12-03 (decision #36):** Claude downloaded all 10 through the user's logged-in Mixamo session in the
      in-app browser (FBX Binary, Without Skin, 30 fps, no reduction; settings verified in the dialog each time).
      3 first picks were wrong (surprised, namaste, point) and were replaced; `assets/raw/mixamo/SOURCES.txt` lists
      each file's exact Mixamo clip.
      **Quaternius wired in 2026-12-03 (decision #37):** `maps/quaternius__cloudrig_rain.json` (51 bones; UAL rest is a
      T-pose), `config/clip_sources/quaternius_ual.yaml` (32 curated clips: 4 idles, talk, phone, yes/no, walks, jog,
      sitting set, interact, pick up, eat/drink, open box, dance, crouch, kneel, lie-to-stand, 4 farming/village,
      push, throw). Retarget fixes found on the real Mixamo clip: meshes hidden while baking (8 min stall → seconds);
      correction passes for constraint-parented controls (CloudRig toes via ARMATURE constraint: 16° → 0.0°). Full run
      (10 Mixamo + 32 Quaternius) → `workspace/retarget_all.log`, contact sheet in `workspace/animations/meera_rain_v1/`.
      First full run: 41/42 at ≤ 0.056°, but YAML read the action `Yes` as `true`, and that failed clip's import
      left the UAL mannequin in the scene (it showed in every contact-sheet tile). Fixed: `"Yes"` quoted, non-text
      action names rejected (exit 78), every object an import creates is removed even on failure
      (`leftover_objects` in the report), one update per correction pass, warm start from the previous frame (about
      0.5 s/frame on Meera), per-clip progress lines. Re-run in progress.
      **Aarav (Snow v4.2) started 2026-12-03 (decision #38):** Snow is an *older* CloudRig generation than Rain (Rain's
      face map matches 4/19 bones, its FK map 11/52); Jay and Victoria share Snow's naming, Ellie differs again.
      Body maps written: `maps/{mixamo,quaternius}__cloudrig_snow.json` (root TORSO-Spine, FK-W-Foot, FK-Wrist,
      FK-Finger_*; `Properties` bone IK→0). Probe bake on the raw file: wave + UAL idle at 0.0°, poses look right.
      **Aarav certified B** (decision #40): face map `config/face_maps/snow_v4.yaml` (26 channels from the rig's
      driver ranges; contact sheet `workspace/certify/snow/contact_sheet.png` looks right), gaze 2.97°, heights eye
      1.62 m / head top 1.86 m, registry `config/registry/characters/aarav_snow_v1.yaml`, licence screenshot
      `assets/incoming/snow/licence_page.jpg`, voice Ritvik (`voices.yaml` id `aarav`). Hair is fine (bun is cropped
      by the face sheet). certify fixes: UDIM textures (Snow's 4K skin) and the licence-page gate (decision #15).
      Body libraries done 2026-12-03: Meera 42/42 clips (max 0.056°) → `assets/animations/cloudrig_rain/`, Aarav 42/42
      (max 0.056°) → `assets/animations/cloudrig_snow/`; catalog `config/registry/actions.yaml` has 84 entries.
      Body contact-sheet framing fixed (orthographic, sized to the rig); Meera's and Aarav's sheets were made before
      the fix and are too zoomed out; re-render them on their next bake. CI `--full` 303 passed, smoke PASS.
      **Ananya (Ellie v1) certified B** (decision #41): third rig generation `cloudrig_ellie`; body probe 0.0°; face
      map `config/face_maps/ellie_v1.yaml` (small stylised mouth; visemes read but subtle); gaze 0.53° measured from
      her 5° eye splay; head top 1.32 m. Licence screenshot saved. Her 42-clip bake is running
      (`workspace/retarget_ananya.log`). Voice samples for her in `workspace/tts_tests/ananya/` (Charvi, Vrinda,
      Ishwari, Jahnavi): user picked Charvi (decision #42). Meera's and Aarav's registry head_top values came from the old
      bounding-box method (both fine: no ponytail-like parts).
   5b. **User packs placed 2026-12-03** (copied from ~/Downloads, licences read from each zip): `assets/raw/quaternius/`
      UAL 1 + UAL 2 Standard (CC0, body animations); `assets/raw/sets/` Downtown City, Medieval Village, Stylized
      Nature MegaKits Standard (CC0); `assets/raw/character_kits/` Fantasy Races Kit Standard (Quaternius, commercial
      use OK, no credit), KayKit Adventurers 2.0 + Skeletons 1.1 (CC0).
   6. **Cast expansion (decision #35):** downloading 13 free Blender Studio humans (CC-BY) into `assets/incoming/`
      (`workspace/fetch_cast.log`): snow (made for Blender 4.1), einar, ellie, phil, jay, victoria, rex, spring,
      autumn, phileas, pip, gabby, lunte (Blender 2.8-3.6 era). Next: `check-character --all`, open the previews,
      rank them for roles, then licence-page screenshots for the keepers and certify (CloudRig ones first).
      **Graded 2026-12-03** (all CC-BY-4.0, all open in 5.2): B = snow, einar, ellie, phil, jay, victoria, rex,
      phileas, pip, gabby, lunte; C = spring (generic rig, 564k tris), autumn (dog, linked library). All B are
      CloudRig. Issues: phil and rex face +Y and pip faces -X at 4.8 m (normalize must rotate/scale; today it only
      checks); einar is realistic, 274k tris, 5 outside texture paths, 7 Python-only drivers. Suggested roles: snow
      (male lead; same rig generation as Rain), ellie (teen girl; L2 look), jay, victoria, phil, rex (supporting),
      gabby (child), phileas, lunte, pip, autumn (creatures, kids stories); einar and spring last.
   Metal renders are slower than the LOQ; keep test renders short and at preview quality.
4. **Needs the user or the LOQ (LOQ items wait for decision #29):**
   - TTS bake-off: Maya2 Native vs Chatterbox-hi vs ZONOS3-Mini vs VoxCPM2, with cloning from the user's clips (Spec §4.5).
   - LLM Hindi blind A/B. This needs `GEMINI_API_KEY` in `.env`.
   - Render benchmark on the LOQ.
5. Then P1 → P2 as in Spec §15. Close the remaining code gaps in CONTRACTS §6 during P1.

---

## 5. How the work was done (keep doing this)

- **Research:** verify every tool claim against primary sources: the repo LICENSE file, the HF licence tag, the model card. Check code and weights licences separately. Mark anything unverified "(unverified)". The open-source landscape changes monthly.
- **Code:**
  1. Implement.
  2. Test against the real Blender 5.2.5 headless.
  3. Have independent reviewers who must *reproduce* each finding before reporting it.
  4. Fix, giving each fixer **its own files**. In session 1 an agent edited files outside its brief, so state ownership explicitly.
  5. Run an integration pass that re-runs every reproduction plus the full test suite.
- **Multi-agent workflows** were used because the user opted in (ultracode). In a new session, use them only if the user opts in again. Otherwise work inline and suggest a review pass for substantive changes.
- **Network outages:** "ENOTFOUND" agent errors happened twice. Resume the workflow with `resumeFromRunId`, and first check that no file was left half-edited.

---

## 6. Gotchas learned (Blender 5.2, ffmpeg 9)

**Blender 5.2:**
- The engine id is `BLENDER_EEVEE`.
- Set `image_settings.media_type` *before* `file_format`.
- Collada import was removed: grade `.dae` as FAIL.
- `shape_key_add()` creates keys with value 1.0; set it to 0.
- Add-on properties live in `bl_system_properties_get()`, not `keys()`.
- `sys.exit(n)` in a `-P` script passes n through as Blender's exit code. `SystemExit("msg")` gives 1, and an uncaught exception gives 3 (with `--python-exit-code 3`).
- `-Y` blocks auto-run texts *and* Python drivers.
- Always open untrusted `.blend` files with `-Y`, and import FBX with `use_image_search=False, use_anim=False`.
- Linked libraries are read when the file opens, so they can only be recorded, not blocked.

**ffmpeg 9:**
- PNG frames carry an sRGB transfer tag into the output; stamp BT.709 with `setparams`.
- Burn subtitles with `ass=<file>:fontsdir=fonts:shaping=complex`, using names relative to `cwd` so nothing needs filter escaping.
- Homebrew's plain `ffmpeg` lacks libass; use `ffmpeg-full`.

**Other:**
- Metal crashed once when 16 preview renders ran in parallel. Keep inspections to 4 or fewer at a time.
- Treat downloaded files as untrusted. Give each download its own directory, pass paths as arguments, and run Python that reads them with `-I`. `check-character` already sandboxes zips: path traversal, size, member count and compression ratio are all checked.

---

## 7. File map

| Path | What |
|---|---|
| `orchestrator/main.py` | CLI: `doctor`, `smoke-test` / `--smoke-test`, `check-character [--all]` |
| `orchestrator/settings.py` | Loads `config/settings.yaml` + `.env` and resolves per-OS paths. No hardcoded machine paths elsewhere |
| `orchestrator/blender_runner.py` | Isolated Blender subprocess: minimal env, process-group kill, logs, C§2 exit mapping |
| `orchestrator/ffmpeg_tools.py` | ffmpeg self-check, ASS writer, encode, QC (ffprobe, black, freeze, silence, clipping, font) |
| `orchestrator/character_check.py` | Intake: locate model / zip / `rigged.*`, `source.yaml`, grading, reports |
| `orchestrator/licences.py` + `config/licences.yaml` | Closed allowlist licence gate, rf_hosts, denied tags and IP terms, credit lines |
| `orchestrator/exitcodes.py` | 0 / 2 / 3 / 65 / 66 / 70 / 75 / 78 (CONTRACTS C§2) |
| `blender_engine/inspect_character.py` | Pure bpy inspector: rig, face shapes (must move), textures, scripts, previews |
| `blender_engine/face_names.py` | ARKit-52, Oculus-15, VRM and CC name rules (no bpy; shared) |
| `blender_engine/smoke_scene.py`, `common.py` | Smoke render; version gate via `STUDIO_BLENDER_VERSION` (exit 78) |
| `config/quality_gates.yaml` | QC thresholds (CONTRACTS C§5) |
| `tests/` | Unit and Blender tests; `tests/fixtures/make_test_characters.py` builds the synthetic characters |
| `workspace/` (git-ignored) | `jobs/`, `output/`, `character_checks/<name>/`, `test_fixtures/` |
| `assets/incoming/` (git-ignored except README) | The user's character drop folder |

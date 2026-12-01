# Research: Open-Source Landscape and Plan Review

**Project:** Automated Hindi 3D Animation Studio. This reviews `Automated 3D Animation Studio - Claude Code Spec.md`.
**Date:** 2026-12-01.
**Constraints applied:** $0 (open source, local, or genuinely free tiers), commercial use allowed (monetized YouTube), and quality first.
**Hardware:** Dev is a MacBook Pro M1 Pro, 16 GB (Metal/MLX, no CUDA). Prod is a Lenovo LOQ with an RTX 5050 Laptop 8 GB (Blackwell sm_120), 24 GB RAM, Ubuntu 24.04.

**How to read this report.** Claims were checked against primary sources in a research pass and an adversarial verification pass; where they disagreed, the verifier wins. "(unverified)" marks estimates or secondary sources. RTX 5050 speeds are estimates until the Phase-0 benchmark. Appendix A gives links, licences and feasibility for every recommended tool.

---

## 1. Bottom line

1. **No open-source project does this end to end, so build the orchestrator described in the spec.** The closest projects are FilmAgent (Unity, no faces, needs the GUI) and project-gencom (Godot, no lip-sync). The 2025-2026 "AI director" projects (ViMax, VideoClaw, AniMaker, MovieAgent) generate pixels through paid APIs or datacentre GPUs. Borrow their patterns and a few MIT modules (§4.1).
2. **Keep Blender, pinned to 5.2 LTS** (5.2.5 today, supported until July 2028). Do not use "4.5 or 5.x": 5.0 removed the legacy Action API, Rain v4 targets 5.2, and the official Blender Lab MCP needs 5.1 or later. On Ubuntu, use the official tarball, because apt ships 4.0.2.
3. **Replace both TTS providers.** `tarun7r/vibevoice-hindi-7b` (MIT tag, 219 downloads) has undisclosed training data, research-only wording inherited from Microsoft, one voice and no emotion control, and needs about 8 GB of VRAM at 4-bit. `edge-tts` is not local and has no commercial grant. Run a Phase-0 bake-off: Maya 2 Native (Apache-2.0, best-evidenced), Chatterbox-hi (MIT, fits easily), ZONOS3-Mini and VoxCPM2 (both Apache-2.0). Develop on the voice you will ship.
4. **Drop the Antigravity proxy.** Its terms ban using its OAuth tokens outside the official runtime and using it as a "raw model proxy". Use the official Gemini API free tier with a local llama.cpp/Ollama fallback. Write the story as free text first, then convert it to schema JSON in a separate call.
5. **Drive lip-sync from the known script, not from ASR.** Pipeline: forced alignment with `vakyansh-wav2vec2-hindi-him-4200` (MIT) and `torchaudio.functional.forced_align`, then epitran G2P with schwa deletion, then Oculus-15 visemes plus a separate jaw channel. It runs on CPU and gives the same result on both machines. Ruled out: WhisperX's Hindi model (no licence, 72.6% WER), MMS aligners (CC-BY-NC) and Qwen3-ForcedAligner (no Hindi).
6. **The cast is the largest one-time job.** Rain v4 is the only free Blender Studio human rig built for 5.x. Snow v4 needs a 5.2 test, Ellie targets 3.3-3.6, Storm is subscription-only, and no free elder or child rig exists (`rain_elder` is fictional). Budget for garments, hair, identity shape keys and a face pose library per character; material swaps are not enough. Use MPFB2 (CC0) for elders and kids.
7. **Use one continuous master timeline, not shot islands.** TTS durations set absolute times; one performance per scene; cameras cut over it via timeline markers. Add a deterministic performance layer (gaze, blinks, head motion, listener reactions, gesture timing) and a rules-based camera/editor, because LLMs still get camera geometry wrong (VibePrevisBench: 66% of low angles came out at eye level).
8. **Mixamo remains the best free body library, but retarget it offline onto CloudRig controls.** Rain and Snow are CloudRig rigs, not Rigify. No co-speech gesture model is licensed for commercial use, so use a rule-based gesture scheduler. NVIDIA Kimodo (text-to-motion) and GEM-X (phone-video mocap) allow commercial use and can grow the clip library later.
9. **The render-time targets are 5-10× too optimistic.** Expect roughly 2-5 s/frame for 1080p EEVEE with real rigs, or 1.1-2.8 h per finished video including every stage. Thirty videos still need only 35-85 of the 720 hours in a month. Spend the headroom on 1080p, preview passes, QC and retries.
10. **Stage the QC and check content, not just files.** Order: ASR round-trip plus speaker similarity after TTS, geometric checks in Blender before render, pixel and VLM checks after render, then container, loudness and sync checks. All of it runs locally on MIT/Apache tools.
11. **For music, use the YouTube Audio Library plus a one-time curated ACE-Step 1.5 library** (MIT, commercial outputs allowed). MusicGen, YuE2, MMAudio, ThinkSound, TangoFlux and BBC SFX are non-commercial.
12. **The biggest business risk is YouTube's "inauthentic content" policy** (renamed 15 July 2025, not 2026), which targets templated, same-outcome, mass-produced series. A recurring cast is allowed if each episode tells a distinct story. You need a human series bible, novelty checks and a 5-minute approve/re-roll gate. Decide Made for Kids and Shorts vs 16:9 before building cameras.
13. **Generative video does not replace Blender on 8 GB.** Characters drift, shots need re-rolls, and it costs 2.5-8 GPU-h per video. At most, it is an optional Phase-6 hybrid for close-ups, gated by a Hindi blind test. MiniMax H3, the Hunyuan family, Ovi and FLUX.2 klein 9B are blocked by their licences.

---

## 2. Recommended stack (one row per stage)

Mac = M1 Pro 16 GB. RTX = RTX 5050 Laptop 8 GB with 24 GB RAM. Links are in Appendix A.

| Stage | Primary | Licence (commercial?) | Mac | RTX | Fallback |
|---|---|---|---|---|---|
| Orchestrator | Custom Python 3.12 runner: sqlite3 WAL, content-hash cache, subprocess per stage, GPU file lock | own (yes) | yes | yes | Huey SqliteHuey |
| Story writer | Gemini API free tier, A/B test `gemini-3.8-flash` vs `gemini-4-hydrogen` | API terms (yes; free data used by Google) | cloud | cloud | `gemma-4-31b-it` (same API), then local Qwen3.8-27B |
| Critic | `gemma-4-31b-it` via Gemini API | Apache-2.0 (yes) | cloud | cloud | local Gemma 4 26B-A4B |
| Planner + repair | `gemini-3.5-flash-lite`, schema built from the asset registry, Pydantic validators | API terms (yes) | cloud | cloud | Groq `qwen/qwen3.8-27b` strict JSON, then llama.cpp `json_schema` + Gemma 4 12B QAT |
| Prod TTS | **Bake-off winner.** Expected: Maya 2 Native | Apache-2.0 (yes) | yes (mlx-audio) | must test (7.7 GB steady) | Chatterbox-hi (MIT), Maya2 GGUF, ZONOS3-Mini |
| Dev TTS | Same engine through mlx-audio | MIT runtime (yes) | yes | n/a | Mithi v1 Flash (Apache, CPU); edge-tts only for smoke tests |
| Child/elder voices | Consented recordings, or VoxCPM2/ZONOS3 voice design frozen as reference WAVs | Apache-2.0 (yes) | yes | VoxCPM2 tight | Applio/RVC voice lock (MIT) |
| Text normalization | LLM writes Devanagari-only `tts_text`, then validator, NeMo-text-processing `hi`, indic-numtowords, lexicon | Apache/MIT (yes) | yes (conda pynini) | yes | engine's own normalizer |
| Forced alignment | vakyansh Hindi wav2vec2 + torchaudio `forced_align` | MIT/BSD (yes) | CPU | CPU | ctc-forced-aligner with the same model (never its default) |
| G2P, visemes, jaw | epitran `hin-Deva` + lexicon, Oculus-15 visemes + coarticulation (own code; OpenFaceFX helper) | MIT (yes) | yes | yes | Rhubarb phonetic, then OpenFaceFX `from-cues --coarticulate` |
| Face layers | Own `face_performance.py`: blinks, gaze, brows, head, all driven by F0/RMS | own (yes) | yes | yes | OpenFaceFX `--gestures` |
| Neural face (optional) | none by default | — | — | — | Audio2Face-3D v3.0, RTX only, A/B gated |
| Characters | Rain v4 re-dressed as Indian characters; Snow v4 after a 5.2 test; MPFB2 for elders/kids/extras | CC-BY / CC0 (yes, credit) | yes | yes | Ellie (pose bundle) after porting |
| Sets and props | Sketchfab CC-BY Indian modules, Blendkit free, Poly Haven/ambientCG CC0, shared STYLIZE node group | per asset (filtered) | yes | yes | TRELLIS.2 andrakis fork (commercial path) for props |
| Body clips | Mixamo (~80-120 clips, manual one-time download) + 100STYLE + Quaternius UAL | Adobe / CC-BY / CC0 (yes) | yes | yes | Kimodo-SOMA-RP-v1.2 offline batches |
| Retargeting | Own bpy retargeter, maps frozen as JSON, baked into per-rig action libraries | own (yes) | yes | yes | Retarget extension for building maps |
| Gestures | Rule-based scheduler: word timings + prosody | own (yes) | yes | yes | Kimodo "talking while gesturing" beds |
| Blender | 5.2 LTS (5.2.5), official binaries, pure-bpy engine | GPL (yes) | yes | yes | 5.3 only as a test bench |
| Renderer | EEVEE 1080p, 64 samples, raytracing, AgX, light linking, baked probes, PNG sequence | GPL (yes) | previews | ~2-5 s/frame (est.) | 720p/32 samples; Cycles+OptiX for thumbnails |
| Cameras/editing | Shot grammar, Toric solver, `camera_fit_coords`, safe zones, `ray_cast` occlusion, marker cuts | own (yes) | yes | yes | hand-placed camera Empties per set |
| Music | YouTube Audio Library + curated ACE-Step 1.5 cues | YT / MIT (yes) | yes | yes | Stable Audio 3 small (register; <$1M) |
| SFX | Sonniss GDC + Freesound CC0 + Kenney CC0 | yes | yes | yes | MOSS-SoundEffect v2 (Apache) |
| Mix/loudness | numpy sample-accurate timeline, envelope ducking, 2-pass `loudnorm` to -14 LUFS / -1.5 dBTP | BSD/MIT/LGPL (yes) | yes | yes | `sidechaincompress`, ffmpeg-normalize |
| Subtitles | pysubs2 → ASS → libass (`shaping=complex`, OFL font) + SRT sidecar | MIT/ISC/OFL (yes) | `ffmpeg-full` | pinned 9.1 | soft SRT only |
| Encode | libx264 High, `-tune animation`, CRF 17-18, closed GOP 12, BT.709, AAC 384k | GPL build (yes) | yes | yes | `h264_nvenc` |
| TTS QC | IndicConformer-600M (CPU ONNX) + Whisper large-v3 CER, ECAPA, Silero VAD | MIT/Apache (yes) | yes | yes | Qwen3-ASR-1.7B, IndicWhisper |
| Geometric QC | bpy `--qc-only` pass: overlaps, framing, occlusion, T-pose, missing images, lip gap | own (yes) | yes | yes | — |
| Visual QC | Qwen3.5-9B/4B via Ollama on contact sheets, JSON answers, soft flags only | Apache-2.0 (yes) | yes | 4B yes, 9B tight | Gemma 4 E2B |
| Final QC | ffprobe, black/freeze/silence/ebur128 checks, VMAF, frame and sample counts | yes | yes | yes | ffmpeg-quality-metrics |
| Publishing | YouTube Data API `videos.insert`; set `selfDeclaredMadeForKids`, `containsSyntheticMedia` | free (yes) | yes | yes | manual upload |
| Dev MCP | Official Blender Lab MCP, dev Mac only | GPL-3 (yes) | yes | don't install | `mcp-for-blender`, telemetry off |
| Generative video | none for v1-v5 | — | no | — | Phase 6: LongCat-Video-Avatar 1.6 via WanGP (MIT) for close-ups |

---

## 3. Spec corrections, in priority order

Details for each item are in §4. Apply these to the spec before building.

1. **§1.1 #1:** pin **Blender 5.2 LTS** on both machines. On Ubuntu, use `/opt/blender-5.2.5/blender` from the official tarball, not apt or snap. Assert `bpy.app.version[:2] == (5, 2)` in `build_scene.py`.
2. **§3.2 TTS:** remove VibeVoice-Hindi-7B and edge-tts and add the Phase-0 bake-off (§4.3). The interface becomes `generate_batch(list[LineSpec]) -> list[LineResult]`, run as one subprocess per engine venv with JSONL I/O.
3. **§2/§3.1 LLM:** use the Gemini API free tier behind an `LLMProvider` interface with a fallback chain. Run creative passes as free text and the planner as schema JSON. Generate enums from the registry. Use Pydantic plus semantic validators and allow at most 3 repairs. **Send no temperature/top_p/top_k to Gemini 3.x/4.**
4. **§2 step 2:** replace WhisperX with known-text CTC alignment, epitran, Oculus-15 visemes and a jaw channel. Add a code guard that rejects `cc-by-nc*` or unlicensed weights.
5. **§2 step 3:** write `resolved_trace.json` (the master timeline) after TTS. Blender reads only this file, plays one performance per scene, and switches cameras with `TimelineMarker.camera`. Add a performance generator and a camera/editor engine.
6. **§3.3 characters:** use Rain v4, Snow v4 (after a test) and MPFB2. Drop Ellie and `rain_elder`. Every character must pass a contract (visemes, jaw, emotions, blinks, brows, eye target, aim, hand sockets, heights, postures, credit).
7. **§3.3 animations:** about 40 action_ids × 3-5 variants, retargeted offline to CloudRig. Use slotted actions and set `NlaStrip.action_slot` explicitly, because clips without a slot silently do nothing.
8. **§3.3 render, Phase-4 gate:** use the measured budget (§6) instead. Default to 1080p, render a resumable PNG sequence with one process per episode, and encode once.
9. **§1.2:** isolate RAM as well as VRAM. Use a GPU file lock and process-group kill. Change the gate to "no compute apps listed, memory back to baseline ±100 MB". The job must assert that the NVIDIA GPU (not the iGPU) was used.
10. **§1.1 #4:** core venv on Python 3.12 with uv, plus one venv per engine. Use `ffmpeg-full` on the Mac and a pinned ffmpeg 9.1 on Ubuntu.
11. **§2 step 4:** build episode audio once from the timeline at 48 kHz. Use envelope ducking and two-pass linear loudnorm. Burn ASS subtitles and also ship an SRT sidecar. Use the §4.10 encode settings and no per-shot concatenation.
12. **§2 step 5:** stage QC (§4.11) with a failure taxonomy: retry transient errors, re-seed stochastic ones, fail fast on deterministic ones, and send VLM flags to review.
13. **Headless flags:** the Rain and Snow rig scripts need auto-exec. Run with `-y` only after an asset audit, and check `bpy.app.autoexec_fail`. A `--disable-autoexec` runner would silently break these rigs.
14. **§3.4 MCP:** make the Blender Lab MCP primary. The community fallback is `uvx mcp-for-blender` (not `blender-mcp`, which resolves to a stale 2.0.0) with `DISABLE_TELEMETRY=true` and `BLENDER_MCP_SAFE_MODE=1`. Run both on the dev Mac only.
15. **§6 guardrails:** list the 5.x API breaks (§4.8). Bundled `numpy` is allowed inside `blender_engine/`.
16. **New sections:** licence registry and credits (§8), policy gates (§7), schema v2 (§9), reordered roadmap (§10), and an explicit format decision.

---

## 4. Stage-by-stage findings

### 4.1 Foundation: build it, borrow from these

| Source | Take | Licence |
|---|---|---|
| FilmAgent (arXiv 2501.12909) | Critique-Correct-Verify loop; per-line schema; shot length equals audio length; **272 hand-placed cameras across 15 sets** | Paper only. The Unity dataset is now disabled on HF and ChatTTS is CC-BY-NC |
| project-gencom | Flat resolved event trace played by a dumb player; speaker-cut "Director"; punchline tags that trigger SFX | MIT |
| GEST-Engine (arXiv 2604.10383) | Tool-constrained plan building. Executable plans: 0/50 staged vs 20/25 with tools | MIT repo |
| brief2mp4 | Delivery QC list; "can't measure = INCOMPLETE, never PASS"; contact sheets | MIT |
| 3d-animator-skill | Lip QA: p/b/m closure, jaw-velocity cap | MIT |
| blender-cli | `exec --check` 4.x→5.x API-drift lint | MIT |
| AnyShot `camera/camrig.py` | Pure-bpy easing, seeded handheld noise, spring follows. Vendor it, not the paid runtime | MIT |
| MM-StoryAgent | Story evaluation rubric | Apache-2.0 |

**Avoid:** VideoClaw and ViMax (paid video APIs), AniMaker and MovieAgent (no licence, 14B video models), OpenMontage (AGPL + paid APIs), LL3M (non-commercial), BlenderGPT/BlenderLLM (stale LLM-written bpy), MoneyPrinterTurbo's Hindi renderer (Pillow without Raqm breaks Devanagari; YouTube-sourced BGM), ShortGPT, short-video-maker, and switching to Unreal or Unity.

### 4.2 Story and planner

**Access.** Antigravity's terms (checked today) prohibit "(a) using … credentials (such as OAuth tokens) … outside the official Antigravity runtime" and "(b) … repurposing the Antigravity harness to act as a raw model proxy". The Gemini API free tier (verified on the pricing page) covers `gemini-4-hydrogen`, `gemini-3.8-flash`, `gemini-3.6-flash`, `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite` and Gemma 4.

- **Quotas are unpublished.** Community readings from October 2026: about 5 RPM / 20 RPD for 3.8 Flash, 15 RPM / 500 RPD for Flash-Lite, and 30 RPM / 14,400 RPD for Gemma 4. Limits apply per project, so use one project; extra projects trigger `403 FREE_TIER_VERIFICATION_REQUIRED`. Quotas reset at midnight Pacific, which is 13:30 IST in winter and 12:30 IST in summer.
- **Terms.** Free-tier data may be human-reviewed and used for training, so send fiction only. Google claims no ownership of outputs. You must be 18 or older. The terms also bar use "as part of a … service directed towards … individuals under the age of 18". For a Made for Kids channel, prefer local LLMs.
- The free tier has no Search grounding and no Batch. `gemini-3.1-flash-lite` shuts down on 2027-05-07, so pin `gemini-3.5-flash-lite`.

**Evidence (EQ-Bench Creative Writing v3, English Elo).**

| Model | Elo |
|---|---|
| Muse-Glimmer-30B (open) | 1804 |
| gemini-3.8-flash (high slop score, 22.6) | 1744 |
| Qwen3.8-27B | 1670 |
| gemini-3.5-flash-lite | 1559 |
| gemma-4-31B | 1369 |
| gemma-4-12B | 1290 |
| `gemini-4-hydrogen` (released Nov 2026) | not yet scored |

No Hindi creative-writing benchmark exists. Native-speaker critiques praise Gemini's colloquial register but flag text that is "planned in English, rendered in Hindi", gender-agreement slips and chandrabindu errors. **Run a 10-prompt native-speaker blind test.**

**Pipeline.**
1. Premise: a human one-liner, or LLM options filtered for novelty. Use Qwen3-Embedding-0.6B (Apache) and require cosine < 0.85 against the last 60 loglines and outcomes.
2. Beat sheet: rotate at least 6 templates (hook-question, misunderstanding comedy, mini-mystery, folk tale with an original twist, role reversal, kindness callback).
3. Free-text Hindi script of 8-12 lines and about 100-130 words, calibrated against measured TTS speed. Writing rules:
   - बोलचाल की हिंदी, at most 12 words per sentence, numbers written as words.
   - State each character's gender, age and relationship so verb agreement and आप/तुम/तू are correct.
   - At most 1-2 loanwords per line. No brands, real people, or medical, legal or financial advice.
4. Critic (`gemma-4-31b-it`, a different model family) returns rubric JSON:
   - Scores: hook in the first 3-5 s, clarity, natural spoken Hindi, agreement, distinct voices, cultural specificity, payoff, pacing, originality.
   - Policy flags: brands or real people; **animals in exaggerated distress**; repetitive violence or loss.
   - Refine at most twice while any score is below 7.
5. Planner (`gemini-3.5-flash-lite`) produces v2 JSON. Restrict enums to the episode's cast and set: Gemini ignores `minLength`, `maxLength` and `uniqueItems`, and rejects large schemas.
6. Validators check that speakers are in the cast, markers exist and are unique, actions suit the rig and posture, SFX and BGM ids exist, and estimated duration is 52-62 s. Errors go back verbatim, up to 3 rounds. Then fall back to Groq `qwen/qwen3.8-27b` `strict: true` (verified; 8K TPM cap), then local llama.cpp grammar decoding.
7. After TTS, if the total is outside 50-62 s, return only the offending lines to the refiner.

**Local models.** Mac: Gemma 4 12B QAT Q4_0 (6.98 GB). LOQ: Gemma 4 12B (`-c 8192 -ctk q8_0`), Qwen3.5-9B (5.7 GB) for repair, Gemma 4 26B-A4B (14.4 GB, 17.7 GB peak) with `--n-cpu-moe`. Qwen3.8-27B and Muse-Glimmer-30B write best but are slow with offload, so run them overnight (unverified). Muse Glimmer's policy forbids presenting output as human-written. OpenRouter free is only 50 RPD.

### 4.3 Hindi TTS and the voice cast

| Engine | Licence | Evidence | RTX 8 GB | Mac | Verdict |
|---|---|---|---|---|---|
| Maya 2 Native (2.5B, 20 voices, cloning, normalizer) | Apache-2.0 (Mimi codec CC-BY-4.0: credit it) | VoiceArena Hindi #9 (Elo 1049), statistically tied with ElevenLabs v3 (1048). The arena entry is dated July 2026 with no checkpoint revision, so it may reflect the hosted model. Vendor CER 1.5-2.1% | 7.7 GB steady + 0.5 GB context, 9.2 GB load peak: **assume no fit until measured** | mlx-audio ≥0.6.9 | Favourite |
| Maya2-Native-GGUF | Apache-2.0 | Q8 parity cos 0.99999 (English test) | Q8 1.9 GB + 0.8 GB mmproj (ROCmFPX llama.cpp fork) | unknown | 8 GB route. Check normalizer and cloning |
| Chatterbox Multilingual V3 + Hindi pack | MIT, PerTh watermark on by default | Vendor CER 2.55-6.72% on one page, 6-8% on another; 0 HF downloads; retired by vendor in Aug 2026 | yes (~3.5-5 GB). Source install with torch ≥2.7 cu128, because the PyPI pin (torch 2.6) lacks sm_120. Hindi loader only in the HF Space | PyTorch MPS | 8 GB-safe fallback |
| ZONOS3-Mini (~100M active) | Apache-2.0 | 2 Hindi voices; cloning without transcript; emotion, pace, whisper and age controls; no Hindi metrics or normalizer | likely (ggml CUDA) | official MLX | Bake-off + voice designer |
| VoxCPM2 (2B) | Apache-2.0 | Hindi WER 19.7 with a Whisper judge, CER 0.79 with a Gemini judge | tight (~8 GB) | MLX 4-bit | Bake-off + child/elder design |
| Gemini 3.8 Flash TTS (free, cloud) | API terms | VoiceArena #4 (1097) | cloud | cloud | Optional; never mix engines within one character |
| vibevoice-hindi-7b | MIT tag, research-only text inherited | Author demo only | ~8 GB at Q4 | no | **Avoid** |
| edge-tts | LGPL-3 library; Microsoft service | 2 Hindi voices, no custom SSML | cloud | cloud | Smoke tests only |

**Blocked (non-commercial):** OmniVoice, Voxtral-4B-TTS, Fish S2 Pro/drama-3, rumik-oss-1, higgs-tts-3-4b (has Hindi), DhVaani-0.5, MiraTTS, XTTS-v2 (CPML), F5-TTS base, MMS-TTS, Piper `hi_IN` pratham/priyamvada. **No Hindi:** Qwen3-TTS, CosyVoice3, IndexTTS-2. **Weak:** Kokoro (Hindi graded C by its author), Audio8-TTS (CER 9.2), Magpie (English personas), Indic-Speak (2 voices, no cloning).

**Bake-off (Phase 0, on the LOQ).** Use 40 lines covering every emotion, numbers, Hinglish, 1-2 word interjections and long lines. Measure blind native-speaker preference, two-ASR CER, ECAPA consistency across 10 takes, VRAM/RAM peaks and RTF. If Maya2 wins but does not fit, try these in order:
1. Build the fp16 depth decoder on CPU first, set `capacity` to 512-1024, run the display on the iGPU, and set `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True`.
2. Use the GGUF build.
3. Serve Maya2 from the Mac over LAN with the mlx-audio server.

**Cast.**
- **Adults, young voices and narrator:** use Maya2's Hindi-trained built-ins, picked by blind test (e.g. Ritvik, Ishwari, Vrinda, Abhay, Shaunak, Nakul, Malini, Vasant, Vaidehi, Satvik).
- **Child and elder voices:** no open model ships them. Best is consented recordings. Otherwise use VoxCPM2 or ZONOS3 design with Parselmouth/WORLD shaping (children: formant ratio about 1.12-1.18, F0 about 280-320 Hz). Freeze the result as reference WAV plus transcript. If the voice drifts, train Applio/RVC on 20-30 minutes of approved output.
- **`config/voices.yaml`:** per voice, store engine, voice or per-emotion reference, seed policy, model revision, ECAPA centroid and credit.
- **Seeds:** `sha1(episode:line:attempt)`, with `max_seats=1`, since batching changes Maya2's random stream.
- **Interjections:** keep a pre-generated bank (अरे!, हाँ), because 1-2 word prompts are unstable.

### 4.4 Hindi text normalization

- The planner emits `subtitle_text` and `tts_text`. `tts_text` is Devanagari only, with loanwords transliterated into Devanagari and numbers, dates and currency spelled out.
- A validator rejects `[A-Za-z0-9]` and auto-repairs with indic-numtowords (MIT) and NeMo-text-processing `hi` (Apache; pins `pynini==2.1.6.post1`, use conda-forge on Mac). Then apply `config/hindi_lexicon.yaml`, then the engine's normalizer.
- **The same string goes to TTS and the aligner.** Unicode NFC already decomposes the nukta letters U+0958-095F into base + U+093C, which matches the vakyansh vocab. Strip ZWJ/ZWNJ.
- IndicXlit (last release 2022, depends on fairseq) belongs in an isolated env only.

### 4.5 Lip-sync and facial performance

**Per line, on CPU, outside Blender:**
1. Take the normalized text and a 16 kHz mono WAV.
2. Compute vakyansh emissions. It is MIT-licensed, about 95M params / 378 MB, with a 67-token Devanagari vocab; blank `<pad>`=1, word separator `|`=4. CV-hi WER is 33.2%, against 72.6% for WhisperX's default. `forced_align` (still in torchaudio 2.11) runs on CPU and has no MPS kernel.
3. Convert CTC spikes into segments using midpoints between tokens (20 ms frames).
4. G2P with epitran `hin-Deva` (MIT, v1.35.3), which handles schwa deletion and homorganic anusvara. Split a consonant span into C (about 45%) plus ə only where the schwa is kept.
5. Map phones to Oculus-15 visemes:
   - प फ ब भ म → PP (weight ≥0.9 for at least one frame). फ़ and व → FF, but व → U next to rounded vowels.
   - Dental and retroflex stops → DD. न ण ल → nn. र → RR. स and ज़ → SS. श ष च छ ज झ → CH. Velars → kk.
   - आ = aa 1.0, अ = aa 0.5, इ/ई → I, उ/ऊ → U, ए → E, ओ/औ → O.
   - Anusvara before a labial → PP. Geminates hold their closure.
6. Coarticulate on a 100 Hz grid, low-pass, then sample at 24 fps. Lead the audio by 1-2 frames, merge vowels shorter than 30 ms, and allow at most 2 mouth visemes active at once.
7. Drive the jaw as its own channel: openness × (0.6 + 0.4 × normalized RMS), smoothed with a 60 ms spring.
8. Write `lipsync/<line_id>.json`. Blender reads only this JSON.

**On the rigs.** I inspected the Rain v4 .blend directly. The face is bone-driven (`CTR-Lip_*`, `CTR-Eyelid_*`, `CTR-Eyebrow_*`, `MSTR-Mouth`, `ACT-*` action constraints). It has tongue, teeth and gums, and mesh hair. It has **no viseme shape keys, no autoblink and no pose library**.

Author these once per character: 15 visemes, `JAW_open`, 6 emotions, `BLINK_L/R`, `BROW_up/down`. Make each a **single-key** pose Action, because a 2-key rest→pose action on a shot-long strip ramps across the whole shot. Give each pose its own NLA track with `blend_type='COMBINE'` and `use_animated_influence=True`, key only `strip.influence`, and set `action_slot`.

The Blender demo bundle "Ellie pose library v2.0.0" (CC-BY, 4.0 format) has studio-made Aa/Ee/Eh/Oo/Uu mouths and 9 expressions. Use it as the template, and add MBP, FV and L. MPFB2 characters use shape keys (visemes02). That pack is "Autogenerated", so test it in close-ups.

**Procedural face layer:**
- **Blinks:** exponential intervals of 1.5-7 s. Force blinks at gaze shifts and line starts. Shape: close over 2 frames, hold 1, open over 3-4.
- **Gaze:** the eye target follows a smoothed look-at Empty on the addressee. Add 1-3° saccades. The speaker averts gaze 15-25° at the start of long lines.
- **Head and brows:** brow raise on F0 peaks above +1 SD (librosa `pyin`), at most one per 1.5 s. Head nods on phrase-final falls, plus 0.5-1.5° noise.
- **Listener:** backchannel nods.
- **Emotion:** 0.6-0.9 influence, masked while rounded visemes are active.

**Fallbacks and options:**
- Rhubarb 1.14 `-r phonetic` (MIT), then OpenFaceFX `from-cues --coarticulate`.
- allosaurus (GPL-3) as a subprocess.
- Parrot Lipsync is **downgraded**: no Linux x64 build for Blender 5.1+, cp310 wheels where Python 3.13 is needed, and a GPL/MIT licence conflict.
- OpenFaceFX (MIT) can supply coarticulation and gestures behind our code. Its default tokenizer drops Devanagari, so feed it timed IPA phones.
- **Audio2Face-3D v3.0** (SDK MIT, NVIDIA Open Model License weights, commercial use OK, Blackwell listed) is an optional RTX-only layer at 30-50% under the text visemes. Hindi is untested; the only evidence is a 2023 forum complaint. It needs CUDA 12.8-12.9 and TensorRT 10.13+, and Audio2Emotion has custom gated terms. Cache its curves as JSON so the Mac stays in parity.

**Avoid:** WhisperX alignment, MMS aligners, Qwen3-ForcedAligner, IndicMFA (no licence), FLAME/VOCASET models, NeuroSync (gated), the Charley3d add-on, and pixel lip-sync (LatentSync, MuseTalk) on your own rigs.

**Phase-1 benchmark:** compare emission models on 20 hand-checked lines: vakyansh, Meta Omnilingual CTC-1B v2 (Apache, ~3 GiB), `ai4bharat/indicwav2vec-hindi` (Apache, gated) and ZIPA CR-CTC base (CC-BY-4.0, never the `-ns` NC variants). A later upgrade is an MFA acoustic model trained on your own TTS output.

### 4.6 Characters, sets and props

**Blender Studio rigs** (CC-BY; credit e.g. "Rain Rig (CC) Blender Foundation | studio.blender.org"):

| Rig | Status | Notes |
|---|---|---|
| Rain v4 | Free, built for 5.2 LTS (12 Nov 2026, 64 MB) | Scripts auto-run. Jeans, top and scarf need replacing |
| Snow v4 | Free, Blender 4.1+, 106 MB | Smoke-test headless on 5.2 |
| Sprite Fright cast | Free, but "requires 3.3-3.6, may break" | Porting project |
| Storm, Mikassa, Vincent, One, Critter Evolved | €11.50/month subscription | Not $0 |
| Einar | Free | Realistic; driver bug |

**Indianizing (one-time, about 2-5 artist-days per character, unverified):**
- **Garments:** start from Sketchfab CC-BY meshes ("Mom dress" saree, Traditional Saree, Kurta and palazzo, Indian Man in Dhoti). Bind with Surface Deform or weight transfer. For the saree, use skinned pleats plus a 6-10 bone pallu chain.
- **Secondary motion:** bake once per action clip with Wiggle 2 v2.4.0 (GPL) into NLA strips. No runtime cloth simulation.
- **Identity:** mesh hair, a skin-tone input, accessories, sculpted identity keys, and a bone-scale layer for kids and elders.
- **MPFB2 2.0.18** (CC0 assets, GPL code, 4.2+) generates elders, kids and extras with Rigify faces and viseme/ARKit packs. Its skins01 pack includes CC0 Indian skins. Its semi-realistic look needs a side-by-side test next to Rain.

**Sets:**
- **Sketchfab CC-BY:** temple kit (8.3k tris), autorickshaw (8.1k), charpai, panipuri/thela carts, chai glass, kadai, "Class Room | Indian Classes", Indian Compact Kitchen (1M tris, decimate), haveli, huts.
- **Blendkit free (RF/CC0):** tea glass and pot, copper vessel, hand pump, roti stack, cricket ball, village shelter.
- **Poly Haven CC0:** Brass Diya Lantern, brass pots. Also ambientCG and Kenney (CC0).
- **Gate every Sketchfab model:**
  - Re-check the licence on the model page. Near-duplicates differ: one "India temple wall" is CC-BY-NC, another CC-BY.
  - Reject NC, ND, SA, Editorial and `createdwithai`/`meshy` tags, stock re-uploads, celebrities and brands.
  - Archive downloads locally.
- **Style:** unify everything with a STYLIZE node group. StableGen + SDXL (GPL, about 8 GB) can re-project a painted style.
- **Devanagari signage:** Z-Image-Turbo only renders English/Chinese text, and Blender text objects may not shape Devanagari (unverified). Render signs to PNG with a HarfBuzz tool and use them as textures.

**AI props (one-time, on the LOQ):**
1. Concept image with Z-Image-Turbo (Apache, 16 GB target, so use GGUF on 8 GB) or FLUX.2 klein **4B** (Apache).
2. Cut out with BiRefNet (MIT).
3. Build the mesh with TRELLIS.2 via the **andrakis fork with `TRELLIS_UV_RASTERIZER=torch` and `TRELLIS_NO_REMBG=1`**.
4. Decimate to 5-30k tris and stylize.

The default TRELLIS.2/Pixal3D/TripoSG pipelines pull in RMBG-2.0/1.4 (non-commercial), and TRELLIS.2's bake imports nvdiffrast (research/evaluation-only licence). DINOv3 is gated but permissive. Complex inputs OOM (decoder peaks 10-11 GB), so feed single simple objects at 512-1024 and retry on failure. The fork measured 11.7-14.6 GB of RAM.

Fallbacks: TripoSG (MIT, 8 GB, geometry only; swap its remover) or SF3D (about 6 GB, Stability Community licence). Pixal3D is demoted because it needs 14 GB. Never use AI meshes for speaking faces. Rig animals and extras with Mesh2Motion (MIT, CC0 animations).

**Avoid:**
- Hunyuan3D: its licence bans displaying output in the EU/UK/South Korea.
- Non-commercial or research licences: FLUX.1-dev, FLUX.2-dev, klein 9B, Qwen-Image 2.1, Tripo free tier, MeshAnything, Puppeteer.
- Wrong fit: AccuRIG (Windows), MetaHuman (photoreal), VRoid (anime).

### 4.7 Body animation, gestures and mocap

- **Mixamo.** The official FAQ allows royalty-free commercial use, but not redistributing raw files or using them for ML training. Download about 80-120 clips by hand (no scraper scripts) and keep the raw FBX out of every repo.
- **Retarget offline per rig:** `blender -b rig.blend -P tools/retarget_library.py -- --src … --map maps/mixamo__rain_v4.json`.
  - Transfer world-space rotations with rest-offset correction and scale the hips by leg-length ratio.
  - Resample 30→24 fps by slerp sampling, and bulk-write keys into channelbags.
  - Read the CloudRig control and IK/FK property names via the MCP.
  - The Retarget extension (GPL, v6.0.1, Blender 5.0+, "convert to Rigify/CloudRig") is useful for prototyping maps, which you then freeze as JSON.
- **Catalog** each clip: action_id, variant, rig, source, licence, attribution, posture, loopable, stroke frames, contacts, emotion tags, mirrorable. Render a certification contact sheet (action × character × key camera) for one human review.
- **Other libraries:** 100STYLE (CC BY 4.0, 100 walk styles), Quaternius UAL1/UAL2 (CC0, partly free; UAL2 released Jan 2026), ACCAD (CC BY 3.0), CMU (OK inside commercial products, no resale), KinemIQ (pre-unified), Mesh2Motion (CC0 animals).
- **Gesture scheduler:**
  - Prominence = z(RMS) + z(F0), boosted after pauses longer than 250 ms.
  - Strokes 1.2-2.0 s apart, scaled by emotion. Land the stroke frame 2-4 frames before the word.
  - Optional `gesture_hint` enum (namaste, point_self, shrug).
  - Procedural Indian head wobble: ±4-8° at 2-3 Hz. Listener nods.
- **Kimodo-SOMA-RP-v1.2** (Apache code, NVIDIA Open Model License weights, "ready for commercial use"; avoid the SMPLX variant, which is NC):
  - Runs on the LOQ with `TEXT_ENCODER_DEVICE=cpu` in under 3 GB VRAM. The bf16 Llama-3-8B encoder needs about 16 GB RAM, so close Blender first.
  - Linux/Windows only. You must accept the gated Llama 3 licence.
  - English prompts, at most 10 s. It "cannot create cartoon motions".
  - On World2Motion, HY-Motion beats it on every quality metric (jerk 3.4 vs 35.1, foot skate 1.25% vs 6.07%). Keep post-processing on, generate 6-8 samples, reject on jerk/skate, and low-pass.
  - Use it for gap-filling: namaste, elder- and child-style talking.
- **GEM-X** (Apache code, NVIDIA Open Model License weights, same SOMA skeleton as Kimodo):
  - Replace its default detector (trained on non-commercial Human-Art data) with a fixed box on tripod shots.
  - There is no BVH export. Use RGBMoCap's GEM-X path (MIT, experimental Linux AppImage) or write a converter.
  - Expect minutes per 10 s clip (unverified). Never use GEM-SMPL/GENMO (NC).
- **v1 staging:** stand; sit on calibrated `chair_x.seat` markers; walk in-place cycles along marker paths at stride-matched speed; run a foot-lock pass; attach props with Child Of and keyed influence.
- **Variety:** a seed of hash(project, shot, character) selects variant, offset, speed (0.9-1.1), mirroring and noise. Penalize variants used in the last 5 videos (`motion_usage` table). An optional exaggeration filter (k = 1.1-1.3) gives a punchier read.
- **Avoid:** HY-Motion (territory display ban; needs 24-26 GB), HumanML3D/AMASS models, SMPL-based mocap (GVHMR, WHAM, TRAM, 4D-Humans, FlowHMR), EMAGE/BEAT2 (NC SMPL-X), Seamless, ZeroEGGS, Bandai Namco, BONES-SEED (entities under $1M only), Cascadeur/DeepMotion free tiers, MotionBricks sample BVH.

### 4.8 Blender, rendering and cinematography

**Facts.**
- 5.2 LTS was released on 14 Jul 2026; 5.2.5 is from 24 Nov 2026. 5.3 (10 Nov 2026) is not LTS.
- Blender 5.1+ bundles Python 3.13, so add-ons with compiled wheels need cp313 builds.

**5.x API breaks:**
- `action.fcurves`, `groups` and `id_root` are gone. Use `bpy_extras.anim_utils.action_ensure_channelbag_for_slot(action, slot).fcurves.ensure(...)` and `NlaStrip.action_slot`.
- The engine id is `BLENDER_EEVEE`.
- `scene.node_tree` is now `scene.compositing_node_group`.
- Set `media_type` before `file_format`.
- EEVEE bloom is removed; use the Glare node in Bloom mode.
- The Z pass is now Depth.
- GN modifier inputs live in `modifier.properties.inputs` (5.2).
- The log format changed in 5.0, and user site-packages are no longer loaded since 5.1.

Add fake-bpy-module-5.2 (MIT) and pyright to CI.

**Runner.**

Build:
```
$BLENDER_BIN -b -y --factory-startup --python-exit-code 3 --log-level info <set>.blend \
  -P blender_engine/build_scene.py -- --plan …/resolved_plan.json --out …/scene.blend
```

Render (`-o`, `-s`, `-e` come after the .blend and `-a` comes last):
```
… scene.blend -E BLENDER_EEVEE -o //frames/f_###### -s 1 -e 1440 -a
```

`--factory-startup` resets preferences, so enable OptiX in script for Cycles thumbnails. Run a one-time **asset audit**: list auto-run texts, scripted drivers and missing files.

**EEVEE final preset** (names checked against the 5.2 API):

| Setting | Value |
|---|---|
| Output | 1080p, 24 fps, `taa_render_samples=64` |
| Ray tracing | `use_raytracing`, SCREEN method, scale 1, denoise on |
| Lighting | Fast GI on; shadow rays 2 / steps 6; `shadow_pool_size='1024'` |
| Camera | 3% overscan; 0.5 motion-blur shutter; jittered DOF focused on the head bone (`focus_object`, `focus_subtarget`) |
| Colour | AgX; dither 1.0 |
| Characters and sets | Light/shadow-linked character key/fill/rim lights; probes baked per set; textures ≤2K; Simplify subdivision 2 |

Previews use 480p at 4 samples for QC and 540p at 16 samples on the Mac. Cycles + OptiX is for thumbnails only: about 10-30 s/frame, and the low-sample denoise flickers. Render each video on a single machine, because Metal and NVIDIA output differ.

**Throughput.** Render one Blender process per episode so shaders compile once. Two concurrent instances gave 1.33× on an RTX 4060 8 GB and 2.0× on a 3060 Ti (PseudoRenderingFarm data). Expect less on character scenes, so benchmark it in Phase 0 and implement it natively. Real-ESRGAN 720p→1080p upscaling is a last resort. Never use RIFE on dialogue shots.

**Camera/editor engine (deterministic):**
- **Inputs.** The LLM gives only an intent per event: establish, dialogue, reaction, emphasis or insert. The axis of action comes from the markers plus an `axis_A_B` Empty, and one side holds per scene.
- **Shots and lenses.** Candidate shots: wide, two-shot, OTS A/B, MCU A/B, CU A/B. Lenses: 24-28 mm, 35 mm, 50 mm, 65-85 mm.
- **Framing.** Fit head, eye and chin samples across the whole shot (`camera_fit_coords`). For two-shots and OTS, use a Toric solver with A at x=0.33 and B at x=0.67. Reject positions outside per-set safe-zone Empties, or where a `ray_cast` to the face is blocked.
- **Camera motion.** Lock the camera off by default. Follows track a baked, Gaussian-smoothed `look_target` (Smooth modifier first in the stack), never the raw head bone.
- **Cutting rules.** Open on a wide or two-shot. Cut to the speaker on the same side of the line. On lines longer than 4 s, cut away for a reaction at about 60%. Minimum shot length 36 frames. Never repeat a preset twice in a row, and change angle by at least 30°. Use J/L cuts of 4-6 frames. Rack focus via constraint influence over 10-14 frames. Seed lens, height and angle per episode.
- **Fallback:** hand-placed camera Empties per set.
- **Why deterministic:** in VibePrevisBench, only 4% of orbit requests stayed orbits. Its 80.6 score is the oracle best-of-11, not a single agent.

**Dev MCP.** Install the Blender Lab MCP (GPL-3, add-on minimum Blender 5.1.0) **from source**, because its pip name collides with another package. Use `*_for_cli` for headless inspection and `search_api_docs` for API lookups. It runs unguarded code, so use it only on the dev Mac with trusted files. Not needed: Flamenco, BlenderProc (pinned to 4.2.1), DIRECTOR/GenDoP.

### 4.9 Music, SFX and mix

- **Music**
  - YouTube Audio Library tracks "won't be claimed … through Content ID". Curate 50-100 tracks marked "attribution not required".
  - ACE-Step 1.5 2B turbo is MIT, trained on licensed, royalty-free and synthetic data, and its outputs may be used commercially. It fits the 6-8 GB tier; its torch 2.10 cu128 pin supports sm_120, and it also runs on the Mac via MPS/MLX.
  - Generate 10-20 instrumental cues per mood once, curate them by ear, and log model, seed and prompt. Test Indian instruments. Never register these cues with Content ID.
  - Stable Audio 3 small (433M, CPU) or medium (via MLX on the Mac) requires registering under the Community License (revenue under $1M). On the RTX, medium needs cu128 plus FlashAttention-2 (unverified).
- **SFX**
  - Sonniss GDC v2.0: commercial use, no attribution, no AI training.
  - Freesound: **CC0 only**. Its FAQ confirms Content ID claims happen, so store the URL and licence for every file.
  - Kenney: CC0.
  - Pixabay: reject any track with the shield icon.
- **Avoid:** MusicGen, AudioLDM2, YuE2, MMAudio, TangoFlux, ThinkSound (README bans commercial use despite its Apache tag), BBC SFX, and MiniMax-Music3 for BGM. HunyuanVideo-Foley is a later option only, because of its territory licence and labeling duty.
- **Mix**
  - Place lines sample-accurately as per-speaker stems.
  - Dialogue chain: high-pass at ~80 Hz, gentle compression, optional pedalboard (GPL). Normalize each line to about -16 LUFS. Add an ambience bed per set and a short CC0-IR room reverb.
  - Duck the BGM by 10-12 dB with cosine ramps (150 ms down, 400 ms up) taken from the line intervals.
  - Run two-pass `loudnorm=I=-14:TP=-1.5:LRA=11:linear=true` with `-ar 48000`. Assert `normalization_type=linear`, then verify -14 ±0.5 LU and ≤ -1.0 dBTP after AAC encoding. The -14 LUFS target is a community-measured YouTube level, not an official spec.

### 4.10 Subtitles, encode and packaging

- **ffmpeg on the Mac:** `brew install ffmpeg-full` (9.1, keg-only, includes libass and harfbuzz). The standard formula **lacks libass**. Point `FFMPEG_BIN` at `/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg`.
- **ffmpeg on Ubuntu:** a pinned BtbN **n9.1** linux64-gpl monthly build kept in `tools/`. Apt's 6.1.1 is older and has no vmaf.
- **Startup self-check:** confirm the filters `ass`, `loudnorm`, `ebur128`, `blackdetect` and `freezedetect` exist, and that `-buildconf` lists libass and harfbuzz.
- **Devanagari:**
  - libass ≥0.16 shapes each glyph run separately, so **override tags inside a word break conjuncts**. Put tags only at spaces, or use `Encoding=-1`.
  - Fonts (all OFL): Mukta or Hind for 16:9, Baloo 2 for Shorts, Noto Sans Devanagari as fallback. Baloo 2 and Noto ship only as variable fonts, so make static instances with `fontTools.varLib.instancer`. Always pass `fontsdir`.
  - QC: check cmap coverage, shaped width ≤90% of the safe width, ≤2 lines of about 38 characters, and ≤20 characters per second.
  - Add a CI frame with क्ष त्र श्र द्ध ि on both machines.
- **pysubs2 1.9.1** writes the ASS and SRT from the same events. Shorts karaoke uses one event per word, with tags placed at spaces.
- **Encode:**
  ```
  -c:v libx264 -preset slow -tune animation -crf 17 -profile:v high -g 12 -keyint_min 12 \
    -sc_threshold 0 -bf 2 -flags +cgop \
    -vf "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p" \
    -color_primaries bt709 -color_trc bt709 -colorspace bt709 \
    -c:a aac -b:a 384k -ar 48000 -movflags +faststart -frames:v N
  ```
  Test `-use_editlist 0`, since YouTube asks for no edit lists.
- **Shorts:** render natively at 1080×1920. Do not crop 16:9.
- **Packaging:**
  - Title, description and tags come from the plan.
  - Credits come from the registry.
  - The thumbnail is a 256-sample Cycles hero frame.
  - Upload through the Data API. `videos.insert` has had its own 100/day bucket since 2026-06-01, and uploads from unverified projects are no longer forced private (verified).

### 4.11 Automated QC (staged)

| Stage | Checks (starting thresholds; calibrate) | On fail |
|---|---|---|
| `tts_qc` (before render) | Two-ASR CER: IndicConformer-600M on CPU ONNX (the **MIT** `indic-conformer-600m-multilingual`, not the CC-BY `ai4bharat/IndicConformer`) + Whisper large-v3 (fp16, `ctranslate2>=4.9.1` on the RTX; whisper.cpp Metal on the Mac). Normalize with NFC + IndicNormalizer and mask names. Fail if both judges exceed ~8-15% or any insertion run is 3+ words. ECAPA ≥ ~0.55-0.70. Duration 0.6-1.6× expected. Silero VAD lead/tail ≤300 ms | re-seed ×2, then fallback engine, then review |
| `lipsync_qc` | CTC log-prob per word; every word ≥2 frames; **100% of bilabials closed**; jaw/RMS r ≥ ~0.5 with lag within lead ±1 frame; ≤12 viseme changes/s | Rhubarb fallback, then review |
| `blender_qc` (`--qc-only`) | BVHTree overlaps (with an allow-list); head/eyes within [0.05, 0.95] of frame; face occlusion via `ray_cast`; camera inside mesh; NLA coverage and T-pose; missing images; lip gap during silences; bone-acceleration pops; foot slide | regenerate the shot or fail fast |
| `frame_qc` | Magenta pixels >0.1%; unplanned black/white frames; YDIF flicker; Qwen3.5 contact-sheet yes/no questions (JSON, temp 0) | VLM flags go to review only |
| `final_qc` | ffprobe: h264 High, yuv420p, bt709, 24/1, `nb_read_frames == N`, \|A−V\| ≤ 1/24 s; black/freeze/silence/ebur128 detectors; VMAF ≥95 vs master | fix the stage |

**Do not use:** DOVER/FAST-VQA (S-Lab non-commercial), NISQA (CC-BY-NC-SA weights), UTMOS/SQUIM as absolute gates (they score Hindi TTS *above* native speakers), or SyncNet as a gate (real-face training; advisory only).

Prove every detector fires with mutation fixtures: lavfi black and freeze clips, clipped audio, a magenta frame, a rig stuck in T-pose.

### 4.12 Orchestration and testing

- **SQLite tables:** `jobs`, `stage_runs(job, stage, attempt, status, input_hash, heartbeat_at, exit_code, error_class, log_path)`, `artifacts(sha256)`, `qc_results`, `motion_usage`, `episode_fingerprints`.
- **Caching:** the cache key is sha256(stage version + config subset + upstream hashes + tool versions). Write to `<stage>.tmp/`, then `os.replace`. TTS lines go into a cross-job content-addressed store.
- **Exit codes:** 0 ok; 75 transient (back off, up to 3 tries); 65 invalid plan (re-plan, up to 2); 66 QC fail (targeted re-seed). A startup reaper clears stale rows.
- **CLI (Typer):** `studio new | run --next | status | qc | review | smoke-test | cache gc`.
- **Logging and scheduling:** structlog JSON plus raw logs per stage. A nightly systemd timer runs the queue with suspend off and thermal and disk monitoring.
- **Tests:**
  - pytest markers: `unit`, `ffmpeg`, `blender`, `gpu`, `e2e`.
  - syrupy snapshots of the timeline, ASS output, ffmpeg argv and QC parsers. Hypothesis tests for the timeline maths.
  - 3-5 golden plans at 320×180, compared on per-frame metadata (tolerance 1e-4) and SSIM ≥0.97 against **per-platform** goldens.
  - Record every random draw in `resolved_plan.json` and pin the Blender build hash.
  - The `bpy` 5.2 wheel (Python 3.13) covers unit tests.

### 4.13 Generative video: optional hybrid only

- **Not viable as the primary.** On the RTX 5050 Laptop, LongCat-Video-Avatar 1.6 and InfiniteTalk run an estimated **75-150× slower than real time at 480p** (unverified).
  - LongCat-Video-Avatar 1.6 is MIT, uses a Whisper-Large audio encoder (the best prior for Hindi), ranked 2nd in its vendor's arena and outputs 25 fps.
  - InfiniteTalk is Apache, uses a Chinese wav2vec encoder and shows colour shift.
  - The 9.4× figure measured on an RTX 5090 needs a heavily optimized launcher. An "8 GB RTX 4070" anchor quoted elsewhere has no source.
- **Run it only through WanGP.** LongCat's own repo pins torch 2.6+cu124, which has no sm_120. WanGP uses torch 2.10 + cu130; run it with profile 4/5, `--process job.json --offline`, at a pinned commit.
- **System RAM is the limit**, not VRAM: int8 14B weights take about 16 GB. Add a 48 GB swap file.
- **Phase 6 design:**
  - Locked-camera, single-speaker close-ups only, animated from the Blender first frame plus the Hindi WAV.
  - Generate at 832×480, then upscale with FlashVSR+ Turbo or RelayVSR (Apache).
  - QC: DINOv2 identity ≥0.8, ΔE drift ≤6 against the adjacent Blender shot, lip-sync confidence. Re-seed up to twice, then fall back to the Blender render.
  - Retime 25→24 fps.
  - Budget 2-3 GPU-h per video.
  - Gate: wins at least 70% of blind pairs, with at most 20% failures.
- **WanGP licence:** a credit is needed only for a "direct output sale", which does not cover free YouTube uploads.
- **Banned:**
  - MiniMax H3 and its derivatives: the licensed territory excludes the EU, UK, South Korea and the **USA**, and display outside it is forbidden.
  - The Hunyuan video family and FramePack's HY weights, plus Kandinsky S2V (which uses the Hunyuan VAE).
  - Ovi (uses MMAudio's CC-BY-NC VAE), HoloCine and LongLive (CC-BY-NC-SA), klein 9B.
- **LTX-2.x** is free only under $10M revenue, is gated, and is R&D only. previz2shot defaults to paid Comfy Cloud, so pass `--backend local`.
- There is no open Wan release newer than 2.2.

---

## 5. Machine setup

**Ubuntu LOQ (Phase 0):**
1. **Driver.** Run `sudo ubuntu-drivers list`, then install the recommended `nvidia-driver-XXX-open`.
   - Open modules are mandatory for Blackwell. Minimum is 580-open; OptiX in Blender 5.2 needs 575+.
   - A/B test 595.99.02 against 620.73.04. Avoid 615.78.08 (Xid 79 on GB207, issue #1528).
   - Enrol the MOK key if prompted, then confirm "Open Kernel Module" appears in `/proc/driver/nvidia/version`.
2. **Hybrid GPU.**
   - Use MUX dGPU-only mode if you can reach it. LenovoLegionLinux may toggle it; LOQ support is unverified.
   - EnvyControl `nvidia` mode is the fallback.
   - Export `__NV_PRIME_RENDER_OFFLOAD=1`, `__GLX_VENDOR_LIBRARY_NAME=nvidia` and `__VK_LAYER_NV_optimus=NVIDIA_only`.
   - Fail the job unless the `gpu.platform … Using GPU` log line names NVIDIA.
3. **Headless EEVEE.** Test OpenGL/EGL (the 5.2 default) and `--gpu-backend vulkan` over SSH with no desktop session. A Vulkan black-render issue has been reported with driver 595.71 (unverified).
4. **Toolchain.**
   - Blender 5.2.5 tarball in `/opt`; ffmpeg n9.1 in `tools/`.
   - uv with Python 3.12 for the core.
   - Engine venvs on cu128 wheels: Maya2 needs Python 3.10-3.12, Kimodo needs 3.10. WanGP uses cu130, which needs driver ≥580. bitsandbytes, if used, must be ≥0.50 on cu128.
5. **Local models.** Ollama (supports compute capability 12.0), or llama.cpp built with `-DCMAKE_CUDA_ARCHITECTURES=120`.
6. **Soak test.** Measure sustained s/frame over 30 minutes and add a 32-48 GB swap file.

**Mac:**
- Install: Blender 5.2.5 arm64, `ffmpeg-full`, mlx-audio ≥0.6.9, whisper.cpp, Ollama or mlx-vlm, conda-forge pynini, Blender Lab MCP.
- Do not run here: Kimodo, GEM-X, WanGP, Audio2Face, TRELLIS.2, LongCat.

---

## 6. Throughput, storage and quota budget

Each video is 60 s × 24 fps = **1,440 frames**. Thirty videos come to 43,200 frames, against about 720 wall-clock hours per month.

| Stage per video | Estimate (benchmark in Phase 0) |
|---|---|
| LLM (5-8 cloud calls) | 2-5 min |
| TTS with load and ~30% retries (~75 s audio) | 3-8 min |
| TTS QC | 2-4 min |
| Alignment, visemes, performance (CPU) | 1-2 min |
| Blender build + geometric QC | 3-6 min |
| 480p preview | 3-6 min |
| **Final EEVEE 1080p: 1,440 × 2-5 s** | **48-120 min** |
| Frame QC + VLM | 3-8 min |
| Mix, subtitles, encode, final QC | 3-6 min |
| **Total** | **68-165 min ≈ 1.1-2.8 h** |

- **Monthly total:** 30 × 1.1-2.8 h = **34-83 h, or 5-12% of the month**.
  - The 2-4 s/frame core comes from a desktop RTX 4060 House-of-Chores reference of about 2.3 s/frame, scaled down to 0.73-0.87× for the 5050 Laptop using Open Data. Rigs add CPU time, hence the 5 s upper bound.
  - Native 9:16 renders *in addition to* 16:9 add 48-120 min per video, for 58-143 h/month.
  - The Phase-6 hybrid adds 60-90 h.
  - Worst case is about 230 h (32%). That still fits, but thermals become the risk.
- **The spec's "<25 min" gate is unrealistic at good quality.** Set the Phase-4 gate from measurement (e.g. ≤2 h at 1080p) and keep 720p at 32 samples as a fallback.
- **Storage:**
  - 3-6 GB of transient PNG frames per video, deleted after final QC.
  - 40-90 MB per MP4, about 2 GB/month.
  - 100-150 GB of model weights.
  - 1 TB is enough.
- **LLM quota:** about 5-8 calls per video at 1 video per day fits the reported free limits.
  - Writer: about 3 calls against ~20 RPD.
  - Planner: Flash-Lite at ~500 RPD.
  - Critic: Gemma at ~14,400 RPD.
  - Generate plans a day ahead.
- **Human time:** about 5 min per video, roughly 2.5 h/month. One-time asset work takes weeks.

---

## 7. YouTube monetization and policy risk

- **Inauthentic content** (renamed 15 July 2025; support.google.com/youtube/answer/1311392).
  - Flagged examples: "templated storylines"; "characters … put in the same situation over and over again with the same outcome"; "AI-generated content made with generic or unoriginal templates".
  - **Allowed:** "a series following a set of characters across episodes … in which each video has a distinct storyline", and "using AI to visualize a unique character and narrative you invented".
  - Enforcement can be channel-wide. A Nov 2026 demonetization wave has been reported but is unverified.
- **Mitigations:** a human series bible and per-episode premise; a novelty guard, rotating templates and an episode-fingerprint penalty; a monthly variety audit; critic flags (animals in peril, repetitive loss themes); a 5-minute approve gate. If YPP review flags repetition, lower the cadence.
- **Made for Kids:**
  - Animated moral stories probably count as made for kids, and setting MFK is mandatory. The FTC can impose penalties of up to $53,088 per violation.
  - MFK turns off personalized ads, comments and some features.
  - The kids quality principles name "mass production or autogeneration" as grounds for YPP suspension.
  - The Gemini under-18 clause and Muse Glimmer's deployer clause point toward local LLMs for a kids channel.
- **Disclosure:**
  - Not needed for fully animated content or AI-written scripts.
  - "AI generated music" must be disclosed, so set `containsSyntheticMedia=true` whenever ACE-Step, Stable Audio or Magenta is in the mix.
  - Disclosure does not affect monetization.
- **Content ID:** use the Audio Library, never register your AI tracks, reject Pixabay shield tracks, keep provenance logs.

---

## 8. Licence allowlist and denylist

`config/licenses.yaml` holds, for every asset, weight file and tool: URL, licence, attribution, sha256 and `modified`. CI fails on any denylisted item, unknown licence, NC/ND/SA/Editorial terms, or brand, celebrity or IP tags. Credits are generated only for the assets actually used in each video.

**Allow:**
- CC0 and CC-BY (with credit).
- Blendkit RF, Sketchfab/Fab Standard, Quaternius QAL.
- MIT, Apache and BSD.
- NVIDIA Open Model License (Kimodo, GEM-X, Audio2Face) and OpenMDW-1.1.
- Stability Community (register; under $1M revenue) and OpenRAIL++.

**Credit lines:** Blender Studio rigs, Kyutai Mimi (if Maya2 is used), Sketchfab CC-BY models (title, author, URL, licence, "modified"), 100STYLE, ACCAD, CC-BY music, Magenta RT2. Keep your Llama 3 licence acceptance on record.

**Deny:**

| Area | Items |
|---|---|
| TTS | VibeVoice-Hindi (prod), edge-tts output, OmniVoice, Voxtral-4B-TTS, Fish S2/drama-3, higgs-tts-3-4b, rumik, DhVaani, MiraTTS, XTTS-v2, F5 base, MMS-TTS, Piper pratham/priyamvada, ChatTTS |
| Alignment and face | MMS aligners and the `ctc-forced-aligner` default model; ZIPA `-ns`; theainerd Hindi (no licence); FLAME/VOCASET models |
| Motion | AMASS/HumanML3D models, SMPL/SMPL-X weights, Kimodo-SMPLX, GEM-SMPL/GENMO, HY-Motion, BEAT2 outputs, Bandai Namco, MotionBricks samples, the Human-Art detector |
| Image and 3D | Hunyuan3D, FLUX.1/2-dev and klein-9B, Qwen-Image-2.1, RMBG-1.4/2.0, nvdiffrast in output paths, Tripo free, MeshAnything |
| Video | MiniMax H3 and derivatives, Hunyuan video family, Kandinsky S2V, Ovi, HoloCine, LongLive |
| Audio | MusicGen, AudioLDM2, YuE2, MMAudio, TangoFlux, ThinkSound, BBC SFX |
| QC | DOVER, FAST-VQA, NISQA |
| Other | LL3M; raw Mixamo files in any repo or ML dataset |

---

## 9. Plan schema v2 (sketch)

The LLM writes **intent**. The resolver adds absolute times, cameras, gesture clips, seeds and hashes. `fps`, resolution and `voice_id` come from config and the registry.

```json
{
  "schema_version": "2.0", "episode_id": "ep_0001", "series_id": "s1",
  "logline": "...", "outcome_summary": "...", "story_template_id": "misunderstanding",
  "audience": "made_for_kids", "format_profile_id": "shorts_1080x1920",
  "scenes": [{
    "scene_id": "sc1", "environment_id": "cozy_kitchen_v1", "lighting_preset": "warm_morning",
    "ambience_id": "kitchen_morning", "music_cue": {"mood": "playful", "intensity": 0.4},
    "cast": [{"character_id": "dadi_mpfb_v1", "variant_id": "cream_saree",
              "initial_marker": "chair_1", "initial_posture": "sit"}],
    "timeline": [
      {"type": "line", "id": "l1", "speaker": "dadi_mpfb_v1", "addressee": "rohan_rain_v1",
       "subtitle_text": "बेटा, आज सुबह इतनी जल्दी कैसे उठ गए?",
       "tts_text": "बेटा, आज सुबह इतनी जल्दी कैसे उठ गए?",
       "emotion": "happy", "intensity": 0.6, "delivery": "normal",
       "emphasis_word_indices": [3], "pause_after_ms": 300, "gesture_hint": "none"},
      {"type": "beat", "id": "b1", "character": "rohan_rain_v1", "reaction_id": "shrug", "after": "l1"},
      {"type": "move", "character": "rohan_rain_v1", "kind": "walk_to", "to_marker": "spot_B", "at": "b1"},
      {"type": "sfx", "sfx_id": "kettle_whistle", "at": "l1", "offset_ms": 200}
    ],
    "coverage": [{"covers": ["l1"], "intent": "establish"}, {"covers": ["b1"], "intent": "reaction"}]
  }],
  "packaging": {"title_hi": "...", "description_hi": "...", "tags": [],
                "thumbnail": {"character": "dadi_mpfb_v1", "expression": "surprised"}}
}
```

Enums are generated at runtime from **certified** registry entries only.

---

## 10. Revised roadmap for Claude Code

The biggest quality risks come first. Each phase has an exit gate.

- **P0: bring-up and decisions (1-2 weeks).**
  - Repo skeleton, core venv.
  - LOQ setup: driver, Blender 5.2.5, headless EEVEE confirmed on NVIDIA (compare OpenGL and Vulkan).
  - Sustained s/frame benchmark with Rain v4 at 720p and 1080p, including the 2-instance test.
  - Pinned ffmpeg build and a Devanagari subtitle test frame.
  - TTS bake-off. LLM Hindi blind A/B.
  - Decide format and audience. Write the Level-2 rubric with 3 reference clips.
  - **Exit:** a smoke-test MP4 with correctly shaped Hindi subtitles on both machines, a TTS winner backed by CER/VRAM numbers, and a measured render budget.
- **P1: one certified character.**
  - Inspect Rain v4 via the MCP. Build the face pose library from the Ellie template.
  - Write contract tests and the asset audit.
  - Retarget about 20 Mixamo clips.
  - Prepare one set: markers, axis Empty, safe zones, baked probes.
  - Begin the Indian re-dress.
  - Normalizer → aligner → visemes → face layers.
  - **Exit:** a 10-s Hindi monologue (visemes, blinks, gaze, head motion, one timed gesture) passes the rubric.
- **P2: two-character vertical slice from a hand-written v2 plan.**
  - Master timeline, performance generator, camera/editor engine, mix, ASS/SRT, encode.
  - Second character: Snow v4 on 5.2, or an MPFB character.
  - **Exit:** a 30-60 s scene passes review with no pops at cuts and correct eyelines.
- **P3: QC and orchestration.**
  - SQLite runner, cache, all QC stages, mutation fixtures, golden plans, licence registry with credits.
  - **Exit:** every detector fires on its fixture, and golden plans reproduce.
- **P4: LLM story pipeline.**
  - Writer, critic, refiner and planner, plus validators, the duration loop, the novelty guard and the series bible.
  - **Exit:** 10 automatic plans are valid and distinct.
- **P5: cast expansion and pilot.**
  - MPFB elders and kids, Indian costumes, a larger clip library (Kimodo optional).
  - Run a 5-video pilot with a variety audit and the approve gate.
  - **Exit:** all 5 pass the rubric.
- **P6: scale.**
  - 30 videos a month on the nightly queue, published through the Data API.
  - Optional, each behind its own gate: GEM-X capture, Audio2Face A/B, hybrid AI close-ups.

---

## 11. Questions for you

1. **Format:** YouTube Shorts (native 1080×1920) or regular 16:9? A 60-s 16:9 video is neither a Short nor strong long-form. Cameras and staging depend on this answer, so it is needed before P1.
2. **Audience:** kids (Made for Kids means less revenue, a stricter quality bar, and a preference for local LLMs) or general/family?
3. **Human time:** can you write a one-line premise and spend about 5 minutes approving or re-rolling each video? This is the main defence against the "inauthentic content" policy.
4. **Asset work:** can you put several weeks into modelling and rigging Indian costumes and face pose libraries, or should we lean on MPFB2 automation and accept a less Pixar-like look?
5. **Voices:** can you supply consented recordings (yourself or family) for the child and elder characters, or must every voice be synthetic?
6. **LLM:** is the Gemini free tier acceptable (Google may review and train on prompts; quotas are small), or must the LLM run fully locally?
7. **Channel owner:** an individual or a registered business? This only affects revenue-capped licences: Stability, LTX and BONES-SEED.

---

## 12. Still unverified: re-check before relying on these

- RTX 5050 Laptop speeds (EEVEE, TTS, ASR, Kimodo, GEM-X, VLM), Maya2's real VRAM peak, and whether its GGUF build has the normalizer and cloning.
- Headless EEVEE with no display session (EGL and Vulkan), the Vulkan issue with driver 595.71, and MUX control from Linux on this SKU.
- Hindi quality of ZONOS3-Mini, Chatterbox-hi, Audio2Face, LongCat and InfiniteTalk, and vakyansh boundary accuracy on your TTS output.
- Snow v4 on 5.2, the contents of Snow's pose library, Wiggle baking in `-b` mode, and Devanagari in Blender text objects.
- Your Gemini quotas, Gemma structured output on the API, and Hydrogen's creative quality.
- The Mixamo FAQ wording (Adobe's help page blocked automated fetches), the Rokoko and ActorCore free terms, and the Semantic Gesticulator data licence.
- YouTube Kids AI limits, the Nov 2026 demonetization wave, and the Shorts safe-area values.

---

## Appendix A: Tool register

"Comm." means commercial use is allowed for a monetized channel.

| Tool | Link | Licence / Comm. | M1 Pro 16 GB | RTX 5050 8 GB |
|---|---|---|---|---|
| Blender 5.2 LTS | https://download.blender.org/release/Blender5.2/ | GPL / yes | yes (Metal) | yes |
| Blender Lab MCP | https://projects.blender.org/lab/blender_mcp | GPL-3+ / yes | yes (dev) | don't install |
| mcp-for-blender | https://github.com/ahujasid/mcp-for-blender | GPL-3 / yes | yes (dev) | n/a |
| Rain v4 / Snow v4 | https://studio.blender.org/characters/rain/v4/ | CC-BY / yes + credit | yes | yes |
| Ellie pose bundle | https://download.blender.org/demo/asset-bundles/ellie-pose-library/ | CC-BY / yes + credit | yes | yes |
| CloudRig | https://extensions.blender.org/add-ons/cloudrig/ | GPL-3+ / yes | yes | yes |
| MPFB2 | https://github.com/makehumancommunity/mpfb2 | GPL code, CC0 assets / yes | yes | yes |
| Retarget extension | https://extensions.blender.org/add-ons/retarget/ | GPL-3+ / yes | yes | yes |
| Wiggle 2 | https://extensions.blender.org/add-ons/wiggle-2/ | GPL-3+ / yes | yes | yes |
| Mixamo | https://www.mixamo.com | Adobe terms / yes (no redistribution, no ML) | yes | yes |
| 100STYLE | https://zenodo.org/records/8127870 | CC BY 4.0 / yes + credit | yes | yes |
| Quaternius UAL | https://quaternius.com/packs/universalanimationlibrary.html | CC0 / yes | yes | yes |
| Mesh2Motion | https://github.com/Mesh2Motion/mesh2motion-app | MIT, CC0 / yes | yes | yes |
| Kimodo SOMA v1.2 | https://github.com/nv-tlabs/kimodo | Apache + NVIDIA OML / yes | no | yes (~16 GB RAM) |
| GEM-X | https://github.com/NVlabs/GEM-X | Apache + NVIDIA OML / yes (swap detector) | partial (CPU) | likely |
| RGBMoCap (GEM-X path) | https://github.com/toyxyz/toyxyz_RGBMocap | MIT / conditional | partial | yes |
| Sketchfab CC-BY/CC0 | https://sketchfab.com | per model / yes if filtered | yes | yes |
| Blendkit free | https://www.blendkit.com/docs/licenses/ | RF, CC0 / yes | yes | yes |
| Poly Haven · ambientCG · Kenney | https://polyhaven.com · https://ambientcg.com · https://kenney.nl | CC0 / yes | yes | yes |
| Z-Image-Turbo | https://huggingface.co/Tongyi-MAI/Z-Image-Turbo | Apache-2.0 / yes | partial | yes (GGUF) |
| FLUX.2 klein 4B | https://huggingface.co/black-forest-labs/FLUX.2-klein-4B | Apache-2.0 / yes | partial | partial |
| BiRefNet | https://huggingface.co/ZhengPeng7/BiRefNet | MIT / yes | yes | yes |
| TRELLIS.2 andrakis fork | https://github.com/andrakis/TRELLIS.2-stableprojectorz | MIT path / conditional | no | partial |
| TripoSG · SF3D | https://github.com/VAST-AI-Research/TripoSG · https://huggingface.co/stabilityai/stable-fast-3d | MIT · Stability Community / yes | no | yes |
| Gemini API free tier | https://aistudio.google.com/docs/pricing | API terms / yes | cloud | cloud |
| Groq free | https://console.groq.com/docs/rate-limits | Groq ToS / conditional | cloud | cloud |
| llama.cpp · Ollama | https://github.com/ggml-org/llama.cpp · https://github.com/ollama/ollama | MIT / yes | yes | yes |
| Gemma 4 12B QAT / 26B-A4B | https://huggingface.co/google/gemma-4-12B-it-qat-q4_0-gguf | Apache-2.0 / yes | 12B yes | 12B tight, 26B MoE offload |
| Qwen3.8-27B · Qwen3.5-9B | https://huggingface.co/Qwen/Qwen3.8-27B | Apache-2.0 / yes | 9B yes | 9B yes, 27B slow |
| Maya 2 Native | https://huggingface.co/maya-research/maya2-native | Apache-2.0 (+Mimi CC-BY) / yes | yes (mlx-audio) | must test |
| Maya2-Native-GGUF | https://huggingface.co/Harsha001/Maya2-Native-GGUF | Apache-2.0 / yes | unknown | yes on paper |
| mlx-audio | https://github.com/Blaizzy/mlx-audio | MIT / yes | yes | n/a |
| Chatterbox Multilingual-hi | https://huggingface.co/ResembleAI/Chatterbox-Multilingual-hi | MIT / yes (watermark default) | MPS | yes |
| ZONOS3-Mini | https://huggingface.co/Zyphra/ZONOS3-Mini | Apache-2.0 / yes | yes (MLX) | likely |
| VoxCPM2 | https://huggingface.co/openbmb/VoxCPM2 | Apache-2.0 / yes | yes | tight |
| Mithi v1 Flash | https://huggingface.co/Oomni/mithi-v1-flash | Apache-2.0 / yes | yes | yes |
| Applio (RVC) | https://github.com/IAHispano/Applio | MIT / yes | yes | yes |
| NeMo-text-processing | https://github.com/NVIDIA/NeMo-text-processing | Apache-2.0 / yes | yes (conda) | yes |
| vakyansh Hindi wav2vec2 | https://huggingface.co/Harveenchadha/vakyansh-wav2vec2-hindi-him-4200 | MIT / yes | CPU | yes |
| torchaudio forced_align | https://docs.pytorch.org/audio/main/generated/torchaudio.functional.forced_align.html | BSD-2 / yes | CPU | yes |
| ctc-forced-aligner | https://github.com/MahmoudAshraf97/ctc-forced-aligner | BSD-2 / yes (not default model) | yes | yes |
| epitran | https://github.com/dmort27/epitran | MIT / yes | yes | yes |
| OpenFaceFX | https://github.com/OpenFaceFX/OpenFaceFX | MIT / yes | yes | yes |
| Rhubarb Lip Sync | https://github.com/DanielSWolf/rhubarb-lip-sync | MIT / yes | yes | yes |
| Audio2Face-3D v3.0 | https://huggingface.co/nvidia/Audio2Face-3D-v3.0 | NVIDIA OML / yes | no | yes (TensorRT) |
| ACE-Step 1.5 | https://github.com/ace-step/ACE-Step-1.5 | MIT / yes | yes | yes (2B turbo) |
| Stable Audio 3 small | https://huggingface.co/stabilityai/stable-audio-3-small-sfx | Stability Community / conditional | yes | yes |
| YouTube Audio Library | https://support.google.com/youtube/answer/3376882 | YT licence / yes | n/a | n/a |
| Sonniss · Freesound CC0 | https://sonniss.com/gdc-bundle-license/ · https://freesound.org | free / CC0 / yes | n/a | n/a |
| ffmpeg-full · BtbN 9.1 | https://github.com/BtbN/FFmpeg-Builds | GPL build / yes | yes | yes |
| libass · pysubs2 | https://github.com/libass/libass · https://github.com/tkarabela/pysubs2 | ISC, MIT / yes | yes | yes |
| Devanagari OFL fonts | https://github.com/google/fonts/tree/main/ofl | OFL / yes | yes | yes |
| IndicConformer-600M | https://huggingface.co/ai4bharat/indic-conformer-600m-multilingual | MIT (gated) / yes | CPU | CPU |
| faster-whisper · whisper.cpp | https://github.com/SYSTRAN/faster-whisper · https://github.com/ggml-org/whisper.cpp | MIT / yes | whisper.cpp Metal | fp16 |
| Qwen3-ASR-1.7B | https://huggingface.co/Qwen/Qwen3-ASR-1.7B | Apache-2.0 / yes | partial | yes |
| SpeechBrain ECAPA | https://huggingface.co/speechbrain/spkrec-ecapa-voxceleb | Apache-2.0 / yes | yes | yes |
| Silero VAD | https://github.com/snakers4/silero-vad | MIT / yes | yes | yes |
| Qwen3.5-9B / 4B (VLM) | https://huggingface.co/Qwen/Qwen3.5-9B | Apache-2.0 / yes | yes | 4B yes, 9B tight |
| Gemma 4 E2B (VLM) | https://huggingface.co/google/gemma-4-E2B-it | Apache-2.0 / yes | yes | yes |
| AnyShot camrig.py | https://github.com/apekshik/anyshot | MIT / yes | yes | yes |
| YouTube Data API v3 | https://developers.google.com/youtube/v3/docs/videos/insert | free quota / yes | yes | yes |
| Python utilities: Pydantic, librosa, jiwer, indic-nlp, fontTools, uharfbuzz, PyAV, numpy/soundfile/soxr/pyloudnorm, tenacity, filelock, Typer, structlog, pytest/syrupy, fake-bpy-module-5.2, Qwen3-Embedding-0.6B | https://pypi.org (package names as listed) | MIT/BSD/Apache/ISC/LGPL / yes | yes (CPU) | yes (CPU) |
| WanGP (Phase 6) | https://github.com/deepbeepmeep/WanGP | WanGP Community 2.0 / yes | no | yes (RAM-bound) |
| LongCat-Video-Avatar 1.6 · InfiniteTalk | https://huggingface.co/meituan-longcat/LongCat-Video-Avatar-1.6 · https://github.com/MeiGen-AI/InfiniteTalk | MIT · Apache / yes | no | via WanGP, slow |
| FlashVSR · RelayVSR | https://huggingface.co/JunhaoZhuang/FlashVSR | Apache-2.0 / yes | no | yes |

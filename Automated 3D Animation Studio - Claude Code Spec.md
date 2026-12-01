# Automated Hindi 3D Animation Production Studio

> **Purpose:** Master architecture, engineering constraints, and phased build guide for **Claude Code**.  
> **Target Output:** 30 automated, ~60-second Hindi Pixar-style 3D animated videos per month (Level 2 YouTube quality).  
> **Core Principle:** Reusable Blender 3D assets + deterministic Python orchestration + isolated AI subprocesses. **Zero routine manual editing** after one-time asset setup.

---

## 1. Hardware & Dual-Machine Strategy

Development begins on a **MacBook Pro (M1 Pro, 16 GB Unified Memory)** and migrates to a **Lenovo LOQ (Ryzen 7 250, RTX 5050 8 GB VRAM, 24 GB RAM, 1 TB SSD, Ubuntu 24.04 LTS)** for production.

### 1.1 Portability Rules (MANDATORY FOR ALL CODE)
To guarantee a 10-minute migration from macOS to Ubuntu:
1. **Pin Blender Version:** Use the exact same `major.minor` Blender version (e.g., `4.5 LTS` or `5.x`) on both machines.
2. **No Hardcoded Paths:** Always use `pathlib.Path` and read `BLENDER_BIN`, `ASSETS_DIR`, and `OUTPUT_DIR` from `.env` / `config/settings.yaml`.
   - macOS default: `/Applications/Blender.app/Contents/MacOS/Blender`
   - Ubuntu default: `/usr/bin/blender`
3. **Relative/Packed Blender Assets:** Every `.blend` template must have `File -> External Data -> Make Paths Relative` (or `Pack Resources`) enabled to prevent missing/pink textures across OSes.
4. **Split Dependencies:**
   - `requirements-core.txt`: Orchestrator, Pydantic/JSON schema validation, FFmpeg wrapper, WhisperX, `edge-tts` (runs on both macOS and Ubuntu).
   - `requirements-tts-cuda.txt`: PyTorch CUDA, `bitsandbytes`, and VibeVoice-7B dependencies (Ubuntu RTX 5050 only).

### 1.2 VRAM & Subprocess Isolation Rule (8 GB GPU Constraint)
Never load TTS, alignment, and Blender into GPU memory simultaneously.
- **Every heavy stage MUST run as an isolated subprocess** (`subprocess.run(...)`) launched by the Python orchestrator.
- When the TTS subprocess exits, CUDA automatically releases 100% of VRAM before headless Blender starts rendering.

---

## 2. System Architecture

```text
[Story Prompt]
      │
      ▼
[Gemini via Antigravity Proxy] ──► Strict JSON Production Plan
      │
      ▼
[Python Orchestrator (SQLite Job Queue + Pydantic Validator)]
      │
      ├──► 1. TTS Subprocess (Pluggable Interface)
      │        • Dev (M1 Pro): edge-tts (Hindi neural voices)
      │        • Prod (RTX 5050): tarun7r/vibevoice-hindi-7b (4-bit NF4)
      │        • Rule: Generate 1 short .wav per dialogue line (prevents drift/echo)
      │
      ├──► 2. Lip-Sync & Timing Subprocess
      │        • WhisperX / forced alignment -> word & vowel timestamps -> viseme map
      │
      ├──► 3. Headless Blender Engine (`blender -b template.blend -P build_scene.py`)
      │        • Loads characters onto fixed stage markers (`spot_A`, `chair_1`)
      │        • Blends Mixamo NLA animation clips
      │        • Applies facial expressions + Hindi lip-sync keyframes
      │        • Auto-frames cameras via target character's head bone
      │        • Renders via Eevee (720p @ 24fps first, 1080p after benchmarking)
      │
      ├──► 4. FFmpeg Post-Production
      │        • Concatenates shots, mixes dialogue + BGM + SFX, burns Hindi subtitles
      │        • Encodes H.264 MP4 + AAC audio
      │
      └──► 5. Automated Quality Control (QC)
               • Verifies file integrity, duration, audio sync, no black frames
               • Pass -> output/ | Fail -> bounded retry or flag for review
```

---

## 3. Component Specifications

### 3.1 LLM Planner (Gemini via Antigravity Proxy)
- **Strict Structured Output:** Gemini must output valid JSON conforming to `schemas/production_plan.schema.json`.
- **Security & Stability Rule:** **NEVER** allow the LLM to write or execute arbitrary `bpy` / Python code at runtime. Gemini only selects from pre-validated `character_id`, `environment_id`, `action_id`, `camera_preset`, and `emotion` enums.

#### Reference Production Plan Schema (v1)
```json
{
  "project_id": "ep_0001",
  "language": "hi",
  "fps": 24,
  "resolution": [1280, 720],
  "environment_id": "cozy_kitchen_v1",
  "lighting_preset": "warm_morning",
  "characters": [
    {
      "character_id": "snow_boy",
      "variant_id": "yellow_shirt",
      "voice_id": "hi_male_young_1",
      "start_marker": "spot_A"
    },
    {
      "character_id": "rain_elder",
      "variant_id": "cream_saree",
      "voice_id": "hi_female_elder_1",
      "start_marker": "spot_B"
    }
  ],
  "shots": [
    {
      "shot_id": "shot_01",
      "camera_preset": "medium_two_shot",
      "focus_character": "rain_elder",
      "dialogue": {
        "speaker_id": "rain_elder",
        "text": "बेटा, आज सुबह इतनी जल्दी कैसे उठ गए?",
        "emotion": "happy"
      },
      "actions": {
        "rain_elder": "talk_warm_gesture",
        "snow_boy": "idle_listen_nod"
      }
    }
  ]
}
```

### 3.2 Hindi TTS Engine (Pluggable Provider Pattern)
Implement a clean abstract interface: `tts.generate_line(text: str, voice_id: str, out_wav: Path) -> float` (returns exact audio duration in seconds).

- **Dev Provider (`edge_tts`):** Zero local RAM/VRAM, instant Hindi neural voices for building and debugging the Blender/lip-sync pipeline on the M1 Pro.
- **Prod Provider (`vibevoice_hindi_7b`):**
  - Model: `tarun7r/vibevoice-hindi-7b`
  - **8 GB VRAM Requirement:** Load the Qwen2.5-7B LLM backbone in **4-bit (`bitsandbytes` NF4)** while keeping the ~600M diffusion head in FP16/BF16 (~6.5–7.5 GB VRAM total).
  - **Line-by-Line Generation:** Generate 1–2 sentences per call to prevent audio degradation/reverb and to get exact per-shot timing.

### 3.3 Visual Style & $0 Pixar-Style Asset Strategy
- **Renderer:** Blender **Eevee** (target 5–12 min render time per 60s video at 720p on RTX 5050).
- **Characters ($0 Starter Cast):**
  - Start with 2–3 free studio-grade rigs from **Blender Studio** (e.g., *Snow*, *Rain*, *Ellie*) so all characters share consistent Blender rigging standards.
  - Multiply cast variety programmatically via Python material/color/accessory swaps (`variant_id`).
- **Environments ($0 Modular Sets):**
  - Download 3–5 free stylized sets from **BlenderKit (free tier)**, **Poly Haven**, or **Sketchfab (CC0)**.
  - **One-Time Setup:** Place invisible Empty objects (`spot_A`, `spot_B`, `chair_1`) in each `.blend` environment. Characters only spawn/stand on these markers to eliminate floor/wall clipping.
- **Animations ($0 Library):**
  - Download 10–15 reusable body actions from **Mixamo** (idle, talking gestures, laughing, nodding, surprised, sitting, walking) and blend them via Blender's **NLA Editor**.
- **Camera Auto-Framing:**
  - Never hardcode world XYZ coordinates for close-ups. Camera presets must dynamically track the active speaker's **head bone** with a fixed relative offset.

### 3.4 Blender MCP (Development Aid)
Use **Blender MCP** (official Blender Lab MCP Server or `ahujasid/blender-mcp`) during development so Claude Code can inspect downloaded `.blend` rigs, list bone/shape-key names, verify viewport screenshots, and convert working operations into deterministic `bpy` scripts.

---

## 4. Target Directory Structure

```text
animation-studio/
├── .env                          # Local BLENDER_BIN, API keys, TTS_PROVIDER
├── requirements-core.txt         # Cross-platform (macOS + Ubuntu)
├── requirements-tts-cuda.txt     # Ubuntu RTX 5050 only (VibeVoice 4-bit)
├── config/
│   ├── settings.yaml             # Resolution, FPS, retry limits, paths
│   ├── assets_registry.yaml      # Catalog of valid characters, sets, actions, voices
│   └── quality_gates.yaml        # Min/max duration, audio dB, black-frame thresholds
├── schemas/
│   └── production_plan.schema.json
├── orchestrator/
│   ├── main.py                   # CLI entrypoint: prompt -> finished MP4
│   ├── db.py                     # SQLite job state & retry tracking
│   ├── llm_planner.py            # Antigravity/Gemini client + Pydantic validation
│   ├── tts/
│   │   ├── base.py               # Abstract TTS interface
│   │   ├── edge_provider.py      # Dev provider (M1 Pro)
│   │   └── vibevoice_worker.py   # Isolated 4-bit CUDA subprocess (RTX 5050)
│   ├── lipsync.py                # WhisperX alignment -> viseme/jaw JSON
│   ├── blender_runner.py         # Subprocess wrapper for headless Blender
│   ├── ffmpeg_assembler.py       # Video concat, audio mix, Hindi subtitles, H.264
│   └── qc.py                     # Automated technical validation
├── blender_engine/
│   ├── build_scene.py            # Main bpy entrypoint
│   ├── characters.py             # Character loading, marker placement, variants
│   ├── animation.py              # NLA action blending & transitions
│   ├── facial.py                 # Emotion presets + Hindi viseme/jaw keyframes
│   ├── cameras.py                # Head-bone tracking camera presets
│   ├── lighting.py               # Time-of-day / mood presets
│   └── render.py                 # Eevee settings & frame output
├── assets/                       # Git-ignored heavy binaries (.blend, .fbx, .wav)
│   ├── characters/
│   ├── environments/
│   ├── animations/
│   └── audio/                    # BGM & SFX
└── workspace/                    # Git-ignored runtime artifacts
    ├── jobs/
    ├── renders/
    ├── audio/
    ├── output/
    └── production.sqlite
```

---

## 5. Phased Development Roadmap (For Claude Code)

### Phase 0: Environment & Headless Smoke Test (M1 Pro)
- [ ] Initialize repo structure, `.env`, `requirements-core.txt`, and `config/settings.yaml`.
- [ ] Verify headless Blender execution via `orchestrator/blender_runner.py` (render a 2-second 720p Eevee test clip).
- [ ] Connect Blender MCP for live scene inspection.
- **Exit Gate:** `python orchestrator/main.py --smoke-test` outputs a valid `.mp4`.

### Phase 1: Single-Character Visual & Rig Benchmark
- [ ] Download 2 free Blender Studio characters (e.g., *Snow* & *Rain*) and 1 free stylized environment.
- [ ] Use Blender MCP to inspect bone names and facial controls; document them in `config/assets_registry.yaml`.
- [ ] Add `spot_A` and `spot_B` Empty markers to the environment and pack resources.
- **Exit Gate:** `blender_engine/build_scene.py` places both characters on markers and renders a clean 5-second Eevee shot with head-bone camera tracking.

### Phase 2: Hindi TTS + Lip-Sync Integration
- [ ] Implement `edge_provider.py` (M1 Pro dev) generating per-line Hindi `.wav` files.
- [ ] Implement `lipsync.py` (WhisperX / vowel-to-viseme + audio amplitude jaw fallback).
- [ ] Drive character mouth/jaw and basic emotion presets (happy, sad, angry, neutral) + automatic eye blinking in `blender_engine/facial.py`.
- **Exit Gate:** A 10-second two-character Hindi dialogue test with synced lip movement and expressions.

### Phase 3: Gemini Planner & End-to-End Automation
- [ ] Implement `llm_planner.py` (Antigravity proxy) with strict JSON schema validation and bounded retries.
- [ ] Implement `ffmpeg_assembler.py` (shot concat, BGM ducking, Hindi `.srt` subtitles, H.264 encode).
- [ ] Implement `qc.py` (ffprobe duration/stream checks, black-frame detection, audio clipping check) + SQLite job tracking.
- **Exit Gate:** One text prompt produces a complete 60-second Hindi video automatically on M1 Pro.

### Phase 4: Ubuntu + RTX 5050 Production Migration
- [ ] Clone repo to Lenovo LOQ (Ubuntu 24.04 LTS), install matching Blender version + `requirements-tts-cuda.txt`.
- [ ] Implement and benchmark `vibevoice_worker.py` (`tarun7r/vibevoice-hindi-7b` in 4-bit NF4).
- [ ] Verify CUDA VRAM drops to 0 MB after TTS subprocess exits and before Blender Eevee starts.
- **Exit Gate:** End-to-end 60-second video renders in <25 minutes with VibeVoice-7B Hindi audio and zero OOM errors.

### Phase 5: 5-Video Pilot & Level 2 Quality Gate
- [ ] Generate 5 distinct 60-second videos from prompts without manual Blender edits.
- [ ] Audit against Level 2 criteria (character consistency, lip-sync, camera framing, pacing, zero clipping).
- **Exit Gate:** All 5 videos pass human review before scaling to 30 videos/month.

---

## 6. Guardrails for Claude Code

1. **Always check Blender API version** before writing `bpy` code (Eevee Next / Blender 4.2+ and 5.x changed several render and shader properties).
2. **Keep `blender_engine/` pure `bpy` + Python stdlib**—do not import external pip packages (like `pydantic` or `torch`) inside Blender's bundled Python unless explicitly installed there. Pass data into Blender via a plain JSON file path (`-- --plan path/to/resolved_plan.json`).
3. **Fail fast and log clearly:** Every subprocess must capture `stdout`/`stderr` to `workspace/jobs/<job_id>/logs/`.
4. **No ComfyUI in v1:** Do not add generative image/texture pipelines until Phase 5 is complete and stable.
# Lenovo LOQ: full setup for development and testing

From 2026-12-03 the project is **developed and tested on the Lenovo LOQ** (decision #48, which supersedes #29's
"Mac first"). This guide takes a fresh LOQ to the point where an agent (Claude, Gemini or another) can work on the
project there exactly as it did on the Mac: tools installed, the project and its assets copied, every engine
environment working, and all tests passing.

**Machine:** Lenovo LOQ, Ryzen 7 250, **RTX 5050 Laptop 8 GB (Blackwell)**, 24 GB RAM, Ubuntu 24.04 (spec §2).
**Time:** about 2–3 hours, mostly downloads (Blender, PyTorch, the model weights).
**You need:**
- the LOQ on the internet, with your Ubuntu password;
- the Mac on the same Wi-Fi (for copying the project and assets);
- a free Hugging Face account (needed for Kimodo, part E4).

**How to use this guide:**
- Run every command in a terminal on the LOQ unless it says **on the Mac**.
- After each step, check the **✓ Expect** line. If it doesn't match, stop and give the output to your agent.
- Parts A–D are required. Part E sets up the engines, in the order the pipeline uses them. Part F is the daily
  development setup. Part G is the final check.

---

## Part A. System

### A1. Update Ubuntu (5 min)

```bash
sudo apt update && sudo apt full-upgrade -y
sudo apt install -y git curl xz-utils build-essential mesa-utils vulkan-tools openssh-server tmux htop rsync \
    libsndfile1 espeak-ng
sudo reboot
```

`libsndfile1` is for audio I/O in the engine environments. `espeak-ng` is used by the aligner's
grapheme-to-phoneme library (epitran) for some scripts; it is harmless if unused.

### A2. NVIDIA driver (15 min)

Blackwell GPUs need NVIDIA's **open** kernel modules, version **580 or newer**. Avoid **615.78.08** (it crashes on
this GPU family). PyTorch and the engines need a driver that supports **CUDA 12.8**, which 580+ does.

```bash
sudo ubuntu-drivers list
```

Pick the highest `nvidia-driver-<N>-open` in the list (N ≥ 580, not 615), then:

```bash
sudo apt install -y nvidia-driver-<N>-open      # replace <N>, e.g. nvidia-driver-595-open
sudo reboot
```

If a blue **"Perform MOK management"** screen appears on reboot (Secure Boot), choose *Enroll MOK → Continue →
Yes*, and type the password you set during install.

```bash
nvidia-smi
cat /proc/driver/nvidia/version
```

✓ Expect: `nvidia-smi` shows **NVIDIA GeForce RTX 5050 Laptop GPU**, 8 GB, and "CUDA Version: 12.8" or higher.
The second command contains **"Open Kernel Module"**.

### A3. Make the NVIDIA GPU do the work (10 min)

Laptops have two GPUs: the AMD one inside the CPU and the NVIDIA one. Blender must render on NVIDIA.

1. **BIOS (best, if available):** reboot, press **F2**, look for a GPU mode option such as *GPU Working Mode*,
   *Graphics Device* or *dGPU only*, and set it to **dGPU / Discrete**. (Whether the LOQ has this switch is
   unverified; skip this if you can't find it.)
2. **Ubuntu setting:**

   ```bash
   sudo prime-select nvidia
   sudo reboot
   ```

3. Check:

   ```bash
   glxinfo -B | grep -E "OpenGL vendor|OpenGL renderer"
   vulkaninfo --summary | grep -E "deviceName|driverName"
   ```

✓ Expect: both name **NVIDIA** / **RTX 5050**.

### A4. Swap file (2 min)

Kimodo's text encoder runs on the CPU and needs about 16 GB of RAM. Blender renders at the same time can push
past 24 GB. A 32 GB swap file prevents out-of-memory crashes.

```bash
sudo fallocate -l 32G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
free -h
```

✓ Expect: the `Swap:` row shows about 32G.

### A5. Blender 5.2.5 (10 min)

Ubuntu's own Blender is too old. Use the official build in `/opt`, which is the path `config/settings.yaml`
expects.

```bash
cd /tmp
curl -LO https://download.blender.org/release/Blender5.2/blender-5.2.5-linux-x64.tar.xz
echo "6a93f1316ea794dec3027129fbc05f48b368184be25a8f993dd0301a6020a204  blender-5.2.5-linux-x64.tar.xz" | sha256sum -c
sudo tar -xf blender-5.2.5-linux-x64.tar.xz -C /opt
sudo mv /opt/blender-5.2.5-linux-x64 /opt/blender-5.2.5
/opt/blender-5.2.5/blender --version
```

✓ Expect: `blender-5.2.5-linux-x64.tar.xz: OK`, then **Blender 5.2.5 LTS**.

### A6. uv and Python 3.12 (2 min)

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
source ~/.bashrc
uv --version
uv python install 3.12
```

✓ Expect: a version number such as `uv 0.x.y`, then Python 3.12 installed.

---

## Part B. Bring the project over from the Mac

Code travels by **git**. The large binaries (characters, sets, animation libraries, raw packs) are git-ignored and
travel by **rsync**.

### B1. Commit the current work (on the Mac, 2 min)

Until now nothing has been committed beyond the initial commit. Ask your agent on the Mac to **commit all current
work**, or run this yourself:

```bash
# on the Mac
cd ~/Desktop/3d-gen-auto && git add -A && git commit -m "Mac work up to 2026-12-03: cast, motion, sets, run-plan"
```

### B2. Allow the LOQ to read from the Mac (on the Mac, 1 min)

*System Settings → General → Sharing → Remote Login* → **on**. Note the address it shows, for example
`ssaurabh@MacBook-Pro.local`.

### B3. Clone the code (on the LOQ, 2 min)

```bash
mkdir -p ~/studio && cd ~/studio
git clone ssaurabh@MacBook-Pro.local:Desktop/3d-gen-auto
cd 3d-gen-auto && git log --oneline | head -3
```

Use the address from B2, and type your **Mac** password when asked.

✓ Expect: the commit from B1 is listed at the top.

### B4. Copy the assets (on the LOQ, 10–20 min)

About 2.3 GB in total:
- characters (113 MB)
- sets (28 MB)
- animation libraries (19 MB)
- raw packs (736 MB): Quaternius, Mixamo and the set kits
- the incoming character downloads with their licence screenshots (1.4 GB)

```bash
cd ~/studio/3d-gen-auto
rsync -avh --progress ssaurabh@MacBook-Pro.local:Desktop/3d-gen-auto/assets/ assets/
```

Mixamo files are licensed to you. Copying them to your own machine is fine; never publish or redistribute the raw
FBX files (decision #36).

✓ Expect: `ls assets/` shows `animations characters environments fonts incoming raw`.

**Workspace (optional):** `workspace/` (3 GB) holds old renders and caches; the LOQ can regenerate everything. Copy
only what you want to compare against, for example the last showreel:

```bash
rsync -avh ssaurabh@MacBook-Pro.local:Desktop/3d-gen-auto/workspace/jobs/body_reel_v1/body_reel_v1.mp4 \
    workspace/jobs/body_reel_v1/
```

### B5. Check the asset hashes (1 min)

The registry pins every certified character and set by its sha256. They must match after the copy:

```bash
for f in config/registry/characters/*.yaml config/registry/environments/*.yaml; do
  want=$(grep -E '^(blend_sha256|sha256):' "$f" | head -1 | awk '{print $2}')
  blend=$(grep -E '^blend:' "$f" | awk '{print $2}')
  got=$(sha256sum "$blend" | awk '{print $1}')
  [ "$want" = "$got" ] && echo "ok   $blend" || echo "BAD  $blend"
done
```

✓ Expect: `ok` for meera, aarav, ananya and garden_v1.

---

## Part C. Toolchain

### C1. ffmpeg 9.1 (5 min)

The pipeline needs ffmpeg 9.1 with subtitle support (libass and HarfBuzz). Use the static build in `tools/`, which
is the path `config/settings.yaml` expects; it is git-ignored.

```bash
cd ~/studio/3d-gen-auto
curl -LO https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-n9.1-latest-linux64-gpl-9.1.tar.xz
tar -xf ffmpeg-n9.1-latest-linux64-gpl-9.1.tar.xz && mv ffmpeg-n9.1-latest-linux64-gpl-9.1 tools/ffmpeg-n9.1
rm ffmpeg-n9.1-latest-linux64-gpl-9.1.tar.xz
tools/ffmpeg-n9.1/bin/ffmpeg -hide_banner -version | head -1
```

✓ Expect: a line starting `ffmpeg version n9.1`.

### C2. Core environment and doctor (3 min)

```bash
cd ~/studio/3d-gen-auto
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements-core.txt
.venv/bin/python -m orchestrator.main doctor
```

✓ Expect:
- Blender 5.2.5;
- ffmpeg 9.1 with `libass` and `harfbuzz`;
- ffprobe ok;
- the Devanagari font found;
- no `PROBLEM` lines.

---

## Part D. First proof: smoke test and unit tests

### D1. Smoke test on the desktop (5 min)

A 2-second headless EEVEE render to MP4 with Hindi subtitles, plus 15 automatic checks:

```bash
.venv/bin/python -m orchestrator.main --smoke-test
```

✓ Expect: **Smoke test PASSED**, and the `gpu=` line names **NVIDIA** (if it names AMD, step A3 didn't take).
Open the MP4 path it prints and check that the Hindi subtitle letters look right.

### D2. Smoke test over SSH, with nobody logged in (5 min)

Long renders should run unattended, over SSH or inside `tmux`:

```bash
# from the Mac
ssh <ubuntu-user>@<loq-hostname>.local
cd ~/studio/3d-gen-auto && .venv/bin/python -m orchestrator.main --smoke-test
```

If it fails or renders black, try the Vulkan backend:

```bash
BLENDER_GPU_BACKEND=vulkan .venv/bin/python -m orchestrator.main --smoke-test
```

Whichever works, set it permanently as `blender.gpu_backend` in `config/settings.yaml` (decision #28).

### D3. Tests (5 min)

```bash
tools/ci.sh            # unit tests only, fast
tools/ci.sh --full     # adds ffmpeg and Blender tests
```

✓ Expect: every test passes, about 320 at the time of writing. A failure here is usually a path or OS
difference. Fix it before going further, and treat it as a real bug with its own regression test.

---

## Part E. Engine environments

Each engine has its own venv under `venvs/`, which is git-ignored. Never install engine packages into `.venv`
(AGENTS.md).

### E1. Aligner: `venvs/align` (10 min, CPU)

Hindi forced alignment for lip-sync: vakyansh wav2vec2 (MIT) plus our own CTC Viterbi (decision #31).

```bash
uv venv --python 3.12 venvs/align
uv pip install --python venvs/align/bin/python -r requirements-align.lock \
    --extra-index-url https://download.pytorch.org/whl/cpu
```

- The lock was compiled on the Mac. If uv refuses it on Linux, recompile it there with
  `uv pip compile requirements-align.txt -o requirements-align.lock --python-version 3.12`, then commit the new
  lock with a `DECISIONS.md` note.
- The model downloads on first use: `Harveenchadha/vakyansh-wav2vec2-hindi-him-4200`, safetensors from
  `refs/pr/4`, commit `789d0679…`.

✓ Check: `.venv/bin/python -m pytest -q -o addopts= -m gpu tests/test_align.py` passes. It runs the real aligner;
the model downloads on the first run.

### E2. Motion, Mac-compatible engine: `venvs/sprongmotion` (2 min, CPU)

SprongMotion-14M (Apache-2.0) is the current body-motion generator (decision #44).

```bash
mkdir -p venvs/sprongmotion/bin && cd venvs/sprongmotion
git clone https://github.com/SegerEnd/sprongmotion-runtime && git -C sprongmotion-runtime checkout e11fe9ae04cefdf964345670eea0427e4d0049a3
make -C sprongmotion-runtime lib
curl -L -o SprongMotion-14M-v1.0-Q8_0.gguf https://huggingface.co/SegerEnd/SprongMotion-14M/resolve/main/SprongMotion-14M-v1.0-Q8_0.gguf
echo "68fbd311a0d7d75f60508b35254171583c85880e7e124140457b57ac84c5de9d  SprongMotion-14M-v1.0-Q8_0.gguf" | sha256sum -c
cd ~/studio/3d-gen-auto
gcc -O2 -std=c11 -I venvs/sprongmotion/sprongmotion-runtime/include workers/sprongmotion_gen.c \
    venvs/sprongmotion/sprongmotion-runtime/build/libsprongmotion.a -lm -lpthread -o venvs/sprongmotion/bin/sprongmotion_gen
printf '3\t7\ta person waves with the right hand\n' > /tmp/b.tsv
venvs/sprongmotion/bin/sprongmotion_gen venvs/sprongmotion/SprongMotion-14M-v1.0-Q8_0.gguf /tmp/b.tsv /tmp/wave.bvh
```

✓ Expect: `...gguf: OK`, then `{"frames": 60, "fps": 20, "blocks": 1}`.

### E3. Hindi TTS: Maya 2 Native on CUDA (30–45 min; **needs porting work**)

- On the Mac, TTS ran through **mlx-audio**, which is Apple-only (`requirements-tts_maya2.txt`,
  `workers/tts_maya2.py`). On Linux the official engine is Maya Research's own package `maya3` (Apache-2.0),
  with CUDA 12.8.
- **Known risk:** its documented single-seat loading peak is about **9.2 GB of VRAM plus the CUDA context**, and the
  RTX 5050 has **8 GB**. It may not fit. If it doesn't, the options are:
  1. a quantized variant (the model card lists 4; check each one's licence);
  2. CPU inference (slow, and not documented as supported);
  3. generating TTS on the Mac and copying the WAVs over.

  The user decides, and it gets a `DECISIONS.md` row.
- Setup sketch for the agent: verify against the model card and repo before running, and pin the commit.

  ```bash
  uv venv --python 3.12 venvs/tts_maya2_cuda
  uv pip install --python venvs/tts_maya2_cuda/bin/python \
      "maya3 @ git+https://github.com/MayaResearch/maya2-native@<pinned-commit>" \
      --extra-index-url https://download.pytorch.org/whl/cu128
  ```

- Then the agent writes a Linux worker, for example `workers/tts_maya2_cuda.py` using
  `Maya3TTS.from_pretrained(..., max_seats=1)` with `normalize=False` (our own text stage owns normalization),
  using the same LineSpec/LineResult contract (CONTRACTS C§3.4). It selects it per OS in `config/voices.yaml` or
  `settings.yaml`.
- It must reproduce the Mac voices: Vaidehi = Meera, Ritvik = Aarav, Charvi = Ananya. Output is 48 kHz mono s16
  (resampled from 24 kHz), and must be deterministic for a fixed seed with one seat (batching changes the random
  stream).

✓ Expect: the `gpu`-marked TTS test passes, and a test line for each of the three voices sounds like the Mac
samples in `workspace/tts_tests/`.

### E4. Motion, the real-quality engine: NVIDIA Kimodo (45–60 min)

Kimodo-SOMA-RP v1.2 (decision #44): Apache-2.0 code, weights under the NVIDIA Open Model License ("ready for
commercial use"), trained on licensed Bones Rigplay data. **Use only the RP variants.** The SEED and SMPLX
variants are restricted.

1. **Hugging Face account (you, in a browser):**
   - Log in and accept Meta's **Llama 3** licence at https://huggingface.co/meta-llama/Meta-Llama-3-8B (Kimodo's
     text encoder).
   - Create a **read** token at https://huggingface.co/settings/tokens.
2. **Log in on the LOQ** (the token is stored in `~/.cache/huggingface/token`; never put it in the repo):

   ```bash
   uvx hf auth login
   ```

3. **Install:** the agent follows the repo README, https://github.com/nv-tlabs/kimodo. Pin the commit, use a
   separate venv (`venvs/kimodo`), and install a PyTorch build for **CUDA 12.8**, which Blackwell needs:
   `--extra-index-url https://download.pytorch.org/whl/cu128`.
4. **Fit it in 8 GB:** run the text encoder on the CPU (`TEXT_ENCODER_DEVICE=cpu`, per the README). The GPU then
   needs under 3 GB, and the encoder uses about 16 GB of system RAM (A4's swap covers the peaks).
5. **First proof:** generate "a person waves with the right hand", 3 s, as a **BVH** (the SOMA models can write
   BVH directly) and open it in Blender to check that it plays.
6. **Then the agent integrates it.** Kimodo produces the same kind of BVH input, so the rest of the pipeline stays:
   - a `kimodo` worker next to `sprongmotion_gen` (same blocks file in, same BVH out);
   - a retarget map per rig, `maps/kimodo__cloudrig_{rain,snow,ellie}.json`, after probing the SOMA skeleton's
     rest pose, axes, joint names and end joints (AGENTS.md "probe, don't assume");
   - the `motion.engine: kimodo` setting.

   Kimodo also accepts paths, waypoints and keyframe constraints. These are the proper fix for walking to a
   marker and for sitting with the feet planted.

✓ Expect: `motion-reel config/reels/body_reel_v1.yaml` with `motion.engine: kimodo` renders, giving a direct
side-by-side comparison with the SprongMotion reel.

---

## Part F. Daily development setup

### F1. Coding agent

- **OpenCode:** install it following https://opencode.ai, then run `opencode` in `~/studio/3d-gen-auto`. It reads
  `AGENTS.md` automatically.
- **Claude Code** reads `CLAUDE.md`, which imports `AGENTS.md`.
- **Gemini CLI** reads `GEMINI.md`. If you use it, create one containing the single line `@AGENTS.md`.
- Every agent must start by reading `HANDOFF.md` and `DECISIONS.md`, and must follow AGENTS.md's "How to work on
  this project".

### F2. graphify (the code knowledge graph)

```bash
uv tool install graphifyy==0.9.125      # the PyPI package and version used on the Mac
graphify update .
```

### F3. Long jobs: use tmux

Renders and bakes run for minutes to hours. Start them inside `tmux` so they survive a closed SSH session:

```bash
tmux new -s render                    # detach with Ctrl-b d, reattach with: tmux attach -t render
.venv/bin/python -m orchestrator.main motion-reel config/reels/body_reel_v1.yaml 2>&1 | tee workspace/reel.log
```

Watch the GPU with `watch -n 2 nvidia-smi`, and memory with `htop`.

### F4. Working from the Mac

- `ssh <ubuntu-user>@<loq-hostname>.local` for a terminal.
- VS Code or Cursor *Remote – SSH* to edit files on the LOQ.
- To look at renders on the Mac: `rsync -avh <user>@<loq>.local:studio/3d-gen-auto/workspace/jobs/<job>/out/ ~/Desktop/renders/`

### F5. Git workflow

- Commit only when the user asks (AGENTS.md). Commit small, verified steps, with messages that say what changed
  and why.
- Never commit assets, `workspace/`, `venvs/`, `tools/ffmpeg-n9.1/` or tokens (`.gitignore` covers the first four).
- If the Mac is still used occasionally, pull before working there and push or pull through the LOQ's clone.

### F6. Expected speed (to plan jobs)

- **Mac (M1 Pro), for reference:** about 1.7 s per frame at 50% size and 16 samples, so a 64-second reel is about
  45 minutes. The generated-motion bake with collision runs at about 0.5–1 s per frame.
- **LOQ:** measure it with the first runs and record it in `HANDOFF.md`. The spec's P0 also asks for a 30-minute
  render soak test at 720p and 1080p in both formats.

---

## Part G. Final check: send this to your agent

Paste these in one message:

1. `nvidia-smi` and `cat /proc/driver/nvidia/version`
2. The output of `doctor`
3. Both smoke-test outputs (desktop and SSH), including the `gpu=` line and seconds per frame
4. The last line of `tools/ci.sh --full`
5. The results of B5 (asset hashes), E2 (SprongMotion) and, when done, E3 (TTS) and E4 (Kimodo)

The agent then:
- records the LOQ as the development machine in `HANDOFF.md`;
- sets the working GPU backend;
- re-runs `motion-reel` and `run-plan` on the LOQ, and compares them visually with the Mac outputs.

## Open items carried over from the Mac (see `HANDOFF.md`, "Review 4 result")

These are not fixed. Start from them after setup, unless the user says otherwise:
- **Body shaking** in generated motion: cause unknown; measure frame by frame first.
- **Ankle flips** while walking away from the camera.
- **Body parts passing through each other:** the per-frame arm push is not real solid-body collision.
- **Sitting on the rock** puts her beside the rock.
- **Kimodo integration** (E4), the main motion-quality step.
- **TTS on Linux** (E3): an 8 GB VRAM risk.

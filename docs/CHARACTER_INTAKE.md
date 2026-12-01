# Character intake: finding and submitting downloaded characters

Your job per character: about an hour of finding, downloading and filling in one small file. Claude Code
does the Blender setup (certification) afterwards.

## 1. What to look for

| Must have | Why |
|---|---|
| **Commercial licence** (see the list below) | Monetized YouTube. CC-BY means a credit line in the video description (generated for you). |
| **Face shape keys**: "ARKit 52 blendshapes", "visemes", or at least VRM-style A/I/U/E/O | Without these the character can only flap its jaw. This is the most common gap in free "Pixar-style" models. Keys that move no vertices do not count. |
| **Teeth + tongue** modelled inside the mouth | An open mouth without them looks broken. |
| **Separate eyes** (or eye bones), a **blink** shape and **brow** shapes | Gaze, blinks and brows sell the acting. |
| **Humanoid rig**, or a clean T/A-pose mesh | No rig is fine: the free Mixamo auto-rigger fixes it (one extra step for you). |
| Textures included (GLB/glTF downloads embed them) | Missing textures render pink. |

**Licences the checker accepts** (the label must match exactly; anything else is PENDING until checked):

| Label on the page | Accepted when |
|---|---|
| CC0 (also "CC0 1.0 Universal", "CC0 Public Domain") | always |
| CC-BY 3.0 or 4.0 ("CC BY 4.0", "Attribution 4.0 International") | title, author and url are filled in (for the credit) |
| "CC Attribution" with no version | the url is on sketchfab.com (Sketchfab's name for CC BY 4.0) |
| "Royalty Free" (incl. CGTrader "Royalty Free No Ai License") | the url is on blenderkit.com, cgtrader.com, turbosquid.com or fab.com |
| "Standard" / "Free Standard" / "Fab Standard" | the url is on sketchfab.com or one of the hosts above |
| TurboSquid "3D Model License" / "TurboSquid Standard" | the url is on turbosquid.com |
| Quaternius (CC0) | the url is on quaternius.com |

MIT, Apache or BSD are code licences, not asset licences (PENDING). Other CC-BY versions (2.0, 2.5) are PENDING.

**Reject:** NC (non-commercial), ND (no derivatives), SA (share-alike), "Editorial", "Personal use", and any
restriction such as "... only", "not for commercial use", "educational", "do not sell/monetize";
fan-made copies of Pixar/Disney/DreamWorks/anime characters; scans of real people or celebrities; models
tagged as AI-generated (Meshy/Tripo, "createdwithai") or fan art. Titles and tags are checked against
`config/licences.yaml` (`denied_tags`, `denied_ip_terms`).

## 2. Where to search

- **Sketchfab** - filters: *Downloadable*, licence *CC0* or *CC Attribution*, category *Characters*. Useful
  search terms: `rigged stylized character blendshapes`, `ARKit blendshapes`, `52 blendshapes`, `visemes`,
  `cartoon character rigged`, plus Indian themes (`saree`, `kurta`, `dhoti`, `Indian boy`, `Indian girl`, `dadi`). Download the
  **glTF/GLB** version (textures embedded) or the original `.blend`/`.fbx`.
- **BlenderKit** (free tier, inside Blender) - "Royalty Free" licence.
- **Blender Studio** - Rain v4 (free, CC-BY, Blender 5.2) is the fallback hero character.
- **MPFB2** (free Blender add-on, CC0 output) - for elders, kids and extras when downloads run out.
- **CGTrader / TurboSquid free sections** - only if the licence says Royalty Free / Standard.
- VRoid/VRM models have good mouth shapes but an anime look; fine for experiments, not the Pixar target.

## 3. Submit it

1. Make a folder per character: `assets/incoming/<short_name>/` (e.g. `assets/incoming/rohan/`; lowercase, no version suffix).
2. Put the download in it as-is (the `.zip` is fine), plus a screenshot of the licence on the download page
   as `licence_page.png` (or `.jpg`/`.pdf`). The check only warns without it; certification needs it.
3. Fill in `source.yaml` (a template is created on the first check):

   ```yaml
   title: "Stylized Boy"          # title on the site; quote it if it contains ': '
   url: https://sketchfab.com/3d-models/...   # needed: some licences only count on certain sites
   author: someone
   licence: CC-BY-4.0             # exactly as shown on the page ("license:" also works)
   # optional
   age_group: teen                # child | teen | adult | elder
   gender: male                   # female | male (for Hindi agreement)
   intended_role: lead            # lead | supporting | extra
   tags: []                       # tags from the page (AI/fan-art tags fail the check)
   notes: ""
   ```

4. Run the check (from the repo root):

   ```bash
   .venv/bin/python -m orchestrator.main check-character --all
   # or one item:
   .venv/bin/python -m orchestrator.main check-character assets/incoming/rohan
   ```

   `--all` checks the sub-folders of `assets/incoming/` only; loose files there are skipped. A model file or
   `.zip` passed directly reads `<name>.source.yaml` next to it (e.g. `rohan.zip` -> `rohan.source.yaml`, and
   `rohan.licence_page.png`), or the folder's `source.yaml` only when that folder holds nothing but this one
   download.
   Archives are opened safely: no paths outside the archive, no symlinks or passwords, at most 20,000 files
   and 4 GB unpacked, and no zip bombs. A broken or password-protected zip is a FAIL for that item only.

5. Read `assets/incoming/<name>/CHECK_RESULT.md` and look at the previews it lists
   (full body, face, face with mouth open).

If the model has no rig: upload it to **mixamo.com > Upload Character > Auto-Rigger**, download
*FBX, With Skin*, save it in the same folder as `rigged.fbx`, and re-run the check. (Claude Code later moves
the Mixamo skeleton and weights back onto the original mesh so its face shapes survive.)

## 4. What the grades mean

| Grade | Meaning | Use |
|---|---|---|
| **A** | Rigged humanoid (skinned) + a full speech set + blink + eyes + brows + teeth/tongue. Speech set: at least 10 Oculus visemes including PP, FF, aa, O and U, or at least 10 ARKit mouth shapes including jawOpen, mouthClose, mouthFunnel, mouthPucker and mouthPress L/R or mouthRoll Lower/Upper | Main speaking character |
| **B** | Usable after one-time automated setup (rigging, viseme poses from VRM vowels / partial ARKit / face bones, adding missing blink/brows/teeth) | Speaking character after certification |
| **C** | Jaw-only or no face controls, or a non-humanoid creature | Extras, background, creatures |
| **PENDING** | Technically graded, but the licence is not accepted yet (unknown label, wrong site, or a CC-BY credit field missing) | Fix `source.yaml` and re-check |
| **FAIL** | Licence not allowed (incl. AI/fan-art/franchise tags or title words), import failed, no meshes, a broken or unsafe archive, missing textures (any image the file points to, even an unused world HDRI on the author's disk; the GLB download avoids this) or linked files, or far too heavy (over 2M triangles at render level) | Do not use |
| **INCOMPLETE** | Blender timed out or crashed while checking | Re-run; try the FBX/GLB download if it repeats |

Exit codes (for scripts): 0 = every item A/B/C, 65 = some PENDING and none failed, 66 = any FAIL or
INCOMPLETE, 78 = Blender missing or the wrong version (nothing is graded), 2 = nothing to check.

The checker opens downloads with Blender's script auto-run **disabled**, so code embedded in a `.blend`
never runs, and Blender gets no API keys from your environment. It flags embedded scripts, Python drivers,
linked libraries and files outside the download folder for review before certification; textures from
outside the download are never read for the previews (they show magenta). A model lying down or with
Y-up axes gets an orientation warning; measurements use the rig's rest pose.

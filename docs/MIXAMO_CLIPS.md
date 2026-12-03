# Mixamo clips: only the emotional gestures (optional)

Most body motion now comes from the Quaternius Universal Animation Library you downloaded (CC0, decision #34):
idles, talking, yes/no, walking, sitting, eating, farming, dancing and more. Its free version has **no emotional
gestures**, so these 10 come from Adobe Mixamo (free; commercial use allowed; raw files must not be shared or used for
AI training, spec §7.6). Mixamo needs your own Adobe login, so only you can download them.

**Time:** about 10 minutes. **Optional:** without them, characters still idle, talk, nod, walk and sit, and the face
carries the emotion.

## 1. Download settings (the same for every clip)

1. Log in at https://www.mixamo.com, open **Animations**, search the name below and click the closest result.
2. Click **Download** and set:
   - **Format:** FBX Binary (.fbx)
   - **Skin:** **Without Skin**
   - **Frames per Second:** 30
   - **Keyframe Reduction:** none
3. Save it as `assets/raw/mixamo/<file name>.fbx` (create the folder the first time; it never leaves your machine).

If a name isn't found exactly, pick the result that matches the description.

## 2. The 10 clips

| File name | Search on Mixamo | What it is |
|---|---|---|
| `wave` | Waving | Waving hello |
| `laugh` | Laughing | Laughing |
| `thinking` | Thinking | Hand to chin, thinking |
| `surprised` | Surprised | Startled reaction |
| `angry` | Angry | Angry gesture |
| `sad_idle` | Sad Idle | Standing, slumped |
| `shrug` | Shrugging | "I don't know" |
| `clap` | Clapping | Clapping |
| `namaste` | Praying | Hands together (closest to नमस्ते; Claude adjusts it) |
| `point` | Pointing | Pointing at something |

## 3. Then

Tell Claude "Mixamo clips are in". It converts them onto every character and shows you a contact sheet.

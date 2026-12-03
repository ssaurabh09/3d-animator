# Voice recording guide

Your recordings become the **voice references** that the TTS engine clones (spec §8, Appendix A). Clean,
consistent clips matter more than anything else here: the engine copies whatever it hears, including room echo,
fan noise and mumbled words.

**Time needed:** about 30-45 minutes per voice, including retakes.
**Minimum:** 3 clips each for neutral, happy, sad and angry (12 clips, about 3 minutes of audio).
**Best:** all 20 core clips, plus the 6 optional surprised/scared clips.

---

## 1. Who records what

- Each character gets one **voice_id**, in lowercase: `meera` is the first, for मीरा, the adult female lead.
- One person per character. If you voice two characters, make the voices clearly different (pitch, pace, energy),
  and keep each one the same every time.
- **Consent:** each person consents for themselves; a parent consents for a child. Recordings stay on your
  machines and are never uploaded to any cloud service.
- If nobody can voice a character, skip it: the engine's built-in Hindi voices are the fallback (spec §8).

The lines below do not use gendered first-person verbs (गया/गई), so the same lines work for any voice.

## 2. Set up (5 minutes)

1. **Room:** a small room with soft things in it (bed, curtains, sofa). A wardrobe full of clothes is perfect.
   Avoid bathrooms, kitchens and empty rooms: they echo.
2. **Quiet:** fans and AC off, windows shut, phone on Do Not Disturb, TV off in the next room.
3. **Recorder app:**
   - iPhone: Voice Memos, with *Settings → Apps → Voice Memos → Audio Quality → Lossless*.
   - Android: any recorder that can save **WAV**; pick 48 kHz if offered.
   - Mac: Audacity (free) set to 48000 Hz, exported as WAV.
   - If your app can only save M4A/AAC, use its highest quality setting; it will be converted.
4. **Phone position:** 15-25 cm from your mouth, slightly to one side (so breath doesn't hit it), at the **same
   distance for every clip**. Prop it on books rather than holding it.
5. **Test:** record one line, play it back on headphones, and listen for hum, echo or clicks.

## 3. How to record each clip

1. Start recording, **wait 1 second in silence**, read the line, **wait 1 second**, stop.
2. Read the line **exactly as written**. If you slip or change a word, record it again. Don't fix it by editing
   the text unless you tell Claude.
3. **Act the emotion** at a natural, talking level: happy is bright, sad is soft and slow, angry is firm and
   sharp, but **no shouting and no whispering**. Shouting clips and whispers clone badly.
4. Keep the **same character voice** (age, pitch, energy) across all clips.
5. Not too loud: the level should never hit the top. If it distorts on angry lines, move the phone back a little
   and keep it there for the rest.
6. Drink water between emotions; take a short break after each set.

## 4. File names and folder

Save each clip as `<emotion>_<nn>.wav` in `assets/voices/<voice_id>/`, for example:

```
assets/voices/meera/neutral_01.wav
assets/voices/meera/happy_03.wav
```

The names are listed with each line below. **You only need to save the WAV files.** Tell Claude when they are
in, and it creates the matching transcript `.txt` files from this guide and checks every clip.

Add one `consent.yaml` per voice folder:

```yaml
voice_id: meera
character: मीरा
speaker: "<full name of the person who recorded>"
consent: "I agree that these recordings are used as a voice reference for text-to-speech on this YouTube channel."
consent_by: "<speaker's name, or the parent for a child>"
date: 2026-12-02
```

## 5. The lines

Each line takes about 10-20 seconds at a natural pace. Between them, the lines cover प ब म, फ़ ज़ ख़ ग़ क़,
श ष क्ष ज्ञ ऋ, ड़ ढ़, nasal vowels (माँ, कहाँ, नहीं), spoken numbers and a few English words, which is what the
engine needs to hear.

### Neutral: calm, everyday narration

| File | Line |
|---|---|
| `neutral_01` | नमस्ते! आज सुबह सात बजे बाज़ार खुला, और पहली दुकान पर ताज़ी सब्ज़ियाँ आईं। पालक, बैंगन, मटर और फूलगोभी, सब कुछ पच्चीस रुपये किलो मिल रहा था। लोग धीरे-धीरे अपने थैले भरते रहे। |
| `neutral_02` | हमारे गाँव में एक पुराना पीपल का पेड़ है। उसकी छाँव में बच्चे पढ़ते हैं, और बुज़ुर्ग शाम को बैठकर बातें करते हैं। कहते हैं, यह पेड़ लगभग डेढ़ सौ साल पुराना है। |
| `neutral_03` | ज्ञान बाँटने से बढ़ता है। विद्यालय के शिक्षक ने कक्षा में बताया कि सूरज पृथ्वी से लगभग पंद्रह करोड़ किलोमीटर दूर है, और उसकी रोशनी हम तक आठ मिनट में पहुँचती है। |
| `neutral_04` | कृपया ध्यान दें। दिल्ली जाने वाली गाड़ी प्लेटफ़ॉर्म नंबर चार पर साढ़े तीन बजे आएगी। यात्रियों से अनुरोध है कि अपना सामान अपने पास रखें और सुरक्षा का ध्यान रखें। |
| `neutral_05` | हर वर्ष सर्दियों में पहाड़ों पर बर्फ़ गिरती है, और नदियाँ धीरे-धीरे जम जाती हैं। मार्च आते ही धूप खिलने लगती है, फूल महकने लगते हैं, और पूरी घाटी फिर से हरी-भरी हो जाती है। |

### Happy: bright, warm, smiling

| File | Line |
|---|---|
| `happy_01` | अरे वाह! तुमने तो कमाल कर दिया! पूरी परीक्षा में सौ में से अट्ठानवे नंबर? मुझे पता था, तुम्हारी मेहनत ज़रूर रंग लाएगी। चलो, आज इसी ख़ुशी में मिठाई खाते हैं! |
| `happy_02` | आज मेरा जन्मदिन है, और सबने मिलकर कितना सुंदर सरप्राइज़ बनाया! गुब्बारे, फूल, और मेरा पसंदीदा चॉकलेट केक भी! सच कहूँ, इससे अच्छा तोहफ़ा कोई हो ही नहीं सकता। |
| `happy_03` | देखो, देखो! बारिश शुरू हो गई! मोर नाच रहे हैं, बच्चे काग़ज़ की नावें बहा रहे हैं, और हवा में मिट्टी की ख़ुशबू फैल गई है। ऐसा मौसम तो बरसों बाद आया है! |
| `happy_04` | हमारी टीम जीत गई! आख़िरी ओवर में छह गेंदों पर बारह रन चाहिए थे, और कप्तान ने लगातार दो छक्के मार दिए! पूरा स्टेडियम ख़ुशी से झूम उठा। |
| `happy_05` | माँ ने आज मेरी पसंद का खाना बनाया है: गरम-गरम पूरियाँ, आलू की सब्ज़ी और मीठी खीर। रसोई से इतनी अच्छी ख़ुशबू आ रही है कि अब बिल्कुल इंतज़ार नहीं होता! |

### Sad: soft, slower, heavy

| File | Line |
|---|---|
| `sad_01` | वह पुराना घर अब बिक चुका है। उसी आँगन में हमने बचपन बिताया था, जहाँ दादी हर शाम कहानियाँ सुनाती थीं। आज वहाँ से गुज़रते हुए लगा, जैसे कोई अपना हमेशा के लिए चला गया हो। |
| `sad_02` | बहुत कोशिश की, पर इस बार भी बात नहीं बनी। सारी तैयारी, रात-रात भर की पढ़ाई, सब बेकार लगता है। शायद क़िस्मत में अभी यह लिखा ही नहीं था। |
| `sad_03` | बाबूजी के जाने के बाद यह कमरा बहुत ख़ाली लगता है। उनकी ऐनक अब भी मेज़ पर रखी है, और खिड़की के पास उनकी कुर्सी वैसे ही पड़ी है, जैसे वे अभी लौट आएँगे। |
| `sad_04` | बारिश में भीगता वह छोटा-सा पिल्ला दुकान के बाहर काँप रहा था। किसी ने उसकी तरफ़ देखा तक नहीं। उसकी आँखों में इतनी उदासी थी कि मन भर आया। |
| `sad_05` | दोस्त, तुम्हारे बिना यह शहर बहुत सूना लगेगा। कल सुबह छह बजे तुम्हारी ट्रेन है, और समझ नहीं आ रहा कि अलविदा कैसे कहूँ। वादा करो, फ़ोन ज़रूर करते रहना। |

### Angry: firm and sharp, but not shouting

| File | Line |
|---|---|
| `angry_01` | बस, बहुत हो गया! मैंने तुम्हें तीन बार समझाया था कि दरवाज़ा खुला मत छोड़ना। अब देखो, बकरी अंदर घुसकर सारे पौधे खा गई! कितनी बार कहूँ, ज़रा तो ध्यान रखा करो! |
| `angry_02` | यह क्या तरीक़ा है? दो घंटे से लोग लाइन में खड़े हैं, और आप कह रहे हैं कि खिड़की बंद हो गई? सबको काम पर जाना है! यह सरासर नाइंसाफ़ी है, मैनेजर को बुलाइए। |
| `angry_03` | किसने मेरी किताब फाड़ी? सच-सच बताओ! परसों परीक्षा है, और इसमें मेरे सारे नोट्स थे। ऐसी शरारत बिल्कुल बर्दाश्त नहीं होगी। अगर किसी ने अभी नहीं बताया, तो आज कोई बाहर खेलने नहीं जाएगा, समझे? |
| `angry_04` | पूरे मोहल्ले का कूड़ा यहीं फेंक दिया जाता है! बच्चे इसी गली में खेलते हैं, बीमार पड़ जाएँगे। नगर निगम में पाँच बार शिकायत की, पर कोई सुनता ही नहीं। अब चुप बैठना मुमकिन नहीं! |
| `angry_05` | झूठ मत बोलो! मैंने अपनी आँखों से देखा था कि गुल्लक से पैसे तुमने निकाले। ग़लती सबसे होती है, पर उसे छिपाना उससे भी बड़ी ग़लती है। |

### Surprised (optional)

| File | Line |
|---|---|
| `surprised_01` | क्या? सच में? तुम लंदन से वापस आ गए? किसी को बताया तक नहीं! अरे, यह तो कमाल का सरप्राइज़ है। चलो, अंदर आओ, सबको बुलाते हैं! |
| `surprised_02` | अरे! यह तोता तो सचमुच बोल रहा है! इसने अभी साफ़-साफ़ "राम-राम" कहा। मैंने आज तक ऐसा कुछ नहीं देखा था! दादी, जल्दी आइए, ज़रा आप भी सुनिए! |
| `surprised_03` | इतनी बड़ी लॉटरी? पूरे एक करोड़ रुपये? नहीं, नहीं, ज़रूर कोई मज़ाक़ कर रहा है। ज़रा फिर से पढ़कर सुनाओ, नाम सही तो लिखा है ना? |

### Scared (optional)

| File | Line |
|---|---|
| `scared_01` | श्श्श... धीरे बोलो। बाहर किसी के क़दमों की आवाज़ आ रही है। इतनी रात को कौन हो सकता है? दरवाज़े की कुंडी लगा दो, जल्दी! |
| `scared_02` | बत्ती चली गई, और फ़ोन की बैटरी भी ख़त्म! अँधेरे में कुछ दिखाई नहीं दे रहा। यह पत्तों की सरसराहट... कहीं कोई साँप तो नहीं? |
| `scared_03` | नाव बहुत हिल रही है! पानी अंदर आ रहा है! कसकर पकड़ो, छोड़ना मत! किनारा अभी कितना दूर है? हे भगवान, बस किसी तरह सही-सलामत पहुँच जाएँ। |

## 6. Children and elders

Record a consenting family member of the right age with the same lines, in their own folder (for example
`assets/voices/dadi/`). Or record yourself in a normal voice: the pipeline can shift pitch and formants to make a
child or elder voice, and you approve the result once (spec §8).

## 7. Checklist before you tell Claude

- [ ] Quiet room, phone at a fixed 15-25 cm, Lossless/WAV setting on.
- [ ] At least 3 clips each for neutral, happy, sad and angry.
- [ ] 1 second of silence at the start and end of every clip; no clipping.
- [ ] Every clip read exactly as written (re-recorded after slips).
- [ ] Files named `<emotion>_<nn>.wav` in `assets/voices/<voice_id>/`, plus `consent.yaml`.

Then tell Claude: "voice recordings for `<voice_id>` are in". It creates the transcripts and checks each clip
(level, noise, silence, length, and that the words match), and asks you to re-record only the clips that fail.

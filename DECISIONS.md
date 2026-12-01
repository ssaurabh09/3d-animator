# Decisions log

Every project decision goes here: date, decision, why, and who decided. Never delete an entry. If a decision
changes, add a new row marked "supersedes #n". Details live in the cited docs:
- R§ = `Research - Open-Source Landscape and Plan Review.md`
- S§ = `Automated 3D Animation Studio - Spec v2.md`
- C§ = `docs/CONTRACTS.md`

| # | Date | Decision | Why | By |
|---|---|---|---|---|
| 1 | 2026-12-01 | Everything must cost $0: open-source, local or genuinely free tiers only; quality first | Stated constraint | User |
| 2 | 2026-12-02 | Both formats: Shorts 9:16 and 16:9, chosen per episode, with optional `also_render`. Never crop 16:9 to 9:16 | User wants both | User |
| 3 | 2026-12-02 | Any audience, mixed genres (education, jokes, stories, entertainment); `made_for_kids` set per episode from the content | User wants variety | User |
| 4 | 2026-12-02 | The AI writes all ideas and stories. A human approve gate stays optional (`review.first_n` = 40 until YouTube Partner Program acceptance) | User will not write premises; reduces the inauthentic-content risk (S§12) | User + spec |
| 5 | 2026-12-02 | Characters are downloaded by the user; Claude does the certification. Blender Studio's Rain v4 and MPFB2 (free generated humans) are the fallback | User wants a Pixar look but has no time for weeks of Blender work | User |
| 6 | 2026-12-02 | The user records consented voice clips as TTS cloning references | User can record | User |
| 7 | 2026-12-02 | Gemini API free tier is acceptable; the channel owner is an individual (revenue-capped licences are OK) | User answers | User |
| 8 | 2026-12-01 | Pin Blender 5.2 LTS (5.2.5) on both machines; use the official tarball on Ubuntu | 5.0 removed the old Action API; Rain v4 targets 5.2 (R§4.8) | Research |
| 9 | 2026-12-01 | Keep the Blender pipeline. Generative video is only an optional Phase-6 hybrid for close-ups | 8 GB GPU: too slow, characters drift (R§4.13) | Research |
| 10 | 2026-12-01 | Drop VibeVoice-Hindi-7B and edge-tts. A Phase-0 TTS bake-off decides between Maya2 Native, Chatterbox-hi, ZONOS3-Mini and VoxCPM2 | Licence, quality and VRAM problems (R§4.3) | Research |
| 11 | 2026-12-01 | Use the official Gemini API instead of the Antigravity proxy, with a local LLM fallback. Kids-directed ideas use the local LLM by default | The proxy breaks Google's terms; Gemini's terms bar under-18 services (S§4.2) | Research + spec |
| 12 | 2026-12-01 | Lip-sync comes from known-text forced alignment (vakyansh wav2vec2 Hindi + torchaudio), epitran G2P, Oculus-15 visemes and a jaw channel. WhisperX is dropped | WhisperX's Hindi model has no licence; MMS aligners are non-commercial (R§4.5) | Research |
| 13 | 2026-12-01 | One master timeline (`resolved_trace.json`), a deterministic performance layer and a rules-based camera engine. The LLM gives intent only | LLMs fail at camera geometry (R§4.8) | Research |
| 14 | 2026-12-02 | Mixamo is the canonical body skeleton. Downloads are graded A/B/C/PENDING/FAIL by `check-character` | Mixamo clips apply without retargeting (S§7) | Spec |
| 15 | 2026-12-02 | Licence gate is a closed allowlist. NC, ND, SA and editorial are denied; anything unclear is PENDING; CC-BY needs title, author and url; a licence screenshot is required at certification | Monetized YouTube; never approve by guesswork (S§11) | Spec |
| 16 | 2026-12-02 | A missing image not used by the character's materials (e.g. a world HDRI) is a warning, not a FAIL | The studio uses its own sets and lighting; it was falsely failing good downloads (C§4.4) | Claude |
| 17 | 2026-12-02 | Music comes from the YouTube Audio Library plus curated ACE-Step 1.5 cues. MusicGen, YuE2 and MMAudio are excluded | Their licences are non-commercial (R§4.9) | Research |
| 18 | 2026-12-02 | Final render is EEVEE 1080p as a resumable PNG sequence; the budget is about 1.1-2.8 h per video until benchmarked | The v1 targets were 5-10× too optimistic (R§6) | Research |
| 19 | 2026-12-02 | Multi-agent workflows run only when the user opts in. Code is reviewed by agents that must reproduce each finding | Cost control; real bugs only | User + Claude |

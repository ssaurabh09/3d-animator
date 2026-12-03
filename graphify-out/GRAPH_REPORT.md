# Graph Report - 3d-gen-auto  (2026-12-03)

## Corpus Check
- 130 files · ~67,794,963 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 1401 nodes · 3046 edges · 67 communities detected
- Extraction: 76% EXTRACTED · 24% INFERRED · 0% AMBIGUOUS · INFERRED: 745 edges (avg confidence: 0.8)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `969be39c`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- [[_COMMUNITY_Community 0|Community 0]]
- [[_COMMUNITY_Community 1|Community 1]]
- [[_COMMUNITY_Community 2|Community 2]]
- [[_COMMUNITY_Community 3|Community 3]]
- [[_COMMUNITY_Community 4|Community 4]]
- [[_COMMUNITY_Community 5|Community 5]]
- [[_COMMUNITY_Community 6|Community 6]]
- [[_COMMUNITY_Community 7|Community 7]]
- [[_COMMUNITY_Community 8|Community 8]]
- [[_COMMUNITY_Community 9|Community 9]]
- [[_COMMUNITY_Community 10|Community 10]]
- [[_COMMUNITY_Community 11|Community 11]]
- [[_COMMUNITY_Community 12|Community 12]]
- [[_COMMUNITY_Community 13|Community 13]]
- [[_COMMUNITY_Community 14|Community 14]]
- [[_COMMUNITY_Community 15|Community 15]]
- [[_COMMUNITY_Community 16|Community 16]]
- [[_COMMUNITY_Community 17|Community 17]]
- [[_COMMUNITY_Community 18|Community 18]]
- [[_COMMUNITY_Community 19|Community 19]]
- [[_COMMUNITY_Community 20|Community 20]]
- [[_COMMUNITY_Community 21|Community 21]]
- [[_COMMUNITY_Community 22|Community 22]]
- [[_COMMUNITY_Community 23|Community 23]]
- [[_COMMUNITY_Community 24|Community 24]]
- [[_COMMUNITY_Community 25|Community 25]]
- [[_COMMUNITY_Community 26|Community 26]]
- [[_COMMUNITY_Community 27|Community 27]]
- [[_COMMUNITY_Community 28|Community 28]]
- [[_COMMUNITY_Community 29|Community 29]]
- [[_COMMUNITY_Community 30|Community 30]]
- [[_COMMUNITY_Community 31|Community 31]]
- [[_COMMUNITY_Community 32|Community 32]]
- [[_COMMUNITY_Community 33|Community 33]]
- [[_COMMUNITY_Community 34|Community 34]]
- [[_COMMUNITY_Community 35|Community 35]]
- [[_COMMUNITY_Community 36|Community 36]]
- [[_COMMUNITY_Community 37|Community 37]]
- [[_COMMUNITY_Community 38|Community 38]]
- [[_COMMUNITY_Community 39|Community 39]]
- [[_COMMUNITY_Community 40|Community 40]]
- [[_COMMUNITY_Community 41|Community 41]]
- [[_COMMUNITY_Community 42|Community 42]]
- [[_COMMUNITY_Community 43|Community 43]]
- [[_COMMUNITY_Community 44|Community 44]]
- [[_COMMUNITY_Community 45|Community 45]]
- [[_COMMUNITY_Community 46|Community 46]]
- [[_COMMUNITY_Community 47|Community 47]]
- [[_COMMUNITY_Community 48|Community 48]]
- [[_COMMUNITY_Community 49|Community 49]]
- [[_COMMUNITY_Community 50|Community 50]]
- [[_COMMUNITY_Community 51|Community 51]]
- [[_COMMUNITY_Community 52|Community 52]]
- [[_COMMUNITY_Community 53|Community 53]]
- [[_COMMUNITY_Community 54|Community 54]]
- [[_COMMUNITY_Community 55|Community 55]]
- [[_COMMUNITY_Community 56|Community 56]]
- [[_COMMUNITY_Community 57|Community 57]]
- [[_COMMUNITY_Community 58|Community 58]]
- [[_COMMUNITY_Community 59|Community 59]]
- [[_COMMUNITY_Community 60|Community 60]]
- [[_COMMUNITY_Community 61|Community 61]]
- [[_COMMUNITY_Community 63|Community 63]]
- [[_COMMUNITY_Community 64|Community 64]]
- [[_COMMUNITY_Community 65|Community 65]]
- [[_COMMUNITY_Community 66|Community 66]]
- [[_COMMUNITY_Community 75|Community 75]]

## God Nodes (most connected - your core abstractions)
1. `StageError` - 49 edges
2. `load_settings()` - 41 edges
3. `sm_unload_motion()` - 28 edges
4. `facts_factory()` - 25 edges
5. `run_blender()` - 25 edges
6. `grade()` - 24 edges
7. `sm_fail()` - 23 edges
8. `sm_default_options()` - 23 edges
9. `sm_get_error()` - 22 edges
10. `run_plan()` - 22 edges

## Surprising Connections (you probably didn't know these)
- `test_voice_table_points_at_a_configured_engine()` --calls--> `load_settings()`  [INFERRED]
  tests/test_tts.py → orchestrator/settings.py
- `_maya2_ready()` --calls--> `load_settings()`  [INFERRED]
  tests/test_tts.py → orchestrator/settings.py
- `runner()` --calls--> `load_settings()`  [INFERRED]
  tests/test_exitcodes.py → orchestrator/settings.py
- `test_meera_line_through_tts_align_and_qc()` --calls--> `load_settings()`  [INFERRED]
  tests/test_align.py → orchestrator/settings.py
- `test_check_ffmpeg_reports_every_miss_as_config()` --calls--> `load_settings()`  [INFERRED]
  tests/test_ffmpeg_tools.py → orchestrator/settings.py

## Communities (76 total, 3 thin omitted)

### Community 0 - "Community 0"
Cohesion: 0.05
Nodes (64): angles_to(), append_actions(), append_collection(), build(), build_aim(), build_body(), build_face(), camera() (+56 more)

### Community 1 - "Community 1"
Cohesion: 0.09
Nodes (61): bind_convs(), bind_skeleton(), bind_tok(), bind_vq(), build_remap(), build_vocab(), check_file(), check_tok_tables() (+53 more)

### Community 2 - "Community 2"
Cohesion: 0.06
Nodes (63): analyse_armature(), analyse_files(), analyse_scripts(), analyse_shape_keys(), character_images(), discover_objects(), extent(), facing_axis() (+55 more)

### Community 3 - "Community 3"
Cohesion: 0.09
Nodes (52): bone_rotations(), canonical(), cont6d(), exact_asin(), facing(), frame_features(), len3(), qconj() (+44 more)

### Community 4 - "Community 4"
Cohesion: 0.1
Nodes (41): grade(), Grade one character from inspector facts + source.yaml. `incomplete` = why Blend, Grade one character from inspector facts + source.yaml. `incomplete` = why Blend, Grade one character from inspector facts + source.yaml. `incomplete` = why Blend, facts_factory(), FakeBlender, make_facts(), facts.json of a tier-A character in the current inspector contract (p0.2). (+33 more)

### Community 5 - "Community 5"
Cohesion: 0.13
Nodes (39): check_joints(), check_run(), decode_codes(), decode_plain(), encode_motion(), encode_prompt(), fade_from_prefix(), fill_window() (+31 more)

### Community 6 - "Community 6"
Cohesion: 0.08
Nodes (37): bake(), basis_rotation(), depth(), fidelity(), goto(), import_clip(), main(), mute_runtime_layers() (+29 more)

### Community 7 - "Community 7"
Cohesion: 0.1
Nodes (34): _result(), check_source(), classify(), _compact(), credit_line(), denied_terms(), _grams(), _label_key() (+26 more)

### Community 8 - "Community 8"
Cohesion: 0.1
Nodes (34): angle_deg(), apply_render_settings(), bone_world(), build_channel(), build_extras(), certify(), check_bones(), contract_checks() (+26 more)

### Community 9 - "Community 9"
Cohesion: 0.14
Nodes (29): main(), sm_is_text_valid(), sm_unload_text(), sm_free(), sm_get_model_meta(), sm_get_model_word(), sm_is_model_valid(), sm_meta() (+21 more)

### Community 10 - "Community 10"
Cohesion: 0.13
Nodes (25): main(), sm_generate_motion(), load_mapped(), load_read(), map_file(), sm_get_build_info(), sm_get_version(), sm_load() (+17 more)

### Community 11 - "Community 11"
Cohesion: 0.12
Nodes (31): sm_erff(), sm_expf(), sm_gelu(), sm_load4(), sm_store4(), sm_sum4(), attend(), conv() (+23 more)

### Community 12 - "Community 12"
Cohesion: 0.1
Nodes (31): body_plan(), camera_for(), _clean_frames(), loudnorm(), make_reel(), mix_dialogue(), _picker(), plan_timeline() (+23 more)

### Community 13 - "Community 13"
Cohesion: 0.09
Nodes (18): Combination, Diacritic, main(), parse_dia_defs(), Class modeling phonological segment., Construct Segment objectself.          Args:             form (string): the segm, Output string representation of Segment., Return feature vector for segment.          Args:             feature_names (lis (+10 more)

### Community 14 - "Community 14"
Cohesion: 0.11
Nodes (26): certify(), _check_contract(), _check_extras(), _checked_blend(), load_face_map(), certify-character (spec §7.4), face step: a checked A/B .blend with a bone face, Spec §7.5: the gaze reaches the addressee; head and eyes turn towards it and sta, S§7.4 step 8: copy the certified .blend into assets/characters/<id>/, write the (+18 more)

### Community 15 - "Community 15"
Cohesion: 0.22
Nodes (25): sm_decode_codes(), sm_unload_motion(), sm_default_options(), sm_root_smooth(), test_seams(), dist_to(), failed_with(), finite() (+17 more)

### Community 16 - "Community 16"
Cohesion: 0.11
Nodes (24): _ass_time(), basic_video_qc(), check_ffmpeg(), Cue, encode_frames(), extract_frame(), ffmpeg_info(), ffprobe() (+16 more)

### Community 17 - "Community 17"
Cohesion: 0.14
Nodes (16): assets_dir(), blender_bin(), blender_gpu_backend(), blender_required_version(), ffmpeg_bin(), ffprobe_bin(), fonts_dir(), incoming_dir() (+8 more)

### Community 18 - "Community 18"
Cohesion: 0.11
Nodes (22): _arkit_forms(), arkit_name(), cc_viseme(), is_blink(), is_brow(), is_expression(), is_eye_part(), is_interior() (+14 more)

### Community 19 - "Community 19"
Cohesion: 0.11
Nodes (20): map_blender_rc(), Map a Blender process return code to a stage code (C§2).      0, 3, 65, 66, 75 a, _dead(), _incoming(), C§2 exit codes: Blender rc mapping, runner failures, main() and check-character, Reviewer repro: rohan_cc_by_nc.zip next to dadi's CC0 source.yaml graded A. Now, Reviewer repro: rohan_cc_by_nc.zip next to dadi's CC0 source.yaml graded A. Now, LOQ headless EEVEE may need Vulkan (docs/LOQ_SETUP.md step 9); the runner must p (+12 more)

### Community 20 - "Community 20"
Cohesion: 0.09
Nodes (22): channels_from_visemes(), ctc_align(), jaw_channel(), normalize_text(), phone_segments(), Known-text Hindi lip-sync maths (spec §4.6, C§3.3). Pure stdlib, so it is unit-t, Drop the inherent 'ə' that epitran's per-grapheme tuples keep but its word trans, IPA string -> phones (affricates and syllabic r kept whole; modifier marks attac (+14 more)

### Community 21 - "Community 21"
Cohesion: 0.12
Nodes (22): exit_code(), C§4.2: 0 when every item is A/B/C, 66 on any FAIL/INCOMPLETE, else 65 (PENDING);, C§4.2: 0 when every item is A/B/C, 66 on any FAIL/INCOMPLETE, else 65 (PENDING);, C§4.2: 0 when every item is A/B/C, 66 on any FAIL/INCOMPLETE, else 65 (PENDING);, cmd_certify_character(), cmd_check_character(), cmd_doctor(), cmd_make_set() (+14 more)

### Community 22 - "Community 22"
Cohesion: 0.15
Nodes (20): code_noise(), kth_largest(), pick_row(), pick_rows(), pow2i(), sm_exp(), sm_hash_gumbel(), sm_log() (+12 more)

### Community 23 - "Community 23"
Cohesion: 0.16
Nodes (23): base_step(), carve(), guide(), res_step(), sm_gen_base(), sm_gen_prepare(), sm_gen_res(), sm_gen_start() (+15 more)

### Community 24 - "Community 24"
Cohesion: 0.13
Nodes (21): _cap(), check_one(), _find_models(), input_hashes(), _inspect(), _load_face_names(), _model_like(), _name_check() (+13 more)

### Community 25 - "Community 25"
Cohesion: 0.18
Nodes (21): sm_ctx_create(), sm_ctx_free(), sm_encode_motion(), sm_encode_text(), sm_make_motion(), sm_text_from_vector(), wrap_text(), lock_spares() (+13 more)

### Community 26 - "Community 26"
Cohesion: 0.13
Nodes (19): blender_version(), BlenderResult, check_blender(), _kill_group(), _minimal_env(), Run headless Blender as an isolated subprocess with full logging.  Every call wr, Kill Blender and everything it spawned (it runs in its own session, so Ctrl-C ne, Kill Blender and everything it spawned (it runs in its own session, so Ctrl-C ne (+11 more)

### Community 27 - "Community 27"
Cohesion: 0.28
Nodes (18): sm_gen_scratch_floats(), sm_text_scratch_floats(), find(), gen_codes(), generate_all(), hist_of(), ids_of(), main() (+10 more)

### Community 28 - "Community 28"
Cohesion: 0.25
Nodes (18): sm_feat_tmp_doubles(), add(), canonical(), load_golden(), local_jerk(), made(), main(), mean() (+10 more)

### Community 29 - "Community 29"
Cohesion: 0.21
Nodes (18): cores(), entry(), join(), lock(), lock_done(), lock_init(), run_tasks(), sleep_on() (+10 more)

### Community 30 - "Community 30"
Cohesion: 0.21
Nodes (14): _certify_synth(), face_map(), _intake(), certify-character face step (spec §7.4 step 4, §7.5): face-map validation, the A, synth_blend(), test_bad_face_maps_are_rejected(), test_character_id_must_follow_the_spec_pattern(), test_face_channels_are_built_as_combine_nla_tracks() (+6 more)

### Community 31 - "Community 31"
Cohesion: 0.15
Nodes (14): align_lines(), lipsync_qc(), _pearson(), Alignment stage (spec §4.6, C§1 stage 8): run the align worker, then lipsync_qc, items: {line_id, wav, text}. Writes <work_dir>/lipsync/<line_id>.json; returns w, C§1 check records for one lipsync JSON (spec §10 lipsync_qc)., Write qc/lipsync_qc.json for the given lines; returns it (status fail if any lin, run_lipsync_qc() (+6 more)

### Community 32 - "Community 32"
Cohesion: 0.28
Nodes (16): curve_arcs(), dist(), distinct_points(), eval(), heading(), monotone(), move_frame(), next_chord() (+8 more)

### Community 33 - "Community 33"
Cohesion: 0.16
Nodes (16): collect_clips(), collect_pack_clips(), load_character(), parse_clip_name(), Body clip library (spec §7.6): retarget the user's Mixamo FBX downloads onto a c, Replace this rig's entries in actions.yaml with the new clips; other rigs' entri, Replace this rig's entries in actions.yaml with the new clips; other rigs' entri, talk_b' -> ('talk', 2); 'idle_happy' -> ('idle_happy', 1). (+8 more)

### Community 34 - "Community 34"
Cohesion: 0.26
Nodes (15): make_zip(), Untrusted downloads: archive limits, model discovery, source.yaml resolution (C§, rejected(), test_broken_zips_fail_cleanly(), test_dae_only_is_explained(), test_input_hashes_cover_models_and_zips(), test_small_compressible_files_are_fine(), test_unsupported_compression_fails_cleanly() (+7 more)

### Community 35 - "Community 35"
Cohesion: 0.12
Nodes (16): _canon(), _face_facts(), _num(), mouthPressLeft', 'mouthPress_L' and 'MouthPressL' all become 'mouthpressl'., mouthPressLeft', 'mouthPress_L' and 'MouthPressL' all become 'mouthpressl'., mouthPressLeft', 'mouthPress_L' and 'MouthPressL' all become 'mouthpressl'., C§4.4: Oculus >= min_keys incl. PP FF aa O U, or ARKit-lip >= min_keys incl. jaw, C§4.4: Oculus >= min_keys incl. PP FF aa O U, or ARKit-lip >= min_keys incl. jaw (+8 more)

### Community 36 - "Community 36"
Cohesion: 0.19
Nodes (13): documented(), C§4.5: the synthetic characters from tests/fixtures/make_test_characters.py grad, <case> ... -> expect <tier>' lines of the fixture's docstring (includes blend_ch, UniVRM 0.x layout: morph names only in primitives[].extras.targetNames, plus the, The .vrm path (imported as glTF) keeps UniVRM 0.x morph names, so the vowels are, The body is red only in its shader; a Workbench TEXTURE preview rendered it grey, C§2: assert_version() exits 78 (CONFIG), facts.json still records why., test_fixture_docstring_covers_c45() (+5 more)

### Community 37 - "Community 37"
Cohesion: 0.18
Nodes (8): _clip(), ffmpeg helpers: self-check (C§5), ASS layout, QC parsing; real-ffmpeg tests are, real_ff(), test_ass_uses_nested_subtitle_keys_and_safe_zone(), test_check_ffmpeg_reports_every_miss_as_config(), test_encode_and_qc_pass_on_a_good_clip(), test_extract_frame_with_percent_in_path(), test_qc_fails_frozen_silent_clip()

### Community 38 - "Community 38"
Cohesion: 0.21
Nodes (12): _load_dotenv(), load_settings(), Minimal KEY=VALUE parser: blank lines, # comments, `export KEY=...`, quotes and, Minimal KEY=VALUE parser: blank lines, # comments, `export KEY=...`, quotes and, settings.py: .env parsing, directory overrides, binary resolution, format profil, test_assets_and_workspace_dirs_move_their_children(), test_bad_settings_file_is_config_error(), test_bare_binary_name_is_looked_up_on_path() (+4 more)

### Community 39 - "Community 39"
Cohesion: 0.19
Nodes (7): clean(), lipsync_qc detectors (spec §10; each with a fixture proving it fires) and the re, 48 frames: 'माँ' = closure (frames 3-5) then an open vowel whose loudness rises, statuses(), test_clean_lipsync_passes_every_check(), test_each_lipsync_detector_fires(), test_meera_line_through_tts_align_and_qc()

### Community 40 - "Community 40"
Cohesion: 0.2
Nodes (13): generated_body(), One continuous generated take for a character's whole scene (decision #44): the, generate_take(), generate_takes(), load_prompts(), motion_blocks(), prompt_for(), Generated body motion (decision #44): a scene's segments -> prompt blocks -> one (+5 more)

### Community 41 - "Community 41"
Cohesion: 0.24
Nodes (10): add_file(), add_record(), main(), normpunc(), print_space(), add_file_gen(), add_record_gen(), main() (+2 more)

### Community 42 - "Community 42"
Cohesion: 0.19
Nodes (8): bvh_hierarchy(), _pack(), Body clip library (spec §7.6): clip naming, untrusted-download checks, catalog,, test_bvh_with_arms_down_rest_lands_standing_and_aligned(), test_mixamo_clip_retargets_faithfully_despite_a_stored_pose(), test_named_actions_are_picked_out_of_a_multi_action_gltf(), test_pack_clips_extract_only_listed_members(), test_pack_member_path_cannot_escape()

### Community 43 - "Community 43"
Cohesion: 0.21
Nodes (6): _pick(), run-plan maths (timeline, body plan, mix, resume) and make-set scatter: the part, test_dialogue_mix_is_sample_accurate_and_exactly_n_frames_long(), test_loud_speech_peaks_are_limited_so_loudnorm_stays_linear(), test_missing_body_clip_is_invalid_input(), _wav()

### Community 44 - "Community 44"
Cohesion: 0.18
Nodes (4): _logp(), Known-text lip-sync maths (spec §4.6, C§3.3): text normalization, CTC alignment,, Peaky emissions: frame t is token frames[t] with p=0.9, the rest share 0.1., test_ctc_alignment_finds_each_token_and_handles_repeats()

### Community 45 - "Community 45"
Cohesion: 0.35
Nodes (8): main(), edit_timeline(), made(), made_model(), main(), make_loop(), remake_range(), sm_generate_motion_ex()

### Community 46 - "Community 46"
Cohesion: 0.27
Nodes (10): blink_times(), _envelope(), perform_line(), phrases(), Face and head performance (spec §4.7): deterministic, seeded acting layered on a, 0..1 smooth bump: rise over `attack` s from `start`, hold, fall over `release` s, Smooth random wave in [-1, 1]: cosine-interpolated random knots every `period_s`, A blink near the line start, then exponential gaps clamped to BLINK_GAP_S. (+2 more)

### Community 47 - "Community 47"
Cohesion: 0.25
Nodes (10): generate_batch(), _kill_group(), load_voices(), TTS stage (spec §4.5, C§1 stage 6): resolve voices, run an engine worker in its, Engine fields for one line: {engine, builtin_voice} or {engine, ref_wav, ref_tex, Engine fields for one line: {engine, builtin_voice} or {engine, ref_wav, ref_tex, Run each engine's worker on its lines; returns LineResults in input order., Run each engine's worker on its lines; returns LineResults in input order. (+2 more)

### Community 48 - "Community 48"
Cohesion: 0.2
Nodes (11): _extract_all(), _is_zip(), locate(), Extract each zip into extract/<zip name>/, then any zip inside those once more (, Extract each zip into extract/<zip name>/, then any zip inside those once more (, Extract each zip into extract/<zip name>/, then any zip inside those once more (, Return {name, model, rigged, others, root} for a folder, model file or .zip., Return {name, model, rigged, others, root} for a folder, model file or .zip. (+3 more)

### Community 49 - "Community 49"
Cohesion: 0.42
Nodes (9): best(), clip(), main(), now(), on_pass(), timeline(), sm_get_error(), sm_set_thread_count() (+1 more)

### Community 50 - "Community 50"
Cohesion: 0.31
Nodes (9): sm_round_half(), erff_(), expf_(), from_ordered(), main(), ordered(), rel(), ulps() (+1 more)

### Community 51 - "Community 51"
Cohesion: 0.29
Nodes (8): _maya2_ready(), TTS stage (C§1 stage 6, C§3.4): voice resolution, the worker JSONL contract, exi, specs(), test_batch_resolves_voices_and_keeps_input_order_in_an_isolated_env(), test_maya2_writes_48k_mono_s16_and_is_reproducible(), test_unknown_voice_is_invalid_input(), test_voice_table_points_at_a_configured_engine(), test_worker_failures_map_to_contract_codes()

### Community 52 - "Community 52"
Cohesion: 0.22
Nodes (10): check_many(), intake_name(), workspace/character_checks/<name>; a second target with the same name in one run, workspace/character_checks/<name>; a second target with the same name in one run, workspace/character_checks/<name>; a second target with the same name in one run, Check every target; StageError(CONFIG) before grading anything when Blender is m, Check every target; StageError(CONFIG) before grading anything when Blender is m, Check every target; StageError(CONFIG) before grading anything when Blender is m (+2 more)

### Community 53 - "Community 53"
Cohesion: 0.2
Nodes (10): find_source(), (existing source file, where a template goes) for this target (C§4.1).      A fo, (existing source file, where a template goes) for this target (C§4.1).      A fo, (existing source file, where a template goes) for this target (C§4.1).      A fo, _yaml_in(), The reviewer's case: a CC-BY-NC zip next to another model's source.yaml must not, The reviewer's case: a CC-BY-NC zip next to another model's source.yaml must not, test_folder_uses_its_own_source() (+2 more)

### Community 54 - "Community 54"
Cohesion: 0.36
Nodes (8): load_model(), main(), TTS worker: Maya 2 Native through mlx-audio (spec §4.5, C§1 stage 6, C§3.4). Run, float waveform at `rate` -> int16 mono at 48 kHz., run(), synth(), to_s16_48k(), write_wav_atomic()

### Community 55 - "Community 55"
Cohesion: 0.32
Nodes (3): construct_cost_matrix(), main(), score()

### Community 56 - "Community 56"
Cohesion: 0.39
Nodes (6): lipsync(), Performance layer (spec §4.7): blink timing, emphasis, nods, emotion masking, ga, test_brows_rise_on_the_loud_word_and_head_nods_at_phrase_ends(), test_emotion_eases_off_under_closures_and_stays_in_range(), test_head_and_gaze_stay_small_and_inside_rig_limits(), test_same_seed_same_performance_new_seed_new_one()

### Community 57 - "Community 57"
Cohesion: 0.43
Nodes (7): align_one(), emissions(), load_model(), main(), Alignment worker (spec §4.6, C§1 stage 8, C§3.3). Runs in venvs/align only (CPU), read_wav(), rms_per_frame()

### Community 58 - "Community 58"
Cohesion: 0.38
Nodes (5): find_golden(), free_goldens(), load_goldens(), rnd(), test_decoder()

### Community 59 - "Community 59"
Cohesion: 0.57
Nodes (6): sm_half(), frand(), main(), make_q8(), naive(), weight()

### Community 60 - "Community 60"
Cohesion: 0.29
Nodes (7): find_licence_page(), (existing licence-page screenshot, where it should go) next to the source.yaml i, (existing licence-page screenshot, where it should go) next to the source.yaml i, (existing licence-page screenshot, where it should go) next to the source.yaml i, C§4.1: licence_page.png|jpg|pdf pairs with source.yaml, '<stem>.licence_page.*', C§4.1: licence_page.png|jpg|pdf pairs with source.yaml, '<stem>.licence_page.*', test_licence_page_sits_next_to_the_source_in_use()

### Community 61 - "Community 61"
Cohesion: 0.47
Nodes (5): load_layout(), make_set(), Sets (spec §7.7): build a set .blend from a kit layout and register it.  make_se, Seeded small-plant placements in a ring around the stage, avoiding spot_A and th, scatter()

### Community 63 - "Community 63"
Cohesion: 0.4
Nodes (5): _bad_zip(), Extract an untrusted zip after checking every header (spec §2.5, C§4.4).      Re, Extract an untrusted zip after checking every header (spec §2.5, C§4.4).      Re, _safe_extract(), test_kit_extract_takes_only_the_named_folder()

### Community 64 - "Community 64"
Cohesion: 0.4
Nodes (5): load_source(), Parse source.yaml. Returns (data, problem); a problem leaves data empty so the l, Parse source.yaml. Returns (data, problem); a problem leaves data empty so the l, Parse source.yaml. Returns (data, problem); a problem leaves data empty so the l, test_yaml_with_colon_in_title_is_a_clear_problem()

## Knowledge Gaps
- **293 isolated node(s):** `Face and body name lists for check-character detection (C§4.3).  No bpy import:`, `Lowercase and drop every non-alphanumeric character (Unicode letters and digits`, `Canonical ARKit name a key matches (its normalised name ends with it; Left/Right`, `a', 'i', 'u', 'e' or 'o' for VRM 0.x/1.0, VRoid Fcl_MTH_*, MMD あいうえお and *mouth_`, `Eyeball/iris/pupil/cornea/sclera, or 'eye' not followed by brow, lash or lid.` (+288 more)
  These have ≤1 connection - possible missing edges or undocumented components.
- **3 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `StageError` connect `Community 14` to `Community 33`, `Community 38`, `Community 7`, `Community 40`, `Community 12`, `Community 47`, `Community 16`, `Community 17`, `Community 48`, `Community 61`, `Community 26`, `Community 63`, `Community 31`?**
  _High betweenness centrality (0.254) - this node is a cross-community bridge._
- **Why does `log()` connect `Community 0` to `Community 2`, `Community 50`, `Community 6`?**
  _High betweenness centrality (0.171) - this node is a cross-community bridge._
- **Why does `import_model()` connect `Community 2` to `Community 0`, `Community 17`?**
  _High betweenness centrality (0.149) - this node is a cross-community bridge._
- **Are the 45 inferred relationships involving `StageError` (e.g. with `run_smoke_test()` and `_vec3()`) actually correct?**
  _`StageError` has 45 INFERRED edges - model-reasoned connections that need verification._
- **Are the 38 inferred relationships involving `load_settings()` (e.g. with `test_kit_extract_takes_only_the_named_folder()` and `test_loud_speech_peaks_are_limited_so_loudnorm_stays_linear()`) actually correct?**
  _`load_settings()` has 38 INFERRED edges - model-reasoned connections that need verification._
- **Are the 26 inferred relationships involving `sm_unload_motion()` (e.g. with `clip()` and `timeline()`) actually correct?**
  _`sm_unload_motion()` has 26 INFERRED edges - model-reasoned connections that need verification._
- **Are the 24 inferred relationships involving `facts_factory()` (e.g. with `test_full_arkit_rigged_is_a()` and `test_checks_use_c1_shape()`) actually correct?**
  _`facts_factory()` has 24 INFERRED edges - model-reasoned connections that need verification._
# IIDX video analysis data contract

The renderer expects these exact filenames and shapes. Additional keys are allowed, but do not omit required fields.

## `hud_telemetry_10fps.json`

Top-level keys:

- `metadata`: `song`, `artist`, `difficulty`, `level`, `style`, `total_notes`, `max_ex_score`, `duration_sec`, `fps`
- `hud_roi_coordinates`: exact ROI coordinates used for OCR/template extraction
- `result_ground_truth`: final result screen values. Required: `score`, `pg`, `gr`, `gd`, `bd`, `pr`, `cb`, `miss_count`, `clear_type`, `prev_best_score`, `rival_score`, `dj_level`
- `validation_summary`: consistency checks and OCR confidence notes
- `milestones`: at minimum `first_judged_note_sec`, `last_judged_note_sec`, `hud_active_end_sec`; optional crossing times such as `surpassed_rival_1624_sec`, `surpassed_mybest_1660_sec`, `lowest_gauge_after_80pct`
- `summary_1s`: per-second aggregate rows. Required fields used by renderer: `t`, `score`, `pg`, `gr`, `fast_minus_slow`, `judged_notes`, `accuracy_pct`, `ex_rate`
- `summary_5s`: five-second segment aggregates for report writing
- `timeline`: 10fps rows. Required keys:
  `frame_10fps`, `timestamp_sec`, `phase`, `score`, `pg`, `gr`, `gd`, `bd`, `pr`, `cb`, `fast`, `slow`, `groove_gauge`, `judged_notes`, `miss_count`, `ex_rate_total`, `accuracy_judged`, `fast_minus_slow`, `rival_diff`, `mybest_final_diff`, `confidence`

Validation rules:

- EX score is `PGREAT*2 + GREAT`.
- `judged_notes` is `PG+GR+GD+BD+PR`.
- Final timeline values should reconcile with `result_ground_truth`; note any exception in `validation_summary`.
- Use `phase="gameplay"` only while the live HUD is active. Result-screen rows must not be treated as gameplay.

## `hand_summary.json`

Top-level keys: `video`, `coordinate_system`, `left_hand`, `right_hand`, `role_division_by_key`, `intense_sections_top10`, `deliverables`.

Renderer-used fields:

- `left_hand.travel_distance.total_px`, `right_hand.travel_distance.total_px`
- `left_hand.keystroke_like_motion.event_count`, `right_hand.keystroke_like_motion.event_count`
- `left_hand.turntable_reach.ratio_of_detected_pct`
- `role_division_by_key.key_1` through `key_7`, each with `primary_hand`, `left_share_pct`, `right_share_pct`

## `hand_overlay_data.json`

Top-level keys:

- `coordinate_system`: exact hand-camera crop and optional key/turntable geometry
- `timeline_1s`: rows with `t_s`, `active`, `L_palm_speed`, `R_palm_speed`, `L_tip_speed`, `R_tip_speed`, `L_keystrokes`, `R_keystrokes`, `L_turntable_ratio`, `R_turntable_ratio`, `raw_intensity`, `intensity_0_100`
- `intense_sections_top10`
- `trajectory_15fps_schema`
- `trajectory_15fps`: rows with `t`, `f`, `L`, `R`; `L`/`R` are either null or objects containing palm coordinates in full-frame pixels (`palm_fx`, `palm_fy`), speed, turntable state, and keystroke-event state

## `lane_activity_30fps.csv`

Required columns:

`frame_30fps,frame_60fps,time_s,in_gameplay,s_on,k1_on,k2_on,k3_on,k4_on,k5_on,k6_on,k7_on,s_act,k1_act,k2_act,k3_act,k4_act,k5_act,k6_act,k7_act,s_onset,k1_onset,k2_onset,k3_onset,k4_onset,k5_onset,k6_onset,k7_onset,active_lane_count,nps_1s,nps_3s,hand_L_1s,hand_R_1s,is_burst`

## `input_events.csv`

Required columns:

`event_id,frame,time_s,lane,lane_idx,source,activity_peak,hold_frames,hit_flash,ctrl_matched,timing_offset_frames,timing_offset_ms,chord_id,chord_size,chord_lanes,with_scratch,hand_std,hand_shift`

## `density_1s.csv`

Required columns:

`sec,in_gameplay,total_events,key_events,scratch_events,chord_groups,max_chord_size,hand_L_std,hand_R_std,hand_L_shift,hand_R_shift,nps_2s_mean,is_burst,S,K1,K2,K3,K4,K5,K6,K7`

## `summary.json` from input analysis

Required top-level keys:

- `gameplay_window`
- `detection_totals`
- `density`
- `chords`
- `scratch`
- `hand_load`
- `timing_beam_minus_ctrl_ui`
- `burst_sections_threshold_15nps_2s`

Each burst row should include `start_s`, `end_s`, `duration_s`, `event_count`, `mean_nps`, `peak_1s_nps`, `peak_1s_time_s`, `max_chord_size`, `chord_2plus_count`, `scratch_count`, `hand_L_count`, `hand_R_count`, `hand_L_ratio`, `lane_counts`.

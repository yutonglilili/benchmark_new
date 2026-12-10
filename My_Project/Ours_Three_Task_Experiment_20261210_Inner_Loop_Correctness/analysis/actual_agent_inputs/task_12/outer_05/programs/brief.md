# A4 stage brief

Source version: cbb9117e4241e2313b28688be236d32c90c8548612f3ac437807182c9daf2b8b

Evaluation version: None

Registered content paths and diagnostic file locations are workspace relative, including inputs/. Recorded path strings inside public observations are data, not read grants. Case api=None for A3; A12 can resolve its own authorized references.

## objective

{"task": "Pull open the door of the brown bedside table.", "problem": null, "target": null}

## program

{"entry": {"program_id": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "file": "inputs/programs/193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513/policy.py", "inherited_aliases": {"trial_w01_p01": "0b4b6e380a811e75f6fe1895e0d7e7574af882829d330baab9d73816651404db"}}, "functions": [{"name": "_pub", "line": 280}, {"name": "get_robot_position", "line": 292}, {"name": "get_current_joint_positions", "line": 296}, {"name": "get_current_eef_pose", "line": 300}, {"name": "get_env_observation", "line": 304}, {"name": "get_object_pose", "line": 308}, {"name": "get_navigation_pose", "line": 312}, {"name": "navigate_relative", "line": 316}, {"name": "navigate_to_pose", "line": 320}, {"name": "solve_ik", "line": 324}, {"name": "move_to_joint_positions", "line": 328}, {"name": "move_hand", "line": 332}, {"name": "close_gripper", "line": 336}, {"name": "open_gripper", "line": 340}, {"name": "check_object_in_hand", "line": 344}, {"name": "point_prompt_molmo", "line": 348}, {"name": "segment_sam3_point_prompt", "line": 352}, {"name": "save_current_observation", "line": 356}, {"name": "grasp_deadline", "line": 360}, {"name": "_fmt_pair", "line": 377}, {"name": "inline_state", "line": 386}, {"name": "legacy_state", "line": 407}, {"name": "_candidate_verdict", "line": 423}, {"name": "pinch_gate", "line": 439}, {"name": "elapsed", "line": 543}, {"name": "log", "line": 547}, {"name": "call", "line": 551}, {"name": "save", "line": 568}, {"name": "unit", "line": 575}, {"name": "horiz", "line": 583}, {"name": "perp", "line": 589}, {"name": "wrap", "line": 593}, {"name": "quat_from_R", "line": 597}, {"name": "to_wxyz", "line": 624}, {"name": "point_at", "line": 629}, {"name": "plane_frame", "line": 636}, {"name": "dominant_z", "line": 659}, {"name": "band_face", "line": 675}, {"name": "fresh_base", "line": 701}, {"name": "tcp_now", "line": 721}, {"name": "step_ok", "line": 731}, {"name": "joints_now", "line": 744}, {"name": "_as_joints", "line": 758}, {"name": "solve_near", "line": 772}, {"name": "cart_move", "line": 816}, {"name": "tcp_move", "line": 858}, {"name": "servo_to", "line": 914}, {"name": "finger_state", "line": 939}, {"name": "grip_class", "line": 951}, {"name": "ik_ok", "line": 970}, {"name": "as_cloud", "line": 987}, {"name": "pose_of", "line": 1006}, {"name": "near_gate", "line": 1015}, {"name": "near_gate.gate", "line": 1017}, {"name": "segment", "line": 1039}, {"name": "best_mask", "line": 1056}, {"name": "handle_via_point", "line": 1080}, {"name": "observe_scene", "line": 1116}, {"name": "merge", "line": 1171}, {"name": "pinch_quat", "line": 1182}, {"name": "edge_quat", "line": 1190}, {"name": "make_plan", "line": 1201}, {"name": "go_to_pose", "line": 1405}, {"name": "dock_sane", "line": 1425}, {"name": "lane_goal", "line": 1441}, {"name": "dock", "line": 1463}, {"name": "reach_and_grasp", "line": 1491}, {"name": "opening_measure", "line": 1731}, {"name": "qmul", "line": 1785}, {"name": "rot_z", "line": 1797}, {"name": "base_step", "line": 1804}, {"name": "pull_door", "line": 1841}, {"name": "withdraw", "line": 2192}, {"name": "withdraw_pinch", "line": 2203}, {"name": "run", "line": 2233}, {"name": "run_task", "line": 2349}], "inherited_aliases": {"trial_w01_p01": "0b4b6e380a811e75f6fe1895e0d7e7574af882829d330baab9d73816651404db"}}

## record_binding

{"packet_id": "69bb706907202d0a145584f433bf398eb7ebe7c139ef05bcd43ef26fc5b930df", "snapshot_id": "0d4aeb4c4c7300b49b61d8196c01428ba862b3813d8d816b2853861d0053dde6", "scope": "global", "root": "inputs/rebuffer/global/", "manifest_sha256": "cb979a117ca3b1961adcdbc234111670153e132fe44181fcc310db1d967a3b36"}

## record_summary

{"packet_id": "69bb706907202d0a145584f433bf398eb7ebe7c139ef05bcd43ef26fc5b930df", "snapshot_id": "0d4aeb4c4c7300b49b61d8196c01428ba862b3813d8d816b2853861d0053dde6", "scope": "global", "schema_version": "ours-public-execution-v4-public-context", "layout_revision": "ours-three-level-records-v3-audit", "summary_revision": "program-usage-cohort-provenance-v1", "source_waves": ["ed1f28513c53748e273943a8b8cd3ebe635284e4fab69f4a1bca768c09634fc4", "81b49334a968757ce90a6d5db0c6163e82cfef0c1c759741d4672dd06563d324", "5f958e2b6f79130083ab5f58fb37716aad00ea5c9d6a5a4a2f86e597b1a4bf3b"], "selected_execution_set_id": "b7b9d2c907f50cc232f56991074af1bda11a1f2ce054e5509820ea81d43de7c9", "sampled_records": {"denominator": 36, "executions": 36, "mean_progress": 0.4166666666666667, "mean_progress_exact": "5/12", "progress_missing_n": 0, "progress_present_n": 36, "success_n": 15, "task_outcomes": {"failure": 21, "success": 15}}, "history_records": {"coverage": "recent three waves, deduplicated by execution_id", "denominator": 144, "executions": 144, "mean_progress": 0.2638888888888889, "mean_progress_exact": "19/72", "progress_missing_n": 0, "progress_present_n": 144, "success_n": 38, "task_outcomes": {"failure": 106, "success": 38}}, "official_cohorts": [{"programs": [{"denominator": 12, "executions": 12, "fresh_execution_n": 0, "mean_progress": 0.08333333333333333, "mean_progress_exact": "1/12", "program_id": "6fe45b374bfecf4d26cab89011f4cdc2181c88f295cfea9d15ae34c1fdfe2318", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 12, "success_n": 1, "task_outcomes": {"failure": 11, "success": 1}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.16666666666666666, "mean_progress_exact": "1/6", "program_id": "7d800f6405269bc0fb3b1b7a1fabaf66745615a8ab4cab919b386da491fe335a", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 2, "task_outcomes": {"failure": 10, "success": 2}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.3333333333333333, "mean_progress_exact": "1/3", "program_id": "a1c99cd02b5eecc03b4d60ec25adaef0bcbc41fa7fe7ab3d79662c4274e0dc8f", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 4, "task_outcomes": {"failure": 8, "success": 4}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.25, "mean_progress_exact": "1/4", "program_id": "fde047c72800a10047ba4375017a6df92eb9cafc8f9d3192b216269957e02e09", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 3, "task_outcomes": {"failure": 9, "success": 3}}], "wave_id": "ed1f28513c53748e273943a8b8cd3ebe635284e4fab69f4a1bca768c09634fc4"}, {"programs": [{"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.25, "mean_progress_exact": "1/4", "program_id": "1d637316f328081264ae2672bd695bbddd419c223bd974967c21980dc7bfffdf", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 3, "task_outcomes": {"failure": 9, "success": 3}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.25, "mean_progress_exact": "1/4", "program_id": "6d8cd1692df526c4ae2321ae5029948077d5882f994caa70284a81f7d2b0e712", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 3, "task_outcomes": {"failure": 9, "success": 3}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.3333333333333333, "mean_progress_exact": "1/3", "program_id": "87096c9436ca458969866031d0f0c5477fc225042ffaf0d73b9ec6213086802e", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 4, "task_outcomes": {"failure": 8, "success": 4}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.25, "mean_progress_exact": "1/4", "program_id": "95205e303af38ad2336f5541f657114eda129976fc3f4d87cf9c2f8f56909aba", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 3, "task_outcomes": {"failure": 9, "success": 3}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 0, "mean_progress": 0.3333333333333333, "mean_progress_exact": "1/3", "program_id": "a1c99cd02b5eecc03b4d60ec25adaef0bcbc41fa7fe7ab3d79662c4274e0dc8f", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 12, "success_n": 4, "task_outcomes": {"failure": 8, "success": 4}}], "wave_id": "81b49334a968757ce90a6d5db0c6163e82cfef0c1c759741d4672dd06563d324"}, {"programs": [{"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.4166666666666667, "mean_progress_exact": "5/12", "program_id": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 5, "task_outcomes": {"failure": 7, "success": 5}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.25, "mean_progress_exact": "1/4", "program_id": "76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 3, "task_outcomes": {"failure": 9, "success": 3}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 0, "mean_progress": 0.3333333333333333, "mean_progress_exact": "1/3", "program_id": "87096c9436ca458969866031d0f0c5477fc225042ffaf0d73b9ec6213086802e", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 12, "success_n": 4, "task_outcomes": {"failure": 8, "success": 4}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.25, "mean_progress_exact": "1/4", "program_id": "f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 3, "task_outcomes": {"failure": 9, "success": 3}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.3333333333333333, "mean_progress_exact": "1/3", "program_id": "fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 4, "task_outcomes": {"failure": 8, "success": 4}}], "wave_id": "5f958e2b6f79130083ab5f58fb37716aad00ea5c9d6a5a4a2f86e597b1a4bf3b"}], "sampled_program_statistics": [{"coverage": "selected sample only", "executions": 10, "generated_tool_calls": 36, "record_ids": ["global:T02", "global:T03", "global:T12", "global:T15", "global:T20", "global:T23", "global:T26", "global:T27", "global:T29", "global:T34"], "source_program_hash": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "tools": [{"calls": 36, "execution_effect": {"joint_outcomes": {}, "known_coverage": null, "outcomes": {}, "requested": false, "status": "not_requested"}, "executions_with_calls": 10, "output_quality": {"joint_outcomes": {}, "known_coverage": 1.0, "outcomes": {"pass": 36}, "requested": true, "status": "observed"}, "query": {"records": ["global:T02:F01", "global:T02:F02", "global:T02:F03", "global:T03:F01", "global:T03:F02", "global:T03:F03", "global:T03:F04", "global:T12:F01", "global:T15:F01", "global:T15:F02", "global:T15:F03", "global:T15:F04", "global:T20:F01", "global:T20:F02", "global:T20:F03", "global:T20:F04", "global:T20:F05", "global:T23:F01", "global:T23:F02", "global:T23:F03", "global:T23:F04", "global:T26:F01", "global:T26:F02", "global:T27:F01", "global:T27:F02", "global:T27:F03", "global:T27:F04", "global:T27:F05", "global:T27:F06", "global:T27:F07", "global:T29:F01", "global:T29:F02", "global:T29:F03", "global:T29:F04", "global:T34:F01", "global:T34:F02"]}, "runtime": {"attempted": 36, "statuses": {"returned": 36}}, "tool_version": "0b4b6e380a811e75f6fe1895e0d7e7574af882829d330baab9d73816651404db"}], "view_program_ids": ["193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513"]}, {"coverage": "selected sample only", "executions": 8, "generated_tool_calls": 33, "record_ids": ["global:T05", "global:T08", "global:T10", "global:T13", "global:T18", "global:T21", "global:T31", "global:T33"], "source_program_hash": "76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca", "tools": [{"calls": 33, "execution_effect": {"joint_outcomes": {}, "known_coverage": null, "outcomes": {}, "requested": false, "status": "not_requested"}, "executions_with_calls": 8, "output_quality": {"joint_outcomes": {}, "known_coverage": 1.0, "outcomes": {"pass": 33}, "requested": true, "status": "observed"}, "query": {"records": ["global:T05:F01", "global:T05:F02", "global:T05:F03", "global:T05:F04", "global:T08:F01", "global:T08:F02", "global:T10:F01", "global:T10:F02", "global:T10:F03", "global:T10:F04", "global:T10:F05", "global:T13:F01", "global:T13:F02", "global:T13:F03", "global:T13:F04", "global:T13:F05", "global:T13:F06", "global:T13:F07", "global:T18:F01", "global:T18:F02", "global:T18:F03", "global:T18:F04", "global:T18:F05", "global:T21:F01", "global:T21:F02", "global:T21:F03", "global:T21:F04", "global:T31:F01", "global:T31:F02", "global:T31:F03", "global:T31:F04", "global:T33:F01", "global:T33:F02"]}, "runtime": {"attempted": 33, "statuses": {"returned": 33}}, "tool_version": "0b4b6e380a811e75f6fe1895e0d7e7574af882829d330baab9d73816651404db"}], "view_program_ids": ["76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca"]}, {"coverage": "selected sample only", "executions": 9, "generated_tool_calls": 0, "record_ids": ["global:T06", "global:T07", "global:T09", "global:T16", "global:T19", "global:T24", "global:T28", "global:T35", "global:T36"], "source_program_hash": "f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674", "tools": [], "view_program_ids": ["f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674"]}, {"coverage": "selected sample only", "executions": 9, "generated_tool_calls": 0, "record_ids": ["global:T01", "global:T04", "global:T11", "global:T14", "global:T17", "global:T22", "global:T25", "global:T30", "global:T32"], "source_program_hash": "fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d", "tools": [], "view_program_ids": ["fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d"]}], "coverage": "Selected traces only; absence from this sample does not establish absence of calls.", "structure": "L1 batch facts; L2 traces/fragments/statistics; L3 explicit registered assets.", "statistics_query": {"records": ["global:statistics"]}}

## incumbent_sample_coverage

{"source_program_hash": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "status": "sampled"}

## analysis_summary

{"integration_note": "outer_05: zero problems. The outer_04 A4 repair is present in the incumbent, the next measured bottleneck is the seat, and no independent offline evaluation for it exists in the authorized evidence.\n\n1) Previous recommendation vs fresh result. outer_04 recommended repairing the Cartesian arm path: send only the frozen target_pose pair to move_hand, judge each attempt from its own measured TCP displacement, count pull progress only on measured motion. The incumbent 193e933f implements that (cart_move; the (2,4) np.vstack packing is gone). Measured in its 10 sampled records this wave: 19 move_hand calls, 13 returned False, 2 True, 4 raised only after termination ('Robot motion is disabled after termination'), no shape/ValueError. The previously recorded 78/78 reshape defect is repaired, though the servo still usually reports non-convergence, so arm steps stay joint-leg-driven with measured-residual bookkeeping. Program result 5/12 (round best) vs 87096c94 4/12 for the same family carrying only the seat-gate repair; correlation, not causation.\n\n2) New earliest repeated condition, measured on the same records: the seat. Every success reached at least one bilateral_contact seat (T03 0.0051/0.0065 rad; T15 0.0053/0.0065; T23 0.0055/0.0058; T27 0.0056/0.0067; T29 0.0053/0.0058). No failure did: T02 three closes all single_pad_contact with both pads wide open (0.016/0.036, 0.008/0.017, 0.015/0.024 rad), so the close never reduced the aperture; T26 and T34 only closed_empty closes (<=0.0006 rad); T20 three bilateral closes then two closed_empty (0/0) closes; T12 one single_pad close (0.012/0.001), after which handle and panel detections returned five Nones and no pull happened. One empty close is recoverable (T23 began with closed_empty), so the discriminator is whether a bilateral seat is ever reached. These are tool labels plus whole-task outcomes; they do not prove the tool caused any failure.\n\n3) Why nothing is frozen. (a) Seat/band geometry from the public segmentation: the cloud is decodable in the public context projection (a recorded get_object_pose('door handle') carries shape (104,3)), but no independent band reference exists - scene_entity_binding/names/validation are null and no entity or joint reference is bound. On a clean cloud the correct answer is the cloud's own centroid/PCA (trivial exact computation); on a contaminated cloud (the same records hold 6900-point 'brown bedside table' and 5794-point 'cabinet door' segments) the 'correct' band would be my own estimate, so the critic would grade the candidate against itself. (b) Post-seat retention decision: contradicted by the data - the frozen verdict degrades to single_pad_contact at the step that produced the opening in 4 of 5 successes (T03 0.0021/0.0137 asym 0.0116; T15 0.0035/0.0145; T23 0.0047/0.0114; T27 0.0303/0.0440) and the same label appears at the first close in failures T02 and T12, so any label from published signals is also the input. (c) Predicting the later measured close outcome would be legitimate independent truth but is undeliverable: a case carries one anchor plus the nearest strictly earlier capture per binding, so a later capture cannot accompany the inputs. (d) Arm/contact planning: no planner or simulated robot exists in the authorized package. (e) Hinge-arc prediction needs three or more successive measured band points; the binding protocol supplies at most one capture per operation. These are specified-evidence blocks; they do not establish pool sufficiency.\n\n4) Pool tool 0b4b6e38: output_quality 88/88 current wave, 370/370 history, execution_effect never requested; its verdict gates the seat branch, but local quality is not task benefit.\n\n5) A4 next: treat closed_empty and wide single_pad closes (both pads above the frozen closed band, as in T02) as failed instead of re-seating at the same offset; log the measured TCP-to-band depth and lateral residual at every close from the public cloud plus TCP pose and correct the seat from it.", "kind": "agent_judgment", "manifest_identity": "e34243d5552b00ab46f0e91d8a5e17f45c8bcf6abf9de659901e5b73106ddf9d", "problem_count": 0, "problem_ids": [], "source_file": "outputs/submission/problems.json", "source_stage": "outer_05/analysis"}

## candidate_associations

[]

## pool_notes

{"0b4b6e380a811e75f6fe1895e0d7e7574af882829d330baab9d73816651404db": "Version 0b4b6e380a811e75f6fe1895e0d7e7574af882829d330baab9d73816651404db (alias pool_tool_01; candidate_03; Q=manipulation; frozen problem p01, epoch b889f401...c9b049; pure offline Lift2 left-gripper pinch classifier, stdlib only, no robot/camera/frame dependency). MAINTAINED ACTIVE this round: no add/replace because candidate_associations is empty and inputs/details/candidates.json is {}, so no immutable candidate is offered (add/replace.new may only select this round's offered candidates); no removal because no established contradiction, defect or supersession exists, and removed active versions would remain resolvable for existing frozen programs. Host official counts (scope: real development executions, deduplicated by execution_id; exact Host statistics, not prose estimates): output_quality requested=true, observed, current wave pass 88/88, criterion_observed 88, known_coverage 1.0; deduplicated history pass 370/370, known_coverage 1.0. execution_effect requested=false, not_requested in both current wave and history, known_coverage null: no valid execution-effect judgment exists, so robot-level effect is unmeasured, not failed. task_outcomes task_12: current wave success 8 / failure 16 (24); deduplicated history success 19 / failure 77 (96). Sampled current-wave tool usage in this packet (coverage: selected traces only; absence from the sample does not establish absence): round-best 193e933f (5/12 whole-task successes, mean progress 5/12, 12 fresh executions) 36 calls in 10 sampled records, 36/36 local output_quality pass; 76206bce (3/12, 12 fresh) 33 calls in 8 sampled records, 33/33 pass; f31f2e69 (3/12) and fc530f0f (4/12) generated 0 calls in their 9 sampled records each; the remaining 19 of the 88 official current-wave calls are outside the sampled traces and are not attributed. Round context (program_selection): round_best 193e933f 5/12 versus best_before 87096c94 4/12; 87096c94 is listed with 12 reused executions (fresh 0, inherited alias pinned to this version) in its wave. All five current-wave programs: 193e933f 5/12, 87096c94 4/12, fc530f0f 4/12, 76206bce 3/12, f31f2e69 3/12. These are whole-task outcomes of programs that may call the tool; they do not establish that the tool caused any success or failure, and unmatched programs show no causation. PRESERVED CONTRADICTION (same scope, unresolved): local output_quality 370/370 pass (exact class + exact radian fields + label consistent with numbers) versus 19 whole-task successes in the 96 deduplicated executions where the tool was called. Local quality, call count and local READY are not task benefit. Observed consumer-side integration facts (policy behaviour, not tool defects, not an execution-effect verdict; first recorded in earlier sampled fragments, restated here, not re-measured this round): the consumer's inline aperture rule 'both fingers below 0.0060 rad = closed on nothing' rejects a clean symmetric seat (lo 0.00580 / hi 0.00596 rad, asym 0.00016) that the published four-way verdict labels bilateral_contact; accepted seats in the four successes span hi 0.00625-0.00755 rad, so the inline 0.0060 boundary sits inside the observed seated band while the frozen closed_empty band (hi<=0.0015) already separates measured empty closes (hi 0.0-0.00021). The outer_03 recommended consumer repair (gate on the published four-way verdict, retreat on measured stand-off, log a verdict per close) is present in 87096c94, and empty closes are released and re-seated instead of pulled; the 1/12 -> 4/12 change of that family correlates with the repair but does not prove causation. NEW measured condition this round (source: outer_04 analysis_summary over sampled fragments of all four sampled programs; consumer policy, outside the pool tool): move_hand called with the frozen target_pose=(position, quaternion) pair returned False in 75 of 79 calls (4 True; 10 further calls raise only after termination), and the policy's own fallback packing np.vstack([...,0.0], q) with shape (2,4) raises ValueError('cannot reshape array of size 4 into shape (3,)') in 78 of 78 calls, including mid-task in executions that later succeeded; the intended measured-residual Cartesian servo therefore contributes nothing and per-step arm motion falls back to move_to_joint_positions(max_steps=30). This is a local consumer integration/control defect with sufficient existing capability, attributed to A4 repair, not to this pool tool; it leaves the pull-loop progress bookkeeping on a truncated executor and neither tests nor contradicts the pinch verdict. Unmeasured capabilities: any robot-level execution effect (not_requested); the benefit of post-verdict pull/re-seat/retreat/abandon decisions; whether re-seating improves grip; whether these verdicts coincide with a successful door opening; any causal contribution to whole-task success. Limits unchanged: a bilateral_contact verdict only means both pads stopped within 0.006 rad of each other between limits, not handle identity, grip force or that pulling will open the door; an earlier sampled execution pulled from [0.00532, 0.00629] rad and still failed; thresholds are exact IEEE-double comparisons with no epsilon/hysteresis; the internal lo=hi-asym audit is a self-consistency check, not an independent measurement; rejection is null and invalid input raises ValueError. Formal feedback is absent for this problem (feedback section null, no_formal_results, U_ref absent), so no ranking, improvement or baseline claim is asserted."}

## program_results

{"87096c9436ca458969866031d0f0c5477fc225042ffaf0d73b9ec6213086802e": {"executions": 12, "outcomes": {"failure": 8, "success": 4}}, "f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674": {"executions": 12, "outcomes": {"failure": 9, "success": 3}}, "76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca": {"executions": 12, "outcomes": {"failure": 9, "success": 3}}, "fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d": {"executions": 12, "outcomes": {"success": 4, "failure": 8}}, "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513": {"executions": 12, "outcomes": {"failure": 7, "success": 5}}}

## problem_summaries

[]

## candidate_contracts

[]

## coordinate_definitions

{"lift2_tcp": {"axes": {"+X": "approach", "+Y": "gripper opening/closing", "+Z": "binormal"}, "links": {"0": "left_gripper_center", "1": "right_gripper_center"}, "origin": "gripper_center", "pregrasp": {"orientation": "same as grasp", "position": "p_pregrasp = p_grasp - distance_m * R[:, 0]"}, "robot": "ARX Lift2", "rotation": "R maps TCP-local vectors to the reference frame declared by the interface.", "scope": "Lift2 physical TCP only; not raw grasp-model, camera or robot-base axes."}}

## tools

[{"alias": "trial_w01_p01", "version": "0b4b6e380a811e75f6fe1895e0d7e7574af882829d330baab9d73816651404db", "signature": "run(inputs)", "purpose": "candidate_03", "locked": false, "side_effect": null, "interface": {"Q": ["manipulation"], "input_description": "One field: finger_positions, exactly two finite numbers in radians, the left-gripper (arm 0) finger joint displacements from entries 16 and 17 of lift2.get_current_joint_positions(). Units are radians of finger-joint displacement, not metres of jaw gap and not a TCP pose; 0.0 is the closed finger limit and the observed open limit is 0.044. The caller reads the joints once right after close_gripper and passes both entries unchanged, in the same order as returned (the decision itself is order-independent). No room, object, camera or task metadata is needed. If the joint read is missing or not a finite pair, the caller must not invent values: it treats the pinch as unevaluated and re-observes.", "local_goals": [{"Q": "manipulation", "checker_id": "pinch_state_usable", "checkpoint": "subject_output_available", "goal_id": "pinch_state_usable", "goal_kind": "output_quality", "kind": "output_quality", "name": "pinch_state_usable", "reference_ids": [], "subject_role": "output", "target_binding": "context.target_entity"}], "objective": "Decide from the two public left-gripper finger-joint displacements measured right after a close command whether the pinch is a real bilateral contact on the handle, a single-pad/off-centre contact, an open hand, or a hand closed on nothing, so the manipulation policy can pull, re-seat, or abandon the grasp instead of pulling with a non-bilateral pinch.", "output_description": "state is one of four classes computed exactly from lo=min(finger_positions), hi=max(finger_positions), asym=hi-lo, all in radians, in this order: (1) lo >= 0.040 -> 'open' (neither pad closed off its open limit; no grasp was formed); (2) hi <= 0.0015 -> 'closed_empty' (both pads at their closed limit; the hand closed on nothing); (3) lo > 0.0015 and hi < 0.040 and asym <= 0.006 -> 'bilateral_contact' (both pads stopped within a narrow band, i.e. a thin part between them); (4) otherwise -> 'single_pad_contact' (one pad met something while the other stayed open or closed further: off-centre, edge-only contact, or slip). max_pad_displacement_rad is hi and pad_asymmetry_rad is asym, reported unrounded; they must agree with the reported state under the same rule. A bilateral_contact verdict states only that both pads stopped within 0.006 rad of each other between the open and closed limits; it does not prove object identity, grip force, that the part is the door handle, or that pulling will open the door.", "output_handling": {"normal": "The consumer starts the pull phase only for state='bilateral_contact'; for 'single_pad_contact' it opens the gripper and re-seats the grasp on the measured handle offset before closing again; for 'open' it re-approaches instead of pulling; for 'closed_empty' it abandons the current grasp attempt and re-plans the approach. It logs max_pad_displacement_rad and pad_asymmetry_rad as the measured evidence behind the verdict and never treats close_gripper or check_object_in_hand results as proof of a pinch.", "rejection": null}, "primary_Q": "manipulation", "primary_goal_ids": ["pinch_state_usable"]}, "dependencies": [], "contract_query": {"tools": ["trial_w01_p01"]}}, {"alias": "check_object_in_hand", "version": "lift2.check_object_in_hand@1", "signature": "(arm: 'int' = 0) -> 'bool'", "purpose": "Return whether the selected gripper is commanded closed and has runtime retention bookkeeping or currently detected contact with a task object on at least one finger. The formal grasp_object path creates no retention attachment. True does not verify semantic identity, bilateral contact, stable holding or successful lifting; False means the reported condition is absent, not proof of an empty hand.", "locked": true, "side_effect": "read", "interface": {"returns": "bool: requires a closed gripper command and either runtime retention bookkeeping or currently detected contact between at least one finger and a task object. The formal grasp_object path creates no retention attachment. True does not verify stable holding, bilateral contact, semantic identity or object elevation; False is absence of the reported condition, not proof of an empty hand."}, "dependencies": ["contact_state"], "contract_query": {"tools": ["check_object_in_hand"]}}, {"alias": "close_gripper", "version": "lift2.close_gripper@1", "signature": "(arm: 'int' = 0) -> 'bool'", "purpose": "Command the selected gripper closed. Return True when current contact with a task object is detected or both fingers reach the empty closed position. This does not prove bilateral contact, stable holding or target identity. False means neither condition was observed; the close command remains active. Verify grasp retention during subsequent motion using public feedback.", "locked": true, "side_effect": "robot_motion", "interface": {"arm_default": 0, "maximum_steps": 32, "returns": "bool; true when current contact with a task object is detected or both fingers reach the empty closed position; does not prove bilateral contact, stable holding or target identity. False means neither condition was observed; the close command remains active"}, "dependencies": ["gripper"], "contract_query": {"tools": ["close_gripper"]}}, {"alias": "find_object_base_rotate", "version": "lift2.find_object_base_rotate@1", "signature": "(object_name: 'str') -> 'bool'", "purpose": "Search up to five base headings for a SAM3 text-prompt detection with score >0.1, stopping at the first reported detection. May reuse a positive or negative cached result within 0.03 m/5 degrees of the cached base pose without scanning. True is a model detection, not verified identity; False does not prove the object is absent.", "locked": true, "side_effect": "robot_motion", "interface": {"cache": "reuse positive or negative result while base translation is within 0.03 m and yaw within 5 degrees", "heading_offsets_degrees": [0, 72, 144, -144, -72], "returns": "bool for a SAM3 detection above the threshold, possibly cached; not verified semantic identity. False does not prove absence outside the scanned views or after scene changes.", "rotation_angular_speed_radians_per_second": 1.2, "sam_score_threshold": "strictly greater than 0.1", "scan_count": 5, "tracking_max_steps": "angular path length plus 12 settling steps, minimum 20"}, "dependencies": ["base_motion", "camera", "perception"], "contract_query": {"tools": ["find_object_base_rotate"]}}, {"alias": "get_current_eef_pose", "version": "lift2.get_current_eef_pose@1", "signature": "(arm: 'int' = 0) -> 'tuple[np.ndarray, np.ndarray]'", "purpose": "Return selected TCP world XYZ and XYZW quaternion.", "locked": true, "side_effect": "read", "interface": {"coordinate_ref": "lift2_tcp", "frame": "world", "quaternion": "xyzw", "reference_point": "gripper_center", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["tcp_state"], "contract_query": {"tools": ["get_current_eef_pose"]}}, {"alias": "get_current_joint_positions", "version": "lift2.get_current_joint_positions@1", "signature": "() -> 'np.ndarray'", "purpose": "Return the complete fixed-order 20D Lift2 joint state.", "locked": true, "side_effect": "read", "interface": {"index_ranges": "Zero-based Python slices: wheels [0:3], lift index 3, left arm (arm=0) [4:10], right arm (arm=1) [10:16], left fingers [16:18], right fingers [18:20]. Each arm occupies one contiguous six-joint block.", "joint_order": ["joint1", "joint2", "joint3", "joint4", "left_joint11", "left_joint12", "left_joint13", "left_joint14", "left_joint15", "left_joint16", "right_joint21", "right_joint22", "right_joint23", "right_joint24", "right_joint25", "right_joint26", "left_joint17", "left_joint18", "right_joint27", "right_joint28"], "returns": "complete 20D Lift2 articulation state in the joint_order below; solve_ik returns targets in this same order", "units": "joint4 (index 3) is a prismatic displacement in metres; all other entries are joint angles in radians. The first three entries are wheel-joint angles; use get_robot_position for the world base pose."}, "dependencies": ["joint_state"], "contract_query": {"tools": ["get_current_joint_positions"]}}, {"alias": "get_env_observation", "version": "lift2.get_env_observation@1", "signature": "() -> 'tuple[np.ndarray, np.ndarray]'", "purpose": "Return native 160x120 ego RGB and metric depth images in metres.", "locked": true, "side_effect": "read", "interface": {"returns": "ego uint8 RGB (120,160,3) and float32 metric depth (120,160); positive infinity is clipped to maximum finite depth"}, "dependencies": ["camera"], "contract_query": {"tools": ["get_env_observation"]}}, {"alias": "get_navigation_pose", "version": "lift2.get_navigation_pose@1", "signature": "(P_table: 'np.ndarray', P_object: 'np.ndarray') -> 'tuple[float, float, float]'", "purpose": "Inputs P_table and P_object must be segmented world-frame point clouds shaped (N, 3), obtained from get_object_pose(...)[3]; never pass the OBB center at [0]. Returns world-frame (x, y, yaw). It combines those point clouds and the Lift2 body model with the runtime occupancy-grid route planner: median object center and a 0.02 m docking search. It first tries the nearest convex-hull edge; for concave/partial supports it falls back to a bounded target-radial search over robot-facing, side, opposite, and diagonal approaches. Every returned pose is checked by navigate_to_pose's planar occupancy-grid planner within the 0.80 m search bounds. Arms and grippers are excluded; current free manipulation props are excluded from both environment occupancy and robot footprint, regardless of grasp state. Furniture, appliances, walls and articulated doors/drawers remain obstacles. Raises ValueError when neither search finds a footprint-free reachable pose within its 0.80 m search bounds. A returned pose does not verify arm reachability, manipulation success or full 3D clearance.", "locked": true, "side_effect": "read", "interface": {"behavior": "Use supplied public P_table/P_object clouds and chassis/torso footprint to propose docks on a0.02m support grid within0.80m. Full-map validation and paired execution use the same robot-only body scope. Free props are never added as obstacles or payload footprint. No arm reachability or full3D clearance guarantee.", "failure": "ValueError when neither the support-edge search nor the target-radial search finds a footprint-free reachable pose within its 0.80 m search bounds", "input_geometry": "Both arguments are segmented world-frame point clouds, each shaped (N,3), in metres.", "returns": "world x, y, yaw tuple"}, "dependencies": [], "contract_query": {"tools": ["get_navigation_pose"]}}, {"alias": "get_object_pose", "version": "lift2.get_object_pose@1", "signature": "(object_name: 'str', return_bbox_extent: 'bool' = False, min_score: 'float | None' = None, mask: 'np.ndarray | None' = None) -> 'tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray, Any] | tuple[None, None, None, None, None]'", "purpose": "Estimate visible segmented geometry from the current RGB-D view using SAM3 or the supplied mask. Returns (position, quaternion_wxyz, extent, points, obb): position is the world OBB center (3,), quaternion is WXYZ (4,), extent is (3,) only when return_bbox_extent=True, and points is the segmented world point cloud (N, 3). This partial-view OBB is not the physical object origin, center of mass or ground-truth orientation. A low-score detection returns five None values; no detections raises ValueError. Service/geometry errors propagate. For surfaces whose region you have checked in public images, min_score may be set within [0.05, 0.50]. To lift your own selected segmentation, call get_object_pose('label', mask=selected_mask). The binary mask must match the current RGB-D view; do not move between observing, segmenting and projecting. This uses public depth only, with no object truth query. Omit min_score when supplying mask.", "locked": true, "side_effect": "read", "interface": {"failure": "ValueError when there are no SAM3 detections, min_score is outside [0.05, 0.50], mask is not binary/current-sized, or mask and min_score are both supplied; RuntimeError for insufficient valid depth/inlier 3D points. Other service/geometry errors propagate. Only a below-threshold text detection returns five None values.", "frame": "world", "geometry_scope": "OBB and points describe the observed segmented surface after depth filtering, not physical object origin, center of mass, full extent or ground-truth orientation. A mask or model score does not verify semantic identity; the caller must ensure same-frame RGB/depth/mask alignment.", "low_score": "five None values", "mask": "Optional current-head-RGB-D boolean/binary mask, same image dimensions, projected with the normal depth/intrinsics/camera pose path. No text resegmentation or object truth. Caller must preserve frame alignment; omit min_score with mask.", "quaternion": "wxyz", "reference_point": "observed segmented surface OBB center", "return_geometry": "World position (3,), WXYZ quaternion (4,), optional extent (3,), world points (N,3), OBB. Lengths in metres.", "returns": "position, quaternion, optional OBB extent, filtered points, OBB", "units": "metres"}, "dependencies": ["camera", "perception"], "contract_query": {"tools": ["get_object_pose"]}}, {"alias": "get_robot_position", "version": "lift2.get_robot_position@1", "signature": "() -> 'tuple[np.ndarray, np.ndarray, np.ndarray]'", "purpose": "Return base world XYZ, its XYZW quaternion, and yaw in radians. The quaternion maps base-local vectors into world coordinates. Yaw is the base +X heading about world +Z; for a level base, base +X points along (cos(yaw), sin(yaw), 0) in world coordinates.", "locked": true, "side_effect": "read", "interface": {"frame": "world", "quaternion": "xyzw", "reference_point": "robot base; quaternion maps base-local vectors to world", "returns": "world position, base-local-to-world quaternion, yaw in radians; yaw is the base +X heading measured from world +X about world +Z; for a level base, base +X points along (cos(yaw), sin(yaw), 0) in world coordinates", "units": "metres and radians"}, "dependencies": ["base_state"], "contract_query": {"tools": ["get_robot_position"]}}, {"alias": "get_robot_relative_eef_pose", "version": "lift2.get_robot_relative_eef_pose@1", "signature": "(arm: 'int' = 0) -> 'tuple[np.ndarray, np.ndarray]'", "purpose": "Return selected base-relative TCP XYZ and XYZW quaternion.", "locked": true, "side_effect": "read", "interface": {"coordinate_ref": "lift2_tcp", "frame": "robot base", "quaternion": "xyzw", "reference_point": "gripper_center", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["tcp_state"], "contract_query": {"tools": ["get_robot_relative_eef_pose"]}}, {"alias": "get_room_context", "version": "lift2.get_room_context@1", "signature": "() -> 'dict'", "purpose": "Return the current semantic room (kitchen, living_room, dining_room, or bedroom), all named fixed destinations, and a saved floorplan image made from navigate_to_pose's 2 cm occupancy grid with the robot marked. The grid approximates scene geometry; it is not a live full-3D collision guarantee. This tool only observes. Read current_room, which can be None.", "locked": true, "side_effect": "read", "interface": {"behavior": "Observation only; uses the shared cached static navigation grid, refreshing configured movable-obstacle layers on map requests at new simulation steps. The image is a discretized occupancy representation, not exact physical geometry or a live full-3D scene guarantee.", "map_image_geometry": "The PNG is the occupancy grid flipped vertically and enlarged by an integer nearest-neighbor scale, with colored markers and a legend drawn over cells. With [W,H] = map_size_xy, scale = PNG_width/W = PNG_height/H. For zero-based PNG pixel (u,v), col = floor(u/scale), row = H-1-floor(v/scale). Its cell center in world metres is map_origin_world_xy + map_resolution_m * [col+0.5,row+0.5]. The resolution is metres per GRID CELL, not per enlarged PNG pixel. Use metadata from the same get_room_context result; the colored marker centroids are not calibration points, and annotations can cover occupancy pixels. The published implementation of rendering and grid/world conversion is inputs/public-source/robolab/core/navigation/agent_tool/occupancy_grid.py (OccupancyGrid.render_debug, world_to_grid, grid_to_world).", "result_fields": {"base_pose_world_xyyaw": "[x_m, y_m, yaw_rad]", "current_room": "room name or null", "destinations_world_xyyaw": "nested mapping {room_name: {point_name: [x_m, y_m, yaw_rad]}}. Outer keys are rooms, not individual destinations. Iterate each room's inner mapping for transfer/observation points; use room_name + '.' + point_name with get_room_navigation_route, or pass the inner pose directly to navigate_to_pose. Read actual names and coordinates from this result; do not assume every room has the same points.", "map_cache_hit": "bool", "map_image": "readable PNG file path", "map_origin_world_xy": "[x_m, y_m]", "map_resolution_m": "metres per cell", "map_size_xy": "[width_cells, height_cells]", "rooms": "available room names", "success": "bool"}, "returns": "current room (or null), 2 cm occupancy-map image with robot marker, base pose, and all fixed transfer/observation destinations", "rooms": ["kitchen", "living_room", "dining_room", "bedroom"], "scope": "Observation only: cached furniture/appliance/wall grid with live articulated-fixture overlay. Registered free manipulation props are excluded, held or released. No full3D clearance guarantee."}, "dependencies": ["base_state"], "contract_query": {"tools": ["get_room_context"]}}, {"alias": "get_room_navigation_route", "version": "lift2.get_room_navigation_route@1", "signature": "(destination: 'str') -> 'dict'", "purpose": "Plan a planar footprint/grid-checked route from the current base pose to a named fixed destination such as 'kitchen.transfer' or 'living_room.observation_1'. Returns the world-frame goal, route waypoints, distance, and route map but performs no motion. Pass a successful returned mapping directly to navigate_to_pose to execute it. Planning and execution use the chassis/torso, excluding arm/gripper projections and free manipulation props. Read success explicitly. The route does not prove completed navigation, future contact retention or full 3D clearance.", "locked": true, "side_effect": "read", "interface": {"behavior": "Plan a chassis/torso route over the shared2cm furniture/appliance/wall occupancy and8-bin room yaw lattice with continuous sweep validation. Jointed doors/drawers remain obstacles; free manipulation props are absent from occupancy and footprint. No motion. Matching state permits prepared-route reuse.", "destination": "room.point from get_room_context()['destinations_world_xyyaw']; a bare room name selects its transfer point, not all of that room's observation points", "failure_semantics": "FIXED_ROOM_DESTINATION_IN_COLLISION and NO_COLLISION_FREE_ROOM_ROUTE describe checks in the navigation model. A model route does not prove physical connectivity, full-3D collision freedom or completed navigation. Inspect success before consuming route fields.", "parameters": ["destination"], "result_fields": {"destination": "room.point", "destination_room": "room name", "failure_code": "FIXED_ROOM_DESTINATION_IN_COLLISION or NO_COLLISION_FREE_ROOM_ROUTE on failure", "goal_pose_world_xyyaw": "[x_m, y_m, yaw_rad]", "path_length_m": "float, on success", "route_id": "string, on success", "route_image": "readable PNG path, on success", "source_room": "room name or null", "success": "bool", "waypoints_world_xyyaw": "list of world [x_m,y_m,yaw_rad], on success"}, "returns": "route id, source/destination rooms, fixed world-frame goal, SE(2) waypoints, path length, and route-map image"}, "dependencies": ["base_state"], "contract_query": {"tools": ["get_room_navigation_route"]}}, {"alias": "get_sam3_mask", "version": "lift2.get_sam3_mask@1", "signature": "(object_name: 'str') -> 'np.integer'", "purpose": "Return the pixel count of the highest-score SAM3 mask.", "locked": true, "side_effect": "read", "interface": {"failure": "ValueError when no detection exists", "returns": "highest-score mask pixel count"}, "dependencies": ["camera", "perception"], "contract_query": {"tools": ["get_sam3_mask"]}}, {"alias": "goto_home_joint_position", "version": "lift2.goto_home_joint_position@1", "signature": "(arm: 'int' = 0, max_steps: 'int' = 300, settle_steps: 'int' = 10) -> 'bool'", "purpose": "Return the selected Lift2 arm to its configured initial joint pose. Base joints, shared lift, the other arm, and grippers are preserved.", "locked": true, "side_effect": "robot_motion", "interface": {"behavior": "restore the selected arm while preserving base, shared lift, other arm, and grippers", "returns": "bool indicating selected-arm joint-target completion within tolerance, not continued object holding or task completion"}, "dependencies": ["joint_execution"], "contract_query": {"tools": ["goto_home_joint_position"]}}, {"alias": "grasp_object", "version": "lift2.grasp_object@1", "signature": "(pregrasp_pose: 'tuple[np.ndarray, np.ndarray]', grasp_pose: 'tuple[np.ndarray, np.ndarray]', object_name: 'str', arm: 'int' = 0) -> 'dict[str, Any]'", "purpose": "Execute one explicitly selected pregrasp/grasp pose pair with the selected arm: open the gripper, use CuRobo with joint4 enabled to move to pregrasp, use fixed-lift IK for the short grasp approach, close the gripper, then automatically lift 10 cm along robot-base +Z using joint4 first so the closed arm configuration stays fixed; any distance beyond joint4 travel uses a CuRobo c-space arm plan. Return a result dictionary containing success, phase flags, object_name, failure_phase, and failure_code. success is True when pregrasp, grasp and lift motion criteria are met and the post-lift sample reports finger contact with a task object. This does not verify bilateral contact, the same object before/after lifting, object elevation, semantic identity or continued holding. object_retained aliases that contact sample; gripper_closed reports the close command, not measured finger closure. No synthetic attachment is created. The input object_name is a descriptive label; the returned name can instead be a contacted object's runtime identifier. Inspect phase flags, failure_phase/failure_code and subsequent public observations when deciding how to continue or recover.", "locked": true, "side_effect": "robot_motion", "interface": {"coordinate_ref": "lift2_tcp", "field_scope": {"contact_at_grasp/contact_after_lift": "contact reported at those respective samples, not continuous observations", "gripper_closed": "close command state, not measured finger aperture", "object_retained": "alias of contact_after_lift, not independently measured sustained retention", "retention_established": "false on the formal path; no synthetic attachment is created"}, "frame": "world", "object_name": "Input is a descriptive caller label, not a required private simulator ID. Returned value is the post-lift contacted-object identifier when available, then the close-phase identifier, then the input label; it is not a verified semantic identity.", "quaternion": "xyzw", "reference_point": "gripper_center", "returns": "Structured mapping for ordinary validation, IK, motion, gripper and contact-check failures, containing success, phase flags, sampled contact state, failure_phase, failure_code, error and exception_type. Cancellation, watchdog termination or process failure can interrupt the call instead of returning this mapping.", "stable_fields": ["success", "object_name", "arm", "pregrasp_reached", "grasp_reached", "gripper_closed", "contact_at_grasp", "contact_after_lift", "contact_mode_at_grasp", "contact_mode_after_lift", "object_retained", "postgrasp_lift_reached", "failure_phase", "failure_code", "error", "exception_type"], "success": "Boolean conjunction of pregrasp_reached, grasp_reached, postgrasp_lift_reached and contact_after_lift. Contact is a post-lift sample before final settling, not a continuous retention test. It does not require contact_at_grasp, bilateral contact, same-object identity across phases, measured object elevation or stable holding. The full-close target remains active until opened; the formal path creates no synthetic attachment.", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["lift2_ik", "joint_execution", "curobo_arm_planner", "trajectory_execution", "gripper"], "contract_query": {"tools": ["grasp_object"]}}, {"alias": "lift_arm", "version": "lift2.lift_arm@1", "signature": "(arm: 'int' = 0) -> 'bool'", "purpose": "Attempt a 10 cm TCP lift along robot-base +Z, preserving orientation: use joint4 travel first, then fixed-lift CuRobo arm c-space planning for any remainder. True reports robot-motion completion, not object elevation or stable holding; external scene obstacles are not checked by the arm planner.", "locked": true, "side_effect": "robot_motion", "interface": {"action": "attempt to move the selected TCP 0.10 m along robot-base +Z using joint4 first to preserve the closed arm configuration, then fixed-lift CuRobo c-space only for any remaining distance", "coordinate_ref": "lift2_tcp", "frame": "robot base (translation direction)", "reference_point": "gripper_center", "returns": "bool indicating robot-motion completion, not object elevation or stable holding; the arm planner does not check external scene obstacles", "units": "metres"}, "dependencies": ["base_state", "curobo_arm_planner", "tcp_state", "trajectory_execution"], "contract_query": {"tools": ["lift_arm"]}}, {"alias": "measure_surface_clearance", "version": "lift2.measure_surface_clearance@1", "signature": "(P_surface: 'np.ndarray', surface_kind: 'str' = 'tabletop_edge') -> 'dict'", "purpose": "Observation-only fine-docking primitive. Given a segmented world-frame surface point cloud P_surface shaped (N,3), report the signed clearance from its nearest XY boundary to the Lift2 chassis/torso collision footprint; arms and grippers are excluded. surface_kind is 'tabletop_edge' or 'vertical_front'. The tool does not move any joint and does not call a vision model. This estimate depends on the supplied partial surface and body model; it does not verify full-scene clearance or a safe next movement.", "locked": true, "side_effect": "read", "interface": {"behavior": "fit the nearest XY convex-hull boundary from the caller-supplied segmented world-frame point cloud and subtract the directional Lift2 chassis/torso collision extent; arms and grippers are excluded; perform no motion and invoke no perception service", "parameters": ["P_surface", "surface_kind"], "returns": "structured chassis/torso-to-surface clearance measurement in world coordinates", "scope": "Estimate from the supplied partial point cloud and chassis/torso footprint. Excludes arms, grippers, carried objects and unobserved scene surfaces; it does not certify a safe next motion.", "surface_kind_default": "tabletop_edge"}, "dependencies": ["base_state"], "contract_query": {"tools": ["measure_surface_clearance"]}}, {"alias": "move_hand", "version": "lift2.move_hand@1", "signature": "(target_pose: 'tuple[np.ndarray, np.ndarray]', arm: 'int' = 0, allow_lift: 'bool' = True) -> 'bool'", "purpose": "Collision-aware motion to a world XYZ/XYZW TCP target. By default CuRobo may coordinate joint4 with the selected arm while the base and other arm remain fixed; set allow_lift=False to lock joint4. Collision checks cover robot self-collision and joint limits only; external scene obstacles are ignored. True reports motion completion, not object retention or task success.", "locked": true, "side_effect": "robot_motion", "interface": {"allow_lift_default": true, "behavior": "CuRobo motion toward the requested Cartesian target over the selected arm and optionally joint4, followed by settling; non-commanded arm and mobile base remain fixed. Planning checks robot self-collision and joint limits only; external obstacles are ignored. True reports robot-motion completion, not object retention or task success.", "coordinate_ref": "lift2_tcp", "frame": "world", "quaternion": "xyzw", "reference_point": "gripper_center", "returns": "bool", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["curobo_arm_planner", "trajectory_execution"], "contract_query": {"tools": ["move_hand"]}}, {"alias": "move_lift", "version": "lift2.move_lift@1", "signature": "(target_position: 'float', max_steps: 'int' = 240) -> 'bool'", "purpose": "Move the shared dual-arm platform to an absolute joint4 position within [0.0, 0.46] meters. target_position is not a world Z coordinate or TCP/end-effector height. max_steps is a simulation control-step budget, not seconds. Returns True only when measured joint4 reaches the target within tolerance; otherwise False. Invalid or out-of-range values raise ValueError.", "locked": true, "side_effect": "robot_motion", "interface": {"behavior": "control the real shared joint4 platform within configured limits", "returns": "bool"}, "dependencies": ["lift_platform"], "contract_query": {"tools": ["move_lift"]}}, {"alias": "move_to_joint_positions", "version": "lift2.move_to_joint_positions@1", "signature": "(target_joint_positions: 'np.ndarray', max_steps: 'int' = 20, settle_steps: 'int' = 10) -> 'bool'", "purpose": "Directly execute the lift and arm entries of a complete 20D Lift2 joint target. Wheel changes are rejected and finger entries ignored. True reports joint-target completion within tolerance, not a collision-free path or continued object holding.", "locked": true, "side_effect": "robot_motion", "interface": {"constraints": "wheel-joint changes are rejected; gripper entries are ignored and the active open/close command is preserved; joint4 and both arms can be executed together from a complete solve_ik target", "joint_order": "Complete 20D target in the same order as get_current_joint_positions and solve_ik. Lift is index 3, left arm is [4:10], and right arm is [10:16]; both arm blocks are contiguous.", "max_steps_default": 20, "returns": "bool indicating joint-target completion within tolerance; no external-obstacle path planning or retained-object verification", "settle_steps_default": 10}, "dependencies": ["joint_execution"], "contract_query": {"tools": ["move_to_joint_positions"]}}, {"alias": "navigate_relative", "version": "lift2.navigate_relative@1", "signature": "(forward_m: 'float' = 0.0, lateral_m: 'float' = 0.0, delta_yaw: 'float' = 0.0, *, final_xy_tolerance: 'float' = 0.01, final_yaw_tolerance: 'float' = 0.05235987755982989) -> 'dict'", "purpose": "Attempt one bounded base adjustment in the robot's current local frame: +forward_m is forward, +lateral_m is left, and +delta_yaw turns left. Translation is limited to 1 m and yaw to 45 degrees per call. It uses the same full-scene 2 cm occupancy map and Lift2 footprint as navigate_to_pose, tries no fallback candidates, and reports success only within 0.01 m and 3 degrees by default. Optional final_xy_tolerance (0.002..0.01 m) and final_yaw_tolerance (0.25..3 degrees, in radians) can tighten the goal. Intermediate path is not guaranteed to be a hinge arc. Read the result's success field.", "locked": true, "side_effect": "robot_motion", "interface": {"behavior": "convert one robot-local delta to a world-frame goal, use the same full-scene 0.02 m occupancy map and current Lift2 footprint as navigate_to_pose, try exactly one goal with no fallback candidates, and report success only within 0.01 m and 3 degrees; optional keyword-only tolerances can only tighten endpoint acceptance within the documented bounds, and are passed unchanged to the same collision-checked runtime follower; no intermediate hinge-arc guarantee The shared furniture/appliance/wall map still excludes free manipulation props in every grasp state.", "bounds": {"absolute_delta_yaw_degrees": 45.0, "final_xy_tolerance_m": [0.002, 0.01], "final_yaw_tolerance_radians": [0.004363323129985824, 0.05235987755982989], "translation_m": 1.0}, "defaults": [0.0, 0.0, 0.0, 0.01, 0.05235987755982989], "parameters": ["forward_m", "lateral_m", "delta_yaw", "final_xy_tolerance", "final_yaw_tolerance"], "returns": "structured navigation mapping with final errors and underlying planner diagnostics; inspect the explicit success field"}, "dependencies": ["base_motion", "base_state"], "contract_query": {"tools": ["navigate_relative"]}}, {"alias": "navigate_to_pose", "version": "lift2.navigate_to_pose@1", "signature": "(pose_2d)", "purpose": "Navigate toward a requested world-frame (x, y, yaw) using five candidates: the requested goal followed by poses 10 cm left, right, back, and forward in its local frame. Each candidate route is checked once before execution by sweeping the selected current Lift2 body/full footprint over the furniture/appliance/wall obstacle grid, including articulated doors/drawers. Free manipulation props are excluded from both occupancy and robot footprint in every grasp state. Execution monitors bilateral contact; loss stops motion, refreshes state and returns PAYLOAD_CONTACT_LOST without another candidate. It performs no online collision replanning. Read the explicit success field, not bool(result). success=True only when the requested goal is reached within its tolerances. Grid/footprint checks are not full-3D or future collision guarantees. A reached nearby pose returns success=False and alternative_candidate_reached=True; inspect candidate_number, selected_candidate_pose, requested_goal_reached, movement_performed, and candidate_attempts, then let the calling agent decide what to do next.", "locked": true, "side_effect": "robot_motion", "interface": {"alternative_candidates": "a reached nearby candidate returns success=false, requested_goal_reached=false, and alternative_candidate_reached=true so the calling agent decides whether to continue", "behavior": "Try requested world XY-yaw then0.10m left/right/back/forward, planning and sweeping the selected body/full robot footprint over the shared furniture/appliance/wall grid. Free manipulation props never enter occupancy or robot footprint, held or released. Jointed doors/drawers remain live obstacles. Contact loss stops/brakes and aborts with PAYLOAD_CONTACT_LOST; no fallback after loss. Inspect explicit success.", "failure": "ALL_CANDIDATES_UNREACHABLE when all candidates fail planning; PAYLOAD_CONTACT_LOST explicitly aborts after loss of a previously verified bilateral payload contact, without trying another candidate.", "parameters": ["pose_2d"], "returns": "diagnostic mapping with strict requested-goal success, candidate_number 1-5, candidate_count, selected_candidate_pose, requested_goal_reached, alternative_candidate_reached, movement_performed, zero_motion_fallback, final_pose, and candidate_attempts; each candidate attempt contains its planned/executed/reached status"}, "dependencies": ["base_motion", "base_state"], "contract_query": {"tools": ["navigate_to_pose"]}}, {"alias": "open_gripper", "version": "lift2.open_gripper@1", "signature": "(arm: 'int' = 0) -> 'None'", "purpose": "Command the selected gripper open for a bounded control interval. When its prior command and measured aperture are already fully open, maintain opening and confirm it over three control steps; otherwise use the normal interval of up to 32 steps. Returns None, without confirming measured opening or object release.", "locked": true, "side_effect": "robot_motion", "interface": {"arm_default": 0, "behavior": "Command open for up to 32 simulation control steps. If the previous command was already fully open and both measured fingers meet the existing open threshold, maintain full opening without the half-open transition and finish after three stable confirmation steps. If confirmation fails, retain full opening for the original interval. Other commands retain their original transition and interval. None does not confirm measured opening or object release; use subsequent public feedback.", "maximum_steps": 32, "returns": "None"}, "dependencies": ["gripper"], "contract_query": {"tools": ["open_gripper"]}}, {"alias": "point_prompt_molmo", "version": "lift2.point_prompt_molmo@1", "signature": "(image: 'np.ndarray', text_prompt: 'str') -> 'dict[str, tuple[int | None, int | None]]'", "purpose": "Request Molmo's estimated pixel location for a described object; the optional coordinates do not verify identity or visibility.", "locked": true, "side_effect": "read", "interface": {"returns": "mapping from prompt to optional pixel coordinates", "scope": "Optional model-estimated image coordinates; do not treat these as verified identity, visibility or world geometry."}, "dependencies": ["perception"], "contract_query": {"tools": ["point_prompt_molmo"]}}, {"alias": "sample_grasp_pose", "version": "lift2.sample_grasp_pose@1", "signature": "(object_name: 'str', pregrasp_distance_m: 'float' = 0.06, graspnet_top_k: 'int' = 3, grasp_depth_adjustment_m: 'float' = 0.0) -> 'tuple[list[tuple[np.ndarray, np.ndarray]], list[tuple[np.ndarray, np.ndarray]]] | tuple[None, None]'", "purpose": "Call sample_grasp_pose(object_name, pregrasp_distance_m=0.06, graspnet_top_k=3, grasp_depth_adjustment_m=0.0). It returns (pregrasp_candidates, grasp_candidates), two aligned lists of world-frame Lift2 TCP (position, quaternion_xyzw) pairs. Up to graspnet_top_k direction-filtered, diverse GraspNet proposals come first; hard-rejected proposals are not backfilled. These are followed by a pregrasp-IK-screened subset of fourteen geometric templates when the planner supports screening: robot-relative 44-, 60-, and 72-degree front-down, object-OBB-width-aligned top-down, forward-horizontal, left-side, right-side, and two OBB-long-axis diagonal-down geometric candidates, then front-down, top-down, forward-horizontal, clearance left-side, and clearance right-side variants shifted 15 mm away from the camera to compensate single-view near-surface center bias; corrected side poses also add 20-25 mm of OBB-scaled table clearance. Standoff is bounded to 0.03-0.18 m, GraspNet top_k to 1-5, and the optional signed grasp-depth adjustment to -0.02 through +0.04 m along each candidate's approach axis. Select the same index from both lists before calling grasp_object. The normal CuRobo screen checks left-arm (arm=0) pregrasp IK with a requested 10 cm joint4 reserve. It does not validate the grasp pose, full approach/lift trajectory, external scene obstacles or physical grasp stability. Backends without that screen may return unscreened geometric proposals. Candidates rejected by the available screen are omitted, so indices are local; do not assume fixed negative indices. A low-score detection returns (None, None); no detections raises ValueError.", "locked": true, "side_effect": "read", "interface": {"coordinate_ref": "lift2_tcp", "failure": "ValueError when there are no SAM3 detections or arguments are out of bounds; service/geometry errors propagate. A below-threshold detection returns (None, None). No feasible pose candidates returns two empty lists.", "frame": "world", "grasp_depth_adjustment_bounds_m": [-0.02, 0.04], "graspnet_top_k_bounds": [1, 5], "low_score": "(None, None)", "no_graspnet_result": "geometric pose proposals, screened by available pregrasp IK support", "pregrasp_distance_bounds_m": [0.03, 0.18], "quaternion": "xyzw", "reference_point": "gripper_center", "returns": "aligned world-frame Lift2 TCP pregrasp and grasp lists; grasp_depth_adjustment_m applies a bounded signed translation along each candidate's physical approach axis before its pregrasp is computed; up to graspnet_top_k direction-filtered diverse GraspNet poses come first (hard-rejected poses are never backfilled), followed by a pregrasp-IK-screened subset (when supported by the planner) of fourteen geometric templates: robot-relative 44-, 60-, and 72-degree front-down approaches, object-OBB-width-aligned top-down, forward-horizontal, left-side, right-side, two OBB-long-axis diagonal-down approaches with width-aligned closing, visibility-centered front-down, visibility-centered object-OBB-width-aligned top-down, visibility-centered forward-horizontal, visibility-centered clearance left-side, and visibility-centered clearance right-side; known-infeasible templates are omitted, so every candidate index is local to the current observation and fixed negative indices must not be assumed; visibility-centered poses shift 15 mm horizontally away from the camera using only observed geometry, and clearance side poses add 20-25 mm of OBB-scaled table clearance; the caller selects one shared index", "screening_scope": "Normal CuRobo screening checks arm=0 pregrasp IK with joint4 enabled and a requested 0.10 m lift reserve. It does not check the grasp pose, complete approach/lift trajectory, external scene obstacles or stable holding. Backends without check_pose_ik may return unscreened geometric templates; these are proposals, not verified grasps.", "signature": "sample_grasp_pose(object_name, pregrasp_distance_m=0.06, graspnet_top_k=3, grasp_depth_adjustment_m=0.0)", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["camera", "perception"], "contract_query": {"tools": ["sample_grasp_pose"]}}, {"alias": "save_current_observation", "version": "lift2.save_current_observation@1", "signature": "(name: 'str') -> 'None'", "purpose": "Save the active head RGB observation as public evidence. In full mode an external view is also saved for the operator only; it is not a public robot observation. Returns None.", "locked": true, "side_effect": "artifact", "interface": {"artifacts": "<name>_rgb.png is saved in the public output directory; its path is printed and archived in Agent Evidence. The full-mode external view is an operator-only artifact, not a public observation.", "returns": "None"}, "dependencies": ["artifacts"], "contract_query": {"tools": ["save_current_observation"]}}, {"alias": "segment_sam3_point_prompt", "version": "lift2.segment_sam3_point_prompt@1", "signature": "(rgb: 'np.ndarray', point_coords: 'tuple[float, float]') -> 'list[dict[str, Any]]'", "purpose": "Return SAM3 candidate masks from one image point; masks and scores are model estimates, not verified object boundaries.", "locked": true, "side_effect": "read", "interface": {"debug_artifacts": "raw and mask-overlay images in diagnostic/full modes only", "returns": "SAM3 result list", "scope": "Masks and scores are model estimates, not verified object identities or exact physical boundaries."}, "dependencies": ["perception"], "contract_query": {"tools": ["segment_sam3_point_prompt"]}}, {"alias": "segment_sam3_text_prompt", "version": "lift2.segment_sam3_text_prompt@1", "signature": "(rgb: 'np.ndarray', text_prompt: 'str') -> 'list[dict[str, Any]]'", "purpose": "Return SAM3 candidate image masks and model scores for a text prompt; these do not verify object identity.", "locked": true, "side_effect": "read", "interface": {"debug_artifacts": "raw and mask-overlay images in diagnostic/full modes only", "returns": "SAM3 result list", "scope": "Masks and scores are model estimates, not verified object identities or exact physical boundaries."}, "dependencies": ["perception"], "contract_query": {"tools": ["segment_sam3_text_prompt"]}}, {"alias": "solve_ik", "version": "lift2.solve_ik@1", "signature": "(position: 'np.ndarray', quaternion_wxyz: 'np.ndarray', arm: 'int' = 0, offset_translation: 'np.ndarray | tuple[float, float, float]' = (0.0, 0.0, 0.0), include_lift: 'bool' = True) -> 'np.ndarray'", "purpose": "Solve one arm IK with current-state warm start and deterministic multi-start recovery, then return a complete 20D target. This is a read-only IK query: it does not plan a trajectory or move the robot. include_lift=True jointly solves the selected arm and joint4 while keeping the mobile base fixed.", "locked": true, "side_effect": "read", "interface": {"coordinate_ref": "lift2_tcp", "failure": "Solver/validation errors propagate as exceptions; unreachable targets are not represented by a documented None return. Inspect the recorded exception and IK diagnostics.", "frame": "world", "include_lift_default": true, "joint_order": "Same 20D order as get_current_joint_positions: wheels [0:3], lift index 3, left arm [4:10], right arm [10:16], fingers [16:20]. Pass the complete returned target to move_to_joint_positions; the selected arm and lift entries already contain the solution.", "offset_translation": "metres in the requested EEF frame; the world gripper-center goal is position - R(quaternion_wxyz) @ offset_translation, where R rotates from the requested EEF frame to world", "offset_translation_default": [0.0, 0.0, 0.0], "quaternion": "wxyz", "reference_point": "position specifies the requested EEF origin in world coordinates; it coincides with gripper_center only when offset_translation is zero", "returns": "complete joint target while preserving the mobile base, other arm, and grippers; joint4 is included by default and can be locked with include_lift=false", "scope": "A returned target is an IK result, not a planned collision-free trajectory or a grasp certificate.", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["lift2_ik"], "contract_query": {"tools": ["solve_ik"]}}, {"alias": "write_video", "version": "lift2.write_video@1", "signature": "(name: 'str') -> 'None'", "purpose": "Write available previously recorded RGB frames for streams enabled by the evaluation mode; this does not start a new recording. Ego and wrist videos are public; shoulder RGB and external views are operator-only. A saved video does not imply complete episode coverage.", "locked": true, "side_effect": "artifact", "interface": {"coverage": "Writes already recorded frames for available streams; does not start recording or guarantee continuous full-episode coverage.", "returns": "None", "streams": "Available public ego/left_wrist/right_wrist streams are saved in the public output directory with paths printed and archived in Agent Evidence. rgb is the shoulder camera; rgb and external_ego are operator-only streams saved under operator_videos."}, "dependencies": ["artifacts"], "contract_query": {"tools": ["write_video"]}}]

## program_source

{"program_id": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "complete": true, "files": {"program:policy.py": {"file": "inputs/programs/193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513/policy.py", "sha256": "85d04d349e27e361f88b6b10974995d0a573fbb061bc9b121de82145468dd319"}}, "query": {"source": "incumbent"}}

### "program:policy.py"

```python
"""Pull open the door of the brown bedside table (Lift2, single stage).

Plan (all coordinates from public observations only):
  1. localize the support (white table) and the brown cabinet with a prompt
     ladder plus point-count / span / height / base-distance gates;
  2. dock to a planner pose built from the two world clouds (index 3), with a
     support-anchored lane stand-off as the fallback;
  3. from the docked view re-observe, build the door's own front frame
     (outward normal n, lateral axis t, front-face projection), measure the
     thin handle's front face in that SAME frame, and seat a horizontal pinch
     behind the handle's front face at the handle's own height.  The seat is
     closed-loop: the measured Cartesian residual is pushed out once, and the
     pinch is deepened once if the TCP ended up in front of the handle face;
  4. verify the pinch from the FINGER joints (entries 16/17) with the
     generated four-way verdict, and let that verdict - not the
     close_gripper / check_object_in_hand booleans, which are recorded only
     as evidence - decide the branch: bilateral_contact starts the pull;
     single_pad_contact gives the bar back and re-seats on the measured
     offset; open re-approaches the pregrasp; closed_empty abandons the
     grasp instead of pushing the door with a shut hand.  The same two
     joints are re-read after every pull step and the door is banked at the
     opening it reached as soon as the pads stop reporting a bilateral
     contact, so a dropped pinch is never dragged through the panel);
  5. drag the door open along the circle its own handle must follow.  The
     circle's RADIUS is the measured distance from the handle to the door's
     FAR front-face edge (the hinge edge, ~0.34 m on a bedside-table door) and
     its hinge side is the far edge from the handle, corrected once by the
     measured lateral travel of the handle.  Each goal is an ABSOLUTE point on
     that circle one bite further open than the MEASURED opening, so the hand
     keeps being pulled back onto the arc instead of accumulating an off-arc
     drag from wherever the TCP drifted, and the commanded angle can never run
     far ahead of the real door.  (The first version of this policy used the
     handle-to-panel-centre distance, 0.16 m, as the radius; that made every
     commanded angle ~2.3x too steep, the pull turned toward the hinge, and
     the pinch was dragged off the 25 mm handle bar after 15-21 deg.)  Stop
     when the measured opening is large, when the door stops turning under a
     still-moving hand, when the fingers report an empty pinch, or when the
     phase budget is spent; a retained pinch is kept to the end so a released
     door cannot swing shut first.
  6. keep the pinch able to survive the swing: the commanded wrist yaw follows
     the measured opening (the bar rotates inside the fingers otherwise), and
     because the door face swings back toward the robot and reaches the Lift2
     body (0.30 m tucked / 0.41 m with the arm out) at about 20 deg, the base
     is stepped back ALONG THE DOOR'S OWN NORMAL - the direction the handle
     itself travels - whenever the measured door plane gets closer than a
     stand-off floor.  That is where the previous version stopped: it pulled a
     21 deg opening into its own chassis and the bar left the pads.

Round-3 seating notes: the seating move is executed as a JOINT path with a
fixed number of control steps (max_steps), and a seating target that only the
arm's FAR IK branch can reach (~2.3-2.7 rad of shoulder travel) ran out of
steps mid-swing: the TCP then stopped 0.06-0.10 m to one SIDE of the bar and
the jaws closed on air, on every recorded short seat.  The seat is now given
enough control steps and, while the measured residual is still large, re-solved
from the configuration the arm actually reached (each fresh solve_ik only needs
the remainder) BEFORE the first close; the retry after an empty close moves by
the FULL measured offset instead of a 24 mm nudge; and a re-observed handle
that jumps - or cannot be segmented at all - while the door is still shut is
replaced by the twice-confirmed first estimate, because with the arm parked on
the bar the second view returns the forearm/upper panel instead (the old code
then fell through to an edge pinch whose pose was IK-infeasible).

A4 (round-4) control notes.  Two consumer-side conditions were measured on the
last 12-seed sample and are repaired here; the geometry, the docking and the
grasp ladder are unchanged.

(1) The "closed on nothing" floor of the inline three-way finger rule sat at
    0.0060 rad, i.e. INSIDE the band of apertures the accepted seats actually
    measured (the four successes seated at a max pad displacement of
    0.00625-0.00755 rad, while a measured empty close reads 0.0-0.00021 rad).
    A clean, almost perfectly symmetric two-pad pinch at [0.00580, 0.00596] rad
    was therefore released as "empty" without a single pull step.  The floor is
    now 0.0015 rad - the frozen closed band of the four-way pinch verdict and of
    the seat-time aperture veto - so one measurement can no longer be "held" for
    the pull gate and "shut" for the release, and the same line is used at the
    seat and after every pull step.

(2) Every close and every pull step carries its own verdict context in
    RESULT["gates"] / RESULT["grips"] / RESULT["pull_checks"], so the decision
    behind each physical action is attributable to that measurement instead of
    to whichever action happened last.

Round-4b control notes (A4).  The measured bottleneck in the last sample was
the Cartesian arm path itself, so that path is repaired here; the seating
ladder, the docking and the grip thresholds are left alone.

(a) move_hand was also tried with a homogeneous (2, 4) stacking of the two
    parts; the recorded runtime rejected that shape on 78 of 78 calls, so the
    Cartesian servo never contributed.  Only the frozen
    target_pose=(position_xyz, quaternion_xyzw) pair is sent now.
(b) The Cartesian attempt used to be judged with a `before` reading captured
    BEFORE the preceding joint leg, so a truncated joint step could be credited
    to it.  Every attempt now measures its own TCP displacement from the state
    that attempt started in.
(c) A joint leg that stops short is re-solved from the arm the executor
    actually reached before the Cartesian path is tried, and a pull step counts
    as progress only when the MEASURED TCP moved or the MEASURED opening grew -
    never on an executor boolean.
(d) solve_ik branch preference (CFG["ik_pick"]) is enabled: recorded seats took
    the far arm branch, which the fixed step budget could not finish.
(e) The pinch gate is switched to the frozen generated four-way verdict
    (CFG["gate"]="candidate", alias "trial_w01_p01"): the same action chain as
    program_01, but the seat/pull branch is decided by the published verdict on
    the two public finger joints instead of the inline three-way rule, so its
    normal output (pull / re-seat / re-approach / abandon) really drives the
    robot and not just the log.
(f) The same "never seated" / "never turned" recoveries as program_03 are
    enabled here (CFG["fresh_view_reseat"] with a measured back-off before the
    fresh view, and CFG["hinge_retry"] also reachable under the incumbent
    three-way gate), so this program carries both repairs at once: the frozen
    four-way verdict decides the seat/pull branch and the two recovery choices
    are available when that branch reports no usable pinch or no opening.

Quaternion conventions: get_object_pose/solve_ik take WXYZ; TCP getters,
move_hand and sampled poses take XYZW.
"""

import math
import time

import numpy as np

T0 = time.time()
HALT = [False]                 # set once the episode context is expired
BASE = [None, None]            # last measured (world xyz, yaw)
SCENE = {"support": None, "body": None, "door": None, "handle": None}
HANDLE_MEM = [None]            # last accepted handle point (world)
AIM_MEM = [None]               # last accepted aim/pregrasp/band of THIS door
MEM_GUARD = [False]            # armed while the door has never been opened
ORIGIN = {"t": None, "n": None}  # first front frame: keeps the opening
                                 # angle absolute across re-plans

TASK_TEXT = "Pull open the door of the brown bedside table."

# ---- time budget (seconds from policy start) -------------------------------
HARD_END_S = 286.0
DOCK_END_S = 110.0
GRASP_END_S = 150.0
PULL_END_S = 258.0

# ---- prompts ---------------------------------------------------------------
SUPPORT_PROMPTS = ("white table", "tabletop", "table", "white desk", "desk")
BODY_PROMPTS = ("brown bedside table", "bedside table", "nightstand",
                "brown cabinet", "wooden cabinet", "cabinet", "wooden box")
DOOR_PROMPTS = ("cabinet door", "door panel", "brown door",
                "bedside table door", "door")
HANDLE_PROMPTS = ("door handle", "handle", "cabinet handle", "drawer handle",
                  "door knob", "knob")

# ---- perception gates ------------------------------------------------------
MIN_SUPPORT_POINTS = 150
MIN_BODY_POINTS = 60
MIN_DOOR_POINTS = 25
MIN_HANDLE_POINTS = 6
MAX_BODY_SPAN_M = 1.10
MAX_DOOR_SPAN_M = 0.90
MAX_HANDLE_SPAN_M = 0.28
SUPPORT_Z_BAND = (0.15, 1.40)
BODY_Z_BAND = (0.20, 1.75)
MAX_BASE_DIST_M = 6.0
MIN_BASE_DIST_M = 0.18

# ---- manipulation constants ------------------------------------------------
ARM = 0
STEP_RAD = 0.175                # angular bite of one drag segment (~10 deg)
STEP_MIN_M = 0.026              # smallest chord we command
STEP_MAX_M = 0.045              # largest chord a held part can still follow
MAX_VDZ_M = 0.015              # one height correction
SEAT_DEEP_M = 0.018            # pinch centre behind the part's front face
SEAT_SHALLOW_M = 0.011
PREGRASP_M = 0.060
PHI_TARGET_DEG = 85.0
MAX_PULL_STEPS = 10
MAX_ATTEMPTS = 2
RESEAT_END_S = 150.0           # only start a second grasp before this
SEAT_TOL_M = 0.015             # accepted seat residual
SEAT_ACCEPT_M = 0.040          # a seat this short is worth closing anyway
SEAT_BUDGET_S = 62.0           # wall clock for ONE grasp attempt
SEAT_STEPS = 45                # control steps of ONE seating move.  The
                               # executor advances the joint path by ~0.18 rad
                               # per control step, so the 14 used before could
                               # not finish the 2.3-2.7 rad shoulder swing that
                               # every short seat needed; 45 leaves it room.
SEAT_LEGS = 3                  # seat moves allowed before the FIRST close
DEEPEN_M = 0.010               # fallback depth increment between closes
SEAT_TARGET_M = 0.011           # wanted pinch depth behind the handle front
LATERAL_FIX_M = 0.012          # sideways fix when one pad never touched
RETRY_LAT_MAX_M = 0.100        # a short seat lands up to this far beside the bar
RETRY_DEPTH_MAX_M = 0.100      # ... and up to this far in front of it
RETRY_BACK_MAX_M = 0.030       # only a little correction back out of the door
HANDLE_MEM_TOL_M = 0.055       # re-observed handle this far from memory = junk
STEP_CAP_M = 0.050             # largest commanded pull step (grip shock)
BLOCKED_ADV_M = 0.010          # an arm step this small = door resisted
HINGE_FLIP_LAT_M = 0.020       # measured lateral travel that flips the side
GRIP_MIN_RAD = 0.0015          # both fingers below this = closed on nothing;
                               # this is the frozen closed band of the four-way
                               # verdict.  The old 0.0060 sat INSIDE the observed
                               # seated band (accepted seats measured max pad
                               # displacement 0.00625-0.00755 rad; empty closes
                               # read 0.0-0.00021 rad), so a clean symmetric
                               # pinch at [0.00580, 0.00596] rad was released as
                               # "empty" and never pulled.
GRIP_OPEN_RAD = 0.0435         # a finger here never left its open limit
MAX_NUDGES = 1
MAX_RETREATS = 8               # base steps back while the door is held
RETREAT_M = 0.120              # largest base step along the door normal
RETREAT_MIN_M = 0.060
DOOR_CLEAR_KEEP_M = 0.40       # door face -> base centre stand-off floor
DOOR_CLEAR_TARGET_M = 0.48     # stand-off a retreat restores
REACH_MIN_M = 0.26
DEFAULT_RADIUS_M = 0.30         # fallback hinge radius (handle->far edge)
MIN_RADIUS_M = 0.12
MAX_RADIUS_M = 0.48
NUDGE_M = 0.12
LANE_STANDOFF_M = 0.46

# ---- consumer-side repairs -------------------------------------------------
# A retained pinch whose pads stop at different depths is still around the bar:
# the one recorded success pulled through [0.00200, 0.01880] and
# [0.00441, 0.01280] rad, so only an aperture that is OPEN or SHUT is a lost
# grip.  The pull therefore continues while the measured max pad displacement
# stays off its closed limit and the pad asymmetry stays inside this band.
PULL_KEEP_RAD = 0.0040
PULL_KEEP_ASYM = 0.020
# Verdicts whose grip still authorises a base step back along the door normal.
# The incumbent wrote this set with the three-way vocabulary (held/marginal),
# so once the pull ran under a four-way verdict ("bilateral_contact") the
# retreat below could never fire again - on the recorded success every one of
# the three retreats happened under the three-way label.
RETREAT_GRIPS = ("held", "marginal", "bilateral_contact", "single_pad_keep")
# Measured-aperture veto: a "pinch" whose pads never left their closed limit,
# or never left their open limit, is not a pinch whatever a label says.
APERTURE_MIN_RAD = 0.0015
APERTURE_OPEN_RAD = 0.040
# Arm travel (rad, worst joint) above which a solve_ik answer is treated as a
# DIFFERENT arm branch and the near alternatives are probed.
IK_NEAR_RAD = 0.70
IK_PICK_OFFSETS = ((0.0, 0.0, 0.012), (0.012, 0.0, 0.0), (0.0, 0.012, 0.0))

RESULT = {}
# Which close / pull step a pinch verdict belongs to.  Set immediately before
# each pinch_gate() call so every verdict is recorded with its own physical
# context instead of being attributed to whichever action happened last.
GATE_CTX = [None]
# ---------------------------------------------------------------------------
# A4 binding: live public robot API + the generated pinch classifier
#
# The public Lift2 operations arrive through the `public` argument of
# run_task(); they are not module globals.  These thin forwarders bind every
# robot call of this run to that live public object, so the geometry and
# planning code below stays readable while never touching a bare API name.
# ---------------------------------------------------------------------------
PUB = [None]
TOOLS = [None]
BANKED = [{"deg": 0.0, "steps": 0}]

CFG = {
    # "candidate": gate the pull phase on the frozen four-way pinch verdict.
    # "legacy":    keep the incumbent inline three-way finger rule instead.
    "gate": "candidate",
    "alias": "trial_w01_p01",
    # Recover from a non-bilateral pinch by withdrawing the hand, re-observing
    # the handle from a clear view and re-planning the seat (instead of moving
    # by the offsets measured against the cached handle band).
    "fresh_view_reseat": True,
    # When a held pinch is dragged but the door never turns, re-anchor the same
    # arc on the OTHER hinge side once before calling the door immovable.
    "hinge_retry": True,
    # Step the base back along the door's own normal when the measured opening
    # stops advancing under a still-commanded hand, instead of ending the pull.
    "stall_retreat": True,
    # Prefer the solve_ik branch that needs the least arm travel from the
    # configuration the arm actually holds.
    "ik_pick": True,
}

PINCH_STATES = ("bilateral_contact", "single_pad_contact", "open", "closed_empty")


def _pub(name):
    public = PUB[0]
    if public is None:
        raise RuntimeError("public API is not bound for %r" % (name,))
    fn = getattr(public, name, None)
    if fn is None and isinstance(public, dict):
        fn = public.get(name)
    if fn is None:
        raise AttributeError("public API has no operation %r" % (name,))
    return fn


def get_robot_position(*args, **kwargs):
    return _pub("get_robot_position")(*args, **kwargs)


def get_current_joint_positions(*args, **kwargs):
    return _pub("get_current_joint_positions")(*args, **kwargs)


def get_current_eef_pose(*args, **kwargs):
    return _pub("get_current_eef_pose")(*args, **kwargs)


def get_env_observation(*args, **kwargs):
    return _pub("get_env_observation")(*args, **kwargs)


def get_object_pose(*args, **kwargs):
    return _pub("get_object_pose")(*args, **kwargs)


def get_navigation_pose(*args, **kwargs):
    return _pub("get_navigation_pose")(*args, **kwargs)


def navigate_relative(*args, **kwargs):
    return _pub("navigate_relative")(*args, **kwargs)


def navigate_to_pose(*args, **kwargs):
    return _pub("navigate_to_pose")(*args, **kwargs)


def solve_ik(*args, **kwargs):
    return _pub("solve_ik")(*args, **kwargs)


def move_to_joint_positions(*args, **kwargs):
    return _pub("move_to_joint_positions")(*args, **kwargs)


def move_hand(*args, **kwargs):
    return _pub("move_hand")(*args, **kwargs)


def close_gripper(*args, **kwargs):
    return _pub("close_gripper")(*args, **kwargs)


def open_gripper(*args, **kwargs):
    return _pub("open_gripper")(*args, **kwargs)


def check_object_in_hand(*args, **kwargs):
    return _pub("check_object_in_hand")(*args, **kwargs)


def point_prompt_molmo(*args, **kwargs):
    return _pub("point_prompt_molmo")(*args, **kwargs)


def segment_sam3_point_prompt(*args, **kwargs):
    return _pub("segment_sam3_point_prompt")(*args, **kwargs)


def save_current_observation(*args, **kwargs):
    return _pub("save_current_observation")(*args, **kwargs)


def grasp_deadline():
    """Last moment at which this grasp attempt may still close the jaws.

    A run that has banked no opening at all has nothing to lose by spending its
    remaining pull budget on one more freshly observed seat; a run that has
    already turned the door must protect its banked angle instead.
    """
    try:
        banked = float((BANKED[0] or {}).get("deg") or 0.0)
    except Exception:
        banked = 0.0
    return GRASP_END_S if banked >= 5.0 else PULL_END_S - 45.0


# ---------------------------------------------------------------------------
# pinch verdicts
# ---------------------------------------------------------------------------
def _fmt_pair(fingers):
    if fingers is None:
        return "n/a"
    try:
        return "[%.4f, %.4f]" % (float(fingers[0]), float(fingers[1]))
    except Exception:
        return "n/a"


def inline_state(pair):
    """The frozen four-way rule, recomputed locally (fallback only).

    Used only when the generated tool cannot be invoked or returns something
    that does not satisfy its own frozen output schema.  It never replaces a
    verdict the tool actually returned.
    """
    if pair is None:
        return ("unevaluated", None, None)
    lo = float(min(pair))
    hi = float(max(pair))
    asym = hi - lo
    if lo >= 0.040:
        return ("open", hi, asym)
    if hi <= 0.0015:
        return ("closed_empty", hi, asym)
    if lo > 0.0015 and hi < 0.040 and asym <= 0.006:
        return ("bilateral_contact", hi, asym)
    return ("single_pad_contact", hi, asym)


def legacy_state(pair):
    """The incumbent's inline three-way finger rule (baseline gate)."""
    if pair is None:
        return ("unknown", None, None)
    lo = float(min(pair))
    hi = float(max(pair))
    asym = hi - lo
    if hi >= GRIP_OPEN_RAD:
        return ("marginal", hi, asym)
    if hi < GRIP_MIN_RAD:
        return ("empty", hi, asym)
    if lo < 0.003:
        return ("marginal", hi, asym)
    return ("held", hi, asym)


def _candidate_verdict(scope, pair):
    """One call of the frozen pinch tool against the two public joint entries."""
    out = scope.call(CFG["alias"], inputs={"finger_positions": [float(pair[0]),
                                                              float(pair[1])]})
    if not isinstance(out, dict):
        raise ValueError("pinch verdict is not an object")
    state = out["state"]
    if state not in PINCH_STATES:
        raise ValueError("unknown pinch state %r" % (state,))
    hi = float(out["max_pad_displacement_rad"])
    asym = float(out["pad_asymmetry_rad"])
    if not (math.isfinite(hi) and math.isfinite(asym)):
        raise ValueError("non-finite pad measurements")
    return (str(state), hi, asym)


def pinch_gate(fingers, decide):
    """Classify the left pinch and run the caller's branch inside one effect scope.

    `fingers` is the (index 16, index 17) pair from ONE
    get_current_joint_positions() call - right after close_gripper for a grasp
    verdict, or right after a pull step for a retained-pinch check.  The frozen
    generated tool is invoked inside tools.effect(<that joint observation>) and
    `decide(state, max_pad_rad, pad_asym_rad)` - the real consumption decision
    and the robot actions it commands - runs inside the same scope.

    Honest fallbacks: no joint read -> "unevaluated" (never a pinch pass); tool
    error or an output that violates the frozen schema -> the frozen rule
    recomputed locally, flagged as such in RESULT.  The legacy-gate variant has
    no generated tool and always uses the incumbent inline rule.
    """
    pair = None
    if fingers is not None:
        try:
            pair = [float(fingers[0]), float(fingers[1])]
        except Exception:
            pair = None
    if pair is not None and not (math.isfinite(pair[0]) and math.isfinite(pair[1])):
        pair = None
    tools = TOOLS[0]
    if CFG["gate"] != "candidate" or not CFG["alias"] or tools is None or pair is None:
        state = (legacy_state(pair) if CFG["gate"] != "candidate"
                 else inline_state(pair))
        RESULT.setdefault("gates", []).append(
            {"ctx": GATE_CTX[0],
             "source": "inline-only" if pair is not None else "no-joint-read",
             "state": state[0],
             "max_pad_rad": None if state[1] is None else round(state[1], 5),
             "pad_asym_rad": None if state[2] is None else round(state[2], 5)})
        return decide(*state)

    context = None
    try:
        context = tools.latest_observation()
    except Exception as exc:
        log("pinch gate: latest_observation failed (%r)" % (exc,))
        context = None
    scope_cm, scope = None, None
    if context is not None:
        # The verdict is tied to the public observation the two finger joints
        # were read from; without one the scope is not opened and the frozen
        # rule is recomputed locally instead of inventing a context.
        try:
            scope_cm = tools.effect(context)
            scope = scope_cm.__enter__()
        except Exception as exc:
            log("pinch gate: effect scope unavailable (%r)" % (exc,))
            scope_cm, scope = None, None
    if scope is None:
        state, hi, asym = inline_state(pair)
        log("pinch gate: generated tool unavailable, using the frozen rule "
            "locally -> %s" % state)
        RESULT.setdefault("gates", []).append(
            {"ctx": GATE_CTX[0], "source": "inline-fallback", "state": state,
             "max_pad_rad": None if hi is None else round(hi, 5),
             "pad_asym_rad": None if asym is None else round(asym, 5)})
        return decide(state, hi, asym)

    completed = False
    failure = None
    try:
        source = "candidate"
        try:
            verdict = _candidate_verdict(scope, pair)
        except Exception as exc:
            log("pinch gate: %r gave no usable verdict (%r)" % (CFG["alias"], exc))
            verdict = inline_state(pair)
            source = "inline-fallback"
        state, hi, asym = verdict
        RESULT.setdefault("gates", []).append(
            {"ctx": GATE_CTX[0], "source": source, "state": state,
             "max_pad_rad": None if hi is None else round(float(hi), 5),
             "pad_asym_rad": None if asym is None else round(float(asym), 5)})
        log("pinch gate [%s]: %s (max_pad %s rad, asym %s rad)"
            % (source, state,
               "n/a" if hi is None else "%.5f" % float(hi),
               "n/a" if asym is None else "%.5f" % float(asym)))
        out = decide(state, hi, asym)
        completed = True
        return out
    except BaseException as exc:
        failure = exc
        raise
    finally:
        if completed:
            args = (None, None, None)
        else:
            err = failure if failure is not None else RuntimeError(
                "pinch branch did not complete")
            args = (type(err), err, err.__traceback__)
        try:
            scope_cm.__exit__(*args)
        except BaseException as exc:
            if completed:
                log("pinch gate: scope close reported %r" % (exc,))


# ---------------------------------------------------------------------------
# bookkeeping
# ---------------------------------------------------------------------------
def elapsed():
    return time.time() - T0


def log(msg):
    print("[%6.1f s] %s" % (elapsed(), msg))


def call(label, fn, *args, **kwargs):
    """Invoke one tool; a tool error becomes evidence, never a crash."""
    if HALT[0]:
        log("%s skipped: episode already terminated" % label)
        return None
    try:
        return fn(*args, **kwargs)
    except Exception as exc:
        text = repr(exc)
        if "ToolContextExpired" in text or "disabled after termination" in text:
            HALT[0] = True
            log("%s: episode already terminated (%s)" % (label, text))
        else:
            log("%s raised %s" % (label, text))
        return None


def save(name):
    call("save:" + name, save_current_observation, name)


# ---------------------------------------------------------------------------
# small geometry helpers
# ---------------------------------------------------------------------------
def unit(v, fallback=None):
    v = np.asarray(v, float).reshape(3)
    n = float(np.linalg.norm(v))
    if not np.isfinite(n) or n < 1e-9:
        return None if fallback is None else np.asarray(fallback, float).reshape(3)
    return v / n


def horiz(v):
    v = np.asarray(v, float).reshape(3).copy()
    v[2] = 0.0
    return unit(v)


def perp(v):
    return np.array([-float(v[1]), float(v[0]), 0.0])


def wrap(a):
    return math.atan2(math.sin(a), math.cos(a))


def quat_from_R(R):
    """Rotation matrix -> unit quaternion in XYZW order."""
    m = np.asarray(R, float)
    tr = float(m[0, 0] + m[1, 1] + m[2, 2])
    if tr > 0.0:
        s = 2.0 * math.sqrt(tr + 1.0)
        q = [0.25 * s, (m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s,
             (m[1, 0] - m[0, 1]) / s]
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = 2.0 * math.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2])
        q = [(m[2, 1] - m[1, 2]) / s, 0.25 * s, (m[0, 1] + m[1, 0]) / s,
             (m[0, 2] + m[2, 0]) / s]
    elif m[1, 1] > m[2, 2]:
        s = 2.0 * math.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2])
        q = [(m[0, 2] - m[2, 0]) / s, (m[0, 1] + m[1, 0]) / s, 0.25 * s,
             (m[1, 2] + m[2, 1]) / s]
    else:
        s = 2.0 * math.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1])
        q = [(m[1, 0] - m[0, 1]) / s, (m[0, 2] + m[2, 0]) / s,
             (m[1, 2] + m[2, 1]) / s, 0.25 * s]
    # every branch above is written straight out of the matrix trace formulas,
    # which yield (w, x, y, z); reorder to the documented XYZW output.
    out = np.asarray([q[1], q[2], q[3], q[0]], float)      # (x, y, z, w)
    n = float(np.linalg.norm(out))
    return out / n if n > 1e-9 else np.array([0.0, 0.0, 0.0, 1.0])


def to_wxyz(q_xyzw):
    q = np.asarray(q_xyzw, float).reshape(4)
    return np.array([q[3], q[0], q[1], q[2]])


def point_at(frame, proj, tang, z):
    """World point from the door-frame projections (xy only) plus a height."""
    p = frame["n"] * float(proj) + frame["t"] * float(tang)
    p[2] = float(z)
    return p


def plane_frame(pts, toward, min_pts=20):
    """Lateral axis / outward normal of a mostly-planar horizontal cloud face."""
    P = np.asarray(pts, float).reshape(-1, 3)
    P = P[np.all(np.isfinite(P), axis=1)]
    if len(P) < min_pts:
        return None
    C = np.cov(P[:, :2].T)
    if C.shape != (2, 2) or not np.all(np.isfinite(C)):
        return None
    w, V = np.linalg.eigh(C)
    order = np.argsort(w)
    t = horiz(np.array([V[0, order[-1]], V[1, order[-1]], 0.0]))
    if t is None:
        return None
    n = perp(t)
    tw = horiz(toward) if toward is not None else None
    if tw is not None and float(n @ tw) < 0.0:
        n = -n
    return {"t": t, "n": n,
            "linearity": float(w[order[-1]] / max(float(w[order[0]]), 1e-12)),
            "count": int(len(P))}


def dominant_z(pts, bin_m=0.02):
    """Height of the dominant horizontal plane of a cloud (support top)."""
    z = np.asarray(pts, float).reshape(-1, 3)[:, 2]
    z = z[np.isfinite(z)]
    if len(z) < 20:
        return None if len(z) == 0 else float(np.median(z))
    lo, hi = float(np.min(z)), float(np.max(z))
    if hi - lo < bin_m:
        return float(np.median(z))
    nb = max(1, int(math.ceil((hi - lo) / bin_m)))
    hist, edges = np.histogram(z, bins=nb, range=(lo, hi + 1e-6))
    i = int(np.argmax(hist))
    sel = z[(z >= edges[i]) & (z <= edges[i + 1])]
    return float(np.median(sel)) if len(sel) else float(np.median(z))


def band_face(pts, frame, face_proj):
    """Front face, tangential centre and height of a thin band in ONE frame."""
    P = np.asarray(pts, float).reshape(-1, 3)
    P = P[np.all(np.isfinite(P), axis=1)]
    if len(P) < 4:
        return None
    n, t = frame["n"], frame["t"]
    proj = P[:, :2] @ n[:2]
    tang = P[:, :2] @ t[:2]
    top = proj >= float(np.percentile(proj, 90)) - 0.010
    h_tang = float(np.median(tang[top])) if int(np.sum(top)) >= 6 else float(np.median(tang))
    near = np.abs(tang - h_tang) <= 0.05
    if int(np.sum(near)) < 8:
        near = np.ones(len(P), dtype=bool)
    h_proj = float(np.percentile(proj[near], 90))
    band = near & (proj >= h_proj - 0.008)
    out = {"proj": h_proj, "tang": float(np.median(tang[band])),
           "z": float(np.median(P[band, 2])), "count": int(len(P))}
    if face_proj is not None and not (-0.045 <= h_proj - float(face_proj) <= 0.075):
        out["reject"] = "protrusion %+0.3f m from the parent face" % (h_proj - float(face_proj))
    return out


# ---------------------------------------------------------------------------
# robot state
# ---------------------------------------------------------------------------
def fresh_base():
    out = call("base", get_robot_position)
    if out is None:
        return BASE[0], BASE[1]
    try:
        BASE[0] = np.asarray(out[0], float).reshape(3)
        BASE[1] = float(out[2])
    except Exception as exc:
        log("base pose unreadable: %r" % (exc,))
    j = call("joints", get_current_joint_positions)
    if j is not None:
        try:
            j = np.asarray(j, float).reshape(-1)
            log("base=%s yaw=%+0.2f joint4=%.3f" %
                (np.round(BASE[0], 3).tolist(), BASE[1] if BASE[1] else 0.0, float(j[3])))
        except Exception:
            pass
    return BASE[0], BASE[1]


def tcp_now():
    out = call("tcp", get_current_eef_pose, ARM)
    if out is None:
        return None
    try:
        return np.asarray(out[0], float).reshape(3)
    except Exception:
        return None


def step_ok(before, after, goal, expected_m=None, tol_m=0.045):
    """Accept a Cartesian step on measured displacement."""
    if after is None:
        return False
    after = np.asarray(after, float).reshape(3)
    if expected_m is None:
        return float(np.linalg.norm(after - np.asarray(goal, float).reshape(3))) <= tol_m
    if before is None:
        return False
    advanced = float(np.linalg.norm(after - np.asarray(before, float).reshape(3)))
    return advanced >= max(0.008, 0.45 * float(expected_m))


def joints_now():
    """The complete 20D joint state, or None when it cannot be read."""
    j = call("joints", get_current_joint_positions)
    if j is None:
        return None
    try:
        a = np.asarray(j, float).reshape(-1)
    except Exception:
        return None
    if a.size < 20 or not np.all(np.isfinite(a)):
        return None
    return a


def _as_joints(target):
    if target is None:
        return None
    try:
        q = np.asarray(target, float).reshape(-1)
    except Exception:
        return None
    if q.size < 20 or not np.all(np.isfinite(q)):
        return None
    if not (0.0 <= float(q[3]) <= 0.46):
        return None
    return q


def solve_near(goal, quat_xyzw, label):
    """solve_ik, preferring the branch nearest the arm's current configuration.

    solve_ik returned a completely different arm branch for almost the same
    Cartesian goal on the recorded seeds: the seat goal [4.556, -0.526, 1.14]
    came back once as arm [1.433, 0.0, 1.134, -1.134, 1.338] (a 0.08 m move)
    and once as arm [-1.084, 0.752, 0.891, -0.139, -1.179].  The joint path to
    the far branch ran out of its fixed step budget, stopped with the TCP
    0.06-0.17 m to the side of the bar, and the jaws then closed on air.  The
    frozen interface exposes no seed control, so the branch is selected here:
    if the first answer needs more than IK_NEAR_RAD of travel on some arm
    joint, a few 12 mm Cartesian offsets are probed and the answer closest to
    the joints the arm actually holds is commanded.
    """
    goal = np.asarray(goal, float).reshape(3)
    wxyz = to_wxyz(quat_xyzw)
    first = _as_joints(call(label + "-ik", solve_ik, goal, wxyz,
                            arm=ARM, include_lift=True))
    if first is None:
        return None
    if not CFG.get("ik_pick"):
        return first
    j0 = joints_now()
    if j0 is None:
        return first
    cost = float(np.max(np.abs(first[4:10] - j0[4:10])))
    if cost <= IK_NEAR_RAD:
        return first
    best = (cost, first, goal)
    for idx, off in enumerate(IK_PICK_OFFSETS):
        g = goal + np.asarray(off, float).reshape(3)
        cand = _as_joints(call("%s-ikp%d" % (label, idx + 1), solve_ik, g, wxyz,
                               arm=ARM, include_lift=True))
        if cand is None:
            continue
        c = float(np.max(np.abs(cand[4:10] - j0[4:10])))
        if c < best[0]:
            best = (c, cand, g)
    log("%s: first IK answer needed %.2f rad of arm travel; commanding the "
        "%.2f rad branch at %s" % (label, cost, best[0],
                                   np.round(best[2], 3).tolist()))
    return best[1]


def cart_move(goal, quat_xyzw, label, before=None, expected_m=None, tol_m=0.045):
    """Cartesian motion using ONLY the frozen target_pose contract.

    move_hand's frozen signature is target_pose=(position, quaternion) in world
    XYZ / XYZW.  The previous version additionally tried a homogeneous (2, 4)
    stacking of the two parts; the recorded runtime rejected that shape with
    ValueError('cannot reshape array of size 4 into shape (3,)') on 78 of 78
    calls, so the Cartesian servo never contributed.  It also judged the call
    with a `before` reading captured BEFORE the preceding joint attempt, so a
    truncated joint step could be credited to it.  Now: one canonical pack, and
    the attempt is believed only when the MEASURED TCP advanced from the state
    this Cartesian call actually started in (or already sits inside tol_m).
    """
    goal = np.asarray(goal, float).reshape(3)
    q = np.asarray(quat_xyzw, float).reshape(4)
    if HALT[0]:
        return False
    here = tcp_now() if before is None else np.asarray(before, float).reshape(3)
    if here is None:
        log("%s: no TCP reading, Cartesian attempt not made" % label)
        return False
    out = call(label + "-cart", move_hand, (goal.tolist(), q.tolist()),
               arm=ARM, allow_lift=True)
    after = tcp_now()
    if after is None:
        return False
    after = np.asarray(after, float).reshape(3)
    advanced = float(np.linalg.norm(after - here))
    left = float(np.linalg.norm(after - goal))
    if expected_m is None:
        ok = left <= float(tol_m)
    else:
        ok = (left <= float(tol_m)
              or advanced >= max(0.008, 0.45 * float(expected_m)))
    RESULT.setdefault("cart_calls", []).append(
        {"label": label, "returned": out, "advanced_m": round(advanced, 4),
         "left_m": round(left, 4), "ok": bool(ok)})
    log("%s: move_hand(contract pair) -> %r advanced %.3f m, %.3f m from goal, "
        "ok=%s" % (label, out, advanced, left, ok))
    return bool(ok)


def tcp_move(goal, quat_xyzw, label, expected_m=None, tol_m=0.045,
             max_steps=30, settle_steps=8, legs=1, deadline=None):
    """Joint-space execution of the solve_ik target first, move_hand second.

    Each leg re-solves the SAME absolute Cartesian goal from the joint state the
    executor actually reached, so a truncated contact move only has to cover the
    remainder instead of being thrown away.  Every leg is judged on the
    displacement measured since that leg started; no executor boolean is used.
    """
    goal = np.asarray(goal, float).reshape(3)
    quat_xyzw = np.asarray(quat_xyzw, float).reshape(4)
    ok = False
    how = "none"
    for leg in range(max(1, int(legs))):
        if HALT[0]:
            break
        if deadline is not None and elapsed() > float(deadline):
            log("%s: leg %d skipped (phase budget spent)" % (label, leg + 1))
            break
        before = tcp_now()
        if before is None:
            break
        target = solve_near(goal, quat_xyzw,
                            label if leg == 0 else "%s-l%d" % (label, leg + 1))
        if target is None:
            break
        call(label + ("-joint" if leg == 0 else "-j%d" % (leg + 1)),
             move_to_joint_positions, target,
             max_steps=max_steps, settle_steps=settle_steps)
        after = tcp_now()
        if after is None:
            break
        after = np.asarray(after, float).reshape(3)
        start = np.asarray(before, float).reshape(3)
        advanced = float(np.linalg.norm(after - start))
        left = float(np.linalg.norm(after - goal))
        if expected_m is None:
            ok = left <= float(tol_m)
        else:
            ok = (left <= float(tol_m)
                  or advanced >= max(0.008, 0.45 * float(expected_m)))
        how = "joint"
        RESULT.setdefault("moves", []).append(
            {"label": label, "leg": leg + 1, "advanced_m": round(advanced, 4),
             "left_m": round(left, 4), "ok": bool(ok)})
        log("%s: joint leg %d advanced %.3f m, %.3f m from goal, ok=%s"
            % (label, leg + 1, advanced, left, ok))
        if ok or advanced < 0.0015:
            break
    if not ok and not HALT[0]:
        if cart_move(goal, quat_xyzw, label, None, expected_m, tol_m):
            how = "cart"
            ok = True
    return ok, how


def servo_to(goal, quat_xyzw, label, tol_m=0.020, tries=2,
             max_steps=30, settle_steps=8):
    """Command a Cartesian goal, then push out the measured residual.

    The joint executor truncates long contact moves, so a command that reports
    success can still leave the TCP a couple of centimetres short. Re-command
    the difference once instead of trusting the acknowledgement.
    """
    goal = np.asarray(goal, float).reshape(3)
    best = None
    for k in range(max(1, int(tries))):
        tgt = goal if best is None else goal + (goal - best)
        tcp_move(tgt, quat_xyzw, "%s-t%d" % (label, k + 1),
                 expected_m=None, tol_m=tol_m,
                 max_steps=max_steps, settle_steps=settle_steps)
        best = tcp_now()
        if best is None:
            return False, None
        d = float(np.linalg.norm(np.asarray(best, float) - goal))
        log("%s: residual %.3f m after try %d" % (label, d, k + 1))
        if d <= tol_m:
            return True, np.asarray(best, float)
    return False, None if best is None else np.asarray(best, float)


def finger_state():
    """Left-gripper finger joints (rad); open limit is ~0.044, closed is 0."""
    j = call("joints", get_current_joint_positions)
    if j is None:
        return None
    try:
        a = np.asarray(j, float).reshape(-1)
        return float(a[16]), float(a[17])
    except Exception:
        return None


def grip_class(fingers, inhand=None):
    """Classify the pinch from finger telemetry (the reliable public signal).

    open limit ~0.044 rad, fully closed on nothing = 0.0 rad. A held part stops
    both fingers between those; one finger left at the open limit, or one that
    closed to zero while the other stopped, means the part was off-centre.
    """
    if fingers is None:
        return "unknown"
    lo, hi = float(min(fingers)), float(max(fingers))
    if hi >= GRIP_OPEN_RAD:
        return "marginal"
    if hi < GRIP_MIN_RAD:
        return "empty"
    if lo < 0.003:
        return "marginal"
    return "held"


def ik_ok(pos, quat_xyzw):
    tgt = call("ik-probe", solve_ik, np.asarray(pos, float).reshape(3),
               to_wxyz(quat_xyzw), arm=ARM, include_lift=True)
    if tgt is None:
        return False
    try:
        q = np.asarray(tgt, float).reshape(-1)
        if q.size < 20 or not np.all(np.isfinite(q)):
            return False
        return 0.0 <= float(q[3]) <= 0.46
    except Exception:
        return False


# ---------------------------------------------------------------------------
# perception
# ---------------------------------------------------------------------------
def as_cloud(out):
    if out is None or len(out) < 5 or out[0] is None:
        return None
    pts = out[3]
    if pts is None:
        return None
    pts = np.asarray(pts, float).reshape(-1, 3)
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    if len(pts) < 4:
        return None
    try:
        pos = np.asarray(out[0], float).reshape(3)
    except Exception:
        pos = np.median(pts, axis=0)
    return {"points": pts, "centre": np.median(pts, axis=0), "pos": pos,
            "extent": None if out[2] is None else np.asarray(out[2], float).reshape(-1),
            "prompt": None}


def pose_of(prompt, min_score=None):
    kw = {} if min_score is None else {"min_score": float(min_score)}
    cloud = as_cloud(call("pose:%r" % prompt, get_object_pose, prompt, **kw))
    if cloud is not None:
        cloud["prompt"] = prompt
        cloud["score_floor"] = min_score
    return cloud


def near_gate(ref, max_xy, z_band, min_points, max_span, label):
    """Reject skies, planes, slivers, the robot's own body and far furniture."""
    def gate(cloud):
        pts = np.asarray(cloud["points"], float).reshape(-1, 3)
        c = cloud["centre"]
        if len(pts) < min_points:
            return "only %d points" % len(pts)
        span = float(np.max(np.ptp(pts, axis=0)))
        if span > max_span:
            return "span %.2f m" % span
        if z_band is not None and not (z_band[0] <= float(c[2]) <= z_band[1]):
            return "height %.2f m" % c[2]
        if BASE[0] is not None:
            db = float(np.linalg.norm(c[:2] - BASE[0][:2]))
            if not (MIN_BASE_DIST_M <= db <= MAX_BASE_DIST_M):
                return "%.2f m from base" % db
        if ref is not None:
            d = float(np.linalg.norm(c[:2] - ref["centre"][:2]))
            if d > max_xy:
                return "%.2f m from %s" % (d, label)
        return None
    return gate


def segment(prompts, label, gate, min_score=None):
    for prompt in prompts:
        cloud = pose_of(prompt, min_score=min_score)
        if cloud is None:
            log("%s: no confident detection for %r" % (label, prompt))
            continue
        reason = None if gate is None else gate(cloud)
        if reason:
            log("%s: rejected %r (%s)" % (label, prompt, reason))
            continue
        log("%s: accepted %r, %d pts, centre %s" %
            (label, prompt, len(cloud["points"]),
             np.round(cloud["centre"], 3).tolist()))
        return cloud
    return None


def best_mask(results):
    """Highest-score boolean mask from a SAM3 result list (best effort)."""
    best, best_score = None, -1.0
    if not isinstance(results, (list, tuple)):
        return None
    for item in results:
        if not isinstance(item, dict):
            continue
        try:
            score = float(item.get("score", item.get("confidence", 0.0)) or 0.0)
        except Exception:
            score = 0.0
        raw = item.get("mask", item.get("segmentation", item.get("bool_mask")))
        if raw is None:
            continue
        mask = np.asarray(raw)
        if mask.ndim == 3:
            mask = mask[..., 0] if mask.shape[-1] <= 4 else mask[0]
        mask = mask > 0.5 if mask.dtype != bool else mask
        if score > best_score:
            best, best_score = mask, score
    return best


def handle_via_point(label="handle"):
    """Molmo point -> SAM3 point mask -> the same depth projection path."""
    obs = call("obs", get_env_observation)
    if obs is None:
        return None
    rgb = np.asarray(obs[0])
    for text in ("door handle", "cabinet handle", "handle"):
        hits = call("molmo", point_prompt_molmo, rgb, text)
        xy = None
        if isinstance(hits, dict):
            for _key, val in hits.items():
                try:
                    if val is not None and val[0] is not None and val[1] is not None:
                        xy = (float(val[0]), float(val[1]))
                        break
                except Exception:
                    continue
        if xy is None:
            log("%s: molmo gave no point for %r" % (label, text))
            continue
        masks = call("ptseg", segment_sam3_point_prompt, rgb, xy)
        mask = best_mask(masks)
        if mask is None:
            log("%s: no usable point-prompt mask for %r" % (label, text))
            continue
        cloud = as_cloud(call("pose:mask", get_object_pose, "door handle", mask=mask))
        if cloud is None:
            log("%s: mask projection gave no cloud" % label)
            continue
        cloud["prompt"] = "molmo:%s" % text
        log("%s: molmo mask cloud at %s (%d pts)" %
            (label, np.round(cloud["centre"], 3).tolist(), len(cloud["points"])))
        return cloud
    return None


def observe_scene(tag):
    """Fresh gated localization of support, body, door and handle."""
    out = {"support": None, "body": None, "door": None, "handle": None}
    out["support"] = segment(SUPPORT_PROMPTS, tag + ":support",
                             near_gate(None, 0.0, SUPPORT_Z_BAND,
                                       MIN_SUPPORT_POINTS, 3.0, "support"))
    support = out["support"] if out["support"] is not None else SCENE["support"]
    sup_top = dominant_z(support["points"]) if support is not None else None
    if sup_top is not None:
        log("%s: support dominant plane z=%.3f" % (tag, sup_top))

    body_band = BODY_Z_BAND
    if sup_top is not None:
        body_band = (max(BODY_Z_BAND[0], sup_top - 0.02), BODY_Z_BAND[1])
    out["body"] = segment(BODY_PROMPTS, tag + ":body",
                          near_gate(support, 1.50, body_band,
                                    MIN_BODY_POINTS, MAX_BODY_SPAN_M, "support"))
    if out["body"] is not None and sup_top is not None:
        zlo = float(np.percentile(out["body"]["points"][:, 2], 10))
        if not (-0.06 <= zlo - sup_top <= 0.16):
            log("%s: body rejected, its low edge (%.3f) does not sit on the "
                "support plane (%.3f)" % (tag, zlo, sup_top))
            out["body"] = None

    body = out["body"] if out["body"] is not None else SCENE["body"]
    ref = body
    if ref is not None:
        zlo = float(np.percentile(ref["points"][:, 2], 5))
        zhi = float(np.percentile(ref["points"][:, 2], 95))
        z_band = (zlo - 0.05, zhi + 0.05)
    else:
        z_band = (0.25, 1.40)
    out["door"] = segment(DOOR_PROMPTS, tag + ":door",
                          near_gate(ref, 0.45, z_band, MIN_DOOR_POINTS,
                                    MAX_DOOR_SPAN_M, "body"))
    out["handle"] = segment(HANDLE_PROMPTS, tag + ":handle",
                            near_gate(ref, 0.42, z_band, MIN_HANDLE_POINTS,
                                      MAX_HANDLE_SPAN_M, "body"))
    if out["handle"] is None:
        relaxed = segment(HANDLE_PROMPTS, tag + ":handle-relaxed",
                          near_gate(ref, 0.42, z_band, MIN_HANDLE_POINTS,
                                    MAX_HANDLE_SPAN_M, "body"), min_score=0.05)
        out["handle"] = relaxed
    if out["handle"] is None:
        got = handle_via_point(tag + ":handle-molmo")
        if got is not None:
            reason = near_gate(ref, 0.42, z_band, MIN_HANDLE_POINTS,
                               MAX_HANDLE_SPAN_M, "body")(got)
            if reason:
                log("%s: molmo handle cloud rejected (%s)" % (tag, reason))
            else:
                out["handle"] = got
    return out


def merge(old, new):
    out = dict(old or {})
    for key, val in (new or {}).items():
        if val is not None:
            out[key] = val
    return out


# ---------------------------------------------------------------------------
# planning
# ---------------------------------------------------------------------------
def pinch_quat(frame):
    """Approach into the door face, close horizontally, binormal up."""
    x = -frame["n"]
    z = np.array([0.0, 0.0, 1.0])
    y = np.cross(z, x)
    return quat_from_R(np.column_stack([x, y, z]))


def edge_quat(frame, sign):
    """Approach along +/-t, close across the door thickness, binormal up."""
    x = sign * frame["t"]
    y = sign * frame["n"]
    z = np.cross(x, y)
    if float(z[2]) < 0.0:
        y = -y
        z = np.cross(x, y)
    return quat_from_R(np.column_stack([x, y, z]))


def make_plan(scene, seat=SEAT_DEEP_M):
    """Front frame + pinch geometry for the current scene estimate."""
    if BASE[0] is None:
        return None
    body, door, handle = scene.get("body"), scene.get("door"), scene.get("handle")
    ref = door if door is not None else body
    if ref is None:
        log("no plan: no body or door cloud")
        return None
    away = horiz(BASE[0] - ref["centre"])
    if away is None:
        return None
    frame = None
    if door is not None:
        frame = plane_frame(door["points"], away, min_pts=20)
    if frame is None or abs(float(frame["n"] @ away)) < math.cos(math.radians(55)):
        if body is not None:
            pts = body["points"]
            zmax = float(np.max(pts[:, 2]))
            lower = pts[pts[:, 2] <= zmax - 0.04]
            if len(lower) < 20:
                lower = pts
            cand = plane_frame(lower, away, min_pts=20)
            if cand is not None and abs(float(cand["n"] @ away)) >= math.cos(math.radians(55)):
                frame = cand
    if frame is None or abs(float(frame["n"] @ away)) < math.cos(math.radians(55)):
        frame = {"t": perp(away), "n": away, "linearity": 0.0, "count": 0}
        log("front frame taken from the base heading only")
    else:
        log("front frame: n=%s t=%s linearity=%.0f pts=%d" %
            (np.round(frame["n"], 2).tolist(), np.round(frame["t"], 2).tolist(),
             frame["linearity"], frame["count"]))
    if ORIGIN["t"] is not None and float(np.asarray(ORIGIN["t"]) @ frame["t"]) < 0.0:
        # PCA gives the lateral axis up to sign; keep ONE sign for the whole
        # episode so the measured opening keeps accumulating instead of being
        # re-zeroed at every re-plan.
        frame["t"] = -np.asarray(frame["t"], float)
    if ORIGIN["t"] is None:
        ORIGIN["t"] = np.asarray(frame["t"], float).copy()
        ORIGIN["n"] = np.asarray(frame["n"], float).copy()
    face_proj = float(np.percentile(ref["points"][:, :2] @ frame["n"][:2], 90))
    plan = {"frame": frame, "n_out": frame["n"], "t_axis": frame["t"],
            "t_init": np.asarray(ORIGIN["t"], float), "away": away,
            "face_proj": face_proj,
            "seat": float(seat), "mode": None, "h0": None,
            "aim": None, "pre": None, "quat": None,
            "hinge0": None, "radius0": None}
    log("front face proj=%.3f (parent depth)" % face_proj)

    hf = band_face(handle["points"], frame, face_proj) if handle is not None else None
    if hf is not None and hf.get("reject"):
        log("handle band rejected: %s" % hf["reject"])
        hf = None
    if hf is not None:
        plan["mode"] = "handle"
        plan["h0"] = point_at(frame, hf["proj"], hf["tang"], hf["z"])
        plan["aim"] = point_at(frame, hf["proj"] - float(seat), hf["tang"], hf["z"])
        plan["pre"] = point_at(frame, hf["proj"] + PREGRASP_M, hf["tang"], hf["z"])
        plan["quat"] = pinch_quat(frame)
        plan["handle_band"] = hf
        prev = AIM_MEM[0]
        if prev is not None and MEM_GUARD[0]:
            jumped = float(np.linalg.norm(np.asarray(plan["aim"], float)
                                          - np.asarray(prev["aim"], float)))
            if jumped > HANDLE_MEM_TOL_M:
                # The door has never been measured open, so its handle cannot
                # have moved.  The arm parked at the bar occludes it, and a
                # re-observation taken there segments the forearm or the upper
                # panel instead: on recorded seeds that moved the "handle"
                # 0.06-0.16 m and 0.13 m in height.  The first estimate was
                # confirmed twice from two viewpoints within 2 mm.
                log("handle estimate jumped %.3f m while the door is still "
                    "shut: keeping the remembered aim %s"
                    % (jumped, np.round(np.asarray(prev["aim"], float), 3).tolist()))
                plan["aim"] = np.asarray(prev["aim"], float).copy()
                plan["pre"] = np.asarray(prev["pre"], float).copy()
                plan["h0"] = np.asarray(prev["h0"], float).copy()
                plan["handle_band"] = dict(prev["band"])
                hf = plan["handle_band"]
        AIM_MEM[0] = {"aim": np.asarray(plan["aim"], float).copy(),
                      "pre": np.asarray(plan["pre"], float).copy(),
                      "h0": np.asarray(plan["h0"], float).copy(),
                      "band": dict(hf)}
        HANDLE_MEM[0] = plan["h0"]
        # A handle is mounted near a door's FREE vertical edge, so the hinge is
        # the far edge of the front face and the handle moves toward it as the
        # door swings. Estimate that edge from the widest front-face cloud
        # available (door first, then the whole body) instead of from a panel
        # centre, which is unreliable when the door prompt returns a sliver.
        hinge0 = None
        cand = []
        for panel in (door, body):
            if panel is None:
                continue
            pt = np.asarray(panel["points"], float)
            pt = pt[np.all(np.isfinite(pt), axis=1)]
            if len(pt) < 30:
                continue
            proj = pt[:, :2] @ frame["n"][:2]
            tang = pt[:, :2] @ frame["t"][:2]
            near_face = proj >= float(np.percentile(proj, 65))
            tv = tang[near_face] if int(np.sum(near_face)) >= 20 else tang
            lo = float(np.percentile(tv, 3))
            hi = float(np.percentile(tv, 97))
            if (hi - lo) < 0.12:
                continue
            cand.append((hi - lo, lo, hi))
        if cand:
            # take the WIDEST front-face span: a partial "cabinet door"
            # segmentation can be a 2 cm sliver whose span endpoints say
            # nothing about the door's edges.
            span, lo, hi = max(cand)
            d_lo = abs(float(hf["tang"]) - lo)
            d_hi = abs(hi - float(hf["tang"]))
            hinge0 = 1.0 if d_lo < d_hi else -1.0
            far_edge = hi if d_lo < d_hi else lo
            r0 = abs(float(hf["tang"]) - far_edge)
            plan["radius0"] = float(min(max(r0, MIN_RADIUS_M), MAX_RADIUS_M))
            log("hinge prior %+0.0f: front face t-span [%.3f, %.3f], handle at "
                "%.3f (%.3f m from its near edge, %.2f m from the far edge, "
                "span %.2f m)" % (hinge0, lo, hi, float(hf["tang"]),
                                  min(d_lo, d_hi), r0, span))
        if hinge0 is None:
            hinge0 = -1.0
            log("hinge prior %+0.0f: no usable front-face span, default side"
                % hinge0)
        plan["hinge0"] = hinge0
        if plan.get("radius0") is None:
            # a single-leaf bedside door is ~0.3-0.4 m wide; the old 0.16 m
            # guess was the handle-to-panel-CENTRE distance, which made the
            # commanded angle advance ~2x faster than the real door.
            plan["radius0"] = float(DEFAULT_RADIUS_M)
            log("hinge radius prior %.2f m (no front-face span; default)"
                % plan["radius0"])
        if AIM_MEM[0] is not None:
            # keep the hinge/radius priors with the aim so a later re-plan can
            # be rebuilt from memory alone (see the fallback below)
            AIM_MEM[0]["hinge0"] = float(plan["hinge0"])
            AIM_MEM[0]["radius0"] = float(plan["radius0"])
        log("handle pinch: front %.3f tang %.3f z %.3f -> aim %s (seat %.3f)" %
            (hf["proj"], hf["tang"], hf["z"], np.round(plan["aim"], 3).tolist(),
             plan["seat"]))
        return plan

    # Nothing usable as a handle in THIS view, but the door has never been
    # measured open, so its handle cannot have moved: rebuild the pinch from the
    # remembered aim instead of dropping to the edge fallback.  On recorded
    # seeds the fallback's cross-thickness pose was IK-infeasible (0.05-0.06 m
    # position error), so that route ends with no grip and zero pull steps,
    # whereas the remembered aim was confirmed from two viewpoints.
    if MEM_GUARD[0] and AIM_MEM[0] is not None:
        prev = AIM_MEM[0]
        log("no usable handle band, but the door has never been opened: "
            "reusing the remembered handle aim %s"
            % np.round(np.asarray(prev["aim"], float), 3).tolist())
        plan["mode"] = "handle"
        plan["aim"] = np.asarray(prev["aim"], float).copy()
        plan["pre"] = np.asarray(prev["pre"], float).copy()
        plan["h0"] = np.asarray(prev["h0"], float).copy()
        plan["handle_band"] = dict(prev["band"])
        plan["quat"] = pinch_quat(frame)
        plan["hinge0"] = float(prev.get("hinge0") or -1.0)
        plan["radius0"] = float(prev.get("radius0") or DEFAULT_RADIUS_M)
        HANDLE_MEM[0] = plan["h0"]
        log("handle pinch (remembered): z %.3f -> aim %s (seat %.3f)"
            % (float(plan["h0"][2]), np.round(plan["aim"], 3).tolist(),
               plan["seat"]))
        return plan

    # fallback: pinch the door's free vertical edge across its thickness
    panel = door if door is not None else body
    pts = np.asarray(panel["points"], float)
    proj = pts[:, :2] @ frame["n"][:2]
    tang = pts[:, :2] @ frame["t"][:2]
    front = proj >= float(np.percentile(proj, 80))
    tvals = tang[front] if int(np.sum(front)) >= 10 else tang
    t_lo = float(np.percentile(tvals, 3))
    t_hi = float(np.percentile(tvals, 97))
    side = 1.0
    if HANDLE_MEM[0] is not None:
        mem_t = float(HANDLE_MEM[0][:2] @ frame["t"][:2])
        side = 1.0 if abs(mem_t - t_lo) <= abs(mem_t - t_hi) else -1.0
    t_edge = t_lo if side > 0 else t_hi
    approach = 1.0 if side > 0 else -1.0
    z_mid = float(np.median(pts[front, 2])) if int(np.sum(front)) >= 10 else float(np.median(pts[:, 2]))
    plan["mode"] = "edge"
    plan["h0"] = point_at(frame, face_proj, t_edge, z_mid)
    plan["aim"] = point_at(frame, face_proj - 0.010, t_edge - approach * 0.020, z_mid)
    plan["pre"] = point_at(frame, face_proj - 0.010, t_edge - approach * PREGRASP_M, z_mid)
    plan["quat"] = edge_quat(frame, approach)
    # the gripped free edge is one end of the panel, the hinge the other, so
    # "toward the hinge" is the approach direction.
    plan["hinge0"] = float(approach)
    plan["radius0"] = float(min(max(abs(t_hi - t_lo), MIN_RADIUS_M),
                                MAX_RADIUS_M))
    log("no handle; edge-pinch fallback on the %s edge (t=%.3f), hinge prior %+0.0f, "
        "radius prior %.2f m" % ("low" if side > 0 else "high", t_edge,
                                 float(plan["hinge0"]), plan["radius0"]))
    return plan


# ---------------------------------------------------------------------------
# navigation
# ---------------------------------------------------------------------------
def go_to_pose(goal, label):
    if goal is None:
        log("%s: no goal" % label)
        return False
    try:
        result = navigate_to_pose((float(goal[0]), float(goal[1]), float(goal[2])))
    except Exception as exc:
        call("nav:" + label, lambda: (_ for _ in ()).throw(exc))
        log("%s: navigate_to_pose raised %r" % (label, exc))
        return False
    if not isinstance(result, dict):
        return bool(result)
    ok = bool(result.get("success"))
    alt = bool(result.get("alternative_candidate_reached"))
    log("%s: success=%s alt=%s candidate=%s failure=%s final=%s" %
        (label, ok, alt, result.get("candidate_number"),
         result.get("failure_code"), result.get("final_pose")))
    return ok or alt


def dock_sane(goal, body):
    if goal is None:
        return False
    g = np.asarray(goal, float).reshape(-1)[:2]
    if BASE[0] is not None and float(np.linalg.norm(g - BASE[0][:2])) > 3.0:
        log("planner goal %.2f m away: not a local dock" %
            float(np.linalg.norm(g - BASE[0][:2])))
        return False
    if body is not None:
        d = float(np.linalg.norm(g - body["centre"][:2]))
        if not (0.25 <= d <= 1.40):
            log("planner goal %.2f m from the body cloud: rejected" % d)
            return False
    return True


def lane_goal(support):
    """One stand-off outside the support's edge on the base's own side."""
    if support is None or BASE[0] is None:
        return None
    pts = np.asarray(support["points"], float)
    top = pts[pts[:, 2] >= float(np.max(pts[:, 2])) - 0.15]
    if len(top) < 20:
        top = pts
    anchor = np.array([0.5 * (float(np.min(top[:, 0])) + float(np.max(top[:, 0]))),
                       0.5 * (float(np.min(top[:, 1])) + float(np.max(top[:, 1])))])
    d = horiz(np.array([anchor[0] - BASE[0][0], anchor[1] - BASE[0][1], 0.0]))
    if d is None:
        return None
    proj = (pts[:, :2] - anchor) @ d[:2]
    near = float(np.max(proj))
    g = anchor + d[:2] * (near + LANE_STANDOFF_M)
    yaw = math.atan2(anchor[1] - float(g[1]), anchor[0] - float(g[0]))
    log("lane dock (%.2f, %.2f, %+.2f) anchor=%s near=%.2f" %
        (g[0], g[1], wrap(yaw), np.round(anchor, 2).tolist(), near))
    return (float(g[0]), float(g[1]), wrap(yaw))


def dock(scene):
    support, body = scene.get("support"), scene.get("body")
    goal = None
    if support is not None and body is not None:
        pose = call("navpose", get_navigation_pose, support["points"], body["points"])
        if pose is not None:
            try:
                cand = tuple(float(v) for v in np.asarray(pose, float).reshape(-1)[:3])
            except Exception:
                cand = None
            if cand is not None and dock_sane(cand, body):
                goal = cand
                log("planner dock (%s) %.2f m from the body cloud" %
                    (np.round(cand, 2).tolist(),
                     float(np.linalg.norm(np.asarray(cand[:2]) - body["centre"][:2]))))
    if goal is None:
        goal = lane_goal(support)
    if goal is None:
        return False
    if BASE[0] is not None and float(np.linalg.norm(np.asarray(goal[:2]) - BASE[0][:2])) < 0.12:
        log("already within 0.12 m of the dock pose; not driving")
        return True
    return go_to_pose(goal, "dock")


# ---------------------------------------------------------------------------
# grasp + pull
# ---------------------------------------------------------------------------
def reach_and_grasp(scene, plan, tag):
    """Pregrasp, seat the pinch, close, and verify the grip from the FINGERS.

    Close-first.  The previous version treated the seat as a servo problem: every
    correction was bought with a full-length contact move (20-35 s each), a miss
    over 0.035 m threw the seat away and restarted the whole ladder, and the
    empty-pinch branch walked all the way back to the pregrasp before retrying.
    On the recorded seeds that spent 100-240 s and five to seven long moves on a
    0.06 m approach, so seven seeds never closed the jaws at all (0 pull steps)
    or closed with 240 s gone - while a 3 cm short seat had in fact produced a
    held pinch.  Finger telemetry is nearly free, so it, not the Cartesian
    residual, now decides: seat once, close, and only spend another move if the
    fingers say nothing (or only one pad) is on the bar.

    Returns (ok, plan, scene, grip).
    """
    grasp_end = grasp_deadline()
    seat_deadline = min(elapsed() + SEAT_BUDGET_S, grasp_end)
    nudges = 0
    plan = make_plan(scene, seat=SEAT_DEEP_M)
    if plan is None:
        return False, plan, scene, "noplan"
    for _ in range(2):
        if ik_ok(plan["pre"], plan["quat"]) and ik_ok(plan["aim"], plan["quat"]):
            break
        if nudges >= MAX_NUDGES:
            log("%s: grasp pose still unreachable after %d nudges" % (tag, nudges))
            return False, plan, scene, "unreachable"
        nudges += 1
        res = call("nudge", navigate_relative, NUDGE_M, 0.0, 0.0)
        good = isinstance(res, dict) and bool(res.get("success"))
        log("%s: grasp pose not IK-reachable; forward nudge %d success=%s"
            % (tag, nudges, good))
        if not good:
            return False, plan, scene, "unreachable"
        fresh_base()
        scene = merge(scene, observe_scene(tag + "-nudge"))
        plan = make_plan(scene, seat=SEAT_DEEP_M)
        if plan is None:
            return False, plan, scene, "noplan"
    quat = plan["quat"]
    fr = plan["frame"]
    hb = plan.get("handle_band") or {}
    log("%s: pregrasp %s aim %s seat %.3f"
        % (tag, np.round(plan["pre"], 3).tolist(),
           np.round(plan["aim"], 3).tolist(), plan["seat"]))
    ok1, _ = servo_to(plan["pre"], quat, tag + "-pre", tol_m=0.030, tries=1,
                      max_steps=SEAT_STEPS)
    if not ok1:
        log("%s: pregrasp not reached; closing from where the hand is" % tag)
    cls = "unknown"
    fingers = None
    for k in range(3):
        if HALT[0]:
            return False, plan, scene, "halt"
        if elapsed() > grasp_end:
            log("%s: grasp phase budget spent" % tag)
            break
        goal = np.asarray(plan["aim"], float).reshape(3)
        if k > 0:
            cur0 = tcp_now()
            # The retry is MEASURED, not a fixed ladder.  What the fingers said
            # says whether anything is between the pads; the measured pinch depth
            # says which way to move.  A pinch a long way IN FRONT of the bar
            # (depth < target) has to go deeper, one that overshot past it
            # (depth > target) has to come back out - on a recorded seed the
            # hand ended 0.036 m behind the handle front, i.e. through the bar
            # and into the door, so the jaws closed on nothing and a fixed
            # "always deepen" ladder would have made it worse.  Sideways, the
            # measured handle centre moves the pinch onto the bar.
            off = 0.0
            if cur0 is not None and "tang" in hb:
                t_cur = float(np.asarray(cur0, float)[:2] @ fr["t"][:2])
                off = float(hb["tang"]) - t_cur
                # The measured offsets after a short seat are 0.06-0.10 m, so
                # the old 24 mm cap could never recover one; move by what the
                # measurement says (bounded by the door's own half width).
                off = max(-RETRY_LAT_MAX_M, min(RETRY_LAT_MAX_M, off))
            corr = -DEEPEN_M
            if cur0 is not None and hb:
                d_now = float(hb.get("proj", 0.0)) - float(np.asarray(cur0, float)[:2] @ fr["n"][:2])
                corr = max(-RETRY_DEPTH_MAX_M,
                           min(RETRY_BACK_MAX_M, d_now - SEAT_TARGET_M))
            goal = np.asarray(plan["aim"], float) + fr["n"] * corr + fr["t"] * off
            log("%s: close %d was %s (fingers %s) -> re-seat %+.3f m along the "
                "door normal, %+.3f m sideways"
                % (tag, k, cls,
                   "n/a" if fingers is None else "[%.4f, %.4f]" % (fingers[0], fingers[1]),
                   corr, off))
        else:
            goal = np.asarray(plan["aim"], float)
        if elapsed() > seat_deadline:
            log("%s: seat budget spent (%.1f s) - closing where the hand is"
                % (tag, elapsed()))
        # Seat legs.  A seating target that only the arm's far IK branch can
        # reach is executed as one long joint path at a fixed step budget, and
        # on the recorded seeds it ended 0.06-0.10 m sideways of the bar with
        # the jaws then closing on air.  Rather than closing there and paying a
        # 9 s open + 9 s close to try again, walk the SAME Cartesian goal again:
        # each fresh solve_ik starts from the configuration the arm actually
        # reached, so every leg only has to cover the remainder.
        ok2 = False
        tcp = None
        for leg in range(SEAT_LEGS):
            lab = ("%s-seat%d" % (tag, k + 1) if leg == 0 else
                   "%s-seat%d.%d" % (tag, k + 1, leg + 1))
            ok2, tcp = servo_to(goal, quat, lab, tol_m=SEAT_TOL_M, tries=1,
                                max_steps=SEAT_STEPS, settle_steps=4)
            cur = tcp_now()
            if cur is not None:
                resid = float(np.linalg.norm(np.asarray(cur, float) - goal))
            else:
                resid = None
            if ok2 or resid is None or resid <= SEAT_ACCEPT_M:
                break
            if HALT[0] or elapsed() > seat_deadline:
                break
            log("%s: seat%d still %.3f m short after leg %d - re-solving from "
                "the arm it reached" % (tag, k + 1, resid, leg + 1))
        cur = tcp_now()
        depth = None
        if cur is not None and hb:
            depth = float(hb.get("proj", 0.0)) - float(np.asarray(cur, float)[:2] @ fr["n"][:2])
        if ok2:
            log("%s: seat%d reached at %s (pinch %.3f m behind the handle front)"
                % (tag, k + 1, np.round(np.asarray(cur, float), 3).tolist(),
                   -1.0 if depth is None else depth))
        else:
            miss = None if cur is None else float(
                np.linalg.norm(np.asarray(cur, float) - goal))
            log("%s: seat%d short (miss %s, pinch %.3f m) - closing anyway"
                % (tag, k + 1, "n/a" if miss is None else "%.3f m" % miss,
                   -1.0 if depth is None else depth))
        save("t12_" + tag + "_seat")
        closed = call("close", close_gripper, ARM)
        inhand = call("inhand", check_object_in_hand, ARM)
        fingers = finger_state()
        RESULT.setdefault("grips", []).append(
            {"tag": tag, "attempt": k + 1, "close": closed, "inhand": inhand,
             "fingers": None if fingers is None else
             [round(fingers[0], 4), round(fingers[1], 4)],
             "seat": plan["seat"],
             "depth": None if depth is None else round(float(depth), 3)})
        log("%s: close_gripper=%s check_object_in_hand=%s fingers=%s"
            % (tag, closed, inhand, _fmt_pair(fingers)))

        def _react(state, hi_rad, asym_rad):
            # Runs INSIDE the pinch-gate effect scope: the verdict, the
            # decision and the immediate physical reaction.  close_gripper and
            # check_object_in_hand are recorded as evidence but are never
            # treated as proof of a pinch (close_gripper returns True when both
            # pads merely reach their empty closed limit, and
            # check_object_in_hand was True with fingers at [0.0, 0.0]).
            rec = RESULT["grips"][-1]
            rec["state"] = state
            rec["max_pad_rad"] = None if hi_rad is None else round(float(hi_rad), 5)
            rec["pad_asym_rad"] = None if asym_rad is None else round(float(asym_rad), 5)
            lo_meas = None if fingers is None else float(min(fingers))
            hi_meas = None if fingers is None else float(max(fingers))
            usable = (state == "bilateral_contact"
                      and hi_meas is not None
                      and hi_meas > APERTURE_MIN_RAD
                      and lo_meas is not None
                      and lo_meas < APERTURE_OPEN_RAD)
            why = "both pads stopped inside the bilateral band"
            if state == "bilateral_contact" and not usable:
                # The verdict and the aperture it was computed from are
                # re-checked here: a hand that never left its closed limit (or
                # its open limit) is not holding anything.
                why = ("the measured aperture %s contradicts the verdict"
                       % _fmt_pair(fingers))
                log("%s: %s - not pulling" % (tag, why))
                state = ("closed_empty" if (hi_meas is not None
                                            and hi_meas <= APERTURE_MIN_RAD)
                         else "open")
            if not usable and state in ("held", "marginal"):
                # Legacy control gate: reproduce the incumbent three-way label's
                # own acceptance rule ("held" pulls, "marginal" pulls unless one
                # pad never left its open limit or closed to zero).
                lo_l = None if fingers is None else float(min(fingers))
                hi_l = None if fingers is None else float(max(fingers))
                one_pad = (state == "marginal" and hi_l is not None
                           and (hi_l >= GRIP_OPEN_RAD or lo_l < 0.003))
                usable = not one_pad
                why = "the three-way label is %s%s" % (
                    state, ", one pad only" if one_pad else "")
                if one_pad:
                    state = "single_pad_contact"
            if usable:
                save("t12_" + tag + "_pinch%d" % (k + 1))
                log("%s: pinch %s - max %s rad, asym %s rad (%s) - this pinch "
                    "may pull"
                    % (tag, state,
                       "n/a" if hi_rad is None else "%.5f" % float(hi_rad),
                       "n/a" if asym_rad is None else "%.5f" % float(asym_rad),
                       why))
                return "pull"
            # Not a bilateral pinch: give the bar back before any pull.
            call("open", open_gripper, ARM)
            save("t12_" + tag + "_release%d" % (k + 1))
            return state

        GATE_CTX[0] = "%s-close%d" % (tag, k + 1)
        verdict = pinch_gate(fingers, _react)
        cls = verdict
        log("%s: pinch gate -> %s (close_gripper=%s, check_object_in_hand=%s)"
            % (tag, verdict, closed, inhand))
        if verdict == "pull":
            return True, plan, scene, "bilateral_contact"
        if verdict == "single_pad_contact":
            if k < 2 and elapsed() < seat_deadline - 12.0:
                log("%s: single-pad pinch %s - re-seating on the measured offset "
                    "instead of spending the pull phase on it"
                    % (tag, _fmt_pair(fingers)))
                RESULT["grips"][-1]["reaction"] = "reseat"
                continue
            log("%s: single-pad pinch and no room for another short seat" % tag)
            return False, plan, scene, "single_pad_contact"
        if verdict == "open":
            if k < 2 and elapsed() < seat_deadline - 22.0:
                log("%s: neither pad closed off its open limit - re-approaching "
                    "the pregrasp instead of pulling" % tag)
                RESULT["grips"][-1]["reaction"] = "reapproach"
                servo_to(plan["pre"], quat, "%s-pre%d" % (tag, k + 2),
                         tol_m=0.030, tries=1, max_steps=SEAT_STEPS)
                continue
            return False, plan, scene, "open"
        if verdict == "closed_empty":
            log("%s: both pads ran to their closed limit - no pinch; abandoning "
                "this grasp instead of pushing the door with a shut hand" % tag)
            RESULT["grips"][-1]["reaction"] = "abandon"
            return False, plan, scene, "closed_empty"
        log("%s: the pinch could not be evaluated (%s); not pulling"
            % (tag, verdict))
        return False, plan, scene, verdict
    log("%s: no bilateral pinch after %d close(s) (%s); keeping the budget"
        % (tag, k + 1, cls))
    return False, plan, scene, cls


def opening_measure(scene, plan, want_handle):
    """Best available opening estimate in degrees, plus hinge/radius evidence."""
    out = {"deg": None, "source": None, "handle_pt": None}
    body = scene.get("body")
    door = scene.get("door")
    ref = door if door is not None else body
    if ref is not None:
        zlo = float(np.percentile(ref["points"][:, 2], 5))
        zhi = float(np.percentile(ref["points"][:, 2], 95))
        gate = near_gate(ref, 0.50, (zlo - 0.05, zhi + 0.05), MIN_DOOR_POINTS,
                         1.20, "door")
        got = segment(DOOR_PROMPTS[:2], "measure:door", gate)
        if got is None:
            got = segment(DOOR_PROMPTS[:2], "measure:door-relaxed", gate,
                          min_score=0.05)
        if got is not None:
            fr = plane_frame(got["points"], plan["away"], min_pts=MIN_DOOR_POINTS)
            if fr is not None and abs(float(fr["n"] @ plan["away"])) > math.cos(math.radians(75)):
                t0, t1 = plan["t_init"], fr["t"]
                cr = float(t0[0] * t1[1] - t0[1] * t1[0])
                dt = float(t0[0] * t1[0] + t0[1] * t1[1])
                out["deg"] = math.degrees(math.atan2(abs(cr), abs(dt) + 1e-9))
                out["source"] = "door"
    if want_handle or out["deg"] is None:
        got = segment(HANDLE_PROMPTS[:3], "measure:handle",
                      near_gate(ref, 0.45, None, MIN_HANDLE_POINTS,
                                MAX_HANDLE_SPAN_M, "body"))
        if got is not None:
            hf = band_face(got["points"], plan["frame"], plan["face_proj"])
            if hf is not None and not hf.get("reject"):
                p = point_at(plan["frame"], hf["proj"], hf["tang"], hf["z"])
                out["handle_pt"] = p
                g = np.asarray(p, float) - np.asarray(plan["h0"], float)
                g_out = float(g @ plan["n_out"])
                g_lat = float(g @ plan["t_axis"])
                out["g_out"] = g_out
                out["g_lat"] = g_lat
                if g_out > 0.004:
                    phi = 2.0 * math.atan2(abs(g_lat), g_out)
                    out["handle_deg"] = math.degrees(phi)
                    out["radius"] = g_out / max(math.sin(phi), 1e-3)
                    if abs(g_lat) > 0.005:
                        out["hinge_sign"] = 1.0 if g_lat > 0.0 else -1.0
                    if out["deg"] is None or out["handle_deg"] > out["deg"]:
                        out["deg"] = out["handle_deg"]
                        out["source"] = "handle"
    log("measure: deg=%s src=%s g_out=%s g_lat=%s r=%s" %
        ("n/a" if out["deg"] is None else "%.1f" % out["deg"], out["source"],
         "n/a" if out.get("g_out") is None else "%+0.3f" % out["g_out"],
         "n/a" if out.get("g_lat") is None else "%+0.3f" % out["g_lat"],
         "n/a" if out.get("radius") is None else "%.2f" % out["radius"]))
    return out


def qmul(a, b):
    """Hamilton product of two XYZW quaternions."""
    ax, ay, az, aw = (float(v) for v in np.asarray(a, float).reshape(4))
    bx, by, bz, bw = (float(v) for v in np.asarray(b, float).reshape(4))
    out = np.array([aw * bx + ax * bw + ay * bz - az * by,
                    aw * by - ax * bz + ay * bw + az * bx,
                    aw * bz + ax * by - ay * bx + az * bw,
                    aw * bw - ax * bx - ay * by - az * bz], float)
    n = float(np.linalg.norm(out))
    return out / n if n > 1e-9 else np.array([0.0, 0.0, 0.0, 1.0])


def rot_z(q_xyzw, ang):
    """Rotate an XYZW quaternion by `ang` about the WORLD z axis."""
    q = np.asarray(q_xyzw, float).reshape(4)
    half = 0.5 * float(ang)
    return qmul(np.array([0.0, 0.0, math.sin(half), math.cos(half)]), q)


def base_step(dir_world, dist, label):
    """Translate the base `dist` metres along a WORLD horizontal direction.

    Returns the distance actually travelled along that direction (0.0 when the
    planner refused or the base did not move).  Used to keep the stand-off from
    a door that is swinging toward the robot: the direction is the door's own
    normal at the current opening, i.e. exactly the direction the handle
    travels, so the hand is dragged along the door's arc and not across it.
    """
    d = np.asarray(dir_world, float).reshape(3).copy()
    d[2] = 0.0
    n = float(np.linalg.norm(d))
    if not np.isfinite(n) or n < 1e-6 or dist <= 0.0:
        return 0.0
    d = d / n
    fresh_base()
    if BASE[0] is None or BASE[1] is None:
        return 0.0
    yaw = float(BASE[1])
    fwd = np.array([math.cos(yaw), math.sin(yaw)], float)
    lft = np.array([-math.sin(yaw), math.cos(yaw)], float)
    dxy = d[:2] * float(dist)
    before = np.asarray(BASE[0], float)[:2].copy()
    got = call(label + "-nav", navigate_relative,
               forward_m=float(dxy @ fwd), lateral_m=float(dxy @ lft),
               delta_yaw=0.0)
    fresh_base()
    if BASE[0] is None:
        return 0.0
    moved = np.asarray(BASE[0], float)[:2] - before
    along = float(moved @ d[:2])
    log("%s: navigate_relative ok=%s asked %.3f m along %s -> moved %.3f m"
        % (label, None if not isinstance(got, dict) else got.get("success"),
           float(dist), np.round(d[:2], 2).tolist(), along))
    return along


def pull_door(plan, banked, tag):
    """Drag the door open along the circle its own handle must follow.

    The handle of a hinged door moves on a circle about the hinge, in the door
    plane.  Once the pinch is seated the pinch centre IS the handle, so the
    next goal is placed ON that circle at a slightly larger opening instead of
    "one chord from wherever the TCP happens to be": a relative step re-uses
    the drifted, off-arc TCP every time, while an absolute arc point pulls the
    hand back onto the circle.  Because the circle is built through the TCP
    itself, an error in the radius only scales the commanded step, it never
    biases the hand off the arc.

    Two things a pinched door needs besides a correct arc:

    * the pinch has to TURN with the door - the handle bar rotates about the
      vertical axis inside the fingers, and a fixed wrist scrapes the bar out
      of the pads, so the commanded wrist yaw follows the measured opening;
    * the door face swings back toward the robot, and a bedside cabinet door
      on a 0.40 m stand-off reaches the Lift2 body (0.30 m tucked / 0.41 m
      with the arm out) at about 20 deg of opening.  Once the measured door
      plane gets that close the base is stepped back ALONG THE DOOR'S OWN
      NORMAL - the direction the handle itself travels - which keeps the
      stand-off, drags the door a little further open, and lets the pull go on
      with the arm in the same pose.
    """
    n_out = unit(plan["n_out"])
    t_axis = unit(plan["t_axis"])
    if n_out is None or t_axis is None:
        return banked
    z_hold = float(np.asarray(plan["aim"], float)[2])
    # Radius of the circle the HANDLE has to follow.  It was the handle-to-
    # panel-centre distance (0.16 m) before, but the hinge sits at the far
    # panel edge, ~0.34-0.40 m from a bedside-table door handle; using 0.16
    # made every commanded angle a fixed multiple too steep, so the pull
    # rotated toward the hinge long before the door had really moved.
    r = float(plan.get("radius0") or DEFAULT_RADIUS_M)
    r = min(max(r, MIN_RADIUS_M), MAX_RADIUS_M)
    hinge = plan.get("hinge0")
    if hinge is None:
        hinge = -1.0
    hinge = 1.0 if hinge > 0 else -1.0
    quat0 = plan.get("quat")
    quat0 = None if quat0 is None else np.asarray(quat0, float).reshape(4)
    lat_hist = []
    flips = 0
    best = float(banked.get("deg") or 0.0)
    steps = 0
    dry = 0
    stall = 0
    retreats = 0
    prev_best = float(banked.get("deg") or 0.0)
    grip = "unknown"
    last_adv = None            # last measured arm advance
    p_h = None                 # hinge point (world), fixed once the pull starts
    tgt_deg = None
    for step in range(MAX_PULL_STEPS):
        if HALT[0]:
            break
        if elapsed() > PULL_END_S:
            log("%s: pull phase budget spent" % tag)
            break
        cur = tcp_now()
        if cur is None:
            break
        if p_h is None:
            # The pinch centre is the handle and the hinge is r away along t.
            # Anchor the circle so the CURRENT tcp lies at the CURRENT
            # measured opening: a second attempt starts with the door
            # already partly open, and anchoring at angle 0 would put the
            # next goal a whole arc-length away (0.24 m on a recorded seed,
            # which failed IK and yanked the bar).
            phi0 = math.radians(max(best, 0.0))
            u0 = (-hinge * math.cos(phi0) * t_axis
                  + math.sin(phi0) * n_out)
            p_h = np.asarray(cur, float) - r * u0
            log("%s: arc origin %s hinge point %s (hinge %+0.0f, r %.2f m)"
                % (tag, np.round(cur, 3).tolist(), np.round(p_h, 3).tolist(),
                   hinge, r))
        phi_now = math.radians(max(best, 0.0))
        # ---- wrist follows the door ----------------------------------------
        quat_cmd = quat0
        if quat0 is not None and abs(best) > 2.0:
            quat_cmd = rot_z(quat0, -hinge * phi_now)
        # ---- keep the door's own swing clear of the robot body --------------
        if (retreats < MAX_RETREATS and steps >= 1
                and grip in RETREAT_GRIPS
                and elapsed() < PULL_END_S - 18.0):
            fresh_base()
            if BASE[0] is not None:
                base_xy = np.asarray(BASE[0], float)[:2]
                n_phi = math.cos(phi_now) * n_out + hinge * math.sin(phi_now) * t_axis
                clear = float(n_phi[:2] @ (base_xy - np.asarray(p_h, float)[:2]))
                reach = float(np.linalg.norm(np.asarray(cur, float)[:2] - base_xy))
                blocked = (last_adv is not None and last_adv < BLOCKED_ADV_M)
                if clear > 0.05 and (clear < DOOR_CLEAR_KEEP_M
                                     or reach < REACH_MIN_M or blocked):
                    if blocked and clear >= DOOR_CLEAR_KEEP_M and reach >= REACH_MIN_M:
                        log("%s: the arm pushed but the door did not move "
                            "(%.3f m) - stepping back along the door's "
                            "normal instead of grinding the bar"
                            % (tag, last_adv))
                    # step back far enough that one more arm bite cannot put
                    # the door face inside the chassis before the next check
                    want = min(RETREAT_M, max(RETREAT_MIN_M,
                                              DOOR_CLEAR_TARGET_M - clear))
                    log("%s: door face %.2f m from the base, hand %.2f m out "
                        "-> stepping back %.2f m along the door's own normal"
                        % (tag, clear, reach, want))
                    moved = base_step(n_phi, want, "%s-ret%d"
                                      % (tag, retreats + 1))
                    retreats += 1
                    if moved > 0.004:
                        # the base step has just opened the door, so the next
                        # iteration owes the arm a turn before another retreat
                        last_adv = None
                        dphi = moved / max(r, 0.06)
                        # the hand is carried with the base, so the door (and
                        # this arc) advance by the same angle
                        p_h = np.asarray(p_h, float)   # hinge point is fixed
                        best = max(best, math.degrees(phi_now + dphi))
                        prev_best = best
                        tgt_deg = None
                        tc = tcp_now()
                        if tc is not None:
                            cur = tc
                        log("%s: base moved %.3f m -> +%.1f deg (banked %.1f)"
                            % (tag, moved, math.degrees(dphi), best))
                    else:
                        log("%s: base step did not move; continuing the pull"
                            % tag)
        theta = math.radians(max(best, 0.0))
        bite = min(max(r * STEP_RAD, STEP_MIN_M), STEP_MAX_M) / max(r, 0.06)
        # the target may advance one bite past its own last value, but never
        # more than two bites past the MEASURED opening: a dropped measurement
        # then costs a little dead reckoning instead of letting the commanded
        # direction run away from the real door.
        prev = math.radians(tgt_deg) if tgt_deg is not None else theta
        nxt = min(prev + bite, theta + 1.25 * bite,
                  math.radians(PHI_TARGET_DEG))
        tgt_deg = math.degrees(nxt)
        u_r = (-hinge * math.cos(nxt) * t_axis) + math.sin(nxt) * n_out
        goal = np.asarray(p_h, float) + r * u_r
        goal[2] = max(z_hold, float(cur[2]) - MAX_VDZ_M)   # downward-only cap
        expected = float(np.linalg.norm(goal - cur))
        if expected > STEP_CAP_M:
            # never jump to the arc point: walk toward it.  A long command
            # tears the bar out of the pads and can fail IK outright.
            d = (np.asarray(goal, float) - np.asarray(cur, float))
            goal = np.asarray(cur, float) + d * (STEP_CAP_M / expected)
            log("%s-pull%d: arc point %.3f m away, capped to %.3f m"
                % (tag, step + 1, expected, STEP_CAP_M))
            expected = STEP_CAP_M
        log("%s-pull%d: measured %.1f deg -> arc goal %.1f deg, step %.3f m"
            % (tag, step + 1, best, math.degrees(nxt), expected))
        tcp_move(goal, plan["quat"] if quat_cmd is None else quat_cmd,
                 "%s-pull%d" % (tag, step + 1),
                 expected_m=expected, tol_m=0.020, max_steps=40, settle_steps=6,
                 legs=2, deadline=PULL_END_S)
        after = tcp_now()
        if after is None:
            break
        adv = float(np.linalg.norm(np.asarray(after, float)
                                   - np.asarray(cur, float)))
        steps += 1
        last_adv = adv
        prev_best = best
        m = opening_measure(SCENE, plan,
                            want_handle=(best < 12.0))
        if m["deg"] is not None:
            best = max(best, float(m["deg"]))
        if m.get("g_lat") is not None and abs(float(m["g_lat"])) > 0.004:
            lat_hist.append(float(m["g_lat"]))
            # The hinge prior is a geometric fact (the handle sits near the
            # door's free edge), so only overturn it while the door is still
            # nearly closed - that is when the handle band is still measured
            # in the frame it was built from - and only on repeated evidence.
            if len(lat_hist) >= 3 and flips < 1 and best < 15.0:
                mean_lat = float(np.mean(lat_hist[-3:]))
                if abs(mean_lat) > HINGE_FLIP_LAT_M and (mean_lat > 0) != (hinge > 0):
                    # the handle swung the other way: rebuild the hinge point
                    flips += 1
                    hinge = 1.0 if mean_lat > 0.0 else -1.0
                    p_h = np.asarray(cur, float) + hinge * r * t_axis
                    tgt_deg = None
                    log("%s: handle travelled %+.3f m laterally -> hinge side "
                        "%+0.0f, arc re-anchored" % (tag, mean_lat, hinge))
        if m.get("radius") is not None and float(m.get("g_out") or 0.0) > 0.010:
            # g_out/sin(phi) is exact when the handle cloud is trustworthy, but
            # a mis-segmented handle makes phi small and r explode, so only
            # accept a bounded correction of the front-face estimate.
            new_r = min(max(float(m["radius"]), MIN_RADIUS_M), MAX_RADIUS_M)
            if abs(new_r - r) > 0.02 and abs(new_r - r) < 0.16:
                log("%s: hinge radius %.2f -> %.2f m (handle geometry)"
                    % (tag, r, new_r))
                r = new_r
                p_h = np.asarray(after, float) + hinge * r * t_axis
        fingers = finger_state()

        def _react_pull(state, hi_rad, asym_rad):
            # Runs INSIDE the pinch-gate effect scope after a real pull step:
            # the retained pinch is re-read from the same two finger joints
            # (entries 16/17), so the same frozen verdict applies.
            RESULT.setdefault("pull_checks", []).append(
                {"tag": tag, "step": step + 1, "state": state,
                 "max_pad_rad": None if hi_rad is None else round(float(hi_rad), 5),
                 "pad_asym_rad": None if asym_rad is None else round(float(asym_rad), 5)})
            if state in ("bilateral_contact", "unevaluated", "held",
                         "marginal"):
                return state
            if state == "single_pad_contact":
                # A bar that has rotated inside the pads is still held: the
                # MEASURED aperture shows a part between them (both pads off
                # their limits) even though the two pad stops differ by more
                # than the bilateral band.  The recorded success pulled
                # through [0.00200, 0.01880] and [0.00441, 0.01280] rad; only
                # an aperture that is fully open or fully shut is a lost grip.
                hi_ok = hi_rad is not None and float(hi_rad) >= PULL_KEEP_RAD
                asym_ok = (asym_rad is not None
                           and float(asym_rad) <= PULL_KEEP_ASYM)
                if hi_ok and asym_ok:
                    RESULT.setdefault("pull_kept", []).append(
                        {"tag": tag, "step": step + 1, "state": state,
                         "max_pad_rad": round(float(hi_rad), 5),
                         "pad_asym_rad": round(float(asym_rad), 5)})
                    log("%s-pull%d: pinch is off-centre but still around the "
                        "bar (max %.5f rad, asym %.5f rad) - keeping the pull"
                        % (tag, step + 1, float(hi_rad), float(asym_rad)))
                    return "single_pad_keep"
            # The bar left the pads: give it back instead of dragging the door
            # with a hand that is no longer holding it.
            call("open", open_gripper, ARM)
            withdraw_pinch(plan, quat_cmd, "%s-drop%d" % (tag, step + 1))
            return state

        GATE_CTX[0] = "%s-pull%d" % (tag, step + 1)
        state = pinch_gate(fingers, _react_pull)
        if state != "unevaluated":
            grip = state
        log("%s-pull%d: banked=%.1f deg adv=%.3f hinge=%+0.0f r=%.2f pinch=%s "
            "fingers=%s" % (tag, step + 1, best, adv, hinge, r, state,
                            _fmt_pair(fingers)))
        if state not in ("bilateral_contact", "unevaluated", "held",
                         "marginal", "single_pad_keep"):
            log("%s: the pinch is %s after %d pull step(s) - the bar was given "
                "back and the %.1f deg already banked are kept"
                % (tag, state, step + 1, best))
            banked["grip_recover"] = state
            HANDLE_MEM[0] = None
            AIM_MEM[0] = None
            MEM_GUARD[0] = False
            break
        gain = max(best - prev_best, 0.0)
        # A step counts as movement only on MEASURED evidence: either the TCP
        # advanced or the measured opening grew.  No executor boolean is
        # consulted, and three dry steps - not two - are allowed so a truncated
        # executor is not cut off while it is still walking the hand along the
        # arc.
        dry = 0 if (adv >= 0.006 or gain >= 0.25 * math.degrees(bite)) else dry + 1
        stall = stall + 1 if gain < 0.35 * math.degrees(bite) else 0
        if (stall >= 2 and CFG.get("stall_retreat") and retreats < MAX_RETREATS
                and not HALT[0] and elapsed() < PULL_END_S - 22.0):
            # The hand is still commanded along the arc but the MEASURED
            # opening does not advance: the door face is being pressed into
            # the chassis instead of swinging.  Step the base back along the
            # door's own normal once and credit the travel the handle itself
            # must have made, instead of ending the pull with the door shut.
            n_stall = (math.cos(phi_now) * n_out
                       + hinge * math.sin(phi_now) * t_axis)
            moved = base_step(n_stall, RETREAT_M,
                              "%s-stallret%d" % (tag, retreats + 1))
            retreats += 1
            log("%s: opening stalled at %.1f deg - stepped the base back "
                "%.3f m along the door's own normal" % (tag, best, moved))
            if moved > 0.004:
                dphi = moved / max(r, 0.06)
                best = max(best, math.degrees(phi_now + dphi))
                prev_best = best
                tgt_deg = None
                cur2 = tcp_now()
                if cur2 is not None:
                    cur = cur2
            stall = 0
            dry = 0
            last_adv = None
            continue
        if stall >= 3:
            log("%s: door stopped turning (%.1f deg) while the hand was still "
                "asked to move - keeping the opening instead of dragging the "
                "pinch off the handle" % (tag, best))
            break
        if best >= PHI_TARGET_DEG:
            log("%s: door measured open (%.1f deg)" % (tag, best))
            break
        if dry >= 3:
            log("%s: TCP stopped advancing (blocked or slipping)" % tag)
            break
    if (CFG["hinge_retry"] and not HALT[0]
            and grip in ("bilateral_contact", "held", "marginal")
            and best < 5.0 and steps >= 1 and elapsed() < PULL_END_S - 15.0):
        # The arc's hinge side comes from a front-face span prior.  If the door
        # never turned while the hand advanced, that prior - not the pinch - may
        # be wrong: re-anchor the SAME circle on the other hinge side and try a
        # few steps before calling the door immovable.  This only runs where the
        # previous policy ended with no measured opening at all.
        hinge = -hinge
        tc = tcp_now()
        if tc is not None:
            p_h = np.asarray(tc, float) + hinge * r * t_axis
        log("%s: no measured opening after %d step(s) - re-anchoring the arc on "
            "the other hinge side (%+0.0f)" % (tag, steps, hinge))
        for _alt in range(3):
            if HALT[0] or elapsed() > PULL_END_S - 8.0:
                break
            cur = tcp_now()
            if cur is None:
                break
            phi = math.radians(max(best, 0.0))
            bite = min(max(r * STEP_RAD, STEP_MIN_M), STEP_MAX_M) / max(r, 0.06)
            nxt = min(phi + bite, math.radians(PHI_TARGET_DEG))
            u_r = (-hinge * math.cos(nxt) * t_axis) + math.sin(nxt) * n_out
            goal = np.asarray(p_h, float) + r * u_r
            goal[2] = max(z_hold, float(cur[2]) - MAX_VDZ_M)
            expected = float(np.linalg.norm(goal - cur))
            if expected > STEP_CAP_M:
                d = np.asarray(goal, float) - np.asarray(cur, float)
                goal = np.asarray(cur, float) + d * (STEP_CAP_M / max(expected, 1e-9))
                expected = STEP_CAP_M
            quat_alt = None if quat0 is None else rot_z(quat0, -hinge * nxt)
            tcp_move(goal, plan["quat"] if quat_alt is None else quat_alt,
                     "%s-alt%d" % (tag, _alt + 1), expected_m=max(expected, 0.010),
                     tol_m=0.020, max_steps=30, settle_steps=6)
            steps += 1
            m_alt = opening_measure(SCENE, plan, want_handle=True)
            if m_alt["deg"] is not None:
                best = max(best, float(m_alt["deg"]))
            log("%s-alt%d: banked=%.1f deg (hinge %+0.0f)"
                % (tag, _alt + 1, best, hinge))
            if best >= 5.0:
                break
        banked["hinge_retry"] = True
    banked["deg"] = max(float(banked.get("deg") or 0.0), best)
    banked["steps"] = int(banked.get("steps") or 0) + steps
    banked["grip"] = grip
    banked["hinge"] = float(hinge)
    banked["radius"] = float(r)
    banked["retreats"] = int(retreats)
    cur = tcp_now()
    banked["tcp"] = None if cur is None else np.round(cur, 3).tolist()
    return banked


def withdraw(plan, tag):
    call("open", open_gripper, ARM)
    if plan is None or HALT[0]:
        return
    cur = tcp_now()
    if cur is None:
        return
    back = np.asarray(cur, float) + np.asarray(plan["n_out"], float) * 0.06
    tcp_move(back, plan["quat"], tag + "-withdraw", expected_m=0.06, tol_m=0.05)


def withdraw_pinch(plan, quat, label, back_m=0.12):
    """Back the hand off the door face along the door's own normal.

    Used after a pinch has been rejected or lost: the next seat has to start
    from a view of the handle that the parked forearm does not occlude, and the
    jaws must not drag across the panel on the way out.
    """
    if plan is None or HALT[0]:
        return False
    cur = tcp_now()
    if cur is None:
        return False
    n = unit(plan.get("n_out") if plan.get("n_out") is not None else plan.get("frame", {}).get("n"))
    if n is None:
        return False
    if quat is None:
        quat = plan.get("quat")
    if quat is None:
        return False
    back = np.asarray(cur, float) + n * float(back_m)
    ok, _ = servo_to(back, quat, label, tol_m=0.035, tries=1,
                     max_steps=SEAT_STEPS, settle_steps=4)
    log("%s: back-off %.3f m along the door normal -> ok=%s"
        % (label, float(back_m), ok))
    return ok


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def run():
    log("task: %s" % TASK_TEXT)
    fresh_base()
    save("t12_initial")
    scene = observe_scene("pre")
    SCENE.update(scene)
    plan = make_plan(SCENE)
    RESULT["start_base"] = None if BASE[0] is None else np.round(BASE[0], 3).tolist()

    if elapsed() < DOCK_END_S:
        drove = dock(SCENE)
        log("dock executed=%s at %.1f s" % (drove, elapsed()))
        if drove:
            fresh_base()
            scene = merge(SCENE, observe_scene("post"))
            SCENE.update(scene)
            save("t12_docked")
            plan = make_plan(SCENE)
            if plan is not None:
                log("post-dock handle distance from base: %s" %
                    ("n/a" if BASE[0] is None else
                     "%.2f m" % float(np.linalg.norm(np.asarray(plan["aim"], float)[:2]
                                                    - np.asarray(BASE[0], float)[:2]))))
    else:
        log("dock phase budget spent before docking")

    banked = {"deg": 0.0, "steps": 0}
    BANKED[0] = banked
    for attempt in range(MAX_ATTEMPTS):
        if HALT[0]:
            break
        tag = "a%d" % (attempt + 1)
        if attempt > 0:
            forced = bool(banked.get("grip_recover"))
            banked.pop("grip_recover", None)
            retry_end = (PULL_END_S - 40.0
                         if (forced or float(banked.get("deg") or 0.0) < 5.0)
                         else RESEAT_END_S)
            if elapsed() > retry_end:
                log("skipping re-seat: %.1f s elapsed after %.1f deg banked "
                    "(pinch %s)" % (elapsed(), float(banked.get("deg") or 0.0),
                                    banked.get("grip")))
                break
            require_fresh = bool(CFG["fresh_view_reseat"]) and (
                forced or float(banked.get("deg") or 0.0) < 5.0)
            if require_fresh:
                # The handle band the last seat was built from is suspect (the
                # pinch was never bilateral, or the bar slid out of it), and the
                # hand is parked on the bar: rebuild the aim from a view taken
                # with the hand backed off, and do not reuse the memory.
                if plan is not None and not HALT[0]:
                    # Physically leave the seat before looking: a forearm parked
                    # over the handle occludes exactly the band the next seat is
                    # built from, and a failed close leaves the jaws there.
                    withdraw_pinch(plan, plan.get("quat"),
                                   "re%s-backoff" % tag)
                    RESULT["retry_backoff"] = True
                AIM_MEM[0] = None
                HANDLE_MEM[0] = None
                MEM_GUARD[0] = False
            else:
                # Nothing has been pulled yet, so the handle cannot have moved:
                # distrust a re-observed handle that jumps (the arm is parked on it).
                MEM_GUARD[0] = float(banked.get("deg") or 0.0) < 5.0
            scene = merge(SCENE, observe_scene("re" + tag))
            SCENE.update(scene)
            plan = make_plan(SCENE)
            if plan is None:
                break
            RESULT["retry_fresh"] = bool(require_fresh)
            if require_fresh and plan.get("mode") != "handle":
                log("re-seat: the fresh view gave no handle band (mode %s); "
                    "refusing to pull a pinch that is not on the handle"
                    % plan.get("mode"))
                break
            log("re-seat at %.1f s after %.1f deg banked (pinch %s, fresh=%s)"
                % (elapsed(), float(banked.get("deg") or 0.0),
                   banked.get("grip"), bool(require_fresh)))
        ok, plan, scene, grip = reach_and_grasp(SCENE, plan, tag)
        SCENE.update(scene)
        if not ok:
            log("%s: no grip (%s); keeping the remaining budget" % (tag, grip))
            continue
        banked = pull_door(plan, banked, tag)
        RESULT["banked_deg"] = float(banked["deg"])
        log("%s: banked opening %.1f deg over %d steps (grip after pull %s)"
            % (tag, float(banked["deg"]), int(banked.get("steps") or 0),
               banked.get("grip")))
        if float(banked["deg"]) >= 0.85 * PHI_TARGET_DEG:
            break

    held = banked.get("grip") in RETREAT_GRIPS
    if held:
        log("door still pinched (grip %s): keeping the grip so a released "
            "door cannot swing shut before the episode ends"
            % banked.get("grip"))
    elif not HALT[0] and elapsed() < HARD_END_S - 12:
        withdraw(plan, "end")
    if not HALT[0]:
        m = opening_measure(SCENE, plan, True) if plan is not None else {"deg": None}
        banked["deg"] = max(float(banked.get("deg") or 0.0),
                            float(m.get("deg") or 0.0))
        save("t12_final")
    RESULT["final_open_deg"] = float(banked.get("deg") or 0.0)
    RESULT["steps"] = int(banked.get("steps") or 0)
    RESULT["mode"] = None if plan is None else plan.get("mode")
    RESULT["hinge"] = banked.get("hinge")
    RESULT["radius"] = banked.get("radius")
    RESULT["halted"] = bool(HALT[0])
    RESULT["elapsed_s"] = round(elapsed(), 1)
    log("RESULT %s" % RESULT)


# ---------------------------------------------------------------------------
# entry point
# ---------------------------------------------------------------------------
def run_task(public, tools):
    """Bind the live public API and tool runtime, then run the episode.

    The public Lift2 operations and the tool runtime are handed in as
    arguments; they are not module globals.  Everything in this module reaches
    them only through PUB/TOOLS, and every generated-tool call goes through
    tools.effect(...) inside pinch_gate().
    """
    PUB[0] = public
    TOOLS[0] = tools
    # The module may be imported once and asked to run several episodes: reset
    # the clock and every piece of remembered geometry before each one.
    globals()["T0"] = time.time()
    HALT[0] = False
    BASE[0] = None
    BASE[1] = None
    SCENE.update({"support": None, "body": None, "door": None, "handle": None})
    HANDLE_MEM[0] = None
    AIM_MEM[0] = None
    MEM_GUARD[0] = False
    ORIGIN["t"] = None
    ORIGIN["n"] = None
    RESULT.clear()
    GATE_CTX[0] = None
    BANKED[0] = {"deg": 0.0, "steps": 0}
    try:
        run()
    except Exception as exc:
        text = repr(exc)
        if "ToolContextExpired" in text or "disabled after termination" in text:
            HALT[0] = True
        log("episode aborted: %s" % text)
    finally:
        log("RESULT %s" % RESULT)
    return RESULT

```

## trace_sources

[{"execution_id": "ef6dab796f306f6a8f2989d1f3b2a82d79e5a384e0a9def99cc453418756392b", "view_program_id": "fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d", "source_program_hash": "fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d", "record_id": "global:T01", "source_query": {"source": "sample:fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d"}}, {"execution_id": "c18e662f95235d5061975dcbdb6fbbf420f3d8c84a99a60ba638c8f38fb2bacf", "view_program_id": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "source_program_hash": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "record_id": "global:T02", "source_query": {"source": "sample:193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513"}}, {"execution_id": "3a3d1c91574f2f3c07836e2cff1feed26973b3d1dd9e67ab1b7ab54a572273ec", "view_program_id": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "source_program_hash": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "record_id": "global:T03", "source_query": {"source": "sample:193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513"}}, {"execution_id": "315f7434af08e44d017f8816c1c118cfa1eaf315a3c91b5d64d642e111c8faef", "view_program_id": "fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d", "source_program_hash": "fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d", "record_id": "global:T04", "source_query": {"source": "sample:fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d"}}, {"execution_id": "4328264f9d3d091a3903654047c4259f3d2ee5aa37835d4500011d4e8400b53a", "view_program_id": "76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca", "source_program_hash": "76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca", "record_id": "global:T05", "source_query": {"source": "sample:76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca"}}, {"execution_id": "3d565d8256c32c3bce49b8af34abb2cadbc48c96218a8e0c43a176beddfcb8fb", "view_program_id": "f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674", "source_program_hash": "f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674", "record_id": "global:T06", "source_query": {"source": "sample:f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674"}}, {"execution_id": "52b453c5cab7363d767e2b4558d2eb21b6ed5bd4ccceea447c660438716685bb", "view_program_id": "f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674", "source_program_hash": "f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674", "record_id": "global:T07", "source_query": {"source": "sample:f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674"}}, {"execution_id": "98bab19ddbc9b5b1deb46e3c2ffbc37429cea036c357565a7b15aad205e30f17", "view_program_id": "76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca", "source_program_hash": "76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca", "record_id": "global:T08", "source_query": {"source": "sample:76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca"}}, {"execution_id": "d526c26b85055fb3ef0f46164cd02a98df9328bc85a2785cd1599a2169bb7a2c", "view_program_id": "f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674", "source_program_hash": "f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674", "record_id": "global:T09", "source_query": {"source": "sample:f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674"}}, {"execution_id": "6f4b7a2a33b42c099cd884a847f3105abe79d849fcc13758b77a7034425e3450", "view_program_id": "76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca", "source_program_hash": "76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca", "record_id": "global:T10", "source_query": {"source": "sample:76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca"}}, {"execution_id": "33c226c0af290c030513d3f14b1e1cbf1e22ba04e707901f6a260b9fe63924ce", "view_program_id": "fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d", "source_program_hash": "fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d", "record_id": "global:T11", "source_query": {"source": "sample:fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d"}}, {"execution_id": "af3a01e690c6d063a45a69f7acd39ab6f6aa941440d51edbbb6b9fc2ebafc873", "view_program_id": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "source_program_hash": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "record_id": "global:T12", "source_query": {"source": "sample:193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513"}}, {"execution_id": "cdfa27e8f41dc288a0c50673c9553a5dd1550eb6acebe5486854f89135ba7dfa", "view_program_id": "76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca", "source_program_hash": "76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca", "record_id": "global:T13", "source_query": {"source": "sample:76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca"}}, {"execution_id": "8436c8a499327e391c1423a930b6f553e250e188ebd9643c1592038a99b1a891", "view_program_id": "fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d", "source_program_hash": "fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d", "record_id": "global:T14", "source_query": {"source": "sample:fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d"}}, {"execution_id": "0396d2ca1e56729f1753a1706966d6744da0f87ae3730d792235efbe9081cebf", "view_program_id": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "source_program_hash": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "record_id": "global:T15", "source_query": {"source": "sample:193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513"}}, {"execution_id": "e820d1f29b3b7aada81d919ee44108f281a26cf622730377d318abdc40ec6e11", "view_program_id": "f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674", "source_program_hash": "f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674", "record_id": "global:T16", "source_query": {"source": "sample:f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674"}}, {"execution_id": "367040b584f88dd060f76371eafc3d8a7928578f01ee90ccb60c8c1bd368aaa2", "view_program_id": "fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d", "source_program_hash": "fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d", "record_id": "global:T17", "source_query": {"source": "sample:fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d"}}, {"execution_id": "972f1e00bfbacc3ead27b88f89117f0f421a89a06c4739f4d01c945a22e534d8", "view_program_id": "76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca", "source_program_hash": "76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca", "record_id": "global:T18", "source_query": {"source": "sample:76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca"}}, {"execution_id": "006cc9ff01eb6b0380d450b7afd8976f31e688c10f0f5217df1a64dfaca44c0c", "view_program_id": "f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674", "source_program_hash": "f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674", "record_id": "global:T19", "source_query": {"source": "sample:f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674"}}, {"execution_id": "594ca09e04a0ee45958bf24775e061a7c14385b252d04896a00a4228ef3163c1", "view_program_id": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "source_program_hash": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "record_id": "global:T20", "source_query": {"source": "sample:193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513"}}, {"execution_id": "d10cda49cd6e9e3375c9ccdfe1add1e4e3a3e1e1e94ea6e8c923f9c1c1421ca5", "view_program_id": "76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca", "source_program_hash": "76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca", "record_id": "global:T21", "source_query": {"source": "sample:76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca"}}, {"execution_id": "69df337446801acdc32bfec2aa3790964b49f51955ae72f60dafe96b90dbfc11", "view_program_id": "fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d", "source_program_hash": "fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d", "record_id": "global:T22", "source_query": {"source": "sample:fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d"}}, {"execution_id": "7f60c910838351d40e1030b868ced262e3d258be7c66d21a917839900104dd8d", "view_program_id": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "source_program_hash": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "record_id": "global:T23", "source_query": {"source": "sample:193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513"}}, {"execution_id": "72a0f7ad282d6647d8b18d85fd22f187742446a9db7019878c12ad291fde9be3", "view_program_id": "f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674", "source_program_hash": "f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674", "record_id": "global:T24", "source_query": {"source": "sample:f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674"}}, {"execution_id": "fb920cff476caceeb112045db0ef3f8878cb15e62624a62bbe2b3977e673eb20", "view_program_id": "fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d", "source_program_hash": "fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d", "record_id": "global:T25", "source_query": {"source": "sample:fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d"}}, {"execution_id": "f0335bc949408002bebc493bfa6a6695e531d0d9f16eff4b47fef924eab05279", "view_program_id": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "source_program_hash": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "record_id": "global:T26", "source_query": {"source": "sample:193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513"}}, {"execution_id": "96b583a0e9606ca78a4c778e4c9120e12c1968c28d2a212436233babade54f55", "view_program_id": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "source_program_hash": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "record_id": "global:T27", "source_query": {"source": "sample:193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513"}}, {"execution_id": "7c188c62e270099ca57e6c67f1454749113381bb05e73a8b739a06821f080015", "view_program_id": "f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674", "source_program_hash": "f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674", "record_id": "global:T28", "source_query": {"source": "sample:f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674"}}, {"execution_id": "1e06ae43880b034048814f3b54d526aca75b3a9d380be65fa6995b6e29bf3f0e", "view_program_id": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "source_program_hash": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "record_id": "global:T29", "source_query": {"source": "sample:193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513"}}, {"execution_id": "b5969bf8761ad031b1998ddaab835800b6c6087698b56258231dcb45998d1c40", "view_program_id": "fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d", "source_program_hash": "fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d", "record_id": "global:T30", "source_query": {"source": "sample:fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d"}}, {"execution_id": "624ec26a166f4c28b0904d718074676229df14f40b1f0a320c1bf1f761e3d980", "view_program_id": "76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca", "source_program_hash": "76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca", "record_id": "global:T31", "source_query": {"source": "sample:76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca"}}, {"execution_id": "a06e181cea016a7780ffd8df64e955057c0f68581759a6fa0db41397cbb3cb4e", "view_program_id": "fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d", "source_program_hash": "fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d", "record_id": "global:T32", "source_query": {"source": "sample:fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d"}}, {"execution_id": "0d89ca1dcaf71562a3c8accae89925ebd1818b0fd06c99ada331383a3074d3a3", "view_program_id": "76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca", "source_program_hash": "76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca", "record_id": "global:T33", "source_query": {"source": "sample:76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca"}}, {"execution_id": "9bdc46457b6d029937e5be4a9a92cf48ae349c03c024c5c15253eece7d62c94f", "view_program_id": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "source_program_hash": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "record_id": "global:T34", "source_query": {"source": "sample:193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513"}}, {"execution_id": "1a91e5c4f0f5575153c45f2f9d96bc84993fc65d1fb2e0f9997a84eddfd58e2e", "view_program_id": "f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674", "source_program_hash": "f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674", "record_id": "global:T35", "source_query": {"source": "sample:f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674"}}, {"execution_id": "fcbc4c917b0d4281a9ab8c91d7edd7ba0bf6d4343463e39d4e2c7b1d02a834f0", "view_program_id": "f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674", "source_program_hash": "f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674", "record_id": "global:T36", "source_query": {"source": "sample:f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674"}}]

## sampled_programs

[{"source_program_hash": "fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d", "record_ids": ["global:T01", "global:T04", "global:T11", "global:T14", "global:T17", "global:T22", "global:T25", "global:T30", "global:T32"], "execution_ids": ["ef6dab796f306f6a8f2989d1f3b2a82d79e5a384e0a9def99cc453418756392b", "315f7434af08e44d017f8816c1c118cfa1eaf315a3c91b5d64d642e111c8faef", "33c226c0af290c030513d3f14b1e1cbf1e22ba04e707901f6a260b9fe63924ce", "8436c8a499327e391c1423a930b6f553e250e188ebd9643c1592038a99b1a891", "367040b584f88dd060f76371eafc3d8a7928578f01ee90ccb60c8c1bd368aaa2", "69df337446801acdc32bfec2aa3790964b49f51955ae72f60dafe96b90dbfc11", "fb920cff476caceeb112045db0ef3f8878cb15e62624a62bbe2b3977e673eb20", "b5969bf8761ad031b1998ddaab835800b6c6087698b56258231dcb45998d1c40", "a06e181cea016a7780ffd8df64e955057c0f68581759a6fa0db41397cbb3cb4e"], "view_program_ids": ["fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d"], "source_query": {"source": "sample:fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d"}}, {"source_program_hash": "193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "record_ids": ["global:T02", "global:T03", "global:T12", "global:T15", "global:T20", "global:T23", "global:T26", "global:T27", "global:T29", "global:T34"], "execution_ids": ["c18e662f95235d5061975dcbdb6fbbf420f3d8c84a99a60ba638c8f38fb2bacf", "3a3d1c91574f2f3c07836e2cff1feed26973b3d1dd9e67ab1b7ab54a572273ec", "af3a01e690c6d063a45a69f7acd39ab6f6aa941440d51edbbb6b9fc2ebafc873", "0396d2ca1e56729f1753a1706966d6744da0f87ae3730d792235efbe9081cebf", "594ca09e04a0ee45958bf24775e061a7c14385b252d04896a00a4228ef3163c1", "7f60c910838351d40e1030b868ced262e3d258be7c66d21a917839900104dd8d", "f0335bc949408002bebc493bfa6a6695e531d0d9f16eff4b47fef924eab05279", "96b583a0e9606ca78a4c778e4c9120e12c1968c28d2a212436233babade54f55", "1e06ae43880b034048814f3b54d526aca75b3a9d380be65fa6995b6e29bf3f0e", "9bdc46457b6d029937e5be4a9a92cf48ae349c03c024c5c15253eece7d62c94f"], "view_program_ids": ["193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513"], "source_query": {"source": "sample:193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513"}}, {"source_program_hash": "76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca", "record_ids": ["global:T05", "global:T08", "global:T10", "global:T13", "global:T18", "global:T21", "global:T31", "global:T33"], "execution_ids": ["4328264f9d3d091a3903654047c4259f3d2ee5aa37835d4500011d4e8400b53a", "98bab19ddbc9b5b1deb46e3c2ffbc37429cea036c357565a7b15aad205e30f17", "6f4b7a2a33b42c099cd884a847f3105abe79d849fcc13758b77a7034425e3450", "cdfa27e8f41dc288a0c50673c9553a5dd1550eb6acebe5486854f89135ba7dfa", "972f1e00bfbacc3ead27b88f89117f0f421a89a06c4739f4d01c945a22e534d8", "d10cda49cd6e9e3375c9ccdfe1add1e4e3a3e1e1e94ea6e8c923f9c1c1421ca5", "624ec26a166f4c28b0904d718074676229df14f40b1f0a320c1bf1f761e3d980", "0d89ca1dcaf71562a3c8accae89925ebd1818b0fd06c99ada331383a3074d3a3"], "view_program_ids": ["76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca"], "source_query": {"source": "sample:76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca"}}, {"source_program_hash": "f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674", "record_ids": ["global:T06", "global:T07", "global:T09", "global:T16", "global:T19", "global:T24", "global:T28", "global:T35", "global:T36"], "execution_ids": ["3d565d8256c32c3bce49b8af34abb2cadbc48c96218a8e0c43a176beddfcb8fb", "52b453c5cab7363d767e2b4558d2eb21b6ed5bd4ccceea447c660438716685bb", "d526c26b85055fb3ef0f46164cd02a98df9328bc85a2785cd1599a2169bb7a2c", "e820d1f29b3b7aada81d919ee44108f281a26cf622730377d318abdc40ec6e11", "006cc9ff01eb6b0380d450b7afd8976f31e688c10f0f5217df1a64dfaca44c0c", "72a0f7ad282d6647d8b18d85fd22f187742446a9db7019878c12ad291fde9be3", "7c188c62e270099ca57e6c67f1454749113381bb05e73a8b739a06821f080015", "1a91e5c4f0f5575153c45f2f9d96bc84993fc65d1fb2e0f9997a84eddfd58e2e", "fcbc4c917b0d4281a9ab8c91d7edd7ba0bf6d4343463e39d4e2c7b1d02a834f0"], "view_program_ids": ["f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674"], "source_query": {"source": "sample:f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674"}}]

## Available materials

{"available_sections": ["analysis_summary", "candidate_associations", "candidate_contracts", "coordinate_definitions", "deliverables", "feedback", "incumbent_sample_coverage", "objective", "pool_notes", "problem_summaries", "program", "program_results", "program_source", "record_binding", "record_summary", "results", "sampled_programs", "tools", "trace_sources"], "sources": ["incumbent", "program:policy.py", "runtime:ours_public_api.py", "runtime:prepare_0b4b6e380a811e75f6fe1895e0d7e7574af882829d330baab9d73816651404db.py", "runtime:public_codec.py", "runtime:runtime.py", "runtime:tool_0b4b6e380a811e75f6fe1895e0d7e7574af882829d330baab9d73816651404db.py", "runtime:validation.py", "trial_w01_p01", "sample:fc530f0fad9c4664c7bde62dba107f98ef9ff2dc850fe6e003fa2e97a700916d", "sample:193e933f9e135677660b3f7b1dd69b0d1a612610d1e17e7d433ef982d768f513", "sample:76206bcec88c6fe6aeda0ea948bad3f766bf87336df94d03d7477f7293e5e7ca", "sample:f31f2e69f1f46724d844a19f1ac8c50aef115d2e93af081e2294a964326b2674"], "query_types": ["sections", "tools", "records", "source"]}

## Deliver and check

["<program>/policy.py", "<program>/tool_requirements.json"]

{
  "reader": "packet_read({\"sections\": [\"tools\"]})",
  "tools": "packet_read({\"tools\":[\"EXACT_ALIAS\"]})",
  "source": "packet_read({\"source\":\"incumbent\"})",
  "self_test": "self_test({})",
  "integration": "context=tools.latest_observation()\nwith tools.effect(context) as scope:\n    value=scope.call(exact_alias) # or scope.call(exact_alias, inputs=declared_public_inputs)\n    # Consume normal/rejection by the frozen schema and output_handling.",
  "records": "packet_read({\"records\":[\"global:T01\"]})"
}

Final bytes pass Host self_test; submit and stop.

Use native packet_read for the current activity's issued stage guide or a concrete needed fact; combine related evidence when useful. If incomplete, call the returned next_query unchanged. source_version identifies the issued packet; version for pagination must equal export_version. Changing selectors, fields or summary/full view starts a fresh query without offset/version. Records return full selected L2, including ordinary values and L3 descriptions. Explicit record_assets with full reads only selected assets as text or verified files. Cases/materials keep their original summary/full semantics. An export is distinct from fully displaying it.

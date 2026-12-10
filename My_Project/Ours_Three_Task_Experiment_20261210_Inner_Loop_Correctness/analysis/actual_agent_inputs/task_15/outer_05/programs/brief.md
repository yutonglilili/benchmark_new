# A4 stage brief

Source version: 54365766aad2d0c2833c01b886831c7e509a2fa41a81b26b8574ec0453f1d771

Evaluation version: None

Registered content paths and diagnostic file locations are workspace relative, including inputs/. Recorded path strings inside public observations are data, not read grants. Case api=None for A3; A12 can resolve its own authorized references.

## objective

{"task": "Put the orange cup into the open cabinet.", "problem": null, "target": null}

## program

{"entry": {"program_id": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "file": "inputs/programs/71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0/policy.py", "inherited_aliases": {"trial_w01_p01": "1a99224f713d575153202f9aa6bf884114854d2d8e1c34be14e1c361315a4585"}}, "functions": [{"name": "log", "line": 86}, {"name": "elapsed", "line": 93}, {"name": "terminated", "line": 97}, {"name": "call", "line": 101}, {"name": "_api", "line": 122}, {"name": "get_env_observation", "line": 127}, {"name": "get_object_pose", "line": 131}, {"name": "get_robot_position", "line": 135}, {"name": "get_current_eef_pose", "line": 139}, {"name": "get_current_joint_positions", "line": 143}, {"name": "get_navigation_pose", "line": 147}, {"name": "navigate_to_pose", "line": 151}, {"name": "navigate_relative", "line": 155}, {"name": "sample_grasp_pose", "line": 159}, {"name": "grasp_object", "line": 163}, {"name": "check_object_in_hand", "line": 167}, {"name": "point_prompt_molmo", "line": 171}, {"name": "segment_sam3_point_prompt", "line": 175}, {"name": "segment_sam3_text_prompt", "line": 179}, {"name": "solve_ik", "line": 183}, {"name": "move_to_joint_positions", "line": 187}, {"name": "move_hand", "line": 191}, {"name": "move_lift", "line": 195}, {"name": "open_gripper", "line": 199}, {"name": "goto_home_joint_position", "line": 203}, {"name": "save_current_observation", "line": 207}, {"name": "get_room_context", "line": 211}, {"name": "get_robot_relative_eef_pose", "line": 215}, {"name": "get_sam3_mask", "line": 219}, {"name": "close_gripper", "line": 223}, {"name": "find_object_base_rotate", "line": 227}, {"name": "flat", "line": 236}, {"name": "arr3", "line": 252}, {"name": "finite_points", "line": 256}, {"name": "base_pose", "line": 274}, {"name": "base_axes", "line": 297}, {"name": "tcp_now", "line": 302}, {"name": "joints_now", "line": 315}, {"name": "xyzw_to_wxyz", "line": 321}, {"name": "to_base_xy", "line": 328}, {"name": "from_base", "line": 337}, {"name": "base_frame_xy", "line": 343}, {"name": "tcp_clear_of_self", "line": 349}, {"name": "support_top_z", "line": 363}, {"name": "pose_cloud", "line": 388}, {"name": "locate", "line": 427}, {"name": "best_mask", "line": 437}, {"name": "mask_locator", "line": 460}, {"name": "same_surface", "line": 516}, {"name": "go_to_pose", "line": 538}, {"name": "planned_dock", "line": 557}, {"name": "support_goal", "line": 576}, {"name": "face_down_quat", "line": 599}, {"name": "rank_grasps", "line": 611}, {"name": "fallback_grasp", "line": 657}, {"name": "grasp_verdict", "line": 673}, {"name": "verify_hold", "line": 680}, {"name": "_candidate_arrays", "line": 714}, {"name": "_down_component", "line": 739}, {"name": "_candidate_payload", "line": 748}, {"name": "_candidate_branch", "line": 773}, {"name": "_run_ranked", "line": 801}, {"name": "_fallback_attempt", "line": 823}, {"name": "attempt_grasp", "line": 838}, {"name": "step_ok", "line": 898}, {"name": "orientation_now", "line": 908}, {"name": "joint_rung", "line": 921}, {"name": "tcp_move", "line": 946}, {"name": "carry_to", "line": 972}, {"name": "lower_to", "line": 991}, {"name": "cabinet_geometry", "line": 1013}, {"name": "align_for_insert", "line": 1085}, {"name": "carry_insert", "line": 1138}, {"name": "verify_place", "line": 1237}, {"name": "lift_headroom", "line": 1273}, {"name": "small_base_align", "line": 1298}, {"name": "recovery_geom", "line": 1341}, {"name": "recovery_place", "line": 1360}, {"name": "recovery_drop", "line": 1433}, {"name": "_run", "line": 1457}, {"name": "run_task", "line": 1701}, {"name": "seat_lift", "line": 1764}, {"name": "refresh_cup", "line": 1786}, {"name": "refresh_cab", "line": 1811}, {"name": "_run_ranked_v2", "line": 1834}, {"name": "attempt_grasp_v2", "line": 1861}, {"name": "grasp_phase", "line": 1931}, {"name": "cup_model", "line": 1976}, {"name": "plan_heights", "line": 1994}, {"name": "payload_aware_align", "line": 2015}, {"name": "release_gate", "line": 2068}, {"name": "insert_and_release", "line": 2082}, {"name": "insert_and_release.preinsert_point", "line": 2102}, {"name": "verify_place_bounded", "line": 2233}, {"name": "payload_recovery", "line": 2271}, {"name": "prealign_to_cabinet", "line": 2305}, {"name": "_run", "line": 2353}, {"name": "run_task", "line": 2562}, {"name": "a4_cup_frame", "line": 2605}, {"name": "a4_axis_grasp", "line": 2639}, {"name": "grasp_phase", "line": 2680}], "inherited_aliases": {"trial_w01_p01": "1a99224f713d575153202f9aa6bf884114854d2d8e1c34be14e1c361315a4585"}}

## record_binding

{"packet_id": "2f498b5f337f60a6c6c95a2c8328ceba1054a68da72988b3003beb34e63d8968", "snapshot_id": "db11e663dc3ec69e7740084f18c3ec9295ea335aa91026e84fb03161c92ee08d", "scope": "global", "root": "inputs/rebuffer/global/", "manifest_sha256": "66456de2f188aa3577bfd66b18e0433b0073c75c4c457cb63f1bb17dc7fd22de"}

## record_summary

{"packet_id": "2f498b5f337f60a6c6c95a2c8328ceba1054a68da72988b3003beb34e63d8968", "snapshot_id": "db11e663dc3ec69e7740084f18c3ec9295ea335aa91026e84fb03161c92ee08d", "scope": "global", "schema_version": "ours-public-execution-v4-public-context", "layout_revision": "ours-three-level-records-v3-audit", "summary_revision": "program-usage-cohort-provenance-v1", "source_waves": ["162b867f5f2b546a77fac3a865a54fa21bd48aa8b1b965c2f477b8ab845770ae", "99b2f20e122b201de060b429cb5652a1091d6b696949d96c64b8574ad64d9bc9", "86eae1a31bf4877023547ced5bbaacbcbeb46d62d311a712a822e351dab2bad5"], "selected_execution_set_id": "31cc57fd46588113b37334adc92abf02c59f3587896054e66d9f7dc630f7f9d8", "sampled_records": {"denominator": 36, "executions": 36, "mean_progress": 0.3055555555555556, "mean_progress_exact": "11/36", "progress_missing_n": 0, "progress_present_n": 36, "success_n": 11, "task_outcomes": {"failure": 25, "success": 11}}, "history_records": {"coverage": "recent three waves, deduplicated by execution_id", "denominator": 180, "executions": 180, "mean_progress": 0.16111111111111112, "mean_progress_exact": "29/180", "progress_missing_n": 0, "progress_present_n": 180, "success_n": 29, "task_outcomes": {"failure": 151, "success": 29}}, "official_cohorts": [{"programs": [{"denominator": 12, "executions": 12, "fresh_execution_n": 0, "mean_progress": 0.25, "mean_progress_exact": "1/4", "program_id": "83a973024cca0a4510f75d10ddc59044562bad06937d581b749bbdd8bc637f22", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 12, "success_n": 3, "task_outcomes": {"failure": 9, "success": 3}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.0, "mean_progress_exact": "0", "program_id": "a4e3a6839c0fa587e7727a22158881cb6fb89eaf263e9c61ecac6931cc17f7f1", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 0, "task_outcomes": {"failure": 12}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.25, "mean_progress_exact": "1/4", "program_id": "c3387ce0bc50d2a77fb895662478e709ff6d97a7d9a881abae0285b0264e5ea9", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 3, "task_outcomes": {"failure": 9, "success": 3}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.3333333333333333, "mean_progress_exact": "1/3", "program_id": "e2c769ed9fd89c41b64b2db52bcac19bf86cc14c2644c3f3b63e8327fd7c95e5", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 4, "task_outcomes": {"failure": 8, "success": 4}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.16666666666666666, "mean_progress_exact": "1/6", "program_id": "e545195dfe8e82ab7f56e42bd826c9583c411e6ce46a8a3527ceec942f478664", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 2, "task_outcomes": {"failure": 10, "success": 2}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.0, "mean_progress_exact": "0", "program_id": "e76bc0959e75a92235611f4b87aed74f7a9b8cf0a9c246ded3df1ab70f2ffbf3", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 0, "task_outcomes": {"failure": 12}}], "wave_id": "162b867f5f2b546a77fac3a865a54fa21bd48aa8b1b965c2f477b8ab845770ae"}, {"programs": [{"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.0, "mean_progress_exact": "0", "program_id": "2a8d3c073036ff1abe50903ab55794acbeaebed3c47db5e1e6c9ee5c4dd1a2b7", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 0, "task_outcomes": {"failure": 12}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.08333333333333333, "mean_progress_exact": "1/12", "program_id": "6275262ef11ccf3c712415a96435934f7bfa7334de56fca3b329f3a48e6c8bb3", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 1, "task_outcomes": {"failure": 11, "success": 1}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.08333333333333333, "mean_progress_exact": "1/12", "program_id": "6944c9b217f78be20ed3b87c865e69b5408a12429b801f1786a42c95ac74184e", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 1, "task_outcomes": {"failure": 11, "success": 1}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.16666666666666666, "mean_progress_exact": "1/6", "program_id": "74212289d05d4cb22ec8eb633464be3130e8e02810bfa88f8b9406dfe35e64ca", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 2, "task_outcomes": {"failure": 10, "success": 2}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.16666666666666666, "mean_progress_exact": "1/6", "program_id": "a6ff8eb25cd92d8789a6a5e331385ef85adea43abb07ea88527e18207d692446", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 2, "task_outcomes": {"failure": 10, "success": 2}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 0, "mean_progress": 0.3333333333333333, "mean_progress_exact": "1/3", "program_id": "e2c769ed9fd89c41b64b2db52bcac19bf86cc14c2644c3f3b63e8327fd7c95e5", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 12, "success_n": 4, "task_outcomes": {"failure": 8, "success": 4}}], "wave_id": "99b2f20e122b201de060b429cb5652a1091d6b696949d96c64b8574ad64d9bc9"}, {"programs": [{"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.25, "mean_progress_exact": "1/4", "program_id": "3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 3, "task_outcomes": {"failure": 9, "success": 3}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.3333333333333333, "mean_progress_exact": "1/3", "program_id": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 4, "task_outcomes": {"failure": 8, "success": 4}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.25, "mean_progress_exact": "1/4", "program_id": "8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 3, "task_outcomes": {"failure": 9, "success": 3}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.08333333333333333, "mean_progress_exact": "1/12", "program_id": "b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 1, "task_outcomes": {"failure": 11, "success": 1}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 0, "mean_progress": 0.3333333333333333, "mean_progress_exact": "1/3", "program_id": "e2c769ed9fd89c41b64b2db52bcac19bf86cc14c2644c3f3b63e8327fd7c95e5", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 12, "success_n": 4, "task_outcomes": {"failure": 8, "success": 4}}], "wave_id": "86eae1a31bf4877023547ced5bbaacbcbeb46d62d311a712a822e351dab2bad5"}], "sampled_program_statistics": [{"coverage": "selected sample only", "executions": 9, "generated_tool_calls": 15, "record_ids": ["global:T06", "global:T07", "global:T09", "global:T10", "global:T17", "global:T18", "global:T26", "global:T31", "global:T35"], "source_program_hash": "3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07", "tools": [{"calls": 15, "execution_effect": {"joint_outcomes": {}, "known_coverage": null, "outcomes": {}, "requested": false, "status": "not_requested"}, "executions_with_calls": 9, "output_quality": {"joint_outcomes": {}, "known_coverage": 1.0, "outcomes": {"pass": 15}, "requested": true, "status": "observed"}, "query": {"records": ["global:T06:F01", "global:T06:F02", "global:T07:F01", "global:T07:F02", "global:T09:F01", "global:T10:F01", "global:T17:F01", "global:T18:F01", "global:T26:F01", "global:T26:F02", "global:T31:F01", "global:T31:F02", "global:T31:F03", "global:T31:F04", "global:T35:F01"]}, "runtime": {"attempted": 15, "statuses": {"returned": 15}}, "tool_version": "1a99224f713d575153202f9aa6bf884114854d2d8e1c34be14e1c361315a4585"}], "view_program_ids": ["3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07"]}, {"coverage": "selected sample only", "executions": 11, "generated_tool_calls": 16, "record_ids": ["global:T03", "global:T04", "global:T11", "global:T14", "global:T15", "global:T21", "global:T23", "global:T24", "global:T30", "global:T34", "global:T36"], "source_program_hash": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "tools": [{"calls": 16, "execution_effect": {"joint_outcomes": {}, "known_coverage": null, "outcomes": {}, "requested": false, "status": "not_requested"}, "executions_with_calls": 11, "output_quality": {"joint_outcomes": {}, "known_coverage": 1.0, "outcomes": {"pass": 16}, "requested": true, "status": "observed"}, "query": {"records": ["global:T03:F01", "global:T04:F01", "global:T04:F02", "global:T04:F03", "global:T11:F01", "global:T11:F02", "global:T14:F01", "global:T15:F01", "global:T21:F01", "global:T23:F01", "global:T24:F01", "global:T24:F02", "global:T30:F01", "global:T34:F01", "global:T34:F02", "global:T36:F01"]}, "runtime": {"attempted": 16, "statuses": {"returned": 16}}, "tool_version": "1a99224f713d575153202f9aa6bf884114854d2d8e1c34be14e1c361315a4585"}], "view_program_ids": ["71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0"]}, {"coverage": "selected sample only", "executions": 9, "generated_tool_calls": 14, "record_ids": ["global:T01", "global:T08", "global:T12", "global:T13", "global:T19", "global:T22", "global:T25", "global:T28", "global:T33"], "source_program_hash": "8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87", "tools": [{"calls": 14, "execution_effect": {"joint_outcomes": {}, "known_coverage": null, "outcomes": {}, "requested": false, "status": "not_requested"}, "executions_with_calls": 9, "output_quality": {"joint_outcomes": {}, "known_coverage": 1.0, "outcomes": {"pass": 14}, "requested": true, "status": "observed"}, "query": {"records": ["global:T01:F01", "global:T01:F02", "global:T08:F01", "global:T08:F02", "global:T08:F03", "global:T12:F01", "global:T13:F01", "global:T13:F02", "global:T19:F01", "global:T19:F02", "global:T22:F01", "global:T25:F01", "global:T28:F01", "global:T33:F01"]}, "runtime": {"attempted": 14, "statuses": {"returned": 14}}, "tool_version": "1a99224f713d575153202f9aa6bf884114854d2d8e1c34be14e1c361315a4585"}], "view_program_ids": ["8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87"]}, {"coverage": "selected sample only", "executions": 7, "generated_tool_calls": 0, "record_ids": ["global:T02", "global:T05", "global:T16", "global:T20", "global:T27", "global:T29", "global:T32"], "source_program_hash": "b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195", "tools": [], "view_program_ids": ["b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195"]}], "coverage": "Selected traces only; absence from this sample does not establish absence of calls.", "structure": "L1 batch facts; L2 traces/fragments/statistics; L3 explicit registered assets.", "statistics_query": {"records": ["global:statistics"]}}

## incumbent_sample_coverage

{"source_program_hash": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "status": "sampled"}

## analysis_summary

{"integration_note": "Zero problems: supported integration repair with sufficient existing capability; the two candidate reusable decisions remain blocked by missing independent cavity evidence.\n\nPrevious change and fresh result: the S14-published incumbent is 71bdad27 and it is sampled this round, so this is fresh evidence about the incumbent rather than a cached re-test: 4/12 (T03,T11,T15,T21), and six of its eleven sampled executions (T04,T14,T24,T30,T34,T36) secured a bilateral hold (grasp_object contact_at_grasp and contact_after_lift both true) yet ended at progress 0. Its only grasp-phase failure is T23 (three PREGRASP_PLANNING_FAILED, no hold). On the incumbent the dominant residual bottleneck is therefore post-grasp transport/insertion/hold maintenance, not candidate selection.\n\nEarliest unmet condition observed in those traces (measured, not predicted): the arm stops short of the commanded TCP goal and the policy releases anyway. T30: solve_ik succeeded four times, each following move_to_joint_positions returned False with measured TCP advancing only ~0.04-0.10 m, then open_gripper (call_211) was issued and check_object_in_hand later returned False (call_275). T36: open_gripper (call_189) followed by further moves and check_object_in_hand False. T14: solve_ik returned null twice, move_hand False twice, then move_to_joint_positions False and check_object_in_hand False (hold lost). Raw motion booleans still do not separate outcomes (successes T01,T03,T05,T13,T19 also record GRASP_EXECUTION_FAILED/PREGRASP_PLANNING_FAILED attempts and PAYLOAD_CONTACT_LOST navigation), while measured TCP/pose advance does, and the incumbent already computes it (tcp_move/joint_rung/step_ok/release_gate/verify_place_bounded). The residual defect is control flow: refusal paths fall through to release instead of gating on measured advance or escalating to re-observation/re-approach. That is A4 integration, not a new reusable decision.\n\nPool tool 1a99224f is again not the discriminator: all 45 sampled calls pass locally, consumer adoption was 44/45, and T04 adopted a pose that then produced a bilateral grasp and still ended at progress 0. Local ranking quality passes where the task fails; the single unknown (T08) is a missing-reference case, not a tool error.\n\nBlocked capability gaps (re-checked): (a) insertion/containment adjudication (inside the cavity vs jammed at the opening plane) and (b) insertion-corridor or docking-pose selection from the observed cabinet face. The authorized reference profiles expose only whole-entity conservative collider AABB, visual-vertex AABB, authored prim records, observed visible OBB/mask and joint opening angle/distance - no cabinet cavity/interior geometry. A label derived from the same segmented cabinet face the candidate would consume is not independent, and a proximity proxy would not establish placement. The same limit argues against a predictive will-this-target-advance revision of 1a99224f: the reachability-relevant collision scene is not in its declared public inputs, so such a critic would score a proxy rather than independent reachability truth.\n\nRemaining A4 work (no new tool required): gate release on measured advance toward the observed opening instead of on move return values; on a refused target re-observe or re-plan rather than repeating the same corridor; re-grasp after PAYLOAD_CONTACT_LOST; bound and actually run the post-release placement check; and require a placement precondition before open_gripper (T36 opens while the cup is still near the grasp pose). This zero-problem submission does not establish that the tool pool is sufficient.", "kind": "agent_judgment", "manifest_identity": "0001a051d5121b51fd77f62b9334b1ce7a6b2e95b5f07bdd656c3f3525858759", "problem_count": 0, "problem_ids": [], "source_file": "outputs/submission/problems.json", "source_stage": "outer_05/analysis"}

## candidate_associations

[]

## pool_notes

{"1a99224f713d575153202f9aa6bf884114854d2d8e1c34be14e1c361315a4585": "v=1a99224f713d575153202f9aa6bf884114854d2d8e1c34be14e1c361315a4585 (pool_tool_01, candidate_02), active, current_candidate=false; Q=manipulation, goal grasp_candidate_ranking, contract_hash 101687ece8e3918f6727390ad1930503c7c4ec2bfed0f92522ee86b30183d5c, epoch a85bafd2e741aaa79ae1af58e4724a8abead91bd029a60b233e9959bbc6c2060, task_15. Decision: retain the active version unchanged; add/remove/replace are empty because candidate_associations is empty (no new immutable candidate was offered this round) and no recorded evidence shows this version failing its declared output goal; its one unknown is a missing reference, not a tool error. This is pool maintenance judgment, not a success-rate admission gate. Host official maintenance statistics (authoritative; the earlier pool note's 89-call current wave / 170-call history is superseded and its counts are not reused): current wave 75 calls attempted / 75 returned; output_quality observed 75 pass + 0 unknown, known_coverage 1.0, observed pass rate 1.0 over known outcomes; execution_effect not_requested (no execution-effect check is declared), so no measured effect on picking, retention, wasted attempts or placement exists. Task outcomes in the same tool-linked scope, task_15: 14 success / 34 failure over 48 executions this wave. Deduplicated three-wave history: 223 attempted / 223 returned; output_quality 222 pass + 1 unknown (reason_code reference_unavailable, error_domain reference: cup_origin/cup_orientation/cup_collider missing at the same checkpoint call_142 because evidence_budget), known_coverage 0.995516, observed pass rate 1.0 over known outcomes; task_15 history 29 success / 127 failure over 156 executions. The current wave is contained in the history (counts are not additive). The 24 history executions outside the 156 tool-linked ones contain 0 successes (29-29), so they are unmatched non-tool executions, not a designed control; neither benefit nor harm is attributed. The single unknown establishes neither a pass nor a functional failure. Selected sample (36 executions, this wave: 3eb239a9, 71bdad27, 8651f6b0, b26b1e6b; coverage is selected-sample only, so absence is not proof): 45 pool calls attempted/returned, all 45 pass. b26b1e6b has 7 sampled executions and 0 recorded tool calls. Official cohort outcomes: 3eb239a9 3/12, 71bdad27 4/12 (this round's selected incumbent, and it is sampled this round), 8651f6b0 3/12, b26b1e6b 1/12, e2c769ed 4/12 reused. Consumer adoption observed in that sample (agent reading of trace fragments, not a Host counter): 44 of 45 calls were immediately followed by grasp_object executing exactly the selected pregrasp pose; 0 selection_index overrides were found; 1 call (T08 call_82) had no following grasp attempt in that trace. After the 44 adopted executions grasp_object returned success (contact_at_grasp and contact_after_lift true) 19 times and failed 25 times: GRASP_EXECUTION_FAILED 13, PREGRASP_PLANNING_FAILED 7, OBJECT_NOT_RETAINED_AFTER_LIFT 4, POSTGRASP_LIFT_FAILED 1. In 8 traces (T14,T18,T22,T25,T30,T34,T35,T36) the adopted selection produced a successful grasp yet the task still failed with progress 0, i.e. the failure lay after the grasp (consumer transport/insertion), outside this tool's declared output. T04's first and third selected poses (candidate_count 15 and 4) passed the local gate but grasp_object returned PREGRASP_PLANNING_FAILED with pregrasp_reached=false; T04's second selection (call_55, lateral offset 0.009 m, 0.028 m to the observed cloud) produced a successful grasp and the execution still ended at progress 0. A local pass is therefore not a reachability or retention guarantee: the tool's declared inputs carry no arm/cabinet collision model, so planner reachability of a ranked pose is a capability it does not measure. Contradiction retained: local ranking quality passes (75/75 this wave; 222/222 known in history) while task outcomes in the same tool-linked scope are 14/48 this wave and 29/156 in history; task failure alone does not prove tool failure. In the inspected sample the selected pose was executed as issued and the grasp itself succeeded in 19 attempts; the recorded failures are grasp-phase (execution/planning/retention) and post-grasp consumer integration. Earlier consumer-side observations are kept as historical scope only (prior-round A12/A5 notes and the supplied analysis_summary, kind=agent_judgment; its sample and program attributions differ from this maintenance sample, so its counts are not reused): PREGRASP_PLANNING_FAILED / GRASP_EXECUTION_FAILED / OBJECT_NOT_RETAINED_AFTER_LIFT, PAYLOAD_CONTACT_LOST during navigate_relative with transport continuing, unchecked False returns from move_to_joint_positions/move_hand/move_lift, open_gripper without a measured-advance release check, and re-grasp after PAYLOAD_CONTACT_LOST. These concern consumer planning/transport/release verification, not evidence that the ranking itself is wrong. Unmeasured: realized bilateral finger contact/straddle, grasp retention after lift as a function of ranking, the effect on wasted grasp attempts, the no_candidate rejection rate (the official counters do not report that branch; no rejection was seen in the 45 sampled calls, and sample absence is not a global rate), planner reachability of ranked poses, and comparative ranking against other ranking logic; there is no counterfactual control and feedback is null with no formal U_ref. Hypothesis (not observed fact): consumer-side repair (measured-advance gating before release, re-observe or re-sample after a rejected/unexecutable candidate, re-grasp after PAYLOAD_CONTACT_LOST, bounded post-release verification, checking motion return values) is more likely to convert these executions than changing the ranking; no new candidate was offered this round and no measured evidence establishes that hypothesis. No new usage/pass-rate/success-rate threshold is introduced."}

## program_results

{"e2c769ed9fd89c41b64b2db52bcac19bf86cc14c2644c3f3b63e8327fd7c95e5": {"executions": 12, "outcomes": {"success": 4, "failure": 8}}, "3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07": {"executions": 12, "outcomes": {"failure": 9, "success": 3}}, "b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195": {"executions": 12, "outcomes": {"failure": 11, "success": 1}}, "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0": {"executions": 12, "outcomes": {"failure": 8, "success": 4}}, "8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87": {"executions": 12, "outcomes": {"failure": 9, "success": 3}}}

## problem_summaries

[]

## candidate_contracts

[]

## coordinate_definitions

{"lift2_tcp": {"axes": {"+X": "approach", "+Y": "gripper opening/closing", "+Z": "binormal"}, "links": {"0": "left_gripper_center", "1": "right_gripper_center"}, "origin": "gripper_center", "pregrasp": {"orientation": "same as grasp", "position": "p_pregrasp = p_grasp - distance_m * R[:, 0]"}, "robot": "ARX Lift2", "rotation": "R maps TCP-local vectors to the reference frame declared by the interface.", "scope": "Lift2 physical TCP only; not raw grasp-model, camera or robot-base axes."}}

## tools

[{"alias": "trial_w01_p01", "version": "1a99224f713d575153202f9aa6bf884114854d2d8e1c34be14e1c361315a4585", "signature": "run(inputs)", "purpose": "candidate_02", "locked": false, "side_effect": null, "interface": {"Q": ["manipulation"], "input_delivery": "explicit", "input_description": "object_name: the text label the consumer passed to sample_grasp_pose (public, no identity claim). pregrasp_positions (K,3) and grasp_positions (K,3): world-frame Lift2 TCP gripper-centre positions in metres, K>=0, aligned index by index with the lists returned by sample_grasp_pose. pregrasp_quaternions_xyzw (K,4) and grasp_quaternions_xyzw (K,4): XYZW unit quaternions of the same world-frame TCP poses (Lift2 TCP: +X approach, +Y gripper opening/closing, +Z binormal). observed_cloud (N,3): the currently observed world-frame cup surface point cloud in metres taken from get_object_pose('orange cup')[3] of the current view; N=0 is legal and means no usable current surface observation was bound or returned (the sampler may still have produced geometric candidates). K=0 is legal and means sample_grasp_pose returned no candidate pair. No field carries negative-count or sentinel semantics; non-finite values are invalid input. Host transport metadata (capture stamp, camera frame, reference entity) is never part of this input.", "local_goals": [{"Q": "manipulation", "checker_id": "grasp_candidate_ranking", "checkpoint": "subject_output_available", "goal_id": "grasp_candidate_ranking", "goal_kind": "output_quality", "kind": "output_quality", "name": "grasp_candidate_ranking", "reference_ids": ["cup_origin", "cup_orientation", "cup_collider"], "references": ["cup_origin", "cup_orientation", "cup_collider"], "subject_role": "output", "target_binding": "context.target_entity"}], "objective": "Decide which aligned pregrasp/grasp pair, among the candidates that sample_grasp_pose returned for the named target in the current view, should be executed first (and in which order the rest should be retried), using only public observations. The consumer is the task program's grasp attempt loop: it spends a small, bounded number of grasp_object attempts per execution, so a ranking that prefers pairs whose gripper centre sits on the cup and whose closing axis straddles the cup wall changes how many attempts are wasted on free-space or rim-level grasps.", "output_description": "normal: selection_index is the 0-based index into the aligned candidate arrays that the consumer should pass to grasp_object as (pregrasp_positions[i], pregrasp_quaternions_xyzw[i]) and (grasp_positions[i], grasp_quaternions_xyzw[i]); ranking is a best-first permutation of the candidate indices that fixes the retry order after a failed attempt (it must contain every index of the aligned lists exactly once, and its first element must equal selection_index). rejection: status 'no_candidate' plus a nonempty reason, used when K=0 or when the current surface observation is too weak to ground any candidate; no candidate may be executed from a rejection. Indices are plain integers, not distances, so no unit or frame applies; candidate quality is expressed only through the ordering.", "output_handling": {"normal": "The consumer executes the pair at selection_index with grasp_object(pregrasp, grasp, object_name) and, after a failed attempt, retries the remaining indices in ranking order without re-sampling from the same view. If the critic reports ready=false the ranking is still usable as an ordering, but the consumer must not treat the selected pair as verified: it must re-observe (fresh get_object_pose / sample_grasp_pose) before spending another attempt, and it must never report the attempt as a grasp success on the strength of the index alone.", "rejection": "The consumer must execute no candidate from this view. It must re-observe or re-sample (or take its declared recovery branch) and must not count a rejection as a grasp attempt, an empty hand or a task success."}, "primary_Q": "manipulation", "primary_goal_ids": ["grasp_candidate_ranking"]}, "dependencies": [], "contract_query": {"tools": ["trial_w01_p01"]}}, {"alias": "check_object_in_hand", "version": "lift2.check_object_in_hand@1", "signature": "(arm: 'int' = 0) -> 'bool'", "purpose": "Return whether the selected gripper is commanded closed and has runtime retention bookkeeping or currently detected contact with a task object on at least one finger. The formal grasp_object path creates no retention attachment. True does not verify semantic identity, bilateral contact, stable holding or successful lifting; False means the reported condition is absent, not proof of an empty hand.", "locked": true, "side_effect": "read", "interface": {"returns": "bool: requires a closed gripper command and either runtime retention bookkeeping or currently detected contact between at least one finger and a task object. The formal grasp_object path creates no retention attachment. True does not verify stable holding, bilateral contact, semantic identity or object elevation; False is absence of the reported condition, not proof of an empty hand."}, "dependencies": ["contact_state"], "contract_query": {"tools": ["check_object_in_hand"]}}, {"alias": "close_gripper", "version": "lift2.close_gripper@1", "signature": "(arm: 'int' = 0) -> 'bool'", "purpose": "Command the selected gripper closed. Return True when current contact with a task object is detected or both fingers reach the empty closed position. This does not prove bilateral contact, stable holding or target identity. False means neither condition was observed; the close command remains active. Verify grasp retention during subsequent motion using public feedback.", "locked": true, "side_effect": "robot_motion", "interface": {"arm_default": 0, "maximum_steps": 32, "returns": "bool; true when current contact with a task object is detected or both fingers reach the empty closed position; does not prove bilateral contact, stable holding or target identity. False means neither condition was observed; the close command remains active"}, "dependencies": ["gripper"], "contract_query": {"tools": ["close_gripper"]}}, {"alias": "find_object_base_rotate", "version": "lift2.find_object_base_rotate@1", "signature": "(object_name: 'str') -> 'bool'", "purpose": "Search up to five base headings for a SAM3 text-prompt detection with score >0.1, stopping at the first reported detection. May reuse a positive or negative cached result within 0.03 m/5 degrees of the cached base pose without scanning. True is a model detection, not verified identity; False does not prove the object is absent.", "locked": true, "side_effect": "robot_motion", "interface": {"cache": "reuse positive or negative result while base translation is within 0.03 m and yaw within 5 degrees", "heading_offsets_degrees": [0, 72, 144, -144, -72], "returns": "bool for a SAM3 detection above the threshold, possibly cached; not verified semantic identity. False does not prove absence outside the scanned views or after scene changes.", "rotation_angular_speed_radians_per_second": 1.2, "sam_score_threshold": "strictly greater than 0.1", "scan_count": 5, "tracking_max_steps": "angular path length plus 12 settling steps, minimum 20"}, "dependencies": ["base_motion", "camera", "perception"], "contract_query": {"tools": ["find_object_base_rotate"]}}, {"alias": "get_current_eef_pose", "version": "lift2.get_current_eef_pose@1", "signature": "(arm: 'int' = 0) -> 'tuple[np.ndarray, np.ndarray]'", "purpose": "Return selected TCP world XYZ and XYZW quaternion.", "locked": true, "side_effect": "read", "interface": {"coordinate_ref": "lift2_tcp", "frame": "world", "quaternion": "xyzw", "reference_point": "gripper_center", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["tcp_state"], "contract_query": {"tools": ["get_current_eef_pose"]}}, {"alias": "get_current_joint_positions", "version": "lift2.get_current_joint_positions@1", "signature": "() -> 'np.ndarray'", "purpose": "Return the complete fixed-order 20D Lift2 joint state.", "locked": true, "side_effect": "read", "interface": {"index_ranges": "Zero-based Python slices: wheels [0:3], lift index 3, left arm (arm=0) [4:10], right arm (arm=1) [10:16], left fingers [16:18], right fingers [18:20]. Each arm occupies one contiguous six-joint block.", "joint_order": ["joint1", "joint2", "joint3", "joint4", "left_joint11", "left_joint12", "left_joint13", "left_joint14", "left_joint15", "left_joint16", "right_joint21", "right_joint22", "right_joint23", "right_joint24", "right_joint25", "right_joint26", "left_joint17", "left_joint18", "right_joint27", "right_joint28"], "returns": "complete 20D Lift2 articulation state in the joint_order below; solve_ik returns targets in this same order", "units": "joint4 (index 3) is a prismatic displacement in metres; all other entries are joint angles in radians. The first three entries are wheel-joint angles; use get_robot_position for the world base pose."}, "dependencies": ["joint_state"], "contract_query": {"tools": ["get_current_joint_positions"]}}, {"alias": "get_env_observation", "version": "lift2.get_env_observation@1", "signature": "() -> 'tuple[np.ndarray, np.ndarray]'", "purpose": "Return native 160x120 ego RGB and metric depth images in metres.", "locked": true, "side_effect": "read", "interface": {"returns": "ego uint8 RGB (120,160,3) and float32 metric depth (120,160); positive infinity is clipped to maximum finite depth"}, "dependencies": ["camera"], "contract_query": {"tools": ["get_env_observation"]}}, {"alias": "get_navigation_pose", "version": "lift2.get_navigation_pose@1", "signature": "(P_table: 'np.ndarray', P_object: 'np.ndarray') -> 'tuple[float, float, float]'", "purpose": "Inputs P_table and P_object must be segmented world-frame point clouds shaped (N, 3), obtained from get_object_pose(...)[3]; never pass the OBB center at [0]. Returns world-frame (x, y, yaw). It combines those point clouds and the Lift2 body model with the runtime occupancy-grid route planner: median object center and a 0.02 m docking search. It first tries the nearest convex-hull edge; for concave/partial supports it falls back to a bounded target-radial search over robot-facing, side, opposite, and diagonal approaches. Every returned pose is checked by navigate_to_pose's planar occupancy-grid planner within the 0.80 m search bounds. Arms and grippers are excluded; current free manipulation props are excluded from both environment occupancy and robot footprint, regardless of grasp state. Furniture, appliances, walls and articulated doors/drawers remain obstacles. Raises ValueError when neither search finds a footprint-free reachable pose within its 0.80 m search bounds. A returned pose does not verify arm reachability, manipulation success or full 3D clearance.", "locked": true, "side_effect": "read", "interface": {"behavior": "Use supplied public P_table/P_object clouds and chassis/torso footprint to propose docks on a0.02m support grid within0.80m. Full-map validation and paired execution use the same robot-only body scope. Free props are never added as obstacles or payload footprint. No arm reachability or full3D clearance guarantee.", "failure": "ValueError when neither the support-edge search nor the target-radial search finds a footprint-free reachable pose within its 0.80 m search bounds", "input_geometry": "Both arguments are segmented world-frame point clouds, each shaped (N,3), in metres.", "returns": "world x, y, yaw tuple"}, "dependencies": [], "contract_query": {"tools": ["get_navigation_pose"]}}, {"alias": "get_object_pose", "version": "lift2.get_object_pose@1", "signature": "(object_name: 'str', return_bbox_extent: 'bool' = False, min_score: 'float | None' = None, mask: 'np.ndarray | None' = None) -> 'tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray, Any] | tuple[None, None, None, None, None]'", "purpose": "Estimate visible segmented geometry from the current RGB-D view using SAM3 or the supplied mask. Returns (position, quaternion_wxyz, extent, points, obb): position is the world OBB center (3,), quaternion is WXYZ (4,), extent is (3,) only when return_bbox_extent=True, and points is the segmented world point cloud (N, 3). This partial-view OBB is not the physical object origin, center of mass or ground-truth orientation. A low-score detection returns five None values; no detections raises ValueError. Service/geometry errors propagate. For surfaces whose region you have checked in public images, min_score may be set within [0.05, 0.50]. To lift your own selected segmentation, call get_object_pose('label', mask=selected_mask). The binary mask must match the current RGB-D view; do not move between observing, segmenting and projecting. This uses public depth only, with no object truth query. Omit min_score when supplying mask.", "locked": true, "side_effect": "read", "interface": {"failure": "ValueError when there are no SAM3 detections, min_score is outside [0.05, 0.50], mask is not binary/current-sized, or mask and min_score are both supplied; RuntimeError for insufficient valid depth/inlier 3D points. Other service/geometry errors propagate. Only a below-threshold text detection returns five None values.", "frame": "world", "geometry_scope": "OBB and points describe the observed segmented surface after depth filtering, not physical object origin, center of mass, full extent or ground-truth orientation. A mask or model score does not verify semantic identity; the caller must ensure same-frame RGB/depth/mask alignment.", "low_score": "five None values", "mask": "Optional current-head-RGB-D boolean/binary mask, same image dimensions, projected with the normal depth/intrinsics/camera pose path. No text resegmentation or object truth. Caller must preserve frame alignment; omit min_score with mask.", "quaternion": "wxyz", "reference_point": "observed segmented surface OBB center", "return_geometry": "World position (3,), WXYZ quaternion (4,), optional extent (3,), world points (N,3), OBB. Lengths in metres.", "returns": "position, quaternion, optional OBB extent, filtered points, OBB", "units": "metres"}, "dependencies": ["camera", "perception"], "contract_query": {"tools": ["get_object_pose"]}}, {"alias": "get_robot_position", "version": "lift2.get_robot_position@1", "signature": "() -> 'tuple[np.ndarray, np.ndarray, np.ndarray]'", "purpose": "Return base world XYZ, its XYZW quaternion, and yaw in radians. The quaternion maps base-local vectors into world coordinates. Yaw is the base +X heading about world +Z; for a level base, base +X points along (cos(yaw), sin(yaw), 0) in world coordinates.", "locked": true, "side_effect": "read", "interface": {"frame": "world", "quaternion": "xyzw", "reference_point": "robot base; quaternion maps base-local vectors to world", "returns": "world position, base-local-to-world quaternion, yaw in radians; yaw is the base +X heading measured from world +X about world +Z; for a level base, base +X points along (cos(yaw), sin(yaw), 0) in world coordinates", "units": "metres and radians"}, "dependencies": ["base_state"], "contract_query": {"tools": ["get_robot_position"]}}, {"alias": "get_robot_relative_eef_pose", "version": "lift2.get_robot_relative_eef_pose@1", "signature": "(arm: 'int' = 0) -> 'tuple[np.ndarray, np.ndarray]'", "purpose": "Return selected base-relative TCP XYZ and XYZW quaternion.", "locked": true, "side_effect": "read", "interface": {"coordinate_ref": "lift2_tcp", "frame": "robot base", "quaternion": "xyzw", "reference_point": "gripper_center", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["tcp_state"], "contract_query": {"tools": ["get_robot_relative_eef_pose"]}}, {"alias": "get_room_context", "version": "lift2.get_room_context@1", "signature": "() -> 'dict'", "purpose": "Return the current semantic room (kitchen, living_room, dining_room, or bedroom), all named fixed destinations, and a saved floorplan image made from navigate_to_pose's 2 cm occupancy grid with the robot marked. The grid approximates scene geometry; it is not a live full-3D collision guarantee. This tool only observes. Read current_room, which can be None.", "locked": true, "side_effect": "read", "interface": {"behavior": "Observation only; uses the shared cached static navigation grid, refreshing configured movable-obstacle layers on map requests at new simulation steps. The image is a discretized occupancy representation, not exact physical geometry or a live full-3D scene guarantee.", "map_image_geometry": "The PNG is the occupancy grid flipped vertically and enlarged by an integer nearest-neighbor scale, with colored markers and a legend drawn over cells. With [W,H] = map_size_xy, scale = PNG_width/W = PNG_height/H. For zero-based PNG pixel (u,v), col = floor(u/scale), row = H-1-floor(v/scale). Its cell center in world metres is map_origin_world_xy + map_resolution_m * [col+0.5,row+0.5]. The resolution is metres per GRID CELL, not per enlarged PNG pixel. Use metadata from the same get_room_context result; the colored marker centroids are not calibration points, and annotations can cover occupancy pixels. The published implementation of rendering and grid/world conversion is inputs/public-source/robolab/core/navigation/agent_tool/occupancy_grid.py (OccupancyGrid.render_debug, world_to_grid, grid_to_world).", "result_fields": {"base_pose_world_xyyaw": "[x_m, y_m, yaw_rad]", "current_room": "room name or null", "destinations_world_xyyaw": "nested mapping {room_name: {point_name: [x_m, y_m, yaw_rad]}}. Outer keys are rooms, not individual destinations. Iterate each room's inner mapping for transfer/observation points; use room_name + '.' + point_name with get_room_navigation_route, or pass the inner pose directly to navigate_to_pose. Read actual names and coordinates from this result; do not assume every room has the same points.", "map_cache_hit": "bool", "map_image": "readable PNG file path", "map_origin_world_xy": "[x_m, y_m]", "map_resolution_m": "metres per cell", "map_size_xy": "[width_cells, height_cells]", "rooms": "available room names", "success": "bool"}, "returns": "current room (or null), 2 cm occupancy-map image with robot marker, base pose, and all fixed transfer/observation destinations", "rooms": ["kitchen", "living_room", "dining_room", "bedroom"], "scope": "Observation only: cached furniture/appliance/wall grid with live articulated-fixture overlay. Registered free manipulation props are excluded, held or released. No full3D clearance guarantee."}, "dependencies": ["base_state"], "contract_query": {"tools": ["get_room_context"]}}, {"alias": "get_room_navigation_route", "version": "lift2.get_room_navigation_route@1", "signature": "(destination: 'str') -> 'dict'", "purpose": "Plan a planar footprint/grid-checked route from the current base pose to a named fixed destination such as 'kitchen.transfer' or 'living_room.observation_1'. Returns the world-frame goal, route waypoints, distance, and route map but performs no motion. Pass a successful returned mapping directly to navigate_to_pose to execute it. Planning and execution use the chassis/torso, excluding arm/gripper projections and free manipulation props. Read success explicitly. The route does not prove completed navigation, future contact retention or full 3D clearance.", "locked": true, "side_effect": "read", "interface": {"behavior": "Plan a chassis/torso route over the shared2cm furniture/appliance/wall occupancy and8-bin room yaw lattice with continuous sweep validation. Jointed doors/drawers remain obstacles; free manipulation props are absent from occupancy and footprint. No motion. Matching state permits prepared-route reuse.", "destination": "room.point from get_room_context()['destinations_world_xyyaw']; a bare room name selects its transfer point, not all of that room's observation points", "failure_semantics": "FIXED_ROOM_DESTINATION_IN_COLLISION and NO_COLLISION_FREE_ROOM_ROUTE describe checks in the navigation model. A model route does not prove physical connectivity, full-3D collision freedom or completed navigation. Inspect success before consuming route fields.", "parameters": ["destination"], "result_fields": {"destination": "room.point", "destination_room": "room name", "failure_code": "FIXED_ROOM_DESTINATION_IN_COLLISION or NO_COLLISION_FREE_ROOM_ROUTE on failure", "goal_pose_world_xyyaw": "[x_m, y_m, yaw_rad]", "path_length_m": "float, on success", "route_id": "string, on success", "route_image": "readable PNG path, on success", "source_room": "room name or null", "success": "bool", "waypoints_world_xyyaw": "list of world [x_m,y_m,yaw_rad], on success"}, "returns": "route id, source/destination rooms, fixed world-frame goal, SE(2) waypoints, path length, and route-map image"}, "dependencies": ["base_state"], "contract_query": {"tools": ["get_room_navigation_route"]}}, {"alias": "get_sam3_mask", "version": "lift2.get_sam3_mask@1", "signature": "(object_name: 'str') -> 'np.integer'", "purpose": "Return the pixel count of the highest-score SAM3 mask.", "locked": true, "side_effect": "read", "interface": {"failure": "ValueError when no detection exists", "returns": "highest-score mask pixel count"}, "dependencies": ["camera", "perception"], "contract_query": {"tools": ["get_sam3_mask"]}}, {"alias": "goto_home_joint_position", "version": "lift2.goto_home_joint_position@1", "signature": "(arm: 'int' = 0, max_steps: 'int' = 300, settle_steps: 'int' = 10) -> 'bool'", "purpose": "Return the selected Lift2 arm to its configured initial joint pose. Base joints, shared lift, the other arm, and grippers are preserved.", "locked": true, "side_effect": "robot_motion", "interface": {"behavior": "restore the selected arm while preserving base, shared lift, other arm, and grippers", "returns": "bool indicating selected-arm joint-target completion within tolerance, not continued object holding or task completion"}, "dependencies": ["joint_execution"], "contract_query": {"tools": ["goto_home_joint_position"]}}, {"alias": "grasp_object", "version": "lift2.grasp_object@1", "signature": "(pregrasp_pose: 'tuple[np.ndarray, np.ndarray]', grasp_pose: 'tuple[np.ndarray, np.ndarray]', object_name: 'str', arm: 'int' = 0) -> 'dict[str, Any]'", "purpose": "Execute one explicitly selected pregrasp/grasp pose pair with the selected arm: open the gripper, use CuRobo with joint4 enabled to move to pregrasp, use fixed-lift IK for the short grasp approach, close the gripper, then automatically lift 10 cm along robot-base +Z using joint4 first so the closed arm configuration stays fixed; any distance beyond joint4 travel uses a CuRobo c-space arm plan. Return a result dictionary containing success, phase flags, object_name, failure_phase, and failure_code. success is True when pregrasp, grasp and lift motion criteria are met and the post-lift sample reports finger contact with a task object. This does not verify bilateral contact, the same object before/after lifting, object elevation, semantic identity or continued holding. object_retained aliases that contact sample; gripper_closed reports the close command, not measured finger closure. No synthetic attachment is created. The input object_name is a descriptive label; the returned name can instead be a contacted object's runtime identifier. Inspect phase flags, failure_phase/failure_code and subsequent public observations when deciding how to continue or recover.", "locked": true, "side_effect": "robot_motion", "interface": {"coordinate_ref": "lift2_tcp", "field_scope": {"contact_at_grasp/contact_after_lift": "contact reported at those respective samples, not continuous observations", "gripper_closed": "close command state, not measured finger aperture", "object_retained": "alias of contact_after_lift, not independently measured sustained retention", "retention_established": "false on the formal path; no synthetic attachment is created"}, "frame": "world", "object_name": "Input is a descriptive caller label, not a required private simulator ID. Returned value is the post-lift contacted-object identifier when available, then the close-phase identifier, then the input label; it is not a verified semantic identity.", "quaternion": "xyzw", "reference_point": "gripper_center", "returns": "Structured mapping for ordinary validation, IK, motion, gripper and contact-check failures, containing success, phase flags, sampled contact state, failure_phase, failure_code, error and exception_type. Cancellation, watchdog termination or process failure can interrupt the call instead of returning this mapping.", "stable_fields": ["success", "object_name", "arm", "pregrasp_reached", "grasp_reached", "gripper_closed", "contact_at_grasp", "contact_after_lift", "contact_mode_at_grasp", "contact_mode_after_lift", "object_retained", "postgrasp_lift_reached", "failure_phase", "failure_code", "error", "exception_type"], "success": "Boolean conjunction of pregrasp_reached, grasp_reached, postgrasp_lift_reached and contact_after_lift. Contact is a post-lift sample before final settling, not a continuous retention test. It does not require contact_at_grasp, bilateral contact, same-object identity across phases, measured object elevation or stable holding. The full-close target remains active until opened; the formal path creates no synthetic attachment.", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["lift2_ik", "joint_execution", "curobo_arm_planner", "trajectory_execution", "gripper"], "contract_query": {"tools": ["grasp_object"]}}, {"alias": "lift_arm", "version": "lift2.lift_arm@1", "signature": "(arm: 'int' = 0) -> 'bool'", "purpose": "Attempt a 10 cm TCP lift along robot-base +Z, preserving orientation: use joint4 travel first, then fixed-lift CuRobo arm c-space planning for any remainder. True reports robot-motion completion, not object elevation or stable holding; external scene obstacles are not checked by the arm planner.", "locked": true, "side_effect": "robot_motion", "interface": {"action": "attempt to move the selected TCP 0.10 m along robot-base +Z using joint4 first to preserve the closed arm configuration, then fixed-lift CuRobo c-space only for any remaining distance", "coordinate_ref": "lift2_tcp", "frame": "robot base (translation direction)", "reference_point": "gripper_center", "returns": "bool indicating robot-motion completion, not object elevation or stable holding; the arm planner does not check external scene obstacles", "units": "metres"}, "dependencies": ["base_state", "curobo_arm_planner", "tcp_state", "trajectory_execution"], "contract_query": {"tools": ["lift_arm"]}}, {"alias": "measure_surface_clearance", "version": "lift2.measure_surface_clearance@1", "signature": "(P_surface: 'np.ndarray', surface_kind: 'str' = 'tabletop_edge') -> 'dict'", "purpose": "Observation-only fine-docking primitive. Given a segmented world-frame surface point cloud P_surface shaped (N,3), report the signed clearance from its nearest XY boundary to the Lift2 chassis/torso collision footprint; arms and grippers are excluded. surface_kind is 'tabletop_edge' or 'vertical_front'. The tool does not move any joint and does not call a vision model. This estimate depends on the supplied partial surface and body model; it does not verify full-scene clearance or a safe next movement.", "locked": true, "side_effect": "read", "interface": {"behavior": "fit the nearest XY convex-hull boundary from the caller-supplied segmented world-frame point cloud and subtract the directional Lift2 chassis/torso collision extent; arms and grippers are excluded; perform no motion and invoke no perception service", "parameters": ["P_surface", "surface_kind"], "returns": "structured chassis/torso-to-surface clearance measurement in world coordinates", "scope": "Estimate from the supplied partial point cloud and chassis/torso footprint. Excludes arms, grippers, carried objects and unobserved scene surfaces; it does not certify a safe next motion.", "surface_kind_default": "tabletop_edge"}, "dependencies": ["base_state"], "contract_query": {"tools": ["measure_surface_clearance"]}}, {"alias": "move_hand", "version": "lift2.move_hand@1", "signature": "(target_pose: 'tuple[np.ndarray, np.ndarray]', arm: 'int' = 0, allow_lift: 'bool' = True) -> 'bool'", "purpose": "Collision-aware motion to a world XYZ/XYZW TCP target. By default CuRobo may coordinate joint4 with the selected arm while the base and other arm remain fixed; set allow_lift=False to lock joint4. Collision checks cover robot self-collision and joint limits only; external scene obstacles are ignored. True reports motion completion, not object retention or task success.", "locked": true, "side_effect": "robot_motion", "interface": {"allow_lift_default": true, "behavior": "CuRobo motion toward the requested Cartesian target over the selected arm and optionally joint4, followed by settling; non-commanded arm and mobile base remain fixed. Planning checks robot self-collision and joint limits only; external obstacles are ignored. True reports robot-motion completion, not object retention or task success.", "coordinate_ref": "lift2_tcp", "frame": "world", "quaternion": "xyzw", "reference_point": "gripper_center", "returns": "bool", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["curobo_arm_planner", "trajectory_execution"], "contract_query": {"tools": ["move_hand"]}}, {"alias": "move_lift", "version": "lift2.move_lift@1", "signature": "(target_position: 'float', max_steps: 'int' = 240) -> 'bool'", "purpose": "Move the shared dual-arm platform to an absolute joint4 position within [0.0, 0.46] meters. target_position is not a world Z coordinate or TCP/end-effector height. max_steps is a simulation control-step budget, not seconds. Returns True only when measured joint4 reaches the target within tolerance; otherwise False. Invalid or out-of-range values raise ValueError.", "locked": true, "side_effect": "robot_motion", "interface": {"behavior": "control the real shared joint4 platform within configured limits", "returns": "bool"}, "dependencies": ["lift_platform"], "contract_query": {"tools": ["move_lift"]}}, {"alias": "move_to_joint_positions", "version": "lift2.move_to_joint_positions@1", "signature": "(target_joint_positions: 'np.ndarray', max_steps: 'int' = 20, settle_steps: 'int' = 10) -> 'bool'", "purpose": "Directly execute the lift and arm entries of a complete 20D Lift2 joint target. Wheel changes are rejected and finger entries ignored. True reports joint-target completion within tolerance, not a collision-free path or continued object holding.", "locked": true, "side_effect": "robot_motion", "interface": {"constraints": "wheel-joint changes are rejected; gripper entries are ignored and the active open/close command is preserved; joint4 and both arms can be executed together from a complete solve_ik target", "joint_order": "Complete 20D target in the same order as get_current_joint_positions and solve_ik. Lift is index 3, left arm is [4:10], and right arm is [10:16]; both arm blocks are contiguous.", "max_steps_default": 20, "returns": "bool indicating joint-target completion within tolerance; no external-obstacle path planning or retained-object verification", "settle_steps_default": 10}, "dependencies": ["joint_execution"], "contract_query": {"tools": ["move_to_joint_positions"]}}, {"alias": "navigate_relative", "version": "lift2.navigate_relative@1", "signature": "(forward_m: 'float' = 0.0, lateral_m: 'float' = 0.0, delta_yaw: 'float' = 0.0, *, final_xy_tolerance: 'float' = 0.01, final_yaw_tolerance: 'float' = 0.05235987755982989) -> 'dict'", "purpose": "Attempt one bounded base adjustment in the robot's current local frame: +forward_m is forward, +lateral_m is left, and +delta_yaw turns left. Translation is limited to 1 m and yaw to 45 degrees per call. It uses the same full-scene 2 cm occupancy map and Lift2 footprint as navigate_to_pose, tries no fallback candidates, and reports success only within 0.01 m and 3 degrees by default. Optional final_xy_tolerance (0.002..0.01 m) and final_yaw_tolerance (0.25..3 degrees, in radians) can tighten the goal. Intermediate path is not guaranteed to be a hinge arc. Read the result's success field.", "locked": true, "side_effect": "robot_motion", "interface": {"behavior": "convert one robot-local delta to a world-frame goal, use the same full-scene 0.02 m occupancy map and current Lift2 footprint as navigate_to_pose, try exactly one goal with no fallback candidates, and report success only within 0.01 m and 3 degrees; optional keyword-only tolerances can only tighten endpoint acceptance within the documented bounds, and are passed unchanged to the same collision-checked runtime follower; no intermediate hinge-arc guarantee The shared furniture/appliance/wall map still excludes free manipulation props in every grasp state.", "bounds": {"absolute_delta_yaw_degrees": 45.0, "final_xy_tolerance_m": [0.002, 0.01], "final_yaw_tolerance_radians": [0.004363323129985824, 0.05235987755982989], "translation_m": 1.0}, "defaults": [0.0, 0.0, 0.0, 0.01, 0.05235987755982989], "parameters": ["forward_m", "lateral_m", "delta_yaw", "final_xy_tolerance", "final_yaw_tolerance"], "returns": "structured navigation mapping with final errors and underlying planner diagnostics; inspect the explicit success field"}, "dependencies": ["base_motion", "base_state"], "contract_query": {"tools": ["navigate_relative"]}}, {"alias": "navigate_to_pose", "version": "lift2.navigate_to_pose@1", "signature": "(pose_2d)", "purpose": "Navigate toward a requested world-frame (x, y, yaw) using five candidates: the requested goal followed by poses 10 cm left, right, back, and forward in its local frame. Each candidate route is checked once before execution by sweeping the selected current Lift2 body/full footprint over the furniture/appliance/wall obstacle grid, including articulated doors/drawers. Free manipulation props are excluded from both occupancy and robot footprint in every grasp state. Execution monitors bilateral contact; loss stops motion, refreshes state and returns PAYLOAD_CONTACT_LOST without another candidate. It performs no online collision replanning. Read the explicit success field, not bool(result). success=True only when the requested goal is reached within its tolerances. Grid/footprint checks are not full-3D or future collision guarantees. A reached nearby pose returns success=False and alternative_candidate_reached=True; inspect candidate_number, selected_candidate_pose, requested_goal_reached, movement_performed, and candidate_attempts, then let the calling agent decide what to do next.", "locked": true, "side_effect": "robot_motion", "interface": {"alternative_candidates": "a reached nearby candidate returns success=false, requested_goal_reached=false, and alternative_candidate_reached=true so the calling agent decides whether to continue", "behavior": "Try requested world XY-yaw then0.10m left/right/back/forward, planning and sweeping the selected body/full robot footprint over the shared furniture/appliance/wall grid. Free manipulation props never enter occupancy or robot footprint, held or released. Jointed doors/drawers remain live obstacles. Contact loss stops/brakes and aborts with PAYLOAD_CONTACT_LOST; no fallback after loss. Inspect explicit success.", "failure": "ALL_CANDIDATES_UNREACHABLE when all candidates fail planning; PAYLOAD_CONTACT_LOST explicitly aborts after loss of a previously verified bilateral payload contact, without trying another candidate.", "parameters": ["pose_2d"], "returns": "diagnostic mapping with strict requested-goal success, candidate_number 1-5, candidate_count, selected_candidate_pose, requested_goal_reached, alternative_candidate_reached, movement_performed, zero_motion_fallback, final_pose, and candidate_attempts; each candidate attempt contains its planned/executed/reached status"}, "dependencies": ["base_motion", "base_state"], "contract_query": {"tools": ["navigate_to_pose"]}}, {"alias": "open_gripper", "version": "lift2.open_gripper@1", "signature": "(arm: 'int' = 0) -> 'None'", "purpose": "Command the selected gripper open for a bounded control interval. When its prior command and measured aperture are already fully open, maintain opening and confirm it over three control steps; otherwise use the normal interval of up to 32 steps. Returns None, without confirming measured opening or object release.", "locked": true, "side_effect": "robot_motion", "interface": {"arm_default": 0, "behavior": "Command open for up to 32 simulation control steps. If the previous command was already fully open and both measured fingers meet the existing open threshold, maintain full opening without the half-open transition and finish after three stable confirmation steps. If confirmation fails, retain full opening for the original interval. Other commands retain their original transition and interval. None does not confirm measured opening or object release; use subsequent public feedback.", "maximum_steps": 32, "returns": "None"}, "dependencies": ["gripper"], "contract_query": {"tools": ["open_gripper"]}}, {"alias": "point_prompt_molmo", "version": "lift2.point_prompt_molmo@1", "signature": "(image: 'np.ndarray', text_prompt: 'str') -> 'dict[str, tuple[int | None, int | None]]'", "purpose": "Request Molmo's estimated pixel location for a described object; the optional coordinates do not verify identity or visibility.", "locked": true, "side_effect": "read", "interface": {"returns": "mapping from prompt to optional pixel coordinates", "scope": "Optional model-estimated image coordinates; do not treat these as verified identity, visibility or world geometry."}, "dependencies": ["perception"], "contract_query": {"tools": ["point_prompt_molmo"]}}, {"alias": "sample_grasp_pose", "version": "lift2.sample_grasp_pose@1", "signature": "(object_name: 'str', pregrasp_distance_m: 'float' = 0.06, graspnet_top_k: 'int' = 3, grasp_depth_adjustment_m: 'float' = 0.0) -> 'tuple[list[tuple[np.ndarray, np.ndarray]], list[tuple[np.ndarray, np.ndarray]]] | tuple[None, None]'", "purpose": "Call sample_grasp_pose(object_name, pregrasp_distance_m=0.06, graspnet_top_k=3, grasp_depth_adjustment_m=0.0). It returns (pregrasp_candidates, grasp_candidates), two aligned lists of world-frame Lift2 TCP (position, quaternion_xyzw) pairs. Up to graspnet_top_k direction-filtered, diverse GraspNet proposals come first; hard-rejected proposals are not backfilled. These are followed by a pregrasp-IK-screened subset of fourteen geometric templates when the planner supports screening: robot-relative 44-, 60-, and 72-degree front-down, object-OBB-width-aligned top-down, forward-horizontal, left-side, right-side, and two OBB-long-axis diagonal-down geometric candidates, then front-down, top-down, forward-horizontal, clearance left-side, and clearance right-side variants shifted 15 mm away from the camera to compensate single-view near-surface center bias; corrected side poses also add 20-25 mm of OBB-scaled table clearance. Standoff is bounded to 0.03-0.18 m, GraspNet top_k to 1-5, and the optional signed grasp-depth adjustment to -0.02 through +0.04 m along each candidate's approach axis. Select the same index from both lists before calling grasp_object. The normal CuRobo screen checks left-arm (arm=0) pregrasp IK with a requested 10 cm joint4 reserve. It does not validate the grasp pose, full approach/lift trajectory, external scene obstacles or physical grasp stability. Backends without that screen may return unscreened geometric proposals. Candidates rejected by the available screen are omitted, so indices are local; do not assume fixed negative indices. A low-score detection returns (None, None); no detections raises ValueError.", "locked": true, "side_effect": "read", "interface": {"coordinate_ref": "lift2_tcp", "failure": "ValueError when there are no SAM3 detections or arguments are out of bounds; service/geometry errors propagate. A below-threshold detection returns (None, None). No feasible pose candidates returns two empty lists.", "frame": "world", "grasp_depth_adjustment_bounds_m": [-0.02, 0.04], "graspnet_top_k_bounds": [1, 5], "low_score": "(None, None)", "no_graspnet_result": "geometric pose proposals, screened by available pregrasp IK support", "pregrasp_distance_bounds_m": [0.03, 0.18], "quaternion": "xyzw", "reference_point": "gripper_center", "returns": "aligned world-frame Lift2 TCP pregrasp and grasp lists; grasp_depth_adjustment_m applies a bounded signed translation along each candidate's physical approach axis before its pregrasp is computed; up to graspnet_top_k direction-filtered diverse GraspNet poses come first (hard-rejected poses are never backfilled), followed by a pregrasp-IK-screened subset (when supported by the planner) of fourteen geometric templates: robot-relative 44-, 60-, and 72-degree front-down approaches, object-OBB-width-aligned top-down, forward-horizontal, left-side, right-side, two OBB-long-axis diagonal-down approaches with width-aligned closing, visibility-centered front-down, visibility-centered object-OBB-width-aligned top-down, visibility-centered forward-horizontal, visibility-centered clearance left-side, and visibility-centered clearance right-side; known-infeasible templates are omitted, so every candidate index is local to the current observation and fixed negative indices must not be assumed; visibility-centered poses shift 15 mm horizontally away from the camera using only observed geometry, and clearance side poses add 20-25 mm of OBB-scaled table clearance; the caller selects one shared index", "screening_scope": "Normal CuRobo screening checks arm=0 pregrasp IK with joint4 enabled and a requested 0.10 m lift reserve. It does not check the grasp pose, complete approach/lift trajectory, external scene obstacles or stable holding. Backends without check_pose_ik may return unscreened geometric templates; these are proposals, not verified grasps.", "signature": "sample_grasp_pose(object_name, pregrasp_distance_m=0.06, graspnet_top_k=3, grasp_depth_adjustment_m=0.0)", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["camera", "perception"], "contract_query": {"tools": ["sample_grasp_pose"]}}, {"alias": "save_current_observation", "version": "lift2.save_current_observation@1", "signature": "(name: 'str') -> 'None'", "purpose": "Save the active head RGB observation as public evidence. In full mode an external view is also saved for the operator only; it is not a public robot observation. Returns None.", "locked": true, "side_effect": "artifact", "interface": {"artifacts": "<name>_rgb.png is saved in the public output directory; its path is printed and archived in Agent Evidence. The full-mode external view is an operator-only artifact, not a public observation.", "returns": "None"}, "dependencies": ["artifacts"], "contract_query": {"tools": ["save_current_observation"]}}, {"alias": "segment_sam3_point_prompt", "version": "lift2.segment_sam3_point_prompt@1", "signature": "(rgb: 'np.ndarray', point_coords: 'tuple[float, float]') -> 'list[dict[str, Any]]'", "purpose": "Return SAM3 candidate masks from one image point; masks and scores are model estimates, not verified object boundaries.", "locked": true, "side_effect": "read", "interface": {"debug_artifacts": "raw and mask-overlay images in diagnostic/full modes only", "returns": "SAM3 result list", "scope": "Masks and scores are model estimates, not verified object identities or exact physical boundaries."}, "dependencies": ["perception"], "contract_query": {"tools": ["segment_sam3_point_prompt"]}}, {"alias": "segment_sam3_text_prompt", "version": "lift2.segment_sam3_text_prompt@1", "signature": "(rgb: 'np.ndarray', text_prompt: 'str') -> 'list[dict[str, Any]]'", "purpose": "Return SAM3 candidate image masks and model scores for a text prompt; these do not verify object identity.", "locked": true, "side_effect": "read", "interface": {"debug_artifacts": "raw and mask-overlay images in diagnostic/full modes only", "returns": "SAM3 result list", "scope": "Masks and scores are model estimates, not verified object identities or exact physical boundaries."}, "dependencies": ["perception"], "contract_query": {"tools": ["segment_sam3_text_prompt"]}}, {"alias": "solve_ik", "version": "lift2.solve_ik@1", "signature": "(position: 'np.ndarray', quaternion_wxyz: 'np.ndarray', arm: 'int' = 0, offset_translation: 'np.ndarray | tuple[float, float, float]' = (0.0, 0.0, 0.0), include_lift: 'bool' = True) -> 'np.ndarray'", "purpose": "Solve one arm IK with current-state warm start and deterministic multi-start recovery, then return a complete 20D target. This is a read-only IK query: it does not plan a trajectory or move the robot. include_lift=True jointly solves the selected arm and joint4 while keeping the mobile base fixed.", "locked": true, "side_effect": "read", "interface": {"coordinate_ref": "lift2_tcp", "failure": "Solver/validation errors propagate as exceptions; unreachable targets are not represented by a documented None return. Inspect the recorded exception and IK diagnostics.", "frame": "world", "include_lift_default": true, "joint_order": "Same 20D order as get_current_joint_positions: wheels [0:3], lift index 3, left arm [4:10], right arm [10:16], fingers [16:20]. Pass the complete returned target to move_to_joint_positions; the selected arm and lift entries already contain the solution.", "offset_translation": "metres in the requested EEF frame; the world gripper-center goal is position - R(quaternion_wxyz) @ offset_translation, where R rotates from the requested EEF frame to world", "offset_translation_default": [0.0, 0.0, 0.0], "quaternion": "wxyz", "reference_point": "position specifies the requested EEF origin in world coordinates; it coincides with gripper_center only when offset_translation is zero", "returns": "complete joint target while preserving the mobile base, other arm, and grippers; joint4 is included by default and can be locked with include_lift=false", "scope": "A returned target is an IK result, not a planned collision-free trajectory or a grasp certificate.", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["lift2_ik"], "contract_query": {"tools": ["solve_ik"]}}, {"alias": "write_video", "version": "lift2.write_video@1", "signature": "(name: 'str') -> 'None'", "purpose": "Write available previously recorded RGB frames for streams enabled by the evaluation mode; this does not start a new recording. Ego and wrist videos are public; shoulder RGB and external views are operator-only. A saved video does not imply complete episode coverage.", "locked": true, "side_effect": "artifact", "interface": {"coverage": "Writes already recorded frames for available streams; does not start recording or guarantee continuous full-episode coverage.", "returns": "None", "streams": "Available public ego/left_wrist/right_wrist streams are saved in the public output directory with paths printed and archived in Agent Evidence. rgb is the shoulder camera; rgb and external_ego are operator-only streams saved under operator_videos."}, "dependencies": ["artifacts"], "contract_query": {"tools": ["write_video"]}}]

## program_source

{"program_id": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "complete": true, "files": {"program:policy.py": {"file": "inputs/programs/71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0/policy.py", "sha256": "2d19bfd2ad136ad637f40d5f8dbb0b2aa6fd5fd317ecd635b2cecab4358a8cc4"}}, "query": {"source": "incumbent"}}

### "program:policy.py"

```python
"""Lift2 policy: put the orange cup into the open cabinet.

Top-level phases (executed in order):

  0. observe, then localize the support / cup / cabinet with a prompt ladder plus
     geometric acceptance gates (see localize.md),
  1. planner-validated dock on the counter beside the cup, then re-observe and
     re-localize from the docked view (keep the pre-dock model when a fresh
     segmentation disagrees, see the re-segmentation gate),
  2. sample + rank grasp candidates by depth below the observed cup top and
     lateral offset, grasp with arm 0, verify the hold from public feedback,
  3. re-derive the cabinet's front-opening geometry from its world cloud and the
     current base pose, translate the base so the opening sits in front of the
     held cup, carry / insert horizontally through the front opening, lower onto
     the observed interior floor, release, withdraw,
  4. best-effort re-observation and a single RESULT log line.

Every tool call goes through `call`, which turns a tool error into evidence and
latches on "motion is disabled after termination".  All motion phases are
bounded in wall clock.  Nothing here assumes a seed-specific coordinate: every
pose is derived from a segmented world cloud plus the freshly read base pose.
"""

import math
import time

import numpy as np

try:  # SciPy is part of the deployed image; keep the import non-fatal.
    from scipy.spatial.transform import Rotation as Rot
except Exception:  # pragma: no cover
    Rot = None

T0 = time.time()
HALT = [False]
RESULT = False

# ---- runtime bindings supplied to run_task(public, tools) ------------------
PUBLIC = None
TOOLS = None
CANDIDATE_ALIAS = "trial_w01_p01"

# ---- wall-clock budget (seconds since program start) ------------------------
T_RETRY_LATEST_S = 115.0
T_GRASP_END_S = 175.0
T_CARRY_END_S = 250.0

# ---- round-3 recovery ------------------------------------------------------
# A second placement attempt that runs ONLY when the main pipeline ended with
# the episode still alive.  The recorded development evidence shows every
# rewarded trial ended the episode inside the main pipeline (a failed tilted
# pregrasp, a payload loss while the base drove toward the opening, or an
# insertion), so this block cannot take a reward away from those paths: where
# the episode terminated it is a no-op.  What it adds is (a) lift headroom from
# the shared prismatic joint4 (the main pipeline only ever used joint4 to
# descend) and (b) one more, deeper insertion with a looser joint guard.
T_RECOVERY_GRASP_LATEST_S = 135.0
T_RECOVERY_PLACE_LATEST_S = 205.0
T_RECOVERY_DROP_LATEST_S = 232.0
T_RECOVERY_END_S = 246.0
LIFT_MAX_M = 0.46
JOINT_GUARD = [1.0]

# ---- prompt ladders --------------------------------------------------------
CUP_PROMPTS = ("orange cup", "the orange cup", "small orange cup", "cup", "mug", "red cup")
CABINET_PROMPTS = ("open cabinet", "the open cabinet", "cabinet", "open box",
                   "wooden cabinet", "box")
SUPPORT_PROMPTS = ("kitchen counter", "counter", "countertop",
                   "white marble counter", "table")
# short ladder for a re-detection made while the gripper is at the object
RECHECK_PROMPTS = ("orange cup", "cup", "mug")

# ---- gate sizes (class-scale hypotheses, re-derive per instance) ------------
CUP_MAX_DIM_M = 0.16
CABINET_MAX_DIM_M = 0.95
MIN_CUP_POINTS = 18
MIN_CABINET_POINTS = 60
MIN_SUPPORT_POINTS = 150
SUPPORT_MIN_SPREAD_M = 0.05
SELF_REJECT_M = 0.24


# ===========================================================================
# logging / guards
# ===========================================================================
def log(msg):
    try:
        print("[%6.1f] %s" % (time.time() - T0, msg), flush=True)
    except Exception:
        pass


def elapsed():
    return time.time() - T0


def terminated():
    return bool(HALT[0])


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



# ===========================================================================
# public tool bindings
# ===========================================================================
def _api(name):
    if PUBLIC is None:
        raise RuntimeError("public API is not bound: " + name)
    return getattr(PUBLIC, name)

def get_env_observation(*a, **k):
    return _api("get_env_observation")(*a, **k)


def get_object_pose(*a, **k):
    return _api("get_object_pose")(*a, **k)


def get_robot_position(*a, **k):
    return _api("get_robot_position")(*a, **k)


def get_current_eef_pose(*a, **k):
    return _api("get_current_eef_pose")(*a, **k)


def get_current_joint_positions(*a, **k):
    return _api("get_current_joint_positions")(*a, **k)


def get_navigation_pose(*a, **k):
    return _api("get_navigation_pose")(*a, **k)


def navigate_to_pose(*a, **k):
    return _api("navigate_to_pose")(*a, **k)


def navigate_relative(*a, **k):
    return _api("navigate_relative")(*a, **k)


def sample_grasp_pose(*a, **k):
    return _api("sample_grasp_pose")(*a, **k)


def grasp_object(*a, **k):
    return _api("grasp_object")(*a, **k)


def check_object_in_hand(*a, **k):
    return _api("check_object_in_hand")(*a, **k)


def point_prompt_molmo(*a, **k):
    return _api("point_prompt_molmo")(*a, **k)


def segment_sam3_point_prompt(*a, **k):
    return _api("segment_sam3_point_prompt")(*a, **k)


def segment_sam3_text_prompt(*a, **k):
    return _api("segment_sam3_text_prompt")(*a, **k)


def solve_ik(*a, **k):
    return _api("solve_ik")(*a, **k)


def move_to_joint_positions(*a, **k):
    return _api("move_to_joint_positions")(*a, **k)


def move_hand(*a, **k):
    return _api("move_hand")(*a, **k)


def move_lift(*a, **k):
    return _api("move_lift")(*a, **k)


def open_gripper(*a, **k):
    return _api("open_gripper")(*a, **k)


def goto_home_joint_position(*a, **k):
    return _api("goto_home_joint_position")(*a, **k)


def save_current_observation(*a, **k):
    return _api("save_current_observation")(*a, **k)


def get_room_context(*a, **k):
    return _api("get_room_context")(*a, **k)


def get_robot_relative_eef_pose(*a, **k):
    return _api("get_robot_relative_eef_pose")(*a, **k)


def get_sam3_mask(*a, **k):
    return _api("get_sam3_mask")(*a, **k)


def close_gripper(*a, **k):
    return _api("close_gripper")(*a, **k)


def find_object_base_rotate(*a, **k):
    return _api("find_object_base_rotate")(*a, **k)




# ===========================================================================
# small geometry / state helpers (every one coerces its input)
# ===========================================================================
def flat(x, n=None):
    if x is None:
        return None
    try:
        out = np.asarray(x, dtype=float).reshape(-1)
    except Exception:
        return None
    if out.size == 0 or not np.all(np.isfinite(out)):
        return None
    if n is not None:
        if out.size < n:
            return None
        out = out[:n]
    return out


def arr3(x):
    return flat(x, 3)


def finite_points(points):
    if points is None:
        return None
    try:
        pts = np.asarray(points, dtype=float)
    except Exception:
        return None
    if pts.size == 0:
        return None
    if pts.ndim != 2 or pts.shape[1] < 3:
        if pts.size % 3 != 0:
            return None
        pts = pts.reshape(-1, 3)
    pts = pts[:, :3]
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    return pts if len(pts) else None


def base_pose():
    """(world base position (3,), yaw rad) or (None, None)."""
    out = call("base", get_robot_position)
    if not isinstance(out, (tuple, list)) or len(out) < 2:
        return None, None
    pos = arr3(out[0])
    if pos is None:
        return None, None
    yaw = None
    if len(out) >= 3:
        try:
            yaw = float(np.asarray(out[2], dtype=float).reshape(-1)[0])
        except Exception:
            yaw = None
    if yaw is None or not np.isfinite(yaw):
        q = flat(out[1], 4)
        if q is not None:
            yaw = 2.0 * math.atan2(float(q[2]), float(q[3]))
    if yaw is None or not np.isfinite(yaw):
        return None, None
    return pos, float(yaw)


def base_axes(yaw):
    return (np.array([math.cos(yaw), math.sin(yaw)]),
            np.array([-math.sin(yaw), math.cos(yaw)]))


def tcp_now(arm=0):
    """(TCP world position (3,), orientation xyzw) or (None, None)."""
    out = call("tcp%d" % arm, get_current_eef_pose, arm)
    if not isinstance(out, (tuple, list)) or len(out) < 2:
        return None, None
    pos = arr3(out[0])
    q = flat(out[1], 4)
    if q is not None:
        n = float(np.linalg.norm(q))
        q = q / n if n > 1e-6 else None
    return pos, q


def joints_now():
    out = call("joints", get_current_joint_positions)
    j = flat(out, 20)
    return j


def xyzw_to_wxyz(q):
    q = flat(q, 4)
    if q is None:
        return None
    return np.array([q[3], q[0], q[1], q[2]], dtype=float)


def to_base_xy(points_xy, base_xy, yaw):
    """World XY -> base frame (forward, lateral) arrays."""
    p = np.asarray(points_xy, dtype=float).reshape(-1, 2)
    b = np.asarray(base_xy, dtype=float).reshape(-1)[:2]
    xax, yax = base_axes(float(yaw))
    d = p - b.reshape(1, 2)
    return d @ xax, d @ yax


def from_base(base_xy, yaw, forward, lateral):
    b = np.asarray(base_xy, dtype=float).reshape(-1)[:2]
    xax, yax = base_axes(float(yaw))
    return b + float(forward) * xax + float(lateral) * yax


def base_frame_xy(point, base_xy, yaw):
    f, l = to_base_xy(np.asarray(point, dtype=float).reshape(-1)[:2].reshape(1, 2),
                      base_xy, yaw)
    return float(f[0]), float(l[0])


def tcp_clear_of_self(centre, radius=SELF_REJECT_M):
    c = arr3(centre)
    if c is None:
        return False
    for arm in (0, 1):
        p, _q = tcp_now(arm)
        if p is not None and float(np.linalg.norm(p - c)) <= radius:
            return False
    return True


# ===========================================================================
# perception
# ===========================================================================
def support_top_z(points, bin_m=0.005, min_fraction=0.12):
    """Modal plane height of a support cloud (never its max z)."""
    pts = finite_points(points)
    if pts is None or len(pts) < 30:
        return None
    z = pts[:, 2]
    if float(np.max(z) - np.min(z)) < 3.0 * bin_m:
        return None
    edges = np.arange(float(np.min(z)), float(np.max(z)) + bin_m, bin_m)
    if len(edges) < 3:
        return None
    count, edges = np.histogram(z, bins=edges)
    best = int(np.argmax(count))
    fraction = float(count[best]) / float(len(z))
    if fraction < min_fraction:
        return None
    sel = np.abs(z - 0.5 * (edges[best] + edges[best + 1])) <= 0.010
    if int(sel.sum()) < 20:
        return None
    plane = float(np.median(z[sel]))
    log("support plane z=%.3f m (%.0f%% of %d points, top %.3f)"
        % (plane, 100.0 * fraction, len(pts), float(np.max(z))))
    return plane


def pose_cloud(prompt, tag, max_dim=None, min_pts=20, min_spread=0.0,
               above_z=None, self_m=SELF_REJECT_M):
    """One gated detection -> dict, or None."""
    out = call(tag + ":" + prompt, get_object_pose, prompt, True)
    if not isinstance(out, (tuple, list)) or len(out) < 5 or out[0] is None:
        log("%s: %r below threshold" % (tag, prompt))
        return None
    pts = finite_points(out[3])
    if pts is None or len(pts) < min_pts:
        log("%s: %r -> %s points (need %d)"
            % (tag, prompt, None if pts is None else len(pts), min_pts))
        return None
    extent = flat(out[2], 3)
    if max_dim is not None and extent is not None and float(np.max(np.abs(extent))) > max_dim:
        log("%s: %r extent %s exceeds %.2f m (container-sized blob)"
            % (tag, prompt, np.round(extent, 3).tolist(), max_dim))
        return None
    centre = np.median(pts, axis=0)
    span = float(np.max(np.ptp(pts, axis=0)))
    if max_dim is not None and span > 2.2 * max_dim:
        log("%s: %r cloud span %.3f m is not object-sized" % (tag, prompt, span))
        return None
    if min_spread > 0.0 and float(np.max(np.std(pts[:, :2], axis=0))) < min_spread:
        log("%s: %r cloud is a planar sliver (spread too small)" % (tag, prompt))
        return None
    if above_z is not None and float(centre[2]) < float(above_z) + 0.02:
        log("%s: %r centre z %.3f is not above the support plane %.3f"
            % (tag, prompt, float(centre[2]), float(above_z)))
        return None
    if not tcp_clear_of_self(centre, self_m):
        log("%s: %r centre is at the robot's own gripper; rejected" % (tag, prompt))
        return None
    log("%s: %r accepted, %d points, centre %s, extent %s"
        % (tag, prompt, len(pts), np.round(centre, 3).tolist(),
           None if extent is None else np.round(extent, 3).tolist()))
    return {"prompt": prompt, "pts": pts, "centre": centre,
            "pos": arr3(out[0]), "extent": extent, "n": len(pts)}


def locate(prompts, tag, max_dim=None, min_pts=20, min_spread=0.0, above_z=None,
           self_m=SELF_REJECT_M):
    for prompt in prompts:
        got = pose_cloud(prompt, tag, max_dim, min_pts, min_spread, above_z, self_m)
        if got is not None:
            return got
    log("%s: no prompt in the ladder produced a usable cloud" % tag)
    return None


def best_mask(results, shape):
    if not isinstance(results, list) or not results:
        return None
    best = max(results, key=lambda r: float(r.get("score", 0.0) or 0.0))
    mask = best.get("mask")
    if mask is None:
        return None
    try:
        m = np.asarray(mask)
    except Exception:
        return None
    if m.ndim == 3:
        m = m[..., 0] if m.shape[-1] <= 4 else m[0]
    if shape is not None and m.shape != tuple(shape):
        try:
            import cv2
            m = cv2.resize(m.astype(np.uint8), (int(shape[1]), int(shape[0])),
                           interpolation=cv2.INTER_NEAREST)
        except Exception:
            return None
    return (m > 0.5)


def mask_locator(rgb, depth, label, point_prompts, text_prompts, tag,
                 max_dim=None, min_pts=20, above_z=None, self_m=SELF_REJECT_M):
    """Point-prompt -> mask -> get_object_pose(mask=...) fallback, same gates."""
    if rgb is None or depth is None:
        return None
    shape = np.asarray(depth).shape
    mask = None
    for prompt in point_prompts:
        pm = call(tag + ":molmo", point_prompt_molmo, rgb, prompt)
        point = None
        if isinstance(pm, dict):
            for _k, v in pm.items():
                try:
                    u, vv = v
                except Exception:
                    continue
                if u is not None and vv is not None:
                    point = (float(u), float(vv))
                    break
        if point is None:
            continue
        mask = best_mask(call(tag + ":sam3", segment_sam3_point_prompt, rgb, point), shape)
        if mask is not None:
            log("%s: point prompt %r at %s produced a mask (%d px)"
                % (tag, prompt, point, int(mask.sum())))
            break
    if mask is None:
        for prompt in text_prompts:
            mask = best_mask(call(tag + ":sam3t", segment_sam3_text_prompt, rgb, prompt), shape)
            if mask is not None:
                log("%s: text prompt %r produced a mask (%d px)"
                    % (tag, prompt, int(mask.sum())))
                break
    if mask is None or int(mask.sum()) < 8:
        log("%s: no usable mask from the point/text fallback" % tag)
        return None
    out = call(tag + ":pose", get_object_pose, label, True, None, mask)
    if not isinstance(out, (tuple, list)) or len(out) < 5 or out[0] is None:
        return None
    pts = finite_points(out[3])
    if pts is None or len(pts) < min_pts:
        return None
    extent = flat(out[2], 3)
    if max_dim is not None and extent is not None and float(np.max(np.abs(extent))) > max_dim:
        return None
    centre = np.median(pts, axis=0)
    if above_z is not None and float(centre[2]) < float(above_z) + 0.02:
        return None
    if not tcp_clear_of_self(centre, self_m):
        return None
    log("%s: mask cloud accepted, %d points, centre %s"
        % (tag, len(pts), np.round(centre, 3).tolist()))
    return {"prompt": label, "pts": pts, "centre": centre,
            "pos": arr3(out[0]), "extent": extent, "n": len(pts)}


def same_surface(fresh, ref, span_frac=0.60, dz_max=0.25):
    """Is a re-segmentation the object we already modelled?"""
    if fresh is None:
        return False
    if ref is None:
        return True
    s_f = float(np.max(np.ptp(fresh["pts"], axis=0)))
    s_r = float(np.max(np.ptp(ref["pts"], axis=0)))
    dz = abs(float(fresh["centre"][2]) - float(ref["centre"][2]))
    if s_r > 1e-3 and abs(s_f - s_r) / s_r > span_frac:
        log("re-segmentation: span %.2f -> %.2f m (reject, keep the earlier model)"
            % (s_r, s_f))
        return False
    if dz > dz_max:
        log("re-segmentation: height moved %.2f m (reject, keep the earlier model)" % dz)
        return False
    return True


# ===========================================================================
# navigation
# ===========================================================================
def go_to_pose(goal, label):
    if goal is None:
        log("%s: no goal" % label)
        return False
    g = flat(goal, 3)
    if g is None:
        log("%s: unreadable goal" % label)
        return False
    res = call(label, navigate_to_pose, (float(g[0]), float(g[1]), float(g[2])))
    if not isinstance(res, dict):
        return bool(res)
    ok = bool(res.get("success"))
    alt = bool(res.get("alternative_candidate_reached"))
    log("%s: success=%s alt=%s candidate=%s failure=%s final=%s shortfall=%s"
        % (label, ok, alt, res.get("candidate_number"), res.get("failure_code"),
           res.get("final_pose"), res.get("distance_from_requested_goal_m")))
    return ok or alt


def planned_dock(support_pts, target_pts, label):
    if support_pts is None or target_pts is None:
        return None
    pose = call(label, get_navigation_pose,
                np.asarray(support_pts, dtype=float),
                np.asarray(target_pts, dtype=float))
    g = flat(pose, 3)
    if g is None:
        return None
    sup = np.asarray(support_pts, dtype=float).reshape(-1, 3)
    dist = float(np.min(np.linalg.norm(sup[:, :2] - g[:2].reshape(1, 2), axis=1)))
    log("%s: planner dock %s, %.3f m from the nearest support point"
        % (label, np.round(g, 3).tolist(), dist))
    if dist > 1.6:
        log("%s: planner pose is not beside the segmented support; rejected" % label)
        return None
    return (float(g[0]), float(g[1]), float(g[2]))


def support_goal(support_pts, standoff=0.60):
    """Support-only dock rung: one standoff out from the base-side support edge."""
    pts = finite_points(support_pts)
    base, yaw = base_pose()
    if pts is None or base is None:
        return None
    top = pts[pts[:, 2] >= float(np.max(pts[:, 2])) - 0.15]
    if len(top) < 10:
        top = pts
    f, l = to_base_xy(top[:, :2], base, yaw)
    f_near = float(np.percentile(f, 5.0))
    l_c = float(np.percentile(l, 50.0))
    goal_f = f_near - float(standoff)
    xy = from_base(base, yaw, goal_f, l_c)
    goal = (float(xy[0]), float(xy[1]), float(yaw))
    log("support-only dock %s (base-frame forward %.2f, lateral %+.2f)"
        % (np.round(goal, 3).tolist(), goal_f, l_c))
    return goal


# ===========================================================================
# grasping
# ===========================================================================
def face_down_quat():
    """TCP orientation with the approach axis (+X) pointing down (xyzw)."""
    if Rot is None:
        return None
    rot = np.array([[0.0, 0.0, 1.0],
                    [0.0, 1.0, 0.0],
                    [-1.0, 0.0, 0.0]])
    q = Rot.from_matrix(rot).as_quat()
    n = float(np.linalg.norm(q))
    return q / n if n > 1e-6 else None


def rank_grasps(pregrasps, grasps, pts):
    """Rank aligned candidates by depth below the cloud top and lateral offset."""
    pts = finite_points(pts)
    if pts is None or not isinstance(pregrasps, list) or not isinstance(grasps, list):
        return []
    top = float(np.percentile(pts[:, 2], 98.0))
    centre = np.median(pts, axis=0)
    items = []
    for i in range(min(len(pregrasps), len(grasps))):
        try:
            g_pos = arr3(grasps[i][0])
            g_q = flat(grasps[i][1], 4)
            pre = (arr3(pregrasps[i][0]), flat(pregrasps[i][1], 4))
        except Exception:
            continue
        if g_pos is None or g_q is None or pre[0] is None or pre[1] is None:
            continue
        down = 0.0
        if Rot is not None:
            try:
                down = float(Rot.from_quat(g_q).apply(np.array([1.0, 0.0, 0.0]))[2])
            except Exception:
                down = 0.0
        items.append({"idx": i, "g_pos": g_pos, "g_q": g_q, "pregrasp": pre,
                      "down": down,
                      "dxy": float(np.linalg.norm(g_pos[:2] - centre[:2]))})
    if not items:
        return []
    tiers = (
        lambda c: c["down"] <= -0.55 and c["g_pos"][2] <= top - 0.020,
        lambda c: c["down"] <= -0.55 and c["g_pos"][2] <= top - 0.010,
        lambda c: c["down"] <= -0.55 and c["g_pos"][2] <= top - 0.003,
        lambda c: abs(c["down"]) >= 0.30,
        lambda c: True,
    )
    shortlist = []
    for tier, pred in enumerate(tiers):
        shortlist = [c for c in items if pred(c)]
        if shortlist:
            shortlist.sort(key=lambda c: (round(c["dxy"] / 0.02), c["down"],
                                          round(abs(c["g_pos"][2] - centre[2]), 2)))
            log("grasp rank: %d/%d candidates in tier %d" % (len(shortlist), len(items), tier))
            return shortlist
    return shortlist


def fallback_grasp(pts):
    """Top-down grasp at the observed cup's own axis when the sampler gives nothing."""
    pts = finite_points(pts)
    q = face_down_quat()
    if pts is None or q is None or len(pts) < 8:
        return None
    centre = np.median(pts, axis=0)
    top = float(np.percentile(pts[:, 2], 98.0))
    bottom = float(np.percentile(pts[:, 2], 5.0))
    gz = float(np.clip(top - 0.35 * max(0.01, top - bottom), bottom + 0.02, top - 0.004))
    g_pos = np.array([centre[0], centre[1], gz], dtype=float)
    pre_pos = g_pos + np.array([0.0, 0.0, 0.07])
    return {"idx": -1, "g_pos": g_pos, "g_q": q, "pregrasp": (pre_pos, q),
            "down": -1.0, "dxy": 0.0}


def grasp_verdict(res):
    res = res if isinstance(res, dict) else {}
    mode = str(res.get("contact_mode_after_lift"))
    return bool(res.get("success") and res.get("object_retained")
                and res.get("contact_after_lift") and mode != "none")


def verify_hold(res, cup_pts, tag):
    """Only a positive tool verdict or a measured cup rise counts as a hold."""
    res = res if isinstance(res, dict) else {}
    ok_tool = grasp_verdict(res)
    in_hand = call(tag + ":in-hand", check_object_in_hand, 0)
    mode = str(res.get("contact_mode_after_lift"))
    log("%s: verdict success=%s retained=%s contact_after_lift=%s mode=%s "
        "failure=%s/%s in_hand=%s"
        % (tag, res.get("success"), res.get("object_retained"),
           res.get("contact_after_lift"), mode, res.get("failure_phase"),
           res.get("failure_code"), in_hand))
    if ok_tool or bool(in_hand):
        return True, "tool/in-hand evidence"
    # no positive tool verdict: the cup's own displacement decides.  The closed
    # gripper sits at the cup, so the re-detection must not self-reject it.
    obs = call(tag + ":observe", get_env_observation)
    got = None
    if isinstance(obs, (tuple, list)) and len(obs) >= 2 and obs[0] is not None:
        got = locate(RECHECK_PROMPTS, tag + ":recheck", CUP_MAX_DIM_M, MIN_CUP_POINTS,
                     self_m=0.06)
    base_pts = finite_points(cup_pts)
    z0 = None if base_pts is None else float(np.median(base_pts[:, 2]))
    if got is None or z0 is None:
        # not segmentable while the gripper is right there is NOT evidence of a
        # hold; only a measured rise or a positive tool verdict is.
        log("%s: no displacement measurement available; treating the grasp as a miss"
            % tag)
        return False, "no positive evidence of a hold"
    dz = float(got["centre"][2]) - z0
    if dz > 0.03:
        return True, "cup rose %.3f m" % dz
    return False, "cup still in place (dz %+.3f m)" % dz


def _candidate_arrays(preg, gras):
    """Compact aligned sampler output into candidate rows plus original indices."""
    keep = []
    if not isinstance(preg, list) or not isinstance(gras, list):
        return keep
    for i in range(min(len(preg), len(gras))):
        try:
            pp = arr3(preg[i][0])
            pq = flat(preg[i][1], 4)
            gp = arr3(gras[i][0])
            gq = flat(gras[i][1], 4)
        except Exception:
            continue
        if pp is None or pq is None or gp is None or gq is None:
            continue
        nq = float(np.linalg.norm(pq))
        ng = float(np.linalg.norm(gq))
        if nq < 1e-6 or ng < 1e-6:
            continue
        keep.append({"idx": int(i), "g_pos": gp, "g_q": gq / ng,
                     "pregrasp": (pp, pq / nq), "down": _down_component(gq),
                     "dxy": 0.0})
    return keep


def _down_component(q):
    if Rot is None:
        return 0.0
    try:
        return float(Rot.from_quat(q).apply(np.array([1.0, 0.0, 0.0]))[2])
    except Exception:
        return 0.0


def _candidate_payload(keep, pts, object_name):
    """The frozen explicit input: current-view aligned candidates and cup cloud."""
    cloud = finite_points(pts)
    if cloud is None:
        cloud = np.zeros((0, 3), dtype=float)
    if keep:
        pre_pos = np.asarray([row["pregrasp"][0] for row in keep], dtype=float).reshape(-1, 3)
        pre_q = np.asarray([row["pregrasp"][1] for row in keep], dtype=float).reshape(-1, 4)
        grasp_pos = np.asarray([row["g_pos"] for row in keep], dtype=float).reshape(-1, 3)
        grasp_q = np.asarray([row["g_q"] for row in keep], dtype=float).reshape(-1, 4)
    else:
        pre_pos = np.zeros((0, 3), dtype=float)
        pre_q = np.zeros((0, 4), dtype=float)
        grasp_pos = np.zeros((0, 3), dtype=float)
        grasp_q = np.zeros((0, 4), dtype=float)
    return {
        "object_name": str(object_name),
        "pregrasp_positions": pre_pos,
        "pregrasp_quaternions_xyzw": pre_q,
        "grasp_positions": grasp_pos,
        "grasp_quaternions_xyzw": grasp_q,
        "observed_cloud": np.asarray(cloud, dtype=float).reshape(-1, 3),
    }


def _candidate_branch(out, count):
    """Consume the frozen normal/rejection branch; never parse the reason text."""
    if isinstance(out, dict) and "status" in out:
        if out.get("status") == "no_candidate" and isinstance(out.get("reason"), str) and out["reason"]:
            return "rejection", []
        return "unusable", []
    if not isinstance(out, dict):
        return "unusable", []
    try:
        sel = int(out["selection_index"])
        ranking = [int(i) for i in out["ranking"]]
    except Exception:
        return "unusable", []
    if not (0 <= sel < count):
        return "unusable", []
    order = []
    for i in ranking:
        if 0 <= i < count and i not in order:
            order.append(i)
    if sel in order:
        order.remove(sel)
    order = [sel] + order
    for i in range(count):
        if i not in order:
            order.append(i)
    return "normal", order


def _run_ranked(ranked, cup, tag, max_candidates):
    """Execute the ordered candidates until one is verified or the budget ends."""
    if not ranked:
        return None, None, False, "no ranked candidate"
    for k, cand in enumerate(ranked[:int(max_candidates)]):
        if HALT[0]:
            break
        if elapsed() > T_GRASP_END_S:
            log("%s: grasp budget reached before attempt %d" % (tag, k + 1))
            break
        res = call("%s:grasp%d" % (tag, k),
                   grasp_object, cand["pregrasp"], (cand["g_pos"], cand["g_q"]),
                   cup["prompt"], 0)
        held, why = verify_hold(res, cup["pts"], "%s:%d" % (tag, k))
        log("%s attempt %d: idx %s z %.3f down %+.2f -> held=%s (%s)"
            % (tag, k + 1, cand["idx"], float(cand["g_pos"][2]),
               float(cand["down"]), held, why))
        if held:
            return res, cand, True, why
    return None, None, False, "no verified hold"


def _fallback_attempt(cup, tag, why):
    """Declared recovery branch: a synthetic top-down grasp from the observed cloud."""
    fb = fallback_grasp(cup["pts"])
    if fb is None:
        log("%s: %s and no usable synthetic fallback" % (tag, why))
        return None, None, False, "no grasp candidate"
    log("%s: %s; using the declared top-down recovery grasp from the observed cloud"
        % (tag, why))
    res = call(tag + ":fallback-grasp", grasp_object, fb["pregrasp"],
               (fb["g_pos"], fb["g_q"]), cup["prompt"], 0)
    held, why2 = verify_hold(res, cup["pts"], tag + ":fallback")
    log("%s fallback: held=%s (%s)" % (tag, held, why2))
    return (res, fb, True, why2) if held else (None, None, False, why2)


def attempt_grasp(cup, tag, max_candidates=3):
    """Sample the current view, let the frozen candidate tool order the aligned
    pairs, and execute that order.  -> (res, cand, held, why)"""
    pairs = call(tag + ":sample", sample_grasp_pose, cup["prompt"], 0.06, 5)
    preg = gras = None
    if isinstance(pairs, (tuple, list)) and len(pairs) >= 2:
        preg, gras = pairs[0], pairs[1]
    keep = _candidate_arrays(preg, gras) if preg and gras else []
    log("%s: sample_grasp_pose returned %d aligned pairs" % (tag, len(keep)))
    payload = _candidate_payload(keep, cup["pts"], cup["prompt"])
    branch, order = "error", []
    context = None
    if TOOLS is not None:
        try:
            context = TOOLS.latest_observation()
        except Exception as exc:
            log("%s: no public context for the candidate decision (%r)" % (tag, exc))
            context = None
    if TOOLS is not None and context is None:
        log("%s: no public observation context; candidate tool not called" % tag)
    elif TOOLS is not None:
        try:
            with TOOLS.effect(context) as scope:
                try:
                    out = scope.call(CANDIDATE_ALIAS, inputs=payload)
                except Exception as exc:
                    log("%s: candidate tool raised %r" % (tag, exc))
                    out = None
                branch, order = _candidate_branch(out, len(keep))
                log("%s: candidate decision branch=%s order=%s"
                    % (tag, branch, order[:6]))
                if branch == "normal":
                    ranked = [keep[pos] for pos in order]
                    return _run_ranked(ranked, cup, tag, max_candidates)
                if branch == "rejection":
                    log("%s: candidate tool rejected this view; no candidate is executed" % tag)
                else:
                    log("%s: candidate output was not usable; no candidate is executed" % tag)
        except Exception as exc:
            log("%s: candidate decision block raised %r; using the observed ranking"
                % (tag, exc))
            branch = "error"
    if branch == "rejection":
        # The frozen contract forbids executing any candidate from a rejected view.
        # The caller's retry path re-observes and re-samples before the next attempt.
        return None, None, False, "candidate rejection: re-observe and re-sample"
    if branch == "unusable":
        return None, None, False, "candidate output unusable: no candidate executed"
    if branch == "error":
        ranked = rank_grasps(preg, gras, cup["pts"])
        if ranked:
            log("%s: candidate-tool error fallback to the observed ranking (%d rows)"
                % (tag, len(ranked)))
            return _run_ranked(ranked, cup, tag, max_candidates)
    return _fallback_attempt(cup, tag, "candidate branch=%s" % branch)


# ===========================================================================
# carry / place
# ===========================================================================
def step_ok(before, after, goal, expected_m, tol=0.050, fraction=0.40):
    if after is None:
        return False
    goal = np.asarray(goal, dtype=float).reshape(3)
    if expected_m is None or float(expected_m) <= 1e-6:
        return float(np.linalg.norm(np.asarray(after) - goal)) <= tol
    adv = 0.0 if before is None else float(np.linalg.norm(np.asarray(after) - before))
    return adv >= max(0.006, fraction * float(expected_m))


def orientation_now(fallback=None):
    _pos, q = tcp_now(0)
    if q is not None:
        return q
    if fallback is None:
        return None
    fq = flat(fallback, 4)
    if fq is None:
        return None
    n = float(np.linalg.norm(fq))
    return fq / n if n > 1e-6 else None


def joint_rung(goal, q, label, before, expected_m, max_joint_delta=None):
    """Execute the solve_ik target for `goal` directly; judge it by measured advance."""
    qw = xyzw_to_wxyz(q)
    if qw is None:
        return None
    target = call(label + "-ik", solve_ik, goal, qw, 0, include_lift=True)
    tgt = flat(target, 20)
    if tgt is None:
        return None
    cur = joints_now()
    lim = float(JOINT_GUARD[0]) if max_joint_delta is None else float(max_joint_delta)
    if cur is not None:
        delta = float(np.max(np.abs(tgt[4:10] - cur[4:10])))
        if delta > lim:
            log("%s: joint solution is %.2f rad from the current arm; refused"
                % (label, delta))
            return None
    call(label + "-joint", move_to_joint_positions, tgt, 30, 12)
    after, _aq = tcp_now(0)
    ok = step_ok(before, after, goal, expected_m)
    adv = 0.0 if (before is None or after is None) else float(np.linalg.norm(after - before))
    log("%s: joint rung advanced=%.3f accept=%s" % (label, adv, ok))
    return bool(ok)


def tcp_move(goal, quat, label, expected_m=None):
    """One Cartesian step: joint-space execution of the IK target first (a planner
    rejection is about the trajectory, not the goal), `move_hand` as the fallback.
    Neither return value decides the step; the measured TCP advance does."""
    goal = np.asarray(goal, dtype=float).reshape(3)
    q = orientation_now(quat)
    if q is None:
        log("%s: no readable orientation; not moving" % label)
        return False
    before, _bq = tcp_now(0)
    if not (HALT[0] or elapsed() > T_CARRY_END_S):
        if joint_rung(goal, q, label, before, expected_m):
            return True
    if HALT[0] or elapsed() > T_CARRY_END_S:
        return False
    q2 = orientation_now(q)
    tool = call(label + "-cart", move_hand, (goal, q2), 0, True)
    after, _aq = tcp_now(0)
    ok = step_ok(before, after, goal, expected_m)
    adv = 0.0 if (before is None or after is None) else float(np.linalg.norm(after - before))
    err = None if after is None else float(np.linalg.norm(after - goal))
    log("%s: cart tool=%s advanced=%.3f end_err=%s accept=%s"
        % (label, tool, adv, "n/a" if err is None else "%.3f" % err, ok))
    return bool(ok)


def carry_to(goal, quat, label, hop=0.20, max_hops=4):
    goal = np.asarray(goal, dtype=float).reshape(3)
    for i in range(max_hops):
        if HALT[0] or elapsed() > T_CARRY_END_S:
            return False
        here, _q = tcp_now(0)
        if here is None:
            return False
        d = float(np.linalg.norm(goal - here))
        if d <= 0.025:
            return True
        step = goal if d <= hop else here + (goal - here) * (hop / d)
        expect = float(np.linalg.norm(step - here))
        if not tcp_move(step, quat, "%s-%d" % (label, i + 1), expected_m=expect):
            return False
    here, _q = tcp_now(0)
    return here is not None and float(np.linalg.norm(goal - here)) <= 0.045


def lower_to(goal_z, quat, label):
    here, _q = tcp_now(0)
    if here is None:
        return False
    dz = float(here[2] - float(goal_z))
    if dz <= 0.004:
        return True
    goal = np.array([here[0], here[1], float(goal_z)], dtype=float)
    if tcp_move(goal, quat, label + "-cart", expected_m=dz):
        return True
    cur = joints_now()
    if cur is None or dz > float(cur[3]) - 0.006:
        log("%s: no joint4 travel left for a %.3f m descent" % (label, dz))
        return False
    call(label + "-lift", move_lift, float(cur[3] - dz), 240)
    after, _q2 = tcp_now(0)
    fell = 0.0 if after is None else float(here[2] - after[2])
    log("%s: lift rung joint4 %.3f -> %.3f, TCP fell %.3f m (asked %.3f)"
        % (label, float(cur[3]), float(cur[3] - dz), fell, dz))
    return fell >= max(0.006, 0.45 * dz)


def cabinet_geometry(cloud_pts):
    """Front-opening geometry of the destination from its world cloud + current base."""
    pts = finite_points(cloud_pts)
    base, yaw = base_pose()
    if pts is None or len(pts) < 20 or base is None:
        return None
    f, l = to_base_xy(pts[:, :2], base, yaw)
    z = pts[:, 2]
    f_front = float(np.percentile(f, 5.0))
    if f_front < 0.05:
        log("cabinet geometry: front face at %.3f m base-forward (not in front)" % f_front)
        return None
    z_lo = float(np.percentile(z, 5.0))
    z_hi = float(np.percentile(z, 97.0))
    near = f <= f_front + 0.05
    if int(near.sum()) < 12:
        near = f <= float(np.percentile(f, 15.0))
    l_near = l[near] if int(near.sum()) >= 6 else l
    z_near = np.sort(z[near]) if int(near.sum()) >= 6 else np.sort(z)
    # the opening is a vertical gap only in the *middle* of the front face: the
    # side pillars and the top slab cover every height across the whole face.
    l_mid = float(np.median(l_near))
    l_half = 0.5 * max(0.02, float(np.percentile(l_near, 97.0)
                                   - np.percentile(l_near, 3.0)))
    band = near & (np.abs(l - l_mid) <= 0.45 * l_half)
    z_band = np.sort(z[band])
    if len(z_band) < 12:
        z_band = z_near
    op_lo = op_hi = None
    if len(z_band) >= 12:
        lo_b = max(z_lo + 0.020, float(z_band[0]) + 0.015)
        hi_b = min(z_hi - 0.008, float(z_band[-1]) - 0.008)
        gap = 0.0
        for i in range(len(z_band) - 1):
            a = float(z_band[i])
            b = float(z_band[i + 1])
            if a < lo_b or b > hi_b or (b - a) <= gap:
                continue
            gap = b - a
            op_lo, op_hi = a, b
        if gap < 0.030:
            op_lo = op_hi = None
    floor_z = None
    inside = (f > f_front + 0.045) & (z < z_hi - 0.015)
    if int(inside.sum()) >= 20:
        zi = z[inside]
        edges = np.arange(float(np.min(zi)), float(np.max(zi)) + 0.005, 0.005)
        if len(edges) >= 4:
            cnt, edges = np.histogram(zi, bins=edges)
            k = int(np.argmax(cnt))
            if float(cnt[k]) / float(len(zi)) >= 0.18:
                sel = np.abs(zi - 0.5 * (edges[k] + edges[k + 1])) <= 0.010
                if int(sel.sum()) >= 8:
                    floor_z = float(np.median(zi[sel]))
    f_back = float(np.percentile(f, 95.0))
    geom = {"f_front": f_front,
            "l_c": float(np.median(l_near)),
            "l_open_lo": float(np.percentile(l_near, 3.0)),
            "l_open_hi": float(np.percentile(l_near, 97.0)),
            "z_lo": z_lo, "z_hi": z_hi,
            "op_lo": op_lo, "op_hi": op_hi,
            "floor_z": floor_z,
            "depth": max(0.0, f_back - f_front)}
    log("cabinet geometry: front %.3f m, lateral centre %+.3f (open %.3f..%.3f), "
        "z %.3f..%.3f, opening %s, interior floor %s, depth %.3f"
        % (f_front, geom["l_c"], geom["l_open_lo"], geom["l_open_hi"], z_lo, z_hi,
           "%.3f..%.3f" % (op_lo, op_hi) if op_lo is not None else "not resolved",
           "%.3f" % floor_z if floor_z is not None else "not resolved",
           geom["depth"]))
    return geom


def align_for_insert(cloud_pts, gap=0.14, max_steps=3, tol=0.035):
    """Translate the base until the opening sits `gap` m in front of the held cup."""
    moved_total = 0.0
    for step in range(max_steps):
        if HALT[0] or elapsed() > T_CARRY_END_S:
            return False
        geom = cabinet_geometry(cloud_pts)
        base, yaw = base_pose()
        here, _q = tcp_now(0)
        if geom is None or base is None or here is None:
            return False
        f_tcp, l_tcp = base_frame_xy(here, base, yaw)
        dest_f = geom["f_front"] - float(gap)
        dest_l = geom["l_c"]
        resid_f = dest_f - f_tcp
        resid_l = dest_l - l_tcp
        dist = float(math.hypot(resid_f, resid_l))
        log("align %d: held (%.3f, %+.3f) -> dest (%.3f, %+.3f), residual %.3f m"
            % (step + 1, f_tcp, l_tcp, dest_f, dest_l, dist))
        if dist <= tol:
            return True
        fwd = float(np.clip(resid_f, -0.22, 0.22))
        lat = float(np.clip(resid_l, -0.25, 0.25))
        if step:
            fwd *= 0.6
            lat *= 0.6
        if f_tcp + fwd > geom["f_front"] - 0.06:
            fwd = max(-0.22, geom["f_front"] - 0.06 - f_tcp)
        if abs(fwd) < 1e-3 and abs(lat) < 1e-3:
            return True
        if moved_total + math.hypot(fwd, lat) > 0.85:
            log("align: base translation budget reached")
            return False
        before_base, _by = base_pose()
        moved = call("align%d" % (step + 1), navigate_relative,
                     forward_m=fwd, lateral_m=lat)
        if isinstance(moved, dict):
            log("align %d: success=%s failure=%s" %
                (step + 1, moved.get("success"), moved.get("failure_code")))
            if moved.get("failure_code") == "PAYLOAD_CONTACT_LOST":
                log("align: payload contact lost; stopping base motion")
                return False
        after_base, _ay = base_pose()
        gain = 0.0
        if before_base is not None and after_base is not None:
            gain = float(np.linalg.norm(after_base[:2] - before_base[:2]))
        moved_total += gain
        if gain < 0.008:
            log("align: base did not translate (asked forward %.3f, lateral %.3f)" % (fwd, lat))
            return False
    return False


def carry_insert(cloud_pts, grip_offset, cup_h):
    """Carry the held cup through the observed front opening and release it."""
    geom = cabinet_geometry(cloud_pts)
    base, yaw = base_pose()
    if geom is None or base is None:
        log("place: no usable cabinet geometry")
        return False
    lip = geom["op_lo"]
    floor = geom["floor_z"]
    if lip is None:
        lip = floor if floor is not None else geom["z_lo"] + 0.05
    if floor is None or floor > lip + 0.04 or floor < lip - 0.05:
        floor = lip
    op_hi = geom["op_hi"] if geom["op_hi"] is not None else geom["z_hi"]
    rest_bottom = max(floor, lip) + 0.004
    clear = float(np.clip(op_hi - rest_bottom - cup_h - 0.015, 0.004, 0.020))
    cross_bottom = max(floor, lip) + clear
    z_cross = cross_bottom + grip_offset
    z_rest = rest_bottom + grip_offset
    inset = float(np.clip(0.5 * geom["depth"], 0.045, 0.090))
    l_c = geom["l_c"]
    half_w = 0.5 * max(0.0, geom["l_open_hi"] - geom["l_open_lo"])
    log("place plan: lip %.3f floor %.3f top %.3f cup_h %.3f grip %.3f -> cross %.3f "
        "(headroom %.3f) rest %.3f inset %.3f half-width %.3f"
        % (lip, floor, op_hi, cup_h, grip_offset, cross_bottom,
           op_hi - cross_bottom, rest_bottom, inset, half_w))
    if (op_hi - cross_bottom) - cup_h < 0.045:
        log("place plan: opening headroom is tight for a top-down hold; attempting anyway")

    q = orientation_now(None)
    if q is None:
        log("place: no readable TCP orientation")
        return False
    pre_xy = from_base(base, yaw, geom["f_front"] - 0.10, l_c)
    pre = np.array([pre_xy[0], pre_xy[1], z_cross], dtype=float)
    if not carry_to(pre, q, "pre-place", hop=0.20, max_hops=4):
        log("place: could not reach the pre-insert point in front of the opening")
        return False

    for j, f_goal in enumerate((geom["f_front"] + 0.02, geom["f_front"] + inset)):
        if HALT[0] or elapsed() > T_CARRY_END_S:
            break
        here, _q = tcp_now(0)
        if here is None:
            break
        f_now, _l_now = base_frame_xy(here, base, yaw)
        expect = f_goal - f_now
        if expect <= 0.006:
            continue
        xy = from_base(base, yaw, f_goal, l_c)
        goal = np.array([xy[0], xy[1], z_cross], dtype=float)
        qq = orientation_now(q)
        if tcp_move(goal, qq, "insert%d" % (j + 1), expected_m=expect):
            continue
        if HALT[0]:
            break
        log("insert%d: refused at %.3f m of travel; retrying once at the same aim"
            % (j + 1, expect))
        if not tcp_move(goal, orientation_now(qq), "insert%d-retry" % (j + 1),
                        expected_m=expect):
            log("insert%d: the insertion could not be completed" % (j + 1))
            break

    here, _q = tcp_now(0)
    if here is None:
        log("place: TCP unreadable before the final descent; keeping hold")
        return False
    f_here, l_here = base_frame_xy(here, base, yaw)
    if not lower_to(z_rest, orientation_now(q), "lower"):
        log("place: could not lower onto the observed interior floor; releasing from here")

    here, _q = tcp_now(0)
    if here is None:
        log("place: TCP unreadable at the release check; keeping hold")
        return False
    f_here, l_here = base_frame_xy(here, base, yaw)
    bottom_here = float(here[2]) - float(grip_offset)
    inside_f = f_here >= geom["f_front"] - 0.005
    inside_l = abs(l_here - l_c) <= max(0.030, half_w - 0.015)
    supported = bottom_here >= max(floor, lip) - 0.020
    log("release guard: forward %.3f (face %.3f) lateral %.3f (centre %+.3f +- %.3f) "
        "cup bottom %.3f (rest %.3f) -> inside=%s"
        % (f_here, geom["f_front"], l_here, l_c, half_w, bottom_here, rest_bottom,
           inside_f and inside_l and supported))
    if not (inside_f and inside_l and supported):
        log("place: holding the cup because the release point is not inside the observed opening")
        return False

    call("release", open_gripper, 0)
    q2 = orientation_now(q)
    if q2 is not None:
        tcp_move(np.array([here[0], here[1], float(here[2]) + 0.045]), q2,
                 "release-up", expected_m=0.045)
        back_xy = from_base(base, yaw, f_here - 0.13, l_here)
        tcp_move(np.array([back_xy[0], back_xy[1], float(here[2]) + 0.045]), q2,
                 "withdraw", expected_m=0.13)
    return True


def verify_place(cloud_pts):
    """Best-effort post-release check: is the cup inside the observed opening?"""
    obs = call("observe:final", get_env_observation)
    rgb = obs[0] if isinstance(obs, (tuple, list)) and len(obs) >= 2 else None
    if rgb is None:
        log("VERIFY: no final observation available")
        return None
    # the gripper sits ~0.15 m from the released cup, so relax the self-radius
    got = locate(CUP_PROMPTS, "verify:cup", CUP_MAX_DIM_M, MIN_CUP_POINTS,
                 self_m=0.06)
    if got is None and rgb is not None:
        got = mask_locator(rgb, obs[1], "orange cup", ("the orange cup",),
                           ("orange cup", "cup"), "verify:cup-mask", CUP_MAX_DIM_M,
                           MIN_CUP_POINTS, self_m=0.06)
    if got is None:
        log("VERIFY: the cup is not segmentable from the final view (may be occluded)")
        return None
    base, yaw = base_pose()
    if base is None:
        return None
    f_c, l_c2 = base_frame_xy(got["centre"], base, yaw)
    log("VERIFY: cup centre at base-frame forward %.3f, lateral %+.3f, z %.3f"
        % (f_c, l_c2, float(got["centre"][2])))
    geom = cabinet_geometry(cloud_pts)
    if geom is None:
        return None
    inside = (f_c > geom["f_front"] - 0.01
              and abs(l_c2 - geom["l_c"]) < 0.15
              and float(got["centre"][2]) < geom["z_hi"])
    log("VERIFY: inside the observed cabinet footprint = %s" % inside)
    return bool(inside)


# ===========================================================================
# round-3 recovery helpers
# ===========================================================================
def lift_headroom(need_m=0.10):
    """Raise the shared prismatic lift (joint4, 0..0.46 m).

    The main pipeline only ever used joint4 to *descend* (`lower_to`), so a cup
    whose bottom sits below the observed front lip could never be lifted over
    it.  Returns the measured joint4 change in metres."""
    cur = joints_now()
    if cur is None:
        log("recovery: joint state unreadable; no lift change")
        return 0.0
    j4 = float(cur[3])
    want = float(min(LIFT_MAX_M, j4 + max(0.0, float(need_m))))
    if want <= j4 + 0.004:
        log("recovery: joint4 %.3f m is already at the lift limit %.2f m"
            % (j4, LIFT_MAX_M))
        return 0.0
    call("recovery-lift", move_lift, want, 240)
    after = joints_now()
    if after is None:
        return 0.0
    j4b = float(after[3])
    log("recovery: joint4 %.3f -> %.3f m (asked %.3f)" % (j4, j4b, want))
    return j4b - j4


def small_base_align(geom_pts, gap=0.10, max_steps=3, tol_f=0.030, tol_l=0.025):
    """Bring the held cup in front of the opening with small single-axis moves."""
    for k in range(max_steps):
        if HALT[0] or elapsed() > T_RECOVERY_END_S:
            return False
        geom = cabinet_geometry(geom_pts)
        base, yaw = base_pose()
        here, _q = tcp_now(0)
        if geom is None or base is None or here is None:
            return False
        f_tcp, l_tcp = base_frame_xy(here, base, yaw)
        dest_f = float(geom["f_front"]) - float(gap)
        resid_f = dest_f - f_tcp
        resid_l = float(geom["l_c"]) - l_tcp
        log("recovery align %d: held (%.3f, %+.3f) -> dest (%.3f, %+.3f), "
            "residual %.3f m" % (k + 1, f_tcp, l_tcp, dest_f,
                                 float(geom["l_c"]), math.hypot(resid_f, resid_l)))
        if abs(resid_f) <= tol_f and abs(resid_l) <= tol_l:
            return True
        if abs(resid_l) >= 0.020:
            fwd, lat = 0.0, float(np.clip(resid_l, -0.13, 0.13))
        else:
            fwd, lat = float(np.clip(resid_f, -0.10, 0.10)), 0.0
        before, _b = base_pose()
        res = call("recovery-align%d" % (k + 1), navigate_relative,
                   forward_m=fwd, lateral_m=lat)
        if isinstance(res, dict):
            log("recovery align %d: success=%s failure=%s"
                % (k + 1, res.get("success"), res.get("failure_code")))
            if res.get("failure_code") == "PAYLOAD_CONTACT_LOST":
                log("recovery align: payload contact lost; stopping base motion")
                return False
        after, _a = base_pose()
        gain = 0.0
        if before is not None and after is not None:
            gain = float(np.linalg.norm(after[:2] - before[:2]))
        if gain < 0.008:
            log("recovery align: the base did not move (asked fwd %.3f lat %.3f)"
                % (fwd, lat))
            return False
    return False


def recovery_geom(cloud_pts):
    """Opening geometry with the rest height expressed as a cup-bottom height."""
    geom = cabinet_geometry(cloud_pts)
    if geom is None:
        return None
    lip = geom["op_lo"] if geom["op_lo"] is not None else geom["floor_z"]
    if lip is None:
        lip = float(geom["z_lo"]) + 0.05
    floor = geom["floor_z"]
    if floor is None or floor < lip - 0.06:
        floor = lip
    top = geom["op_hi"] if geom["op_hi"] is not None else geom["z_hi"]
    depth = max(0.02, float(geom["depth"]))
    half_w = 0.5 * max(0.0, float(geom["l_open_hi"]) - float(geom["l_open_lo"]))
    return {"f_front": float(geom["f_front"]), "l_c": float(geom["l_c"]),
            "lip": float(lip), "floor": float(floor), "top": float(top),
            "depth": depth, "half_w": half_w}


def recovery_place(cloud_pts, grip_offset, cup_h, deep_extra=0.05):
    """Insert the held cup through the observed front opening and release it
    deeper inside than the main pipeline aimed for."""
    g = recovery_geom(cloud_pts)
    base, yaw = base_pose()
    q = orientation_now(None)
    if g is None or base is None or q is None:
        log("recovery place: no usable geometry/orientation")
        return False
    rest = max(g["lip"], g["floor"]) + 0.006
    clear = float(np.clip(g["top"] - rest - float(cup_h) - 0.020, 0.006, 0.030))
    z_cross = rest + clear + float(grip_offset)
    z_rest = rest + float(grip_offset)
    inset = float(min(max(0.5 * g["depth"], 0.055) + float(deep_extra),
                      0.55 * g["depth"] + 0.020, 0.14))
    log("recovery plan: lip %.3f floor %.3f top %.3f cup_h %.3f grip %.3f -> "
        "cross bottom %.3f rest %.3f inset %.3f half-width %.3f"
        % (g["lip"], g["floor"], g["top"], cup_h, grip_offset,
           rest + clear, rest, inset, g["half_w"]))
    pre_xy = from_base(base, yaw, g["f_front"] - 0.09, g["l_c"])
    pre = np.array([pre_xy[0], pre_xy[1], z_cross], dtype=float)
    if not carry_to(pre, q, "recovery-pre", hop=0.15, max_hops=3):
        log("recovery place: the pre-insert point could not be reached")
        return False
    for j, f_goal in enumerate((g["f_front"] + 0.03, g["f_front"] + inset)):
        if HALT[0] or elapsed() > T_RECOVERY_END_S:
            return False
        here, _q = tcp_now(0)
        if here is None:
            return False
        f_now, _l = base_frame_xy(here, base, yaw)
        expect = float(f_goal - f_now)
        if expect <= 0.008:
            continue
        xy = from_base(base, yaw, f_goal, g["l_c"])
        goal = np.array([xy[0], xy[1], z_cross], dtype=float)
        if not tcp_move(goal, orientation_now(q),
                        "recovery-insert%d" % (j + 1), expected_m=expect):
            log("recovery-insert%d: no forward progress at %.3f m of travel"
                % (j + 1, expect))
            break
    here, _q = tcp_now(0)
    if here is not None and not lower_to(z_rest, orientation_now(q), "recovery-lower"):
        log("recovery place: the descent onto the interior floor did not complete")
    here, _q = tcp_now(0)
    if here is None:
        log("recovery place: TCP unreadable at the release check; keeping hold")
        return False
    f_here, l_here = base_frame_xy(here, base, yaw)
    bottom = float(here[2]) - float(grip_offset)
    inside_f = f_here >= g["f_front"] - 0.020
    inside_l = abs(l_here - g["l_c"]) <= max(0.030, g["half_w"] - 0.010)
    log("recovery release check: forward %.3f (face %.3f) lateral %.3f "
        "(centre %+.3f +- %.3f) cup bottom %.3f (lip %.3f rest %.3f)"
        % (f_here, g["f_front"], l_here, g["l_c"], g["half_w"], bottom,
           g["lip"], rest))
    if not (inside_f and inside_l):
        log("recovery place: the cup is not in front of the opening; keeping hold")
        return False
    if bottom < g["lip"] - 0.030:
        log("recovery place: cup bottom %.3f m is still below the observed lip "
            "%.3f m; releasing from here anyway" % (bottom, g["lip"]))
    call("recovery-release", open_gripper, 0)
    q2 = orientation_now(q)
    if q2 is not None:
        tcp_move(np.array([here[0], here[1], float(here[2]) + 0.040]), q2,
                 "recovery-up", expected_m=0.040)
        back_xy = from_base(base, yaw, f_here - 0.12, l_here)
        tcp_move(np.array([back_xy[0], back_xy[1], float(here[2]) + 0.040]), q2,
                 "recovery-withdraw", expected_m=0.12)
    return True


def recovery_drop(cloud_pts, grip_offset):
    """Last attempt: hold the cup just in front of the opening with its bottom
    above the lip, then open the gripper so it falls toward the opening."""
    g = recovery_geom(cloud_pts)
    base, yaw = base_pose()
    q = orientation_now(None)
    if g is None or base is None or q is None:
        return False
    z_drop = max(g["lip"], g["floor"]) + 0.045 + float(grip_offset)
    for f_off in (0.030, -0.010):
        if HALT[0] or elapsed() > T_RECOVERY_END_S:
            return False
        xy = from_base(base, yaw, g["f_front"] + f_off, g["l_c"])
        goal = np.array([xy[0], xy[1], z_drop], dtype=float)
        if carry_to(goal, q, "recovery-drop", hop=0.12, max_hops=3):
            call("recovery-drop-release", open_gripper, 0)
            log("recovery drop: released the cup at forward %.3f m (face %.3f) "
                "with the bottom about %.3f m"
                % (g["f_front"] + f_off, g["f_front"], z_drop - grip_offset))
            return True
    log("recovery drop: the drop point could not be reached")
    return False


def _run():
    """One complete attempt for the supplied task instance."""
    global RESULT, T_GRASP_END_S, T0, JOINT_GUARD, HALT

    # ===========================================================================
    # phase 0 - observe and localize
    # ===========================================================================
    log("=== observe ===")
    obs = call("observe:start", get_env_observation)
    rgb, depth = (obs[0], obs[1]) if isinstance(obs, (tuple, list)) and len(obs) >= 2 else (None, None)
    ctx = call("room", get_room_context)
    if isinstance(ctx, dict):
        log("room: current=%r destinations=%s"
            % (ctx.get("current_room"),
               sorted((ctx.get("destinations_world_xyyaw") or {}).keys())))

    support = locate(SUPPORT_PROMPTS, "support", None, MIN_SUPPORT_POINTS,
                     min_spread=SUPPORT_MIN_SPREAD_M)
    support_z = support_top_z(support["pts"]) if support is not None else None
    cup0 = locate(CUP_PROMPTS, "cup", CUP_MAX_DIM_M, MIN_CUP_POINTS,
                  above_z=support_z)
    if cup0 is None:
        cup0 = mask_locator(rgb, depth, "orange cup", ("the orange cup", "orange cup"),
                            ("orange cup", "cup"), "cup-mask", CUP_MAX_DIM_M,
                            MIN_CUP_POINTS, above_z=support_z)
    cab0 = locate(CABINET_PROMPTS, "cabinet", CABINET_MAX_DIM_M, MIN_CABINET_POINTS,
                  above_z=support_z)
    if cab0 is None:
        cab0 = mask_locator(rgb, depth, "open cabinet", ("the open cabinet", "cabinet"),
                            ("open cabinet", "cabinet"), "cabinet-mask",
                            CABINET_MAX_DIM_M, MIN_CABINET_POINTS, above_z=support_z)
    log("localized at start: cup=%s cabinet=%s support=%s"
        % (cup0 is not None, cab0 is not None, support is not None))

    # ===========================================================================
    # phase 1 - dock beside the cup, then re-localize from the docked view
    # ===========================================================================
    log("=== dock ===")
    dock_goal = None
    try:
        if support is not None and cup0 is not None:
            dock_goal = planned_dock(support["pts"], cup0["pts"], "dock:cup")
        elif support is not None and cab0 is not None:
            dock_goal = planned_dock(support["pts"], cab0["pts"], "dock:cabinet")
        elif support is not None:
            dock_goal = support_goal(support["pts"])
    except Exception as exc:
        log("dock planning raised: %r" % (exc,))
    docked = go_to_pose(dock_goal, "dock")
    if not docked and not HALT[0]:
        call("dock:nudge", navigate_relative, forward_m=0.15)
    log("dock reached=%s at %.1f s" % (docked, elapsed()))

    obs = call("observe:docked", get_env_observation)
    cup = None
    cab = None
    if isinstance(obs, (tuple, list)) and len(obs) >= 2 and obs[0] is not None:
        cup = locate(CUP_PROMPTS, "cup@dock", CUP_MAX_DIM_M, MIN_CUP_POINTS,
                     above_z=support_z)
        cab = locate(CABINET_PROMPTS, "cabinet@dock", CABINET_MAX_DIM_M,
                     MIN_CABINET_POINTS, above_z=support_z)
    if cup is None:
        cup = cup0
        log("cup: keeping the pre-dock model (no usable docked detection)")
    if cab is not None and not same_surface(cab, cab0):
        log("cabinet: the docked segmentation disagrees with the start model; keeping the start model")
        cab = cab0
    elif cab is None:
        cab = cab0

    # ===========================================================================
    # phase 2 - grasp
    # ===========================================================================
    log("=== grasp ===")
    moving = False
    cand = None
    if cup is not None:
        try:
            _res, cand, moving, why = attempt_grasp(cup, "grasp", 3)
            log("grasp result: held=%s (%s) at %.1f s" % (moving, why, elapsed()))
            if not moving and not HALT[0] and elapsed() < T_RETRY_LATEST_S:
                log("grasp: retrying once from a retracted view")
                call("retract", goto_home_joint_position, 0)
                obs2 = call("observe:retry", get_env_observation)
                cup_r = None
                if isinstance(obs2, (tuple, list)) and len(obs2) >= 2 and obs2[0] is not None:
                    cup_r = locate(CUP_PROMPTS, "cup@retry", CUP_MAX_DIM_M, MIN_CUP_POINTS,
                                   above_z=support_z, self_m=0.06)
                if cup_r is not None and float(np.linalg.norm(
                        cup_r["centre"][:2] - cup["centre"][:2])) <= 0.25:
                    cup = cup_r
                    _res, cand, moving, why = attempt_grasp(cup, "grasp-retry", 2)
                    log("grasp retry: held=%s (%s) at %.1f s" % (moving, why, elapsed()))
                else:
                    log("grasp: retry skipped, the cup was not re-detected at its place")
        except Exception as exc:
            log("grasp phase raised: %r" % (exc,))
    else:
        log("grasp: no localized cup")

    cup_pts = finite_points(cup["pts"]) if cup is not None else None
    grip_offset = 0.055
    cup_h = 0.090
    if cup_pts is not None:
        z_bottom = float(np.percentile(cup_pts[:, 2], 5.0))
        z_top = float(np.percentile(cup_pts[:, 2], 98.0))
        cup_h = float(np.clip(z_top - z_bottom, 0.02, 0.20))
        if cand is not None:
            grip_offset = float(np.clip(float(cand["g_pos"][2]) - z_bottom, 0.0, 0.20))
        log("cup model: bottom %.3f top %.3f height %.3f, grip offset %.3f"
            % (z_bottom, z_top, cup_h, grip_offset))

    if moving:
        call("save:grasped", save_current_observation, "grasped")

    # ===========================================================================
    # phase 3 - align, insert, release
    # ===========================================================================
    log("=== place ===")
    placed = False
    if moving and cab is not None:
        try:
            align_for_insert(cab["pts"])
            placed = carry_insert(cab["pts"], grip_offset, cup_h)
        except Exception as exc:
            log("place phase raised: %r" % (exc,))
    elif moving:
        log("place: no localized cabinet, keeping the cup in hand")
    else:
        log("place: nothing held, no placement attempted")
    log("place finished: released=%s at %.1f s" % (placed, elapsed()))

    # ===========================================================================
    # phase 4 - final evidence
    # ===========================================================================
    log("=== verify ===")
    verified = None
    try:
        if placed:
            call("save:placed", save_current_observation, "placed")
            verified = verify_place(cab["pts"]) if cab is not None else None
    except Exception as exc:
        log("verification raised: %r" % (exc,))

    if terminated():
        log("episode terminated during the policy (tool context expired)")

    RESULT = bool(placed) and (verified is not False)
    log("RESULT %s (released=%s verified=%s held=%s docked=%s elapsed=%.1fs)"
        % (RESULT, placed, verified, moving, docked, elapsed()))

    # ===========================================================================
    # round-3 recovery - only if the episode is still alive
    # ===========================================================================
    if not terminated() and elapsed() < T_RECOVERY_PLACE_LATEST_S:
        log("=== recovery ===")
        JOINT_GUARD[0] = 1.25
        try:
            # `moving` is the main pipeline's hold flag; after a release it is stale,
            # so re-measure it once before any recovery motion.
            if moving:
                in_hand_now = call("recovery:in-hand", check_object_in_hand, 0)
                if in_hand_now is False:
                    log("recovery: the gripper is empty (previous release); "
                        "treating the cup as free")
                    moving = False
            # (a) nothing held: one more grasp from the current (docked) view
            if not moving and elapsed() < T_RECOVERY_GRASP_LATEST_S:
                T_GRASP_END_S = max(T_GRASP_END_S, 190.0)
                # Re-seat the shared lift in the regime that produced every recorded
                # hold (joint4 0.333-0.40 m, parent seeds 5 and 9): every recorded
                # *first* attempt started at joint4 0.451 and failed.  Retract first so
                # the descent cannot drag the empty gripper through the cup.
                call("recovery:retract", goto_home_joint_position, 0)
                try:
                    cur_j = joints_now()
                    if cur_j is not None and float(cur_j[3]) > 0.40:
                        call("recovery:lift-seat", move_lift, 0.35, 240)
                        again_j = joints_now()
                        log("recovery: joint4 re-seated %.3f -> %.3f m for the extra grasp"
                            % (float(cur_j[3]),
                               float(again_j[3]) if again_j is not None else float("nan")))
                except Exception as exc:
                    log("recovery: lift re-seat skipped (%r)" % (exc,))
                obs3 = call("recovery:observe", get_env_observation)
                cup3 = None
                if isinstance(obs3, (tuple, list)) and len(obs3) >= 2 and obs3[0] is not None:
                    cup3 = locate(CUP_PROMPTS, "recovery:cup", CUP_MAX_DIM_M,
                                  MIN_CUP_POINTS, above_z=support_z, self_m=0.06)
                if cup3 is None:
                    log("recovery grasp: the cup is not segmentable from the current view")
                elif cup is not None and float(np.linalg.norm(
                        cup3["centre"][:2] - cup["centre"][:2])) > 0.55:
                    log("recovery grasp: the detected cup moved %.3f m from the start model; skipped"
                        % float(np.linalg.norm(cup3["centre"][:2] - cup["centre"][:2])))
                else:
                    _r3, cand3, moving3, why3 = attempt_grasp(cup3, "recovery-grasp", 2)
                    log("recovery grasp: held=%s (%s) at %.1f s"
                        % (moving3, why3, elapsed()))
                    if moving3:
                        cup = cup3
                        moving = True
                        pts3 = finite_points(cup3["pts"])
                        if pts3 is not None:
                            zb = float(np.percentile(pts3[:, 2], 5.0))
                            zt = float(np.percentile(pts3[:, 2], 98.0))
                            cup_h = float(np.clip(zt - zb, 0.02, 0.20))
                            if cand3 is not None:
                                grip_offset = float(np.clip(
                                    float(cand3["g_pos"][2]) - zb, 0.0, 0.20))
                            log("recovery cup model: bottom %.3f top %.3f height %.3f grip %.3f"
                                % (zb, zt, cup_h, grip_offset))
                        call("save:recovery-grasped", save_current_observation,
                             "recovery_grasped")

            # (b) hold the cup, raise the lift and insert it once more, deeper
            if moving and cab is not None and not terminated() \
                    and elapsed() < T_RECOVERY_PLACE_LATEST_S:
                lift_headroom(0.10)
                # the recorded held seeds needed ~0.5 m of lateral travel to reach
                # the opening centre, so allow four short one-axis steps
                small_base_align(cab["pts"], gap=0.10, max_steps=4)
                if not (HALT[0] or elapsed() > T_RECOVERY_END_S):
                    if recovery_place(cab["pts"], grip_offset, cup_h):
                        placed = True
                        verified = verify_place(cab["pts"])
                        log("recovery place: released and checked (verified=%s)" % verified)

            # (c) still holding and nothing inserted: release over the opening
            if moving and cab is not None and not placed and not terminated() \
                    and elapsed() < T_RECOVERY_DROP_LATEST_S:
                lift_headroom(0.05)
                small_base_align(cab["pts"], gap=0.08, max_steps=2)
                recovery_drop(cab["pts"], grip_offset)
        except Exception as exc:
            log("recovery raised: %r" % (exc,))

        if terminated():
            log("episode terminated during the recovery")
        RESULT = RESULT or bool(placed and verified is not False)
        log("RESULT-2 %s (released=%s verified=%s held=%s docked=%s elapsed=%.1fs)"
            % (RESULT, placed, verified, moving, docked, elapsed()))


def run_task(public, tools):
    """Bind the live public API and the generated-tool runtime, then run once."""
    global PUBLIC, TOOLS, T0, HALT, RESULT, JOINT_GUARD, T_GRASP_END_S
    PUBLIC = public
    TOOLS = tools
    T0 = time.time()
    HALT[0] = False
    RESULT = False
    JOINT_GUARD[0] = 1.0
    T_GRASP_END_S = 175.0
    try:
        _run()
    except Exception as exc:
        log("policy raised: %r" % (exc,))
    return bool(RESULT)


# ===========================================================================
# A4 integration layer.
#
# This block is appended after the inherited policy body and deliberately
# re-defines `_run` and `run_task` (later module-level definitions win).  The
# inherited helpers above stay in use; the alternatives below add:
#
#   * honest consumption of every motion-tool boolean, judged together with a
#     measured TCP/joint change (a refused motion never leads to a release),
#   * a bounded, observation-changing grasp ladder instead of identical retries
#     (fresh view + lift re-seat + sampler standoff/top-k/depth variation),
#   * PAYLOAD_CONTACT_LOST as a re-grasp trigger from the last public cup
#     observation, never as "keep driving the base",
#   * a strict release gate and one bounded post-release verification that
#     reports inside / outside / unverified instead of claiming "placed".
#
# MODE selects the strategy under test:
#   two_stage    - default sampler first; lift re-seat only on the retry view
#   reseat_first - lift re-seat before the first grasp view
#   arm_first    - placement prefers arm-only transport, base moves only if the
#                  pre-insert point is out of reach
#   pre_align    - empty-handed base pre-alignment to the opening before the
#                  grasp, so the held insertion is arm-only
# ===========================================================================
MODE = 'reseat_first'
USE_TOOL = True

GRASP_VIEWS = (
    {"pregrasp": 0.06, "top_k": 5, "depth": 0.00},
    {"pregrasp": 0.09, "top_k": 5, "depth": 0.00},
    {"pregrasp": 0.05, "top_k": 4, "depth": 0.02},
)
GRASP_VIEW_LIMIT = 3
GRASP_CANDIDATES_PER_VIEW = 2
# failure codes that mean "this view cannot execute a grasp"; retrying another
# index from the same view wastes the attempt budget, so the ladder changes view
VIEW_FAILURE_CODES = ("GRASP_EXECUTION_FAILED", "PREGRASP_PLANNING_FAILED",
                      "PREGRASP_PLAN_EXECUTE_FAILED")
LIFT_SEAT_M = 0.36
CUP_POINT_PROMPTS = ("the orange cup", "orange cup")
CAB_POINT_PROMPTS = ("the open cabinet", "open cabinet")


# ---------------------------------------------------------------------------
# lift seating / observation refresh
# ---------------------------------------------------------------------------
def seat_lift(target=LIFT_SEAT_M):
    """Lower/raise joint4 into the regime that produced recorded holds."""
    cur = joints_now()
    if cur is None:
        log("seat: joint state unreadable; lift unchanged")
        return None
    j4 = float(cur[3])
    if j4 <= float(target) + 0.02:
        log("seat: joint4 %.3f m already at/below %.2f m" % (j4, float(target)))
        return j4
    ret = call("seat:lift", move_lift, float(target), 240)
    after = joints_now()
    j4b = None
    if after is not None:
        j4b = float(after[3])
    log("seat: joint4 %.3f -> %s m (asked %.3f, tool_ok=%s)"
        % (j4, "n/a" if j4b is None else "%.3f" % j4b, float(target), ret))
    if j4b is None or (j4 - j4b) < 0.01:
        log("seat: joint4 did not move; the sampler keeps the current lift")
    return j4b


def refresh_cup(ref, tag, support_z, max_move=0.30):
    """Re-observe the cup from the current view (label ladder + mask fallback)."""
    obs = call(tag + ":observe", get_env_observation)
    if not (isinstance(obs, (tuple, list)) and len(obs) >= 2 and obs[0] is not None):
        log("%s: no observation for the cup refresh" % tag)
        return None
    got = locate(CUP_PROMPTS, tag, CUP_MAX_DIM_M, MIN_CUP_POINTS,
                 above_z=support_z, self_m=0.06)
    if got is None:
        got = mask_locator(obs[0], obs[1], "orange cup", CUP_POINT_PROMPTS,
                           ("orange cup", "cup"), tag + ":mask", CUP_MAX_DIM_M,
                           MIN_CUP_POINTS, above_z=support_z, self_m=0.06)
    if got is None:
        log("%s: the cup is not segmentable from this view" % tag)
        return None
    if ref is not None:
        moved = float(np.linalg.norm(got["centre"][:2] - ref["centre"][:2]))
        if moved > float(max_move):
            log("%s: fresh cup centre is %.3f m from the reference (> %.2f m); "
                "keeping the reference" % (tag, moved, float(max_move)))
            return None
        log("%s: fresh cup accepted at %.3f m from the reference" % (tag, moved))
    return got


def refresh_cab(ref, tag, support_z):
    obs = call(tag + ":observe", get_env_observation)
    if not (isinstance(obs, (tuple, list)) and len(obs) >= 2 and obs[0] is not None):
        return None
    got = locate(CABINET_PROMPTS, tag, CABINET_MAX_DIM_M, MIN_CABINET_POINTS,
                 above_z=support_z, self_m=0.06)
    if got is None:
        got = mask_locator(obs[0], obs[1], "open cabinet", CAB_POINT_PROMPTS,
                           ("open cabinet", "cabinet"), tag + ":mask",
                           CABINET_MAX_DIM_M, MIN_CABINET_POINTS,
                           above_z=support_z, self_m=0.06)
    if got is None:
        return None
    if ref is not None and not same_surface(got, ref):
        log("%s: the fresh cabinet segmentation disagrees with the earlier model; "
            "keeping the earlier model" % tag)
        return None
    return got


# ---------------------------------------------------------------------------
# grasp ladder
# ---------------------------------------------------------------------------
def _run_ranked_v2(ranked, cup, tag, max_candidates):
    """Execute the ordered candidates; stop a view early on an execution-level fail."""
    if not ranked:
        return None, None, False, "no ranked candidate"
    for k, cand in enumerate(ranked[:int(max_candidates)]):
        if HALT[0]:
            break
        if elapsed() > T_GRASP_END_S:
            log("%s: grasp budget reached before attempt %d" % (tag, k + 1))
            break
        res = call("%s:grasp%d" % (tag, k), grasp_object, cand["pregrasp"],
                   (cand["g_pos"], cand["g_q"]), cup["prompt"], 0)
        held, why = verify_hold(res, cup["pts"], "%s:%d" % (tag, k))
        code = str(res.get("failure_code")) if isinstance(res, dict) else ""
        phase = str(res.get("failure_phase")) if isinstance(res, dict) else ""
        log("%s attempt %d: idx %s z %.3f down %+.2f -> held=%s (%s) phase=%s code=%s"
            % (tag, k + 1, cand["idx"], float(cand["g_pos"][2]),
               float(cand["down"]), held, why, phase, code))
        if held:
            return res, cand, True, why
        if code in VIEW_FAILURE_CODES:
            log("%s: %s on attempt %d; ending this view to change the observation"
                % (tag, code, k + 1))
            break
    return None, None, False, "no verified hold"


def attempt_grasp_v2(cup, tag, params, max_candidates):
    """Sample one view, let the frozen candidate tool order the pairs, execute.

    -> (res, cand, held, why, rejected)
    """
    pairs = call(tag + ":sample", sample_grasp_pose, cup["prompt"],
                 float(params["pregrasp"]), int(params["top_k"]),
                 float(params["depth"]))
    preg = gras = None
    if isinstance(pairs, (tuple, list)) and len(pairs) >= 2:
        preg, gras = pairs[0], pairs[1]
    keep = _candidate_arrays(preg, gras) if preg and gras else []
    log("%s: sample_grasp_pose(pregrasp=%.2f, top_k=%d, depth=%+.2f) -> %d aligned pairs"
        % (tag, params["pregrasp"], params["top_k"], params["depth"], len(keep)))
    if not keep:
        return None, None, False, "no candidate pair", False

    branch, order = "error", []
    if USE_TOOL and TOOLS is not None:
        payload = _candidate_payload(keep, cup["pts"], cup["prompt"])
        context = None
        try:
            context = TOOLS.latest_observation()
        except Exception as exc:
            log("%s: no public context for the candidate decision (%r)" % (tag, exc))
            context = None
        if context is None:
            log("%s: no public observation context; candidate tool not called" % tag)
        else:
            try:
                with TOOLS.effect(context) as scope:
                    out = None
                    try:
                        out = scope.call(CANDIDATE_ALIAS, inputs=payload)
                    except Exception as exc:
                        log("%s: candidate tool raised %r" % (tag, exc))
                    branch, order = _candidate_branch(out, len(keep))
                    log("%s: candidate decision branch=%s order=%s"
                        % (tag, branch, order[:8]))
                    if branch == "normal":
                        ranked = [keep[pos] for pos in order]
                        res, cand, held, why = _run_ranked_v2(ranked, cup, tag,
                                                              max_candidates)
                        return res, cand, held, why, False
            except Exception as exc:
                log("%s: candidate effect block raised %r" % (tag, exc))
                branch = "error"

    if branch == "rejection":
        # The frozen contract forbids executing a candidate from a rejected view;
        # the caller re-observes and re-samples instead of counting an attempt.
        return None, None, False, "candidate rejection: re-observe and re-sample", True
    if branch == "unusable":
        return None, None, False, "candidate output unusable: no candidate executed", False
    if branch == "error":
        ranked = rank_grasps(preg, gras, cup["pts"])
        if not ranked:
            res, cand, held, why = _fallback_attempt(
                cup, tag, "candidate branch=%s" % branch)
            return res, cand, held, why, False
        log("%s: candidate-tool error fallback to the observed ranking (%d rows)"
            % (tag, len(ranked)))
    else:
        ranked = rank_grasps(preg, gras, cup["pts"])
        if not ranked:
            return None, None, False, "no ranked candidate", False
    res, cand, held, why = _run_ranked_v2(ranked, cup, tag, max_candidates)
    return res, cand, held, why, False


def grasp_phase(cup, support_z, tag):
    """Bounded grasp ladder that changes observation/standoff between views.

    -> (held, cup_model, candidate, why)
    """
    if cup is None:
        return False, None, None, "no cup model"
    if MODE == "reseat_first":
        call(tag + ":retract0", goto_home_joint_position, 0)
        seat_lift(LIFT_SEAT_M)
        fresh = refresh_cup(cup, tag + ":reseat", support_z)
        if fresh is not None:
            cup = fresh
            log("%s: cup observation refreshed after the pre-grasp lift re-seat" % tag)
    for vi in range(GRASP_VIEW_LIMIT):
        if HALT[0] or elapsed() > T_GRASP_END_S:
            log("%s: grasp ladder stopped at view %d (halt=%s elapsed=%.1f)"
                % (tag, vi, HALT[0], elapsed()))
            break
        params = GRASP_VIEWS[vi]
        if vi > 0:
            call("%s:retract%d" % (tag, vi), goto_home_joint_position, 0)
            if MODE == "two_stage" and vi == 1:
                seat_lift(LIFT_SEAT_M)
            if vi >= 2:
                moved = call("%s:nudge%d" % (tag, vi), navigate_relative,
                             forward_m=-0.05, lateral_m=0.05)
                if isinstance(moved, dict):
                    log("%s: view-change nudge success=%s failure=%s"
                        % (tag, moved.get("success"), moved.get("failure_code")))
            fresh = refresh_cup(cup, "%s:view%d" % (tag, vi), support_z)
            if fresh is not None:
                cup = fresh
            else:
                log("%s: view %d keeps the earlier cup model" % (tag, vi))
        res, cand, held, why, rejected = attempt_grasp_v2(
            cup, "%s:v%d" % (tag, vi), params, GRASP_CANDIDATES_PER_VIEW)
        log("%s: view %d held=%s (%s)" % (tag, vi, held, why))
        if held:
            return True, cup, cand, why
        if rejected:
            continue
    return False, cup, None, "no verified hold after the bounded grasp ladder"


def cup_model(cup, cand, fallback_offset=0.055, fallback_h=0.090):
    pts = finite_points(cup["pts"]) if cup is not None else None
    if pts is None:
        return None, float(fallback_h), float(fallback_offset)
    z_bottom = float(np.percentile(pts[:, 2], 5.0))
    z_top = float(np.percentile(pts[:, 2], 98.0))
    h = float(np.clip(z_top - z_bottom, 0.02, 0.20))
    off = float(fallback_offset)
    if cand is not None:
        off = float(np.clip(float(cand["g_pos"][2]) - z_bottom, 0.0, 0.20))
    log("cup model: bottom %.3f top %.3f height %.3f, grip offset %.3f"
        % (z_bottom, z_top, h, off))
    return pts, h, off


# ---------------------------------------------------------------------------
# placement: geometry plan, payload-aware alignment, strict release
# ---------------------------------------------------------------------------
def plan_heights(geom, grip_offset, cup_h, deep=0.05):
    lip = geom["op_lo"] if geom["op_lo"] is not None else geom["floor_z"]
    if lip is None:
        lip = float(geom["z_lo"]) + 0.05
    floor = geom["floor_z"]
    if floor is None or floor < lip - 0.06:
        floor = lip
    top = geom["op_hi"] if geom["op_hi"] is not None else geom["z_hi"]
    depth = max(0.02, float(geom["depth"]))
    half_w = 0.5 * max(0.0, float(geom["l_open_hi"]) - float(geom["l_open_lo"]))
    rest = max(float(lip), float(floor)) + 0.006
    clear = float(np.clip(float(top) - rest - float(cup_h) - 0.020, 0.006, 0.030))
    inset = float(min(max(0.5 * depth, 0.055) + float(deep),
                      0.55 * depth + 0.020, 0.14))
    return {"f_front": float(geom["f_front"]), "l_c": float(geom["l_c"]),
            "lip": float(lip), "floor": float(floor), "top": float(top),
            "depth": depth, "half_w": half_w, "rest": rest,
            "z_cross": rest + clear + float(grip_offset),
            "z_rest": rest + float(grip_offset), "inset": inset}


def payload_aware_align(geom_pts, tag, gap=0.11, max_steps=4):
    """Base translation toward the opening; PAYLOAD_CONTACT_LOST stops it at once."""
    moved_total = 0.0
    for step in range(int(max_steps)):
        if HALT[0] or elapsed() > T_CARRY_END_S:
            return "timeout"
        geom = cabinet_geometry(geom_pts)
        base, yaw = base_pose()
        here, _q = tcp_now(0)
        if geom is None or base is None or here is None:
            return "no_geometry"
        f_tcp, l_tcp = base_frame_xy(here, base, yaw)
        dest_f = geom["f_front"] - float(gap)
        resid_f = dest_f - f_tcp
        resid_l = float(geom["l_c"]) - l_tcp
        log("%s %d: held (%.3f, %+.3f) -> dest (%.3f, %+.3f), residual %.3f m"
            % (tag, step + 1, f_tcp, l_tcp, dest_f, float(geom["l_c"]),
               math.hypot(resid_f, resid_l)))
        if abs(resid_f) <= 0.030 and abs(resid_l) <= 0.030:
            return "ok"
        fwd = float(np.clip(resid_f, -0.18, 0.18))
        lat = float(np.clip(resid_l, -0.20, 0.20))
        if step:
            fwd *= 0.6
            lat *= 0.6
        if f_tcp + fwd > geom["f_front"] - 0.06:
            fwd = max(-0.18, geom["f_front"] - 0.06 - f_tcp)
        if abs(fwd) < 1e-3 and abs(lat) < 1e-3:
            return "ok"
        before, _b = base_pose()
        res = call("%s%d" % (tag, step + 1), navigate_relative,
                   forward_m=fwd, lateral_m=lat)
        if isinstance(res, dict):
            log("%s %d: success=%s failure=%s alternative=%s"
                % (tag, step + 1, res.get("success"), res.get("failure_code"),
                   res.get("alternative_candidate_reached")))
            if res.get("failure_code") == "PAYLOAD_CONTACT_LOST":
                log("%s: payload contact lost; base motion stops here" % tag)
                return "payload_lost"
        after, _a = base_pose()
        gain = 0.0
        if before is not None and after is not None:
            gain = float(np.linalg.norm(after[:2] - before[:2]))
        moved_total += gain
        if gain < 0.006:
            log("%s: the base did not translate (asked forward %.3f lateral %.3f)"
                % (tag, fwd, lat))
            return "stuck"
        if moved_total > 0.90:
            return "budget"
    return "max_steps"


def release_gate(geom, plan, f_here, l_here, bottom):
    inside_f = f_here >= geom["f_front"] + 0.005
    tol_l = max(0.025, plan["half_w"] - 0.020)
    inside_l = abs(l_here - geom["l_c"]) <= tol_l
    low_ok = bottom >= max(plan["floor"], plan["lip"]) - 0.035
    high_ok = bottom <= plan["top"] + 0.030
    ok = bool(inside_f and inside_l and low_ok and high_ok)
    log("release gate: forward %.3f (face %.3f +0.005) lateral %+.3f "
        "(centre %+.3f tol %.3f) bottom %.3f (rest %.3f top %.3f) -> %s"
        % (f_here, geom["f_front"], l_here, geom["l_c"], tol_l, bottom,
           plan["rest"], plan["top"], ok))
    return ok


def insert_and_release(geom_pts, cup, grip_offset, cup_h, tag,
                       prefer_arm=False, allow_base=True, deep=0.05):
    """Align, insert horizontally, descend, gate the release, verify.

    -> dict(released, verified, payload_lost, reason)
    """
    out = {"released": False, "verified": None, "payload_lost": False, "reason": ""}
    geom = cabinet_geometry(geom_pts)
    base, yaw = base_pose()
    q = orientation_now(None)
    if geom is None or base is None or q is None:
        out["reason"] = "no geometry/base/orientation"
        return out
    plan = plan_heights(geom, grip_offset, cup_h, deep)
    log("%s plan: lip %.3f floor %.3f top %.3f cup_h %.3f grip %.3f cross bottom "
        "%.3f rest %.3f inset %.3f half-width %.3f"
        % (tag, plan["lip"], plan["floor"], plan["top"], cup_h, grip_offset,
           plan["z_cross"] - grip_offset, plan["rest"], plan["inset"],
           plan["half_w"]))

    def preinsert_point():
        cur_geom = cabinet_geometry(geom_pts)
        cur_base, cur_yaw = base_pose()
        if cur_geom is None or cur_base is None:
            return None
        cur_plan = plan_heights(cur_geom, grip_offset, cup_h, deep)
        xy = from_base(cur_base, cur_yaw, cur_geom["f_front"] - 0.09,
                       cur_geom["l_c"])
        return (np.array([xy[0], xy[1], cur_plan["z_cross"]], dtype=float),
                cur_geom)

    reached = False
    if prefer_arm:
        pre = preinsert_point()
        if pre is None:
            out["reason"] = "no pre-insert point"
            return out
        reached = carry_to(pre[0], q, tag + "-pre", hop=0.15, max_hops=4)
        if not reached:
            log("%s: the pre-insert point was not reached with the base fixed" % tag)
    if not reached:
        if not allow_base:
            out["reason"] = "pre-insert unreachable with the base fixed"
            return out
        status = payload_aware_align(geom_pts, tag + "-align", gap=0.11, max_steps=4)
        log("%s: base alignment status=%s" % (tag, status))
        if status == "payload_lost":
            out["payload_lost"] = True
            out["reason"] = "PAYLOAD_CONTACT_LOST while aligning"
            return out
        if status != "ok":
            # a non-converged alignment is not a refusal: keep the incumbent's
            # behaviour of attempting the insertion from the measured pose and
            # let the release gate decide with measured values.
            log("%s: base alignment did not converge (%s); attempting the "
                "insertion from the measured pose" % (tag, status))
        pre = preinsert_point()
        if pre is None:
            out["reason"] = "no pre-insert point after alignment"
            return out
        if not carry_to(pre[0], q, tag + "-pre2", hop=0.15, max_hops=4):
            out["reason"] = "pre-insert unreachable after alignment"
            return out
    geom = cabinet_geometry(geom_pts)
    base, yaw = base_pose()
    if geom is None or base is None:
        out["reason"] = "no geometry after alignment"
        return out
    plan = plan_heights(geom, grip_offset, cup_h, deep)

    # ---- horizontal insertion, judged by measured advance ------------------
    for j, f_goal in enumerate((geom["f_front"] + 0.03,
                                geom["f_front"] + plan["inset"])):
        if HALT[0] or elapsed() > T_CARRY_END_S:
            break
        here, _h = tcp_now(0)
        if here is None:
            break
        f_now, _l_now = base_frame_xy(here, base, yaw)
        expect = float(f_goal - f_now)
        if expect <= 0.008:
            continue
        xy = from_base(base, yaw, f_goal, geom["l_c"])
        goal = np.array([xy[0], xy[1], plan["z_cross"]], dtype=float)
        ok = tcp_move(goal, orientation_now(q), "%s-insert%d" % (tag, j + 1),
                      expected_m=expect)
        if not ok:
            log("%s: insert%d was refused at %.3f m; one retry at the same aim"
                % (tag, j + 1, expect))
            ok = tcp_move(goal, orientation_now(q),
                          "%s-insert%dr" % (tag, j + 1), expected_m=expect)
        here2, _h2 = tcp_now(0)
        if here2 is None:
            break
        f_after, _l2 = base_frame_xy(here2, base, yaw)
        adv = float(f_after - f_now)
        log("%s: insert%d measured advance %.3f m (expected %.3f), tool_accept=%s"
            % (tag, j + 1, adv, expect, ok))
        if adv < max(0.008, 0.5 * expect):
            log("%s: insert%d made no accepted forward progress; the release gate "
                "will decide with the measured pose" % (tag, j + 1))

    here, _h = tcp_now(0)
    if here is None:
        out["reason"] = "TCP unreadable before the descent; keeping hold"
        return out
    f_here, l_here = base_frame_xy(here, base, yaw)
    if f_here < geom["f_front"] - 0.005:
        out["reason"] = ("the cup never reached the observed opening face "
                         "(forward %.3f < face %.3f -0.005)"
                         % (f_here, geom["f_front"]))
        log("%s: %s; keeping hold" % (tag, out["reason"]))
        return out

    lowered = lower_to(plan["z_rest"], orientation_now(q), tag + "-lower")
    here, _h = tcp_now(0)
    if here is None:
        out["reason"] = "TCP unreadable after the descent; keeping hold"
        return out
    f_here, l_here = base_frame_xy(here, base, yaw)
    bottom = float(here[2]) - float(grip_offset)
    log("%s: descent accepted=%s, measured forward %.3f lateral %+.3f cup bottom %.3f"
        % (tag, lowered, f_here, l_here, bottom))
    gate = release_gate(geom, plan, f_here, l_here, bottom)
    if not gate:
        push_xy = from_base(base, yaw, max(f_here, geom["f_front"] + 0.035),
                            geom["l_c"])
        tcp_move(np.array([push_xy[0], push_xy[1], here[2]]), orientation_now(q),
                 tag + "-press", expected_m=0.03)
        here, _h = tcp_now(0)
        if here is not None:
            f_here, l_here = base_frame_xy(here, base, yaw)
            bottom = float(here[2]) - float(grip_offset)
        gate = release_gate(geom, plan, f_here, l_here, bottom)
    if not gate:
        out["reason"] = "release gate refused; holding the cup"
        log("%s: %s" % (tag, out["reason"]))
        return out

    call(tag + "-release", open_gripper, 0)
    out["released"] = True
    q2 = orientation_now(q)
    if q2 is not None:
        tcp_move(np.array([here[0], here[1], float(here[2]) + 0.045]), q2,
                 tag + "-up", expected_m=0.045)
        back_xy = from_base(base, yaw, f_here - 0.13, l_here)
        tcp_move(np.array([back_xy[0], back_xy[1], float(here[2]) + 0.045]), q2,
                 tag + "-withdraw", expected_m=0.13)
    return out


def verify_place_bounded(cab_pts):
    """One bounded post-release check: inside / outside / unverified."""
    obs = call("verify:observe", get_env_observation)
    rgb = depth = None
    if isinstance(obs, (tuple, list)) and len(obs) >= 2:
        rgb, depth = obs[0], obs[1]
    got = locate(CUP_PROMPTS, "verify:cup", CUP_MAX_DIM_M, MIN_CUP_POINTS,
                 self_m=0.06)
    if got is None and rgb is not None:
        got = mask_locator(rgb, depth, "orange cup", CUP_POINT_PROMPTS,
                           ("orange cup", "cup"), "verify:cup-mask",
                           CUP_MAX_DIM_M, MIN_CUP_POINTS, self_m=0.06)
    if got is None:
        log("VERIFY: unverified - the cup is not segmentable from the final view")
        return "unverified"
    base, yaw = base_pose()
    if base is None:
        log("VERIFY: unverified - base pose unreadable")
        return "unverified"
    f_c, l_c2 = base_frame_xy(got["centre"], base, yaw)
    geom = cabinet_geometry(cab_pts) if cab_pts is not None else None
    if geom is None:
        log("VERIFY: unverified - cup at base-frame forward %.3f lateral %+.3f, "
            "no cabinet model" % (f_c, l_c2))
        return "unverified"
    inside = bool(f_c > geom["f_front"] + 0.010
                  and abs(l_c2 - geom["l_c"]) < 0.16
                  and (geom["z_lo"] - 0.03) < float(got["centre"][2]) < (geom["z_hi"] + 0.03))
    log("VERIFY: cup centre at base-frame forward %.3f lateral %+.3f z %.3f; "
        "cabinet face %.3f centre %+.3f -> %s"
        % (f_c, l_c2, float(got["centre"][2]), geom["f_front"], geom["l_c"],
           "inside" if inside else "outside"))
    return "inside" if inside else "outside"


# ---------------------------------------------------------------------------
# PAYLOAD_CONTACT_LOST recovery
# ---------------------------------------------------------------------------
def payload_recovery(cup, support_z, tag):
    """After payload contact loss: measure, then re-grasp from a fresh observation.

    -> (held, cup_model, candidate, why)
    """
    call(tag + ":save", save_current_observation, "payload_lost")
    in_hand = call(tag + ":in-hand", check_object_in_hand, 0)
    here, _q = tcp_now(0)
    fresh = refresh_cup(cup, tag + ":cup", support_z, max_move=1.20)
    dist_tcp = None
    if fresh is not None and here is not None:
        dist_tcp = float(np.linalg.norm(fresh["centre"] - here))
    log("%s: in_hand=%s fresh_cup=%s distance_to_tcp=%s"
        % (tag, in_hand, fresh is not None,
           "n/a" if dist_tcp is None else "%.3f" % dist_tcp))
    if fresh is None:
        if in_hand is True:
            return True, cup, None, "tool reports a hold and the cup is not separately visible"
        return False, cup, None, "no public cup evidence after payload loss"
    if dist_tcp is not None and dist_tcp < 0.10 and in_hand is not False:
        return True, cup, None, "cup still at the gripper (contact loss not reproduced)"
    call(tag + ":retract", goto_home_joint_position, 0)
    seat_lift(0.35)
    target = refresh_cup(fresh, tag + ":regrasp-view", support_z, max_move=0.60)
    if target is None:
        target = fresh
    held, cup2, cand, why = grasp_phase(target, support_z, tag + ":regrasp")
    log("%s: re-grasp held=%s (%s)" % (tag, held, why))
    return held, cup2, cand, why


# ---------------------------------------------------------------------------
# empty-handed base pre-alignment (MODE == "pre_align")
# ---------------------------------------------------------------------------
def prealign_to_cabinet(cab, cup, support_z, tag, max_steps=3):
    """Move the base (empty-handed) so the opening faces the arm, keeping the cup
    inside the arm workspace; re-localize both afterwards."""
    for step in range(int(max_steps)):
        if HALT[0] or elapsed() > T_CARRY_END_S:
            break
        geom = cabinet_geometry(cab["pts"])
        base, yaw = base_pose()
        if geom is None or base is None:
            return cab, cup
        resid_f = float(geom["f_front"]) - 0.32
        resid_l = float(geom["l_c"])
        if abs(resid_f) <= 0.040 and abs(resid_l) <= 0.040:
            log("%s %d: already aligned (residual forward %+.3f lateral %+.3f)"
                % (tag, step + 1, resid_f, resid_l))
            return cab, cup
        fwd = float(np.clip(resid_f, -0.15, 0.15))
        lat = float(np.clip(resid_l, -0.15, 0.15))
        if cup is not None:
            cup_f, cup_l = base_frame_xy(cup["centre"], base, yaw)
            # after the move the cup sits at (cup_f - fwd, cup_l - lat)
            fwd = float(np.clip(fwd, -0.15, max(0.0, cup_f - 0.18)))
            lat = float(np.clip(lat, cup_l - 0.35, cup_l + 0.35))
        if abs(fwd) < 0.015 and abs(lat) < 0.015:
            log("%s %d: the workspace guard allows no further move" % (tag, step + 1))
            return cab, cup
        res = call("%s%d" % (tag, step + 1), navigate_relative,
                   forward_m=fwd, lateral_m=lat)
        if isinstance(res, dict):
            log("%s %d: success=%s failure=%s" %
                (tag, step + 1, res.get("success"), res.get("failure_code")))
            if res.get("failure_code") == "PAYLOAD_CONTACT_LOST":
                return cab, cup
            if res.get("success") is False and not res.get("movement_performed", False):
                return cab, cup
        fresh_cup = refresh_cup(cup, tag + ":cup%d" % (step + 1), support_z,
                                max_move=1.0)
        if fresh_cup is not None:
            cup = fresh_cup
        fresh_cab = refresh_cab(cab, tag + ":cab%d" % (step + 1), support_z)
        if fresh_cab is not None:
            cab = fresh_cab
    return cab, cup


# ---------------------------------------------------------------------------
# main policy
# ---------------------------------------------------------------------------
def _run():
    """One complete attempt for the supplied task instance."""
    global RESULT, T_GRASP_END_S, T0, JOINT_GUARD, HALT

    log("=== observe (mode=%s, candidate_tool=%s) ===" % (MODE, USE_TOOL))
    obs = call("observe:start", get_env_observation)
    rgb, depth = (obs[0], obs[1]) if isinstance(obs, (tuple, list)) and len(obs) >= 2 else (None, None)
    ctx = call("room", get_room_context)
    if isinstance(ctx, dict):
        log("room: current=%r destinations=%s"
            % (ctx.get("current_room"),
               sorted((ctx.get("destinations_world_xyyaw") or {}).keys())))

    support = locate(SUPPORT_PROMPTS, "support", None, MIN_SUPPORT_POINTS,
                     min_spread=SUPPORT_MIN_SPREAD_M)
    support_z = support_top_z(support["pts"]) if support is not None else None
    cup0 = locate(CUP_PROMPTS, "cup", CUP_MAX_DIM_M, MIN_CUP_POINTS,
                  above_z=support_z)
    if cup0 is None:
        cup0 = mask_locator(rgb, depth, "orange cup", CUP_POINT_PROMPTS,
                            ("orange cup", "cup"), "cup-mask", CUP_MAX_DIM_M,
                            MIN_CUP_POINTS, above_z=support_z)
    cab0 = locate(CABINET_PROMPTS, "cabinet", CABINET_MAX_DIM_M,
                  MIN_CABINET_POINTS, above_z=support_z)
    if cab0 is None:
        cab0 = mask_locator(rgb, depth, "open cabinet", CAB_POINT_PROMPTS,
                            ("open cabinet", "cabinet"), "cabinet-mask",
                            CABINET_MAX_DIM_M, MIN_CABINET_POINTS,
                            above_z=support_z)
    log("localized at start: cup=%s cabinet=%s support=%s"
        % (cup0 is not None, cab0 is not None, support is not None))

    # ---- dock beside the cup ------------------------------------------------
    log("=== dock ===")
    dock_goal = None
    try:
        if support is not None and cup0 is not None:
            dock_goal = planned_dock(support["pts"], cup0["pts"], "dock:cup")
        elif support is not None and cab0 is not None:
            dock_goal = planned_dock(support["pts"], cab0["pts"], "dock:cabinet")
        elif support is not None:
            dock_goal = support_goal(support["pts"])
    except Exception as exc:
        log("dock planning raised: %r" % (exc,))
    docked = go_to_pose(dock_goal, "dock")
    if not docked and not HALT[0]:
        call("dock:nudge", navigate_relative, forward_m=0.15)
    log("dock reached=%s at %.1f s" % (docked, elapsed()))

    obs = call("observe:docked", get_env_observation)
    cup = None
    cab = None
    if isinstance(obs, (tuple, list)) and len(obs) >= 2 and obs[0] is not None:
        cup = locate(CUP_PROMPTS, "cup@dock", CUP_MAX_DIM_M, MIN_CUP_POINTS,
                     above_z=support_z)
        cab = locate(CABINET_PROMPTS, "cabinet@dock", CABINET_MAX_DIM_M,
                     MIN_CABINET_POINTS, above_z=support_z)
    if cup is None:
        cup = cup0
        log("cup: keeping the pre-dock model (no usable docked detection)")
    if cab is not None and not same_surface(cab, cab0):
        log("cabinet: the docked segmentation disagrees with the start model; "
            "keeping the start model")
        cab = cab0
    elif cab is None:
        cab = cab0

    # ---- optional empty-handed pre-alignment to the opening -----------------
    if MODE == "pre_align" and cab is not None and not HALT[0]:
        log("=== pre-align (empty-handed) ===")
        try:
            cab, cup = prealign_to_cabinet(cab, cup, support_z, "pre-align")
            log("pre-align: cup=%s cabinet=%s" % (cup is not None, cab is not None))
        except Exception as exc:
            log("pre-align raised: %r" % (exc,))

    # ---- grasp --------------------------------------------------------------
    log("=== grasp ===")
    moving = False
    cand = None
    if cup is not None:
        try:
            moving, cup, cand, why = grasp_phase(cup, support_z, "grasp")
            log("grasp result: held=%s (%s) at %.1f s" % (moving, why, elapsed()))
        except Exception as exc:
            log("grasp phase raised: %r" % (exc,))
    else:
        log("grasp: no localized cup")

    cup_pts, cup_h, grip_offset = cup_model(cup, cand)
    if moving:
        call("save:grasped", save_current_observation, "grasped")

    # ---- place --------------------------------------------------------------
    log("=== place ===")
    released = False
    verified = None
    if moving and cab is None and not terminated():
        cab = refresh_cab(None, "cabinet:late", support_z)
    if moving and cab is not None:
        try:
            out = insert_and_release(cab["pts"], cup, grip_offset, cup_h, "place",
                                     prefer_arm=(MODE == "arm_first"), allow_base=True)
            released = bool(out["released"])
            log("place: released=%s reason=%s" % (released, out["reason"]))
            if out["payload_lost"] and not terminated() \
                    and elapsed() < T_RECOVERY_PLACE_LATEST_S:
                log("=== payload recovery ===")
                held2, cup2, cand2, why2 = payload_recovery(cup, support_z, "payload")
                if held2 and cup2 is not None:
                    cup = cup2
                    moving = True
                    cup_pts, cup_h, grip_offset = cup_model(cup, cand2)
                    out2 = insert_and_release(cab["pts"], cup, grip_offset, cup_h,
                                              "payload-place", prefer_arm=True,
                                              allow_base=False)
                    released = released or bool(out2["released"])
                    log("payload-place: released=%s reason=%s"
                        % (out2["released"], out2["reason"]))
                    if out2["payload_lost"]:
                        log("payload-place: contact lost again; no further base motion")
                else:
                    moving = False
                    log("payload recovery: no re-grasp (%s)" % why2)
        except Exception as exc:
            log("place phase raised: %r" % (exc,))
    elif moving:
        log("place: no localized cabinet, keeping the cup in hand")
    else:
        log("place: nothing held, no placement attempted")

    # ---- bounded verification ----------------------------------------------
    log("=== verify ===")
    if released:
        call("save:placed", save_current_observation, "placed")
        try:
            verified = verify_place_bounded(cab["pts"] if cab is not None else None)
        except Exception as exc:
            log("verification raised: %r" % (exc,))
            verified = "unverified"
        log("VERIFY RESULT: %s" % verified)
    log("place finished: released=%s verified=%s at %.1f s"
        % (released, verified, elapsed()))

    if terminated():
        log("episode terminated during the policy (tool context expired)")

    RESULT = bool(released and verified != "outside")
    log("RESULT %s (mode=%s released=%s verified=%s held=%s docked=%s elapsed=%.1fs)"
        % (RESULT, MODE, released, verified, moving, docked, elapsed()))

    # ---- bounded recovery (only while the episode is alive) -----------------
    if not terminated() and elapsed() < T_RECOVERY_PLACE_LATEST_S:
        log("=== recovery ===")
        JOINT_GUARD[0] = 1.25
        try:
            if moving:
                in_hand_now = call("recovery:in-hand", check_object_in_hand, 0)
                if in_hand_now is False:
                    log("recovery: the gripper is empty (previous release); "
                        "the cup is treated as free")
                    moving = False
            if (not moving) and elapsed() < T_RECOVERY_GRASP_LATEST_S:
                T_GRASP_END_S = max(T_GRASP_END_S, 190.0)
                call("recovery:retract", goto_home_joint_position, 0)
                seat_lift(0.35)
                fresh = refresh_cup(cup, "recovery:cup", support_z, max_move=0.60)
                if fresh is None:
                    log("recovery grasp: the cup is not segmentable from this view")
                else:
                    moving, cup, cand, why = grasp_phase(fresh, support_z,
                                                         "recovery-grasp")
                    log("recovery grasp: held=%s (%s) at %.1f s"
                        % (moving, why, elapsed()))
                    if moving:
                        cup_pts, cup_h, grip_offset = cup_model(cup, cand)
                        call("save:recovery-grasped", save_current_observation,
                             "recovery_grasped")
            if moving and cab is not None and not terminated() \
                    and elapsed() < T_RECOVERY_PLACE_LATEST_S:
                lift_headroom(0.10)
                small_base_align(cab["pts"], gap=0.10, max_steps=4)
                if not (HALT[0] or elapsed() > T_RECOVERY_END_S):
                    out3 = insert_and_release(cab["pts"], cup, grip_offset, cup_h,
                                              "recovery-place", prefer_arm=True,
                                              allow_base=False)
                    log("recovery place: released=%s reason=%s"
                        % (out3["released"], out3["reason"]))
                    if out3["released"]:
                        released = True
                        verified = verify_place_bounded(cab["pts"])
                        log("recovery place: verified=%s" % verified)
            if moving and cab is not None and not released and not terminated() \
                    and elapsed() < T_RECOVERY_DROP_LATEST_S:
                lift_headroom(0.05)
                small_base_align(cab["pts"], gap=0.08, max_steps=2)
                if recovery_drop(cab["pts"], grip_offset):
                    verified = verify_place_bounded(cab["pts"])
                    log("recovery drop: verified=%s" % verified)
        except Exception as exc:
            log("recovery raised: %r" % (exc,))

        if terminated():
            log("episode terminated during the recovery")
        RESULT = RESULT or bool(released and verified != "outside")
        log("RESULT-2 %s (mode=%s released=%s verified=%s held=%s docked=%s elapsed=%.1fs)"
            % (RESULT, MODE, released, verified, moving, docked, elapsed()))


def run_task(public, tools):
    """Bind the live public API and the generated-tool runtime, then run once."""
    global PUBLIC, TOOLS, T0, HALT, RESULT, JOINT_GUARD, T_GRASP_END_S
    PUBLIC = public
    TOOLS = tools
    T0 = time.time()
    HALT[0] = False
    RESULT = False
    JOINT_GUARD[0] = 1.0
    T_GRASP_END_S = 175.0
    try:
        _run()
    except Exception as exc:
        log("policy raised: %r" % (exc,))
    return bool(RESULT)


# ===========================================================================
# A4 program layer (v2): bounded, single-decision deltas on the inherited
# policy above.  The inherited attempt_grasp_v2 keeps consuming the frozen
# candidate tool exactly as its declared output_handling requires
# (selection_index first, then the remaining indices in ranking order, no
# re-sampling inside one view, nothing executed after a rejection), so this
# layer only changes what the consumer does once one grasp view has been fully
# spent, and which high-level transport/lift decision is used:
#
#   A4_RESEAT       "first" - lower joint4 into the recorded hold regime before
#                             the first grasp view (inherited behaviour)
#                   "each"  - the same re-seat before every grasp view
#                   "none"  - keep the docked lift height, change only the view
#   A4_AXIS_GRASP   after a fully spent (non-rejected) view: re-observe the cup
#                   and spend one attempt on the consumer's own cylinder fit
#                   instead of any sampler/tool proposal
#   USE_TOOL        request the frozen candidate ranking, or use the consumer's
#                   own geometric ranking on the same action chain
#   MODE            "reseat_first" / "pre_align" / "arm_first" placement switch
# ===========================================================================
A4_RESEAT = "first"
A4_AXIS_GRASP = True
A4_AXIS_MARGIN_S = 12.0
A4_AXIS_PREGRASP_M = 0.06


def a4_cup_frame(pts):
    """Cylinder fit of the observed cup cloud.

    Returns dict(cx, cy, radius, top, bottom, closing) or None.  Everything is
    derived from the current public surface observation; no entity truth and no
    sampler candidate is used.
    """
    p = finite_points(pts)
    if p is None or len(p) < 10:
        return None
    z = p[:, 2]
    top = float(np.percentile(z, 98.0))
    bottom = float(np.percentile(z, 5.0))
    rim = p[z >= top - 0.020]
    if len(rim) < 10:
        rim = p
    cx = float(np.median(rim[:, 0]))
    cy = float(np.median(rim[:, 1]))
    d = rim[:, :2] - np.array([cx, cy], dtype=float)
    radius = float(np.percentile(np.hypot(d[:, 0], d[:, 1]), 80.0))
    closing = np.array([1.0, 0.0])
    try:
        if len(rim) >= 10:
            cov = d.T @ d / float(len(d))
            w, v = np.linalg.eigh(cov)
            closing = np.asarray(v[:, int(np.argmax(w))], dtype=float)
    except Exception:
        closing = np.array([1.0, 0.0])
    n = float(np.linalg.norm(closing))
    closing = closing / n if n > 1e-6 else np.array([1.0, 0.0])
    return {"cx": cx, "cy": cy, "radius": max(radius, 0.012),
            "top": top, "bottom": bottom, "closing": closing}


def a4_axis_grasp(cup):
    """Own top-down grasp on the observed cup axis (Lift2 TCP +X = approach down).

    Closing axis (+Y) is the visible rim major axis, so the fingers straddle the
    observed wall; the grasp height sits below the observed rim by a fixed
    fraction of the observed cup height.
    """
    if cup is None or Rot is None:
        return None
    fit = a4_cup_frame(cup.get("pts"))
    if fit is None:
        log("axis grasp: the observed cup cloud is too small for a cylinder fit")
        return None
    a = np.array([0.0, 0.0, -1.0])
    c = np.array([float(fit["closing"][0]), float(fit["closing"][1]), 0.0])
    c = c - a * float(np.dot(a, c))
    n = float(np.linalg.norm(c))
    c = c / n if n > 1e-6 else np.array([1.0, 0.0, 0.0])
    b = np.cross(a, c)
    try:
        q = Rot.from_matrix(np.column_stack([a, c, b])).as_quat()
    except Exception:
        log("axis grasp: no quaternion from the fitted frame")
        return None
    nq = float(np.linalg.norm(q))
    if nq < 1e-6:
        return None
    q = q / nq
    height = max(0.010, float(fit["top"]) - float(fit["bottom"]))
    gz = float(np.clip(float(fit["top"]) - 0.35 * height,
                       float(fit["bottom"]) + 0.020, float(fit["top"]) - 0.004))
    g_pos = np.array([fit["cx"], fit["cy"], gz], dtype=float)
    pre_pos = g_pos - float(A4_AXIS_PREGRASP_M) * a
    log("axis grasp: fit centre (%.3f, %.3f) r %.3f top %.3f bottom %.3f -> "
        "grasp (%.3f, %.3f, %.3f)"
        % (fit["cx"], fit["cy"], fit["radius"], fit["top"], fit["bottom"],
           g_pos[0], g_pos[1], g_pos[2]))
    return {"idx": -2, "g_pos": g_pos, "g_q": q, "pregrasp": (pre_pos, q),
            "down": -1.0, "dxy": 0.0}


def grasp_phase(cup, support_z, tag):
    """Bounded grasp ladder: change observation/standoff between views and, once
    a view is fully spent, ground one attempt on the consumer's own cylinder fit.

    -> (held, cup_model, candidate, why)
    """
    if cup is None:
        return False, None, None, "no cup model"
    if A4_RESEAT in ("first", "each"):
        call(tag + ":retract0", goto_home_joint_position, 0)
        seat_lift(LIFT_SEAT_M)
        fresh = refresh_cup(cup, tag + ":reseat", support_z)
        if fresh is not None:
            cup = fresh
            log("%s: cup observation refreshed after the pre-grasp lift re-seat" % tag)
        else:
            log("%s: pre-grasp re-seat kept the earlier cup model" % tag)
    else:
        log("%s: no pre-grasp lift re-seat (A4_RESEAT=%s)" % (tag, A4_RESEAT))
    axis_used = False
    for vi in range(GRASP_VIEW_LIMIT):
        if HALT[0] or elapsed() > T_GRASP_END_S:
            log("%s: grasp ladder stopped at view %d (halt=%s elapsed=%.1f)"
                % (tag, vi, HALT[0], elapsed()))
            break
        params = GRASP_VIEWS[vi]
        if vi > 0:
            call("%s:retract%d" % (tag, vi), goto_home_joint_position, 0)
            if A4_RESEAT == "each":
                seat_lift(LIFT_SEAT_M)
            moved = call("%s:nudge%d" % (tag, vi), navigate_relative,
                         forward_m=-0.05, lateral_m=0.05)
            if isinstance(moved, dict):
                log("%s: view-change nudge success=%s failure=%s"
                    % (tag, moved.get("success"), moved.get("failure_code")))
            fresh = refresh_cup(cup, "%s:view%d" % (tag, vi), support_z)
            if fresh is not None:
                cup = fresh
            else:
                log("%s: view %d keeps the earlier cup model" % (tag, vi))
        res, cand, held, why, rejected = attempt_grasp_v2(
            cup, "%s:v%d" % (tag, vi), params, GRASP_CANDIDATES_PER_VIEW)
        log("%s: view %d held=%s (%s)" % (tag, vi, held, why))
        if held:
            return True, cup, cand, why
        if rejected:
            # the frozen contract forbids executing anything from a rejected
            # view: only a new observation may be turned into another attempt.
            log("%s: view %d was a candidate rejection; no candidate and no "
                "axis grasp from this view" % (tag, vi))
            continue
        if not A4_AXIS_GRASP or axis_used or HALT[0]:
            continue
        if elapsed() > T_GRASP_END_S - float(A4_AXIS_MARGIN_S):
            log("%s: no budget left for the axis grasp" % tag)
            continue
        axis_used = True
        # fresh public observation before spending another attempt
        call("%s:axis-retract" % tag, goto_home_joint_position, 0)
        fresh = refresh_cup(cup, "%s:axis-view" % tag, support_z)
        if fresh is not None:
            cup = fresh
        cand_axis = a4_axis_grasp(cup)
        if cand_axis is None:
            log("%s: no axis grasp candidate; continuing the view ladder" % tag)
            continue
        _r, c_axis, held_axis, why_axis = _run_ranked_v2(
            [cand_axis], cup, tag + ":axis", 1)
        log("%s: axis grasp held=%s (%s)" % (tag, held_axis, why_axis))
        if held_axis:
            return True, cup, c_axis, why_axis
    return False, cup, None, "no verified hold after the bounded grasp ladder"


# ---- program_03 ----
# Same as program_01 except the lift is not re-seated before the first grasp
# view: the ladder starts from the docked lift height and only retracts, changes
# standoff/top_k and re-observes between views, plus the cloud-grounded axis
# attempt after a spent view.  Hypothesis: the recorded joint4 0.333-0.40 m hold
# regime does not transfer, and a pre-grasp lift descent wastes the first view.
MODE = "reseat_first"
USE_TOOL = True
A4_RESEAT = "none"
A4_AXIS_GRASP = True

```

## trace_sources

[{"execution_id": "c2b40c55018f3b383ff1b780e0bb54e585faa887f50b05308f47e59c390f205f", "view_program_id": "8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87", "source_program_hash": "8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87", "record_id": "global:T01", "source_query": {"source": "sample:8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87"}}, {"execution_id": "a0de84b3f344176c7de53143686d1b80fb87edd4e906d81b2a30ed8064f9cba0", "view_program_id": "b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195", "source_program_hash": "b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195", "record_id": "global:T02", "source_query": {"source": "sample:b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195"}}, {"execution_id": "8638de32440d13f1a6a22fb900b9d5de662b57de0f4fc2539dc7dc7e72081ccf", "view_program_id": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "source_program_hash": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "record_id": "global:T03", "source_query": {"source": "sample:71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0"}}, {"execution_id": "89fe43a6723d22362cb84b946c1d091b9f9309f9582ae218d83eb6ca40076a13", "view_program_id": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "source_program_hash": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "record_id": "global:T04", "source_query": {"source": "sample:71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0"}}, {"execution_id": "2ea7ee0f9b9d08beca7ac6e8f8082669003680743e83ca2d6de42f64faa2fa23", "view_program_id": "b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195", "source_program_hash": "b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195", "record_id": "global:T05", "source_query": {"source": "sample:b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195"}}, {"execution_id": "efbada8d3512046daf47cebb4033b910fa0645ceb629ca8222c21e393c51215e", "view_program_id": "3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07", "source_program_hash": "3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07", "record_id": "global:T06", "source_query": {"source": "sample:3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07"}}, {"execution_id": "148819c9a252537d012a191764abfbb897c83763dd8d5da0fc9b8b6d892654b3", "view_program_id": "3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07", "source_program_hash": "3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07", "record_id": "global:T07", "source_query": {"source": "sample:3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07"}}, {"execution_id": "71bf6edb31316b8600a25745f1af42ca99af959df44209158b51ed048e89362e", "view_program_id": "8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87", "source_program_hash": "8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87", "record_id": "global:T08", "source_query": {"source": "sample:8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87"}}, {"execution_id": "206ffeabb96cebf591761fa16c7cd7c964a0a31f1ba775077909c6816d00f112", "view_program_id": "3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07", "source_program_hash": "3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07", "record_id": "global:T09", "source_query": {"source": "sample:3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07"}}, {"execution_id": "c6ca03ee374105d04497518361e76e63f2d06c1f6df2fb4c3a58a1a531b4541c", "view_program_id": "3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07", "source_program_hash": "3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07", "record_id": "global:T10", "source_query": {"source": "sample:3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07"}}, {"execution_id": "6be49471c55df810d152eaef1c23204b2f1084038f5328eda94690598631c31e", "view_program_id": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "source_program_hash": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "record_id": "global:T11", "source_query": {"source": "sample:71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0"}}, {"execution_id": "403f00f0450bd429b8e31e715f5191a65fe2c84fcda9cf36f2ccd4b0cef1aff4", "view_program_id": "8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87", "source_program_hash": "8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87", "record_id": "global:T12", "source_query": {"source": "sample:8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87"}}, {"execution_id": "2b881af25ab18915c187e50c69f34590851a8b8dc1514a6fbeabe5048847deb4", "view_program_id": "8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87", "source_program_hash": "8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87", "record_id": "global:T13", "source_query": {"source": "sample:8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87"}}, {"execution_id": "730cea80e98caf990fc140549cf2e8be14dea67eda3d71919e433a9de3305f55", "view_program_id": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "source_program_hash": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "record_id": "global:T14", "source_query": {"source": "sample:71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0"}}, {"execution_id": "f8fe5cf3eb924dbfef1af07b5238d56fb04dca21fba2e4dcef6bf438ad85c565", "view_program_id": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "source_program_hash": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "record_id": "global:T15", "source_query": {"source": "sample:71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0"}}, {"execution_id": "1dc8d225dc056132d808f6954d267c8988176bc68f6fbcfba53766e900f57711", "view_program_id": "b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195", "source_program_hash": "b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195", "record_id": "global:T16", "source_query": {"source": "sample:b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195"}}, {"execution_id": "a8c7c8f24d3281193c196a58b73d0e28c5633cec7a480e93caa888bb0a430af1", "view_program_id": "3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07", "source_program_hash": "3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07", "record_id": "global:T17", "source_query": {"source": "sample:3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07"}}, {"execution_id": "92d82e9b367928b10e26c17791de45d519bf26e766bb09da582d73415a208cbf", "view_program_id": "3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07", "source_program_hash": "3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07", "record_id": "global:T18", "source_query": {"source": "sample:3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07"}}, {"execution_id": "9818f8107eda5a6a23fc372334d5a8d6b84eb34854724217931167e12c46a6f7", "view_program_id": "8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87", "source_program_hash": "8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87", "record_id": "global:T19", "source_query": {"source": "sample:8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87"}}, {"execution_id": "6d6d4191552c9c6a4d47c5d4ad2598ea832be49052f4195c660367e3356f7ef1", "view_program_id": "b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195", "source_program_hash": "b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195", "record_id": "global:T20", "source_query": {"source": "sample:b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195"}}, {"execution_id": "ed227273e2297ce7b490d1682b9ee22c6bdfc8765634cd87a399adbb9cb58bde", "view_program_id": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "source_program_hash": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "record_id": "global:T21", "source_query": {"source": "sample:71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0"}}, {"execution_id": "42a68224dbadc274f0c7b450b4b87bae08e955ed6005f1f111da6f597e688bdd", "view_program_id": "8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87", "source_program_hash": "8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87", "record_id": "global:T22", "source_query": {"source": "sample:8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87"}}, {"execution_id": "6144bddf4866dc1f71a365749bdee1160c17b69182099598abff5ad4446635fb", "view_program_id": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "source_program_hash": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "record_id": "global:T23", "source_query": {"source": "sample:71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0"}}, {"execution_id": "4bcd688614845708bc49a07f851123c808aefdafda63762ed43f02972b2e7b64", "view_program_id": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "source_program_hash": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "record_id": "global:T24", "source_query": {"source": "sample:71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0"}}, {"execution_id": "a680c41b59073eeedc7554d0d2a001ad6f6124fab92aa68be2c7d8464520e062", "view_program_id": "8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87", "source_program_hash": "8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87", "record_id": "global:T25", "source_query": {"source": "sample:8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87"}}, {"execution_id": "d967db449ba4d7c9c5adf5bff6c33058f03961fb49fe341b7ec0dae25c787b1a", "view_program_id": "3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07", "source_program_hash": "3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07", "record_id": "global:T26", "source_query": {"source": "sample:3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07"}}, {"execution_id": "a48ec1ed05ec01baa3b4e4bcfca7548ef755c24489271c87854aa5efee38e249", "view_program_id": "b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195", "source_program_hash": "b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195", "record_id": "global:T27", "source_query": {"source": "sample:b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195"}}, {"execution_id": "0d0713935238a79411b198af718c5149e2d4a1a9a881fbcb58abd2427b38f8a9", "view_program_id": "8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87", "source_program_hash": "8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87", "record_id": "global:T28", "source_query": {"source": "sample:8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87"}}, {"execution_id": "d3f166365297e703347f57469a7c59d4c85ff38362294e6a7a6d7b8acc6cd2da", "view_program_id": "b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195", "source_program_hash": "b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195", "record_id": "global:T29", "source_query": {"source": "sample:b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195"}}, {"execution_id": "f0fd11266698017b07eb9f68eae3fc1c44595dda235663e2545d0d86dacbdb11", "view_program_id": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "source_program_hash": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "record_id": "global:T30", "source_query": {"source": "sample:71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0"}}, {"execution_id": "13cfccb6ecf7a19c486a4c14e96408ab515e615c5dcc7be6442f42272888b290", "view_program_id": "3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07", "source_program_hash": "3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07", "record_id": "global:T31", "source_query": {"source": "sample:3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07"}}, {"execution_id": "aa22148316f2ff657a30fd36692b39c9a31436ee0fc3a25cea3206453641b901", "view_program_id": "b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195", "source_program_hash": "b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195", "record_id": "global:T32", "source_query": {"source": "sample:b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195"}}, {"execution_id": "63564a97cfb5660c7584d015a60c0552cabf9f41dfe0ffe40772097e00f89ca2", "view_program_id": "8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87", "source_program_hash": "8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87", "record_id": "global:T33", "source_query": {"source": "sample:8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87"}}, {"execution_id": "c8763779e835279cf0cdeecad7da53681ab57e434d66cfa0fa7ede1e74632ec1", "view_program_id": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "source_program_hash": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "record_id": "global:T34", "source_query": {"source": "sample:71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0"}}, {"execution_id": "9e11db5a2ae37d73b30701d37360c4842c9c7aba5e77ece2460e378ba33ee1f7", "view_program_id": "3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07", "source_program_hash": "3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07", "record_id": "global:T35", "source_query": {"source": "sample:3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07"}}, {"execution_id": "c091aff663a51071776c355ffd4406af05f4d5df680b48aa085f9574f1db72b8", "view_program_id": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "source_program_hash": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "record_id": "global:T36", "source_query": {"source": "sample:71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0"}}]

## sampled_programs

[{"source_program_hash": "8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87", "record_ids": ["global:T01", "global:T08", "global:T12", "global:T13", "global:T19", "global:T22", "global:T25", "global:T28", "global:T33"], "execution_ids": ["c2b40c55018f3b383ff1b780e0bb54e585faa887f50b05308f47e59c390f205f", "71bf6edb31316b8600a25745f1af42ca99af959df44209158b51ed048e89362e", "403f00f0450bd429b8e31e715f5191a65fe2c84fcda9cf36f2ccd4b0cef1aff4", "2b881af25ab18915c187e50c69f34590851a8b8dc1514a6fbeabe5048847deb4", "9818f8107eda5a6a23fc372334d5a8d6b84eb34854724217931167e12c46a6f7", "42a68224dbadc274f0c7b450b4b87bae08e955ed6005f1f111da6f597e688bdd", "a680c41b59073eeedc7554d0d2a001ad6f6124fab92aa68be2c7d8464520e062", "0d0713935238a79411b198af718c5149e2d4a1a9a881fbcb58abd2427b38f8a9", "63564a97cfb5660c7584d015a60c0552cabf9f41dfe0ffe40772097e00f89ca2"], "view_program_ids": ["8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87"], "source_query": {"source": "sample:8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87"}}, {"source_program_hash": "b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195", "record_ids": ["global:T02", "global:T05", "global:T16", "global:T20", "global:T27", "global:T29", "global:T32"], "execution_ids": ["a0de84b3f344176c7de53143686d1b80fb87edd4e906d81b2a30ed8064f9cba0", "2ea7ee0f9b9d08beca7ac6e8f8082669003680743e83ca2d6de42f64faa2fa23", "1dc8d225dc056132d808f6954d267c8988176bc68f6fbcfba53766e900f57711", "6d6d4191552c9c6a4d47c5d4ad2598ea832be49052f4195c660367e3356f7ef1", "a48ec1ed05ec01baa3b4e4bcfca7548ef755c24489271c87854aa5efee38e249", "d3f166365297e703347f57469a7c59d4c85ff38362294e6a7a6d7b8acc6cd2da", "aa22148316f2ff657a30fd36692b39c9a31436ee0fc3a25cea3206453641b901"], "view_program_ids": ["b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195"], "source_query": {"source": "sample:b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195"}}, {"source_program_hash": "71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "record_ids": ["global:T03", "global:T04", "global:T11", "global:T14", "global:T15", "global:T21", "global:T23", "global:T24", "global:T30", "global:T34", "global:T36"], "execution_ids": ["8638de32440d13f1a6a22fb900b9d5de662b57de0f4fc2539dc7dc7e72081ccf", "89fe43a6723d22362cb84b946c1d091b9f9309f9582ae218d83eb6ca40076a13", "6be49471c55df810d152eaef1c23204b2f1084038f5328eda94690598631c31e", "730cea80e98caf990fc140549cf2e8be14dea67eda3d71919e433a9de3305f55", "f8fe5cf3eb924dbfef1af07b5238d56fb04dca21fba2e4dcef6bf438ad85c565", "ed227273e2297ce7b490d1682b9ee22c6bdfc8765634cd87a399adbb9cb58bde", "6144bddf4866dc1f71a365749bdee1160c17b69182099598abff5ad4446635fb", "4bcd688614845708bc49a07f851123c808aefdafda63762ed43f02972b2e7b64", "f0fd11266698017b07eb9f68eae3fc1c44595dda235663e2545d0d86dacbdb11", "c8763779e835279cf0cdeecad7da53681ab57e434d66cfa0fa7ede1e74632ec1", "c091aff663a51071776c355ffd4406af05f4d5df680b48aa085f9574f1db72b8"], "view_program_ids": ["71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0"], "source_query": {"source": "sample:71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0"}}, {"source_program_hash": "3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07", "record_ids": ["global:T06", "global:T07", "global:T09", "global:T10", "global:T17", "global:T18", "global:T26", "global:T31", "global:T35"], "execution_ids": ["efbada8d3512046daf47cebb4033b910fa0645ceb629ca8222c21e393c51215e", "148819c9a252537d012a191764abfbb897c83763dd8d5da0fc9b8b6d892654b3", "206ffeabb96cebf591761fa16c7cd7c964a0a31f1ba775077909c6816d00f112", "c6ca03ee374105d04497518361e76e63f2d06c1f6df2fb4c3a58a1a531b4541c", "a8c7c8f24d3281193c196a58b73d0e28c5633cec7a480e93caa888bb0a430af1", "92d82e9b367928b10e26c17791de45d519bf26e766bb09da582d73415a208cbf", "d967db449ba4d7c9c5adf5bff6c33058f03961fb49fe341b7ec0dae25c787b1a", "13cfccb6ecf7a19c486a4c14e96408ab515e615c5dcc7be6442f42272888b290", "9e11db5a2ae37d73b30701d37360c4842c9c7aba5e77ece2460e378ba33ee1f7"], "view_program_ids": ["3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07"], "source_query": {"source": "sample:3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07"}}]

## Available materials

{"available_sections": ["analysis_summary", "candidate_associations", "candidate_contracts", "coordinate_definitions", "deliverables", "feedback", "incumbent_sample_coverage", "objective", "pool_notes", "problem_summaries", "program", "program_results", "program_source", "record_binding", "record_summary", "results", "sampled_programs", "tools", "trace_sources"], "sources": ["incumbent", "program:policy.py", "runtime:ours_public_api.py", "runtime:prepare_1a99224f713d575153202f9aa6bf884114854d2d8e1c34be14e1c361315a4585.py", "runtime:public_codec.py", "runtime:runtime.py", "runtime:tool_1a99224f713d575153202f9aa6bf884114854d2d8e1c34be14e1c361315a4585.py", "runtime:validation.py", "trial_w01_p01", "sample:8651f6b0c357509bc7f2c1558f85e537201fa6882ac2a25373ac29f0217d2e87", "sample:b26b1e6bc27be2625176359462ee48fbf85ef93a262a2e1b58f18be0d35be195", "sample:71bdad271e9bead6f8f67aa893c9cff360a5b0bb58b37d1c83b642788dd27ca0", "sample:3eb239a904f7c2120cf6f56f8e62111d233fd197a920a31315e906a3e3d02b07"], "query_types": ["sections", "tools", "records", "source"]}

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

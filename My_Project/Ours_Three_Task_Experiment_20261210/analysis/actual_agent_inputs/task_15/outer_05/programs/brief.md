# A4 stage brief

Source version: cd4c2b2f77759d1a4515d33910b1e6b7ecb2638cb5751efe7cabb80f859fb856

Evaluation version: None

Registered content paths and diagnostic file locations are workspace relative, including inputs/. Recorded path strings inside public observations are data, not read grants. Case api=None for A3; A12 can resolve its own authorized references.

## objective

{"task": "Put the orange cup into the open cabinet.", "problem": null, "target": null}

## program

{"entry": {"program_id": "234d8d0a05c8254261be721eb743c1b4fa9c900327c8173fbb827325bff12896", "file": "inputs/programs/234d8d0a05c8254261be721eb743c1b4fa9c900327c8173fbb827325bff12896/policy.py", "inherited_aliases": {"trial_w01_p01": "6d5a70bc32481a19dfd07cfb248f609bab8c9851d7aa22d4275a4c06c8686fde", "trial_w02_p01": "d2d826d26995177a66a7a2595960d57263869c7b0290b129b9e54d576028eb7f", "trial_w03_p01": "51490bf956b722749d786444ad6b133d0c347969f74c61175dcb1c57c575dc79"}}, "functions": [{"name": "log", "line": 115}, {"name": "elapsed", "line": 122}, {"name": "terminated", "line": 126}, {"name": "call", "line": 130}, {"name": "flat", "line": 150}, {"name": "arr3", "line": 166}, {"name": "finite_points", "line": 170}, {"name": "base_pose", "line": 188}, {"name": "base_axes", "line": 211}, {"name": "tcp_now", "line": 216}, {"name": "joints_now", "line": 229}, {"name": "joint_state_sane", "line": 235}, {"name": "restore_joint_range", "line": 254}, {"name": "lift_tcp_to", "line": 281}, {"name": "xyzw_to_wxyz", "line": 316}, {"name": "to_base_xy", "line": 323}, {"name": "from_base", "line": 332}, {"name": "base_frame_xy", "line": 338}, {"name": "tcp_clear_of_self", "line": 344}, {"name": "support_top_z", "line": 358}, {"name": "pose_cloud", "line": 383}, {"name": "locate", "line": 423}, {"name": "best_mask", "line": 433}, {"name": "mask_locator", "line": 456}, {"name": "same_surface", "line": 513}, {"name": "go_to_pose", "line": 535}, {"name": "planned_dock", "line": 554}, {"name": "support_goal", "line": 573}, {"name": "face_down_quat", "line": 596}, {"name": "rank_grasps", "line": 608}, {"name": "fallback_grasp", "line": 654}, {"name": "grasp_verdict", "line": 670}, {"name": "verify_hold", "line": 677}, {"name": "attempt_grasp", "line": 711}, {"name": "step_ok", "line": 746}, {"name": "orientation_now", "line": 756}, {"name": "joint_rung", "line": 769}, {"name": "tcp_move", "line": 811}, {"name": "carry_to", "line": 847}, {"name": "lower_to", "line": 866}, {"name": "cabinet_geometry", "line": 888}, {"name": "align_for_insert", "line": 960}, {"name": "insert_plan", "line": 1024}, {"name": "prealign_height", "line": 1053}, {"name": "base_lift_place", "line": 1079}, {"name": "carry_insert", "line": 1195}, {"name": "verify_place", "line": 1332}, {"name": "lift_headroom", "line": 1368}, {"name": "small_base_align", "line": 1393}, {"name": "recovery_geom", "line": 1436}, {"name": "recovery_place", "line": 1455}, {"name": "recovery_drop", "line": 1528}, {"name": "quat_xyzw_to_matrix", "line": 1559}, {"name": "read_decision", "line": 1575}, {"name": "candidate_grasp", "line": 1621}, {"name": "seat_lift_for_grasp", "line": 1702}, {"name": "grasp_attempt", "line": 1729}, {"name": "_bind_public", "line": 1756}, {"name": "run_task", "line": 1777}, {"name": "_run_body", "line": 1787}], "inherited_aliases": {"trial_w01_p01": "6d5a70bc32481a19dfd07cfb248f609bab8c9851d7aa22d4275a4c06c8686fde", "trial_w02_p01": "d2d826d26995177a66a7a2595960d57263869c7b0290b129b9e54d576028eb7f", "trial_w03_p01": "51490bf956b722749d786444ad6b133d0c347969f74c61175dcb1c57c575dc79"}}

## record_binding

{"packet_id": "fdc2418be17b339e19b565e3cfdc41edfdcc27b26ebcef67c9a115d23c0a511e", "snapshot_id": "d083a468c7c81000807da5573aa5b594c6cfe950456608cccfa92ac17e2d92d6", "scope": "global", "root": "inputs/rebuffer/global/", "manifest_sha256": "8e29712fdf93101cc4baec9a9db448ea10c32d5d915a4a6fc6260b2694bec99c"}

## record_summary

{"packet_id": "fdc2418be17b339e19b565e3cfdc41edfdcc27b26ebcef67c9a115d23c0a511e", "snapshot_id": "d083a468c7c81000807da5573aa5b594c6cfe950456608cccfa92ac17e2d92d6", "scope": "global", "schema_version": "ours-public-execution-v3-audit", "layout_revision": "ours-three-level-records-v3-audit", "summary_revision": "program-usage-cohort-provenance-v1", "source_waves": ["ca8e475fe0cb89e889225b46f5895fcf432143d522829cea69a98ba1185acbc0", "5aaed1e669548aa0cc3aaa66ebe7950f4e42bfad58cb1647dff7e44501d18260", "a6bfb70f1c3421c6fc1e3a9491701e7c5f895ee79bd94211d51f9e7664b5a38b"], "selected_execution_set_id": "8e84bdf72b3256175488ff9b4070063ea50c6356eca94a556b520f4502841df2", "sampled_records": {"denominator": 36, "executions": 36, "mean_progress": 0.2222222222222222, "mean_progress_exact": "2/9", "progress_missing_n": 0, "progress_present_n": 36, "success_n": 8, "task_outcomes": {"failure": 28, "success": 8}}, "history_records": {"coverage": "recent three waves, deduplicated by execution_id", "denominator": 168, "executions": 168, "mean_progress": 0.13690476190476192, "mean_progress_exact": "23/168", "progress_missing_n": 0, "progress_present_n": 168, "success_n": 23, "task_outcomes": {"failure": 145, "success": 23}}, "official_cohorts": [{"programs": [{"denominator": 12, "executions": 12, "fresh_execution_n": 0, "mean_progress": 0.16666666666666666, "mean_progress_exact": "1/6", "program_id": "5d03af83d61f0c617643e9eb0ca8b71b1ea7dcdb2f3f3244c106e1e756acdbe2", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 12, "success_n": 2, "task_outcomes": {"failure": 10, "success": 2}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.16666666666666666, "mean_progress_exact": "1/6", "program_id": "5f95f6571d9b1c47b64499934141f09cb06edf6db95acf894323820778447c6a", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 2, "task_outcomes": {"failure": 10, "success": 2}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.25, "mean_progress_exact": "1/4", "program_id": "99a4756406eb8af59a275674e138bb547c0ea8d97ad0794173ef735346a818db", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 3, "task_outcomes": {"failure": 9, "success": 3}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.08333333333333333, "mean_progress_exact": "1/12", "program_id": "af3637ba5bdf51075047214c4d223127b692a872c00a646655e5844ec2b6032b", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 1, "task_outcomes": {"failure": 11, "success": 1}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.08333333333333333, "mean_progress_exact": "1/12", "program_id": "b2b403113c0e5c2fbb44979af7e86380118069d2243031f8c04c57a63f8584c8", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 1, "task_outcomes": {"failure": 11, "success": 1}}], "wave_id": "ca8e475fe0cb89e889225b46f5895fcf432143d522829cea69a98ba1185acbc0"}, {"programs": [{"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.08333333333333333, "mean_progress_exact": "1/12", "program_id": "0e884830a618f6fb13c620282f42c36378da0ef1904992a958169c51869a49f7", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 1, "task_outcomes": {"failure": 11, "success": 1}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.3333333333333333, "mean_progress_exact": "1/3", "program_id": "234d8d0a05c8254261be721eb743c1b4fa9c900327c8173fbb827325bff12896", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 4, "task_outcomes": {"failure": 8, "success": 4}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.08333333333333333, "mean_progress_exact": "1/12", "program_id": "595537120a25bed79ea9ab0f5541556c15be5c92d9b192b13c74833ef869f3e1", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 1, "task_outcomes": {"failure": 11, "success": 1}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 0, "mean_progress": 0.25, "mean_progress_exact": "1/4", "program_id": "99a4756406eb8af59a275674e138bb547c0ea8d97ad0794173ef735346a818db", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 12, "success_n": 3, "task_outcomes": {"failure": 9, "success": 3}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.0, "mean_progress_exact": "0", "program_id": "bb0604bc4148130d3bb5d128e9b0d1f054f0350188af5dca55fe6761ca95f6bf", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 0, "task_outcomes": {"failure": 12}}], "wave_id": "5aaed1e669548aa0cc3aaa66ebe7950f4e42bfad58cb1647dff7e44501d18260"}, {"programs": [{"denominator": 12, "executions": 12, "fresh_execution_n": 0, "mean_progress": 0.3333333333333333, "mean_progress_exact": "1/3", "program_id": "234d8d0a05c8254261be721eb743c1b4fa9c900327c8173fbb827325bff12896", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 12, "success_n": 4, "task_outcomes": {"failure": 8, "success": 4}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.08333333333333333, "mean_progress_exact": "1/12", "program_id": "2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 1, "task_outcomes": {"failure": 11, "success": 1}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.08333333333333333, "mean_progress_exact": "1/12", "program_id": "53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 1, "task_outcomes": {"failure": 11, "success": 1}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.25, "mean_progress_exact": "1/4", "program_id": "c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 3, "task_outcomes": {"failure": 9, "success": 3}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.16666666666666666, "mean_progress_exact": "1/6", "program_id": "eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 2, "task_outcomes": {"failure": 10, "success": 2}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.08333333333333333, "mean_progress_exact": "1/12", "program_id": "f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 1, "task_outcomes": {"failure": 11, "success": 1}}], "wave_id": "a6bfb70f1c3421c6fc1e3a9491701e7c5f895ee79bd94211d51f9e7664b5a38b"}], "sampled_program_statistics": [{"coverage": "selected sample only", "executions": 7, "generated_tool_calls": 10, "record_ids": ["global:T07", "global:T08", "global:T12", "global:T19", "global:T24", "global:T33", "global:T34"], "source_program_hash": "2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64", "tools": [{"calls": 10, "execution_effect": {"joint_outcomes": {}, "known_coverage": null, "outcomes": {}, "requested": false, "status": "not_requested"}, "executions_with_calls": 7, "output_quality": {"joint_outcomes": {}, "known_coverage": 1.0, "outcomes": {"pass": 10}, "requested": true, "status": "observed"}, "query": {"records": ["global:T07:F01", "global:T07:F02", "global:T08:F01", "global:T12:F01", "global:T19:F01", "global:T24:F01", "global:T24:F02", "global:T33:F01", "global:T33:F02", "global:T34:F01"]}, "runtime": {"attempted": 10, "statuses": {"returned": 10}}, "tool_version": "183f6dce933e0fe04d928bafde0a701e116aac0a52727360afc913b402b2177b"}], "view_program_ids": ["2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64"]}, {"coverage": "selected sample only", "executions": 6, "generated_tool_calls": 11, "record_ids": ["global:T02", "global:T03", "global:T18", "global:T21", "global:T26", "global:T32"], "source_program_hash": "53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b", "tools": [{"calls": 11, "execution_effect": {"joint_outcomes": {}, "known_coverage": null, "outcomes": {}, "requested": false, "status": "not_requested"}, "executions_with_calls": 6, "output_quality": {"joint_outcomes": {}, "known_coverage": 1.0, "outcomes": {"pass": 11}, "requested": true, "status": "observed"}, "query": {"records": ["global:T02:F01", "global:T02:F02", "global:T03:F01", "global:T18:F01", "global:T18:F02", "global:T21:F01", "global:T21:F02", "global:T26:F01", "global:T26:F02", "global:T32:F01", "global:T32:F02"]}, "runtime": {"attempted": 11, "statuses": {"returned": 11}}, "tool_version": "183f6dce933e0fe04d928bafde0a701e116aac0a52727360afc913b402b2177b"}], "view_program_ids": ["53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b"]}, {"coverage": "selected sample only", "executions": 9, "generated_tool_calls": 0, "record_ids": ["global:T01", "global:T06", "global:T13", "global:T15", "global:T16", "global:T22", "global:T25", "global:T30", "global:T35"], "source_program_hash": "c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc", "tools": [], "view_program_ids": ["c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc"]}, {"coverage": "selected sample only", "executions": 7, "generated_tool_calls": 10, "record_ids": ["global:T04", "global:T05", "global:T11", "global:T17", "global:T23", "global:T27", "global:T31"], "source_program_hash": "eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd", "tools": [{"calls": 10, "execution_effect": {"joint_outcomes": {}, "known_coverage": null, "outcomes": {}, "requested": false, "status": "not_requested"}, "executions_with_calls": 7, "output_quality": {"joint_outcomes": {}, "known_coverage": 1.0, "outcomes": {"pass": 10}, "requested": true, "status": "observed"}, "query": {"records": ["global:T04:F01", "global:T05:F01", "global:T11:F01", "global:T11:F02", "global:T17:F01", "global:T23:F01", "global:T27:F01", "global:T27:F02", "global:T31:F01", "global:T31:F02"]}, "runtime": {"attempted": 10, "statuses": {"returned": 10}}, "tool_version": "183f6dce933e0fe04d928bafde0a701e116aac0a52727360afc913b402b2177b"}], "view_program_ids": ["eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd"]}, {"coverage": "selected sample only", "executions": 7, "generated_tool_calls": 7, "record_ids": ["global:T09", "global:T10", "global:T14", "global:T20", "global:T28", "global:T29", "global:T36"], "source_program_hash": "f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f", "tools": [{"calls": 7, "execution_effect": {"joint_outcomes": {}, "known_coverage": null, "outcomes": {}, "requested": false, "status": "not_requested"}, "executions_with_calls": 7, "output_quality": {"joint_outcomes": {}, "known_coverage": 1.0, "outcomes": {"pass": 7}, "requested": true, "status": "observed"}, "query": {"records": ["global:T09:F01", "global:T10:F01", "global:T14:F01", "global:T20:F01", "global:T28:F01", "global:T29:F01", "global:T36:F01"]}, "runtime": {"attempted": 7, "statuses": {"returned": 7}}, "tool_version": "183f6dce933e0fe04d928bafde0a701e116aac0a52727360afc913b402b2177b"}], "view_program_ids": ["f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f"]}], "coverage": "Selected traces only; absence from this sample does not establish absence of calls.", "structure": "L1 batch facts; L2 traces/fragments/statistics; L3 explicit registered assets.", "statistics_query": {"records": ["global:statistics"]}}

## incumbent_sample_coverage

{"source_program_hash": "234d8d0a05c8254261be721eb743c1b4fa9c900327c8173fbb827325bff12896", "status": "outside_sample"}

## analysis_summary

{"integration_note": null, "kind": "agent_judgment", "manifest_identity": "072a85299e9af3cc1b7aac29cde0719447a9190fed8a142c974c98dc40266819", "problem_count": 1, "problem_ids": ["p01"], "source_file": "outputs/submission/problems.json", "source_stage": "outer_05/analysis"}

## candidate_associations

[{"version": "2e071990d075359b76eb14f9b74f62b1d5135c72602c3d3e51924db6de6fd167", "problem_id": "p01", "epoch_id": "4f1a350c611010ed742743d4c9a9677e2a283f431deb06fc79a1c8145c719e89", "problem_sources": [{"execution_id": "82272a5d85a5c7d3047312bf0914ee4c49fa6ef307db22fc0432a6513b3c3591", "capture_id": "capture_52", "status": "outside_sample", "query": null}, {"execution_id": "9e42c5421f32bd59e9eba2199acbaa5419d52b264b8d59e2a9caa8f629f3dd35", "capture_id": "capture_45", "status": "in_packet", "query": {"records": ["global:T03:F45"]}}, {"execution_id": "10a5dcc675da7b1c9d43a28a99307da88ed0ea7c4ae4987c078c463472924437", "capture_id": "capture_39", "status": "outside_sample", "query": null}, {"execution_id": "10a7be24ddea887826cb064eb264f3bf73dfeb5c99fcafba851dd7e10148ffae", "capture_id": "capture_30", "status": "in_packet", "query": {"records": ["global:T09:F01", "global:T09:F30"]}}, {"execution_id": "024d137513f642d19913a30bf2c742ab074c4282d07ea3aded9d08e2ebc2129d", "capture_id": "capture_34", "status": "in_packet", "query": {"records": ["global:T17:F01", "global:T17:F34"]}}, {"execution_id": "eee4352c7a259259109f265dd05e8115ed7f32012c6d3d02b4c59a12a4f4d934", "capture_id": "capture_36", "status": "outside_sample", "query": null}, {"execution_id": "528cb8ebeebe24bd1afa0f71776c05a0ec7984070ff4cb9b48edd04ba49b0388", "capture_id": "capture_75", "status": "outside_sample", "query": null}, {"execution_id": "eee4352c7a259259109f265dd05e8115ed7f32012c6d3d02b4c59a12a4f4d934", "capture_id": "capture_49", "status": "outside_sample", "query": null}, {"execution_id": "65ad42696b4f7577c9561746b2e6526a0059f1059d6d4715a8e0b34e90c9c4aa", "capture_id": "capture_142", "status": "outside_sample", "query": null}, {"execution_id": "d69a1ce9a25000a119bd98d807bd8f63c83de1b0e356e3e8b6aeeb73e39f6fe2", "capture_id": "capture_32", "status": "outside_sample", "query": null}, {"execution_id": "343c28ae56edcfc57592f41ea4555f4a7e535681b2b3ca962413cfb73ccaec3e", "capture_id": "capture_32", "status": "outside_sample", "query": null}, {"execution_id": "c413cf71600aa613bb5c896292eadbd122b073d033f9e423703248f2bb7e9cf1", "capture_id": "capture_32", "status": "outside_sample", "query": null}, {"execution_id": "50771570941870b8dde30e4d3d43fe53707a9fb468e9e17040f5e1ae4f3f9280", "capture_id": "capture_32", "status": "outside_sample", "query": null}, {"execution_id": "b261df5b8a75670752eb21f96dd05d54c7d51ebe4b0811d644c12f4667ca8ca2", "capture_id": "capture_28", "status": "in_packet", "query": {"records": ["global:T07:F01", "global:T07:F29"]}}, {"execution_id": "d88aca7974855833756a0215d423893da23f1424f6de219e9c5b10b0f5acdaf0", "capture_id": "capture_29", "status": "outside_sample", "query": null}, {"execution_id": "d40144fe73d41620dace138cc9fe1d2ee1a198ec37edd54fc0b21332f0f0045b", "capture_id": "capture_33", "status": "outside_sample", "query": null}, {"execution_id": "4f8f17cc88c8a0bc66551702f060c7f7b45deacdc7d5657b589ab7c82c452253", "capture_id": "capture_45", "status": "in_packet", "query": {"records": ["global:T24:F46"]}}, {"execution_id": "48ae142e9cb730f465aab9b0afd51eebee7fe09aa09e4bbf6d5e1e8b9b403904", "capture_id": "capture_39", "status": "outside_sample", "query": null}, {"execution_id": "bab8d937d0d13d7e883ccfd3efd223b78615a7f8c07242fcd90b5631c2d6aea2", "capture_id": "capture_53", "status": "outside_sample", "query": null}, {"execution_id": "48ae142e9cb730f465aab9b0afd51eebee7fe09aa09e4bbf6d5e1e8b9b403904", "capture_id": "capture_45", "status": "outside_sample", "query": null}, {"execution_id": "90e8d2d73df33540ff636250f3141d521d57e959f2c0e47a2be971156af4de21", "capture_id": "capture_36", "status": "outside_sample", "query": null}, {"execution_id": "60057c17b12d9eefcbec695445424de8d0f0b4eccc8b8df2bd32c2a3660eca28", "capture_id": "capture_40", "status": "in_packet", "query": {"records": ["global:T13:F39"]}}, {"execution_id": "64257e6d0d2a37ab9755d4e53122b296f291fd41ce8f05bd662dbae7cf8467bd", "capture_id": "capture_30", "status": "outside_sample", "query": null}, {"execution_id": "60057c17b12d9eefcbec695445424de8d0f0b4eccc8b8df2bd32c2a3660eca28", "capture_id": "capture_47", "status": "in_packet", "query": {"records": ["global:T13:F46"]}}, {"execution_id": "ec53173308ab9603b3385fb05a49c4187d8935cae875fb3f1a58ed46eb9b67f3", "capture_id": "capture_56", "status": "outside_sample", "query": null}, {"execution_id": "8df819a9f9506c4ceef498fa4580de7718c32c68d01af6b25acfced3c1eeef43", "capture_id": "capture_60", "status": "outside_sample", "query": null}, {"execution_id": "55a43444c1d7ce7d0ac88f5f71e1f502442257169989e173621e29f572a9dd0b", "capture_id": "capture_44", "status": "outside_sample", "query": null}, {"execution_id": "1b8af8949855da9e6f3741cd42023ecff85146e6819ceb94c28bfbc3b60b29d5", "capture_id": "capture_50", "status": "outside_sample", "query": null}, {"execution_id": "97647b70af5094aeb8af8c81e92a1b95e70dd068c1407e9bc84b2e0ebdee730a", "capture_id": "capture_35", "status": "in_packet", "query": {"records": ["global:T22:F34"]}}, {"execution_id": "dd9db559c4952ead32040ad39ba46f3217ac2c840e550e405b03e05b27c264e7", "capture_id": "capture_45", "status": "in_packet", "query": {"records": ["global:T05:F45"]}}, {"execution_id": "4072252711fd6376cb43c98852e6391262176cb56fd8765250fefa75cb2dc199", "capture_id": "capture_35", "status": "outside_sample", "query": null}, {"execution_id": "dd9db559c4952ead32040ad39ba46f3217ac2c840e550e405b03e05b27c264e7", "capture_id": "capture_51", "status": "in_packet", "query": {"records": ["global:T05:F51"]}}, {"execution_id": "e67abed1880953e941945adf7b0902590236d0191db9485f7fee47d132092ee5", "capture_id": "capture_30", "status": "outside_sample", "query": null}, {"execution_id": "5a9f2e06652bfd0a9622430fd86012a0023022b5ba7d9bce97430678b7e07581", "capture_id": "capture_28", "status": "outside_sample", "query": null}, {"execution_id": "d391bd383e86098357455e80b7226a53a7d516a96a1e6e4574844364119911b9", "capture_id": "capture_31", "status": "outside_sample", "query": null}, {"execution_id": "0f0ea2d5be96cc1eb29c493b6c8d2d7a4804d9a50735c15d35f571427018aed7", "capture_id": "capture_37", "status": "outside_sample", "query": null}, {"execution_id": "397a7f317693f70b136156ff1c946ab404baa84131d5c5d683487e8732f939f9", "capture_id": "capture_47", "status": "outside_sample", "query": null}, {"execution_id": "e543cd36e18c8c1f95597d62577263ea239e2774e5ae7d17e6343b5fb27f5859", "capture_id": "capture_39", "status": "in_packet", "query": {"records": ["global:T15:F38"]}}, {"execution_id": "28d8057aeae52fc3000cef5c3ade417f730dfbb18bdf73e4a85ef7f1097f8591", "capture_id": "capture_35", "status": "outside_sample", "query": null}, {"execution_id": "e543cd36e18c8c1f95597d62577263ea239e2774e5ae7d17e6343b5fb27f5859", "capture_id": "capture_32", "status": "in_packet", "query": {"records": ["global:T15:F31"]}}, {"execution_id": "0befcef54744033546daf1fcb30dc6321012d7d10cd7be1c3d5754f31ea03a93", "capture_id": "capture_37", "status": "outside_sample", "query": null}, {"execution_id": "dde2d5c446069aa1977a4c26a0decc69e30d1d91174720fed7266d7f2fb1ac3f", "capture_id": "capture_53", "status": "in_packet", "query": {"records": ["global:T11:F02", "global:T11:F54"]}}, {"execution_id": "1486fd82a943c853b594c7eb7a85dc710baefb319b6458c5af234c99d205a831", "capture_id": "capture_39", "status": "outside_sample", "query": null}, {"execution_id": "af1600380e80cff42bf36016fece7f953f8f981eff87bf7f15d321afa64fd4f0", "capture_id": "capture_37", "status": "outside_sample", "query": null}, {"execution_id": "f4f7b021fcf820dd734b41eefcac5f1e0459c86f5876cbefd3035c8969ceac4e", "capture_id": "capture_36", "status": "outside_sample", "query": null}, {"execution_id": "223759448a17016ee454435843681fe5bb2b5b87fdc6d28f7e5e598d1dc108ec", "capture_id": "capture_38", "status": "outside_sample", "query": null}, {"execution_id": "7f436525d1f8fd51846b435ddb63452b5ad4018748405e50da9eabc50e9c48a8", "capture_id": "capture_28", "status": "in_packet", "query": {"records": ["global:T12:F01", "global:T12:F28"]}}, {"execution_id": "2892c79f0af0400e7b924accd772224eb2b74e4363cc3c4da7b82e802ed33310", "capture_id": "capture_35", "status": "outside_sample", "query": null}], "history": {"status": "no_recorded_calls", "query": null, "scope": "complete completed development waves in this task", "recorded_calls": 0}, "use_plan_ref": "candidate_contracts/0/use_plan"}]

## pool_notes

{"183f6dce933e0fe04d928bafde0a701e116aac0a52727360afc913b402b2177b": "REPLACE (new member) lift2.decide_object_grasp (candidate_03@1), immutable version 183f6dce933e0fe04d928bafde0a701e116aac0a52727360afc913b402b2177b, alias trial_w04_p01, replacing the active Pool slot pool_tool_01 (version 51490bf956b722749d786444ad6b133d0c347969f74c61175dcb1c57c575dc79). Offered this round only for problem p01 (Q manipulation, frozen epoch c441c9ebe69006009b7501e6faf5950da3b57a271d95f35c36055428cb9d1075, contract_hash 4b90d55b16afa2109f2a40d79e1e32fe0234c4c4490b35217576d5cc7db0ceda). Before this proposal active=false, current_candidate=true; it is the only candidate offered this round (inputs/details/candidates.json contains exactly this version). Dependencies [] (card lists numpy only), signature run(inputs) unchanged: same tool identity, same five input fields, same normal and no_geometry output branches, so the A4 candidate_grasp -> lift2.grasp_object call site and the public API surface are unchanged.\n\nMETHOD REVISION ONLY: the replaced version enumerated a bounded discrete legal-placement grid (clearance ladder plus top-limited level, 7x7 inset footprint grid) and selected the lexicographic minimum of larger bottom clearance, then smaller centering, then surface gap; because bottom clearance ranked first, every real decision saturated the 0.060 m rung. This version parameterises the decision by the approach direction instead: a downward-cone lattice (tilt 0..35 degrees from world -Z in 5 degree rings with 24 azimuths) plus the observed cloud's principal directions that lie inside the consumer-admissible cone, each scored with half of the 1st-99th percentile axial span, followed by local tilt/azimuth refinement; for a direction the level is the exact-extrema constrained maximin of the two declared margins, so support_clearance and grip_band are balanced rather than one saturated. Horizontal placement is the observed horizontal centroid (zero transverse centering by construction; a footprint lattice and the published OBB centre are not considered). The closing axis is the dominant in-plane direction, the approach is fixed to the search result, and the quaternion/pregrasp follow the declared +X approach / +Y closing frame with the exact requested standoff. Sparse/short surfaces return the explicit no_geometry branch; malformed or out-of-band inputs raise ValueError. No scalar cost, no confidence, no task-outcome claim.\n\nRUNTIME (Host official maintenance_evidence, scope 'real development executions'): current_wave and deduplicated_history are the same 68-call set: 68 attempted / 68 returned; output_quality requested and observed, 68/68 pass, known_coverage 1.0, reason criterion_observed for all 68, goal_1 independent_known 68 / joint_known 0. EXECUTION_EFFECT: not_requested - no execution-effect check is declared for this version, so no valid execution-effect judgment exists; it is neither a pass nor a functional failure and nothing is inferred from it. TASK_OUTCOMES (Host official, consumed executions): task_15 5 success / 43 failure over the 68-call deduplicated history.\n\nHANDOFF RANKING (this round, problem p01): rank 1 of the offered candidates; 48 fixed quality cases over 12 seeds x 4, quality_count 48, score_q 1453519, hard_contract_pass_rate 1.0, expected_rejection_count 0, unscorable_count 0, all_fixed_cases_verified true, evaluable_cases_ready true. This is a local evaluation metric and does not by itself establish task benefit.\n\nSAMPLED ACTUAL USE (read this round from the 36-record global sample; the effect measurements below are the recorded Host values, the call and outcome reading is my extraction): 38 of the 68 recorded calls are inside this sample (Host sampled_program_statistics: program 2f6e21fb 10 calls, 53de086a 11, eb536aa0 10, f14220d4 7, c77ea27d 0). Six call-level decisions were inspected. (1) global:T07:F01 (program 2f6e21fb, seed 4, recorded task success, progress 1.0): decision call_27, 127-point cloud, extent [0.1116, 0.0777, 0.0769] m, approach (-0.420, 0.323, -0.848) i.e. 32 deg tilt, standoff 0.08 m; recorded output_quality effect pass with support_clearance = grip_band = placement_balance = 0.06075 m, centering_offset 0.0, admission_margin 0.02, pregrasp_consistency 0.0; its consumer grasp_object call_28 returned success=false, failure_code PREGRASP_PLANNING_FAILED, failure_phase pregrasp_plan_execute, pregrasp_reached=false; the consumer then re-observed (call_29 check_object_in_hand false, call_30 get_env_observation, call_31 get_object_pose, call_32/33 get_current_eef_pose). (2) global:T07:F02 (same execution): second decision call_67, 156-point cloud, extent [0.1081, 0.0711, 0.0268] m, approach (-0.497, -0.287, -0.819) i.e. 35 deg tilt; effect pass with support_clearance = grip_band = placement_balance = 0.04993 m, centering 0.0, admission 0.02, pregrasp consistency 0.0; its consumer grasp_object call_68 returned success=true with pregrasp/grasp/post-grasp lift reached, bilateral contact and object_retained=true, and call_69 check_object_in_hand true. (3) global:T02:F01 (program 53de086a, seed 8, recorded task failure, progress 0.0): decision call_34, approach (0.000, 0.574, -0.819) i.e. 35 deg tilt; effect pass, support_clearance = grip_band = placement_balance = 0.05868 m, centering 0.0; consumer grasp_object call_35 PREGRASP_PLANNING_FAILED (pregrasp_reached=false). (4) global:T02:F02 (same execution): decision call_72, approach (-0.171, 0.296, -0.940) i.e. 20 deg tilt; effect pass, support_clearance = grip_band = placement_balance = 0.05907 m; consumer grasp_object call_73 PREGRASP_PLANNING_FAILED. (5) global:T04:F01 (program eb536aa0, seed 6, recorded task failure, progress 0.0): decision call_35, approach (0.000, 0.574, -0.819), effect pass 0.06031 m balanced; consumer grasp_object call_36 PREGRASP_PLANNING_FAILED. (6) global:T09:F01 (program f14220d4, seed 1, recorded task success, progress 1.0): decision call_29, approach (0.000, 0.574, -0.819), effect pass 0.06290 m balanced; consumer grasp_object call_30 PREGRASP_PLANNING_FAILED, while the execution was nevertheless recorded as task success. Summary of the sample: 6 of 6 sampled decisions satisfied every frozen necessary gate with support_clearance equal to grip_band (balanced maximin placements of 0.04993 to 0.06290 m, never a saturated rung, centering_offset always 0.0); 5 of 6 immediate consumer grasp_object attempts failed at pregrasp_plan_execute with pregrasp_reached=false, and only the T07:F02 consumer succeeded (bilateral contact, retained, post-grasp lift).\n\nOBSERVATION vs HYPOTHESIS: observed - gate-satisfying, balanced placements from this version are still followed by pregrasp planning failure in 5 of 6 sampled consumer attempts, and two executions whose only sampled decision consumer failed (T07, T09) were recorded as task success, i.e. the recorded success came through the consumer's re-observation/re-decision recovery path, not through the decided grasp. Hypothesis only - that the 35 degree cone-boundary tilt (returned in 4 of the 6 sampled decisions) or the 0.08 m tilted pregrasp contributes to PREGRASP_PLANNING_FAILED; nothing here measures IK, CuRobo pregrasp planning or collision, the relation is not monotone (T07 first decision 32 deg failed while its second at 35 deg succeeded; T02 second decision 20 deg also failed), and no causal claim is made.\n\nTASK_OUTCOMES AND ROUND CONTEXT (Host official): this version 5 success / 43 failure (68 calls); the replaced active version 5 success / 31 failure (51 calls); superseded versions 6d5a70bc32481a19dfd07cfb248f609bab8c9851d7aa22d4275a4c06c8686fde 4 success / 32 failure (45 calls) and d2d826d26995177a66a7a2595960d57263869c7b0290b129b9e54d576028eb7f 6 success / 42 failure (63 calls). Whole round (record_summary): 36 sampled records 8 success / 28 failure; 168 deduplicated history executions 23 success. Program selection: round best c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc; best_before = best_after = 234d8d0a05c8254261be721eb743c1b4fa9c900327c8173fbb827325bff12896 (4/12, mean progress 1/3); program_results in this packet: 2f6e21fb 1/12, 53de086a 1/12, eb536aa0 2/12, f14220d4 1/12, c77ea27d 3/12, 234d8d0a 4/12. Different programs and seeds (234d8d0a's recorded decisions carry the replaced version's 0.060 m saturation signature), so this is not a controlled comparison: no benefit claim, no harm claim, no causal attribution from unmatched programs, and no new usage/pass-rate/success-rate threshold.\n\nCONTRADICTION TO PRESERVE: local output_quality READY (68/68, known_coverage 1.0), score_q 1453519 and hard_contract_pass_rate 1.0 are not task benefit - the same version's task record is 5 success / 43 failure, and no matched-outcome improvement over the replaced version is recorded (5/68 vs 5/51). The maintenance case rests on the frozen problem's declared necessary placement gates (the replaced version's recorded 0.0600 m ladder-top saturation leaves under 0.020 m of observed material behind the fingertip plane in 5 of 40 decoded calls, per the p01 problem statement) and on this being the only version evaluated against the current frozen p01 contract, not on any observed task-outcome gain.\n\nMAINTENANCE RATIONALE (judgment): replace rather than add or remove. The slot's active version has a recorded capability defect against the current frozen problem p01 (0.0600 m ladder-top saturation with 0.0 centering, 5 of 40 decoded placements below the frozen 0.02 m grip_band necessary bound), the offered candidate satisfies all four necessary gates in 48/48 fixed cases and in 68/68 real recorded decisions with the balanced placement rule the problem asks for, and the slot must keep a member because the incumbent's failure record is dominated by the same consumer pregrasp-planning/contact bottleneck now observed for the candidate (unmatched outcome counts justify neither retention on merit nor retirement as a functional failure). No add: single-member slot, same capability revision, no second member needed. No remove: no active member shows a declared execution-effect failure (execution_effect is not_requested for both versions, so no valid execution-effect judgment exists).\n\nEVALUATION COVERAGE AND LIMITS: the 48 fixed quality cases (12 seeds x 4) have expected_rejection_count 0, so the no_geometry rejection branch is untested by the formal cases and was not exercised by any sampled consumer record; the candidate's rejection triggers (fewer than 8 observed points, thinnest observed extent below 5 mm, largest observed extent below 0.02 m, no admissible downward direction) therefore remain unverified against real sparse or short observations, and a schema-valid input always has N >= 8. The declared evaluation is geometric and output-level only: no IK, no collision checking, no measured reachability, no CuRobo pregrasp planning, no jaw contact, no grasp retention, no target identity and no task-outcome capability. The observed cloud is a single partial view, so footprint, top, centroid and extrema are measured proxies; the horizontal placement is the observed centroid only, so the frozen centering ranking metric is saturated at 0.0 and cannot distinguish legal outputs for this version; the candidate reports no confidence. Sampling coverage: the 36 recorded fragments are a selected sample of 168 deduplicated history executions, and candidate_associations' case sources and the incumbent program hash are all outside_sample, so absence from the sample does not establish absence. The p01 statement's 40-call incumbent measurement is an analysis-stage judgment; this maintenance packet's 36-record sample contains 38 tool calls, all to this version (Host sampled_program_statistics), and no 51490bf9 call, so the incumbent's defect is carried from that analysis record and was not re-measured here. The replaced active version remains resolvable for existing frozen programs; frozen behaviour, critics and public APIs are not changed by this proposal, and no new threshold of any kind is introduced."}

## program_results

{"234d8d0a05c8254261be721eb743c1b4fa9c900327c8173fbb827325bff12896": {"executions": 12, "outcomes": {"success": 4, "failure": 8}}, "53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b": {"executions": 12, "outcomes": {"failure": 11, "success": 1}}, "f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f": {"executions": 12, "outcomes": {"failure": 11, "success": 1}}, "eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd": {"executions": 12, "outcomes": {"failure": 10, "success": 2}}, "2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64": {"executions": 12, "outcomes": {"success": 1, "failure": 11}}, "c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc": {"executions": 12, "outcomes": {"failure": 9, "success": 3}}}

## problem_summaries

[{"objective": "Decide, from the public record of one failed lift2.grasp_object attempt on the task target, a materially different corrective retry TCP grasp pose in the lift2_tcp world frame: a grasp pose, its pregrasp pose, a correction_kind and a reason. The decision must be self-consistent, inside the declared standoff band and downward cone, separated from the pose that just failed by at least the declared orientation/position margin, and directed by the recorded failure class. No motion, planning, collision, contact or task-outcome claim is made.", "known_issues": "not_recorded", "judgments_source": "problem_state.judgments", "stop_reason": "READY", "epoch_id": "4f1a350c611010ed742743d4c9a9677e2a283f431deb06fc79a1c8145c719e89", "handoff": [{"version": "2e071990d075359b76eb14f9b74f62b1d5135c72602c3d3e51924db6de6fd167", "ranking": {"case_count": 48, "coverage": {"all_fixed_cases_verified": true, "case_count": 48, "eligible": true, "evaluable_cases_ready": true, "expected_rejection_count": 0, "hard_contract_pass_rate": 1.0, "quality_count": 48, "ready": true, "rejection_correct_rate": null, "score_q": 92708333, "seed_coverage": {"1": {"quality": 4}, "10": {"quality": 4}, "11": {"quality": 4}, "12": {"quality": 4}, "2": {"quality": 4}, "3": {"quality": 4}, "4": {"quality": 4}, "5": {"quality": 4}, "6": {"quality": 4}, "7": {"quality": 4}, "8": {"quality": 4}, "9": {"quality": 4}}, "unscorable_count": 0}, "rank": 1, "score_q": 92708333, "valid_case_count": 48}}], "problem": {"Q": "manipulation", "id": "p01", "problem": "Earliest unmet condition in the recorded task executions is the grasp stage, not object placement: across the 36 sampled executions the policy issues 141 distinct lift2.grasp_object attempts and only 18 succeed (PREGRASP_PLANNING_FAILED 56, GRASP_EXECUTION_FAILED 35, OBJECT_NOT_RETAINED_AFTER_LIFT 28, POSTGRASP_LIFT_FAILED 1, three raised). Every retry is a fresh full re-plan: consecutive attempts on the same target have median approach-tilt change 17 degrees and median grasp-point shift 0.014 m, and near-identical retry pairs repeat the same failure code in 5 of 10 inspected pairs, so the policy repeatedly re-enters a failure mode it has already observed. The policy (inputs/programs/234d8d0a/policy.py, functions grasp_attempt/attempt_grasp/recovery_*) keeps no record of which (failure_code, approach direction, closing axis, standoff) combination already failed, and its only post-failure response is to re-observe and call sample_grasp_pose again. The active Pool revision 183f6dce (continuous_downward_cone_balanced_plane) decides the first placement only: its own frozen evaluation reports 68/68 output_quality passes with 1.0 known coverage while the recorded task outcomes for the same version are 5 success / 43 failure, so a second consecutive geometry-only placement decision is not the missing capability and no placement variable separates success from failure in the sample (joint4 at grasp 0.351-0.366 m for both, all six inspected placements balanced and gate-satisfying, 5 of 6 followed by a consumer pregrasp-planning failure). What is missing is the decision that consumes a recorded failure and commits to a materially different corrective retry instead of repeating the pose that just failed. Proposed reusable capability lift2.decide_grasp_retry (a new member, same manipulation direction as the active slot, not a revision of it): given the public record of one failed grasp attempt - the attempted TCP pregrasp/grasp pose pair in the lift2_tcp world frame, the returned failure_code/failure_phase and the returned pregrasp_reached/grasp_reached/contact_at_grasp/object_retained facts - it returns one corrective retry TCP grasp pose, its pregrasp pose, a correction_kind and a reason. Records whose attempted geometry is unusable (no finite pose pair, zero quaternion, empty failure code, or a successful attempt) are excluded at preparation, so the declared output contract has one normal branch and no rejection branch. This is a ranking/target-selection decision, not a new sensor API: every input already exists in the recorded public grasp_object call and its observation. Necessary conditions to be evaluated: geometric self-consistency of the returned pair (approach axis equals the TCP +X column of the returned quaternion, pregrasp = grasp - standoff*axis), a standoff inside the declared 0.03-0.18 m usability band, a materially different retry (at least the declared 10 degree orientation change or 0.010 m grasp-point change from the failed attempt), an approach direction inside the declared 60 degree downward cone, and a correction_kind admissible for the recorded failure class (a planning failure before pregrasp requires changing approach direction or standoff, a grasp-execution failure after pregrasp requires changing the grasp point/orientation, a post-lift retention loss after bilateral contact requires changing the jaw alignment or the contact depth, never the reverse). Comparative metrics rank larger retry separation (capped at 3x the necessary margin) and the preferred correction for the recorded class. Evidence limits are explicit: no IK, no CuRobo planning, no collision check, no jaw contact model and no task-outcome claim; passing these necessary conditions establishes a distinct, self-consistent, failure-class-directed retry request only."}, "use_plan_refs": ["candidate_contracts/0/use_plan"]}]

## candidate_contracts

[{"version": "2e071990d075359b76eb14f9b74f62b1d5135c72602c3d3e51924db6de6fd167", "alias": "trial_w05_p01", "signature": "run(inputs)", "locked": false, "contract": {"Q": ["manipulation"], "input_description": "All fields are copied from one recorded failed lift2.grasp_object public call on the task target: failed_pregrasp_position and failed_grasp_position are the recorded TCP world positions in metres (lift2_tcp, gripper_center origin), failed_grasp_quaternion_xyzw is the recorded XYZW world orientation of that same attempt, failure_code/failure_phase and the four booleans pregrasp_reached/grasp_reached/contact_at_grasp/object_retained are the returned observation of that attempt, and target_label is the recorded object label. min_orientation_change_deg (degrees), min_position_change_m (metres), max_cone_angle_deg (degrees from world -Z) and standoff_min_m/standoff_max_m (metres) are this problem's declared necessary margins for one corrective retry; they are decision parameters, not task-scoring thresholds. No field may be null, empty or absent; the preparer excludes successful attempts, raised calls and non-finite or mis-shaped geometry instead of substituting a default.", "input_schema": {"additionalProperties": false, "properties": {"contact_at_grasp": {"type": "boolean"}, "failed_grasp_position": {"items": {"type": "number"}, "maxItems": 3, "minItems": 3, "type": "array"}, "failed_grasp_quaternion_xyzw": {"items": {"type": "number"}, "maxItems": 4, "minItems": 4, "type": "array"}, "failed_pregrasp_position": {"items": {"type": "number"}, "maxItems": 3, "minItems": 3, "type": "array"}, "failure_code": {"minLength": 1, "type": "string"}, "failure_phase": {"minLength": 1, "type": "string"}, "grasp_reached": {"type": "boolean"}, "max_cone_angle_deg": {"exclusiveMaximum": 180, "exclusiveMinimum": 0, "type": "number"}, "min_orientation_change_deg": {"exclusiveMinimum": 0, "type": "number"}, "min_position_change_m": {"exclusiveMinimum": 0, "type": "number"}, "object_retained": {"type": "boolean"}, "pregrasp_reached": {"type": "boolean"}, "standoff_max_m": {"exclusiveMinimum": 0, "type": "number"}, "standoff_min_m": {"exclusiveMinimum": 0, "type": "number"}, "target_label": {"minLength": 1, "type": "string"}}, "required": ["failed_grasp_position", "failed_grasp_quaternion_xyzw", "failed_pregrasp_position", "failure_code", "failure_phase", "pregrasp_reached", "grasp_reached", "contact_at_grasp", "object_retained", "target_label", "min_orientation_change_deg", "min_position_change_m", "max_cone_angle_deg", "standoff_min_m", "standoff_max_m"], "type": "object"}, "local_goals": [{"Q": "manipulation", "checker_id": "goal_1", "checkpoint": "subject_output_available", "goal_id": "goal_1", "goal_kind": "output_quality", "kind": "output_quality", "name": "goal_1", "reference_ids": [], "subject_role": "output", "target_binding": "context.target_entity"}], "objective": "Decide, from the public record of one failed lift2.grasp_object attempt on the task target, a materially different corrective retry TCP grasp pose in the lift2_tcp world frame: a grasp pose, its pregrasp pose, a correction_kind and a reason. The decision must be self-consistent, inside the declared standoff band and downward cone, separated from the pose that just failed by at least the declared orientation/position margin, and directed by the recorded failure class. No motion, planning, collision, contact or task-outcome claim is made.", "output_description": "One corrective retry request in the same lift2_tcp world frame as the input: grasp_position (metres) and grasp_quaternion_xyzw (XYZW, world) are the TCP goal for the next lift2.grasp_object call, approach_axis is the unit world direction of the TCP +X axis and must equal the first column of the rotation of grasp_quaternion_xyzw, pregrasp_standoff_m is the requested standoff in metres and pregrasp_position must equal grasp_position - pregrasp_standoff_m * approach_axis, correction_kind names the single geometric correction applied and reason is a short nonempty rationale naming the recorded failure class. A negative or zero standoff, a non-unit or non-finite axis, a non-finite coordinate or a zero-norm quaternion is an implementation error and cannot be repaired into acceptance.", "output_handling": {"normal": "A4 passes (pregrasp_pose=(pregrasp_position, grasp_quaternion_xyzw), grasp_pose=(grasp_position, grasp_quaternion_xyzw), object_name=target_label, arm=0) to the next lift2.grasp_object call and logs correction_kind and reason; it keeps its own verdict, contact and retention checks and does not treat a returned pose as a verified grasp.", "rejection": null}, "output_schema": {"normal": {"additionalProperties": false, "properties": {"approach_axis": {"items": {"type": "number"}, "maxItems": 3, "minItems": 3, "type": "array"}, "correction_kind": {"enum": ["tilt_shift", "roll_about_approach", "standoff_retreat", "lateral_shift", "approach_deepen"]}, "grasp_position": {"items": {"type": "number"}, "maxItems": 3, "minItems": 3, "type": "array"}, "grasp_quaternion_xyzw": {"items": {"type": "number"}, "maxItems": 4, "minItems": 4, "type": "array"}, "pregrasp_position": {"items": {"type": "number"}, "maxItems": 3, "minItems": 3, "type": "array"}, "pregrasp_standoff_m": {"type": "number"}, "reason": {"minLength": 1, "type": "string"}}, "required": ["grasp_position", "grasp_quaternion_xyzw", "approach_axis", "pregrasp_position", "pregrasp_standoff_m", "correction_kind", "reason"], "type": "object"}, "rejection": null}, "primary_Q": "manipulation", "primary_goal_ids": ["goal_1"]}, "card_judgment": {"applicability": {"not_applicable": "successful attempts, raised calls, non-finite or mis-shaped geometry (the preparer excludes them); reachability, planning-feasibility, collision, contact and retention questions; a verified grasp or any task-outcome decision", "scope": "one recorded failed lift2.grasp_object attempt on the task target, expressed in the lift2_tcp world frame with XYZW quaternions", "used_when": "the consumer holds the recorded pose pair, failure_code/failure_phase and the four phase flags of a failed grasp attempt and wants the retry decision to weigh both the recorded code and the recorded phase evidence"}, "candidate": "candidate_03", "dependencies": ["numpy"], "entrypoint": "tool.py: run(inputs)", "group": "manipulation/grasp-retry-decision", "interface": {"determinism": "deterministic for identical inputs; the golden-section search is a fixed-iteration deterministic maximisation with no random sampling and no global state", "errors": "A missing field, a mis-shaped or non-finite array, a zero-norm quaternion, a non-positive margin, a standoff maximum not above the minimum, or a cone bound outside (0, 180) degrees raises ValueError as an implementation error; no default is substituted for a contract field.", "normal_branch": "Every schema-valid frozen case returns the single normal branch; the frozen contract has no rejection branch.", "run": "run(inputs) -> dict with grasp_position, grasp_quaternion_xyzw, approach_axis, pregrasp_position, pregrasp_standoff_m, correction_kind, reason", "side_effects": "none; pure function of its inputs, no robot API, no perception, no planning and no I/O"}, "limitations": ["No IK, no motion planning, no collision check, no jaw contact model and no task-outcome claim: passing the necessary geometric conditions establishes only a distinct, self-consistent, failure-class-directed retry request.", "The frozen metric publishes the gate semantics but not which admissible correction kind it prefers; the preference map and the 1.0/0.5/0.0 preference weights are documented judgments within this implementation, not published contract facts. Kind admissibility itself follows the published class wording literally.", "When the code attribution and the flag attribution are disjoint (a retention-class code on a record that never reported contact at grasp), the code family is used. That yields roll_about_approach there, which is admissible under the grasp-execution reading (orientation) and under the retention reading (jaw alignment) as long as the scorer maps jaw alignment to a rotation about the approach axis. If it maps jaw alignment to a translation instead, that record would be judged inadmissible; the public semantics of the class wording, not the score, is preserved here.", "A standoff-only correction (standoff_retreat) changes neither the retry orientation nor the retry grasp point, so its feasible magnitude interval is empty by construction and it can never be returned while any other admissible motion is feasible; it is documented rather than silently dropped.", "The utility weights (0.7 escape, 0.3 locality, 1.0 preference) and the smooth locality penalty are engineering choices of this implementation; they only order admissible corrections and cannot make a gate-violating answer accepted, because gate feasibility is enforced by the derived feasible intervals before any scoring.", "The severity ranking of the two published comparative metrics is not published, so the scalarisation trades a preference level against a bounded magnitude utility; the returned answer is the argmax of that scalarisation, not an independently validated optimum.", "The reported pair is produced from the requested geometry only; the tool never re-observes, never plans and never calls another API, so the consumer keeps its own re-observation, contact and retention verdicts unchanged.", "Degenerate inputs raise ValueError instead of being repaired into acceptance; the frozen contract declares such values implementation errors, not a rejection branch."], "method": {"admissible_families": {"grasp_execution_failure_after_pregrasp": ["lateral_shift", "roll_about_approach"], "planning_failure_before_pregrasp": ["tilt_shift", "standoff_retreat"], "post_lift_retention_loss": ["roll_about_approach", "approach_deepen"], "unrecognised_failure": ["tilt_shift", "roll_about_approach", "standoff_retreat", "lateral_shift", "approach_deepen"]}, "failure_attribution": "The record is attributed twice and independently. Code evidence: failure_code tokens PLANNING -> planning before pregrasp; GRASP_EXECUTION (or GRASP+EXEC) -> grasp execution after pregrasp; RETAIN / POSTGRASP / LIFT -> post-lift; anything else -> unrecognised, which admits every kind. Flag evidence: pregrasp not reached -> planning; pregrasp reached but grasp not reached -> grasp execution; both reached with contact_at_grasp true and object_retained false -> post-lift retention loss; both reached with no contact at grasp -> the grasp-execution reading of the same record. The gate-admissible family is the intersection of the two admissible families; when the two attributions are disjoint the code family wins because the frozen metric keys the admissible set on the recorded failure code.", "frame_construction": "The retry rotation is converted to XYZW, re-normalised with w >= 0, and converted back; approach_axis is recomputed as the first column of the rotation of that returned quaternion and pregrasp_position is computed as grasp_position - pregrasp_standoff_m * approach_axis, so the reported pair is exactly self-consistent.", "kind": "dual-evidence failure attribution plus scalarised utility maximisation over continuous elementary motions", "motion_family": "Every kind in the surviving family is described as a continuous elementary motion of the failed TCP frame with both senses: a tilt about the perpendicular to the vertical plane containing the failed approach (toward or further from the vertical), a roll about the failed approach axis, a translation along the failed binormal, a translation along the failed approach axis, or a standoff change. The gate-feasible magnitude interval of each motion is derived from the declared escape minimum, the declared cone allowance, the tilt the failed attempt already carries and the declared standoff band.", "preference_map": {"grasp_execution_failure_after_pregrasp": "lateral_shift", "planning_failure_before_pregrasp": "tilt_shift", "post_lift_retention_loss": "roll_about_approach", "unrecognised_failure": "tilt_shift"}, "selection": "Within a motion the magnitude maximises one scalar utility - the declared escape rewarded up to the declared 3x cap plus a smooth locality penalty that discourages corrections far beyond the cap - by a golden-section search on the feasible interval. Across motions the same scalarised currency is used: a dual-evidence preference weight (mean over both attributions of 1.0 for the class-preferred kind, 0.5 for an admissible kind, 0.0 for an inadmissible one) plus the magnitude utility; the argmax is returned with a deterministic tie-break on capped separation, magnitude and kind order.", "standoff": "The failed attempt's own standoff, measured as dot(failed_grasp_position - failed_pregrasp_position, failed_approach_axis), clamped into the declared [standoff_min_m, standoff_max_m] band with a small interior pad; a non-positive or non-finite recorded standoff falls back to the band midpoint.", "why_distinct": "The decision is made by two independent failure attributions whose admissible families are intersected (with an explicit conflict rule), and by one continuous scalarised objective optimised numerically, rather than by candidate_01's bounded discrete ladder with a hard-gate filter and lexicographic ranking or candidate_02's single closed-form correction per class with an analytic repair cascade. The grey-zone record of a retention code without observed contact is resolved here by evidence intersection instead of by a fixed flag rule."}, "name": "lift2.decide_grasp_retry", "summary": "Dual-evidence corrective grasp retry for the Lift2 TCP: independent failure attribution from the recorded failure code and from the returned phase flags, resolved by intersection of the admissible correction families, then a continuous magnitude chosen by maximising one scalarised utility with a golden-section search. Returns one self-consistent retry TCP grasp pose, its pregrasp pose, the applied correction_kind and a rationale naming the recorded failure class. No motion, planning, collision, contact or task-outcome claim.", "validation": {"host_entry": "the Host self_test is the sole execution entry for this candidate; no local proxy scoring, surrogate ranking or parameter sweep was run", "public_case_inspection": "the 48 published cases were inspected only for structure and input distribution (failure codes, phase flags, recorded tilt and standoff ranges) to confirm the classification and geometry paths are reachable; no candidate output was compared or scored", "self_checks_in_code": "the returned quaternion is re-normalised and converted back before the approach axis and pregrasp position are derived, guaranteeing the axis/quaternion and pregrasp/standoff identities; every returned motion is re-checked against the declared gates, with a deterministic repair to the largest admissible magnitude of the same motion if the search result were ever infeasible; non-finite or non-positive results raise ValueError"}, "version_label": "candidate_03"}, "use_plan": "Consumer: the retry branch of the incumbent policy at the point where grasp_attempt/attempt_grasp has just observed a failed lift2.grasp_object result, before it calls sample_grasp_pose again (inputs/programs/234d8d0a/policy.py, run_task -> _run_body -> grasp_attempt/grasp_verdict/verify_hold). Call shape: retry = scope.call(new alias for lift2.decide_grasp_retry, inputs={failed_grasp_position, failed_grasp_quaternion_xyzw, failed_pregrasp_position, failure_code, failure_phase, pregrasp_reached, grasp_reached, contact_at_grasp, object_retained, target_label, min_orientation_change_deg=10.0, min_position_change_m=0.010, max_cone_angle_deg=60.0, standoff_min_m=0.03, standoff_max_m=0.18}); the returned pair is passed straight to the next lift2.grasp_object call as (pregrasp_pose=(pregrasp_position, grasp_quaternion_xyzw), grasp_pose=(grasp_position, grasp_quaternion_xyzw), object_name=target_label, arm=0), and the returned reason is logged as the retry rationale. Every field is copied from the failed attempt's public record: the pose pair from the recorded grasp_object arguments (in lift2_tcp world XYZW order) and failure_code/failure_phase/pregrasp_reached/grasp_reached/contact_at_grasp/object_retained from its returned observation; the four decision bounds (10 degrees, 0.010 m, 60 degrees, 0.03-0.18 m) are the declared necessary margins of this problem, not task-scoring thresholds. The tool never re-observes, never plans motion and never calls another API, so the consumer keeps its own re-observation and verdict logic unchanged; because the frozen cases contain only usable failed attempts, the consumer can pass every returned pair directly to the next grasp attempt. Frozen evaluation: real cases come from the recorded grasp_object public contexts of failed attempts on the task target (success records, exception records and mis-shaped geometry are excluded by the preparer and reported as preparation exclusions); the critic classifies each case, measures the returned pair against the five necessary gates and the two comparative metrics, and rejects any READY answer that contradicts a gate. Out of scope and not claimed: reachability, planning feasibility, collision, contact, grasp retention, target identity and task success.", "dependencies": [], "code_file": "inputs/dependencies/tool_2e071990d075359b76eb14f9b74f62b1d5135c72602c3d3e51924db6de6fd167.py", "prepare_file": "inputs/dependencies/prepare_2e071990d075359b76eb14f9b74f62b1d5135c72602c3d3e51924db6de6fd167.py", "source": "inputs/details/candidates.json"}]

## coordinate_definitions

{"lift2_tcp": {"axes": {"+X": "approach", "+Y": "gripper opening/closing", "+Z": "binormal"}, "links": {"0": "left_gripper_center", "1": "right_gripper_center"}, "origin": "gripper_center", "pregrasp": {"orientation": "same as grasp", "position": "p_pregrasp = p_grasp - distance_m * R[:, 0]"}, "robot": "ARX Lift2", "rotation": "R maps TCP-local vectors to the reference frame declared by the interface.", "scope": "Lift2 physical TCP only; not raw grasp-model, camera or robot-base axes."}}

## tools

[{"alias": "pool_tool_01", "version": "183f6dce933e0fe04d928bafde0a701e116aac0a52727360afc913b402b2177b", "signature": "run(inputs)", "purpose": "continuous_downward_cone_balanced_plane", "locked": false, "side_effect": null, "interface": {"Q": ["manipulation"], "input_description": "object_points: float64 (N>=8, 3) array of the segmented target surface in the world frame, metres, from the recorded get_object_pose observation (partial single view; not the physical object centre or ground truth). object_center_world: (3,) world OBB centre of the visible segmentation, metres. object_orientation_wxyz: (4,) WXYZ quaternion of that visible OBB; any nonzero finite scale is accepted and it is normalized before use. target_label: the observed entity label for the segmented target ('orange cup' / 'cup'); an empty or other label is a missing-input condition. pregrasp_standoff_m: requested pregrasp standoff along the approach axis, metres, bounded to [0.03, 0.18]. Arrays are transported as their canonical public array projection. Absent, wrong-shaped, non-finite or out-of-band values are input errors; nothing is replaced by a fabricated default.", "local_goals": [{"Q": "manipulation", "checker_id": "goal_1", "checkpoint": "subject_output_available", "goal_id": "goal_1", "goal_kind": "output_quality", "kind": "output_quality", "name": "goal_1", "reference_ids": [], "subject_role": "output", "target_binding": "context.target_entity"}], "objective": "Given the public segmented observation of the orange cup (world point cloud of the visible surface, visible OBB centre, WXYZ visible orientation, the observed target label and the requested pregrasp standoff), return the Lift2 TCP grasp/pregrasp pair for that observation, or the explicit no_geometry refusal when the observed surface cannot support a decision. A usable placement keeps the fingertip plane at least the frozen 0.03 m above the nearest observed material on the support side, leaves at least 0.02 m of observed target material behind that plane for jaw engagement, reports pregrasp_position exactly one requested standoff behind grasp_position along approach_axis, and returns a unit TCP quaternion that agrees with the reported +X approach and +Y closing axes and is admissible for the consuming policy (downward approach). Among legal placements the measured balance between the support-side clearance and the grip-side band, and the transverse centering on the observed surface, are what distinguish a better placement from a merely legal one.", "output_description": "normal branch: grasp_position = Lift2 TCP gripper-centre grasp point in the world frame, metres; grasp_quaternion_xyzw = unit quaternion XYZW of that TCP pose in the world frame (columns +X approach, +Y closing/opening, +Z binormal); approach_axis and closing_axis = the same two axes reported explicitly, world frame, unit length; pregrasp_position = world TCP point, p_pregrasp = p_grasp - pregrasp_standoff_m * approach_axis; pregrasp_standoff_m = the standoff actually used, metres. rejection branch: status='no_geometry' with a nonempty reason string when the observed surface is too sparse or too small to admit a grasp; no pose is emitted then. Negative/zero standoff or non-finite numbers are not produced by a valid decision.", "output_handling": {"normal": "A4 passes (pregrasp_position, grasp_position with grasp_quaternion_xyzw) to lift2.grasp_object for the selected arm, after the existing read_decision admission check on the rotation recovered from the quaternion; it must still inspect grasp_object's phase flags and failure_phase and continue with its own recovery path.", "rejection": "A4 treats the no_geometry branch as a refusal for this observation: it must not call grasp_object with an invented pose and must use its own re-observation / fallback (for example another view or sample_grasp_pose) instead."}, "primary_Q": "manipulation", "primary_goal_ids": ["goal_1"]}, "dependencies": [], "contract_query": {"tools": ["pool_tool_01"]}}, {"alias": "trial_w03_p01", "version": "51490bf956b722749d786444ad6b133d0c347969f74c61175dcb1c57c575dc79", "signature": "run(inputs)", "purpose": "candidate_02", "locked": false, "side_effect": null, "interface": {"Q": ["manipulation"], "input_description": "object_points: float64 (N>=8, 3) array of the segmented target surface in the world frame, metres, from the recorded get_object_pose observation (partial single view; not the physical object centre or ground truth). object_center_world: (3,) world OBB centre of the visible segmentation, metres. object_orientation_wxyz: (4,) WXYZ quaternion of that visible OBB; any nonzero finite scale is accepted and it is normalized before use. target_label: the observed entity label for the segmented target ('orange cup' / 'cup'); an empty or other label is a missing-input condition. pregrasp_standoff_m: requested pregrasp standoff along the approach axis, metres, bounded to [0.03, 0.18]. Arrays are transported as their canonical public array projection. Absent, wrong-shaped, non-finite or out-of-band values are input errors; nothing is replaced by a fabricated default.", "local_goals": [{"Q": "manipulation", "checker_id": "goal_1", "checkpoint": "subject_output_available", "goal_id": "goal_1", "goal_kind": "output_quality", "reference_ids": [], "subject_role": "output", "target_binding": "context.target_entity"}], "objective": "Given the public segmented observation of the orange cup (world point cloud, visible OBB centre and WXYZ orientation, target label and the requested pregrasp standoff), return a Lift2 TCP grasp/pregrasp pair whose gripper centre lies in a measured object-relative band above the observed bottom of the surface, inside the observed horizontal footprint and at or below the observed top, with an approach/closing rotation that the consuming policy's static admission accepts (downward approach).", "output_description": "normal branch: grasp_position = Lift2 TCP gripper-centre grasp point in the world frame, metres; grasp_quaternion_xyzw = unit quaternion XYZW of that TCP pose in the world frame (columns +X approach, +Y closing/opening, +Z binormal); approach_axis and closing_axis = the same two axes reported explicitly, world frame, unit length; pregrasp_position = world TCP point, p_pregrasp = p_grasp - pregrasp_standoff_m * approach_axis; pregrasp_standoff_m = the standoff actually used, metres. rejection branch: status='no_geometry' with a nonempty reason string when the observed surface is too sparse or too small to admit a grasp; no pose is emitted then. Negative/zero standoff or non-finite numbers are not produced by a valid decision.", "output_handling": {"normal": "A4 passes (pregrasp_position, grasp_position with grasp_quaternion_xyzw) to lift2.grasp_object for the selected arm, after the existing read_decision admission check on the rotation recovered from the quaternion; it must still inspect grasp_object's phase flags and failure_phase and continue with its own recovery path.", "rejection": "A4 treats the no_geometry branch as a refusal for this observation: it must not call grasp_object with an invented pose and must use its own re-observation / fallback (for example another view or sample_grasp_pose) instead."}, "primary_Q": "manipulation", "primary_goal_ids": ["goal_1"]}, "dependencies": [], "contract_query": {"tools": ["trial_w03_p01"]}}, {"alias": "trial_w01_p01", "version": "6d5a70bc32481a19dfd07cfb248f609bab8c9851d7aa22d4275a4c06c8686fde", "signature": "run(inputs)", "purpose": "candidate_01", "locked": false, "side_effect": null, "interface": {"Q": ["manipulation"], "input_description": "One decoded public get_object_pose observation of the task target at the decision point. object_points: float64 (N,3) segmented world-frame surface points in metres, N>=1. object_center_world: float64 (3,) world OBB centre of the observed segmented surface in metres (partial-view estimate, not the physical object origin). object_orientation_wxyz: float64 (4,) world OBB orientation in WXYZ order exactly as the recorded public API publishes it; not XYZW and not the TCP frame. target_label: nonempty string naming the observed target. pregrasp_standoff_m: number in [0.03, 0.18] metres requested back along the chosen approach axis. Every field is a measured public value at that capture; there are no defaults for missing, empty or non-finite observations.", "local_goals": [{"Q": "manipulation", "checker_id": "goal_1", "checkpoint": "subject_output_available", "goal_id": "goal_1", "goal_kind": "output_quality", "reference_ids": [], "subject_role": "output", "target_binding": "context.target_entity"}], "objective": "Decide one admissible parallel-jaw grasp for the Lift2 TCP from the observed segmented world point cloud, the visible OBB centre, the WXYZ OBB orientation and a requested pregrasp standoff of a single target object, and return the grasp pose, pregrasp pose and the declared TCP approach (+X) and closing (+Y) axes, or an explicit no_geometry refusal. The decision must be geometrically consistent with the observed object surface and with the published Lift2 TCP link semantics so the consumer can execute it with grasp_object.", "output_description": "Normal branch (one decided grasp, world frame, metres, XYZW quaternions): grasp_position float64 (3,) TCP gripper-centre goal; grasp_quaternion_xyzw float64 (4,) unit TCP orientation whose +X column is the approach direction and +Y column the closing direction of the Lift2 TCP; approach_axis float64 (3,) world unit vector along TCP +X; closing_axis float64 (3,) world unit vector along TCP +Y; pregrasp_position float64 (3,) world TCP pose at pregrasp_standoff_m back along approach_axis from grasp_position; pregrasp_standoff_m number, the realised standoff in metres. Rejection branch: status exactly 'no_geometry' and a nonempty reason string, meaning no admissible grasp was decided for the supplied surface; no pose fields are then reported. Empty, degenerate, non-finite or out-of-frame values are contract errors, not rejections.", "output_handling": {"normal": "A4 passes (pregrasp_position, grasp_quaternion_xyzw) and (grasp_position, grasp_quaternion_xyzw) to lift2.grasp_object as its pregrasp/grasp pose pair, and may additionally require approach_axis/closing_axis agreement with its own grasp-verification arithmetic; the standoff is logged as the realised approach distance.", "rejection": "A4 does not call grasp_object for this decision: it keeps the existing sample_grasp_pose/fallback grasp path for the same target, logs the returned reason, and must not synthesise a pose from the rejection branch."}, "primary_Q": "manipulation", "primary_goal_ids": ["goal_1"]}, "dependencies": [], "contract_query": {"tools": ["trial_w01_p01"]}}, {"alias": "trial_w02_p01", "version": "d2d826d26995177a66a7a2595960d57263869c7b0290b129b9e54d576028eb7f", "signature": "run(inputs)", "purpose": "candidate_01", "locked": false, "side_effect": null, "interface": {"Q": ["manipulation"], "input_description": "One decoded public get_object_pose observation of the task target at the decision point. object_points: float64 (N,3) segmented world-frame surface points in metres, N>=1. object_center_world: float64 (3,) world OBB centre of the observed segmented surface in metres (partial-view estimate, not the physical object origin). object_orientation_wxyz: float64 (4,) world OBB orientation in WXYZ order exactly as the recorded public API publishes it; not XYZW and not the TCP frame. target_label: nonempty string naming the observed target. pregrasp_standoff_m: number in [0.03, 0.18] metres requested back along the chosen approach axis. Every field is a measured public value at that capture; there are no defaults for missing, empty or non-finite observations.", "local_goals": [{"Q": "manipulation", "checker_id": "goal_1", "checkpoint": "subject_output_available", "goal_id": "goal_1", "goal_kind": "output_quality", "reference_ids": [], "subject_role": "output", "target_binding": "context.target_entity"}], "objective": "Decide one admissible, consumer-consistent parallel-jaw grasp for the Lift2 TCP of the observed target from the recorded public get_object_pose observation (segmented world point cloud, visible OBB centre, WXYZ OBB orientation, target label) and a requested pregrasp standoff, and return the grasp pose, the pregrasp pose and the declared TCP approach (+X) and closing (+Y) axes, or an explicit no_geometry refusal. The decision must fit the approach/closing frame and the grasp centre to the measured surface (grasp inside the observed horizontal footprint, at or below the observed top, approach not pointing up into the support), must report a pregrasp consistent with its own declared standoff semantics, must refuse unusable geometry instead of inventing a pose, and among legal choices must prefer the grasp closest to measured object material and best centred on the observed cross-section, rather than always returning one fixed vertical family. Scope: this objective and its evaluation are geometric and output-level only; reachability, pregrasp planning success, grasp retention, target identity and task completion are explicitly outside the declared capability.", "output_description": "Normal branch (one decided grasp, world frame, metres, XYZW quaternions): grasp_position float64 (3,) TCP gripper-centre goal; grasp_quaternion_xyzw float64 (4,) unit TCP orientation whose +X column is the approach direction and +Y column the closing direction of the Lift2 TCP; approach_axis float64 (3,) world unit vector along TCP +X; closing_axis float64 (3,) world unit vector along TCP +Y; pregrasp_position float64 (3,) world TCP pose at pregrasp_standoff_m back along approach_axis from grasp_position; pregrasp_standoff_m number, the realised standoff in metres. Rejection branch: status exactly 'no_geometry' and a nonempty reason string, meaning no admissible grasp was decided for the supplied surface; no pose fields are then reported. Empty, degenerate, non-finite or out-of-frame values are contract errors, not rejections.", "output_handling": {"normal": "A4 passes (pregrasp_position, grasp_quaternion_xyzw) and (grasp_position, grasp_quaternion_xyzw) to lift2.grasp_object as its pregrasp/grasp pose pair, and may additionally require approach_axis/closing_axis agreement with its own grasp-verification arithmetic; the standoff is logged as the realised approach distance.", "rejection": "A4 does not call grasp_object for this decision: it keeps the existing sample_grasp_pose/fallback grasp path for the same target, logs the returned reason, and must not synthesise a pose from the rejection branch."}, "primary_Q": "manipulation", "primary_goal_ids": ["goal_1"]}, "dependencies": [], "contract_query": {"tools": ["trial_w02_p01"]}}, {"alias": "check_object_in_hand", "version": "lift2.check_object_in_hand@1", "signature": "(arm: 'int' = 0) -> 'bool'", "purpose": "Return whether the selected gripper is commanded closed and has runtime retention bookkeeping or currently detected contact with a task object on at least one finger. The formal grasp_object path creates no retention attachment. True does not verify semantic identity, bilateral contact, stable holding or successful lifting; False means the reported condition is absent, not proof of an empty hand.", "locked": true, "side_effect": "read", "interface": {"returns": "bool: requires a closed gripper command and either runtime retention bookkeeping or currently detected contact between at least one finger and a task object. The formal grasp_object path creates no retention attachment. True does not verify stable holding, bilateral contact, semantic identity or object elevation; False is absence of the reported condition, not proof of an empty hand."}, "dependencies": ["contact_state"], "contract_query": {"tools": ["check_object_in_hand"]}}, {"alias": "close_gripper", "version": "lift2.close_gripper@1", "signature": "(arm: 'int' = 0) -> 'bool'", "purpose": "Command the selected gripper closed. Return True when current contact with a task object is detected or both fingers reach the empty closed position. This does not prove bilateral contact, stable holding or target identity. False means neither condition was observed; the close command remains active. Verify grasp retention during subsequent motion using public feedback.", "locked": true, "side_effect": "robot_motion", "interface": {"arm_default": 0, "maximum_steps": 32, "returns": "bool; true when current contact with a task object is detected or both fingers reach the empty closed position; does not prove bilateral contact, stable holding or target identity. False means neither condition was observed; the close command remains active"}, "dependencies": ["gripper"], "contract_query": {"tools": ["close_gripper"]}}, {"alias": "find_object_base_rotate", "version": "lift2.find_object_base_rotate@1", "signature": "(object_name: 'str') -> 'bool'", "purpose": "Search up to five base headings for a SAM3 text-prompt detection with score >0.1, stopping at the first reported detection. May reuse a positive or negative cached result within 0.03 m/5 degrees of the cached base pose without scanning. True is a model detection, not verified identity; False does not prove the object is absent.", "locked": true, "side_effect": "robot_motion", "interface": {"cache": "reuse positive or negative result while base translation is within 0.03 m and yaw within 5 degrees", "heading_offsets_degrees": [0, 72, 144, -144, -72], "returns": "bool for a SAM3 detection above the threshold, possibly cached; not verified semantic identity. False does not prove absence outside the scanned views or after scene changes.", "rotation_angular_speed_radians_per_second": 1.2, "sam_score_threshold": "strictly greater than 0.1", "scan_count": 5, "tracking_max_steps": "angular path length plus 12 settling steps, minimum 20"}, "dependencies": ["base_motion", "camera", "perception"], "contract_query": {"tools": ["find_object_base_rotate"]}}, {"alias": "get_current_eef_pose", "version": "lift2.get_current_eef_pose@1", "signature": "(arm: 'int' = 0) -> 'tuple[np.ndarray, np.ndarray]'", "purpose": "Return selected TCP world XYZ and XYZW quaternion.", "locked": true, "side_effect": "read", "interface": {"coordinate_ref": "lift2_tcp", "frame": "world", "quaternion": "xyzw", "reference_point": "gripper_center", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["tcp_state"], "contract_query": {"tools": ["get_current_eef_pose"]}}, {"alias": "get_current_joint_positions", "version": "lift2.get_current_joint_positions@1", "signature": "() -> 'np.ndarray'", "purpose": "Return the complete fixed-order 20D Lift2 joint state.", "locked": true, "side_effect": "read", "interface": {"index_ranges": "Zero-based Python slices: wheels [0:3], lift index 3, left arm (arm=0) [4:10], right arm (arm=1) [10:16], left fingers [16:18], right fingers [18:20]. Each arm occupies one contiguous six-joint block.", "joint_order": ["joint1", "joint2", "joint3", "joint4", "left_joint11", "left_joint12", "left_joint13", "left_joint14", "left_joint15", "left_joint16", "right_joint21", "right_joint22", "right_joint23", "right_joint24", "right_joint25", "right_joint26", "left_joint17", "left_joint18", "right_joint27", "right_joint28"], "returns": "complete 20D Lift2 articulation state in the joint_order below; solve_ik returns targets in this same order", "units": "joint4 (index 3) is a prismatic displacement in metres; all other entries are joint angles in radians. The first three entries are wheel-joint angles; use get_robot_position for the world base pose."}, "dependencies": ["joint_state"], "contract_query": {"tools": ["get_current_joint_positions"]}}, {"alias": "get_env_observation", "version": "lift2.get_env_observation@1", "signature": "() -> 'tuple[np.ndarray, np.ndarray]'", "purpose": "Return native 160x120 ego RGB and metric depth images in metres.", "locked": true, "side_effect": "read", "interface": {"returns": "ego uint8 RGB (120,160,3) and float32 metric depth (120,160); positive infinity is clipped to maximum finite depth"}, "dependencies": ["camera"], "contract_query": {"tools": ["get_env_observation"]}}, {"alias": "get_navigation_pose", "version": "lift2.get_navigation_pose@1", "signature": "(P_table: 'np.ndarray', P_object: 'np.ndarray') -> 'tuple[float, float, float]'", "purpose": "Inputs P_table and P_object must be segmented world-frame point clouds shaped (N, 3), obtained from get_object_pose(...)[3]; never pass the OBB center at [0]. Returns world-frame (x, y, yaw). It combines those point clouds and the Lift2 body model with the runtime occupancy-grid route planner: median object center and a 0.02 m docking search. It first tries the nearest convex-hull edge; for concave/partial supports it falls back to a bounded target-radial search over robot-facing, side, opposite, and diagonal approaches. Every returned pose is checked by navigate_to_pose's planar occupancy-grid planner within the 0.80 m search bounds. Arms and grippers are excluded; current free manipulation props are excluded from both environment occupancy and robot footprint, regardless of grasp state. Furniture, appliances, walls and articulated doors/drawers remain obstacles. Raises ValueError when neither search finds a footprint-free reachable pose within its 0.80 m search bounds. A returned pose does not verify arm reachability, manipulation success or full 3D clearance.", "locked": true, "side_effect": "read", "interface": {"behavior": "Use supplied public P_table/P_object clouds and chassis/torso footprint to propose docks on a0.02m support grid within0.80m. Full-map validation and paired execution use the same robot-only body scope. Free props are never added as obstacles or payload footprint. No arm reachability or full3D clearance guarantee.", "failure": "ValueError when neither the support-edge search nor the target-radial search finds a footprint-free reachable pose within its 0.80 m search bounds", "input_geometry": "Both arguments are segmented world-frame point clouds, each shaped (N,3), in metres.", "returns": "world x, y, yaw tuple"}, "dependencies": [], "contract_query": {"tools": ["get_navigation_pose"]}}, {"alias": "get_object_pose", "version": "lift2.get_object_pose@1", "signature": "(object_name: 'str', return_bbox_extent: 'bool' = False, min_score: 'float | None' = None, mask: 'np.ndarray | None' = None) -> 'tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray, Any] | tuple[None, None, None, None, None]'", "purpose": "Estimate visible segmented geometry from the current RGB-D view using SAM3 or the supplied mask. Returns (position, quaternion_wxyz, extent, points, obb): position is the world OBB center (3,), quaternion is WXYZ (4,), extent is (3,) only when return_bbox_extent=True, and points is the segmented world point cloud (N, 3). This partial-view OBB is not the physical object origin, center of mass or ground-truth orientation. A low-score detection returns five None values; no detections raises ValueError. Service/geometry errors propagate. For surfaces whose region you have checked in public images, min_score may be set within [0.05, 0.50]. To lift your own selected segmentation, call get_object_pose('label', mask=selected_mask). The binary mask must match the current RGB-D view; do not move between observing, segmenting and projecting. This uses public depth only, with no object truth query. Omit min_score when supplying mask.", "locked": true, "side_effect": "read", "interface": {"failure": "ValueError when there are no SAM3 detections, min_score is outside [0.05, 0.50], mask is not binary/current-sized, or mask and min_score are both supplied; RuntimeError for insufficient valid depth/inlier 3D points. Other service/geometry errors propagate. Only a below-threshold text detection returns five None values.", "frame": "world", "geometry_scope": "OBB and points describe the observed segmented surface after depth filtering, not physical object origin, center of mass, full extent or ground-truth orientation. A mask or model score does not verify semantic identity; the caller must ensure same-frame RGB/depth/mask alignment.", "low_score": "five None values", "mask": "Optional current-head-RGB-D boolean/binary mask, same image dimensions, projected with the normal depth/intrinsics/camera pose path. No text resegmentation or object truth. Caller must preserve frame alignment; omit min_score with mask.", "quaternion": "wxyz", "reference_point": "observed segmented surface OBB center", "return_geometry": "World position (3,), WXYZ quaternion (4,), optional extent (3,), world points (N,3), OBB. Lengths in metres.", "returns": "position, quaternion, optional OBB extent, filtered points, OBB", "units": "metres"}, "dependencies": ["camera", "perception"], "contract_query": {"tools": ["get_object_pose"]}}, {"alias": "get_robot_position", "version": "lift2.get_robot_position@1", "signature": "() -> 'tuple[np.ndarray, np.ndarray, np.ndarray]'", "purpose": "Return base world XYZ, its XYZW quaternion, and yaw in radians. The quaternion maps base-local vectors into world coordinates. Yaw is the base +X heading about world +Z; for a level base, base +X points along (cos(yaw), sin(yaw), 0) in world coordinates.", "locked": true, "side_effect": "read", "interface": {"frame": "world", "quaternion": "xyzw", "reference_point": "robot base; quaternion maps base-local vectors to world", "returns": "world position, base-local-to-world quaternion, yaw in radians; yaw is the base +X heading measured from world +X about world +Z; for a level base, base +X points along (cos(yaw), sin(yaw), 0) in world coordinates", "units": "metres and radians"}, "dependencies": ["base_state"], "contract_query": {"tools": ["get_robot_position"]}}, {"alias": "get_robot_relative_eef_pose", "version": "lift2.get_robot_relative_eef_pose@1", "signature": "(arm: 'int' = 0) -> 'tuple[np.ndarray, np.ndarray]'", "purpose": "Return selected base-relative TCP XYZ and XYZW quaternion.", "locked": true, "side_effect": "read", "interface": {"coordinate_ref": "lift2_tcp", "frame": "robot base", "quaternion": "xyzw", "reference_point": "gripper_center", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["tcp_state"], "contract_query": {"tools": ["get_robot_relative_eef_pose"]}}, {"alias": "get_room_context", "version": "lift2.get_room_context@1", "signature": "() -> 'dict'", "purpose": "Return the current semantic room (kitchen, living_room, dining_room, or bedroom), all named fixed destinations, and a saved floorplan image made from navigate_to_pose's 2 cm occupancy grid with the robot marked. The grid approximates scene geometry; it is not a live full-3D collision guarantee. This tool only observes. Read current_room, which can be None.", "locked": true, "side_effect": "read", "interface": {"behavior": "Observation only; uses the shared cached static navigation grid, refreshing configured movable-obstacle layers on map requests at new simulation steps. The image is a discretized occupancy representation, not exact physical geometry or a live full-3D scene guarantee.", "map_image_geometry": "The PNG is the occupancy grid flipped vertically and enlarged by an integer nearest-neighbor scale, with colored markers and a legend drawn over cells. With [W,H] = map_size_xy, scale = PNG_width/W = PNG_height/H. For zero-based PNG pixel (u,v), col = floor(u/scale), row = H-1-floor(v/scale). Its cell center in world metres is map_origin_world_xy + map_resolution_m * [col+0.5,row+0.5]. The resolution is metres per GRID CELL, not per enlarged PNG pixel. Use metadata from the same get_room_context result; the colored marker centroids are not calibration points, and annotations can cover occupancy pixels. The published implementation of rendering and grid/world conversion is inputs/public-source/robolab/core/navigation/agent_tool/occupancy_grid.py (OccupancyGrid.render_debug, world_to_grid, grid_to_world).", "result_fields": {"base_pose_world_xyyaw": "[x_m, y_m, yaw_rad]", "current_room": "room name or null", "destinations_world_xyyaw": "nested mapping {room_name: {point_name: [x_m, y_m, yaw_rad]}}. Outer keys are rooms, not individual destinations. Iterate each room's inner mapping for transfer/observation points; use room_name + '.' + point_name with get_room_navigation_route, or pass the inner pose directly to navigate_to_pose. Read actual names and coordinates from this result; do not assume every room has the same points.", "map_cache_hit": "bool", "map_image": "readable PNG file path", "map_origin_world_xy": "[x_m, y_m]", "map_resolution_m": "metres per cell", "map_size_xy": "[width_cells, height_cells]", "rooms": "available room names", "success": "bool"}, "returns": "current room (or null), 2 cm occupancy-map image with robot marker, base pose, and all fixed transfer/observation destinations", "rooms": ["kitchen", "living_room", "dining_room", "bedroom"], "scope": "Observation only: cached furniture/appliance/wall grid with live articulated-fixture overlay. Registered free manipulation props are excluded, held or released. No full3D clearance guarantee."}, "dependencies": ["base_state"], "contract_query": {"tools": ["get_room_context"]}}, {"alias": "get_room_navigation_route", "version": "lift2.get_room_navigation_route@1", "signature": "(destination: 'str') -> 'dict'", "purpose": "Plan a planar footprint/grid-checked route from the current base pose to a named fixed destination such as 'kitchen.transfer' or 'living_room.observation_1'. Returns the world-frame goal, route waypoints, distance, and route map but performs no motion. Pass a successful returned mapping directly to navigate_to_pose to execute it. Planning and execution use the chassis/torso, excluding arm/gripper projections and free manipulation props. Read success explicitly. The route does not prove completed navigation, future contact retention or full 3D clearance.", "locked": true, "side_effect": "read", "interface": {"behavior": "Plan a chassis/torso route over the shared2cm furniture/appliance/wall occupancy and8-bin room yaw lattice with continuous sweep validation. Jointed doors/drawers remain obstacles; free manipulation props are absent from occupancy and footprint. No motion. Matching state permits prepared-route reuse.", "destination": "room.point from get_room_context()['destinations_world_xyyaw']; a bare room name selects its transfer point, not all of that room's observation points", "failure_semantics": "FIXED_ROOM_DESTINATION_IN_COLLISION and NO_COLLISION_FREE_ROOM_ROUTE describe checks in the navigation model. A model route does not prove physical connectivity, full-3D collision freedom or completed navigation. Inspect success before consuming route fields.", "parameters": ["destination"], "result_fields": {"destination": "room.point", "destination_room": "room name", "failure_code": "FIXED_ROOM_DESTINATION_IN_COLLISION or NO_COLLISION_FREE_ROOM_ROUTE on failure", "goal_pose_world_xyyaw": "[x_m, y_m, yaw_rad]", "path_length_m": "float, on success", "route_id": "string, on success", "route_image": "readable PNG path, on success", "source_room": "room name or null", "success": "bool", "waypoints_world_xyyaw": "list of world [x_m,y_m,yaw_rad], on success"}, "returns": "route id, source/destination rooms, fixed world-frame goal, SE(2) waypoints, path length, and route-map image"}, "dependencies": ["base_state"], "contract_query": {"tools": ["get_room_navigation_route"]}}, {"alias": "get_sam3_mask", "version": "lift2.get_sam3_mask@1", "signature": "(object_name: 'str') -> 'np.integer'", "purpose": "Return the pixel count of the highest-score SAM3 mask.", "locked": true, "side_effect": "read", "interface": {"failure": "ValueError when no detection exists", "returns": "highest-score mask pixel count"}, "dependencies": ["camera", "perception"], "contract_query": {"tools": ["get_sam3_mask"]}}, {"alias": "goto_home_joint_position", "version": "lift2.goto_home_joint_position@1", "signature": "(arm: 'int' = 0, max_steps: 'int' = 300, settle_steps: 'int' = 10) -> 'bool'", "purpose": "Return the selected Lift2 arm to its configured initial joint pose. Base joints, shared lift, the other arm, and grippers are preserved.", "locked": true, "side_effect": "robot_motion", "interface": {"behavior": "restore the selected arm while preserving base, shared lift, other arm, and grippers", "returns": "bool indicating selected-arm joint-target completion within tolerance, not continued object holding or task completion"}, "dependencies": ["joint_execution"], "contract_query": {"tools": ["goto_home_joint_position"]}}, {"alias": "grasp_object", "version": "lift2.grasp_object@1", "signature": "(pregrasp_pose: 'tuple[np.ndarray, np.ndarray]', grasp_pose: 'tuple[np.ndarray, np.ndarray]', object_name: 'str', arm: 'int' = 0) -> 'dict[str, Any]'", "purpose": "Execute one explicitly selected pregrasp/grasp pose pair with the selected arm: open the gripper, use CuRobo with joint4 enabled to move to pregrasp, use fixed-lift IK for the short grasp approach, close the gripper, then automatically lift 10 cm along robot-base +Z using joint4 first so the closed arm configuration stays fixed; any distance beyond joint4 travel uses a CuRobo c-space arm plan. Return a result dictionary containing success, phase flags, object_name, failure_phase, and failure_code. success is True when pregrasp, grasp and lift motion criteria are met and the post-lift sample reports finger contact with a task object. This does not verify bilateral contact, the same object before/after lifting, object elevation, semantic identity or continued holding. object_retained aliases that contact sample; gripper_closed reports the close command, not measured finger closure. No synthetic attachment is created. The input object_name is a descriptive label; the returned name can instead be a contacted object's runtime identifier. Inspect phase flags, failure_phase/failure_code and subsequent public observations when deciding how to continue or recover.", "locked": true, "side_effect": "robot_motion", "interface": {"coordinate_ref": "lift2_tcp", "field_scope": {"contact_at_grasp/contact_after_lift": "contact reported at those respective samples, not continuous observations", "gripper_closed": "close command state, not measured finger aperture", "object_retained": "alias of contact_after_lift, not independently measured sustained retention", "retention_established": "false on the formal path; no synthetic attachment is created"}, "frame": "world", "object_name": "Input is a descriptive caller label, not a required private simulator ID. Returned value is the post-lift contacted-object identifier when available, then the close-phase identifier, then the input label; it is not a verified semantic identity.", "quaternion": "xyzw", "reference_point": "gripper_center", "returns": "Structured mapping for ordinary validation, IK, motion, gripper and contact-check failures, containing success, phase flags, sampled contact state, failure_phase, failure_code, error and exception_type. Cancellation, watchdog termination or process failure can interrupt the call instead of returning this mapping.", "stable_fields": ["success", "object_name", "arm", "pregrasp_reached", "grasp_reached", "gripper_closed", "contact_at_grasp", "contact_after_lift", "contact_mode_at_grasp", "contact_mode_after_lift", "object_retained", "postgrasp_lift_reached", "failure_phase", "failure_code", "error", "exception_type"], "success": "Boolean conjunction of pregrasp_reached, grasp_reached, postgrasp_lift_reached and contact_after_lift. Contact is a post-lift sample before final settling, not a continuous retention test. It does not require contact_at_grasp, bilateral contact, same-object identity across phases, measured object elevation or stable holding. The full-close target remains active until opened; the formal path creates no synthetic attachment.", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["lift2_ik", "joint_execution", "curobo_arm_planner", "trajectory_execution", "gripper"], "contract_query": {"tools": ["grasp_object"]}}, {"alias": "lift_arm", "version": "lift2.lift_arm@1", "signature": "(arm: 'int' = 0) -> 'bool'", "purpose": "Attempt a 10 cm TCP lift along robot-base +Z, preserving orientation: use joint4 travel first, then fixed-lift CuRobo arm c-space planning for any remainder. True reports robot-motion completion, not object elevation or stable holding; external scene obstacles are not checked by the arm planner.", "locked": true, "side_effect": "robot_motion", "interface": {"action": "attempt to move the selected TCP 0.10 m along robot-base +Z using joint4 first to preserve the closed arm configuration, then fixed-lift CuRobo c-space only for any remaining distance", "coordinate_ref": "lift2_tcp", "frame": "robot base (translation direction)", "reference_point": "gripper_center", "returns": "bool indicating robot-motion completion, not object elevation or stable holding; the arm planner does not check external scene obstacles", "units": "metres"}, "dependencies": ["base_state", "curobo_arm_planner", "tcp_state", "trajectory_execution"], "contract_query": {"tools": ["lift_arm"]}}, {"alias": "measure_surface_clearance", "version": "lift2.measure_surface_clearance@1", "signature": "(P_surface: 'np.ndarray', surface_kind: 'str' = 'tabletop_edge') -> 'dict'", "purpose": "Observation-only fine-docking primitive. Given a segmented world-frame surface point cloud P_surface shaped (N,3), report the signed clearance from its nearest XY boundary to the Lift2 chassis/torso collision footprint; arms and grippers are excluded. surface_kind is 'tabletop_edge' or 'vertical_front'. The tool does not move any joint and does not call a vision model. This estimate depends on the supplied partial surface and body model; it does not verify full-scene clearance or a safe next movement.", "locked": true, "side_effect": "read", "interface": {"behavior": "fit the nearest XY convex-hull boundary from the caller-supplied segmented world-frame point cloud and subtract the directional Lift2 chassis/torso collision extent; arms and grippers are excluded; perform no motion and invoke no perception service", "parameters": ["P_surface", "surface_kind"], "returns": "structured chassis/torso-to-surface clearance measurement in world coordinates", "scope": "Estimate from the supplied partial point cloud and chassis/torso footprint. Excludes arms, grippers, carried objects and unobserved scene surfaces; it does not certify a safe next motion.", "surface_kind_default": "tabletop_edge"}, "dependencies": ["base_state"], "contract_query": {"tools": ["measure_surface_clearance"]}}, {"alias": "move_hand", "version": "lift2.move_hand@1", "signature": "(target_pose: 'tuple[np.ndarray, np.ndarray]', arm: 'int' = 0, allow_lift: 'bool' = True) -> 'bool'", "purpose": "Collision-aware motion to a world XYZ/XYZW TCP target. By default CuRobo may coordinate joint4 with the selected arm while the base and other arm remain fixed; set allow_lift=False to lock joint4. Collision checks cover robot self-collision and joint limits only; external scene obstacles are ignored. True reports motion completion, not object retention or task success.", "locked": true, "side_effect": "robot_motion", "interface": {"allow_lift_default": true, "behavior": "CuRobo motion toward the requested Cartesian target over the selected arm and optionally joint4, followed by settling; non-commanded arm and mobile base remain fixed. Planning checks robot self-collision and joint limits only; external obstacles are ignored. True reports robot-motion completion, not object retention or task success.", "coordinate_ref": "lift2_tcp", "frame": "world", "quaternion": "xyzw", "reference_point": "gripper_center", "returns": "bool", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["curobo_arm_planner", "trajectory_execution"], "contract_query": {"tools": ["move_hand"]}}, {"alias": "move_lift", "version": "lift2.move_lift@1", "signature": "(target_position: 'float', max_steps: 'int' = 240) -> 'bool'", "purpose": "Move the shared dual-arm platform to an absolute joint4 position within [0.0, 0.46] meters. target_position is not a world Z coordinate or TCP/end-effector height. max_steps is a simulation control-step budget, not seconds. Returns True only when measured joint4 reaches the target within tolerance; otherwise False. Invalid or out-of-range values raise ValueError.", "locked": true, "side_effect": "robot_motion", "interface": {"behavior": "control the real shared joint4 platform within configured limits", "returns": "bool"}, "dependencies": ["lift_platform"], "contract_query": {"tools": ["move_lift"]}}, {"alias": "move_to_joint_positions", "version": "lift2.move_to_joint_positions@1", "signature": "(target_joint_positions: 'np.ndarray', max_steps: 'int' = 20, settle_steps: 'int' = 10) -> 'bool'", "purpose": "Directly execute the lift and arm entries of a complete 20D Lift2 joint target. Wheel changes are rejected and finger entries ignored. True reports joint-target completion within tolerance, not a collision-free path or continued object holding.", "locked": true, "side_effect": "robot_motion", "interface": {"constraints": "wheel-joint changes are rejected; gripper entries are ignored and the active open/close command is preserved; joint4 and both arms can be executed together from a complete solve_ik target", "joint_order": "Complete 20D target in the same order as get_current_joint_positions and solve_ik. Lift is index 3, left arm is [4:10], and right arm is [10:16]; both arm blocks are contiguous.", "max_steps_default": 20, "returns": "bool indicating joint-target completion within tolerance; no external-obstacle path planning or retained-object verification", "settle_steps_default": 10}, "dependencies": ["joint_execution"], "contract_query": {"tools": ["move_to_joint_positions"]}}, {"alias": "navigate_relative", "version": "lift2.navigate_relative@1", "signature": "(forward_m: 'float' = 0.0, lateral_m: 'float' = 0.0, delta_yaw: 'float' = 0.0, *, final_xy_tolerance: 'float' = 0.01, final_yaw_tolerance: 'float' = 0.05235987755982989) -> 'dict'", "purpose": "Attempt one bounded base adjustment in the robot's current local frame: +forward_m is forward, +lateral_m is left, and +delta_yaw turns left. Translation is limited to 1 m and yaw to 45 degrees per call. It uses the same full-scene 2 cm occupancy map and Lift2 footprint as navigate_to_pose, tries no fallback candidates, and reports success only within 0.01 m and 3 degrees by default. Optional final_xy_tolerance (0.002..0.01 m) and final_yaw_tolerance (0.25..3 degrees, in radians) can tighten the goal. Intermediate path is not guaranteed to be a hinge arc. Read the result's success field.", "locked": true, "side_effect": "robot_motion", "interface": {"behavior": "convert one robot-local delta to a world-frame goal, use the same full-scene 0.02 m occupancy map and current Lift2 footprint as navigate_to_pose, try exactly one goal with no fallback candidates, and report success only within 0.01 m and 3 degrees; optional keyword-only tolerances can only tighten endpoint acceptance within the documented bounds, and are passed unchanged to the same collision-checked runtime follower; no intermediate hinge-arc guarantee The shared furniture/appliance/wall map still excludes free manipulation props in every grasp state.", "bounds": {"absolute_delta_yaw_degrees": 45.0, "final_xy_tolerance_m": [0.002, 0.01], "final_yaw_tolerance_radians": [0.004363323129985824, 0.05235987755982989], "translation_m": 1.0}, "defaults": [0.0, 0.0, 0.0, 0.01, 0.05235987755982989], "parameters": ["forward_m", "lateral_m", "delta_yaw", "final_xy_tolerance", "final_yaw_tolerance"], "returns": "structured navigation mapping with final errors and underlying planner diagnostics; inspect the explicit success field"}, "dependencies": ["base_motion", "base_state"], "contract_query": {"tools": ["navigate_relative"]}}, {"alias": "navigate_to_pose", "version": "lift2.navigate_to_pose@1", "signature": "(pose_2d)", "purpose": "Navigate toward a requested world-frame (x, y, yaw) using five candidates: the requested goal followed by poses 10 cm left, right, back, and forward in its local frame. Each candidate route is checked once before execution by sweeping the selected current Lift2 body/full footprint over the furniture/appliance/wall obstacle grid, including articulated doors/drawers. Free manipulation props are excluded from both occupancy and robot footprint in every grasp state. Execution monitors bilateral contact; loss stops motion, refreshes state and returns PAYLOAD_CONTACT_LOST without another candidate. It performs no online collision replanning. Read the explicit success field, not bool(result). success=True only when the requested goal is reached within its tolerances. Grid/footprint checks are not full-3D or future collision guarantees. A reached nearby pose returns success=False and alternative_candidate_reached=True; inspect candidate_number, selected_candidate_pose, requested_goal_reached, movement_performed, and candidate_attempts, then let the calling agent decide what to do next.", "locked": true, "side_effect": "robot_motion", "interface": {"alternative_candidates": "a reached nearby candidate returns success=false, requested_goal_reached=false, and alternative_candidate_reached=true so the calling agent decides whether to continue", "behavior": "Try requested world XY-yaw then0.10m left/right/back/forward, planning and sweeping the selected body/full robot footprint over the shared furniture/appliance/wall grid. Free manipulation props never enter occupancy or robot footprint, held or released. Jointed doors/drawers remain live obstacles. Contact loss stops/brakes and aborts with PAYLOAD_CONTACT_LOST; no fallback after loss. Inspect explicit success.", "failure": "ALL_CANDIDATES_UNREACHABLE when all candidates fail planning; PAYLOAD_CONTACT_LOST explicitly aborts after loss of a previously verified bilateral payload contact, without trying another candidate.", "parameters": ["pose_2d"], "returns": "diagnostic mapping with strict requested-goal success, candidate_number 1-5, candidate_count, selected_candidate_pose, requested_goal_reached, alternative_candidate_reached, movement_performed, zero_motion_fallback, final_pose, and candidate_attempts; each candidate attempt contains its planned/executed/reached status"}, "dependencies": ["base_motion", "base_state"], "contract_query": {"tools": ["navigate_to_pose"]}}, {"alias": "open_gripper", "version": "lift2.open_gripper@1", "signature": "(arm: 'int' = 0) -> 'None'", "purpose": "Command the selected gripper open for a bounded control interval. When its prior command and measured aperture are already fully open, maintain opening and confirm it over three control steps; otherwise use the normal interval of up to 32 steps. Returns None, without confirming measured opening or object release.", "locked": true, "side_effect": "robot_motion", "interface": {"arm_default": 0, "behavior": "Command open for up to 32 simulation control steps. If the previous command was already fully open and both measured fingers meet the existing open threshold, maintain full opening without the half-open transition and finish after three stable confirmation steps. If confirmation fails, retain full opening for the original interval. Other commands retain their original transition and interval. None does not confirm measured opening or object release; use subsequent public feedback.", "maximum_steps": 32, "returns": "None"}, "dependencies": ["gripper"], "contract_query": {"tools": ["open_gripper"]}}, {"alias": "point_prompt_molmo", "version": "lift2.point_prompt_molmo@1", "signature": "(image: 'np.ndarray', text_prompt: 'str') -> 'dict[str, tuple[int | None, int | None]]'", "purpose": "Request Molmo's estimated pixel location for a described object; the optional coordinates do not verify identity or visibility.", "locked": true, "side_effect": "read", "interface": {"returns": "mapping from prompt to optional pixel coordinates", "scope": "Optional model-estimated image coordinates; do not treat these as verified identity, visibility or world geometry."}, "dependencies": ["perception"], "contract_query": {"tools": ["point_prompt_molmo"]}}, {"alias": "sample_grasp_pose", "version": "lift2.sample_grasp_pose@1", "signature": "(object_name: 'str', pregrasp_distance_m: 'float' = 0.06, graspnet_top_k: 'int' = 3, grasp_depth_adjustment_m: 'float' = 0.0) -> 'tuple[list[tuple[np.ndarray, np.ndarray]], list[tuple[np.ndarray, np.ndarray]]] | tuple[None, None]'", "purpose": "Call sample_grasp_pose(object_name, pregrasp_distance_m=0.06, graspnet_top_k=3, grasp_depth_adjustment_m=0.0). It returns (pregrasp_candidates, grasp_candidates), two aligned lists of world-frame Lift2 TCP (position, quaternion_xyzw) pairs. Up to graspnet_top_k direction-filtered, diverse GraspNet proposals come first; hard-rejected proposals are not backfilled. These are followed by a pregrasp-IK-screened subset of fourteen geometric templates when the planner supports screening: robot-relative 44-, 60-, and 72-degree front-down, object-OBB-width-aligned top-down, forward-horizontal, left-side, right-side, and two OBB-long-axis diagonal-down geometric candidates, then front-down, top-down, forward-horizontal, clearance left-side, and clearance right-side variants shifted 15 mm away from the camera to compensate single-view near-surface center bias; corrected side poses also add 20-25 mm of OBB-scaled table clearance. Standoff is bounded to 0.03-0.18 m, GraspNet top_k to 1-5, and the optional signed grasp-depth adjustment to -0.02 through +0.04 m along each candidate's approach axis. Select the same index from both lists before calling grasp_object. The normal CuRobo screen checks left-arm (arm=0) pregrasp IK with a requested 10 cm joint4 reserve. It does not validate the grasp pose, full approach/lift trajectory, external scene obstacles or physical grasp stability. Backends without that screen may return unscreened geometric proposals. Candidates rejected by the available screen are omitted, so indices are local; do not assume fixed negative indices. A low-score detection returns (None, None); no detections raises ValueError.", "locked": true, "side_effect": "read", "interface": {"coordinate_ref": "lift2_tcp", "failure": "ValueError when there are no SAM3 detections or arguments are out of bounds; service/geometry errors propagate. A below-threshold detection returns (None, None). No feasible pose candidates returns two empty lists.", "frame": "world", "grasp_depth_adjustment_bounds_m": [-0.02, 0.04], "graspnet_top_k_bounds": [1, 5], "low_score": "(None, None)", "no_graspnet_result": "geometric pose proposals, screened by available pregrasp IK support", "pregrasp_distance_bounds_m": [0.03, 0.18], "quaternion": "xyzw", "reference_point": "gripper_center", "returns": "aligned world-frame Lift2 TCP pregrasp and grasp lists; grasp_depth_adjustment_m applies a bounded signed translation along each candidate's physical approach axis before its pregrasp is computed; up to graspnet_top_k direction-filtered diverse GraspNet poses come first (hard-rejected poses are never backfilled), followed by a pregrasp-IK-screened subset (when supported by the planner) of fourteen geometric templates: robot-relative 44-, 60-, and 72-degree front-down approaches, object-OBB-width-aligned top-down, forward-horizontal, left-side, right-side, two OBB-long-axis diagonal-down approaches with width-aligned closing, visibility-centered front-down, visibility-centered object-OBB-width-aligned top-down, visibility-centered forward-horizontal, visibility-centered clearance left-side, and visibility-centered clearance right-side; known-infeasible templates are omitted, so every candidate index is local to the current observation and fixed negative indices must not be assumed; visibility-centered poses shift 15 mm horizontally away from the camera using only observed geometry, and clearance side poses add 20-25 mm of OBB-scaled table clearance; the caller selects one shared index", "screening_scope": "Normal CuRobo screening checks arm=0 pregrasp IK with joint4 enabled and a requested 0.10 m lift reserve. It does not check the grasp pose, complete approach/lift trajectory, external scene obstacles or stable holding. Backends without check_pose_ik may return unscreened geometric templates; these are proposals, not verified grasps.", "signature": "sample_grasp_pose(object_name, pregrasp_distance_m=0.06, graspnet_top_k=3, grasp_depth_adjustment_m=0.0)", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["camera", "perception"], "contract_query": {"tools": ["sample_grasp_pose"]}}, {"alias": "save_current_observation", "version": "lift2.save_current_observation@1", "signature": "(name: 'str') -> 'None'", "purpose": "Save the active head RGB observation as public evidence. In full mode an external view is also saved for the operator only; it is not a public robot observation. Returns None.", "locked": true, "side_effect": "artifact", "interface": {"artifacts": "<name>_rgb.png is saved in the public output directory; its path is printed and archived in Agent Evidence. The full-mode external view is an operator-only artifact, not a public observation.", "returns": "None"}, "dependencies": ["artifacts"], "contract_query": {"tools": ["save_current_observation"]}}, {"alias": "segment_sam3_point_prompt", "version": "lift2.segment_sam3_point_prompt@1", "signature": "(rgb: 'np.ndarray', point_coords: 'tuple[float, float]') -> 'list[dict[str, Any]]'", "purpose": "Return SAM3 candidate masks from one image point; masks and scores are model estimates, not verified object boundaries.", "locked": true, "side_effect": "read", "interface": {"debug_artifacts": "raw and mask-overlay images in diagnostic/full modes only", "returns": "SAM3 result list", "scope": "Masks and scores are model estimates, not verified object identities or exact physical boundaries."}, "dependencies": ["perception"], "contract_query": {"tools": ["segment_sam3_point_prompt"]}}, {"alias": "segment_sam3_text_prompt", "version": "lift2.segment_sam3_text_prompt@1", "signature": "(rgb: 'np.ndarray', text_prompt: 'str') -> 'list[dict[str, Any]]'", "purpose": "Return SAM3 candidate image masks and model scores for a text prompt; these do not verify object identity.", "locked": true, "side_effect": "read", "interface": {"debug_artifacts": "raw and mask-overlay images in diagnostic/full modes only", "returns": "SAM3 result list", "scope": "Masks and scores are model estimates, not verified object identities or exact physical boundaries."}, "dependencies": ["perception"], "contract_query": {"tools": ["segment_sam3_text_prompt"]}}, {"alias": "solve_ik", "version": "lift2.solve_ik@1", "signature": "(position: 'np.ndarray', quaternion_wxyz: 'np.ndarray', arm: 'int' = 0, offset_translation: 'np.ndarray | tuple[float, float, float]' = (0.0, 0.0, 0.0), include_lift: 'bool' = True) -> 'np.ndarray'", "purpose": "Solve one arm IK with current-state warm start and deterministic multi-start recovery, then return a complete 20D target. This is a read-only IK query: it does not plan a trajectory or move the robot. include_lift=True jointly solves the selected arm and joint4 while keeping the mobile base fixed.", "locked": true, "side_effect": "read", "interface": {"coordinate_ref": "lift2_tcp", "failure": "Solver/validation errors propagate as exceptions; unreachable targets are not represented by a documented None return. Inspect the recorded exception and IK diagnostics.", "frame": "world", "include_lift_default": true, "joint_order": "Same 20D order as get_current_joint_positions: wheels [0:3], lift index 3, left arm [4:10], right arm [10:16], fingers [16:20]. Pass the complete returned target to move_to_joint_positions; the selected arm and lift entries already contain the solution.", "offset_translation": "metres in the requested EEF frame; the world gripper-center goal is position - R(quaternion_wxyz) @ offset_translation, where R rotates from the requested EEF frame to world", "offset_translation_default": [0.0, 0.0, 0.0], "quaternion": "wxyz", "reference_point": "position specifies the requested EEF origin in world coordinates; it coincides with gripper_center only when offset_translation is zero", "returns": "complete joint target while preserving the mobile base, other arm, and grippers; joint4 is included by default and can be locked with include_lift=false", "scope": "A returned target is an IK result, not a planned collision-free trajectory or a grasp certificate.", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["lift2_ik"], "contract_query": {"tools": ["solve_ik"]}}, {"alias": "write_video", "version": "lift2.write_video@1", "signature": "(name: 'str') -> 'None'", "purpose": "Write available previously recorded RGB frames for streams enabled by the evaluation mode; this does not start a new recording. Ego and wrist videos are public; shoulder RGB and external views are operator-only. A saved video does not imply complete episode coverage.", "locked": true, "side_effect": "artifact", "interface": {"coverage": "Writes already recorded frames for available streams; does not start recording or guarantee continuous full-episode coverage.", "returns": "None", "streams": "Available public ego/left_wrist/right_wrist streams are saved in the public output directory with paths printed and archived in Agent Evidence. rgb is the shoulder camera; rgb and external_ego are operator-only streams saved under operator_videos."}, "dependencies": ["artifacts"], "contract_query": {"tools": ["write_video"]}}, {"alias": "trial_w05_p01", "version": "2e071990d075359b76eb14f9b74f62b1d5135c72602c3d3e51924db6de6fd167", "signature": "run(inputs)", "purpose": "lift2.decide_grasp_retry", "locked": false, "side_effect": null, "interface": {}, "dependencies": [], "contract_query": {"tools": ["trial_w05_p01"]}}]

## program_source

{"program_id": "234d8d0a05c8254261be721eb743c1b4fa9c900327c8173fbb827325bff12896", "complete": true, "files": {"program:policy.py": {"file": "inputs/programs/234d8d0a05c8254261be721eb743c1b4fa9c900327c8173fbb827325bff12896/policy.py", "sha256": "fe2d64d20e215ceaaba9d3e0ee4b1b01284d93b2f0220291c49b160dc9733935"}}, "query": {"source": "incumbent"}}

### "program:policy.py"

```python
"""Lift2 policy - put the orange cup into the open cabinet.

Program 01 - the incumbent pipeline with exactly one substitution: the decided-grasp capability at the candidate_grasp call site is the revised frozen candidate trial_w03_p01 (discrete legal-placement grid, gripper centre at least 0.03 m above the observed bottom and at or below the observed top, lexicographic selection) instead of the previous version trial_w02_p01. The arm-based carry/insert chain, the grasp-regime seating switch, the joint-range / vertical-lift guards and the recovery pass are unchanged, so the only strategy difference from the control program is the placement method of the decided grasp. The declared no_geometry branch keeps the sampler/fallback path, and the frozen input schema's eight-point minimum is checked before the decision is requested.

The physical pipeline is:

  0. observe, then localize the support / cup / cabinet with a prompt ladder plus
     geometric acceptance gates,
  1. planner-validated dock on the counter beside the cup, then re-observe and
     re-localize from the docked view (keep the pre-dock model when a fresh
     segmentation disagrees),
  2. obtain one admissible grasp and verify the hold from public feedback before
     anything is moved,
  3. re-derive the cabinet's front-opening geometry from its world cloud and the
     current base pose, raise the held cup to the insertion height while the base
     is still clear, translate the base so the opening sits in front of the cup,
     carry / insert through the front opening, lower onto the observed interior
     floor, release and withdraw,
  4. best-effort re-observation plus a single RESULT / SUMMARY log line,
  5. a bounded recovery pass only while the episode is still alive.

Every tool call goes through `call`, which turns a tool error into evidence and
latches on "motion is disabled after termination".  All motion phases are bounded
in wall clock.  Nothing here assumes a seed-specific coordinate: every pose is
derived from a segmented world cloud plus the freshly read base pose.
"""

API_NAMES = ('check_object_in_hand', 'get_current_eef_pose', 'get_current_joint_positions', 'get_env_observation', 'get_navigation_pose', 'get_object_pose', 'get_robot_position', 'get_room_context', 'goto_home_joint_position', 'grasp_object', 'move_hand', 'move_lift', 'move_to_joint_positions', 'navigate_relative', 'navigate_to_pose', 'open_gripper', 'point_prompt_molmo', 'sample_grasp_pose', 'save_current_observation', 'segment_sam3_point_prompt', 'segment_sam3_text_prompt', 'solve_ik')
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

# ---- wall-clock budget (seconds since program start) ------------------------
T_RETRY_LATEST_S = 115.0
T_GRASP_END_S = 175.0
T_CARRY_END_S = 250.0

# ---- program variant switches (this program folder) -------------------------
# USE_DECISION_TOOL: call this program's declared generated decision tool (the
#   decided-grasp capability) instead of ranking sampled proposals; the incumbent
#   sampler / fallback path stays available whenever the decision is refused or
#   its grasp is not retained.  A program that declares no generated tool keeps
#   this switch false and uses the sampler/fallback path only.
# SEAT_LIFT_BEFORE_GRASP: put the shared prismatic lift in the joint4 regime
#   (0.333..0.40 m) in which every recorded hold happened, instead of starting
#   the first attempt at the pose the episode opens in.
USE_DECISION_TOOL = True
SEAT_LIFT_BEFORE_GRASP = False

# ---- carried-cup transport (this program folder) ---------------------------
# TRANSPORT_MODE selects how the held cup is carried to and through the observed
# opening.  "base_lift" keeps the grasp configuration and moves the cup with the
# base and the shared prismatic lift, so the carried phase asks for no Cartesian
# arm plan at all; "arm" keeps the incumbent arm-based carry/insert chain.
# Recorded carried-cup failures were arm-side (solve_ik infeasible, or a CuRobo
# start state outside the hard joint range) while both recorded task successes
# ended the episode with the base still translating toward the opening.
TRANSPORT_MODE = "arm"
BASE_APPROACH_GAP_M = 0.12
BASE_CREEP_M = 0.035
BASE_CREEP_MAX = 6
CARRY_HOP_M = 0.14
CARRY_HOPS = 6
LIFT_MIN_M = 0.0
LIFT_ARM_LIMIT_RAD = 3.00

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


def joint_state_sane(cur, margin=0.0):
    """Is the measured joint vector inside the hard range hypothesis?

    Joint 3 is the shared prismatic lift, joints 4..9 the left arm.  A start
    state outside that range is what makes CuRobo refuse every later plan
    ("start state exceeds hard joint hard limits"), so it is checked before each
    IK call instead of being discovered from a failed plan.
    """
    if cur is None:
        return False
    j4 = float(cur[3])
    if not np.isfinite(j4) or j4 < LIFT_MIN_M - margin or j4 > LIFT_MAX_M + margin:
        return False
    arm = np.asarray(cur[4:10], dtype=float)
    if not np.all(np.isfinite(arm)):
        return False
    return bool(float(np.max(np.abs(arm))) <= LIFT_ARM_LIMIT_RAD + margin)


def restore_joint_range(label):
    """Command the measured joint vector clipped back into the hard range.

    Only invoked when the *measured* state is already outside the range: every
    later IK / planner call fails from such a start state, so clipping it back is
    a recovery, and it is judged by the measured joint vector afterwards.
    """
    cur = joints_now()
    if cur is None:
        log("%s: joint state unreadable; hard range cannot be checked" % label)
        return False
    if joint_state_sane(cur):
        return True
    fixed = np.array(cur, dtype=float)
    fixed[3] = float(np.clip(fixed[3], LIFT_MIN_M + 0.002, LIFT_MAX_M))
    fixed[4:10] = np.clip(fixed[4:10], -LIFT_ARM_LIMIT_RAD, LIFT_ARM_LIMIT_RAD)
    log("%s: measured joints are outside the hard range (joint4 %.3f m, arm max "
        "%.2f rad); commanding them back inside"
        % (label, float(cur[3]), float(np.max(np.abs(np.asarray(cur[4:10], dtype=float))))))
    call(label + ":restore", move_to_joint_positions, fixed, 30, 12)
    after = joints_now()
    ok = joint_state_sane(after)
    log("%s: hard-range restore -> inside=%s (joint4 %s)"
        % (label, ok, "n/a" if after is None else "%.3f" % float(after[3])))
    return ok


def lift_tcp_to(goal_z, label, fallback_quat=None):
    """Vertical TCP change driven by the shared prismatic lift (no arm plan).

    The lift leaves the grasp configuration untouched, so it cannot produce the
    infeasible arm solutions that ended the recorded carried-cup phases.
    Acceptance is the measured TCP height change, never the commanded value.
    """
    here, _q = tcp_now(0)
    if here is None:
        log("%s: TCP unreadable; no lift change" % label)
        return False
    dz = float(here[2] - float(goal_z))
    if abs(dz) <= 0.006:
        return True
    cur = joints_now()
    if cur is not None:
        j4 = float(cur[3])
        want = float(np.clip(j4 - dz, LIFT_MIN_M + 0.005, LIFT_MAX_M))
        applied = float(j4 - want)
        if abs(applied) >= 0.005:
            call(label + ":lift", move_lift, want, 240)
            after, _aq = tcp_now(0)
            moved = 0.0 if after is None else float(here[2] - after[2])
            log("%s: lift rung joint4 %.3f -> %.3f m, TCP moved %+.3f m (asked %+.3f)"
                % (label, j4, want, -moved, dz))
            if moved * (1.0 if dz > 0 else -1.0) >= max(0.006, 0.5 * abs(dz)):
                return True
    q = orientation_now(fallback_quat)
    if q is None:
        log("%s: no readable orientation for the Cartesian fallback" % label)
        return False
    return tcp_move(np.array([float(here[0]), float(here[1]), float(goal_z)]), q,
                    label + ":cart", expected_m=abs(dz), allow_lift=False)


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
            "pos": arr3(out[0]), "quat_wxyz": flat(out[1], 4),
            "extent": extent, "n": len(pts)}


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
            "pos": arr3(out[0]), "quat_wxyz": flat(out[1], 4),
            "extent": extent, "n": len(pts)}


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


def attempt_grasp(cup, tag, max_candidates=3):
    """Sample from the current view, rank, try up to max_candidates. -> (res, cand, held, why)"""
    pairs = call(tag + ":sample", sample_grasp_pose, cup["prompt"], 0.06, 5)
    preg = gras = None
    if isinstance(pairs, (tuple, list)) and len(pairs) >= 2:
        preg, gras = pairs[0], pairs[1]
    ranked = rank_grasps(preg, gras, cup["pts"]) if preg and gras else []
    if not ranked:
        fb = fallback_grasp(cup["pts"])
        if fb is not None:
            ranked = [fb]
            log("%s: sampler produced no usable candidate; using a top-down fallback" % tag)
    if not ranked:
        return None, None, False, "no grasp candidate"
    for k, cand in enumerate(ranked[:max_candidates]):
        if HALT[0]:
            break
        if elapsed() > T_GRASP_END_S:
            log("%s: grasp budget reached before attempt %d" % (tag, k + 1))
            break
        res = call("%s:grasp%d" % (tag, k),
                   grasp_object, cand["pregrasp"], (cand["g_pos"], cand["g_q"]),
                   cup["prompt"], 0)
        held, why = verify_hold(res, cup["pts"], "%s:%d" % (tag, k))
        log("%s attempt %d: idx %s z %.3f dxy %.3f down %+.2f -> held=%s (%s)"
            % (tag, k + 1, cand["idx"], float(cand["g_pos"][2]), cand["dxy"],
               float(cand["down"]), held, why))
        if held:
            return res, cand, True, why
    return None, None, False, "no verified hold"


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
    """Execute the solve_ik target for `goal` directly; judge it by measured advance.

    Both ends of the plan are range-checked: a start state outside the hard joint
    range makes every CuRobo call fail, and a solution outside it would create
    such a state for the next step.
    """
    qw = xyzw_to_wxyz(q)
    if qw is None:
        return None
    cur = joints_now()
    if cur is not None and not joint_state_sane(cur):
        if not restore_joint_range(label):
            log("%s: the measured joint state is outside the hard range; "
                "not planning from it" % label)
            return None
    target = call(label + "-ik", solve_ik, goal, qw, 0, include_lift=True)
    tgt = flat(target, 20)
    if tgt is None:
        return None
    if not joint_state_sane(tgt, margin=0.02):
        log("%s: the IK solution leaves the hard joint range; refused" % label)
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
    cur_after = joints_now()
    if cur_after is not None and not joint_state_sane(cur_after):
        restore_joint_range(label + "-after")
    after, _aq = tcp_now(0)
    ok = step_ok(before, after, goal, expected_m)
    adv = 0.0 if (before is None or after is None) else float(np.linalg.norm(after - before))
    log("%s: joint rung advanced=%.3f accept=%s" % (label, adv, ok))
    return bool(ok)


def tcp_move(goal, quat, label, expected_m=None, allow_lift=True):
    """One Cartesian step: joint-space execution of the IK target first (a planner
    rejection is about the trajectory, not the goal), `move_hand` as the fallback.
    Neither return value decides the step; the measured TCP advance does.

    A step dominated by its vertical component is attempted with the shared
    prismatic lift first, because that needs no arm plan at all; the Cartesian
    rungs stay available whenever the lift cannot make the change."""
    goal = np.asarray(goal, dtype=float).reshape(3)
    q = orientation_now(quat)
    if q is None:
        log("%s: no readable orientation; not moving" % label)
        return False
    before, _bq = tcp_now(0)
    if allow_lift and before is not None and not HALT[0]:
        step = goal - np.asarray(before, dtype=float).reshape(3)
        dz = abs(float(step[2]))
        if dz >= 0.015 and dz >= 0.70 * float(np.linalg.norm(step[:2])):
            if lift_tcp_to(float(goal[2]), label + ":v", q):
                return True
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


def carry_to(goal, quat, label, hop=CARRY_HOP_M, max_hops=CARRY_HOPS):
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
    """Translate the base until the opening sits `gap` m in front of the held cup.

    The payload state is re-read after every base step: a reported loss of the
    held object stops the translation instead of driving on with a stale hold
    flag, because a base move that lost the payload cannot be undone."""
    moved_total = 0.0
    held_before = call("align:in-hand0", check_object_in_hand, 0)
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
        if held_before is True:
            held_after = call("align%d:in-hand" % (step + 1), check_object_in_hand, 0)
            if held_after is False:
                log("align %d: the payload is no longer reported in hand; "
                    "stopping base motion" % (step + 1))
                return False
        if gain < 0.008:
            log("align: base did not translate (asked forward %.3f, lateral %.3f)" % (fwd, lat))
            return False
    return False


def insert_plan(cloud_pts, grip_offset, cup_h):
    """One explicit insertion plan derived from the observed opening geometry.

    The cross height is half of the observed headroom above the release height
    (bounded), so the forward push happens where the arm still reaches and the
    remaining descent is left to joint4 instead of to a fully extended arm."""
    geom = cabinet_geometry(cloud_pts)
    if geom is None:
        return None
    lip = geom["op_lo"]
    floor = geom["floor_z"]
    if lip is None:
        lip = floor if floor is not None else geom["z_lo"] + 0.05
    if floor is None or floor > lip + 0.04 or floor < lip - 0.05:
        floor = lip
    op_hi = geom["op_hi"] if geom["op_hi"] is not None else geom["z_hi"]
    rest_bottom = max(floor, lip) + 0.004
    headroom = float(op_hi - rest_bottom - cup_h)
    clear = float(np.clip(0.5 * headroom, 0.004, 0.030))
    cross_bottom = max(floor, lip) + clear
    return {"geom": geom, "lip": float(lip), "floor": float(floor),
            "op_hi": float(op_hi), "rest_bottom": float(rest_bottom),
            "headroom": headroom, "clear": clear,
            "cross_bottom": float(cross_bottom),
            "z_cross": float(cross_bottom + float(grip_offset)),
            "z_rest": float(rest_bottom + float(grip_offset)),
            "cup_h": float(cup_h), "grip_offset": float(grip_offset)}


def prealign_height(cloud_pts, grip_offset, cup_h):
    """Move the held cup to the insertion height while the base is still clear.

    The recorded runs drove the base toward the cabinet with the payload still at
    the post-grasp height and then reported PAYLOAD_CONTACT_LOST, so the height
    change is made here, before the furniture is approached."""
    plan = insert_plan(cloud_pts, grip_offset, cup_h)
    if plan is None:
        return None
    here, _q = tcp_now(0)
    q = orientation_now(None)
    if here is None or q is None:
        log("prealign: TCP or orientation unreadable; staying at the current height")
        return plan
    dz = float(here[2] - plan["z_cross"])
    if abs(dz) <= 0.008:
        return plan
    goal = np.array([here[0], here[1], plan["z_cross"]], dtype=float)
    ok = tcp_move(goal, q, "prealign-z", expected_m=abs(dz))
    after, _aq = tcp_now(0)
    log("prealign: TCP z %.3f -> %s (asked %.3f, accepted=%s)"
        % (float(here[2]), "n/a" if after is None else "%.3f" % float(after[2]),
           plan["z_cross"], ok))
    return plan


def base_lift_place(cloud_pts, grip_offset, cup_h):
    """Carry the held cup with the base and the lift only, then release it inside.

    The recorded carried-cup failures are arm-side (an infeasible solve_ik, or a
    CuRobo start state outside the hard joint range), while both recorded task
    successes ended the episode with the base still translating toward the
    opening.  This rung therefore keeps the grasp configuration fixed and moves
    the cup with the actuators that need no arm plan:

      1. insertion height with the shared prismatic lift, while the base is clear,
      2. the opening centre in front of the held cup by payload-checked base
         translation,
      3. insertion by a short forward base creep through the observed front face,
      4. descent onto the observed interior height with the lift, then release.

    Every step is judged by measured TCP / base feedback and the re-read payload
    state; the arm-based insertion stays available as the caller's fallback.
    """
    plan = insert_plan(cloud_pts, grip_offset, cup_h)
    if plan is None:
        log("place: base+lift transport has no usable cabinet geometry")
        return False
    geom = plan["geom"]
    z_cross = float(plan["z_cross"])
    z_rest = float(plan["z_rest"])
    inset = float(np.clip(0.5 * geom["depth"], 0.045, 0.090))
    l_c = float(geom["l_c"])
    half_w = 0.5 * max(0.0, geom["l_open_hi"] - geom["l_open_lo"])
    here, _q = tcp_now(0)
    q = orientation_now(None)
    if here is None or q is None:
        log("place: base+lift transport has no readable TCP pose")
        return False
    log("place plan (base+lift): cross %.3f rest %.3f inset %.3f half-width %.3f"
        % (z_cross, z_rest, inset, half_w))
    if not lift_tcp_to(z_cross, "place:height", q):
        here2, _q2 = tcp_now(0)
        log("place: the lift rung did not reach the insertion height (TCP z %s); "
            "continuing from the reached height"
            % ("n/a" if here2 is None else "%.3f" % float(here2[2])))
    if not align_for_insert(cloud_pts, gap=BASE_APPROACH_GAP_M, max_steps=4):
        log("place: the base could not be aligned with the observed opening")
        return False
    target_f = float(geom["f_front"]) + 0.5 * inset
    for k in range(BASE_CREEP_MAX):
        if HALT[0] or elapsed() > T_CARRY_END_S:
            break
        here, _q = tcp_now(0)
        base, yaw = base_pose()
        if here is None or base is None:
            break
        f_here, l_here = base_frame_xy(here, base, yaw)
        resid_f = float(target_f - f_here)
        resid_l = float(l_c - l_here)
        log("place creep %d: held (%.3f, %+.3f) -> (%.3f, %+.3f), residual %.3f m"
            % (k + 1, f_here, l_here, target_f, l_c,
               math.hypot(resid_f, resid_l)))
        if resid_f <= 0.010 and abs(resid_l) <= 0.020:
            break
        fwd = float(np.clip(resid_f, -BASE_CREEP_M, BASE_CREEP_M))
        lat = float(np.clip(resid_l, -0.030, 0.030))
        if abs(fwd) < 0.004 and abs(lat) < 0.004:
            break
        before_tcp = np.asarray(here, dtype=float)
        res_b = call("place-creep%d" % (k + 1), navigate_relative,
                     forward_m=fwd, lateral_m=lat)
        if isinstance(res_b, dict):
            log("place creep %d: success=%s failure=%s"
                % (k + 1, res_b.get("success"), res_b.get("failure_code")))
            if res_b.get("failure_code") == "PAYLOAD_CONTACT_LOST":
                log("place creep: payload contact lost; stopping base motion")
                return False
        held = call("place-creep%d:in-hand" % (k + 1), check_object_in_hand, 0)
        after_tcp, _aq = tcp_now(0)
        step = 0.0 if after_tcp is None else float(
            np.linalg.norm(np.asarray(after_tcp, dtype=float)[:2] - before_tcp[:2]))
        log("place creep %d: TCP moved %.3f m (asked %.3f), in_hand=%s"
            % (k + 1, step, math.hypot(fwd, lat), held))
        if held is False:
            log("place creep: the cup is no longer reported in hand; stopping")
            return False
        if step < 0.006:
            log("place creep: the base did not translate; stopping")
            break
    here, _q = tcp_now(0)
    if here is None:
        log("place: TCP unreadable before the descent; keeping hold")
        return False
    if not lift_tcp_to(z_rest, "place:down", orientation_now(q)):
        log("place: the descent onto the observed interior height did not complete")
    here, _q = tcp_now(0)
    if here is None:
        log("place: TCP unreadable at the release check; keeping hold")
        return False
    base, yaw = base_pose()
    if base is None:
        log("place: no readable base pose at the release check")
        return False
    f_here, l_here = base_frame_xy(here, base, yaw)
    bottom_here = float(here[2]) - float(grip_offset)
    inside_f = f_here >= geom["f_front"] - 0.005
    inside_l = abs(l_here - l_c) <= max(0.030, half_w - 0.015)
    supported = bottom_here >= max(float(plan["floor"]), float(plan["lip"])) - 0.020
    log("release guard (base+lift): forward %.3f (face %.3f) lateral %.3f "
        "(centre %+.3f +- %.3f) cup bottom %.3f -> inside=%s"
        % (f_here, geom["f_front"], l_here, l_c, half_w, bottom_here,
           inside_f and inside_l and supported))
    if not (inside_f and inside_l and supported):
        log("place: holding the cup because the release point is not inside the "
            "observed opening")
        return False
    call("release", open_gripper, 0)
    call("place:withdraw", navigate_relative, forward_m=-0.10)
    return True


def carry_insert(cloud_pts, grip_offset, cup_h, plan=None):
    """Carry the held cup through the observed front opening and release it."""
    if TRANSPORT_MODE == "base_lift":
        try:
            if base_lift_place(cloud_pts, grip_offset, cup_h):
                return True
            log("place: the base+lift transport did not release the cup; "
                "using the arm-based insertion for the same aim")
        except Exception as exc:
            log("place: the base+lift transport raised %r; using the arm-based insertion"
                % (exc,))
    if plan is None:
        plan = insert_plan(cloud_pts, grip_offset, cup_h)
    if plan is None:
        log("place: no usable cabinet geometry")
        return False
    geom = plan["geom"]
    base, yaw = base_pose()
    if base is None:
        log("place: no readable base pose")
        return False
    lip = plan["lip"]
    floor = plan["floor"]
    op_hi = plan["op_hi"]
    rest_bottom = plan["rest_bottom"]
    cross_bottom = plan["cross_bottom"]
    z_cross = plan["z_cross"]
    z_rest = plan["z_rest"]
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
    if not carry_to(pre, q, "pre-place", hop=CARRY_HOP_M, max_hops=CARRY_HOPS):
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
    inside = bool(inside_f and inside_l and supported)
    log("release guard: forward %.3f (face %.3f) lateral %.3f (centre %+.3f +- %.3f) "
        "cup bottom %.3f (rest %.3f) -> inside=%s"
        % (f_here, geom["f_front"], l_here, l_c, half_w, bottom_here, rest_bottom,
           inside))
    if not inside and not HALT[0] and elapsed() < T_CARRY_END_S:
        # One payload-checked base nudge toward the observed opening.  This runs
        # only where the guard would otherwise refuse, so it cannot take a
        # release away; the payload state is re-read before and after it.
        resid_f = float(np.clip(geom["f_front"] + 0.5 * inset - f_here, -0.10, 0.10))
        resid_l = float(np.clip(l_c - l_here, -0.06, 0.06))
        if abs(resid_f) >= 0.006 or abs(resid_l) >= 0.006:
            held_now = call("place:nudge-in-hand0", check_object_in_hand, 0)
            res_b = call("place:nudge", navigate_relative,
                         forward_m=resid_f, lateral_m=resid_l)
            lost = (isinstance(res_b, dict)
                    and res_b.get("failure_code") == "PAYLOAD_CONTACT_LOST")
            held_after = call("place:nudge-in-hand", check_object_in_hand, 0)
            log("place nudge: forward %+.3f lateral %+.3f -> lost=%s held %s -> %s"
                % (resid_f, resid_l, lost, held_now, held_after))
            if not lost and held_after is not False:
                here2, _q2 = tcp_now(0)
                if here2 is not None:
                    here = here2
                    f_here, l_here = base_frame_xy(here, base, yaw)
                    bottom_here = float(here[2]) - float(grip_offset)
                    inside = bool(
                        f_here >= geom["f_front"] - 0.005
                        and abs(l_here - l_c) <= max(0.030, half_w - 0.015)
                        and bottom_here >= max(floor, lip) - 0.020)
                    log("release guard (after nudge): forward %.3f lateral %+.3f "
                        "bottom %.3f -> inside=%s"
                        % (f_here, l_here, bottom_here, inside))
    if not inside:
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
    if not carry_to(pre, q, "recovery-pre", hop=0.12, max_hops=5):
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
        if carry_to(goal, q, "recovery-drop", hop=0.12, max_hops=4):
            call("recovery-drop-release", open_gripper, 0)
            log("recovery drop: released the cup at forward %.3f m (face %.3f) "
                "with the bottom about %.3f m"
                % (g["f_front"] + f_off, g["f_front"], z_drop - grip_offset))
            return True
    log("recovery drop: the drop point could not be reached")
    return False


# ===========================================================================
# decided grasp (frozen generated tool) and the grasp-regime helpers
# ===========================================================================
DECIDE_ALIAS = "trial_w03_p01"
DECIDE_STANDOFF_M = 0.08


def quat_xyzw_to_matrix(q):
    """Rotation matrix of an XYZW quaternion: its columns are the TCP +X/+Y/+Z."""
    quat = flat(q, 4)
    if quat is None:
        return None
    norm = float(np.linalg.norm(quat))
    if not np.isfinite(norm) or norm < 1e-9:
        return None
    x, y, z, w = (quat / norm).tolist()
    return np.array([
        [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z), 2.0 * (x * z + w * y)],
        [2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x)],
        [2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y)],
    ], dtype=float)


def read_decision(out):
    """Decode one frozen output branch -> (candidate dict, note) or (None, note).

    The branch is chosen by the declared output schema (the presence of the
    declared pose fields versus the explicit status value), never by the wording
    of the rejection reason.  A normal branch whose declared +X/+Y axes disagree
    with its own TCP quaternion, or whose approach is not downward, is not an
    admissible decision for this task and is reported as unusable.
    """
    if not isinstance(out, dict):
        return None, "output is not an object"
    if str(out.get("status")) == "no_geometry":
        return None, ("rejection branch: %s" % (str(out.get("reason"))[:200],))
    g_pos = flat(out.get("grasp_position"), 3)
    g_q = flat(out.get("grasp_quaternion_xyzw"), 4)
    pre = flat(out.get("pregrasp_position"), 3)
    app = flat(out.get("approach_axis"), 3)
    clo = flat(out.get("closing_axis"), 3)
    if g_pos is None or g_q is None or pre is None or app is None or clo is None:
        return None, "normal branch is missing one of its declared pose fields"
    if not (np.all(np.isfinite(g_pos)) and np.all(np.isfinite(g_q))
            and np.all(np.isfinite(pre))):
        return None, "normal branch reports non-finite pose values"
    rot = quat_xyzw_to_matrix(g_q)
    if rot is None:
        return None, "normal branch quaternion is degenerate"
    na = float(np.linalg.norm(app))
    nc = float(np.linalg.norm(clo))
    if na < 1e-9 or nc < 1e-9:
        return None, "declared approach/closing axis is degenerate"
    app = app / na
    clo = clo / nc
    dx = float(np.dot(rot[:, 0], app))
    dy = float(np.dot(rot[:, 1], clo))
    if dx < 0.98 or dy < 0.98:
        return None, ("declared +X/+Y axes disagree with the returned TCP quaternion "
                      "(dot %.3f / %.3f)" % (dx, dy))
    if float(rot[2, 0]) > -0.2:
        return None, ("the returned TCP +X approach is not downward (z %+.3f)"
                      % float(rot[2, 0]))
    return ({"g_pos": g_pos, "g_q": g_q, "pre": pre, "app": app, "clo": clo,
             "standoff": out.get("pregrasp_standoff_m")},
            "normal branch (grasp z %.3f, approach z %+.3f, pregrasp z %.3f)"
            % (float(g_pos[2]), float(rot[2, 0]), float(pre[2])))


def candidate_grasp(tools, cup, tag, standoff=DECIDE_STANDOFF_M):
    """One decided grasp from the frozen tool, executed inside its effect scope.

    The tool inputs are the fields of a fresh public get_object_pose observation
    of the target (world cloud, visible OBB centre, published WXYZ orientation),
    the target label and the requested pregrasp standoff.  The effect context is
    captured right after that public read, and the scope stays open across the
    tool output, the schema-branch decision, the grasp_object execution and its
    hold checkpoint, so the effect window covers the action it decided.
    """
    if tools is None or not hasattr(tools, "effect") or not hasattr(tools, "latest_observation"):
        log("%s: no effect-scope runtime for the decided grasp; keeping the sampler path" % tag)
        return None, None, False, "no effect-scope runtime"
    if HALT[0] or elapsed() > T_GRASP_END_S:
        log("%s: decided grasp skipped (halted or past the grasp budget)" % tag)
        return None, None, False, "grasp budget"
    label = "orange cup"
    obs = call(tag + ":decide-observe", get_object_pose, label, True)
    if not isinstance(obs, (tuple, list)) or len(obs) < 4 or obs[0] is None:
        log("%s: no decision-point get_object_pose observation of %r; "
            "keeping the sampler path" % (tag, label))
        return None, None, False, "no decision-point observation"
    pts = finite_points(obs[3])
    centre = flat(obs[0], 3)
    quat_wxyz = flat(obs[1], 4)
    if pts is None or len(pts) < 8:
        log("%s: the decision-point segmentation has %s finite points, below the "
            "declared eight-point minimum; keeping the sampler path"
            % (tag, None if pts is None else len(pts)))
        return None, None, False, "decision cloud below the declared point minimum"
    if centre is None or quat_wxyz is None:
        log("%s: the decision-point OBB centre/orientation is unreadable; "
            "keeping the sampler path" % tag)
        return None, None, False, "unreadable decision OBB"
    qnorm = float(np.linalg.norm(quat_wxyz))
    if not np.isfinite(qnorm) or qnorm < 1e-9:
        log("%s: the decision-point WXYZ orientation is degenerate; "
            "keeping the sampler path" % tag)
        return None, None, False, "degenerate decision orientation"
    span = float(np.max(np.ptp(pts, axis=0)))
    if not np.isfinite(span) or span < 1e-6:
        log("%s: the decision-point cloud is numerically degenerate (span %.2e m); "
            "keeping the sampler path" % (tag, span))
        return None, None, False, "degenerate decision cloud"
    inputs = {"object_points": np.ascontiguousarray(pts, dtype=np.float64),
              "object_center_world": np.ascontiguousarray(centre, dtype=np.float64),
              "object_orientation_wxyz": np.ascontiguousarray(quat_wxyz, dtype=np.float64),
              "target_label": label,
              "pregrasp_standoff_m": float(standoff)}
    log("%s: decided-grasp inputs from %d measured points (span %.3f m), OBB centre %s, "
        "WXYZ %s, standoff %.3f m"
        % (tag, len(pts), span, np.round(centre, 3).tolist(),
           np.round(quat_wxyz, 3).tolist(), float(standoff)))
    context = tools.latest_observation()
    cand = None
    held = False
    why = "no decision output"
    res = None
    try:
        with tools.effect(context) as scope:
            out = scope.call(DECIDE_ALIAS, inputs=inputs)
            cand, note = read_decision(out)
            log("%s: decided grasp -> %s" % (tag, note))
            if cand is None:
                why = note
            else:
                ref_pts = finite_points(cup["pts"]) if cup is not None else None
                res = call(tag + ":grasp", grasp_object,
                           (cand["pre"], cand["g_q"]), (cand["g_pos"], cand["g_q"]),
                           label, 0)
                held, why = verify_hold(res, ref_pts if ref_pts is not None else pts, tag)
                log("%s: decided grasp executed at %.1f s -> held=%s (%s)"
                    % (tag, elapsed(), held, why))
    except Exception as exc:
        log("%s: the decided-grasp path raised %r; keeping the sampler path" % (tag, exc))
        return None, None, False, "decided grasp error"
    if held:
        return res, cand, True, "decided grasp: " + why
    return res, cand, False, "decided grasp not retained (%s)" % why


def seat_lift_for_grasp(target=0.35, above=0.40):
    """Put the shared prismatic lift in the regime that produced every held cup.

    Recorded evidence: every recorded first attempt started at joint4 ~0.451 m
    and failed to reach the grasp pose, while every verified hold happened with
    joint4 in 0.333..0.40 m.  The arm is retracted first so that the descent
    cannot drag an open gripper through the cup.
    """
    call("seat:retract", goto_home_joint_position, 0)
    cur = joints_now()
    if cur is None:
        log("seat: joint state unreadable; keeping the current lift height")
        return False
    j4 = float(cur[3])
    if j4 <= float(above):
        log("seat: joint4 %.3f m is already in the recorded hold regime" % j4)
        return True
    accepted = call("seat:lift", move_lift, float(target), 240)
    after = joints_now()
    j4b = None if after is None else float(after[3])
    log("seat: joint4 %.3f -> %s m (asked %.3f, accepted=%s)"
        % (j4, "n/a" if j4b is None else "%.3f" % j4b, float(target), accepted))
    if j4b is None:
        return bool(accepted)
    return abs(j4b - float(target)) <= 0.02


def grasp_attempt(tools, cup, tag, max_candidates=3, standoff=DECIDE_STANDOFF_M):
    """Decided grasp first, then the incumbent sampler/fallback path."""
    if cup is None:
        return None, None, False, "no localized cup"
    if USE_DECISION_TOOL:
        try:
            res, cand, held, why = candidate_grasp(tools, cup, tag + ":decide", standoff)
            if held:
                return res, cand, True, why
            log("%s: the decided grasp did not produce a verified hold (%s); "
                "using the sampler/fallback path" % (tag, why))
        except Exception as exc:
            log("%s: the decided-grasp stage raised %r; using the sampler/fallback path"
                % (tag, exc))
    try:
        res, cand, held, why = attempt_grasp(cup, tag + ":sample", max_candidates)
    except Exception as exc:
        log("%s: the sampler grasp path raised %r" % (tag, exc))
        return None, None, False, "sampler path failed"
    return res, cand, held, why




# ===========================================================================
# public API binding and the task entry point
# ===========================================================================
def _bind_public(public):
    """Bind the declared public API onto this module before any helper runs.

    The helpers above are ordinary module-level functions, so they resolve tool
    names through this module's globals; the runtime does not inject them into
    module globals by itself.
    """
    bound, missing = 0, []
    for name in API_NAMES:
        fn = getattr(public, name, None)
        if callable(fn):
            globals()[name] = fn
            bound += 1
        else:
            missing.append(name)
    if missing:
        log("public API: %d/%d methods available; missing %s"
            % (bound, len(API_NAMES), ", ".join(missing)))
    return bound


def run_task(public, tools):
    """Run the complete task; every declared tool is reached through `public`."""
    _bind_public(public)
    try:
        return _run_body(tools)
    except Exception as exc:
        log("policy raised %r" % (exc,))
        return {"result": False, "error": repr(exc)}


def _run_body(tools):
    """The complete task pipeline: observe, dock, grasp, insert, verify, recover."""
    global T_GRASP_END_S, RESULT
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
    why = "not attempted"
    if cup is not None and not HALT[0]:
        try:
            if SEAT_LIFT_BEFORE_GRASP:
                seat_lift_for_grasp()
            _res, cand, moving, why = grasp_attempt(tools, cup, "grasp", 3)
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
                    _res, cand, moving, why = grasp_attempt(tools, cup, "grasp-retry", 2)
                    log("grasp retry: held=%s (%s) at %.1f s" % (moving, why, elapsed()))
                else:
                    log("grasp: retry skipped, the cup was not re-detected at its place")
        except Exception as exc:
            log("grasp phase raised: %r" % (exc,))
    elif cup is None:
        log("grasp: no localized cup")
    else:
        log("grasp: the episode is already terminated")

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
            plan = prealign_height(cab["pts"], grip_offset, cup_h)
            align_for_insert(cab["pts"])
            placed = carry_insert(cab["pts"], grip_offset, cup_h, plan=plan)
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
                    _r3, cand3, moving3, why3 = grasp_attempt(tools, cup3, "recovery-grasp", 2)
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
                if TRANSPORT_MODE == "base_lift" and not (
                        HALT[0] or elapsed() > T_RECOVERY_PLACE_LATEST_S):
                    try:
                        if base_lift_place(cab["pts"], grip_offset, cup_h):
                            placed = True
                            verified = verify_place(cab["pts"])
                            log("recovery place (base+lift): released and checked "
                                "(verified=%s)" % verified)
                    except Exception as exc:
                        log("recovery place (base+lift) raised: %r" % (exc,))
                if not placed and not (HALT[0] or elapsed() > T_RECOVERY_END_S):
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

    SUMMARY = {"result": bool(RESULT), "released": bool(placed),
               "verified": None if verified is None else bool(verified),
               "held": bool(moving), "docked": bool(docked),
               "grasp": str(why), "elapsed_s": round(float(elapsed()), 1)}
    log("SUMMARY %s" % (SUMMARY,))
    return SUMMARY

```

## trace_sources

[{"execution_id": "de96a6d4f461c98ec3f9d9013d0bc4ac5207c280fc4d599e0a8f0173593d3921", "view_program_id": "c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc", "source_program_hash": "c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc", "record_id": "global:T01", "source_query": {"source": "sample:c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc"}}, {"execution_id": "44175744f69f2b8bcabe1638392f5e64e4c00491f678ff44b51807b267115b2d", "view_program_id": "53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b", "source_program_hash": "53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b", "record_id": "global:T02", "source_query": {"source": "sample:53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b"}}, {"execution_id": "9e42c5421f32bd59e9eba2199acbaa5419d52b264b8d59e2a9caa8f629f3dd35", "view_program_id": "53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b", "source_program_hash": "53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b", "record_id": "global:T03", "source_query": {"source": "sample:53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b"}}, {"execution_id": "281b8dae4b7b6b28aa8d9142231723a53dbd95909edcd37994cd72fc748587b3", "view_program_id": "eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd", "source_program_hash": "eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd", "record_id": "global:T04", "source_query": {"source": "sample:eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd"}}, {"execution_id": "dd9db559c4952ead32040ad39ba46f3217ac2c840e550e405b03e05b27c264e7", "view_program_id": "eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd", "source_program_hash": "eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd", "record_id": "global:T05", "source_query": {"source": "sample:eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd"}}, {"execution_id": "da644241aae68cb519c0a77e4d224b8badb3cdaf9ae54c991d75b63335febdde", "view_program_id": "c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc", "source_program_hash": "c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc", "record_id": "global:T06", "source_query": {"source": "sample:c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc"}}, {"execution_id": "b261df5b8a75670752eb21f96dd05d54c7d51ebe4b0811d644c12f4667ca8ca2", "view_program_id": "2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64", "source_program_hash": "2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64", "record_id": "global:T07", "source_query": {"source": "sample:2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64"}}, {"execution_id": "ec0ae399eb500f5129a269e2094e39eba6da14339ab879f2e2440b675435bd83", "view_program_id": "2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64", "source_program_hash": "2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64", "record_id": "global:T08", "source_query": {"source": "sample:2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64"}}, {"execution_id": "10a7be24ddea887826cb064eb264f3bf73dfeb5c99fcafba851dd7e10148ffae", "view_program_id": "f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f", "source_program_hash": "f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f", "record_id": "global:T09", "source_query": {"source": "sample:f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f"}}, {"execution_id": "8d55ec6cf44a350d60e99596985b82b3cc3a241d398a842a120ac766958c2b82", "view_program_id": "f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f", "source_program_hash": "f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f", "record_id": "global:T10", "source_query": {"source": "sample:f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f"}}, {"execution_id": "dde2d5c446069aa1977a4c26a0decc69e30d1d91174720fed7266d7f2fb1ac3f", "view_program_id": "eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd", "source_program_hash": "eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd", "record_id": "global:T11", "source_query": {"source": "sample:eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd"}}, {"execution_id": "7f436525d1f8fd51846b435ddb63452b5ad4018748405e50da9eabc50e9c48a8", "view_program_id": "2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64", "source_program_hash": "2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64", "record_id": "global:T12", "source_query": {"source": "sample:2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64"}}, {"execution_id": "60057c17b12d9eefcbec695445424de8d0f0b4eccc8b8df2bd32c2a3660eca28", "view_program_id": "c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc", "source_program_hash": "c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc", "record_id": "global:T13", "source_query": {"source": "sample:c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc"}}, {"execution_id": "4546e1a9413295a4e5553197a52fb139e7352d382b721580273c465e208fc9e1", "view_program_id": "f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f", "source_program_hash": "f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f", "record_id": "global:T14", "source_query": {"source": "sample:f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f"}}, {"execution_id": "e543cd36e18c8c1f95597d62577263ea239e2774e5ae7d17e6343b5fb27f5859", "view_program_id": "c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc", "source_program_hash": "c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc", "record_id": "global:T15", "source_query": {"source": "sample:c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc"}}, {"execution_id": "c6fd7185c0d785bd190cdbafbafd856e1f63ae3d05295ae66a0e815dca413f7d", "view_program_id": "c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc", "source_program_hash": "c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc", "record_id": "global:T16", "source_query": {"source": "sample:c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc"}}, {"execution_id": "024d137513f642d19913a30bf2c742ab074c4282d07ea3aded9d08e2ebc2129d", "view_program_id": "eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd", "source_program_hash": "eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd", "record_id": "global:T17", "source_query": {"source": "sample:eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd"}}, {"execution_id": "9adcf6f4518aae6328ec8cefa15024705706e8d522bc3a6f44757bcb585f7c32", "view_program_id": "53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b", "source_program_hash": "53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b", "record_id": "global:T18", "source_query": {"source": "sample:53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b"}}, {"execution_id": "e1a13c99f5f1daa50fd89f76f409ac88b9bfb24fe4ccabd1afcb7e2a412933e0", "view_program_id": "2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64", "source_program_hash": "2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64", "record_id": "global:T19", "source_query": {"source": "sample:2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64"}}, {"execution_id": "97618f97937b25e7f367ab2a6445012e69b7fbae259df4e7317e3a97d2ec9b14", "view_program_id": "f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f", "source_program_hash": "f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f", "record_id": "global:T20", "source_query": {"source": "sample:f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f"}}, {"execution_id": "7a35ed76fb850918fe452e5a899995e6c5752902efaf67fa171f2a582ff77a88", "view_program_id": "53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b", "source_program_hash": "53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b", "record_id": "global:T21", "source_query": {"source": "sample:53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b"}}, {"execution_id": "97647b70af5094aeb8af8c81e92a1b95e70dd068c1407e9bc84b2e0ebdee730a", "view_program_id": "c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc", "source_program_hash": "c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc", "record_id": "global:T22", "source_query": {"source": "sample:c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc"}}, {"execution_id": "de7be023add7cb1cc781daacd2d1dbb98ac3dbc268e1ad639c76e95a8b8a2f17", "view_program_id": "eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd", "source_program_hash": "eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd", "record_id": "global:T23", "source_query": {"source": "sample:eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd"}}, {"execution_id": "4f8f17cc88c8a0bc66551702f060c7f7b45deacdc7d5657b589ab7c82c452253", "view_program_id": "2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64", "source_program_hash": "2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64", "record_id": "global:T24", "source_query": {"source": "sample:2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64"}}, {"execution_id": "bbed97764b62668a745d7232e6546800b988523e25ac7d09c93e93bd040a78bc", "view_program_id": "c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc", "source_program_hash": "c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc", "record_id": "global:T25", "source_query": {"source": "sample:c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc"}}, {"execution_id": "4a4a348bed2dc5cfe0e05e9e331b9aef5e6324c80cc21f77e566c16ae4f7d6ac", "view_program_id": "53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b", "source_program_hash": "53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b", "record_id": "global:T26", "source_query": {"source": "sample:53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b"}}, {"execution_id": "738bdc5aff9be5048a0e6396f5b73b2ed1a6b8954c2290f87e1e944070fdc9c3", "view_program_id": "eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd", "source_program_hash": "eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd", "record_id": "global:T27", "source_query": {"source": "sample:eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd"}}, {"execution_id": "d5648ade6772c90b3dbb0b8da30cc3fa9379692fa9102fdb4532aca42d36bbd4", "view_program_id": "f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f", "source_program_hash": "f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f", "record_id": "global:T28", "source_query": {"source": "sample:f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f"}}, {"execution_id": "750bd3bdea0834be4a99148afbc06aecf2a8065a29ba1f1235888eaf0074580e", "view_program_id": "f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f", "source_program_hash": "f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f", "record_id": "global:T29", "source_query": {"source": "sample:f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f"}}, {"execution_id": "ab4f6ed4327b05b72cb75a7200137cbe0770d6cca404c5f1cd79b7da3d074dfb", "view_program_id": "c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc", "source_program_hash": "c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc", "record_id": "global:T30", "source_query": {"source": "sample:c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc"}}, {"execution_id": "ee0770a1e4d5c775b4bbe5632059021351e17ad367f23771b638370e0c85cd2e", "view_program_id": "eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd", "source_program_hash": "eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd", "record_id": "global:T31", "source_query": {"source": "sample:eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd"}}, {"execution_id": "3e1f292d9cfff9bbd7d2d7210fb9a712fd0bd93e19b72103280a8413e333c40b", "view_program_id": "53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b", "source_program_hash": "53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b", "record_id": "global:T32", "source_query": {"source": "sample:53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b"}}, {"execution_id": "0d542de8b64b9e2900e0f78fff2050264f9f48046897a33a3b5d19a508fd0cf7", "view_program_id": "2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64", "source_program_hash": "2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64", "record_id": "global:T33", "source_query": {"source": "sample:2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64"}}, {"execution_id": "c37888768deec1c8b8dd37292b85ef54dfadfde64df863ad2ce80160aaea7938", "view_program_id": "2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64", "source_program_hash": "2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64", "record_id": "global:T34", "source_query": {"source": "sample:2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64"}}, {"execution_id": "1a469eb3aa64a91e54673f72c73e1e690d2c2e2f21eb3b6a496b0770018b6b4e", "view_program_id": "c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc", "source_program_hash": "c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc", "record_id": "global:T35", "source_query": {"source": "sample:c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc"}}, {"execution_id": "8fe0e84a08a2e5644f63f8689b637db893291eba3bc0df9eb34a403ebba9508d", "view_program_id": "f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f", "source_program_hash": "f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f", "record_id": "global:T36", "source_query": {"source": "sample:f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f"}}]

## sampled_programs

[{"source_program_hash": "c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc", "record_ids": ["global:T01", "global:T06", "global:T13", "global:T15", "global:T16", "global:T22", "global:T25", "global:T30", "global:T35"], "execution_ids": ["de96a6d4f461c98ec3f9d9013d0bc4ac5207c280fc4d599e0a8f0173593d3921", "da644241aae68cb519c0a77e4d224b8badb3cdaf9ae54c991d75b63335febdde", "60057c17b12d9eefcbec695445424de8d0f0b4eccc8b8df2bd32c2a3660eca28", "e543cd36e18c8c1f95597d62577263ea239e2774e5ae7d17e6343b5fb27f5859", "c6fd7185c0d785bd190cdbafbafd856e1f63ae3d05295ae66a0e815dca413f7d", "97647b70af5094aeb8af8c81e92a1b95e70dd068c1407e9bc84b2e0ebdee730a", "bbed97764b62668a745d7232e6546800b988523e25ac7d09c93e93bd040a78bc", "ab4f6ed4327b05b72cb75a7200137cbe0770d6cca404c5f1cd79b7da3d074dfb", "1a469eb3aa64a91e54673f72c73e1e690d2c2e2f21eb3b6a496b0770018b6b4e"], "view_program_ids": ["c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc"], "source_query": {"source": "sample:c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc"}}, {"source_program_hash": "53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b", "record_ids": ["global:T02", "global:T03", "global:T18", "global:T21", "global:T26", "global:T32"], "execution_ids": ["44175744f69f2b8bcabe1638392f5e64e4c00491f678ff44b51807b267115b2d", "9e42c5421f32bd59e9eba2199acbaa5419d52b264b8d59e2a9caa8f629f3dd35", "9adcf6f4518aae6328ec8cefa15024705706e8d522bc3a6f44757bcb585f7c32", "7a35ed76fb850918fe452e5a899995e6c5752902efaf67fa171f2a582ff77a88", "4a4a348bed2dc5cfe0e05e9e331b9aef5e6324c80cc21f77e566c16ae4f7d6ac", "3e1f292d9cfff9bbd7d2d7210fb9a712fd0bd93e19b72103280a8413e333c40b"], "view_program_ids": ["53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b"], "source_query": {"source": "sample:53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b"}}, {"source_program_hash": "eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd", "record_ids": ["global:T04", "global:T05", "global:T11", "global:T17", "global:T23", "global:T27", "global:T31"], "execution_ids": ["281b8dae4b7b6b28aa8d9142231723a53dbd95909edcd37994cd72fc748587b3", "dd9db559c4952ead32040ad39ba46f3217ac2c840e550e405b03e05b27c264e7", "dde2d5c446069aa1977a4c26a0decc69e30d1d91174720fed7266d7f2fb1ac3f", "024d137513f642d19913a30bf2c742ab074c4282d07ea3aded9d08e2ebc2129d", "de7be023add7cb1cc781daacd2d1dbb98ac3dbc268e1ad639c76e95a8b8a2f17", "738bdc5aff9be5048a0e6396f5b73b2ed1a6b8954c2290f87e1e944070fdc9c3", "ee0770a1e4d5c775b4bbe5632059021351e17ad367f23771b638370e0c85cd2e"], "view_program_ids": ["eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd"], "source_query": {"source": "sample:eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd"}}, {"source_program_hash": "2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64", "record_ids": ["global:T07", "global:T08", "global:T12", "global:T19", "global:T24", "global:T33", "global:T34"], "execution_ids": ["b261df5b8a75670752eb21f96dd05d54c7d51ebe4b0811d644c12f4667ca8ca2", "ec0ae399eb500f5129a269e2094e39eba6da14339ab879f2e2440b675435bd83", "7f436525d1f8fd51846b435ddb63452b5ad4018748405e50da9eabc50e9c48a8", "e1a13c99f5f1daa50fd89f76f409ac88b9bfb24fe4ccabd1afcb7e2a412933e0", "4f8f17cc88c8a0bc66551702f060c7f7b45deacdc7d5657b589ab7c82c452253", "0d542de8b64b9e2900e0f78fff2050264f9f48046897a33a3b5d19a508fd0cf7", "c37888768deec1c8b8dd37292b85ef54dfadfde64df863ad2ce80160aaea7938"], "view_program_ids": ["2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64"], "source_query": {"source": "sample:2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64"}}, {"source_program_hash": "f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f", "record_ids": ["global:T09", "global:T10", "global:T14", "global:T20", "global:T28", "global:T29", "global:T36"], "execution_ids": ["10a7be24ddea887826cb064eb264f3bf73dfeb5c99fcafba851dd7e10148ffae", "8d55ec6cf44a350d60e99596985b82b3cc3a241d398a842a120ac766958c2b82", "4546e1a9413295a4e5553197a52fb139e7352d382b721580273c465e208fc9e1", "97618f97937b25e7f367ab2a6445012e69b7fbae259df4e7317e3a97d2ec9b14", "d5648ade6772c90b3dbb0b8da30cc3fa9379692fa9102fdb4532aca42d36bbd4", "750bd3bdea0834be4a99148afbc06aecf2a8065a29ba1f1235888eaf0074580e", "8fe0e84a08a2e5644f63f8689b637db893291eba3bc0df9eb34a403ebba9508d"], "view_program_ids": ["f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f"], "source_query": {"source": "sample:f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f"}}]

## Available materials

{"available_sections": ["analysis_summary", "candidate_associations", "candidate_contracts", "coordinate_definitions", "deliverables", "feedback", "incumbent_sample_coverage", "objective", "pool_notes", "problem_summaries", "program", "program_results", "program_source", "record_binding", "record_summary", "results", "sampled_programs", "tools", "trace_sources"], "sources": ["incumbent", "program:policy.py", "runtime:ours_public_api.py", "runtime:prepare_51490bf956b722749d786444ad6b133d0c347969f74c61175dcb1c57c575dc79.py", "runtime:prepare_6d5a70bc32481a19dfd07cfb248f609bab8c9851d7aa22d4275a4c06c8686fde.py", "runtime:prepare_d2d826d26995177a66a7a2595960d57263869c7b0290b129b9e54d576028eb7f.py", "runtime:public_codec.py", "runtime:runtime.py", "runtime:tool_51490bf956b722749d786444ad6b133d0c347969f74c61175dcb1c57c575dc79.py", "runtime:tool_6d5a70bc32481a19dfd07cfb248f609bab8c9851d7aa22d4275a4c06c8686fde.py", "runtime:tool_d2d826d26995177a66a7a2595960d57263869c7b0290b129b9e54d576028eb7f.py", "runtime:validation.py", "pool_tool_01", "trial_w03_p01", "trial_w01_p01", "trial_w02_p01", "trial_w05_p01", "sample:c77ea27d3e328be19ccb4d46505280454e6d759e6ca241439422ab71f2bf7fcc", "sample:53de086ac167498131cb7a5cf34dff83bef2970cc3fdafd38f9103fc043a9e7b", "sample:eb536aa0e2337d584b8f371495a8f0e3add3a51f942b5a1053f1cf8a8c1466dd", "sample:2f6e21fbcf55fae02bd4dc4a6147d3f83b4d91bdf30895c463c5637cb791dd64", "sample:f14220d42e0727e7e6ca68537bba9e1b58f38aa983565805f03ed6a59276661f"], "query_types": ["sections", "tools", "records", "source"]}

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

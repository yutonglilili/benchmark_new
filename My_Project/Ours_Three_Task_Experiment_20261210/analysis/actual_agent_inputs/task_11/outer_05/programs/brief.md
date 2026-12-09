# A4 stage brief

Source version: e914a831bed8627365b615e721fc20c77da0d371d2bdbc7b15f8c60ee5fdd1a1

Evaluation version: None

Registered content paths and diagnostic file locations are workspace relative, including inputs/. Recorded path strings inside public observations are data, not read grants. Case api=None for A3; A12 can resolve its own authorized references.

## objective

{"task": "Pull open the drawer of the white bedside table.", "problem": null, "target": null}

## program

{"entry": {"program_id": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "file": "inputs/programs/18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317/policy.py", "inherited_aliases": {"trial_w01_p01": "d6b64bc65af4b82dc2d6ff247dff67602dab5a0915b5e09384a3c22de0ef4e4e", "trial_w02_p01": "db8eb5de9c50a8228bc029d71ff038de470a435b922f4e8ea7b66e6ecc5adc2b", "trial_w03_p01": "80fb1a1488e3e5b7d768e6c124d3a6913cc656adfc63fa52a0c9ebf27b942b24", "trial_w04_p01": "6e7b7cb564985750742f8c69f93c20b2db2fac8afffaeab5566ee64c5593ccac"}}, "functions": [{"name": "_tool", "line": 62}, {"name": "_tool.invoke", "line": 64}, {"name": "latest_context", "line": 89}, {"name": "log", "line": 167}, {"name": "elapsed", "line": 171}, {"name": "call", "line": 175}, {"name": "vec", "line": 192}, {"name": "base_frame", "line": 207}, {"name": "as_point3", "line": 224}, {"name": "base_xyz", "line": 241}, {"name": "tcp_now", "line": 247}, {"name": "fingers", "line": 258}, {"name": "cloud_of", "line": 270}, {"name": "pose_cloud", "line": 292}, {"name": "masked_cloud", "line": 301}, {"name": "front_frame", "line": 309}, {"name": "locate_panel", "line": 356}, {"name": "band_face", "line": 392}, {"name": "inside_panel", "line": 412}, {"name": "measured_face", "line": 423}, {"name": "molmo_point", "line": 450}, {"name": "box_mask", "line": 470}, {"name": "point_masks", "line": 481}, {"name": "locate_handle", "line": 501}, {"name": "handle_ladder", "line": 512}, {"name": "quat_wxyz_from_axes", "line": 560}, {"name": "preferred_arm", "line": 572}, {"name": "other_arm", "line": 585}, {"name": "wrap_angle", "line": 589}, {"name": "horizontal_radius", "line": 593}, {"name": "planar_geometry", "line": 601}, {"name": "radial_geometry", "line": 622}, {"name": "face_point", "line": 626}, {"name": "clock_out", "line": 638}, {"name": "motion_ok", "line": 642}, {"name": "contact_plan", "line": 646}, {"name": "tcp_residual", "line": 671}, {"name": "arm_joints", "line": 680}, {"name": "ik_key", "line": 689}, {"name": "ik_solve", "line": 696}, {"name": "joint_step", "line": 721}, {"name": "go_to", "line": 753}, {"name": "quat_wxyz_to_xyzw", "line": 772}, {"name": "cartesian_go", "line": 784}, {"name": "reach", "line": 827}, {"name": "probe_plan", "line": 842}, {"name": "approach", "line": 849}, {"name": "seat", "line": 951}, {"name": "same_surface", "line": 983}, {"name": "measure_front", "line": 1003}, {"name": "pull", "line": 1015}, {"name": "capture", "line": 1106}, {"name": "ladder_inputs", "line": 1127}, {"name": "legacy_ladder_inputs", "line": 1174}, {"name": "quat_xyzw_to_wxyz", "line": 1205}, {"name": "probe_axes", "line": 1216}, {"name": "reconcile_probe", "line": 1234}, {"name": "probe_entry", "line": 1263}, {"name": "same_probe", "line": 1279}, {"name": "ladder_entries", "line": 1304}, {"name": "grip_round", "line": 1346}, {"name": "candidate_entries", "line": 1399}, {"name": "candidate_grip_round", "line": 1444}, {"name": "observe", "line": 1518}, {"name": "relocalize", "line": 1530}, {"name": "lattice", "line": 1551}, {"name": "run", "line": 1573}, {"name": "run_task", "line": 1719}], "inherited_aliases": {"trial_w01_p01": "d6b64bc65af4b82dc2d6ff247dff67602dab5a0915b5e09384a3c22de0ef4e4e", "trial_w02_p01": "db8eb5de9c50a8228bc029d71ff038de470a435b922f4e8ea7b66e6ecc5adc2b", "trial_w03_p01": "80fb1a1488e3e5b7d768e6c124d3a6913cc656adfc63fa52a0c9ebf27b942b24", "trial_w04_p01": "6e7b7cb564985750742f8c69f93c20b2db2fac8afffaeab5566ee64c5593ccac"}}

## record_binding

{"packet_id": "79d277142f56356b7cb9c9c1b64123ee1ee2f122576958f6423638a80df4509e", "snapshot_id": "8705f4ce6cff23bac828798643fb8b283890945e0c53b261e3e2453d922ca6f2", "scope": "global", "root": "inputs/rebuffer/global/", "manifest_sha256": "a25dc64f2256c7e94b9cce2a16e70ae76900711049cac50ab8a092829e81064f"}

## record_summary

{"packet_id": "79d277142f56356b7cb9c9c1b64123ee1ee2f122576958f6423638a80df4509e", "snapshot_id": "8705f4ce6cff23bac828798643fb8b283890945e0c53b261e3e2453d922ca6f2", "scope": "global", "schema_version": "ours-public-execution-v3-audit", "layout_revision": "ours-three-level-records-v3-audit", "summary_revision": "program-usage-cohort-provenance-v1", "source_waves": ["f0967595871b80950a0ff08a9c2c9730c03a7c4a83b0026e05f88d547091b665", "aa0cf7a740728402a3e5a77f1d63b6403b18f19ce732298ebd37210e3f56dc0c", "ade216cdc50e9273f511346ba54410b825e5dea89500282d428393c9c6e3441d"], "selected_execution_set_id": "755962ade9b7e201572004529c5f06c2128c55d9dbe6bcd75d5a5f1f5fd52ae6", "sampled_records": {"denominator": 36, "executions": 36, "mean_progress": 0.5555555555555556, "mean_progress_exact": "5/9", "progress_missing_n": 0, "progress_present_n": 36, "success_n": 20, "task_outcomes": {"failure": 16, "success": 20}}, "history_records": {"coverage": "recent three waves, deduplicated by execution_id", "denominator": 132, "executions": 132, "mean_progress": 0.4318181818181818, "mean_progress_exact": "19/44", "progress_missing_n": 0, "progress_present_n": 132, "success_n": 57, "task_outcomes": {"failure": 75, "success": 57}}, "official_cohorts": [{"programs": [{"denominator": 12, "executions": 12, "fresh_execution_n": 0, "mean_progress": 0.0, "mean_progress_exact": "0", "program_id": "3fe1f74897fe294425b07a3bad0784877dad0d8ae2c322379a00677adb6106f0", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 12, "success_n": 0, "task_outcomes": {"failure": 12}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.08333333333333333, "mean_progress_exact": "1/12", "program_id": "773331cdcc62d5ce27eeb8f5c81a8311037e002a32f1b27e29326502946b01cf", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 1, "task_outcomes": {"failure": 11, "success": 1}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.5, "mean_progress_exact": "1/2", "program_id": "8dd1edd3714bc91913c36df7be342794707ae1a454ba49a1056330c82c1afef8", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 6, "task_outcomes": {"failure": 6, "success": 6}}], "wave_id": "f0967595871b80950a0ff08a9c2c9730c03a7c4a83b0026e05f88d547091b665"}, {"programs": [{"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.4166666666666667, "mean_progress_exact": "5/12", "program_id": "10b49e7885156d5119162b95cdf11adf0c0435f05e6d9c6a5f622126cf6a4e70", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 5, "task_outcomes": {"failure": 7, "success": 5}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.5833333333333334, "mean_progress_exact": "7/12", "program_id": "4f339466852086c04edc2d69915644c42b774ddbc20cb12cd711a0f4f19972ba", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 7, "task_outcomes": {"failure": 5, "success": 7}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 0, "mean_progress": 0.5, "mean_progress_exact": "1/2", "program_id": "8dd1edd3714bc91913c36df7be342794707ae1a454ba49a1056330c82c1afef8", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 12, "success_n": 6, "task_outcomes": {"failure": 6, "success": 6}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.4166666666666667, "mean_progress_exact": "5/12", "program_id": "9be2f535e91cb8d59e8cbfe5b24716662345bf1d68aafbda0fc898928ec37ae6", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 5, "task_outcomes": {"failure": 7, "success": 5}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.5833333333333334, "mean_progress_exact": "7/12", "program_id": "cf6dcbf9ec092929c48a2ea0175f04cc19d0378fc019d00c026dff85169da578", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 7, "task_outcomes": {"failure": 5, "success": 7}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.5, "mean_progress_exact": "1/2", "program_id": "d17d95961803e1a7e3da60fe84458a9fac8a059eea157e50446e6f8d29ae1ef2", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 6, "task_outcomes": {"failure": 6, "success": 6}}], "wave_id": "aa0cf7a740728402a3e5a77f1d63b6403b18f19ce732298ebd37210e3f56dc0c"}, {"programs": [{"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.5833333333333334, "mean_progress_exact": "7/12", "program_id": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 7, "task_outcomes": {"failure": 5, "success": 7}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.6666666666666666, "mean_progress_exact": "2/3", "program_id": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 8, "task_outcomes": {"failure": 4, "success": 8}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.4166666666666667, "mean_progress_exact": "5/12", "program_id": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 5, "task_outcomes": {"failure": 7, "success": 5}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 0, "mean_progress": 0.5833333333333334, "mean_progress_exact": "7/12", "program_id": "cf6dcbf9ec092929c48a2ea0175f04cc19d0378fc019d00c026dff85169da578", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 12, "success_n": 7, "task_outcomes": {"failure": 5, "success": 7}}], "wave_id": "ade216cdc50e9273f511346ba54410b825e5dea89500282d428393c9c6e3441d"}], "sampled_program_statistics": [{"coverage": "selected sample only", "executions": 12, "generated_tool_calls": 16, "record_ids": ["global:T01", "global:T02", "global:T07", "global:T12", "global:T13", "global:T14", "global:T22", "global:T23", "global:T25", "global:T28", "global:T31", "global:T34"], "source_program_hash": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "tools": [{"calls": 16, "execution_effect": {"joint_outcomes": {}, "known_coverage": null, "outcomes": {}, "requested": false, "status": "not_requested"}, "executions_with_calls": 12, "output_quality": {"joint_outcomes": {}, "known_coverage": 1.0, "outcomes": {"pass": 16}, "requested": true, "status": "observed"}, "query": {"records": ["global:T01:F01", "global:T02:F01", "global:T02:F02", "global:T07:F01", "global:T12:F01", "global:T12:F02", "global:T13:F01", "global:T14:F01", "global:T14:F02", "global:T22:F01", "global:T23:F01", "global:T25:F01", "global:T28:F01", "global:T28:F02", "global:T31:F01", "global:T34:F01"]}, "runtime": {"attempted": 16, "statuses": {"returned": 16}}, "tool_version": "6e7b7cb564985750742f8c69f93c20b2db2fac8afffaeab5566ee64c5593ccac"}], "view_program_ids": ["137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c"]}, {"coverage": "selected sample only", "executions": 12, "generated_tool_calls": 16, "record_ids": ["global:T03", "global:T06", "global:T08", "global:T09", "global:T17", "global:T18", "global:T19", "global:T24", "global:T27", "global:T33", "global:T35", "global:T36"], "source_program_hash": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "tools": [{"calls": 16, "execution_effect": {"joint_outcomes": {}, "known_coverage": null, "outcomes": {}, "requested": false, "status": "not_requested"}, "executions_with_calls": 12, "output_quality": {"joint_outcomes": {}, "known_coverage": 1.0, "outcomes": {"pass": 16}, "requested": true, "status": "observed"}, "query": {"records": ["global:T03:F01", "global:T06:F01", "global:T06:F02", "global:T08:F01", "global:T08:F02", "global:T09:F01", "global:T17:F01", "global:T18:F01", "global:T18:F02", "global:T19:F01", "global:T24:F01", "global:T24:F02", "global:T27:F01", "global:T33:F01", "global:T35:F01", "global:T36:F01"]}, "runtime": {"attempted": 16, "statuses": {"returned": 16}}, "tool_version": "6e7b7cb564985750742f8c69f93c20b2db2fac8afffaeab5566ee64c5593ccac"}], "view_program_ids": ["18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317"]}, {"coverage": "selected sample only", "executions": 12, "generated_tool_calls": 19, "record_ids": ["global:T04", "global:T05", "global:T10", "global:T11", "global:T15", "global:T16", "global:T20", "global:T21", "global:T26", "global:T29", "global:T30", "global:T32"], "source_program_hash": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "tools": [{"calls": 19, "execution_effect": {"joint_outcomes": {}, "known_coverage": null, "outcomes": {}, "requested": false, "status": "not_requested"}, "executions_with_calls": 12, "output_quality": {"joint_outcomes": {}, "known_coverage": 1.0, "outcomes": {"pass": 19}, "requested": true, "status": "observed"}, "query": {"records": ["global:T04:F01", "global:T04:F02", "global:T05:F01", "global:T10:F01", "global:T10:F02", "global:T11:F01", "global:T15:F01", "global:T16:F01", "global:T16:F02", "global:T20:F01", "global:T20:F02", "global:T21:F01", "global:T26:F01", "global:T26:F02", "global:T29:F01", "global:T30:F01", "global:T30:F02", "global:T32:F01", "global:T32:F02"]}, "runtime": {"attempted": 19, "statuses": {"returned": 19}}, "tool_version": "6e7b7cb564985750742f8c69f93c20b2db2fac8afffaeab5566ee64c5593ccac"}], "view_program_ids": ["437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3"]}], "coverage": "Selected traces only; absence from this sample does not establish absence of calls.", "structure": "L1 batch facts; L2 traces/fragments/statistics; L3 explicit registered assets.", "statistics_query": {"records": ["global:statistics"]}}

## incumbent_sample_coverage

{"source_program_hash": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "status": "sampled"}

## analysis_summary

{"integration_note": null, "kind": "agent_judgment", "manifest_identity": "425a5e962460cebfd48f222f475446eb93adf03136f5f9b676a1cc999e97404d", "problem_count": 1, "problem_ids": ["p01"], "source_file": "outputs/submission/problems.json", "source_stage": "outer_05/analysis"}

## candidate_associations

[{"version": "2eb91c3b7d8bcc60a31726da30b7e5045750bb3514c73fbffaa17193d168d609", "problem_id": "p01", "epoch_id": "b9c74968cf6b6afa2cbb6cf4adf46089438feda4035f850926fb73efe5fcb30a", "problem_sources": [{"execution_id": "c4355d3615def31c7597dbc15c2583fa505a37864a6b9ac924812162f9f8caee", "capture_id": "capture_16", "status": "outside_sample", "query": null}, {"execution_id": "9ff9c20e63d40dbca63a8196ea53392b12c590927b1576db104ab0b1da929984", "capture_id": "capture_73", "status": "outside_sample", "query": null}, {"execution_id": "ad90162831dfaff38c396b8c1031f4ee6fe8e0631af835e9632f5832e8d5a84f", "capture_id": "capture_6", "status": "outside_sample", "query": null}, {"execution_id": "c4355d3615def31c7597dbc15c2583fa505a37864a6b9ac924812162f9f8caee", "capture_id": "capture_71", "status": "outside_sample", "query": null}, {"execution_id": "7e57ac90939b753c7b9920ed586e0b6287bbc6ca1dab7306d31db94f41779d40", "capture_id": "capture_101", "status": "outside_sample", "query": null}, {"execution_id": "e137434d199db302ef45237a3cfcef9006f81c19d30cd07aa465e2cd71560012", "capture_id": "capture_6", "status": "in_packet", "query": {"records": ["global:T17:F06"]}}, {"execution_id": "5f021ff0066713351f77c5aedb06163a0b48fbb9b21eb832fde38b12a7175dcf", "capture_id": "capture_54", "status": "outside_sample", "query": null}, {"execution_id": "0466ae558c4840abbc779c0689be6cc94c090eda2f245fcb2977e4809b953223", "capture_id": "capture_6", "status": "outside_sample", "query": null}, {"execution_id": "4b31fe237159c05db920fa5f1844ce52666b9a4a3adcb45afc0dea2b665da91d", "capture_id": "capture_48", "status": "outside_sample", "query": null}, {"execution_id": "e1d1ecc8ab1446c1b3164e325dbb55c9a8dcb55c043c5b662dd267503fc79010", "capture_id": "capture_18", "status": "in_packet", "query": {"records": ["global:T05:F01", "global:T05:F21"]}}, {"execution_id": "908cc908b5ef64b918d3b54500e396cddb65b4d12daffedeefdebeea77473429", "capture_id": "capture_16", "status": "outside_sample", "query": null}, {"execution_id": "1e4e263e5741de043078065d6ee6b6c68baddf8cf1990dce0850e0b0024282a1", "capture_id": "capture_21", "status": "outside_sample", "query": null}, {"execution_id": "a59cd7d03ea2191a20a7e1ee327337237f9f931908bbb39914e33ab793b6f32c", "capture_id": "capture_6", "status": "in_packet", "query": {"records": ["global:T14:F07"]}}, {"execution_id": "32c51d0418e30827eaeec35419d0335e9c435fd9d725c2fad768e89306b0e0f9", "capture_id": "capture_21", "status": "in_packet", "query": {"records": ["global:T36:F01", "global:T36:F22"]}}, {"execution_id": "739f86077d32cf354d2f77ac420a1ac3248389a5b7102c709e8273c78eb1b5ef", "capture_id": "capture_19", "status": "in_packet", "query": {"records": ["global:T32:F01", "global:T32:F21"]}}, {"execution_id": "6293b55af5efd5624aa52118704f63e4a4f92c6f22b3249258fa194827ee05d8", "capture_id": "capture_17", "status": "outside_sample", "query": null}, {"execution_id": "ca1643d5e64c6fca695c11e88715e813edcdcb9cb0257c3eada627c50fa6b849", "capture_id": "capture_73", "status": "outside_sample", "query": null}, {"execution_id": "b9e0833dc44b3cd5fe369817e9971d7107796bedbddbe1b37d0c47e504b1da9b", "capture_id": "capture_10", "status": "in_packet", "query": {"records": ["global:T07:F10"]}}, {"execution_id": "ca1643d5e64c6fca695c11e88715e813edcdcb9cb0257c3eada627c50fa6b849", "capture_id": "capture_55", "status": "outside_sample", "query": null}, {"execution_id": "b3d6101845589f92133dd8fce9575fbe4748a07f67714bbb0bad0c08677dfe7b", "capture_id": "capture_9", "status": "outside_sample", "query": null}, {"execution_id": "6b60815ccdd4917a7a7f6e213c35c0a24284eb0c40f73e9072b3d4b2c0fa0835", "capture_id": "capture_6", "status": "outside_sample", "query": null}, {"execution_id": "efbfca5e9d919b1ddca0454df320ed2c3805080f7606a91d8401598e33ab41bf", "capture_id": "capture_9", "status": "outside_sample", "query": null}, {"execution_id": "fe95edfed3f1528b2ac61d40d6d061eefdd3f9f1edb1765b2a7ca9767432ee00", "capture_id": "capture_8", "status": "outside_sample", "query": null}, {"execution_id": "331683a044d6dbc8b4a655da86973b526f81998dd31f271a65b26feb767f92a3", "capture_id": "capture_11", "status": "outside_sample", "query": null}, {"execution_id": "ecf996f2d46c35492a5542cc92a65c245794c4f75c0d67375bb9aed1f7a7821e", "capture_id": "capture_54", "status": "outside_sample", "query": null}, {"execution_id": "2ecefcbe0fd02121ec5fb14077759ad1ca0094c558be77e4e05cea319d2239ae", "capture_id": "capture_17", "status": "in_packet", "query": {"records": ["global:T09:F01", "global:T09:F18"]}}, {"execution_id": "fb8eab6417c318185ced7edad7319b628ee1b7db8f36eec2eacb8ced4cc9b624", "capture_id": "capture_81", "status": "outside_sample", "query": null}, {"execution_id": "86a727e9c1aa686534e555b111e4a45ff7c89ea943c5f2a63cfd82783eee4313", "capture_id": "capture_19", "status": "outside_sample", "query": null}, {"execution_id": "5d43ae95314b690679c88f7e69e4a97cd30d5ae47c21cf0915dc23be572926aa", "capture_id": "capture_91", "status": "outside_sample", "query": null}, {"execution_id": "c04623c87617db7e855271c5db95dc14e0e0c416954dce096cdbf050800429db", "capture_id": "capture_19", "status": "outside_sample", "query": null}, {"execution_id": "5d43ae95314b690679c88f7e69e4a97cd30d5ae47c21cf0915dc23be572926aa", "capture_id": "capture_16", "status": "outside_sample", "query": null}, {"execution_id": "70ebd7cebdbccdf8d16605b827d78364726760c531f73ededbe12ccfe1b4027d", "capture_id": "capture_7", "status": "outside_sample", "query": null}, {"execution_id": "c8dde10303c6cbfa88cde758e6cc9a93abf8de16d82b1a463e9648929fabd78b", "capture_id": "capture_91", "status": "outside_sample", "query": null}, {"execution_id": "38d00449fa9c1e7214f3be0e49bd1b5c0aa0126049b901f076a1e650698a2110", "capture_id": "capture_24", "status": "in_packet", "query": {"records": ["global:T25:F26"]}}, {"execution_id": "c8dde10303c6cbfa88cde758e6cc9a93abf8de16d82b1a463e9648929fabd78b", "capture_id": "capture_48", "status": "outside_sample", "query": null}, {"execution_id": "850f7866b7e37163c67ed96da99fd8a920152c0fd5b70ab2f7725a13ee0d3eeb", "capture_id": "capture_17", "status": "outside_sample", "query": null}, {"execution_id": "c9f2e1fefc1639a3a052493536d0f3db71b94ea3c3a22f6b48f9017386a8a5a3", "capture_id": "capture_20", "status": "in_packet", "query": {"records": ["global:T20:F01", "global:T20:F24"]}}, {"execution_id": "c257dee575f5ac5f1a65eb41e53ea02a73a63d17b19ab55c72edfe2a6a4d0072", "capture_id": "capture_59", "status": "outside_sample", "query": null}, {"execution_id": "c9f2e1fefc1639a3a052493536d0f3db71b94ea3c3a22f6b48f9017386a8a5a3", "capture_id": "capture_6", "status": "in_packet", "query": {"records": ["global:T20:F07"]}}, {"execution_id": "4d090895b05c4201d9809c2ad79b7ebf7c34af5a61db900777eb3af9c32f8bf1", "capture_id": "capture_66", "status": "in_packet", "query": {"records": ["global:T24:F02", "global:T24:F76"]}}, {"execution_id": "e73873546c79223c6ce7a3bd308a3c58789ba0f5bdcb1cd55ebe4ba729d16032", "capture_id": "capture_104", "status": "outside_sample", "query": null}, {"execution_id": "91d69f3d2f79a8a8f9a8b39e40b48e5be46cced7ff5bd04642355f315cfbdd53", "capture_id": "capture_18", "status": "in_packet", "query": {"records": ["global:T03:F01", "global:T03:F21"]}}, {"execution_id": "56640573cfa215e6a4b4fd202a3c243b8e321014c5fd43745cb3ab4f25eef85b", "capture_id": "capture_18", "status": "outside_sample", "query": null}, {"execution_id": "801f158dd7717ed422087d25f50d2b498c1a366ebcf0f370f109057a703d62cc", "capture_id": "capture_19", "status": "outside_sample", "query": null}, {"execution_id": "c488d9605a06ab0e30f798e3f20666de0ef7d0b01887bf42020c05e2dabe7cd2", "capture_id": "capture_66", "status": "outside_sample", "query": null}, {"execution_id": "e3ff728b83170e0a436541fc6f7228a3d06ab7750acb6d8d0725faaa21b93d7e", "capture_id": "capture_9", "status": "outside_sample", "query": null}, {"execution_id": "c488d9605a06ab0e30f798e3f20666de0ef7d0b01887bf42020c05e2dabe7cd2", "capture_id": "capture_54", "status": "outside_sample", "query": null}, {"execution_id": "f3e90a668d1e085c5cd62be0ba41aa9a3f3d9abb6280bdd67ca31bb85edf7b26", "capture_id": "capture_8", "status": "outside_sample", "query": null}], "history": {"status": "no_recorded_calls", "query": null, "scope": "complete completed development waves in this task", "recorded_calls": 0}, "use_plan_ref": "candidate_contracts/0/use_plan"}]

## pool_notes

{"6e7b7cb564985750742f8c69f93c20b2db2fac8afffaeab5566ee64c5593ccac": "REPLACES pool_tool_01 (version 80fb1a1488e3e5b7d768e6c124d3a6913cc656adfc63fa52a0c9ebf27b942b24) in the same capability slot: Q=manipulation, goal/checker goal_1, output_quality, capability group manipulation/ladder_output_quality. IDENTITY: selection_name trial_w04_p01, version 6e7b7cb564985750742f8c69f93c20b2db2fac8afffaeab5566ee64c5593ccac, problem p01, card name candidate_01, epoch 7ea552431b0371ef07167c26008b1b4b8ab9c7c8684089ee5dee5e730c0a07ef, contract_hash 39364481cfb9e309be9980d11f1ad4c564f5fff3f37d16b899b31bf18d739694, locked=false, dependencies [] (numpy plus standard library only; no dependency_graph change). It keeps the same run(inputs) call site, the same seven input fields (points_world, obb_center_world, obb_quaternion_wxyz in WXYZ, obb_extent_m, target_entity, input_camera, input_frame) and the same two output branches as the version it replaces, so existing frozen consumers need no interface change. WHY REPLACE RATHER THAN ADD: the p01 use_plan asks to revise the ladder capability in place (no new name, no new dependency) - same capability name, same goal slot, same interfaces, changed geometry gates - and this round's only offered immutable candidate implements that revision; the superseded version's recorded real-call behaviour is dominated by the exact declined-geometry defect p01 names, while this version emitted a gate-passing ladder on every recorded real call. PREPARED LOCAL EVIDENCE (scope: prepared fixed public cases only, not real executions): handoff ranking for p01 = 48 cases across seeds 1-12 (4 quality cases per seed), all_fixed_cases_verified=true, evaluable_cases_ready=true, hard_contract_pass_rate=1.0, quality_count=48, unscorable_count=0, expected_rejection_count=0, score_q=1000000, rank 1. The prepared cases are public get_object_pose captures (all outside the sampled execution package) and their gates are evaluated only on an emitted ladder, so 48/48 says nothing about abstention coverage on unseen captures, and local READY is not grasp contact, IK feasibility, collision-free approach or an opened drawer. score_q 1000000 is not directly comparable with the superseded version's 613268 on its own 48-case record because the contracts and measurement sets differ (39364481... vs 0cc47ddb...). REAL DEVELOPMENT EXECUTIONS (official maintenance statistics; the per-tool current-wave slice and deduplicated history are identical at 51 calls, so no older calls exist for this version): runtime attempted=51, statuses returned=51 (no runtime error recorded); output_quality status=observed, known_coverage=1.0, pass=51, fail=0, observed_pass_rate=1.0, all under the single condition 776c4fba27f76b57f786c32a438c543e98b135863b8196c233f0a693ebc2fa03 (checkpoint call_29) naming cloud_radius_m, contact_spread_m, max_approach_cosine, max_probe_plane_offset_m, max_probe_surface_distance_m, mean_probe_surface_distance_m, min_approach_cosine, min_probe_separation_m, normal_pca_alignment_deg, normal_unit_error, point_count, probe_count, probe_quaternion_unit_error and probe_roll_diversity_deg. Zero recorded abstentions here, against 72 recorded abstentions for the version it replaces; pass counts under different checker contracts are not comparable as rates. SELECTED-SAMPLE CONTEXT (coverage 'selected sample only'; 36 fresh executions of the wave): every sampled ladder call went to this version - 16 calls in program 137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c (7 success / 5 failure), 16 in round-best 18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317 (8 success / 4 failure, progress 2/3) and 19 in 437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3 (5 success / 7 failure) - all pass, and no call to another ladder alias appears in the sampled records of those programs (sample coverage is 'selected sample only', so absence there does not prove absence everywhere). Sampled whole-task outcomes are joint: 20 success / 16 failure, and task_11 reads success 20 / failure 16 for this version. Those programs also call many robot APIs and the official statistics publish no per-execution attribution, so no task benefit or harm is attributed to this ladder. execution_effect status=not_requested (no execution-effect check is declared): neither a pass nor a functional failure. DECLARED LIMITS (card facts, not hypotheses): abstains only for fewer than three finite points, a point/line-collapsed spectrum, or a front where no two seats at least 0.0078125 m apart fall inside the 0.006 m band under any tried hypothesis (MSAC consensus, unweighted PCA thin axis, measured OBB thin axis); seats are measured points so surface distance is zero by construction and the declared plane passes through the measured cloud centroid along the declared normal; the outward sign is an emptier-side convention that the frozen consumer re-signs toward its own base; only one partial-view capture is used. MISSING EVIDENCE: no head-to-head execution of this version against the other ladder aliases on the same captures; 51 real calls cannot establish coverage or geometric correctness on unseen captures; no observation links a refused solve_ik seat attempt or a failed pull to this ladder. REPLACE-VERSUS-ADD REASONING (judgment, not a measured comparison): the offered revision's declared admission gates are strictly weaker than the superseded version's on the same call site and fields - at least three finite, non-collinear measured points instead of at least six measured 31.25 mm slab points with at least 15 % of the cloud inside that band, seats separated by at least 0.0078125 m instead of 0.042 m, and seats inside a 0.0035-0.0058 m front band against the declared 0.006 m plane-offset gate - and both versions give each seat its own roll about the approach axis, so a capture that the superseded version could serve stays eligible under the revision while the sparse knob-front captures it declined become eligible. That is an inference from the two declared cards, not a head-to-head execution result, and the revision's abstention branch is retained for genuinely degenerate patches (fewer than three finite points, point/line-collapsed spectrum, or no two seats 0.0078125 m apart inside the front band under any tried hypothesis).", "d6b64bc65af4b82dc2d6ff247dff67602dab5a0915b5e09384a3c22de0ef4e4e": "RETAINED ACTIVE VERSION pool_tool_02 (version d6b64bc65af4b82dc2d6ff247dff67602dab5a0915b5e09384a3c22de0ef4e4e, card candidate_02, goal probe_ladder_output, contract_hash 4f23c91a207177d9f5562a2ef8cdeceff8be63197b29b90f986486b830cd0ff1, epoch a09006dc31c3e0872bac6540ab624e52ae37d951947293f6f35c28ccceb57d6b, active=true, current_candidate=false). DECISION: keep active; no removal and no replacement this round. REAL DEVELOPMENT EXECUTIONS (official maintenance statistics): deduplicated history attempted=38, statuses returned=38 (no runtime error recorded); output_quality status=observed, known_coverage=1.0, pass=38, fail=0, observed_pass_rate=1.0, all under condition 10508734e1b199fa9a508fbacf9042ded2657036815ec9852603177d434f80cf (checkpoint call_23) naming approach_axis_error_deg, ladder_span_m, max_probe_plane_offset_m, min_probe_separation_m, normal_deviation_deg, plane_residual_rms_m, probe_count and support_fraction; the per-tool current-wave slice recorded for this version is attempted=8, pass=8. execution_effect status=not_requested (no execution-effect check is declared). TASK OUTCOMES: task_11 success 2 / failure 23 (deduplicated history), joint whole-task outcomes of programs that also call other ladder aliases; a perfect gate record alongside mostly failing tasks shows that a gate pass is not task benefit, and symmetrically does not establish harm. WHY KEPT: it is the only active ladder tool that accepts the alias field names surface_points_world / observed_obb_center_world / observed_obb_quaternion_wxyz / observed_obb_extent_m / observed_target_entity, and the frozen consumer builds exactly that five-field mapping for its legacy fallback (LEGACY_ALIAS trial_w01_p01), so removing it would drop an observed consumer field-mapping fallback; no functional failure of this version is established. OBSERVED LIMITATION: one common Lift2 orientation is copied onto every probe, so a multi-probe ladder carries one wrist problem per round; this is a declared design limitation, not a recorded execution failure.", "db8eb5de9c50a8228bc029d71ff038de470a435b922f4e8ea7b66e6ecc5adc2b": "RETAINED ACTIVE VERSION pool_tool_03 (version db8eb5de9c50a8228bc029d71ff038de470a435b922f4e8ea7b66e6ecc5adc2b, card candidate_01, goal ladder_output_quality, contract_hash 95a38ffc1ef7ad0a578bd7755c6e0c954fc97552ace35838fe96c6a96404722c, epoch b21b5ee60b0167e480fb7826d00a72793082e99b11776c884c3fc49486df2951, active=true, current_candidate=false). DECISION: keep active; no removal and no replacement this round. REAL DEVELOPMENT EXECUTIONS (official maintenance statistics): deduplicated history attempted=126, statuses returned=126 (no runtime error recorded); output_quality status=observed, known_coverage=1.0, pass=88, fail=38, observed_pass_rate=0.6984126984126984. Both conditions carry the same 11 ladder measurements (contact_spread_m, max_approach_axis_error_deg, max_probe_plane_offset_m, max_probe_quaternion_unit_error, max_probe_surface_distance_m, min_probe_approach_cosine, min_probe_separation_m, normal_unit_error, outward_side_occupancy, probe_count, probe_plane_point_count), so the 38 fails are measured criterion results (condition ff436302037e3a16d9870f0355d42e1c58a2ce31e9736c70b3e33cce7a1877b5, checkpoint call_22) rather than recorded abstentions, and the passes are condition bf01d600d83045e5341f779787eba81f35330c7642881a5799523ca3c302e18f (checkpoint call_32); the per-tool current-wave slice recorded for this version is attempted=18 with pass 10 / fail 8. execution_effect status=not_requested (no execution-effect check is declared). TASK OUTCOMES: task_11 success 24 / failure 39 (deduplicated history), joint whole-task outcomes with no per-execution attribution. WHY KEPT: no functional failure is established (126/126 calls returned), its recorded coverage is the broadest among the still-active ladder versions, and its RANSAC-consensus plane is an independent method from the sparse MSAC revision that now heads the consumer chain; the selected 36-execution sample contains no calls to this version, so the official totals above are the basis for counts, not the sample. CONTRACT COMPARABILITY: its 88/126 pass count uses contract 95a38ffc and must not be compared with 35/107 under 0cc47ddb or 51/51 under 39364481. OBSERVED LIMITATION: one common Lift2 orientation is copied onto every probe (TCP +Y from world +Z, or the principal in-plane axis), so probe diversity is positional only; the declared outward sign is a convention that the frozen consumer re-signs toward its own base; probes are measured contact points, not IK-verified poses."}

## program_results

{"cf6dcbf9ec092929c48a2ea0175f04cc19d0378fc019d00c026dff85169da578": {"executions": 12, "outcomes": {"success": 7, "failure": 5}}, "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c": {"executions": 12, "outcomes": {"success": 7, "failure": 5}}, "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3": {"executions": 12, "outcomes": {"success": 5, "failure": 7}}, "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317": {"executions": 12, "outcomes": {"success": 8, "failure": 4}}}

## problem_summaries

[{"objective": "Decide which measured contact seats on a sparse drawer-knob front the Lift2 gripper should commit to, in which order, so a drawer-pull policy stops spending rounds on unsupported off-part seats.", "known_issues": "not_recorded", "judgments_source": "problem_state.judgments", "stop_reason": "READY", "epoch_id": "b9c74968cf6b6afa2cbb6cf4adf46089438feda4035f850926fb73efe5fcb30a", "handoff": [{"version": "2eb91c3b7d8bcc60a31726da30b7e5045750bb3514c73fbffaa17193d168d609", "ranking": {"case_count": 48, "coverage": {"all_fixed_cases_verified": true, "case_count": 48, "eligible": true, "evaluable_cases_ready": true, "expected_rejection_count": 0, "hard_contract_pass_rate": 1.0, "quality_count": 48, "ready": true, "rejection_correct_rate": null, "score_q": 1000000, "seed_coverage": {"1": {"quality": 4}, "10": {"quality": 4}, "11": {"quality": 4}, "12": {"quality": 4}, "2": {"quality": 4}, "3": {"quality": 4}, "4": {"quality": 4}, "5": {"quality": 4}, "6": {"quality": 4}, "7": {"quality": 4}, "8": {"quality": 4}, "9": {"quality": 4}}, "unscorable_count": 0}, "rank": 1, "score_q": 1000000, "valid_case_count": 48}}], "problem": {"Q": "manipulation", "id": "p01", "problem": "Program 18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317 (12 sampled executions, 8 success / 4 failure) fails the drawer pull after a committed close. In global:T06, global:T08 and global:T18 close_gripper returned True, check_object_in_hand returned False, finger joints 16/17 stayed at 0.0/0.0 rad and pull credited 0.000 m of measured drawer-front travel; global:T24 never reached a close. Each of those rounds had already been spent on a contact seat taken from the sparse knob-front ladder. The recorded ladder seats are measured cloud points, but they are not all on the part: per call 3-4 seats share one approach axis and 1-2 seats sit 50-90 mm below the measured knob front (z ~0.54-0.56 against a measured front near z ~0.615) and carry at most 3 measured points within 0.02 m, while every seat seen in a successful pull carries at least 4. The consumer has no decision step that tests a seat against the measured patch it sits in or that orders seats: seat() takes ladder order as given, so rounds are committed to unsupported seats, and no existing tool returns this decision. get_object_pose returns partial-view geometry with no admissibility; the ladder tool returns 3-4 equally ranked seats; check_object_in_hand reports only after the close, so it cannot prevent the wasted round. The missing reusable capability is a seat admissibility and ranking decision over measured sparse front geometry, evaluated offline on real sparse knob-front captures."}, "use_plan_refs": ["candidate_contracts/0/use_plan"]}]

## candidate_contracts

[{"version": "2eb91c3b7d8bcc60a31726da30b7e5045750bb3514c73fbffaa17193d168d609", "alias": "trial_w05_p01", "signature": "run(inputs)", "locked": false, "contract": {"Q": ["manipulation"], "input_description": "points_world: (M,3) float64 measured segmented surface points in the world frame, metres, exactly as returned by get_object_pose(object_name)[3]; M is 5..400 after preparation, non-finite or empty clouds are unusable. obb_center_world: (3,) float64 world OBB centre in metres, the partial-view observed surface centre returned by get_object_pose(object_name)[0]; it is not the physical object origin. obb_quaternion_wxyz: (4,) float64 unit quaternion in WXYZ order as returned by get_object_pose object_name[1], rotating the observed OBB axes into the world frame; it is a partial-view estimate, not ground-truth orientation. No field is invented: a missing, non-finite or too-sparse capture is reported as InputUnavailable by the preparer and never replaced by a default.", "input_schema": {"additionalProperties": false, "properties": {"obb_center_world": {"additionalProperties": false, "properties": {"__ours_array__": {"const": true}, "dtype": {"const": "float64"}, "items": {"items": {"type": "number"}, "maxItems": 3, "minItems": 3, "type": "array"}, "shape": {"maxItems": 1, "minItems": 1, "prefixItems": [{"const": 3}], "type": "array"}}, "required": ["__ours_array__", "dtype", "shape", "items"], "type": "object"}, "obb_quaternion_wxyz": {"additionalProperties": false, "properties": {"__ours_array__": {"const": true}, "dtype": {"const": "float64"}, "items": {"items": {"type": "number"}, "maxItems": 4, "minItems": 4, "type": "array"}, "shape": {"maxItems": 1, "minItems": 1, "prefixItems": [{"const": 4}], "type": "array"}}, "required": ["__ours_array__", "dtype", "shape", "items"], "type": "object"}, "points_world": {"additionalProperties": false, "properties": {"__ours_array__": {"const": true}, "dtype": {"const": "float64"}, "items": {"items": {"items": {"type": "number"}, "maxItems": 3, "minItems": 3, "type": "array"}, "maxItems": 400, "minItems": 5, "type": "array"}, "shape": {"maxItems": 2, "minItems": 2, "prefixItems": [{"maximum": 400, "minimum": 5, "type": "integer"}, {"const": 3}], "type": "array"}}, "required": ["__ours_array__", "dtype", "shape", "items"], "type": "object"}}, "required": ["points_world", "obb_center_world", "obb_quaternion_wxyz"], "type": "object"}, "local_goals": [{"Q": "manipulation", "checker_id": "goal_1", "checkpoint": "subject_output_available", "goal_id": "goal_1", "goal_kind": "output_quality", "reference_ids": [], "subject_role": "output", "target_binding": "context.target_entity"}], "objective": "Decide which measured contact seats on a sparse drawer-knob front the Lift2 gripper should commit to, in which order, so a drawer-pull policy stops spending rounds on unsupported off-part seats.", "output_description": "seats_world: (K,3) float64 Lift2 TCP world positions in metres, gripper-centre reference point, K in 1..3, ordered best first. Row 0 is the seat the caller should commit to in the current round; rows 1..2 are retry seats for later rounds and are only meaningful when they name a different location. A seat is a contact position on the measured front, not a grasp orientation: the caller keeps the approach orientation it derives from the measured OBB. reason: nonempty text naming the measured support of the first seat and why remaining rows were or were not added. No rejection branch is declared: for a capture with no location holding four measured neighbours within 20 mm the case is outside the declared applicability and is excluded at preparation, so a scored case always admits at least one supported seat.", "output_handling": {"normal": "A4 reads seats_world[0] as the first-contact Lift2 TCP world goal for the seated approach, supplies its own approach orientation from the measured OBB, and keeps rows 1..2 as the ordered retry seats for subsequent rounds of the same pull; the reason string is logged. When only one row is returned the caller has no alternative seat in the current view and must re-observe instead of inventing a second location.", "rejection": null}, "output_schema": {"normal": {"additionalProperties": false, "properties": {"reason": {"minLength": 1, "type": "string"}, "seats_world": {"additionalProperties": false, "properties": {"__ours_array__": {"const": true}, "dtype": {"const": "float64"}, "items": {"items": {"items": {"type": "number"}, "maxItems": 3, "minItems": 3, "type": "array"}, "maxItems": 3, "minItems": 1, "type": "array"}, "shape": {"maxItems": 2, "minItems": 2, "prefixItems": [{"maximum": 3, "minimum": 1, "type": "integer"}, {"const": 3}], "type": "array"}}, "required": ["__ours_array__", "dtype", "shape", "items"], "type": "object"}}, "required": ["seats_world", "reason"], "type": "object"}, "rejection": null}, "primary_Q": "manipulation", "primary_goal_ids": ["goal_1"]}, "card_judgment": {"applicability": "Any decoded public get_object_pose capture of the drawer knob / knob front with at least one finite measured world point, including sparse 5-14 point captures and dense partial views. Prepared scored captures are guaranteed to hold at least one location with four neighbours within 20 mm; captures without such a location are outside the declared applicability and are excluded at preparation.", "call_site": "run(inputs) - one decoded public get_object_pose capture; no other entry point", "declared_parameters_used": {"kernel_bandwidth_m": [0.004, 0.02], "max_seats": 3, "retry_separation_floor_m": 0.0078125, "retry_separation_preferred_m": 0.015625, "seat_support_min_count": 4, "seat_support_radius_m": 0.02, "seat_surface_tolerance_m": 0.001953125}, "dependencies": [], "dependencies_note": "numpy plus the Python standard library only. No robot API call, no other submitted tool, no file, network or environment access, and no dependency_graph change.", "entrypoint": "tool.py: run(inputs)", "input_semantics": "points_world: (M,3) float64 measured segmented surface points in the world frame, metres, as returned by get_object_pose(object_name)[3]. obb_center_world: (3,) float64 world partial-view OBB centre, metres. obb_quaternion_wxyz: (4,) float64 WXYZ quaternion of that partial-view OBB. The OBB is a partial-view estimate used only as a deterministic tie-break; the density and patch decision uses measured points only. Non-finite points are dropped before the decision; a cloud with no finite point raises ValueError because no measured location exists.", "limitations": ["The evaluated quality is offline geometric usability on one public partial-view capture. It is not grasp retention, bilateral contact, IK feasibility, collision-free approach or an opened drawer.", "Row 0 maximises the exact measured neighbour count, so it is the support-ratio optimum by construction; it has no semantic knowledge of which measured patch is the knob rather than nearby front geometry.", "The Gaussian bandwidth is a robust summary of measured spacing. For a capture with a bimodal point spacing (a dense cluster plus a few far strays) it is dominated by the dense part, and the far strays then receive very low density even though they are measured points.", "Patch adjacency is the 20 mm support radius, so a sparse capture whose patches are farther apart than 20 mm yields several single-point patches; retry seats are then single measured points without four neighbours. Such a capture would not be a prepared scored case for row 0 but can still occur for retry rows.", "Retry seats are measured points with measured support; they are not IK-checked, collision-checked or gripper-width-checked.", "If all measured points are identical (zero pairwise distance) only one row is returned, because two identical rows would not name a different location.", "No formal quality feedback or score was available for this candidate; the native self_test exercises the fixed hard smoke cases and contract checks only and does not establish a quality score or READY."], "method": {"density_score": "Every measured point also receives a data-derived Gaussian kernel density: bandwidth = median nearest-neighbour spacing of the capture, clipped to [0.004, 0.02] m, with the kernel evaluated on the measured world distances. The bandwidth is measured from the capture, not fixed, so a sparse knob front and a dense panel are scored at their own scale.", "geometry_never_invented": "Every returned seat is a measured point, so top_seat_surface_distance_m is exactly zero by construction.", "patches": "Measured points connected through the same 20 mm radius form one measured patch (connected components of the support graph). Patches are ranked by their total measured density mass, then by member count, then by lowest index.", "retry_seats": "One best-supported member of each remaining measured patch, visited in patch-mass order, so a retry is a different measured patch rather than a neighbouring sample of the same spot. Within a patch the member with the largest exact support (then largest density, then tightest patch) wins.", "retry_separation": "A retry row is only accepted when it is at least 0.015625 m from every chosen seat, relaxed once to 0.0078125 m for a capture too small for that, and finally to the farthest distinct measured point. When no second distinct measured location exists, a single row is returned and the reason says so.", "seat_0": "Best-supported measured tier first (so the contract support ratio of row 0 is 1.0 by construction), refined inside that tier by the kernel density and then by patch tightness, distance to the partial-view OBB centre and the lowest index. The committed seat therefore sits in the densest part of the densest measured patch.", "support_measure": "Exact measured neighbour count for every measured point: the number of other measured points at a world-frame distance <= 0.02 m (the contract's top_seat_support_count radius)."}, "name": "candidate_02", "output_semantics": "seats_world: (K,3) float64 Lift2 TCP world positions in metres, gripper-centre reference point, K in 1..3, ordered best first. Row 0 is the seat to commit to in the current round; rows 1..2 are retry seats for later rounds and name different measured locations. A seat is a contact position on the measured front, not a grasp orientation. reason: nonempty text naming the measured support of row 0, the measured kernel bandwidth and why further rows were or were not added. No rejection branch is declared by the contract and none is produced.", "self_check": "Written before the native Host self_test; the fixed five smoke cases and the hard output-contract checks are the only local execution evidence and are not a quality score.", "title": "Kernel-density seat scoring with measured-patch retry selection"}, "use_plan": "Add one new manipulation decision capability (new name, numpy plus standard library only, no new dependency) consumed by the seated-approach stage of the drawer-pull program. Interface: run(inputs) with points_world (M,3) float64, obb_center_world (3,) and obb_quaternion_wxyz (4, in WXYZ as returned by get_object_pose) copied from the current public observation, returning seats_world (K,3, K in 1..3) ordered best first, plus a nonempty reason string. Necessary conditions for the first seat: within 1.953125 mm of a measured point (never a seat invented in free space) and at least four other measured points within 20 mm (a real patch, not an isolated stray return). The remaining rows are retry seats for later rounds. Ranking: support of the first seat relative to the best-supported measured location, and the minimum separation between returned seats, because a retry plan is only useful if it names a different location. Consumer change: seat() requests the ranked seats, commits to row 0, keeps rows 1-2 for the next rounds and performs no pull when only one unsupported row exists; the ladder tool, the pull controller, the round budget and every frozen consumer field mapping stay unchanged. Evaluation: prepared real cases are decoded public get_object_pose captures with 5-400 finite measured points, point spread at most 0.30 m and at least one location holding four neighbours within 20 mm; sparser captures have no admissible seat and are reported as InputUnavailable rather than filtered by difficulty. The critic measures both necessary conditions from the public cloud and ranks legal outputs by support ratio and retry separation, with independent fixtures for each gate, a legal better/worse pair, an expected rejection and missing evidence. Local READY establishes the declared offline seat decision only, not grasp retention, IK feasibility, collision-free approach or an opened drawer.", "dependencies": [], "code_file": "inputs/dependencies/tool_2eb91c3b7d8bcc60a31726da30b7e5045750bb3514c73fbffaa17193d168d609.py", "prepare_file": "inputs/dependencies/prepare_2eb91c3b7d8bcc60a31726da30b7e5045750bb3514c73fbffaa17193d168d609.py", "source": "inputs/details/candidates.json"}]

## coordinate_definitions

{"lift2_tcp": {"axes": {"+X": "approach", "+Y": "gripper opening/closing", "+Z": "binormal"}, "links": {"0": "left_gripper_center", "1": "right_gripper_center"}, "origin": "gripper_center", "pregrasp": {"orientation": "same as grasp", "position": "p_pregrasp = p_grasp - distance_m * R[:, 0]"}, "robot": "ARX Lift2", "rotation": "R maps TCP-local vectors to the reference frame declared by the interface.", "scope": "Lift2 physical TCP only; not raw grasp-model, camera or robot-base axes."}}

## tools

[{"alias": "trial_w04_p01", "version": "6e7b7cb564985750742f8c69f93c20b2db2fac8afffaeab5566ee64c5593ccac", "signature": "run(inputs)", "purpose": "candidate_01", "locked": false, "side_effect": null, "interface": {"Q": ["manipulation"], "input_description": "One decoded public get_object_pose context of the drawer knob front, supplied explicitly by the caller; nothing is collected from execution history. points_world: float64 (N,3) measured points (metres, world frame) of the segmented knob/front surface, possibly only a handful of points for a small knob. obb_center_world: float64 (3,) measured segmentation centre (metres, world). obb_quaternion_wxyz: float64 (4,) measured OBB orientation as WXYZ (scalar first), not normalized by the interface. obb_extent_m: float64 (3,) measured OBB side lengths (metres). target_entity: the public prompt string the capture was requested with (here 'drawer knob'), input_camera: the public camera name ('head_camera'), input_frame: the public integer frame index of the capture. All seven fields are required; a caller that cannot obtain them does not call the capability.", "local_goals": [{"Q": "manipulation", "checker_id": "goal_1", "checkpoint": "subject_output_available", "goal_id": "goal_1", "goal_kind": "output_quality", "reference_ids": [], "subject_role": "output", "target_binding": "context.target_entity"}], "objective": "Give the white-bedside-table drawer-opening program a usable Lift2 finger-seat ladder from one public get_object_pose capture of the measured drawer-knob front. The capability is a sparse-capture-capable contact ladder: an outward front normal plus 2-4 grasp seats on the measured knob surface, each seat carrying its own wrist roll about the approach axis, so the consumer's per-round seat attempts are distinct wrist problems instead of one repeated orientation. It must abstain (null normal, null probes, nonempty reason) rather than invent a front when the measured points cannot define one. Output quality is offline geometric usability on public captures; it is not grasp contact, IK feasibility, collision-free approach or an opened drawer.", "output_description": "Normal branch (at least two seats): outward_normal_world is a float64 (3,) unit vector in the world frame pointing away from the drawer front toward the robot, probes is a list of 2-4 seats in preferred order, and reason is a short text. Each probe has position_world, a float64 (3,) world-frame gripper-centre position on the measured knob front (metres), and quaternion_xyzw, a float64 (4,) world-frame Lift2 TCP orientation as XYZW (scalar last; note the input OBB quaternion is WXYZ). TCP convention: +X is the approach axis (here -outward_normal_world, into the front), +Y is the gripper opening/closing axis, +Z the binormal; each probe may choose its own roll about +X. Rejection branch: outward_normal_world and probes are both null and reason is a nonempty explanation; it means the measured evidence cannot define a front (fewer than three finite points, a point/line-collapsed cloud, or a normal the measured points do not support). Rejection is never a success and never a substitute for a seat.", "output_handling": {"normal": "The A4 consumer reads outward_normal_world as the declared outward sign (it may re-sign it toward its own base), takes probes in order, converts quaternion_xyzw to the public solve_ik WXYZ argument, screen each seat with solve_ik / move_hand and advance to the next probe when the wrist is refused, honouring its own skip rule (within 0.020 m AND 12 deg counts as already tried). A ladder that fails its necessary gates is not usable.", "rejection": "Null normal and null probes mean abstention: the caller keeps its own geometric ladder and must not count the abstention as a seat, a grasp or a success. Abstention is a legal output only when the measured evidence cannot define a front; it is never READY."}, "primary_Q": "manipulation", "primary_goal_ids": ["goal_1"]}, "dependencies": [], "contract_query": {"tools": ["trial_w04_p01"]}}, {"alias": "trial_w03_p01", "version": "80fb1a1488e3e5b7d768e6c124d3a6913cc656adfc63fa52a0c9ebf27b942b24", "signature": "run(inputs)", "purpose": "robust IRLS plane + farthest-point roll ladder", "locked": false, "side_effect": null, "interface": {"Q": ["manipulation"], "input_description": "One decoded public get_object_pose context of the drawer front, exactly the fields the recorded capture carries. points_world is the segmented world-frame point cloud of the visible drawer-front surface in metres, float64 (N,3) with N >= 1 and at least 60 finite points in every prepared case; obb_center_world is the world OBB centre of that partial visible surface in metres (3,); obb_quaternion_wxyz is that OBB orientation in WXYZ order (4,); obb_extent_m is the partial OBB extent in metres (3,); target_entity and input_camera are the exact nonempty public capture metadata strings; input_frame is the integer capture frame index. The OBB is a partial-view estimate, not the physical drawer-front centre or ground-truth orientation, and no object truth is supplied. A missing, non-finite or too small capture is reported by the preparer as unavailable and is never replaced by invented geometry.", "local_goals": [{"Q": "manipulation", "checker_id": "goal_1", "checkpoint": "subject_output_available", "goal_id": "goal_1", "goal_kind": "output_quality", "reference_ids": [], "subject_role": "output", "target_binding": "context.target_entity"}], "objective": "From one recorded public get_object_pose capture of the white bedside table's drawer front, return an ordered, plane-locked ladder of 2-4 measured contact probes of the segmented front band whose Lift2 wrist rolls about the approach axis differ, so that a consumer with a three-attempt IK budget can try distinguishable wrist problems instead of three copies of one orientation; abstain with a null normal and null probes when the capture cannot support such a ladder.", "output_description": "outward_normal_world is a unit 3-vector in world coordinates (metres, dimensionless direction) that points away from the drawer front toward the robot, or null when the tool abstains. probes is an ordered list of 2-4 contact proposals, best first, or null when the tool abstains; each probe has position_world, the world-frame Lift2 gripper-centre (TCP) contact point in metres (3,), and quaternion_xyzw, the XYZW unit quaternion of the Lift2 TCP rotation that maps TCP-local vectors into the same world frame, where TCP +X is the approach axis, +Y the gripper opening/closing axis and +Z the binormal. reason is free text naming the measured basis for the ladder or the reason for abstaining. Null probes with a null normal is an explicit abstention, never a pass; positions are measured surface contact proposals, not grasp or IK guarantees.", "output_handling": {"normal": "A4 consumes the normal branch only: read outward_normal_world as the declared outward sign (the consumer may reconcile the sign toward its own base), take probes in order, convert quaternion_xyzw to the public solve_ik WXYZ argument, screen each probe with solve_ik/move_hand and advance to the next entry on rejection; null probes or a null normal means abstention, so the caller keeps its own geometric ladder and never counts abstention as success.", "rejection": null}, "primary_Q": "manipulation", "primary_goal_ids": ["goal_1"]}, "dependencies": [], "contract_query": {"tools": ["trial_w03_p01"]}}, {"alias": "trial_w01_p01", "version": "d6b64bc65af4b82dc2d6ff247dff67602dab5a0915b5e09384a3c22de0ef4e4e", "signature": "run(inputs)", "purpose": "candidate_02", "locked": false, "side_effect": null, "interface": {"Q": ["manipulation"], "input_description": "One decoded get_object_pose public context: surface_points_world is the segmented visible world-frame point cloud (N,3) in metres (N>=3, no assumptions about ordering or density); observed_obb_center_world (3,), observed_obb_quaternion_wxyz (WXYZ, 4,) and observed_obb_extent_m (3,) are the partial-view OBB fields of the same capture; observed_target_entity is the public target-entity label of that capture. All quantities are world frame, metres, from public depth only; the OBB is a partial-view estimate, not object truth. Missing/nonfinite/absent fields mean the observation is unusable and the case is not prepared.", "local_goals": [{"Q": "manipulation", "checker_id": "probe_ladder_output", "checkpoint": "subject_output_available", "goal_id": "probe_ladder_output", "goal_kind": "output_quality", "kind": "output_quality", "name": "probe_ladder_output", "reference_ids": [], "subject_role": "output", "target_binding": "context.target_entity"}], "objective": "From exactly one recorded public get_object_pose observation of a segmented world-frame surface (point cloud plus visible OBB center/quaternion/extent), decide the outward surface normal and a short ladder of 2-4 distinct gripper-center contact probes (world position and TCP XYZW orientation, Lift2 +X = approach, +Y = finger axis) that stay on the declared surface plane and are separated far enough that a rejected IK probe is retried in a genuinely different arm configuration instead of being repeated at the same coordinates.", "output_description": "outward_normal_world is the unit normal (world, metres-normalized) of the surface the probes contact, oriented away from the surface toward the approaching gripper, or null when no estimate is available; probes is an ordered ladder of 0-4 objects {position_world (3,), quaternion_xyzw (4,)} in metres and the Lift2 TCP XYZW convention, best probe first, or null when no ladder is proposed; reason is an optional short public explanation. A probe position is a measured contact point, not a grasp prediction; a null or empty ladder is an explicit abstention, never a success.", "output_handling": {"normal": "The consumer takes probes[0] as the first contact probe: it checks the returned quaternion is a finite rotation and calls solve_ik/move_hand with it; if IK fails it advances to the next ladder entry instead of re-issuing the same pose. An empty or null ladder, or a null normal, means no usable contact estimate, so the consumer must re-observe or fall back to image-prompt segmentation rather than treating it as success.", "rejection": null}, "primary_Q": "manipulation", "primary_goal_ids": ["probe_ladder_output"]}, "dependencies": [], "contract_query": {"tools": ["trial_w01_p01"]}}, {"alias": "trial_w02_p01", "version": "db8eb5de9c50a8228bc029d71ff038de470a435b922f4e8ea7b66e6ecc5adc2b", "signature": "run(inputs)", "purpose": "candidate_01", "locked": false, "side_effect": null, "interface": {"Q": ["manipulation"], "input_description": "One decoded public get_object_pose context. points_world: (N,3) float world-frame metres segmented surface cloud of the observed drawer front (N>=3). obb_center_world: (3,) world metres partial-view OBB centre. obb_quaternion_wxyz: (4,) WXYZ unit quaternion of that partial-view OBB (this order, not XYZW). obb_extent_m: (3,) OBB extents in metres. target_entity, input_camera and input_frame: the public capture metadata naming the segmented entity, camera and frame, so the ladder is tied to this view only. There are no defaults for any field; absent, non-finite or fewer-than-3 points, or a cloud without at least 60 visible points on a front panel whose largest OBB extent is at least 0.10 m, is unusable evidence and the preparer reports InputUnavailable rather than fabricating geometry.", "local_goals": [{"Q": "manipulation", "checker_id": "ladder_output_quality", "checkpoint": "subject_output_available", "goal_id": "ladder_output_quality", "goal_kind": "output_quality", "kind": "output_quality", "name": "ladder_output_quality", "reference_ids": [], "subject_role": "output", "target_binding": "context.target_entity"}], "objective": "From one segmented drawer-front point cloud returned by the public get_object_pose tool, return an ordered ladder of 2-4 Lift2 TCP contact poses on that front band, plus the declared world-frame outward normal, so the policy can pull the drawer open and can advance to a genuinely different contact after an IK rejection. The evaluated capability is geometric contact-ladder quality, not grasp or task success.", "output_description": "outward_normal_world: (3,) world-frame unit vector pointing from the observed front band towards the declared outward (free, robot-facing) side, or null only when the candidate abstains. probes: best-first list of 0-4 entries {position_world (3,) Lift2 TCP gripper-centre world metres where the closed fingers should contact the front band, quaternion_xyzw (4,) Lift2 TCP orientation with +X the approach direction into the panel, +Y the finger opening axis and +Z the binormal}, or null when the candidate abstains. reason: short text; required in substance when probes is empty or null, where the only legal meaning is 'no usable ladder from this evidence', never success.", "output_handling": {"normal": "A4 reads probes[0], verifies a finite unit quaternion before use, calls solve_ik/move_hand at that pose, and on IK rejection advances to probes[1] instead of re-issuing the rejected pose; positions and the normal are consumed in world metres with the Lift2 TCP axes above. An empty or null ladder ends this pull attempt without any claimed success, and reason is logged as evidence, not as success.", "rejection": null}, "primary_Q": "manipulation", "primary_goal_ids": ["ladder_output_quality"]}, "dependencies": [], "contract_query": {"tools": ["trial_w02_p01"]}}, {"alias": "check_object_in_hand", "version": "lift2.check_object_in_hand@1", "signature": "(arm: 'int' = 0) -> 'bool'", "purpose": "Return whether the selected gripper is commanded closed and has runtime retention bookkeeping or currently detected contact with a task object on at least one finger. The formal grasp_object path creates no retention attachment. True does not verify semantic identity, bilateral contact, stable holding or successful lifting; False means the reported condition is absent, not proof of an empty hand.", "locked": true, "side_effect": "read", "interface": {"returns": "bool: requires a closed gripper command and either runtime retention bookkeeping or currently detected contact between at least one finger and a task object. The formal grasp_object path creates no retention attachment. True does not verify stable holding, bilateral contact, semantic identity or object elevation; False is absence of the reported condition, not proof of an empty hand."}, "dependencies": ["contact_state"], "contract_query": {"tools": ["check_object_in_hand"]}}, {"alias": "close_gripper", "version": "lift2.close_gripper@1", "signature": "(arm: 'int' = 0) -> 'bool'", "purpose": "Command the selected gripper closed. Return True when current contact with a task object is detected or both fingers reach the empty closed position. This does not prove bilateral contact, stable holding or target identity. False means neither condition was observed; the close command remains active. Verify grasp retention during subsequent motion using public feedback.", "locked": true, "side_effect": "robot_motion", "interface": {"arm_default": 0, "maximum_steps": 32, "returns": "bool; true when current contact with a task object is detected or both fingers reach the empty closed position; does not prove bilateral contact, stable holding or target identity. False means neither condition was observed; the close command remains active"}, "dependencies": ["gripper"], "contract_query": {"tools": ["close_gripper"]}}, {"alias": "find_object_base_rotate", "version": "lift2.find_object_base_rotate@1", "signature": "(object_name: 'str') -> 'bool'", "purpose": "Search up to five base headings for a SAM3 text-prompt detection with score >0.1, stopping at the first reported detection. May reuse a positive or negative cached result within 0.03 m/5 degrees of the cached base pose without scanning. True is a model detection, not verified identity; False does not prove the object is absent.", "locked": true, "side_effect": "robot_motion", "interface": {"cache": "reuse positive or negative result while base translation is within 0.03 m and yaw within 5 degrees", "heading_offsets_degrees": [0, 72, 144, -144, -72], "returns": "bool for a SAM3 detection above the threshold, possibly cached; not verified semantic identity. False does not prove absence outside the scanned views or after scene changes.", "rotation_angular_speed_radians_per_second": 1.2, "sam_score_threshold": "strictly greater than 0.1", "scan_count": 5, "tracking_max_steps": "angular path length plus 12 settling steps, minimum 20"}, "dependencies": ["base_motion", "camera", "perception"], "contract_query": {"tools": ["find_object_base_rotate"]}}, {"alias": "get_current_eef_pose", "version": "lift2.get_current_eef_pose@1", "signature": "(arm: 'int' = 0) -> 'tuple[np.ndarray, np.ndarray]'", "purpose": "Return selected TCP world XYZ and XYZW quaternion.", "locked": true, "side_effect": "read", "interface": {"coordinate_ref": "lift2_tcp", "frame": "world", "quaternion": "xyzw", "reference_point": "gripper_center", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["tcp_state"], "contract_query": {"tools": ["get_current_eef_pose"]}}, {"alias": "get_current_joint_positions", "version": "lift2.get_current_joint_positions@1", "signature": "() -> 'np.ndarray'", "purpose": "Return the complete fixed-order 20D Lift2 joint state.", "locked": true, "side_effect": "read", "interface": {"index_ranges": "Zero-based Python slices: wheels [0:3], lift index 3, left arm (arm=0) [4:10], right arm (arm=1) [10:16], left fingers [16:18], right fingers [18:20]. Each arm occupies one contiguous six-joint block.", "joint_order": ["joint1", "joint2", "joint3", "joint4", "left_joint11", "left_joint12", "left_joint13", "left_joint14", "left_joint15", "left_joint16", "right_joint21", "right_joint22", "right_joint23", "right_joint24", "right_joint25", "right_joint26", "left_joint17", "left_joint18", "right_joint27", "right_joint28"], "returns": "complete 20D Lift2 articulation state in the joint_order below; solve_ik returns targets in this same order", "units": "joint4 (index 3) is a prismatic displacement in metres; all other entries are joint angles in radians. The first three entries are wheel-joint angles; use get_robot_position for the world base pose."}, "dependencies": ["joint_state"], "contract_query": {"tools": ["get_current_joint_positions"]}}, {"alias": "get_env_observation", "version": "lift2.get_env_observation@1", "signature": "() -> 'tuple[np.ndarray, np.ndarray]'", "purpose": "Return native 160x120 ego RGB and metric depth images in metres.", "locked": true, "side_effect": "read", "interface": {"returns": "ego uint8 RGB (120,160,3) and float32 metric depth (120,160); positive infinity is clipped to maximum finite depth"}, "dependencies": ["camera"], "contract_query": {"tools": ["get_env_observation"]}}, {"alias": "get_navigation_pose", "version": "lift2.get_navigation_pose@1", "signature": "(P_table: 'np.ndarray', P_object: 'np.ndarray') -> 'tuple[float, float, float]'", "purpose": "Inputs P_table and P_object must be segmented world-frame point clouds shaped (N, 3), obtained from get_object_pose(...)[3]; never pass the OBB center at [0]. Returns world-frame (x, y, yaw). It combines those point clouds and the Lift2 body model with the runtime occupancy-grid route planner: median object center and a 0.02 m docking search. It first tries the nearest convex-hull edge; for concave/partial supports it falls back to a bounded target-radial search over robot-facing, side, opposite, and diagonal approaches. Every returned pose is checked by navigate_to_pose's planar occupancy-grid planner within the 0.80 m search bounds. Arms and grippers are excluded; current free manipulation props are excluded from both environment occupancy and robot footprint, regardless of grasp state. Furniture, appliances, walls and articulated doors/drawers remain obstacles. Raises ValueError when neither search finds a footprint-free reachable pose within its 0.80 m search bounds. A returned pose does not verify arm reachability, manipulation success or full 3D clearance.", "locked": true, "side_effect": "read", "interface": {"behavior": "Use supplied public P_table/P_object clouds and chassis/torso footprint to propose docks on a0.02m support grid within0.80m. Full-map validation and paired execution use the same robot-only body scope. Free props are never added as obstacles or payload footprint. No arm reachability or full3D clearance guarantee.", "failure": "ValueError when neither the support-edge search nor the target-radial search finds a footprint-free reachable pose within its 0.80 m search bounds", "input_geometry": "Both arguments are segmented world-frame point clouds, each shaped (N,3), in metres.", "returns": "world x, y, yaw tuple"}, "dependencies": [], "contract_query": {"tools": ["get_navigation_pose"]}}, {"alias": "get_object_pose", "version": "lift2.get_object_pose@1", "signature": "(object_name: 'str', return_bbox_extent: 'bool' = False, min_score: 'float | None' = None, mask: 'np.ndarray | None' = None) -> 'tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray, Any] | tuple[None, None, None, None, None]'", "purpose": "Estimate visible segmented geometry from the current RGB-D view using SAM3 or the supplied mask. Returns (position, quaternion_wxyz, extent, points, obb): position is the world OBB center (3,), quaternion is WXYZ (4,), extent is (3,) only when return_bbox_extent=True, and points is the segmented world point cloud (N, 3). This partial-view OBB is not the physical object origin, center of mass or ground-truth orientation. A low-score detection returns five None values; no detections raises ValueError. Service/geometry errors propagate. For surfaces whose region you have checked in public images, min_score may be set within [0.05, 0.50]. To lift your own selected segmentation, call get_object_pose('label', mask=selected_mask). The binary mask must match the current RGB-D view; do not move between observing, segmenting and projecting. This uses public depth only, with no object truth query. Omit min_score when supplying mask.", "locked": true, "side_effect": "read", "interface": {"failure": "ValueError when there are no SAM3 detections, min_score is outside [0.05, 0.50], mask is not binary/current-sized, or mask and min_score are both supplied; RuntimeError for insufficient valid depth/inlier 3D points. Other service/geometry errors propagate. Only a below-threshold text detection returns five None values.", "frame": "world", "geometry_scope": "OBB and points describe the observed segmented surface after depth filtering, not physical object origin, center of mass, full extent or ground-truth orientation. A mask or model score does not verify semantic identity; the caller must ensure same-frame RGB/depth/mask alignment.", "low_score": "five None values", "mask": "Optional current-head-RGB-D boolean/binary mask, same image dimensions, projected with the normal depth/intrinsics/camera pose path. No text resegmentation or object truth. Caller must preserve frame alignment; omit min_score with mask.", "quaternion": "wxyz", "reference_point": "observed segmented surface OBB center", "return_geometry": "World position (3,), WXYZ quaternion (4,), optional extent (3,), world points (N,3), OBB. Lengths in metres.", "returns": "position, quaternion, optional OBB extent, filtered points, OBB", "units": "metres"}, "dependencies": ["camera", "perception"], "contract_query": {"tools": ["get_object_pose"]}}, {"alias": "get_robot_position", "version": "lift2.get_robot_position@1", "signature": "() -> 'tuple[np.ndarray, np.ndarray, np.ndarray]'", "purpose": "Return base world XYZ, its XYZW quaternion, and yaw in radians. The quaternion maps base-local vectors into world coordinates. Yaw is the base +X heading about world +Z; for a level base, base +X points along (cos(yaw), sin(yaw), 0) in world coordinates.", "locked": true, "side_effect": "read", "interface": {"frame": "world", "quaternion": "xyzw", "reference_point": "robot base; quaternion maps base-local vectors to world", "returns": "world position, base-local-to-world quaternion, yaw in radians; yaw is the base +X heading measured from world +X about world +Z; for a level base, base +X points along (cos(yaw), sin(yaw), 0) in world coordinates", "units": "metres and radians"}, "dependencies": ["base_state"], "contract_query": {"tools": ["get_robot_position"]}}, {"alias": "get_robot_relative_eef_pose", "version": "lift2.get_robot_relative_eef_pose@1", "signature": "(arm: 'int' = 0) -> 'tuple[np.ndarray, np.ndarray]'", "purpose": "Return selected base-relative TCP XYZ and XYZW quaternion.", "locked": true, "side_effect": "read", "interface": {"coordinate_ref": "lift2_tcp", "frame": "robot base", "quaternion": "xyzw", "reference_point": "gripper_center", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["tcp_state"], "contract_query": {"tools": ["get_robot_relative_eef_pose"]}}, {"alias": "get_room_context", "version": "lift2.get_room_context@1", "signature": "() -> 'dict'", "purpose": "Return the current semantic room (kitchen, living_room, dining_room, or bedroom), all named fixed destinations, and a saved floorplan image made from navigate_to_pose's 2 cm occupancy grid with the robot marked. The grid approximates scene geometry; it is not a live full-3D collision guarantee. This tool only observes. Read current_room, which can be None.", "locked": true, "side_effect": "read", "interface": {"behavior": "Observation only; uses the shared cached static navigation grid, refreshing configured movable-obstacle layers on map requests at new simulation steps. The image is a discretized occupancy representation, not exact physical geometry or a live full-3D scene guarantee.", "map_image_geometry": "The PNG is the occupancy grid flipped vertically and enlarged by an integer nearest-neighbor scale, with colored markers and a legend drawn over cells. With [W,H] = map_size_xy, scale = PNG_width/W = PNG_height/H. For zero-based PNG pixel (u,v), col = floor(u/scale), row = H-1-floor(v/scale). Its cell center in world metres is map_origin_world_xy + map_resolution_m * [col+0.5,row+0.5]. The resolution is metres per GRID CELL, not per enlarged PNG pixel. Use metadata from the same get_room_context result; the colored marker centroids are not calibration points, and annotations can cover occupancy pixels. The published implementation of rendering and grid/world conversion is inputs/public-source/robolab/core/navigation/agent_tool/occupancy_grid.py (OccupancyGrid.render_debug, world_to_grid, grid_to_world).", "result_fields": {"base_pose_world_xyyaw": "[x_m, y_m, yaw_rad]", "current_room": "room name or null", "destinations_world_xyyaw": "nested mapping {room_name: {point_name: [x_m, y_m, yaw_rad]}}. Outer keys are rooms, not individual destinations. Iterate each room's inner mapping for transfer/observation points; use room_name + '.' + point_name with get_room_navigation_route, or pass the inner pose directly to navigate_to_pose. Read actual names and coordinates from this result; do not assume every room has the same points.", "map_cache_hit": "bool", "map_image": "readable PNG file path", "map_origin_world_xy": "[x_m, y_m]", "map_resolution_m": "metres per cell", "map_size_xy": "[width_cells, height_cells]", "rooms": "available room names", "success": "bool"}, "returns": "current room (or null), 2 cm occupancy-map image with robot marker, base pose, and all fixed transfer/observation destinations", "rooms": ["kitchen", "living_room", "dining_room", "bedroom"], "scope": "Observation only: cached furniture/appliance/wall grid with live articulated-fixture overlay. Registered free manipulation props are excluded, held or released. No full3D clearance guarantee."}, "dependencies": ["base_state"], "contract_query": {"tools": ["get_room_context"]}}, {"alias": "get_room_navigation_route", "version": "lift2.get_room_navigation_route@1", "signature": "(destination: 'str') -> 'dict'", "purpose": "Plan a planar footprint/grid-checked route from the current base pose to a named fixed destination such as 'kitchen.transfer' or 'living_room.observation_1'. Returns the world-frame goal, route waypoints, distance, and route map but performs no motion. Pass a successful returned mapping directly to navigate_to_pose to execute it. Planning and execution use the chassis/torso, excluding arm/gripper projections and free manipulation props. Read success explicitly. The route does not prove completed navigation, future contact retention or full 3D clearance.", "locked": true, "side_effect": "read", "interface": {"behavior": "Plan a chassis/torso route over the shared2cm furniture/appliance/wall occupancy and8-bin room yaw lattice with continuous sweep validation. Jointed doors/drawers remain obstacles; free manipulation props are absent from occupancy and footprint. No motion. Matching state permits prepared-route reuse.", "destination": "room.point from get_room_context()['destinations_world_xyyaw']; a bare room name selects its transfer point, not all of that room's observation points", "failure_semantics": "FIXED_ROOM_DESTINATION_IN_COLLISION and NO_COLLISION_FREE_ROOM_ROUTE describe checks in the navigation model. A model route does not prove physical connectivity, full-3D collision freedom or completed navigation. Inspect success before consuming route fields.", "parameters": ["destination"], "result_fields": {"destination": "room.point", "destination_room": "room name", "failure_code": "FIXED_ROOM_DESTINATION_IN_COLLISION or NO_COLLISION_FREE_ROOM_ROUTE on failure", "goal_pose_world_xyyaw": "[x_m, y_m, yaw_rad]", "path_length_m": "float, on success", "route_id": "string, on success", "route_image": "readable PNG path, on success", "source_room": "room name or null", "success": "bool", "waypoints_world_xyyaw": "list of world [x_m,y_m,yaw_rad], on success"}, "returns": "route id, source/destination rooms, fixed world-frame goal, SE(2) waypoints, path length, and route-map image"}, "dependencies": ["base_state"], "contract_query": {"tools": ["get_room_navigation_route"]}}, {"alias": "get_sam3_mask", "version": "lift2.get_sam3_mask@1", "signature": "(object_name: 'str') -> 'np.integer'", "purpose": "Return the pixel count of the highest-score SAM3 mask.", "locked": true, "side_effect": "read", "interface": {"failure": "ValueError when no detection exists", "returns": "highest-score mask pixel count"}, "dependencies": ["camera", "perception"], "contract_query": {"tools": ["get_sam3_mask"]}}, {"alias": "goto_home_joint_position", "version": "lift2.goto_home_joint_position@1", "signature": "(arm: 'int' = 0, max_steps: 'int' = 300, settle_steps: 'int' = 10) -> 'bool'", "purpose": "Return the selected Lift2 arm to its configured initial joint pose. Base joints, shared lift, the other arm, and grippers are preserved.", "locked": true, "side_effect": "robot_motion", "interface": {"behavior": "restore the selected arm while preserving base, shared lift, other arm, and grippers", "returns": "bool indicating selected-arm joint-target completion within tolerance, not continued object holding or task completion"}, "dependencies": ["joint_execution"], "contract_query": {"tools": ["goto_home_joint_position"]}}, {"alias": "grasp_object", "version": "lift2.grasp_object@1", "signature": "(pregrasp_pose: 'tuple[np.ndarray, np.ndarray]', grasp_pose: 'tuple[np.ndarray, np.ndarray]', object_name: 'str', arm: 'int' = 0) -> 'dict[str, Any]'", "purpose": "Execute one explicitly selected pregrasp/grasp pose pair with the selected arm: open the gripper, use CuRobo with joint4 enabled to move to pregrasp, use fixed-lift IK for the short grasp approach, close the gripper, then automatically lift 10 cm along robot-base +Z using joint4 first so the closed arm configuration stays fixed; any distance beyond joint4 travel uses a CuRobo c-space arm plan. Return a result dictionary containing success, phase flags, object_name, failure_phase, and failure_code. success is True when pregrasp, grasp and lift motion criteria are met and the post-lift sample reports finger contact with a task object. This does not verify bilateral contact, the same object before/after lifting, object elevation, semantic identity or continued holding. object_retained aliases that contact sample; gripper_closed reports the close command, not measured finger closure. No synthetic attachment is created. The input object_name is a descriptive label; the returned name can instead be a contacted object's runtime identifier. Inspect phase flags, failure_phase/failure_code and subsequent public observations when deciding how to continue or recover.", "locked": true, "side_effect": "robot_motion", "interface": {"coordinate_ref": "lift2_tcp", "field_scope": {"contact_at_grasp/contact_after_lift": "contact reported at those respective samples, not continuous observations", "gripper_closed": "close command state, not measured finger aperture", "object_retained": "alias of contact_after_lift, not independently measured sustained retention", "retention_established": "false on the formal path; no synthetic attachment is created"}, "frame": "world", "object_name": "Input is a descriptive caller label, not a required private simulator ID. Returned value is the post-lift contacted-object identifier when available, then the close-phase identifier, then the input label; it is not a verified semantic identity.", "quaternion": "xyzw", "reference_point": "gripper_center", "returns": "Structured mapping for ordinary validation, IK, motion, gripper and contact-check failures, containing success, phase flags, sampled contact state, failure_phase, failure_code, error and exception_type. Cancellation, watchdog termination or process failure can interrupt the call instead of returning this mapping.", "stable_fields": ["success", "object_name", "arm", "pregrasp_reached", "grasp_reached", "gripper_closed", "contact_at_grasp", "contact_after_lift", "contact_mode_at_grasp", "contact_mode_after_lift", "object_retained", "postgrasp_lift_reached", "failure_phase", "failure_code", "error", "exception_type"], "success": "Boolean conjunction of pregrasp_reached, grasp_reached, postgrasp_lift_reached and contact_after_lift. Contact is a post-lift sample before final settling, not a continuous retention test. It does not require contact_at_grasp, bilateral contact, same-object identity across phases, measured object elevation or stable holding. The full-close target remains active until opened; the formal path creates no synthetic attachment.", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["lift2_ik", "joint_execution", "curobo_arm_planner", "trajectory_execution", "gripper"], "contract_query": {"tools": ["grasp_object"]}}, {"alias": "lift_arm", "version": "lift2.lift_arm@1", "signature": "(arm: 'int' = 0) -> 'bool'", "purpose": "Attempt a 10 cm TCP lift along robot-base +Z, preserving orientation: use joint4 travel first, then fixed-lift CuRobo arm c-space planning for any remainder. True reports robot-motion completion, not object elevation or stable holding; external scene obstacles are not checked by the arm planner.", "locked": true, "side_effect": "robot_motion", "interface": {"action": "attempt to move the selected TCP 0.10 m along robot-base +Z using joint4 first to preserve the closed arm configuration, then fixed-lift CuRobo c-space only for any remaining distance", "coordinate_ref": "lift2_tcp", "frame": "robot base (translation direction)", "reference_point": "gripper_center", "returns": "bool indicating robot-motion completion, not object elevation or stable holding; the arm planner does not check external scene obstacles", "units": "metres"}, "dependencies": ["base_state", "curobo_arm_planner", "tcp_state", "trajectory_execution"], "contract_query": {"tools": ["lift_arm"]}}, {"alias": "measure_surface_clearance", "version": "lift2.measure_surface_clearance@1", "signature": "(P_surface: 'np.ndarray', surface_kind: 'str' = 'tabletop_edge') -> 'dict'", "purpose": "Observation-only fine-docking primitive. Given a segmented world-frame surface point cloud P_surface shaped (N,3), report the signed clearance from its nearest XY boundary to the Lift2 chassis/torso collision footprint; arms and grippers are excluded. surface_kind is 'tabletop_edge' or 'vertical_front'. The tool does not move any joint and does not call a vision model. This estimate depends on the supplied partial surface and body model; it does not verify full-scene clearance or a safe next movement.", "locked": true, "side_effect": "read", "interface": {"behavior": "fit the nearest XY convex-hull boundary from the caller-supplied segmented world-frame point cloud and subtract the directional Lift2 chassis/torso collision extent; arms and grippers are excluded; perform no motion and invoke no perception service", "parameters": ["P_surface", "surface_kind"], "returns": "structured chassis/torso-to-surface clearance measurement in world coordinates", "scope": "Estimate from the supplied partial point cloud and chassis/torso footprint. Excludes arms, grippers, carried objects and unobserved scene surfaces; it does not certify a safe next motion.", "surface_kind_default": "tabletop_edge"}, "dependencies": ["base_state"], "contract_query": {"tools": ["measure_surface_clearance"]}}, {"alias": "move_hand", "version": "lift2.move_hand@1", "signature": "(target_pose: 'tuple[np.ndarray, np.ndarray]', arm: 'int' = 0, allow_lift: 'bool' = True) -> 'bool'", "purpose": "Collision-aware motion to a world XYZ/XYZW TCP target. By default CuRobo may coordinate joint4 with the selected arm while the base and other arm remain fixed; set allow_lift=False to lock joint4. Collision checks cover robot self-collision and joint limits only; external scene obstacles are ignored. True reports motion completion, not object retention or task success.", "locked": true, "side_effect": "robot_motion", "interface": {"allow_lift_default": true, "behavior": "CuRobo motion toward the requested Cartesian target over the selected arm and optionally joint4, followed by settling; non-commanded arm and mobile base remain fixed. Planning checks robot self-collision and joint limits only; external obstacles are ignored. True reports robot-motion completion, not object retention or task success.", "coordinate_ref": "lift2_tcp", "frame": "world", "quaternion": "xyzw", "reference_point": "gripper_center", "returns": "bool", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["curobo_arm_planner", "trajectory_execution"], "contract_query": {"tools": ["move_hand"]}}, {"alias": "move_lift", "version": "lift2.move_lift@1", "signature": "(target_position: 'float', max_steps: 'int' = 240) -> 'bool'", "purpose": "Move the shared dual-arm platform to an absolute joint4 position within [0.0, 0.46] meters. target_position is not a world Z coordinate or TCP/end-effector height. max_steps is a simulation control-step budget, not seconds. Returns True only when measured joint4 reaches the target within tolerance; otherwise False. Invalid or out-of-range values raise ValueError.", "locked": true, "side_effect": "robot_motion", "interface": {"behavior": "control the real shared joint4 platform within configured limits", "returns": "bool"}, "dependencies": ["lift_platform"], "contract_query": {"tools": ["move_lift"]}}, {"alias": "move_to_joint_positions", "version": "lift2.move_to_joint_positions@1", "signature": "(target_joint_positions: 'np.ndarray', max_steps: 'int' = 20, settle_steps: 'int' = 10) -> 'bool'", "purpose": "Directly execute the lift and arm entries of a complete 20D Lift2 joint target. Wheel changes are rejected and finger entries ignored. True reports joint-target completion within tolerance, not a collision-free path or continued object holding.", "locked": true, "side_effect": "robot_motion", "interface": {"constraints": "wheel-joint changes are rejected; gripper entries are ignored and the active open/close command is preserved; joint4 and both arms can be executed together from a complete solve_ik target", "joint_order": "Complete 20D target in the same order as get_current_joint_positions and solve_ik. Lift is index 3, left arm is [4:10], and right arm is [10:16]; both arm blocks are contiguous.", "max_steps_default": 20, "returns": "bool indicating joint-target completion within tolerance; no external-obstacle path planning or retained-object verification", "settle_steps_default": 10}, "dependencies": ["joint_execution"], "contract_query": {"tools": ["move_to_joint_positions"]}}, {"alias": "navigate_relative", "version": "lift2.navigate_relative@1", "signature": "(forward_m: 'float' = 0.0, lateral_m: 'float' = 0.0, delta_yaw: 'float' = 0.0, *, final_xy_tolerance: 'float' = 0.01, final_yaw_tolerance: 'float' = 0.05235987755982989) -> 'dict'", "purpose": "Attempt one bounded base adjustment in the robot's current local frame: +forward_m is forward, +lateral_m is left, and +delta_yaw turns left. Translation is limited to 1 m and yaw to 45 degrees per call. It uses the same full-scene 2 cm occupancy map and Lift2 footprint as navigate_to_pose, tries no fallback candidates, and reports success only within 0.01 m and 3 degrees by default. Optional final_xy_tolerance (0.002..0.01 m) and final_yaw_tolerance (0.25..3 degrees, in radians) can tighten the goal. Intermediate path is not guaranteed to be a hinge arc. Read the result's success field.", "locked": true, "side_effect": "robot_motion", "interface": {"behavior": "convert one robot-local delta to a world-frame goal, use the same full-scene 0.02 m occupancy map and current Lift2 footprint as navigate_to_pose, try exactly one goal with no fallback candidates, and report success only within 0.01 m and 3 degrees; optional keyword-only tolerances can only tighten endpoint acceptance within the documented bounds, and are passed unchanged to the same collision-checked runtime follower; no intermediate hinge-arc guarantee The shared furniture/appliance/wall map still excludes free manipulation props in every grasp state.", "bounds": {"absolute_delta_yaw_degrees": 45.0, "final_xy_tolerance_m": [0.002, 0.01], "final_yaw_tolerance_radians": [0.004363323129985824, 0.05235987755982989], "translation_m": 1.0}, "defaults": [0.0, 0.0, 0.0, 0.01, 0.05235987755982989], "parameters": ["forward_m", "lateral_m", "delta_yaw", "final_xy_tolerance", "final_yaw_tolerance"], "returns": "structured navigation mapping with final errors and underlying planner diagnostics; inspect the explicit success field"}, "dependencies": ["base_motion", "base_state"], "contract_query": {"tools": ["navigate_relative"]}}, {"alias": "navigate_to_pose", "version": "lift2.navigate_to_pose@1", "signature": "(pose_2d)", "purpose": "Navigate toward a requested world-frame (x, y, yaw) using five candidates: the requested goal followed by poses 10 cm left, right, back, and forward in its local frame. Each candidate route is checked once before execution by sweeping the selected current Lift2 body/full footprint over the furniture/appliance/wall obstacle grid, including articulated doors/drawers. Free manipulation props are excluded from both occupancy and robot footprint in every grasp state. Execution monitors bilateral contact; loss stops motion, refreshes state and returns PAYLOAD_CONTACT_LOST without another candidate. It performs no online collision replanning. Read the explicit success field, not bool(result). success=True only when the requested goal is reached within its tolerances. Grid/footprint checks are not full-3D or future collision guarantees. A reached nearby pose returns success=False and alternative_candidate_reached=True; inspect candidate_number, selected_candidate_pose, requested_goal_reached, movement_performed, and candidate_attempts, then let the calling agent decide what to do next.", "locked": true, "side_effect": "robot_motion", "interface": {"alternative_candidates": "a reached nearby candidate returns success=false, requested_goal_reached=false, and alternative_candidate_reached=true so the calling agent decides whether to continue", "behavior": "Try requested world XY-yaw then0.10m left/right/back/forward, planning and sweeping the selected body/full robot footprint over the shared furniture/appliance/wall grid. Free manipulation props never enter occupancy or robot footprint, held or released. Jointed doors/drawers remain live obstacles. Contact loss stops/brakes and aborts with PAYLOAD_CONTACT_LOST; no fallback after loss. Inspect explicit success.", "failure": "ALL_CANDIDATES_UNREACHABLE when all candidates fail planning; PAYLOAD_CONTACT_LOST explicitly aborts after loss of a previously verified bilateral payload contact, without trying another candidate.", "parameters": ["pose_2d"], "returns": "diagnostic mapping with strict requested-goal success, candidate_number 1-5, candidate_count, selected_candidate_pose, requested_goal_reached, alternative_candidate_reached, movement_performed, zero_motion_fallback, final_pose, and candidate_attempts; each candidate attempt contains its planned/executed/reached status"}, "dependencies": ["base_motion", "base_state"], "contract_query": {"tools": ["navigate_to_pose"]}}, {"alias": "open_gripper", "version": "lift2.open_gripper@1", "signature": "(arm: 'int' = 0) -> 'None'", "purpose": "Command the selected gripper open for a bounded control interval. When its prior command and measured aperture are already fully open, maintain opening and confirm it over three control steps; otherwise use the normal interval of up to 32 steps. Returns None, without confirming measured opening or object release.", "locked": true, "side_effect": "robot_motion", "interface": {"arm_default": 0, "behavior": "Command open for up to 32 simulation control steps. If the previous command was already fully open and both measured fingers meet the existing open threshold, maintain full opening without the half-open transition and finish after three stable confirmation steps. If confirmation fails, retain full opening for the original interval. Other commands retain their original transition and interval. None does not confirm measured opening or object release; use subsequent public feedback.", "maximum_steps": 32, "returns": "None"}, "dependencies": ["gripper"], "contract_query": {"tools": ["open_gripper"]}}, {"alias": "point_prompt_molmo", "version": "lift2.point_prompt_molmo@1", "signature": "(image: 'np.ndarray', text_prompt: 'str') -> 'dict[str, tuple[int | None, int | None]]'", "purpose": "Request Molmo's estimated pixel location for a described object; the optional coordinates do not verify identity or visibility.", "locked": true, "side_effect": "read", "interface": {"returns": "mapping from prompt to optional pixel coordinates", "scope": "Optional model-estimated image coordinates; do not treat these as verified identity, visibility or world geometry."}, "dependencies": ["perception"], "contract_query": {"tools": ["point_prompt_molmo"]}}, {"alias": "sample_grasp_pose", "version": "lift2.sample_grasp_pose@1", "signature": "(object_name: 'str', pregrasp_distance_m: 'float' = 0.06, graspnet_top_k: 'int' = 3, grasp_depth_adjustment_m: 'float' = 0.0) -> 'tuple[list[tuple[np.ndarray, np.ndarray]], list[tuple[np.ndarray, np.ndarray]]] | tuple[None, None]'", "purpose": "Call sample_grasp_pose(object_name, pregrasp_distance_m=0.06, graspnet_top_k=3, grasp_depth_adjustment_m=0.0). It returns (pregrasp_candidates, grasp_candidates), two aligned lists of world-frame Lift2 TCP (position, quaternion_xyzw) pairs. Up to graspnet_top_k direction-filtered, diverse GraspNet proposals come first; hard-rejected proposals are not backfilled. These are followed by a pregrasp-IK-screened subset of fourteen geometric templates when the planner supports screening: robot-relative 44-, 60-, and 72-degree front-down, object-OBB-width-aligned top-down, forward-horizontal, left-side, right-side, and two OBB-long-axis diagonal-down geometric candidates, then front-down, top-down, forward-horizontal, clearance left-side, and clearance right-side variants shifted 15 mm away from the camera to compensate single-view near-surface center bias; corrected side poses also add 20-25 mm of OBB-scaled table clearance. Standoff is bounded to 0.03-0.18 m, GraspNet top_k to 1-5, and the optional signed grasp-depth adjustment to -0.02 through +0.04 m along each candidate's approach axis. Select the same index from both lists before calling grasp_object. The normal CuRobo screen checks left-arm (arm=0) pregrasp IK with a requested 10 cm joint4 reserve. It does not validate the grasp pose, full approach/lift trajectory, external scene obstacles or physical grasp stability. Backends without that screen may return unscreened geometric proposals. Candidates rejected by the available screen are omitted, so indices are local; do not assume fixed negative indices. A low-score detection returns (None, None); no detections raises ValueError.", "locked": true, "side_effect": "read", "interface": {"coordinate_ref": "lift2_tcp", "failure": "ValueError when there are no SAM3 detections or arguments are out of bounds; service/geometry errors propagate. A below-threshold detection returns (None, None). No feasible pose candidates returns two empty lists.", "frame": "world", "grasp_depth_adjustment_bounds_m": [-0.02, 0.04], "graspnet_top_k_bounds": [1, 5], "low_score": "(None, None)", "no_graspnet_result": "geometric pose proposals, screened by available pregrasp IK support", "pregrasp_distance_bounds_m": [0.03, 0.18], "quaternion": "xyzw", "reference_point": "gripper_center", "returns": "aligned world-frame Lift2 TCP pregrasp and grasp lists; grasp_depth_adjustment_m applies a bounded signed translation along each candidate's physical approach axis before its pregrasp is computed; up to graspnet_top_k direction-filtered diverse GraspNet poses come first (hard-rejected poses are never backfilled), followed by a pregrasp-IK-screened subset (when supported by the planner) of fourteen geometric templates: robot-relative 44-, 60-, and 72-degree front-down approaches, object-OBB-width-aligned top-down, forward-horizontal, left-side, right-side, two OBB-long-axis diagonal-down approaches with width-aligned closing, visibility-centered front-down, visibility-centered object-OBB-width-aligned top-down, visibility-centered forward-horizontal, visibility-centered clearance left-side, and visibility-centered clearance right-side; known-infeasible templates are omitted, so every candidate index is local to the current observation and fixed negative indices must not be assumed; visibility-centered poses shift 15 mm horizontally away from the camera using only observed geometry, and clearance side poses add 20-25 mm of OBB-scaled table clearance; the caller selects one shared index", "screening_scope": "Normal CuRobo screening checks arm=0 pregrasp IK with joint4 enabled and a requested 0.10 m lift reserve. It does not check the grasp pose, complete approach/lift trajectory, external scene obstacles or stable holding. Backends without check_pose_ik may return unscreened geometric templates; these are proposals, not verified grasps.", "signature": "sample_grasp_pose(object_name, pregrasp_distance_m=0.06, graspnet_top_k=3, grasp_depth_adjustment_m=0.0)", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["camera", "perception"], "contract_query": {"tools": ["sample_grasp_pose"]}}, {"alias": "save_current_observation", "version": "lift2.save_current_observation@1", "signature": "(name: 'str') -> 'None'", "purpose": "Save the active head RGB observation as public evidence. In full mode an external view is also saved for the operator only; it is not a public robot observation. Returns None.", "locked": true, "side_effect": "artifact", "interface": {"artifacts": "<name>_rgb.png is saved in the public output directory; its path is printed and archived in Agent Evidence. The full-mode external view is an operator-only artifact, not a public observation.", "returns": "None"}, "dependencies": ["artifacts"], "contract_query": {"tools": ["save_current_observation"]}}, {"alias": "segment_sam3_point_prompt", "version": "lift2.segment_sam3_point_prompt@1", "signature": "(rgb: 'np.ndarray', point_coords: 'tuple[float, float]') -> 'list[dict[str, Any]]'", "purpose": "Return SAM3 candidate masks from one image point; masks and scores are model estimates, not verified object boundaries.", "locked": true, "side_effect": "read", "interface": {"debug_artifacts": "raw and mask-overlay images in diagnostic/full modes only", "returns": "SAM3 result list", "scope": "Masks and scores are model estimates, not verified object identities or exact physical boundaries."}, "dependencies": ["perception"], "contract_query": {"tools": ["segment_sam3_point_prompt"]}}, {"alias": "segment_sam3_text_prompt", "version": "lift2.segment_sam3_text_prompt@1", "signature": "(rgb: 'np.ndarray', text_prompt: 'str') -> 'list[dict[str, Any]]'", "purpose": "Return SAM3 candidate image masks and model scores for a text prompt; these do not verify object identity.", "locked": true, "side_effect": "read", "interface": {"debug_artifacts": "raw and mask-overlay images in diagnostic/full modes only", "returns": "SAM3 result list", "scope": "Masks and scores are model estimates, not verified object identities or exact physical boundaries."}, "dependencies": ["perception"], "contract_query": {"tools": ["segment_sam3_text_prompt"]}}, {"alias": "solve_ik", "version": "lift2.solve_ik@1", "signature": "(position: 'np.ndarray', quaternion_wxyz: 'np.ndarray', arm: 'int' = 0, offset_translation: 'np.ndarray | tuple[float, float, float]' = (0.0, 0.0, 0.0), include_lift: 'bool' = True) -> 'np.ndarray'", "purpose": "Solve one arm IK with current-state warm start and deterministic multi-start recovery, then return a complete 20D target. This is a read-only IK query: it does not plan a trajectory or move the robot. include_lift=True jointly solves the selected arm and joint4 while keeping the mobile base fixed.", "locked": true, "side_effect": "read", "interface": {"coordinate_ref": "lift2_tcp", "failure": "Solver/validation errors propagate as exceptions; unreachable targets are not represented by a documented None return. Inspect the recorded exception and IK diagnostics.", "frame": "world", "include_lift_default": true, "joint_order": "Same 20D order as get_current_joint_positions: wheels [0:3], lift index 3, left arm [4:10], right arm [10:16], fingers [16:20]. Pass the complete returned target to move_to_joint_positions; the selected arm and lift entries already contain the solution.", "offset_translation": "metres in the requested EEF frame; the world gripper-center goal is position - R(quaternion_wxyz) @ offset_translation, where R rotates from the requested EEF frame to world", "offset_translation_default": [0.0, 0.0, 0.0], "quaternion": "wxyz", "reference_point": "position specifies the requested EEF origin in world coordinates; it coincides with gripper_center only when offset_translation is zero", "returns": "complete joint target while preserving the mobile base, other arm, and grippers; joint4 is included by default and can be locked with include_lift=false", "scope": "A returned target is an IK result, not a planned collision-free trajectory or a grasp certificate.", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["lift2_ik"], "contract_query": {"tools": ["solve_ik"]}}, {"alias": "write_video", "version": "lift2.write_video@1", "signature": "(name: 'str') -> 'None'", "purpose": "Write available previously recorded RGB frames for streams enabled by the evaluation mode; this does not start a new recording. Ego and wrist videos are public; shoulder RGB and external views are operator-only. A saved video does not imply complete episode coverage.", "locked": true, "side_effect": "artifact", "interface": {"coverage": "Writes already recorded frames for available streams; does not start recording or guarantee continuous full-episode coverage.", "returns": "None", "streams": "Available public ego/left_wrist/right_wrist streams are saved in the public output directory with paths printed and archived in Agent Evidence. rgb is the shoulder camera; rgb and external_ego are operator-only streams saved under operator_videos."}, "dependencies": ["artifacts"], "contract_query": {"tools": ["write_video"]}}, {"alias": "trial_w05_p01", "version": "2eb91c3b7d8bcc60a31726da30b7e5045750bb3514c73fbffaa17193d168d609", "signature": "run(inputs)", "purpose": "candidate_02", "locked": false, "side_effect": null, "interface": {}, "dependencies": [], "contract_query": {"tools": ["trial_w05_p01"]}}]

## program_source

{"program_id": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "complete": true, "files": {"program:policy.py": {"file": "inputs/programs/18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317/policy.py", "sha256": "3a61e90bd4a5193b66191507550c6530fdb68eb38f5a4751e5c6d53ed5dee78a"}}, "query": {"source": "incumbent"}}

### "program:policy.py"

```python
"""Lift2 program - pull open the drawer of the white bedside table.

A4 program_03 - the same measured pipeline and the same generated ladder chain,
but with a DIFFERENT supported answer to the measured bottleneck.  Recorded
failing traces spend 12-14 refused solve_ik queries per episode: the public
solve_ik returns ONE joint solution for one requested pose, so a seat that the
single sample cannot serve is lost.  Here every seat waypoint (pregrasp and the
seat point itself) is first asked of the formal Cartesian planner move_hand,
which plans CuRobo motion that ENDS at the requested TCP pose (self-collision
and joint limits only); the joint-space solve_ik + move_to_joint_positions path
stays declared and is used whenever the planned move does not actually place
the pads (the measured TCP residual decides, never the returned flag).  The
contact hypothesis, the ladder order, the finger-width and measured-travel
checks and the drag are unchanged, so this program isolates ONE mechanism.

Pipeline (every number comes from a public observation; nothing is seed specific):

  observe -> localize the drawer front (prompt ladder + geometry gates)
          -> localize the knob (text prompt -> Molmo point -> small mask) and keep
             the recorded public get_object_pose context of that capture
          -> FACE AND CLOSE ON THE AIM: the base turns its own +X onto the aim
             bearing (not onto the panel normal), drives in to the working radius
             and then creeps closer, one measured step at a time, until the
             read-only solve_ik probe accepts the SEAT point
          -> re-localize front + knob from the new standoff
          -> seat ladder: the SPARSE-CAPTURE ladder tool (trial_w04_p01) is asked
             first on the recorded knob capture, inside its effect scope, for its
             outward normal and per-seat rolled contact probes; the roll-
             diversified revision (trial_w03_p01), the previous revision
             (trial_w02_p01) and the inherited alias (trial_w01_p01) answer in
             turn when the earlier source returns no usable probe; the measured
             geometric lateral/vertical ladder follows
          -> try DISTINCT probes only: a plan whose gripper-centre point AND wrist
             rotation repeat an already rejected pose is skipped instead of
             spending another solve_ik on it (the sampled bottleneck)
          -> seat = pregrasp + shallow seat move, first through the formal
             Cartesian planner (move_hand) on the plan's own wrist orientation and
             then, only if the measured residual is still too large, through the
             joint-space solve_ik path; close, read the finger widths, and drag
             only when the pads are not both on air
          -> drag in short joint-space segments along the drawer normal, keeping a
             running maximum of the drawer front's MEASURED travel
          -> best-effort report; commanded and measured travel stay apart.

An empty or null ladder from either generated tool is an explicit abstention and
hands the round to the geometric ladder; it is never counted as success.

Every tool call goes through `call`, so a task termination latches HALT and no
further command is issued.
"""

import time
import traceback

import numpy as np
from scipy.spatial.transform import Rotation as Rot

API = [None]      # the public API object, bound by run_task on entry
TOOLS = [None]    # the tool runtime (observations + effect scopes)


def _tool(name):
    """Late-bound public-API method: ``public`` is only known inside run_task."""
    def invoke(*args, **kwargs):
        public = API[0]
        if public is None:
            raise RuntimeError("public API is not bound: %s" % name)
        return getattr(public, name)(*args, **kwargs)
    invoke.__name__ = "tool_" + name
    return invoke


get_robot_position = _tool("get_robot_position")
get_current_eef_pose = _tool("get_current_eef_pose")
get_current_joint_positions = _tool("get_current_joint_positions")
get_object_pose = _tool("get_object_pose")
point_prompt_molmo = _tool("point_prompt_molmo")
segment_sam3_point_prompt = _tool("segment_sam3_point_prompt")
navigate_relative = _tool("navigate_relative")
solve_ik = _tool("solve_ik")
move_to_joint_positions = _tool("move_to_joint_positions")
open_gripper = _tool("open_gripper")
close_gripper = _tool("close_gripper")
check_object_in_hand = _tool("check_object_in_hand")
get_env_observation = _tool("get_env_observation")
move_hand = _tool("move_hand")


def latest_context():
    """The recorded public context of the most recent read, or None."""
    tools = TOOLS[0]
    if tools is None:
        return None
    try:
        context = tools.latest_observation()
    except Exception as exc:  # noqa: BLE001 - a missing context is evidence
        log("latest_observation raised %r" % (exc,))
        return None
    return context if isinstance(context, dict) else None


T0 = time.time()
HALT = [False]
RESULT = {"opened_m": 0.0, "measured_m": 0.0, "commanded_m": 0.0,
          "attempts": 0, "measurements": 0, "handle_source": None,
          "nav_calls": 0, "radius_m": None, "reach_ok": False,
          "tilt_deg": None, "notes": []}

# ------------------------------------------------------------------ budgets
T_NAV_END = 95.0           # do not start a base move after this
T_SEAT_END = 172.0         # do not start a new grip after this
T_PULL_END = 212.0         # stop commanding drag segments after this
T_HARD_END = 235.0         # absolute stop for any new command
IK_BUDGET = [18]           # solve_ik queries per episode (~4-13 s each)
MOVE_BUDGET = [26]         # joint-space executions per episode
CART_BUDGET = [12]         # Cartesian (move_hand) planned moves per episode
CART_PER_ROUND = 4         # ...and per grip round, so no single round starves it
CART_ROUND = [0, 0]        # [grip round id, planned moves already spent in it]
ROUND_ID = [0]             # grip round id, set by the run loop
USE_CARTESIAN = True       # try the planned Cartesian move before the joint path

# ------------------------------------------------------------- reach geometry
PREGRASP_GAP_M = 0.060     # standoff along the approach direction
KNOB_SEATS = ((0.000, 0.006), (0.018, 0.006), (-0.018, 0.006),
              (0.000, 0.016), (0.018, 0.016), (-0.018, 0.016))
FACE_SEAT_DEPTHS_M = (0.004,)
TARGET_RADIAL_M = 0.58     # base->aim planar radius to work from
NAV_MIN_RADIUS_M = 0.46    # never drive closer than this to the aim
NAV_REACH_STEP_M = 0.08    # creep this much closer when the seat is unreachable
NAV_STOP_GAP_M = 0.03      # this close to the wanted radius counts as arrived
NAV_LATERAL_TOL_M = 0.07   # aim this close to the base centreline
NAV_FORWARD_MIN = 0.05     # smallest forward step worth one call
NAV_FORWARD_MAX = 0.28     # largest forward step in one call
NAV_LATERAL_MAX = 0.24     # largest lateral correction in one call
NAV_YAW_MAX = 0.30         # largest heading correction in one call (rad)
NAV_YAW_DONE_RAD = 0.12    # heading error that still needs a turn
NAV_MIN_STEP_M = 0.020     # a call that moves less than this is stagnant
NAV_MAX_CALLS = 6          # bounded base adjustments in the approach
TILT_DEGS = (20.0, -20.0, 32.0, -32.0)   # fallback approach pitches
PREGRASP_TOL_M = 0.035     # pregrasp counts as reached within this TCP error
SEAT_TOL_M = 0.030         # seat counts as reached within this TCP error
MAX_SEAT_TOL_M = 0.050     # beyond this the pads are not at the seat point
PULL_TOL_M = 0.020         # one drag segment counts as reached within this

# ------------------------------------------------------------------- the pull
MAX_ATTEMPTS = 2           # seats actually given a grip
MAX_PLAN_TRIES = 4         # seat plans tried at all (a failed plan must not eat the pull)
STEP_LEN_M = 0.040         # drag segment
FIRST_STEP_M = 0.030       # shorter first segment: test the grip before pulling
RETRY_STEP_M = 0.025       # shorter segment after a lagging step
MAX_PULL_STEPS = 6
MAX_VDZ_M = 0.015          # cap on one commanded height correction
PULL_JOINT_GUARD_RAD = 0.60  # reject a drag solution that jumps branch
OPEN_TARGET_M = 0.135      # measured drawer-front travel that counts as open
MIN_ANY_GAIN_M = 0.005     # this seat was right: the part followed
EMPTY_GRIP_RAD = 0.004     # both pads met on air
OPEN_FINGER_RAD = 0.040    # a pad still at (or near) its open stop

PANEL_PROMPTS = ("drawer", "nightstand drawer", "white drawer",
                 "white bedside table", "bedside table", "nightstand", "table")
HANDLE_PROMPTS = ("drawer knob", "drawer handle", "white drawer knob",
                  "drawer pull", "knob", "handle")
MOLMO_PROMPTS = ("the drawer knob of the white bedside table",
                 "the small handle on the front of the white drawer",
                 "the knob on the drawer")
# ------------------------------------------------------------------ plumbing
def log(message):
    print("[%7.2f] %s" % (time.time() - T0, message), flush=True)


def elapsed():
    return time.time() - T0


def call(label, fn, *args, **kwargs):
    """Invoke one project tool; a tool error becomes evidence, never a crash."""
    if HALT[0]:
        log("%s skipped: episode already terminated" % label)
        return None
    try:
        return fn(*args, **kwargs)
    except Exception as exc:  # noqa: BLE001 - tool errors are evidence
        text = repr(exc)
        if "ToolContextExpired" in text or "disabled after termination" in text:
            HALT[0] = True
            log("%s: episode already terminated (%s)" % (label, text))
        else:
            log("%s raised %s" % (label, text))
        return None


def vec(value, size=None):
    if value is None:
        return None
    try:
        out = np.asarray(value, dtype=float).reshape(-1)
    except Exception:
        return None
    if out.size == 0 or not np.all(np.isfinite(out)):
        return None
    if size is not None and out.size != size:
        return None
    return out


# ------------------------------------------------------------- robot frames
def base_frame():
    out = call("robot_position", get_robot_position)
    if not out or len(out) < 3:
        return None
    pos = vec(out[0], 3)
    quat = vec(out[1], 4)
    if pos is None or quat is None:
        return None
    try:
        rotation = Rot.from_quat(quat).as_matrix()
    except Exception:
        return None
    yaw_vec = vec(out[2])
    yaw = None if yaw_vec is None or yaw_vec.size < 1 else float(yaw_vec[0])
    return {"pos": pos, "rotation": rotation, "yaw": yaw}


def as_point3(value, fill_z=0.0):
    """Coerce a 2- or 3-vector into ONE finite 3-vector.

    The initial program passed ``base["pos"][:2]`` into helpers that dotted it
    with a 3-component plane normal, which raised ValueError before any motion.
    Every frame helper now receives the same 3-vector shape.
    """
    out = vec(value)
    if out is None:
        return None
    if out.size >= 3:
        return np.array([out[0], out[1], out[2]], dtype=float)
    if out.size == 2:
        return np.array([out[0], out[1], float(fill_z)], dtype=float)
    return None


def base_xyz():
    """World base position as a 3-vector: the shape every helper is given."""
    frame = base_frame()
    return None if frame is None else as_point3(frame["pos"])


def tcp_now(arm):
    out = call("eef:arm%d" % arm, get_current_eef_pose, arm)
    if not out or len(out) < 2:
        return None
    pos = vec(out[0], 3)
    quat = vec(out[1], 4)
    if pos is None or quat is None:
        return None
    return {"pos": pos, "quat": quat}


def fingers(arm):
    out = call("joints", get_current_joint_positions)
    if out is None:
        return None
    joints = vec(out)
    if joints is None or joints.size < 20:
        return None
    idx = (16, 17) if arm == 0 else (18, 19)
    return np.array([float(joints[idx[0]]), float(joints[idx[1]])], dtype=float)


# --------------------------------------------------------------- perception
def cloud_of(result, label, min_pts=4, max_span=None):
    if not result or len(result) < 5 or result[0] is None:
        log("%s: no confident detection" % label)
        return None
    if result[3] is None:
        log("%s: no point cloud" % label)
        return None
    pts = np.asarray(result[3], dtype=float).reshape(-1, 3)
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    if len(pts) < min_pts:
        log("%s: cloud too small (%d pts)" % (label, len(pts)))
        return None
    span = float(np.max(np.ptp(pts, axis=0)))
    if max_span is not None and span > max_span:
        log("%s: span %.3f m above the %.2f m gate" % (label, span, max_span))
        return None
    pos = vec(result[0], 3)
    if pos is None:
        pos = np.median(pts, axis=0)
    return {"pts": pts, "pos": pos, "span": span}


def pose_cloud(prompt, label=None, min_pts=4, max_span=None):
    tag = label or prompt
    out = call("pose:%s" % tag, get_object_pose, prompt, True)
    cloud = cloud_of(out, tag, min_pts=min_pts, max_span=max_span)
    if cloud is not None:
        cloud["raw"] = capture(out, prompt)
    return cloud


def masked_cloud(mask, label, min_pts=4, max_span=None):
    out = call("pose:%s" % label, get_object_pose, label, True, None, mask)
    cloud = cloud_of(out, label, min_pts=min_pts, max_span=max_span)
    if cloud is not None:
        cloud["raw"] = capture(out, label)
    return cloud


def front_frame(points, bxy):
    """Front-face frame (n outward toward the robot, t tangential) and extents."""
    if points is None:
        return None
    pts = np.asarray(points, dtype=float).reshape(-1, 3)
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    if len(pts) < 3:
        return None
    base_pt = as_point3(bxy)
    if base_pt is None:
        return None
    centre = np.median(pts, axis=0)
    direction = np.array([base_pt[0] - centre[0], base_pt[1] - centre[1], 0.0])
    norm = float(np.linalg.norm(direction))
    if norm < 1e-3:
        return None
    n_out = direction / norm
    if len(pts) >= 20:
        projection = pts @ n_out
        band = pts[projection >= float(np.percentile(projection, 80.0))]
        if len(band) >= 15:
            try:
                _u, _s, vt = np.linalg.svd(band - band.mean(axis=0))
                normal = np.asarray(vt[2], dtype=float).reshape(3)
                if float(normal @ n_out) < 0.0:
                    normal = -normal
                # only accept a near-vertical front plane close to the base ray
                if abs(float(normal[2])) < 0.45 and float(normal @ n_out) > 0.80:
                    normal[2] = 0.0
                    normal = normal / max(float(np.linalg.norm(normal)), 1e-9)
                    n_out = normal
            except Exception:
                pass
    t_axis = np.cross(np.array([0.0, 0.0, 1.0]), n_out)
    t_axis = t_axis / max(float(np.linalg.norm(t_axis)), 1e-9)
    projection = pts @ n_out
    front_proj = float(np.percentile(projection, 90.0))
    band = pts[projection >= front_proj - 0.030]
    if len(band) < 6:
        band = pts
    tang = band @ t_axis
    return {"n": n_out, "t": t_axis, "front_proj": front_proj, "centre": centre,
            "span_t": float(np.max(tang) - np.min(tang)),
            "t_lo": float(np.min(tang)), "t_hi": float(np.max(tang)),
            "z_lo": float(np.min(band[:, 2])), "z_hi": float(np.max(band[:, 2]))}


def locate_panel(prompts=None, bxy=None, min_pts=25):
    if bxy is None:
        bxy = base_xyz()
    base_pt = as_point3(bxy)
    if base_pt is None:
        log("panel: no base frame")
        return None
    for prompt in (prompts or PANEL_PROMPTS):
        got = pose_cloud(prompt, min_pts=min_pts, max_span=1.60)
        if got is None:
            continue
        try:
            frame = front_frame(got["pts"], base_pt)
            if frame is None:
                continue
            # outward normal points from the part toward the base, so the base
            # sits at projection base_pt @ n > front_proj: distance is that gap.
            distance = float(float(base_pt @ frame["n"]) - frame["front_proj"])
        except Exception as exc:  # noqa: BLE001 - one bad cloud must not end the run
            log("panel %r: frame geometry failed (%r)" % (prompt, exc))
            continue
        if not (0.15 <= distance <= 2.60):
            log("panel %r rejected: base distance %.2f m" % (prompt, distance))
            continue
        frame["prompt"] = prompt
        frame["distance"] = distance
        frame["n_points"] = len(got["pts"])
        frame["raw"] = got.get("raw")
        log("panel %r: %d pts, base distance %.3f m, front z %.3f..%.3f, "
            "tangential span %.3f m"
            % (prompt, len(got["pts"]), distance, frame["z_lo"],
               frame["z_hi"], frame["span_t"]))
        return frame
    return None


def band_face(points, n_out, t_axis):
    """Front face, tangential centre and height of a thin band, in ONE frame."""
    pts = np.asarray(points, dtype=float).reshape(-1, 3)
    projection = pts @ n_out
    tang = pts @ t_axis
    top = projection >= float(np.percentile(projection, 90.0)) - 0.010
    if int(top.sum()) >= 3:
        h_tang = float(np.median(tang[top]))
    else:
        h_tang = float(np.median(tang))
    near = np.abs(tang - h_tang) <= 0.05
    if int(near.sum()) < 4:
        near = np.ones(len(pts), dtype=bool)
    h_proj = float(np.percentile(projection[near], 90.0))
    band = near & (projection >= h_proj - 0.008)
    if int(band.sum()) < 1:
        band = near
    return h_proj, float(np.median(tang[band])), float(np.median(pts[band, 2]))


def inside_panel(frame, points, pad_t=0.03, pad_z=0.06):
    pts = np.asarray(points, dtype=float).reshape(-1, 3)
    tang = float(np.median(pts @ frame["t"]))
    z = float(np.median(pts[:, 2]))
    ok = (frame["t_lo"] - pad_t <= tang <= frame["t_hi"] + pad_t
          and frame["z_lo"] - pad_z <= z <= frame["z_hi"] + pad_z)
    if not ok:
        log("handle candidate outside the drawer band: tang %+0.3f z %.3f" % (tang, z))
    return ok


def measured_face(frame, points, label):
    if frame is None or points is None or len(points) < 3:
        return None
    try:
        h_proj, h_tang, h_z = band_face(points, frame["n"], frame["t"])
    except Exception as exc:  # noqa: BLE001
        log("%s: band measurement failed (%r)" % (label, exc))
        return None
    protrusion = float(h_proj - frame["front_proj"])
    log("%s: %d pts, protrusion %+0.3f m, tangential %+0.3f, z %.3f"
        % (label, len(points), protrusion, h_tang, h_z))
    if not (-0.040 <= protrusion <= 0.080):
        log("%s rejected: part depth is not near the drawer front plane" % label)
        return None
    if not (frame["t_lo"] - 0.03 <= h_tang <= frame["t_hi"] + 0.03):
        log("%s rejected: outside the drawer width" % label)
        return None
    if not (frame["z_lo"] - 0.06 <= h_z <= frame["z_hi"] + 0.06):
        log("%s rejected: outside the drawer height band" % label)
        return None
    aim = np.array([frame["n"][0] * h_proj + frame["t"][0] * h_tang,
                    frame["n"][1] * h_proj + frame["t"][1] * h_tang,
                    h_z], dtype=float)
    return {"aim": aim, "h_proj": h_proj, "h_tang": h_tang, "h_z": h_z,
            "protrusion": protrusion}


def molmo_point(rgb, text):
    out = call("molmo:%s" % text, point_prompt_molmo, rgb, text)
    if not isinstance(out, dict):
        return None
    height, width = rgb.shape[:2]
    for value in out.values():
        if value is None:
            continue
        try:
            u, v = value[0], value[1]
        except Exception:
            continue
        if u is None or v is None:
            continue
        u, v = int(u), int(v)
        if 0 <= u < width and 0 <= v < height:
            return (u, v)
    return None


def box_mask(shape, u, v, radius):
    height, width = int(shape[0]), int(shape[1])
    mask = np.zeros((height, width), dtype=bool)
    u = int(np.clip(u, 0, width - 1))
    v = int(np.clip(v, 0, height - 1))
    r = int(max(0, radius))
    mask[max(0, v - r):min(height, v + r + 1),
         max(0, u - r):min(width, u + r + 1)] = True
    return mask


def point_masks(rgb, point):
    out = call("sam3-point:%s" % (point,), segment_sam3_point_prompt, rgb, point)
    if not out:
        return []
    ranked = sorted(out, key=lambda item: float(item.get("score", 0.0)), reverse=True)
    masks = []
    for item in ranked[:3]:
        mask = item.get("mask")
        if mask is None:
            continue
        mask = np.asarray(mask)
        if mask.shape != rgb.shape[:2]:
            continue
        binary = mask.astype(bool)
        if int(binary.sum()) < 1:
            continue
        masks.append((float(item.get("score", 0.0)), binary))
    return masks


def locate_handle(frame, rgb):
    """Knob/handle aim in the panel frame: prompts, then Molmo + mask fallback."""
    if frame is None:
        return None
    try:
        return handle_ladder(frame, rgb)
    except Exception as exc:  # noqa: BLE001 - perception errors are evidence
        log("handle ladder failed (%r); using the drawer front face" % (exc,))
        return None


def handle_ladder(frame, rgb):
    # 1) text prompts (a knob-sized region; a panel-sized mask fails the span gate)
    for prompt in HANDLE_PROMPTS:
        got = pose_cloud(prompt, min_pts=4, max_span=0.12)
        if got is None:
            continue
        if not inside_panel(frame, got["pts"]):
            continue
        found = measured_face(frame, got["pts"], "handle[%s]" % prompt)
        if found is not None:
            found["source"] = prompt
            found["raw"] = got.get("raw")
            return found
    # 2) Molmo point -> small box mask (a few-pixel target), same frame
    if rgb is not None:
        for text in MOLMO_PROMPTS:
            point = molmo_point(rgb, text)
            if point is None:
                continue
            log("molmo %r -> pixel %s" % (text, (point,)))
            for radius in (2, 1, 3):
                mask = box_mask(rgb.shape[:2], point[0], point[1], radius)
                got = masked_cloud(mask, "handle-box%d" % radius, min_pts=4)
                if got is None or not inside_panel(frame, got["pts"]):
                    continue
                found = measured_face(frame, got["pts"], "handle[box%d@molmo]" % radius)
                if found is not None:
                    found["source"] = "molmo-box%d" % radius
                    found["raw"] = got.get("raw")
                    return found
            # 3) SAM3 point prompt at the same pixel (only knob-sized masks)
            for score, mask in point_masks(rgb, point):
                if int(mask.sum()) > 400:
                    continue
                got = masked_cloud(mask, "handle-pt", min_pts=4)
                if got is None or not inside_panel(frame, got["pts"]):
                    continue
                found = measured_face(frame, got["pts"], "handle[pt@molmo]")
                if found is not None:
                    found["source"] = "molmo-point-mask"
                    found["raw"] = got.get("raw")
                    return found
    return None
# ------------------------------------------------------------------ motion
SOLVED = {}     # absolute joint targets already solved for the CURRENT base pose
REJECTED = set()  # wrist problems solve_ik already refused at this base pose


def quat_wxyz_from_axes(approach, closing):
    a = np.asarray(approach, dtype=float).reshape(3)
    a = a / max(float(np.linalg.norm(a)), 1e-9)
    c = np.asarray(closing, dtype=float).reshape(3)
    c = c - a * float(c @ a)
    c = c / max(float(np.linalg.norm(c)), 1e-9)
    b = np.cross(a, c)
    rotation = np.column_stack([a, c, b])
    q_xyzw = Rot.from_matrix(rotation).as_quat()
    return np.array([q_xyzw[3], q_xyzw[0], q_xyzw[1], q_xyzw[2]], dtype=float)


def preferred_arm(base, aim):
    """The LEFT arm always gets the first attempt.

    Round-2 evidence: the left arm solved the pregrasp on 8/12 seeds (TCP
    residual 0.006-0.019 m); the right arm failed 12/12 with a 19-35 deg
    orientation error, including the aims that sat on its own side.  Choosing by
    side (what round 2 did) therefore burned the first, time-expensive attempt on
    an arm that has never solved this drawer.  The right arm survives only as the
    bounded fallback in ``run``.
    """
    return 0


def other_arm(arm):
    return 1 if int(arm) == 0 else 0


def wrap_angle(value):
    return float((float(value) + np.pi) % (2.0 * np.pi) - np.pi)


def horizontal_radius(base, point):
    if base is None or point is None:
        return None
    delta = (np.asarray(point, dtype=float).reshape(3)
             - np.asarray(base["pos"], dtype=float))
    return float(np.hypot(float(delta[0]), float(delta[1])))


def planar_geometry(base, anchor):
    """Base-local forward/lateral offset, planar radius and bearing to `anchor`.

    ``bearing`` is the angle of the aim in the base frame: the turn that puts the
    aim on the base +X axis.  It is measured from the aim itself, so it cannot be
    flipped by the sign of a segmented surface normal - which is exactly how
    round 2 drove the base 0.24-0.30 m off the drawer on every seed.
    """
    if base is None or anchor is None:
        return None
    delta = (np.asarray(anchor, dtype=float).reshape(3)
             - np.asarray(base["pos"], dtype=float))
    rotation = np.asarray(base["rotation"], dtype=float)
    forward = float(delta @ rotation[:, 0])
    lateral = float(delta @ rotation[:, 1])
    return {"forward": forward, "lateral": lateral,
            "radius": float(np.hypot(float(delta[0]), float(delta[1]))),
            "bearing": float(np.arctan2(lateral, forward)),
            "height": float(delta[2])}


def radial_geometry(base, anchor, n_out=None):
    return planar_geometry(base, anchor)


def face_point(frame):
    if frame is None:
        return None
    n_out = np.asarray(frame["n"], dtype=float)
    t_axis = np.asarray(frame["t"], dtype=float)
    t_mid = 0.5 * (float(frame["t_lo"]) + float(frame["t_hi"]))
    z_mid = 0.5 * (float(frame["z_hi"]) + float(frame["z_lo"]))
    return np.array([n_out[0] * frame["front_proj"] + t_axis[0] * t_mid,
                     n_out[1] * frame["front_proj"] + t_axis[1] * t_mid,
                     z_mid], dtype=float)


def clock_out():
    return elapsed() >= T_HARD_END


def motion_ok():
    return (not HALT[0]) and (not clock_out())


def contact_plan(aim, n_out, t_axis, arm, depth, tilt_deg=0.0, kind="handle",
                 source="aim"):
    """Pinch plan: seat `depth` behind the aim, pregrasp PREGRASP_GAP_M in front.

    A tilt rotates the approach away from the drawer normal (positive = the wrist
    comes from above), which is the bounded fallback for a seat point that the
    straight-on wrist cannot reach.
    """
    aim = np.asarray(aim, dtype=float).reshape(3)
    n_out = np.asarray(n_out, dtype=float).reshape(3)
    n_out = n_out / max(float(np.linalg.norm(n_out)), 1e-9)
    t_axis = np.asarray(t_axis, dtype=float).reshape(3)
    tilt = np.deg2rad(float(tilt_deg))
    point_dir = (-n_out * float(np.cos(tilt))
                 + np.array([0.0, 0.0, np.sin(tilt)]))
    point_dir = point_dir / max(float(np.linalg.norm(point_dir)), 1e-9)
    quat_wxyz = quat_wxyz_from_axes(point_dir, t_axis)
    target = aim - n_out * float(depth)
    pregrasp = target - point_dir * PREGRASP_GAP_M
    return {"arm": int(arm), "aim": aim, "n": n_out, "t": t_axis,
            "tilt_deg": float(tilt_deg), "depth": float(depth),
            "target": target, "pregrasp": pregrasp,
            "q_wxyz": quat_wxyz, "kind": kind, "source": source}


def tcp_residual(arm, target):
    """Measured |TCP - target| in metres: the only evidence a pose was reached."""
    here = tcp_now(arm)
    if here is None:
        return None, None
    return float(np.linalg.norm(here["pos"]
                                - np.asarray(target, dtype=float).reshape(3))), here


def arm_joints(arm):
    out = call("joints", get_current_joint_positions)
    joints = vec(out)
    if joints is None or joints.size < 20:
        return None
    lo = 4 if int(arm) == 0 else 10
    return np.array([float(joints[lo + i]) for i in range(6)], dtype=float)


def ik_key(plan, target):
    point = np.round(np.asarray(target, dtype=float).reshape(3), 4)
    quat = np.round(np.asarray(plan["q_wxyz"], dtype=float).reshape(4), 3)
    return (int(plan["arm"]), float(point[0]), float(point[1]), float(point[2]),
            float(quat[0]), float(quat[1]), float(quat[2]), float(quat[3]))


def ik_solve(plan, target, label):
    """Read-only solve_ik with a cache, so a reach probe is reused by the move."""
    key = ik_key(plan, target)
    if key in SOLVED:
        log("%s: reusing the IK solution from the reach probe" % label)
        return SOLVED[key]
    if key in REJECTED:
        log("%s: this wrist problem was already refused at this base pose; not "
            "asking solve_ik again" % label)
        return None
    if IK_BUDGET[0] <= 0:
        log("%s: no IK budget left" % label)
        return None
    IK_BUDGET[0] -= 1
    joints = call(label + "-ik", solve_ik,
                  np.asarray(target, dtype=float).reshape(3), plan["q_wxyz"],
                  plan["arm"], include_lift=True)
    out = vec(joints, 20)
    if out is None:
        REJECTED.add(key)
        return None
    SOLVED[key] = out
    return out


def joint_step(plan, target, label, guard=None):
    """solve_ik on `target` + move_to_joint_positions: the working primitive.

    ``guard`` rejects an IK solution whose arm joints differ from the current
    ones by more than that many radians (a branch jump would yank a grasped
    drawer sideways).
    """
    if not motion_ok():
        return False
    if MOVE_BUDGET[0] <= 0:
        log("%s: no joint-move budget left" % label)
        return False
    before = arm_joints(plan["arm"]) if guard is not None else None
    target_joints = ik_solve(plan, target, label)
    if target_joints is None:
        return False
    if guard is not None and before is not None:
        lo = 4 if plan["arm"] == 0 else 10
        delta = float(np.max(np.abs(target_joints[lo:lo + 6] - before)))
        if delta > float(guard):
            log("%s: IK solution jumps the arm by %.2f rad; rejected"
                % (label, delta))
            return False
    log("%s: IK ok (arm %d, joint4 %.3f m, tilt %+.0f deg)"
        % (label, plan["arm"], float(target_joints[3]), plan["tilt_deg"]))
    MOVE_BUDGET[0] -= 1
    moved = bool(call(label + "-move", move_to_joint_positions,
                      target_joints, 40, 10))
    log("%s: joint move=%s" % (label, moved))
    return moved


def go_to(plan, target, label, tol, guard=None):
    """Reach `target` in joint space; return the measured TCP residual."""
    if target is None:
        return None
    error, here = tcp_residual(plan["arm"], target)
    if error is not None and error <= tol:
        log("%s: already within %.3f m of the target (%.3f m)"
            % (label, tol, error))
        return error
    if IK_BUDGET[0] <= 0 or MOVE_BUDGET[0] <= 0:
        return error
    joint_step(plan, target, label, guard=guard)
    error, here = tcp_residual(plan["arm"], target)
    log("%s: tcp %s, residual %s m"
        % (label, None if here is None else np.round(here["pos"], 3),
           "n/a" if error is None else "%.3f" % error))
    return error


def quat_wxyz_to_xyzw(value):
    """The same rotation in the public interface quaternion order (XYZW)."""
    q = vec(value, 4)
    if q is None:
        return None
    norm = float(np.linalg.norm(q))
    if not np.isfinite(norm) or norm < 1e-6:
        return None
    q = q / norm
    return np.array([q[1], q[2], q[3], q[0]], dtype=float)


def cartesian_go(plan, target_p, label):
    """Reach one waypoint with the formal Cartesian planner; measured residual.

    The recorded bottleneck is a refused wrist: the public solve_ik returns ONE
    joint solution per query, and failing traces burn 12-14 of them without ever
    seating.  move_hand asks the planner for a motion that ENDS at the requested
    TCP pose, so the same contact plan is worth one planned attempt.  The
    returned flag is not evidence: only the measured TCP residual is.
    """
    if not motion_ok():
        return None
    if CART_BUDGET[0] <= 0:
        log("%s: no Cartesian move budget left" % label)
        return None
    if CART_ROUND[0] != ROUND_ID[0]:
        CART_ROUND[0] = ROUND_ID[0]
        CART_ROUND[1] = 0
    if CART_ROUND[1] >= CART_PER_ROUND:
        log("%s: this round already spent its %d planned Cartesian move(s); the "
            "joint-space path is used" % (label, CART_PER_ROUND))
        return None
    error, _here = tcp_residual(plan["arm"], target_p)
    if error is not None and error <= PREGRASP_TOL_M:
        log("%s: already within %.3f m of the waypoint (%.3f m)"
            % (label, PREGRASP_TOL_M, error))
        return error
    quat = quat_wxyz_to_xyzw(plan.get("q_wxyz"))
    if quat is None:
        log("%s: the plan has no usable wrist orientation; joint path is used"
            % label)
        return None
    CART_BUDGET[0] -= 1
    CART_ROUND[1] += 1
    pose = (np.asarray(target_p, dtype=float).reshape(3),
            np.asarray(quat, dtype=float).reshape(4))
    moved = bool(call(label + "-cart", move_hand, pose, int(plan["arm"])))
    error, here = tcp_residual(plan["arm"], target_p)
    log("%s: move_hand=%s, tcp %s, measured residual %s m"
        % (label, moved, None if here is None else np.round(here["pos"], 3),
           "n/a" if error is None else "%.3f" % error))
    return error


def reach(plan, target_p, label, tol):
    """One seat waypoint: planned Cartesian move first, joint space as fallback."""
    if target_p is None:
        return None
    if USE_CARTESIAN:
        error = cartesian_go(plan, target_p, label)
        if error is not None and error <= MAX_SEAT_TOL_M:
            return error
        if motion_ok():
            log("%s: the planned Cartesian move did not place the pads within "
                "%.3f m; the joint-space path is asked"
                % (label, MAX_SEAT_TOL_M))
    return go_to(plan, target_p, label, tol)


def probe_plan(plan):
    """Can the SEAT point be solved for this plan, at the current base pose?"""
    if plan is None or not motion_ok():
        return False
    return ik_solve(plan, plan["target"], "probe") is not None


def approach(base, anchor, probe=None, tag="nav"):
    """Turn the base onto the aim bearing and drive in until the seat is solvable.

    Round 2 drove the base onto the panel normal (a ~180 deg ambiguity) and
    stopped after a fixed two calls while the aim was still 0.24-0.30 m off the
    centreline.  Here the loop (a) turns +X onto the measured aim bearing, (b)
    drives the planar radius down to TARGET_RADIAL_M, and (c) once it is both
    aligned and close, asks the read-only IK probe whether the seat point is
    reachable and creeps NAV_REACH_STEP_M closer while it is not.
    """
    calls = 0
    stagnant = 0
    reached = False
    while (not HALT[0] and calls < NAV_MAX_CALLS
           and elapsed() <= T_NAV_END and not clock_out()):
        geo = planar_geometry(base, anchor)
        if geo is None:
            break
        aligned = (abs(float(geo["lateral"])) <= NAV_LATERAL_TOL_M
                   and abs(float(geo["bearing"])) <= NAV_YAW_DONE_RAD)
        if (geo["forward"] < 0.15
                and abs(float(geo["bearing"])) <= NAV_YAW_DONE_RAD):
            log("%s: the aim sits %.3f m forward and %+.2f rad off the heading; "
                "no base move can improve that" % (tag, geo["forward"],
                                                   geo["bearing"]))
            break
        if aligned and float(geo["radius"]) <= TARGET_RADIAL_M + NAV_STOP_GAP_M:
            if probe is None:
                reached = True
                log("%s: aim at a %.3f m radius, lateral %+.3f m, bearing "
                    "%+.2f rad" % (tag, geo["radius"], geo["lateral"],
                                   geo["bearing"]))
                break
            if probe():
                reached = True
                log("%s: SEAT point reachable at a %.3f m radius, lateral "
                    "%+.3f m, bearing %+.2f rad after %d base call(s)"
                    % (tag, geo["radius"], geo["lateral"], geo["bearing"], calls))
                break
            if float(geo["radius"]) <= NAV_MIN_RADIUS_M + 1e-3:
                log("%s: at the closest allowed standoff (%.3f m) and the seat "
                    "point is still unsolvable" % (tag, geo["radius"]))
                break
            want = max(float(geo["radius"]) - NAV_REACH_STEP_M, NAV_MIN_RADIUS_M)
            log("%s: standoff reached but the seat point is unsolvable; creeping "
                "to a %.3f m radius" % (tag, want))
        else:
            want = max(TARGET_RADIAL_M, NAV_MIN_RADIUS_M)
        need = float(geo["radius"]) - want
        forward = 0.0
        # never drive at an aim that is beside or behind the base: turn first
        if need > NAV_STOP_GAP_M and float(geo["forward"]) >= 0.15:
            forward = float(np.clip(need, NAV_FORWARD_MIN, NAV_FORWARD_MAX))
        dyaw = 0.0
        if abs(float(geo["bearing"])) > NAV_YAW_DONE_RAD:
            dyaw = float(np.clip(float(geo["bearing"]),
                                 -NAV_YAW_MAX, NAV_YAW_MAX))
        lateral = 0.0
        # A turn and a sideways step both cancel the same bearing error, so
        # doing them in one call overshoots to the other side and the next call
        # cancels the first (round-2 traces and the offline pre-flight both show
        # this limit cycle).  While the heading is still off, only turn.
        if (abs(dyaw) < 1e-9
                and abs(float(geo["lateral"])) > NAV_LATERAL_TOL_M):
            lateral = float(np.clip(float(geo["lateral"]),
                                    -NAV_LATERAL_MAX, NAV_LATERAL_MAX))
        if abs(forward) + abs(lateral) + abs(dyaw) < 1e-3:
            log("%s: no base correction is warranted from this geometry" % tag)
            break
        label = "%s-call%d" % (tag, calls + 1)
        result = call(label, navigate_relative, forward_m=forward,
                      lateral_m=lateral, delta_yaw=dyaw)
        before = np.asarray(base["pos"], dtype=float)
        after = base_frame()
        calls += 1
        RESULT["nav_calls"] = int(calls)
        if after is None:
            log("%s: no base reading after the move; stopping the approach"
                % label)
            break
        # a base move invalidates every joint target solved at the old pose
        SOLVED.clear()
        REJECTED.clear()
        step = float(np.linalg.norm(np.asarray(after["pos"], dtype=float) - before))
        turned = 0.0
        if base.get("yaw") is not None and after.get("yaw") is not None:
            turned = abs(wrap_angle(float(after["yaw"]) - float(base["yaw"])))
        ok = bool(isinstance(result, dict) and result.get("success"))
        log("%s: navigate_relative(forward=%+.3f lateral=%+.3f yaw=%+.3f) -> "
            "success=%s, base moved %.3f m, turned %.2f rad"
            % (label, forward, lateral, dyaw, ok, step, turned))
        base = after
        if step >= NAV_MIN_STEP_M or turned >= 0.04:
            stagnant = 0
        else:
            stagnant += 1
            log("%s: the base did not advance (%d)" % (label, stagnant))
        if stagnant >= 2:
            log("%s: the base will not advance; working from this standoff" % tag)
            break
    RESULT["reach_ok"] = bool(reached)
    return base
def seat(plan, tag):
    """Open, pregrasp, seat behind the aim, close; verify by measurement."""
    arm = plan["arm"]
    pregrasp = np.asarray(plan["pregrasp"], dtype=float)
    target = np.asarray(plan["target"], dtype=float)
    call(tag + "-open", open_gripper, arm)
    pre_err = reach(plan, pregrasp, tag + "-pre", PREGRASP_TOL_M)
    if pre_err is None or pre_err > MAX_SEAT_TOL_M:
        log("%s: arm %d pregrasp not reached (%s m); no close"
            % (tag, arm, "n/a" if pre_err is None else "%.3f" % pre_err))
        return None
    seat_err = reach(plan, target, tag + "-seat", SEAT_TOL_M)
    if seat_err is None or seat_err > MAX_SEAT_TOL_M:
        log("%s: pads measured %s from the seat point; not closing"
            % (tag, "at an unknown distance" if seat_err is None
               else "%.3f m" % seat_err))
        return None
    closed = call(tag + "-close", close_gripper, arm)
    held = call(tag + "-held", check_object_in_hand, arm)
    pads = fingers(arm)
    empty = bool(pads is not None and float(np.max(pads)) <= EMPTY_GRIP_RAD)
    two_sided = (pads is not None and float(np.max(pads)) < OPEN_FINGER_RAD
                 and float(np.min(pads)) > EMPTY_GRIP_RAD)
    log("%s: closed=%s, held=%s, pads=%s, empty=%s, two_sided=%s, "
        "seat residual %.3f m, seat point %s, tilt %+.0f deg"
        % (tag, closed, held, None if pads is None else np.round(pads, 4),
           empty, two_sided, seat_err, np.round(target, 3), plan["tilt_deg"]))
    return {"closed": bool(closed), "held": bool(held), "pads": pads,
            "two_sided": bool(two_sided), "empty": empty,
            "seat_error": float(seat_err), "target": target}


def same_surface(fresh, reference, span_frac=1.50, z_frac=0.60, angle_deg=35.0):
    """Is a fresh cloud still the same drawer front?  Its span grows as it slides."""
    if fresh is None:
        return False
    if reference is None:
        return True
    ref_span = max(float(reference["span_t"]), 1e-3)
    ref_height = max(float(reference["z_hi"] - reference["z_lo"]), 1e-3)
    d_span = abs(float(fresh["span_t"]) - ref_span) / ref_span
    d_z = abs(0.5 * (fresh["z_hi"] + fresh["z_lo"])
              - 0.5 * (reference["z_hi"] + reference["z_lo"])) / ref_height
    angle = float(np.degrees(np.arccos(
        np.clip(float(fresh["n"] @ reference["n"]), -1.0, 1.0))))
    ok = d_span <= span_frac and d_z <= z_frac and angle <= angle_deg
    log("re-segmentation check: d_span %.0f%% d_z %.0f%% d_normal %.0f deg -> %s"
        % (100.0 * d_span, 100.0 * d_z, angle,
           "accept" if ok else "keep the pre-move model"))
    return ok


def measure_front(reference, prompt, bxy):
    """Drawer-front plane projection in the reference frame, or None."""
    got = pose_cloud(prompt, label="measure:%s" % prompt, min_pts=25,
                     max_span=1.60)
    if got is None:
        return None
    fresh = front_frame(got["pts"], bxy)
    if not same_surface(fresh, reference):
        return None
    return float(np.percentile(got["pts"] @ reference["n"], 90.0))


def pull(plan, reference, prompt, baseline, tag, bxy):
    """Drag in short joint-space segments along the normal; measured travel only."""
    step_len = FIRST_STEP_M
    stalled = 0
    z_part = float(plan["aim"][2])
    for index in range(MAX_PULL_STEPS):
        if not motion_ok() or MOVE_BUDGET[0] <= 1 or elapsed() > T_PULL_END:
            break
        here = tcp_now(plan["arm"])
        if here is None:
            break
        previous = float(RESULT["measured_m"])
        target = np.asarray(here["pos"], dtype=float) + plan["n"] * step_len
        target[2] = max(z_part, float(here["pos"][2]) - MAX_VDZ_M)
        done = go_to(plan, target, "%s-pull%d" % (tag, index + 1),
                     PULL_TOL_M, guard=PULL_JOINT_GUARD_RAD)
        held = call("%s-held%d" % (tag, index + 1), check_object_in_hand,
                    plan["arm"])
        front_now = None
        if elapsed() < T_PULL_END and MOVE_BUDGET[0] > 1:
            front_now = measure_front(reference, prompt, bxy)
        RESULT["commanded_m"] = float(RESULT["commanded_m"] + step_len)
        if front_now is None or baseline is None:
            log("%s-pull%d: move residual %s, held=%s, no usable fresh front "
                "mask; the %.3f m command is NOT credited"
                % (tag, index + 1,
                   "n/a" if done is None else "%.3f m" % done, held, step_len))
        else:
            travel = float(front_now - baseline)
            RESULT["measurements"] += 1
            if travel > float(RESULT["measured_m"]):
                RESULT["measured_m"] = travel
                RESULT["opened_m"] = travel
            log("%s-pull%d: move residual %s, held=%s, measured travel %.3f m "
                "(front %.3f, baseline %.3f)"
                % (tag, index + 1,
                   "n/a" if done is None else "%.3f m" % done, held,
                   float(RESULT["measured_m"]), front_now, baseline))
        if float(RESULT["measured_m"]) >= OPEN_TARGET_M:
            log("%s: measured travel %.3f m reached the open target"
                % (tag, float(RESULT["measured_m"])))
            break
        gained = float(RESULT["measured_m"]) - previous
        if gained < (0.0 if index == 0 else 0.4 * step_len):
            stalled += 1
            if stalled >= 2:
                log("%s: the drawer front stopped following the segments" % tag)
                break
            step_len = RETRY_STEP_M
        else:
            stalled = 0
        if not held and gained < MIN_ANY_GAIN_M:
            log("%s: no reported contact and no measured travel; stop dragging"
                % tag)
            break
        if step_len < STEP_LEN_M:
            step_len = STEP_LEN_M
    return float(RESULT["measured_m"])


# -------------------------------------------------------------------- main
# The measured bottleneck is contact-probe selection, so the seat ladder is the
# part of this policy that is really designed: the frozen generated tool heads it
# with its ordered, plane-supported probes, the measured geometric offsets follow,
# and no probe whose wrist problem was already rejected is ever repeated.
USE_CANDIDATE = True
# The newly offered candidate (trial_w04_p01) targets the measured defect of every
# earlier ladder revision in this task: their front-band / slab-point / seat-
# separation gates abstained on 72 of 107 recorded real calls, because a measured
# drawer-knob front is a small sparse patch (about 0.02 m across).  The offered
# revision keeps the same seven input fields and the same two output branches,
# emits a normal plus 2-4 per-seat rolled contacts from as few as three measured
# points, and abstains when the points cannot define a front.  It is therefore
# asked FIRST on the recorded knob capture; the roll-diversified revision
# (trial_w03_p01), the previous revision (trial_w02_p01) and the inherited alias
# (trial_w01_p01) stay declared and answer only when the head abstains or its call
# is refused.
SPARSE_ALIAS = "trial_w04_p01"         # sparse-capture ladder, asked first
CANDIDATE_ALIAS = "trial_w03_p01"      # roll-diversified plane-locked ladder
SECOND_ALIAS = "trial_w02_p01"         # previous revision, second source
LEGACY_ALIAS = "trial_w01_p01"         # inherited alias, third source
LADDER_CHAIN = (SPARSE_ALIAS, CANDIDATE_ALIAS, SECOND_ALIAS)
MAX_ROUNDS = 3              # grip rounds, with a fresh public look in between
CANDIDATE_PROBES_PER_ROUND = 3   # ladder probes acted on per round
GEO_PROBES_PER_ROUND = 3         # measured geometric probes acted on per round
GEO_LATERAL_M = (0.000, 0.035, -0.035, 0.060, -0.060)
GEO_VERTICAL_M = (0.000, 0.030, -0.030)
PROBE_SAME_POS_M = 0.020    # below this the two probes share a coordinate
PROBE_SAME_ANGLE_DEG = 12.0  # ... and below this they share the wrist problem


def capture(out, entity):
    """Package one get_object_pose return as a reusable public capture."""
    if not out or len(out) < 5 or out[0] is None or out[3] is None:
        return None
    try:
        pts = np.asarray(out[3], dtype=float).reshape(-1, 3)
    except Exception:
        return None
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    if len(pts) < 3:
        return None
    pos = vec(out[0], 3)
    quat = vec(out[1], 4)
    extent = vec(out[2], 3)
    if pos is None or quat is None or extent is None:
        return None
    return {"pts": pts, "pos": pos, "quat": quat, "extent": extent,
            "entity": entity if isinstance(entity, str) and entity else "unknown",
            "context": latest_context()}


def ladder_inputs(raw):
    """Frozen explicit inputs of ONE capture for the revised ladder tool.

    The revision (trial_w02_p01) names its fields points_world /
    obb_center_world / obb_quaternion_wxyz / obb_extent_m and additionally
    declares the capture metadata target_entity / input_camera / input_frame,
    which is exactly what the recorded public get_object_pose context carries.
    Missing or unusable metadata is NOT papered over: None means this capture
    cannot be presented as a case, and the caller falls back to the inherited
    alias and then to the measured geometric ladder.
    """
    if not isinstance(raw, dict):
        return None
    try:
        points = np.ascontiguousarray(np.asarray(raw.get("pts"), dtype=np.float64)
                                      .reshape(-1, 3))
    except Exception:
        return None
    points = points[np.all(np.isfinite(points), axis=1)]
    centre = vec(raw.get("pos"), 3)
    quat = vec(raw.get("quat"), 4)
    extent = vec(raw.get("extent"), 3)
    if centre is None or quat is None or extent is None or len(points) < 3:
        return None
    if not np.any(quat):
        return None
    context = raw.get("context")
    if not isinstance(context, dict):
        return None
    entity = context.get("target_entity")
    camera = context.get("input_camera")
    frame = context.get("input_frame")
    if not isinstance(entity, str) or not entity.strip():
        return None
    if not isinstance(camera, str) or not camera.strip():
        return None
    if isinstance(frame, bool) or not isinstance(frame, (int, np.integer)):
        return None
    return {"points_world": points,
            "obb_center_world": centre,
            "obb_quaternion_wxyz": quat,
            "obb_extent_m": extent,
            "target_entity": entity,
            "input_camera": camera,
            "input_frame": int(frame)}


def legacy_ladder_inputs(raw):
    """Frozen explicit inputs of the same capture for the inherited alias.

    The inherited contract keeps its own five field names and needs no capture
    metadata, so it still answers when the revised input cannot be built.
    """
    if not isinstance(raw, dict):
        return None
    try:
        points = np.ascontiguousarray(np.asarray(raw.get("pts"), dtype=np.float64)
                                      .reshape(-1, 3))
    except Exception:
        return None
    points = points[np.all(np.isfinite(points), axis=1)]
    centre = vec(raw.get("pos"), 3)
    quat = vec(raw.get("quat"), 4)
    extent = vec(raw.get("extent"), 3)
    if centre is None or quat is None or extent is None or len(points) < 3:
        return None
    if not np.any(quat):
        return None
    entity = raw.get("entity")
    if not isinstance(entity, str) or not entity:
        entity = "unknown"
    return {"surface_points_world": points,
            "observed_obb_center_world": centre,
            "observed_obb_quaternion_wxyz": quat,
            "observed_obb_extent_m": extent,
            "observed_target_entity": entity}


def quat_xyzw_to_wxyz(value):
    q = vec(value, 4)
    if q is None:
        return None
    norm = float(np.linalg.norm(q))
    if not np.isfinite(norm) or norm < 1e-6:
        return None
    q = q / norm
    return np.array([q[3], q[0], q[1], q[2]], dtype=float)


def probe_axes(q_wxyz):
    """(approach +X, finger +Y, binormal +Z) of a normalised WXYZ quaternion."""
    q = vec(q_wxyz, 4)
    if q is None:
        return None
    norm = float(np.linalg.norm(q))
    if not np.isfinite(norm) or norm < 1e-6:
        return None
    unit = q / norm
    try:
        rotation = Rot.from_quat([unit[1], unit[2], unit[3], unit[0]]).as_matrix()
    except Exception:
        return None
    if not np.all(np.isfinite(rotation)):
        return None
    return rotation[:, 0], rotation[:, 1], rotation[:, 2]


def reconcile_probe(q_wxyz, position, base):
    """Face the probe's approach axis toward the base that has to reach it.

    The declared outward sign of the generated normal is a convention, not a
    measurement.  A gripper cannot approach a drawer front from inside the
    cabinet, so a probe whose +X points away from the base is flipped; the finger
    axis and therefore the pinch line are kept.  None when unusable.
    """
    axes = probe_axes(q_wxyz)
    if axes is None:
        return None
    approach, closing = axes[0], axes[1]
    flipped = False
    base_pos = None if base is None else vec(base.get("pos"), 3)
    if base_pos is not None:
        ray = np.asarray(position, dtype=float).reshape(3) - base_pos
        flat = np.array([ray[0], ray[1], 0.0], dtype=float)
        if float(np.linalg.norm(flat)) >= 0.08:
            ray = flat
        norm = float(np.linalg.norm(ray))
        if norm >= 1e-3 and float(approach @ (ray / norm)) > 0.0:
            approach = -approach
            flipped = True
    quat = quat_wxyz_from_axes(approach, closing)
    if not np.all(np.isfinite(quat)):
        return None
    return quat, bool(flipped)


def probe_entry(position, q_wxyz, arm, source):
    """A seat plan that uses the declared contact point and wrist directly."""
    axes = probe_axes(q_wxyz)
    if axes is None:
        return None
    approach, closing = axes[0], axes[1]
    target = np.asarray(position, dtype=float).reshape(3)
    if not np.all(np.isfinite(target)):
        return None
    return {"arm": int(arm), "aim": target.copy(), "n": -approach, "t": closing,
            "tilt_deg": 0.0, "depth": 0.0, "target": target,
            "pregrasp": target - approach * PREGRASP_GAP_M,
            "q_wxyz": np.asarray(q_wxyz, dtype=float).reshape(4),
            "kind": "probe", "source": source}


def same_probe(first, second):
    """True when two seat plans ask for the same wrist problem.

    The sampled bottleneck was re-issuing solve_ik at coordinates its own IK had
    just rejected.  A repeat is a repeat only when BOTH the gripper-centre point
    and the wrist rotation match: the same point with a different orientation is a
    genuinely different arm configuration and is kept.
    """
    if first is None or second is None:
        return False
    pos_a = np.asarray(first["target"], dtype=float).reshape(3)
    pos_b = np.asarray(second["target"], dtype=float).reshape(3)
    if float(np.linalg.norm(pos_a - pos_b)) > PROBE_SAME_POS_M:
        return False
    quat_a = vec(first.get("q_wxyz"), 4)
    quat_b = vec(second.get("q_wxyz"), 4)
    if quat_a is None or quat_b is None:
        return True
    quat_a = quat_a / max(float(np.linalg.norm(quat_a)), 1e-9)
    quat_b = quat_b / max(float(np.linalg.norm(quat_b)), 1e-9)
    angle = float(np.degrees(2.0 * np.arccos(
        np.clip(abs(float(quat_a @ quat_b)), -1.0, 1.0))))
    return angle <= PROBE_SAME_ANGLE_DEG


def ladder_entries(frame, aim, handle_source, want_arm):
    """Measured geometric seat ladder in the order the sampled evidence supports.

    1. the 3-6 cm lateral offsets of the aim that both sampled successes advanced
       through before solve_ik accepted a pose,
    2. the two tilted approaches that shorten the wrist's horizontal reach when
       the straight seat sits at the documented 0.78-0.80 m limit,
    3. the vertical offsets of the aim,
    4. the wider tilted offsets, the other arm, and finally the knob/face lattice.

    Building this ladder costs no IK query: solve_ik is only spent on a real seat
    attempt, and a refused wrist problem is remembered instead of being re-asked.
    """
    if frame is None or aim is None:
        return []
    n_out = np.asarray(frame["n"], dtype=float)
    t_axis = np.asarray(frame["t"], dtype=float)
    base_aim = np.asarray(aim, dtype=float).reshape(3)
    order = []
    for lateral in GEO_LATERAL_M:
        order.append((0.0, float(lateral), 0.0, int(want_arm)))
    for tilt in (TILT_DEGS[0], TILT_DEGS[1]):
        order.append((float(tilt), 0.0, 0.0, int(want_arm)))
    for vertical in GEO_VERTICAL_M[1:]:
        for lateral in GEO_LATERAL_M[:3]:
            order.append((0.0, float(lateral), float(vertical), int(want_arm)))
    for tilt in (TILT_DEGS[0], TILT_DEGS[1]):
        for lateral in (0.035, -0.035):
            order.append((float(tilt), float(lateral), 0.0, int(want_arm)))
    order.append((0.0, 0.0, 0.0, other_arm(want_arm)))
    plans = []
    for tilt, lateral, vertical, arm in order:
        point = (base_aim + t_axis * lateral
                 + np.array([0.0, 0.0, float(vertical)]))
        plans.append(contact_plan(point, n_out, t_axis, arm, 0.006, tilt,
                                  kind="handle",
                                  source="geo lat%+0.3f z%+0.3f tilt%+0.0f a%d"
                                         % (lateral, vertical, tilt, arm)))
    plans.extend(lattice(frame, aim, want_arm, 0.0, handle_source))
    return plans


def grip_round(entries, frame, prompt, baseline, bxy, tried, tag, budget):
    """Seat and pull through DISTINCT seat plans; returns probes acted on."""
    acted = 0
    for plan in entries:
        if acted >= int(budget):
            log("%s: this round's probe budget is spent" % tag)
            break
        if not motion_ok() or elapsed() > T_SEAT_END:
            break
        if MOVE_BUDGET[0] <= 0:
            log("%s: no joint-move budget left" % tag)
            break
        if any(same_probe(plan, old) for old in tried):
            log("%s: seat at %s repeats an already rejected wrist problem; skipped"
                % (tag, np.round(np.asarray(plan["target"], dtype=float), 3)))
            continue
        tried.append(plan)
        acted += 1
        label = "%s-p%d[%s]" % (tag, len(tried), plan["source"])
        log("%s: arm %d, aim %s, %.3f m behind the measured face, seat target %s, "
            "tilt %+.0f deg"
            % (label, int(plan["arm"]),
               np.round(np.asarray(plan["aim"], dtype=float), 3),
               float(plan["depth"]),
               np.round(np.asarray(plan["target"], dtype=float), 3),
               float(plan["tilt_deg"])))
        try:
            seated = seat(plan, label)
        except Exception as exc:  # noqa: BLE001 - one probe must not end the run
            log("%s: seat raised %r" % (label, exc))
            seated = None
        if seated is None:
            log("%s: probe rejected by the measured residual; the next DISTINCT "
                "probe is tried" % label)
            continue
        RESULT["attempts"] = int(RESULT["attempts"]) + 1
        if seated["empty"]:
            log("%s: both pads closed on air; this aim is not on the part" % label)
            continue
        previous = float(RESULT["measured_m"])
        pull(plan, frame, prompt, baseline, label, bxy)
        call(label + "-reopen", open_gripper, plan["arm"])
        if float(RESULT["measured_m"]) >= OPEN_TARGET_M:
            return acted
        gained = float(RESULT["measured_m"]) - previous
        if gained >= MIN_ANY_GAIN_M:
            log("%s: measured travel %.3f m; the drawer will be re-aimed"
                % (label, float(RESULT["measured_m"])))
            return acted
        log("%s: the drawer front did not follow this grip (%.3f m)" % (label, gained))
    return acted


def candidate_entries(output, base, arm, index_offset=0):
    """Consume one probe-ladder output branch; [] is an explicit abstention."""
    if not isinstance(output, dict):
        log("probe ladder: normal branch is not an object; treated as abstention")
        return []
    probes = output.get("probes")
    normal = output.get("outward_normal_world")
    reason = output.get("reason")
    if not isinstance(probes, list) or not probes:
        log("probe ladder abstained (probes=%r, normal=%r, reason=%r)"
            % (probes, normal, reason))
        return []
    entries = []
    for index, item in enumerate(probes[:4]):
        if not isinstance(item, dict):
            log("probe ladder probe %d: not an object; skipped" % index)
            continue
        position = vec(item.get("position_world"), 3)
        quat_xyzw = vec(item.get("quaternion_xyzw"), 4)
        if position is None or quat_xyzw is None:
            log("probe ladder probe %d: non-finite point/rotation; skipped" % index)
            continue
        q_wxyz = quat_xyzw_to_wxyz(quat_xyzw)
        if q_wxyz is None:
            log("probe ladder probe %d: not a finite rotation; skipped" % index)
            continue
        reconciled = reconcile_probe(q_wxyz, position, base)
        if reconciled is None:
            log("probe ladder probe %d: rotation unusable; skipped" % index)
            continue
        q_wxyz, flipped = reconciled
        plan = probe_entry(position, q_wxyz, arm,
                           "ladder%d" % (index_offset + index + 1))
        if plan is None:
            continue
        entries.append(plan)
        log("probe ladder probe %d: world %s, approach %s%s"
            % (index, np.round(position, 3),
               np.round(-np.asarray(plan["n"], dtype=float), 3),
               ", declared sign flipped toward the base" if flipped else ""))
    log("probe ladder: %d usable probe(s) from %d, declared normal %s, reason %r"
        % (len(entries), len(probes), normal, reason))
    return entries


def candidate_grip_round(raw, frame, prompt, baseline, bxy, base, arm, tried, tag):
    """One grip round driven by the frozen probe-ladder tools.

    The sparse-capture ladder (trial_w04_p01) heads the round; the roll-
    diversified revision (trial_w03_p01) and the previous revision
    (trial_w02_p01) follow in that order, and the inherited alias (trial_w01_p01)
    answers after them.  Their contact probes are consumed inside ONE effect scope
    that also covers the real seat/pull actions they cause, so each output, the
    accept/reject decision and the resulting motion stay one effect interval.
    Each alias is asked only when the previous one returns no usable DISTINCT
    probe, and the measured geometric ladder keeps driving afterwards.

    A ladder is a contact proposal, never a success: the pads, the measured seat
    residual and the measured drawer-front travel decide, and a probe whose wrist
    problem was already rejected is never re-issued.
    """
    if not USE_CANDIDATE:
        return 0
    tools = TOOLS[0]
    if tools is None or not isinstance(raw, dict):
        log("%s: no generated-tool runtime or capture; the geometric ladder drives"
            % tag)
        return 0
    context = raw.get("context")
    if context is None:
        log("%s: the capture has no recorded public context; the geometric ladder "
            "drives" % tag)
        return 0
    inputs = ladder_inputs(raw)
    legacy_inputs = legacy_ladder_inputs(raw)
    if inputs is None and legacy_inputs is None:
        log("%s: the captured get_object_pose fields are unusable; the geometric "
            "ladder drives" % tag)
        return 0
    try:
        with tools.effect(context) as scope:
            entries = []
            if inputs is not None:
                for alias in LADDER_CHAIN:
                    output = None
                    try:
                        output = scope.call(alias, inputs=inputs)
                    except Exception as exc:  # noqa: BLE001 - a refusal is evidence
                        log("%s: the %s ladder call was refused (%r)"
                            % (tag, alias, exc))
                    entries = candidate_entries(output, base, arm, len(tried))
                    if entries:
                        break
                    log("%s: %s returned no usable DISTINCT probe; the next ladder "
                        "source is asked" % (tag, alias))
            else:
                log("%s: no usable capture metadata for the revised ladder input; "
                    "the inherited ladder is asked" % tag)
            if not entries and legacy_inputs is not None:
                legacy = None
                try:
                    legacy = scope.call(LEGACY_ALIAS, inputs=legacy_inputs)
                except Exception as exc:  # noqa: BLE001
                    log("%s: the inherited ladder call was refused (%r)"
                        % (tag, exc))
                if legacy is not None:
                    entries = candidate_entries(legacy, base, arm, len(tried))
            if not entries:
                log("%s: neither ladder tool returned a usable DISTINCT probe; the "
                    "geometric ladder drives this round" % tag)
                return 0
            return grip_round(entries, frame, prompt, baseline, bxy, tried,
                              tag + "-ladder", CANDIDATE_PROBES_PER_ROUND)
    except Exception as exc:  # noqa: BLE001 - a tool error is evidence, not a crash
        log("%s: probe-ladder round raised %r; the geometric ladder continues"
            % (tag, exc))
        return 0


def observe():
    out = call("observe", get_env_observation)
    if out is None or len(out) < 2:
        return None, None
    rgb = np.asarray(out[0])
    depth = np.asarray(out[1])
    if rgb.ndim != 3 or rgb.shape[2] < 3:
        return None, None
    log("observation: rgb %s depth %s" % (rgb.shape, depth.shape))
    return rgb[..., :3].copy(), depth.copy()


def relocalize(frame, bxy):
    """Re-measure the drawer front from the new standoff; keep a sane frame."""
    fresh = locate_panel(prompts=PANEL_PROMPTS, bxy=bxy)
    if fresh is None:
        log("drawer front not re-localized from the new standoff; keeping the "
            "first frame")
        return frame
    if frame is not None:
        angle = float(np.degrees(np.arccos(
            np.clip(float(fresh["n"] @ frame["n"]), -1.0, 1.0))))
        dz = abs(0.5 * (fresh["z_hi"] + fresh["z_lo"])
                 - 0.5 * (frame["z_hi"] + frame["z_lo"]))
        if angle > 25.0 or dz > 0.20:
            log("re-localized front normal differs by %.0f deg / %.3f m in "
                "height; keeping the first frame" % (angle, dz))
            return frame
    log("drawer front re-localized from the new standoff: %r, distance %.3f m"
        % (fresh["prompt"], float(fresh["distance"])))
    return fresh


def lattice(frame, aim, arm, tilt_deg, source):
    """Ordered grip plans for one arm and approach tilt: knob first, face last."""
    if frame is None or aim is None:
        return []
    n_out = np.asarray(frame["n"], dtype=float)
    t_axis = np.asarray(frame["t"], dtype=float)
    base_aim = np.asarray(aim, dtype=float).reshape(3)
    plans = []
    for offset, depth in KNOB_SEATS:
        plans.append(contact_plan(base_aim + t_axis * float(offset), n_out,
                                  t_axis, arm, float(depth), tilt_deg,
                                  kind="handle",
                                  source="%s t%+0.3f" % (source or "aim",
                                                         float(offset))))
    face = face_point(frame)
    if face is not None:
        for depth in FACE_SEAT_DEPTHS_M:
            plans.append(contact_plan(face, n_out, t_axis, arm, float(depth),
                                      tilt_deg, kind="face", source="panel-face"))
    return plans


def run():
    rgb, _depth = observe()
    if rgb is None:
        log("no observation available; nothing to do")
        return

    base = base_frame()
    log("base world %s" % (None if base is None else np.round(base["pos"], 3)))
    frame = locate_panel(prompts=PANEL_PROMPTS, bxy=base_xyz())
    if frame is None:
        log("drawer front not localized; ending without motion")
        RESULT["notes"].append("no drawer front")
        return
    prompt = frame["prompt"]

    handle_raw = None
    handle_source = None
    found = locate_handle(frame, rgb)
    if found is not None:
        aim = np.asarray(found["aim"], dtype=float).reshape(3)
        handle_source = found.get("source")
        handle_raw = found.get("raw")
        RESULT["handle_source"] = handle_source
        log("knob aim %s (source %s, %s m base radius)"
            % (np.round(aim, 3), handle_source,
               "n/a" if horizontal_radius(base, aim) is None
               else "%.3f" % horizontal_radius(base, aim)))
    else:
        log("no knob localized in the initial view; the drawer front is the aim")
        aim = face_point(frame)
    if aim is None:
        log("no aim available; ending without motion")
        return

    arm = preferred_arm(base, aim)
    plans = lattice(frame, aim, arm, 0.0, handle_source)
    base = approach(base, aim, probe=lambda: probe_plan(plans[0]), tag="nav")
    RESULT["radius_m"] = horizontal_radius(base, aim)
    log("approach done after %d base call(s); reach_ok=%s, aim at a %s m radius"
        % (int(RESULT["nav_calls"]), RESULT["reach_ok"],
           None if RESULT["radius_m"] is None else "%.3f" % RESULT["radius_m"]))

    rgb, _depth = observe()
    bxy = base_xyz()
    fresh = relocalize(frame, bxy)
    if fresh is not frame:
        frame = fresh
        prompt = frame["prompt"]
    found = locate_handle(frame, rgb) if rgb is not None else None
    if found is not None:
        measured = np.asarray(found["aim"], dtype=float).reshape(3)
        delta = float(np.linalg.norm(measured - aim))
        if delta <= 0.060:
            aim = 0.5 * (aim + measured)
            log("knob re-measured %s (%.3f m from the parked estimate); using the "
                "midpoint %s" % (np.round(measured, 3), delta, np.round(aim, 3)))
        else:
            aim = measured
            log("knob re-measured %s (%.3f m from the parked estimate); using the "
                "closer estimate" % (np.round(measured, 3), delta))
        handle_source = found.get("source")
        RESULT["handle_source"] = handle_source
        if found.get("raw") is not None:
            handle_raw = found["raw"]
    else:
        log("knob not re-measured from the new standoff; keeping %s"
            % np.round(aim, 3))

    ladder = ladder_entries(frame, aim, handle_source, arm)
    if not ladder:
        log("no grip plan could be built; ending")
        RESULT["notes"].append("no plan")
        return
    log("seat ladder: %d measured plans, the first %d are distinct lateral "
        "offsets of the aim" % (len(ladder), len(GEO_LATERAL_M)))

    baseline = measure_front(frame, prompt, bxy)
    if baseline is None:
        log("front-plane baseline unavailable; measured travel will stay 0")
    else:
        log("front-plane baseline %.3f m" % baseline)

    tried = []
    for round_index in range(MAX_ROUNDS):
        if not motion_ok() or elapsed() > T_SEAT_END:
            break
        tag = "round%d" % (round_index + 1)
        ROUND_ID[0] = int(round_index + 1)
        raw_now = handle_raw
        if raw_now is None and frame.get("raw") is not None:
            # no knob capture: a compact drawer-front patch is the same kind of
            # contact surface, a wide panel cloud is not worth a face probe
            panel_raw = frame["raw"]
            try:
                span = float(np.max(np.ptp(np.asarray(panel_raw.get("pts"),
                                                      dtype=float), axis=0)))
            except Exception:
                span = float("inf")
            if span <= 0.15:
                raw_now = panel_raw
                log("%s: no knob capture; the compact %.3f m drawer-front patch "
                    "is the ladder surface" % (tag, span))
        acted = 0
        if USE_CANDIDATE and raw_now is not None:
            acted += candidate_grip_round(raw_now, frame, prompt, baseline, bxy,
                                          base, arm, tried, tag)
        elif not USE_CANDIDATE:
            log("%s: this program plans every probe from measured geometry"
                % tag)
        else:
            log("%s: no recorded get_object_pose capture for the generated tool; "
                "the geometric ladder drives this round" % tag)
        log("%s: %d ladder probe(s) acted on; the measured geometric ladder "
            "continues" % (tag, int(acted)))
        remaining = int(GEO_PROBES_PER_ROUND)
        if motion_ok() and elapsed() <= T_SEAT_END:
            entries = ladder_entries(frame, aim, handle_source, arm)
            grip_round(entries, frame, prompt, baseline, bxy, tried,
                       tag + "-geo", remaining)
        if float(RESULT["measured_m"]) >= OPEN_TARGET_M:
            log("measured travel %.3f m reached the open target"
                % float(RESULT["measured_m"]))
            break
        if not motion_ok() or elapsed() > T_SEAT_END:
            break
        call(tag + "-reopen", open_gripper, arm)
        rgb, _depth = observe()
        fresh = relocalize(frame, base_xyz())
        if fresh is not frame:
            frame = fresh
            prompt = frame["prompt"]
        found = locate_handle(frame, rgb) if rgb is not None else None
        if found is not None:
            aim = np.asarray(found["aim"], dtype=float).reshape(3)
            handle_source = found.get("source")
            RESULT["handle_source"] = handle_source
            if found.get("raw") is not None:
                handle_raw = found["raw"]
            log("knob re-measured at %s (source %s) after %d round(s)"
                % (np.round(aim, 3), handle_source, round_index + 1))
        base = base_frame()

    RESULT["opened_m"] = float(RESULT["measured_m"])
    log("RESULT %s" % RESULT)


def run_task(public, tools):
    """Entry point: bind the episode interfaces and run the drawer policy."""
    global T0
    API[0] = public
    TOOLS[0] = tools
    T0 = time.time()
    HALT[0] = False
    SOLVED.clear()
    REJECTED.clear()
    IK_BUDGET[0] = 18
    MOVE_BUDGET[0] = 26
    CART_BUDGET[0] = 12
    CART_ROUND[0] = 0
    CART_ROUND[1] = 0
    ROUND_ID[0] = 0
    RESULT.update({"opened_m": 0.0, "measured_m": 0.0, "commanded_m": 0.0,
                   "attempts": 0, "measurements": 0, "handle_source": None,
                   "nav_calls": 0, "radius_m": None, "reach_ok": False,
                   "tilt_deg": None})
    RESULT["notes"] = []
    try:
        run()
    except Exception:  # never let a policy error fail the episode outright
        log("policy raised:\n%s" % traceback.format_exc())
        RESULT["notes"].append("exception")
    finally:
        RESULT["seconds"] = round(elapsed(), 2)
        log("END %s" % RESULT)
    return dict(RESULT)

```

## trace_sources

[{"execution_id": "75fd57b9d7eee703d7eef664892d9e114d1f6ccd70fcec234f2f56e938464c66", "view_program_id": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "source_program_hash": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "record_id": "global:T01", "source_query": {"source": "sample:137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c"}}, {"execution_id": "d517ac7578801df2cfd1996067f62167b4504062cf1b3b19f51b0592bf7c5afc", "view_program_id": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "source_program_hash": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "record_id": "global:T02", "source_query": {"source": "sample:137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c"}}, {"execution_id": "91d69f3d2f79a8a8f9a8b39e40b48e5be46cced7ff5bd04642355f315cfbdd53", "view_program_id": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "source_program_hash": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "record_id": "global:T03", "source_query": {"source": "sample:18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317"}}, {"execution_id": "b038947b642e8c039de748b91ba984bf043959786917bb7903ab582f038b4b8a", "view_program_id": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "source_program_hash": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "record_id": "global:T04", "source_query": {"source": "sample:437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3"}}, {"execution_id": "e1d1ecc8ab1446c1b3164e325dbb55c9a8dcb55c043c5b662dd267503fc79010", "view_program_id": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "source_program_hash": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "record_id": "global:T05", "source_query": {"source": "sample:437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3"}}, {"execution_id": "5d252034dfc9be1f3eb86f97741f5d36d4f1a52260a26ea428d2d0b9381ced02", "view_program_id": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "source_program_hash": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "record_id": "global:T06", "source_query": {"source": "sample:18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317"}}, {"execution_id": "b9e0833dc44b3cd5fe369817e9971d7107796bedbddbe1b37d0c47e504b1da9b", "view_program_id": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "source_program_hash": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "record_id": "global:T07", "source_query": {"source": "sample:137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c"}}, {"execution_id": "edf90a3a665d7cb43c8f150fa3c6fd96fcf38f6a4525874c23a7922d093727c3", "view_program_id": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "source_program_hash": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "record_id": "global:T08", "source_query": {"source": "sample:18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317"}}, {"execution_id": "2ecefcbe0fd02121ec5fb14077759ad1ca0094c558be77e4e05cea319d2239ae", "view_program_id": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "source_program_hash": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "record_id": "global:T09", "source_query": {"source": "sample:18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317"}}, {"execution_id": "c37d6b76e1080d1194da6d3d0a3762389a6860037b874a34ad525f87940fcfa8", "view_program_id": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "source_program_hash": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "record_id": "global:T10", "source_query": {"source": "sample:437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3"}}, {"execution_id": "cb0130ea8563af5517d6847c4065dc44fa972634aed2ac6b4b44c201c6c1f44f", "view_program_id": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "source_program_hash": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "record_id": "global:T11", "source_query": {"source": "sample:437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3"}}, {"execution_id": "877519b591f59458b3b78e3c4d15d4754afc26a2563f495269af654bdfd07c86", "view_program_id": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "source_program_hash": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "record_id": "global:T12", "source_query": {"source": "sample:137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c"}}, {"execution_id": "959011bad6306bfcba2a3ac0f3abbb0cbeafc21853cda2989f3cdae7dc631393", "view_program_id": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "source_program_hash": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "record_id": "global:T13", "source_query": {"source": "sample:137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c"}}, {"execution_id": "a59cd7d03ea2191a20a7e1ee327337237f9f931908bbb39914e33ab793b6f32c", "view_program_id": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "source_program_hash": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "record_id": "global:T14", "source_query": {"source": "sample:137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c"}}, {"execution_id": "5ccc94d8f2e66f87ee2babcef54c0eea46cc9ee173007418d252e007e6bbd37e", "view_program_id": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "source_program_hash": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "record_id": "global:T15", "source_query": {"source": "sample:437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3"}}, {"execution_id": "6f89437b215ff7d0aa18ff942b8caad0b9963c31b274baa0c79745179c54947b", "view_program_id": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "source_program_hash": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "record_id": "global:T16", "source_query": {"source": "sample:437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3"}}, {"execution_id": "e137434d199db302ef45237a3cfcef9006f81c19d30cd07aa465e2cd71560012", "view_program_id": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "source_program_hash": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "record_id": "global:T17", "source_query": {"source": "sample:18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317"}}, {"execution_id": "be2c177de87b57358ae7da0dbae7ac9746bb39a55639e1bf62e41e508d3778a8", "view_program_id": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "source_program_hash": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "record_id": "global:T18", "source_query": {"source": "sample:18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317"}}, {"execution_id": "2c4c607dc2b78f63fcd20647fd199a5e2e40109bbbfd2b3854ce8a70202fba60", "view_program_id": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "source_program_hash": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "record_id": "global:T19", "source_query": {"source": "sample:18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317"}}, {"execution_id": "c9f2e1fefc1639a3a052493536d0f3db71b94ea3c3a22f6b48f9017386a8a5a3", "view_program_id": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "source_program_hash": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "record_id": "global:T20", "source_query": {"source": "sample:437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3"}}, {"execution_id": "a422c67f954f6eb5c8fdd62dc799f63fe502b554f8572ca290818ed481f3fe6c", "view_program_id": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "source_program_hash": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "record_id": "global:T21", "source_query": {"source": "sample:437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3"}}, {"execution_id": "5e531007e584192c84e6221bcd164907f238d89218d9f2844e30b69755cbd0e8", "view_program_id": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "source_program_hash": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "record_id": "global:T22", "source_query": {"source": "sample:137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c"}}, {"execution_id": "ba7e25b9e1baac180181b879469ce70ff57e92f1177dbeb3ee2a42c02db0fe97", "view_program_id": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "source_program_hash": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "record_id": "global:T23", "source_query": {"source": "sample:137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c"}}, {"execution_id": "4d090895b05c4201d9809c2ad79b7ebf7c34af5a61db900777eb3af9c32f8bf1", "view_program_id": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "source_program_hash": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "record_id": "global:T24", "source_query": {"source": "sample:18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317"}}, {"execution_id": "38d00449fa9c1e7214f3be0e49bd1b5c0aa0126049b901f076a1e650698a2110", "view_program_id": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "source_program_hash": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "record_id": "global:T25", "source_query": {"source": "sample:137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c"}}, {"execution_id": "ce624622713e949ceca53547b25f09a92dc9a52798bd2b06f66c2ffb1924d680", "view_program_id": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "source_program_hash": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "record_id": "global:T26", "source_query": {"source": "sample:437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3"}}, {"execution_id": "4809d976d79678d655b004043ff643c78021dc4fd9f5b12b7b3092f63d0e563f", "view_program_id": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "source_program_hash": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "record_id": "global:T27", "source_query": {"source": "sample:18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317"}}, {"execution_id": "eeebc39f8257106634a29e705de3cd27339fa743f62ba7bce471c3112553998b", "view_program_id": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "source_program_hash": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "record_id": "global:T28", "source_query": {"source": "sample:137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c"}}, {"execution_id": "d26d26e792a02f35fa25d5bcae672fab3daf9a013292f0bd8bc76421807734eb", "view_program_id": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "source_program_hash": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "record_id": "global:T29", "source_query": {"source": "sample:437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3"}}, {"execution_id": "dec710b1f984ddc83a7ff623c385a012b76b78ffbbf5640cbf15f3a2499d5f6b", "view_program_id": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "source_program_hash": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "record_id": "global:T30", "source_query": {"source": "sample:437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3"}}, {"execution_id": "4e586cde28ef7ed0c547bc6e17f144bc4fd351e751334ac377fca5c9df775b3b", "view_program_id": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "source_program_hash": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "record_id": "global:T31", "source_query": {"source": "sample:137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c"}}, {"execution_id": "739f86077d32cf354d2f77ac420a1ac3248389a5b7102c709e8273c78eb1b5ef", "view_program_id": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "source_program_hash": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "record_id": "global:T32", "source_query": {"source": "sample:437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3"}}, {"execution_id": "6381e11992dcc494ae94a95813379bce52e430bd15a24d4f06a513cfcc3de9ef", "view_program_id": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "source_program_hash": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "record_id": "global:T33", "source_query": {"source": "sample:18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317"}}, {"execution_id": "ad99e4dc04f8021b5902210799997dee998e8ac4f213cbaaed13f71a11667ede", "view_program_id": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "source_program_hash": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "record_id": "global:T34", "source_query": {"source": "sample:137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c"}}, {"execution_id": "ae6ad393e672ea17825beb2f7be771fa490fb274917ac88279195aaa6ead480b", "view_program_id": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "source_program_hash": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "record_id": "global:T35", "source_query": {"source": "sample:18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317"}}, {"execution_id": "32c51d0418e30827eaeec35419d0335e9c435fd9d725c2fad768e89306b0e0f9", "view_program_id": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "source_program_hash": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "record_id": "global:T36", "source_query": {"source": "sample:18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317"}}]

## sampled_programs

[{"source_program_hash": "137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "record_ids": ["global:T01", "global:T02", "global:T07", "global:T12", "global:T13", "global:T14", "global:T22", "global:T23", "global:T25", "global:T28", "global:T31", "global:T34"], "execution_ids": ["75fd57b9d7eee703d7eef664892d9e114d1f6ccd70fcec234f2f56e938464c66", "d517ac7578801df2cfd1996067f62167b4504062cf1b3b19f51b0592bf7c5afc", "b9e0833dc44b3cd5fe369817e9971d7107796bedbddbe1b37d0c47e504b1da9b", "877519b591f59458b3b78e3c4d15d4754afc26a2563f495269af654bdfd07c86", "959011bad6306bfcba2a3ac0f3abbb0cbeafc21853cda2989f3cdae7dc631393", "a59cd7d03ea2191a20a7e1ee327337237f9f931908bbb39914e33ab793b6f32c", "5e531007e584192c84e6221bcd164907f238d89218d9f2844e30b69755cbd0e8", "ba7e25b9e1baac180181b879469ce70ff57e92f1177dbeb3ee2a42c02db0fe97", "38d00449fa9c1e7214f3be0e49bd1b5c0aa0126049b901f076a1e650698a2110", "eeebc39f8257106634a29e705de3cd27339fa743f62ba7bce471c3112553998b", "4e586cde28ef7ed0c547bc6e17f144bc4fd351e751334ac377fca5c9df775b3b", "ad99e4dc04f8021b5902210799997dee998e8ac4f213cbaaed13f71a11667ede"], "view_program_ids": ["137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c"], "source_query": {"source": "sample:137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c"}}, {"source_program_hash": "18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "record_ids": ["global:T03", "global:T06", "global:T08", "global:T09", "global:T17", "global:T18", "global:T19", "global:T24", "global:T27", "global:T33", "global:T35", "global:T36"], "execution_ids": ["91d69f3d2f79a8a8f9a8b39e40b48e5be46cced7ff5bd04642355f315cfbdd53", "5d252034dfc9be1f3eb86f97741f5d36d4f1a52260a26ea428d2d0b9381ced02", "edf90a3a665d7cb43c8f150fa3c6fd96fcf38f6a4525874c23a7922d093727c3", "2ecefcbe0fd02121ec5fb14077759ad1ca0094c558be77e4e05cea319d2239ae", "e137434d199db302ef45237a3cfcef9006f81c19d30cd07aa465e2cd71560012", "be2c177de87b57358ae7da0dbae7ac9746bb39a55639e1bf62e41e508d3778a8", "2c4c607dc2b78f63fcd20647fd199a5e2e40109bbbfd2b3854ce8a70202fba60", "4d090895b05c4201d9809c2ad79b7ebf7c34af5a61db900777eb3af9c32f8bf1", "4809d976d79678d655b004043ff643c78021dc4fd9f5b12b7b3092f63d0e563f", "6381e11992dcc494ae94a95813379bce52e430bd15a24d4f06a513cfcc3de9ef", "ae6ad393e672ea17825beb2f7be771fa490fb274917ac88279195aaa6ead480b", "32c51d0418e30827eaeec35419d0335e9c435fd9d725c2fad768e89306b0e0f9"], "view_program_ids": ["18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317"], "source_query": {"source": "sample:18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317"}}, {"source_program_hash": "437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3", "record_ids": ["global:T04", "global:T05", "global:T10", "global:T11", "global:T15", "global:T16", "global:T20", "global:T21", "global:T26", "global:T29", "global:T30", "global:T32"], "execution_ids": ["b038947b642e8c039de748b91ba984bf043959786917bb7903ab582f038b4b8a", "e1d1ecc8ab1446c1b3164e325dbb55c9a8dcb55c043c5b662dd267503fc79010", "c37d6b76e1080d1194da6d3d0a3762389a6860037b874a34ad525f87940fcfa8", "cb0130ea8563af5517d6847c4065dc44fa972634aed2ac6b4b44c201c6c1f44f", "5ccc94d8f2e66f87ee2babcef54c0eea46cc9ee173007418d252e007e6bbd37e", "6f89437b215ff7d0aa18ff942b8caad0b9963c31b274baa0c79745179c54947b", "c9f2e1fefc1639a3a052493536d0f3db71b94ea3c3a22f6b48f9017386a8a5a3", "a422c67f954f6eb5c8fdd62dc799f63fe502b554f8572ca290818ed481f3fe6c", "ce624622713e949ceca53547b25f09a92dc9a52798bd2b06f66c2ffb1924d680", "d26d26e792a02f35fa25d5bcae672fab3daf9a013292f0bd8bc76421807734eb", "dec710b1f984ddc83a7ff623c385a012b76b78ffbbf5640cbf15f3a2499d5f6b", "739f86077d32cf354d2f77ac420a1ac3248389a5b7102c709e8273c78eb1b5ef"], "view_program_ids": ["437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3"], "source_query": {"source": "sample:437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3"}}]

## Available materials

{"available_sections": ["analysis_summary", "candidate_associations", "candidate_contracts", "coordinate_definitions", "deliverables", "feedback", "incumbent_sample_coverage", "objective", "pool_notes", "problem_summaries", "program", "program_results", "program_source", "record_binding", "record_summary", "results", "sampled_programs", "tools", "trace_sources"], "sources": ["incumbent", "program:policy.py", "runtime:ours_public_api.py", "runtime:prepare_6e7b7cb564985750742f8c69f93c20b2db2fac8afffaeab5566ee64c5593ccac.py", "runtime:prepare_80fb1a1488e3e5b7d768e6c124d3a6913cc656adfc63fa52a0c9ebf27b942b24.py", "runtime:prepare_d6b64bc65af4b82dc2d6ff247dff67602dab5a0915b5e09384a3c22de0ef4e4e.py", "runtime:prepare_db8eb5de9c50a8228bc029d71ff038de470a435b922f4e8ea7b66e6ecc5adc2b.py", "runtime:public_codec.py", "runtime:runtime.py", "runtime:tool_6e7b7cb564985750742f8c69f93c20b2db2fac8afffaeab5566ee64c5593ccac.py", "runtime:tool_80fb1a1488e3e5b7d768e6c124d3a6913cc656adfc63fa52a0c9ebf27b942b24.py", "runtime:tool_d6b64bc65af4b82dc2d6ff247dff67602dab5a0915b5e09384a3c22de0ef4e4e.py", "runtime:tool_db8eb5de9c50a8228bc029d71ff038de470a435b922f4e8ea7b66e6ecc5adc2b.py", "runtime:validation.py", "trial_w04_p01", "trial_w03_p01", "trial_w01_p01", "trial_w02_p01", "trial_w05_p01", "sample:137ef6eae277f105639f7d9fa4fefcc52cd0e0fe5262c5bf4031ddd91a41634c", "sample:18c77e1636847c1d9b7a782bb008a7619cd94ac8f8ff3fe293d5b755ae132317", "sample:437ce8983f607ad39c19b1f7962fdcbd4b863827bef9691b52776e2c75cea0c3"], "query_types": ["sections", "tools", "records", "source"]}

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

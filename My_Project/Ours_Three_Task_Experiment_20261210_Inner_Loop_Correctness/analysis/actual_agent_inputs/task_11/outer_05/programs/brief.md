# A4 stage brief

Source version: 447a9471159137a4c146a78012db1aaf2d1a947a4bf555a1eb0f830b9bb9f34a

Evaluation version: None

Registered content paths and diagnostic file locations are workspace relative, including inputs/. Recorded path strings inside public observations are data, not read grants. Case api=None for A3; A12 can resolve its own authorized references.

## objective

{"task": "Pull open the drawer of the white bedside table.", "problem": null, "target": null}

## program

{"entry": {"program_id": "f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44", "file": "inputs/programs/f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44/policy.py", "inherited_aliases": {}}, "functions": [{"name": "_blank_result", "line": 151}, {"name": "log", "line": 260}, {"name": "elapsed", "line": 264}, {"name": "reset", "line": 268}, {"name": "bind", "line": 284}, {"name": "call", "line": 316}, {"name": "vec", "line": 337}, {"name": "as_point3", "line": 351}, {"name": "base_frame", "line": 363}, {"name": "base_xyz", "line": 380}, {"name": "tcp_now", "line": 385}, {"name": "fingers", "line": 396}, {"name": "arm_joints", "line": 407}, {"name": "cloud_of", "line": 417}, {"name": "pose_cloud", "line": 439}, {"name": "masked_cloud", "line": 445}, {"name": "front_frame", "line": 450}, {"name": "locate_panel", "line": 508}, {"name": "band_face", "line": 542}, {"name": "inside_panel", "line": 562}, {"name": "measured_face", "line": 573}, {"name": "molmo_point", "line": 602}, {"name": "box_mask", "line": 622}, {"name": "point_masks", "line": 633}, {"name": "_accept_candidate", "line": 660}, {"name": "knob_candidates", "line": 674}, {"name": "molmo_candidates", "line": 686}, {"name": "locate_knob", "line": 714}, {"name": "quat_wxyz_from_axes", "line": 742}, {"name": "other_arm", "line": 754}, {"name": "wrap_angle", "line": 758}, {"name": "horizontal_radius", "line": 762}, {"name": "planar_geometry", "line": 770}, {"name": "face_point", "line": 785}, {"name": "clock_out", "line": 797}, {"name": "motion_ok", "line": 801}, {"name": "contact_plan", "line": 805}, {"name": "tcp_residual", "line": 825}, {"name": "ik_key", "line": 834}, {"name": "ik_solve", "line": 841}, {"name": "joint_step", "line": 878}, {"name": "go_to", "line": 930}, {"name": "base_lateral_axis", "line": 949}, {"name": "shift_base", "line": 964}, {"name": "probe_seat", "line": 1041}, {"name": "approach", "line": 1058}, {"name": "seat", "line": 1161}, {"name": "same_surface", "line": 1206}, {"name": "measure_front", "line": 1226}, {"name": "pull", "line": 1238}, {"name": "observe", "line": 1320}, {"name": "relocalize", "line": 1335}, {"name": "seat_depth", "line": 1356}, {"name": "_run", "line": 1369}, {"name": "run_task", "line": 1588}], "inherited_aliases": {}}

## record_binding

{"packet_id": "65a76d9b3e0b62302a2c33d64c08b7fe1d87c530fc8e1e9cd3d1fbc80d6da263", "snapshot_id": "cf915c0910385818db71ba0f291f4ba02f599957d859337f2180dda6951246ef", "scope": "global", "root": "inputs/rebuffer/global/", "manifest_sha256": "905badc856395bad66a79d13f1ff9b03787563ecdfc87a5b4467568789d93ef2"}

## record_summary

{"packet_id": "65a76d9b3e0b62302a2c33d64c08b7fe1d87c530fc8e1e9cd3d1fbc80d6da263", "snapshot_id": "cf915c0910385818db71ba0f291f4ba02f599957d859337f2180dda6951246ef", "scope": "global", "schema_version": "ours-public-execution-v4-public-context", "layout_revision": "ours-three-level-records-v3-audit", "summary_revision": "program-usage-cohort-provenance-v1", "source_waves": ["3b2ad2160bdf93b99a81e2dd00d07adf995fa55bb2557255f8b9e31ae4120737", "6824b1b5066835a53fb91bd10cdd72484078e07b751b671711efce57b3b75f87", "d1aad31f35f91044e2baa937e3234f6e0cc4ddc7857e100f02b515de47f6cf87"], "selected_execution_set_id": "62f7631bb0f517b715e89a59863425393cd2c94f26ef8cfe5e207b6c73feaefa", "sampled_records": {"denominator": 36, "executions": 36, "mean_progress": 0.6388888888888888, "mean_progress_exact": "23/36", "progress_missing_n": 0, "progress_present_n": 36, "success_n": 23, "task_outcomes": {"failure": 13, "success": 23}}, "history_records": {"coverage": "recent three waves, deduplicated by execution_id", "denominator": 132, "executions": 132, "mean_progress": 0.5681818181818182, "mean_progress_exact": "25/44", "progress_missing_n": 0, "progress_present_n": 132, "success_n": 75, "task_outcomes": {"failure": 57, "success": 75}}, "official_cohorts": [{"programs": [{"denominator": 12, "executions": 12, "fresh_execution_n": 0, "mean_progress": 0.5, "mean_progress_exact": "1/2", "program_id": "2a54718a5f98239e20d2fd3a3699cc3a06436f5382389c1bcfec9c00598b5d71", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 12, "success_n": 6, "task_outcomes": {"failure": 6, "success": 6}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.75, "mean_progress_exact": "3/4", "program_id": "3f8df91da06c2be206fc29515f09f022a2dd5e5919544b6248525efc401d5c45", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 9, "task_outcomes": {"failure": 3, "success": 9}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.8333333333333334, "mean_progress_exact": "5/6", "program_id": "a2b4127b78afba41766fa5780215c28786e369821491269014939d6f6fd3e7ab", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 10, "task_outcomes": {"failure": 2, "success": 10}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.3333333333333333, "mean_progress_exact": "1/3", "program_id": "c1bd5ee82a3fff926ebf58edb09a07bd41d870f12d5851c2e7a1b2c29b56ee44", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 4, "task_outcomes": {"failure": 8, "success": 4}}], "wave_id": "3b2ad2160bdf93b99a81e2dd00d07adf995fa55bb2557255f8b9e31ae4120737"}, {"programs": [{"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.25, "mean_progress_exact": "1/4", "program_id": "224f9ff4d09660bbd558b1f46f9f819c9b3eabaa93a8976e248e58245d4ba2c9", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 3, "task_outcomes": {"failure": 9, "success": 3}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.6666666666666666, "mean_progress_exact": "2/3", "program_id": "2e5bfd404a9b21b50170c9d4a8e171873f0da3980ce6e2cad678771670947752", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 8, "task_outcomes": {"failure": 4, "success": 8}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.0, "mean_progress_exact": "0", "program_id": "7597a7210051c4c27f281001bd6833be2704cd7563461c270d3ab629bf5db620", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 0, "task_outcomes": {"failure": 12}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 0, "mean_progress": 0.8333333333333334, "mean_progress_exact": "5/6", "program_id": "a2b4127b78afba41766fa5780215c28786e369821491269014939d6f6fd3e7ab", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 12, "success_n": 10, "task_outcomes": {"failure": 2, "success": 10}}], "wave_id": "6824b1b5066835a53fb91bd10cdd72484078e07b751b671711efce57b3b75f87"}, {"programs": [{"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.6666666666666666, "mean_progress_exact": "2/3", "program_id": "2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 8, "task_outcomes": {"failure": 4, "success": 8}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 0, "mean_progress": 0.8333333333333334, "mean_progress_exact": "5/6", "program_id": "a2b4127b78afba41766fa5780215c28786e369821491269014939d6f6fd3e7ab", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 12, "success_n": 10, "task_outcomes": {"failure": 2, "success": 10}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.6666666666666666, "mean_progress_exact": "2/3", "program_id": "db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 8, "task_outcomes": {"failure": 4, "success": 8}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.8333333333333334, "mean_progress_exact": "5/6", "program_id": "f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 10, "task_outcomes": {"failure": 2, "success": 10}}, {"denominator": 12, "executions": 12, "fresh_execution_n": 12, "mean_progress": 0.75, "mean_progress_exact": "3/4", "program_id": "f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85", "progress_missing_n": 0, "progress_present_n": 12, "reused_execution_n": 0, "success_n": 9, "task_outcomes": {"failure": 3, "success": 9}}], "wave_id": "d1aad31f35f91044e2baa937e3234f6e0cc4ddc7857e100f02b515de47f6cf87"}], "sampled_program_statistics": [{"coverage": "selected sample only", "executions": 10, "generated_tool_calls": 0, "record_ids": ["global:T01", "global:T06", "global:T13", "global:T14", "global:T18", "global:T21", "global:T26", "global:T27", "global:T30", "global:T35"], "source_program_hash": "2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0", "tools": [], "view_program_ids": ["2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0"]}, {"coverage": "selected sample only", "executions": 9, "generated_tool_calls": 0, "record_ids": ["global:T02", "global:T03", "global:T11", "global:T12", "global:T19", "global:T20", "global:T24", "global:T28", "global:T31"], "source_program_hash": "db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d", "tools": [], "view_program_ids": ["db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d"]}, {"coverage": "selected sample only", "executions": 8, "generated_tool_calls": 0, "record_ids": ["global:T04", "global:T05", "global:T10", "global:T15", "global:T17", "global:T29", "global:T33", "global:T36"], "source_program_hash": "f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44", "tools": [], "view_program_ids": ["f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44"]}, {"coverage": "selected sample only", "executions": 9, "generated_tool_calls": 0, "record_ids": ["global:T07", "global:T08", "global:T09", "global:T16", "global:T22", "global:T23", "global:T25", "global:T32", "global:T34"], "source_program_hash": "f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85", "tools": [], "view_program_ids": ["f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85"]}], "coverage": "Selected traces only; absence from this sample does not establish absence of calls.", "structure": "L1 batch facts; L2 traces/fragments/statistics; L3 explicit registered assets.", "statistics_query": {"records": ["global:statistics"]}}

## incumbent_sample_coverage

{"source_program_hash": "f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44", "status": "sampled"}

## analysis_summary

{"integration_note": "Zero problems, reassessed against the new in-sample evidence rather than copied. Pool is unchanged (previous_maintenance delta empty, PUBLISHED) and program_results are identical to the last round, but incumbent_sample_coverage is now 'sampled': 8 of the incumbent f0222028 traces (T04, T05, T10, T15, T17, T29, T33, T36; seeds 8,11,2,6,10,7,5,12). Failures are T04 (seed 8, progress 0.0) and T10 (seed 2, progress 0.0); the other six reach 1.0, so this seed split is program-specific, not seed-universal.\n\n1) Supported integration repair; existing capability is sufficient (A4). The earliest unmet condition in the incumbent traces is seat/probe feasibility, not perception. All 8 traces raise 'left arm+lift IK failed after 20 deterministic starts' from solve_ik during seat probing, including the six successes (per-trace counts: T05 x7, T10 x4, T04 x3, T17 x3, T15 x2, T29 x1, T36 x1, T33 x0; residual 0.020-0.053 m, 12-31 deg orientation error). In T04 the accepted seat then closed (close_gripper True, check_object_in_hand True on repeated reads) with shallow two-sided pads (finger angles 0.0081/0.0097 rad), and three move_to_joint_positions calls toward the pull target returned False; the TCP advanced about 0.037 m and stalled, and the same_surface-gated measure_front never credited travel, so measured front travel stayed 0. This is probe-candidate diversity plus commit gating inside the editable policy, not a missing reusable capability: solve_ik is a cheap, honest, read-only oracle that is already called at exactly that decision point, so an offline reachability predictor would be strictly dominated by calling it. A4 items, in order: (i) gate seat commits on solver residual/orientation before further probing, and vary approach orientation as well as depth (not the near-horizontal quaternion at a new depth); (ii) after move_to_joint_positions returns False in the pull loop, re-seat or re-grip instead of re-issuing the same joint target, and gate later probes on the joint residual from get_current_joint_positions; (iii) log the raw front percentile each pull so a same_surface rejection cannot silently zero the credited travel; (iv) in the weak program 7597a721, filter the label inventory to panel-like masks (>=100 points, 0.02-0.08 m thickness) before any aim update.\n\n2) Capability gap blocked by specified input/evaluation evidence. Both remaining candidate decisions (which seat will survive the pull; keep pulling vs re-grip) need per-episode drawer articulation as independent truth. The record package has none: effects are empty, state_before/state_after carry robot joints, base, TCP and gripper state only. scene_entity_binding and scene_entity_names are null, so reference profiles opening_distance_from_closed, surface_bounds and historical_ik have no selector, and the published historical_ik assets are absent. The scene asset names one PhysicsPrismaticJoint_up (axis Y, limits -0.3..0, driven) on E_drawer_4 of the GULLABERG table, but that is authored scene geometry, not per-capture opening, and any front-displacement metric computed from the same public point cloud the candidate consumes is not independent.\n\nThis does not establish that the tool pool is sufficient; it states that no defensible offline objective exists for this round. Re-propose when an authorized per-case articulation or reach/IK evidence path (or a bound scene entity for opening_distance_from_closed) exists; then reach-gated seat selection and grip-retention become independently scorable.", "kind": "agent_judgment", "manifest_identity": "115dc2494521b7a192ded77bf348fb12bf6b50596f911cc43da798169bced8df", "problem_count": 0, "problem_ids": [], "source_file": "outputs/submission/problems.json", "source_stage": "outer_05/analysis"}

## candidate_associations

[]

## pool_notes

{}

## program_results

{"a2b4127b78afba41766fa5780215c28786e369821491269014939d6f6fd3e7ab": {"executions": 12, "outcomes": {"success": 10, "failure": 2}}, "2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0": {"executions": 12, "outcomes": {"success": 8, "failure": 4}}, "f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85": {"executions": 12, "outcomes": {"failure": 3, "success": 9}}, "db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d": {"executions": 12, "outcomes": {"failure": 4, "success": 8}}, "f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44": {"executions": 12, "outcomes": {"failure": 2, "success": 10}}}

## problem_summaries

[]

## candidate_contracts

[]

## coordinate_definitions

{"lift2_tcp": {"axes": {"+X": "approach", "+Y": "gripper opening/closing", "+Z": "binormal"}, "links": {"0": "left_gripper_center", "1": "right_gripper_center"}, "origin": "gripper_center", "pregrasp": {"orientation": "same as grasp", "position": "p_pregrasp = p_grasp - distance_m * R[:, 0]"}, "robot": "ARX Lift2", "rotation": "R maps TCP-local vectors to the reference frame declared by the interface.", "scope": "Lift2 physical TCP only; not raw grasp-model, camera or robot-base axes."}}

## tools

[{"alias": "check_object_in_hand", "version": "lift2.check_object_in_hand@1", "signature": "(arm: 'int' = 0) -> 'bool'", "purpose": "Return whether the selected gripper is commanded closed and has runtime retention bookkeeping or currently detected contact with a task object on at least one finger. The formal grasp_object path creates no retention attachment. True does not verify semantic identity, bilateral contact, stable holding or successful lifting; False means the reported condition is absent, not proof of an empty hand.", "locked": true, "side_effect": "read", "interface": {"returns": "bool: requires a closed gripper command and either runtime retention bookkeeping or currently detected contact between at least one finger and a task object. The formal grasp_object path creates no retention attachment. True does not verify stable holding, bilateral contact, semantic identity or object elevation; False is absence of the reported condition, not proof of an empty hand."}, "dependencies": ["contact_state"], "contract_query": {"tools": ["check_object_in_hand"]}}, {"alias": "close_gripper", "version": "lift2.close_gripper@1", "signature": "(arm: 'int' = 0) -> 'bool'", "purpose": "Command the selected gripper closed. Return True when current contact with a task object is detected or both fingers reach the empty closed position. This does not prove bilateral contact, stable holding or target identity. False means neither condition was observed; the close command remains active. Verify grasp retention during subsequent motion using public feedback.", "locked": true, "side_effect": "robot_motion", "interface": {"arm_default": 0, "maximum_steps": 32, "returns": "bool; true when current contact with a task object is detected or both fingers reach the empty closed position; does not prove bilateral contact, stable holding or target identity. False means neither condition was observed; the close command remains active"}, "dependencies": ["gripper"], "contract_query": {"tools": ["close_gripper"]}}, {"alias": "find_object_base_rotate", "version": "lift2.find_object_base_rotate@1", "signature": "(object_name: 'str') -> 'bool'", "purpose": "Search up to five base headings for a SAM3 text-prompt detection with score >0.1, stopping at the first reported detection. May reuse a positive or negative cached result within 0.03 m/5 degrees of the cached base pose without scanning. True is a model detection, not verified identity; False does not prove the object is absent.", "locked": true, "side_effect": "robot_motion", "interface": {"cache": "reuse positive or negative result while base translation is within 0.03 m and yaw within 5 degrees", "heading_offsets_degrees": [0, 72, 144, -144, -72], "returns": "bool for a SAM3 detection above the threshold, possibly cached; not verified semantic identity. False does not prove absence outside the scanned views or after scene changes.", "rotation_angular_speed_radians_per_second": 1.2, "sam_score_threshold": "strictly greater than 0.1", "scan_count": 5, "tracking_max_steps": "angular path length plus 12 settling steps, minimum 20"}, "dependencies": ["base_motion", "camera", "perception"], "contract_query": {"tools": ["find_object_base_rotate"]}}, {"alias": "get_current_eef_pose", "version": "lift2.get_current_eef_pose@1", "signature": "(arm: 'int' = 0) -> 'tuple[np.ndarray, np.ndarray]'", "purpose": "Return selected TCP world XYZ and XYZW quaternion.", "locked": true, "side_effect": "read", "interface": {"coordinate_ref": "lift2_tcp", "frame": "world", "quaternion": "xyzw", "reference_point": "gripper_center", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["tcp_state"], "contract_query": {"tools": ["get_current_eef_pose"]}}, {"alias": "get_current_joint_positions", "version": "lift2.get_current_joint_positions@1", "signature": "() -> 'np.ndarray'", "purpose": "Return the complete fixed-order 20D Lift2 joint state.", "locked": true, "side_effect": "read", "interface": {"index_ranges": "Zero-based Python slices: wheels [0:3], lift index 3, left arm (arm=0) [4:10], right arm (arm=1) [10:16], left fingers [16:18], right fingers [18:20]. Each arm occupies one contiguous six-joint block.", "joint_order": ["joint1", "joint2", "joint3", "joint4", "left_joint11", "left_joint12", "left_joint13", "left_joint14", "left_joint15", "left_joint16", "right_joint21", "right_joint22", "right_joint23", "right_joint24", "right_joint25", "right_joint26", "left_joint17", "left_joint18", "right_joint27", "right_joint28"], "returns": "complete 20D Lift2 articulation state in the joint_order below; solve_ik returns targets in this same order", "units": "joint4 (index 3) is a prismatic displacement in metres; all other entries are joint angles in radians. The first three entries are wheel-joint angles; use get_robot_position for the world base pose."}, "dependencies": ["joint_state"], "contract_query": {"tools": ["get_current_joint_positions"]}}, {"alias": "get_env_observation", "version": "lift2.get_env_observation@1", "signature": "() -> 'tuple[np.ndarray, np.ndarray]'", "purpose": "Return native 160x120 ego RGB and metric depth images in metres.", "locked": true, "side_effect": "read", "interface": {"returns": "ego uint8 RGB (120,160,3) and float32 metric depth (120,160); positive infinity is clipped to maximum finite depth"}, "dependencies": ["camera"], "contract_query": {"tools": ["get_env_observation"]}}, {"alias": "get_navigation_pose", "version": "lift2.get_navigation_pose@1", "signature": "(P_table: 'np.ndarray', P_object: 'np.ndarray') -> 'tuple[float, float, float]'", "purpose": "Inputs P_table and P_object must be segmented world-frame point clouds shaped (N, 3), obtained from get_object_pose(...)[3]; never pass the OBB center at [0]. Returns world-frame (x, y, yaw). It combines those point clouds and the Lift2 body model with the runtime occupancy-grid route planner: median object center and a 0.02 m docking search. It first tries the nearest convex-hull edge; for concave/partial supports it falls back to a bounded target-radial search over robot-facing, side, opposite, and diagonal approaches. Every returned pose is checked by navigate_to_pose's planar occupancy-grid planner within the 0.80 m search bounds. Arms and grippers are excluded; current free manipulation props are excluded from both environment occupancy and robot footprint, regardless of grasp state. Furniture, appliances, walls and articulated doors/drawers remain obstacles. Raises ValueError when neither search finds a footprint-free reachable pose within its 0.80 m search bounds. A returned pose does not verify arm reachability, manipulation success or full 3D clearance.", "locked": true, "side_effect": "read", "interface": {"behavior": "Use supplied public P_table/P_object clouds and chassis/torso footprint to propose docks on a0.02m support grid within0.80m. Full-map validation and paired execution use the same robot-only body scope. Free props are never added as obstacles or payload footprint. No arm reachability or full3D clearance guarantee.", "failure": "ValueError when neither the support-edge search nor the target-radial search finds a footprint-free reachable pose within its 0.80 m search bounds", "input_geometry": "Both arguments are segmented world-frame point clouds, each shaped (N,3), in metres.", "returns": "world x, y, yaw tuple"}, "dependencies": [], "contract_query": {"tools": ["get_navigation_pose"]}}, {"alias": "get_object_pose", "version": "lift2.get_object_pose@1", "signature": "(object_name: 'str', return_bbox_extent: 'bool' = False, min_score: 'float | None' = None, mask: 'np.ndarray | None' = None) -> 'tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray, Any] | tuple[None, None, None, None, None]'", "purpose": "Estimate visible segmented geometry from the current RGB-D view using SAM3 or the supplied mask. Returns (position, quaternion_wxyz, extent, points, obb): position is the world OBB center (3,), quaternion is WXYZ (4,), extent is (3,) only when return_bbox_extent=True, and points is the segmented world point cloud (N, 3). This partial-view OBB is not the physical object origin, center of mass or ground-truth orientation. A low-score detection returns five None values; no detections raises ValueError. Service/geometry errors propagate. For surfaces whose region you have checked in public images, min_score may be set within [0.05, 0.50]. To lift your own selected segmentation, call get_object_pose('label', mask=selected_mask). The binary mask must match the current RGB-D view; do not move between observing, segmenting and projecting. This uses public depth only, with no object truth query. Omit min_score when supplying mask.", "locked": true, "side_effect": "read", "interface": {"failure": "ValueError when there are no SAM3 detections, min_score is outside [0.05, 0.50], mask is not binary/current-sized, or mask and min_score are both supplied; RuntimeError for insufficient valid depth/inlier 3D points. Other service/geometry errors propagate. Only a below-threshold text detection returns five None values.", "frame": "world", "geometry_scope": "OBB and points describe the observed segmented surface after depth filtering, not physical object origin, center of mass, full extent or ground-truth orientation. A mask or model score does not verify semantic identity; the caller must ensure same-frame RGB/depth/mask alignment.", "low_score": "five None values", "mask": "Optional current-head-RGB-D boolean/binary mask, same image dimensions, projected with the normal depth/intrinsics/camera pose path. No text resegmentation or object truth. Caller must preserve frame alignment; omit min_score with mask.", "quaternion": "wxyz", "reference_point": "observed segmented surface OBB center", "return_geometry": "World position (3,), WXYZ quaternion (4,), optional extent (3,), world points (N,3), OBB. Lengths in metres.", "returns": "position, quaternion, optional OBB extent, filtered points, OBB", "units": "metres"}, "dependencies": ["camera", "perception"], "contract_query": {"tools": ["get_object_pose"]}}, {"alias": "get_robot_position", "version": "lift2.get_robot_position@1", "signature": "() -> 'tuple[np.ndarray, np.ndarray, np.ndarray]'", "purpose": "Return base world XYZ, its XYZW quaternion, and yaw in radians. The quaternion maps base-local vectors into world coordinates. Yaw is the base +X heading about world +Z; for a level base, base +X points along (cos(yaw), sin(yaw), 0) in world coordinates.", "locked": true, "side_effect": "read", "interface": {"frame": "world", "quaternion": "xyzw", "reference_point": "robot base; quaternion maps base-local vectors to world", "returns": "world position, base-local-to-world quaternion, yaw in radians; yaw is the base +X heading measured from world +X about world +Z; for a level base, base +X points along (cos(yaw), sin(yaw), 0) in world coordinates", "units": "metres and radians"}, "dependencies": ["base_state"], "contract_query": {"tools": ["get_robot_position"]}}, {"alias": "get_robot_relative_eef_pose", "version": "lift2.get_robot_relative_eef_pose@1", "signature": "(arm: 'int' = 0) -> 'tuple[np.ndarray, np.ndarray]'", "purpose": "Return selected base-relative TCP XYZ and XYZW quaternion.", "locked": true, "side_effect": "read", "interface": {"coordinate_ref": "lift2_tcp", "frame": "robot base", "quaternion": "xyzw", "reference_point": "gripper_center", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["tcp_state"], "contract_query": {"tools": ["get_robot_relative_eef_pose"]}}, {"alias": "get_room_context", "version": "lift2.get_room_context@1", "signature": "() -> 'dict'", "purpose": "Return the current semantic room (kitchen, living_room, dining_room, or bedroom), all named fixed destinations, and a saved floorplan image made from navigate_to_pose's 2 cm occupancy grid with the robot marked. The grid approximates scene geometry; it is not a live full-3D collision guarantee. This tool only observes. Read current_room, which can be None.", "locked": true, "side_effect": "read", "interface": {"behavior": "Observation only; uses the shared cached static navigation grid, refreshing configured movable-obstacle layers on map requests at new simulation steps. The image is a discretized occupancy representation, not exact physical geometry or a live full-3D scene guarantee.", "map_image_geometry": "The PNG is the occupancy grid flipped vertically and enlarged by an integer nearest-neighbor scale, with colored markers and a legend drawn over cells. With [W,H] = map_size_xy, scale = PNG_width/W = PNG_height/H. For zero-based PNG pixel (u,v), col = floor(u/scale), row = H-1-floor(v/scale). Its cell center in world metres is map_origin_world_xy + map_resolution_m * [col+0.5,row+0.5]. The resolution is metres per GRID CELL, not per enlarged PNG pixel. Use metadata from the same get_room_context result; the colored marker centroids are not calibration points, and annotations can cover occupancy pixels. The published implementation of rendering and grid/world conversion is inputs/public-source/robolab/core/navigation/agent_tool/occupancy_grid.py (OccupancyGrid.render_debug, world_to_grid, grid_to_world).", "result_fields": {"base_pose_world_xyyaw": "[x_m, y_m, yaw_rad]", "current_room": "room name or null", "destinations_world_xyyaw": "nested mapping {room_name: {point_name: [x_m, y_m, yaw_rad]}}. Outer keys are rooms, not individual destinations. Iterate each room's inner mapping for transfer/observation points; use room_name + '.' + point_name with get_room_navigation_route, or pass the inner pose directly to navigate_to_pose. Read actual names and coordinates from this result; do not assume every room has the same points.", "map_cache_hit": "bool", "map_image": "readable PNG file path", "map_origin_world_xy": "[x_m, y_m]", "map_resolution_m": "metres per cell", "map_size_xy": "[width_cells, height_cells]", "rooms": "available room names", "success": "bool"}, "returns": "current room (or null), 2 cm occupancy-map image with robot marker, base pose, and all fixed transfer/observation destinations", "rooms": ["kitchen", "living_room", "dining_room", "bedroom"], "scope": "Observation only: cached furniture/appliance/wall grid with live articulated-fixture overlay. Registered free manipulation props are excluded, held or released. No full3D clearance guarantee."}, "dependencies": ["base_state"], "contract_query": {"tools": ["get_room_context"]}}, {"alias": "get_room_navigation_route", "version": "lift2.get_room_navigation_route@1", "signature": "(destination: 'str') -> 'dict'", "purpose": "Plan a planar footprint/grid-checked route from the current base pose to a named fixed destination such as 'kitchen.transfer' or 'living_room.observation_1'. Returns the world-frame goal, route waypoints, distance, and route map but performs no motion. Pass a successful returned mapping directly to navigate_to_pose to execute it. Planning and execution use the chassis/torso, excluding arm/gripper projections and free manipulation props. Read success explicitly. The route does not prove completed navigation, future contact retention or full 3D clearance.", "locked": true, "side_effect": "read", "interface": {"behavior": "Plan a chassis/torso route over the shared2cm furniture/appliance/wall occupancy and8-bin room yaw lattice with continuous sweep validation. Jointed doors/drawers remain obstacles; free manipulation props are absent from occupancy and footprint. No motion. Matching state permits prepared-route reuse.", "destination": "room.point from get_room_context()['destinations_world_xyyaw']; a bare room name selects its transfer point, not all of that room's observation points", "failure_semantics": "FIXED_ROOM_DESTINATION_IN_COLLISION and NO_COLLISION_FREE_ROOM_ROUTE describe checks in the navigation model. A model route does not prove physical connectivity, full-3D collision freedom or completed navigation. Inspect success before consuming route fields.", "parameters": ["destination"], "result_fields": {"destination": "room.point", "destination_room": "room name", "failure_code": "FIXED_ROOM_DESTINATION_IN_COLLISION or NO_COLLISION_FREE_ROOM_ROUTE on failure", "goal_pose_world_xyyaw": "[x_m, y_m, yaw_rad]", "path_length_m": "float, on success", "route_id": "string, on success", "route_image": "readable PNG path, on success", "source_room": "room name or null", "success": "bool", "waypoints_world_xyyaw": "list of world [x_m,y_m,yaw_rad], on success"}, "returns": "route id, source/destination rooms, fixed world-frame goal, SE(2) waypoints, path length, and route-map image"}, "dependencies": ["base_state"], "contract_query": {"tools": ["get_room_navigation_route"]}}, {"alias": "get_sam3_mask", "version": "lift2.get_sam3_mask@1", "signature": "(object_name: 'str') -> 'np.integer'", "purpose": "Return the pixel count of the highest-score SAM3 mask.", "locked": true, "side_effect": "read", "interface": {"failure": "ValueError when no detection exists", "returns": "highest-score mask pixel count"}, "dependencies": ["camera", "perception"], "contract_query": {"tools": ["get_sam3_mask"]}}, {"alias": "goto_home_joint_position", "version": "lift2.goto_home_joint_position@1", "signature": "(arm: 'int' = 0, max_steps: 'int' = 300, settle_steps: 'int' = 10) -> 'bool'", "purpose": "Return the selected Lift2 arm to its configured initial joint pose. Base joints, shared lift, the other arm, and grippers are preserved.", "locked": true, "side_effect": "robot_motion", "interface": {"behavior": "restore the selected arm while preserving base, shared lift, other arm, and grippers", "returns": "bool indicating selected-arm joint-target completion within tolerance, not continued object holding or task completion"}, "dependencies": ["joint_execution"], "contract_query": {"tools": ["goto_home_joint_position"]}}, {"alias": "grasp_object", "version": "lift2.grasp_object@1", "signature": "(pregrasp_pose: 'tuple[np.ndarray, np.ndarray]', grasp_pose: 'tuple[np.ndarray, np.ndarray]', object_name: 'str', arm: 'int' = 0) -> 'dict[str, Any]'", "purpose": "Execute one explicitly selected pregrasp/grasp pose pair with the selected arm: open the gripper, use CuRobo with joint4 enabled to move to pregrasp, use fixed-lift IK for the short grasp approach, close the gripper, then automatically lift 10 cm along robot-base +Z using joint4 first so the closed arm configuration stays fixed; any distance beyond joint4 travel uses a CuRobo c-space arm plan. Return a result dictionary containing success, phase flags, object_name, failure_phase, and failure_code. success is True when pregrasp, grasp and lift motion criteria are met and the post-lift sample reports finger contact with a task object. This does not verify bilateral contact, the same object before/after lifting, object elevation, semantic identity or continued holding. object_retained aliases that contact sample; gripper_closed reports the close command, not measured finger closure. No synthetic attachment is created. The input object_name is a descriptive label; the returned name can instead be a contacted object's runtime identifier. Inspect phase flags, failure_phase/failure_code and subsequent public observations when deciding how to continue or recover.", "locked": true, "side_effect": "robot_motion", "interface": {"coordinate_ref": "lift2_tcp", "field_scope": {"contact_at_grasp/contact_after_lift": "contact reported at those respective samples, not continuous observations", "gripper_closed": "close command state, not measured finger aperture", "object_retained": "alias of contact_after_lift, not independently measured sustained retention", "retention_established": "false on the formal path; no synthetic attachment is created"}, "frame": "world", "object_name": "Input is a descriptive caller label, not a required private simulator ID. Returned value is the post-lift contacted-object identifier when available, then the close-phase identifier, then the input label; it is not a verified semantic identity.", "quaternion": "xyzw", "reference_point": "gripper_center", "returns": "Structured mapping for ordinary validation, IK, motion, gripper and contact-check failures, containing success, phase flags, sampled contact state, failure_phase, failure_code, error and exception_type. Cancellation, watchdog termination or process failure can interrupt the call instead of returning this mapping.", "stable_fields": ["success", "object_name", "arm", "pregrasp_reached", "grasp_reached", "gripper_closed", "contact_at_grasp", "contact_after_lift", "contact_mode_at_grasp", "contact_mode_after_lift", "object_retained", "postgrasp_lift_reached", "failure_phase", "failure_code", "error", "exception_type"], "success": "Boolean conjunction of pregrasp_reached, grasp_reached, postgrasp_lift_reached and contact_after_lift. Contact is a post-lift sample before final settling, not a continuous retention test. It does not require contact_at_grasp, bilateral contact, same-object identity across phases, measured object elevation or stable holding. The full-close target remains active until opened; the formal path creates no synthetic attachment.", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["lift2_ik", "joint_execution", "curobo_arm_planner", "trajectory_execution", "gripper"], "contract_query": {"tools": ["grasp_object"]}}, {"alias": "lift_arm", "version": "lift2.lift_arm@1", "signature": "(arm: 'int' = 0) -> 'bool'", "purpose": "Attempt a 10 cm TCP lift along robot-base +Z, preserving orientation: use joint4 travel first, then fixed-lift CuRobo arm c-space planning for any remainder. True reports robot-motion completion, not object elevation or stable holding; external scene obstacles are not checked by the arm planner.", "locked": true, "side_effect": "robot_motion", "interface": {"action": "attempt to move the selected TCP 0.10 m along robot-base +Z using joint4 first to preserve the closed arm configuration, then fixed-lift CuRobo c-space only for any remaining distance", "coordinate_ref": "lift2_tcp", "frame": "robot base (translation direction)", "reference_point": "gripper_center", "returns": "bool indicating robot-motion completion, not object elevation or stable holding; the arm planner does not check external scene obstacles", "units": "metres"}, "dependencies": ["base_state", "curobo_arm_planner", "tcp_state", "trajectory_execution"], "contract_query": {"tools": ["lift_arm"]}}, {"alias": "measure_surface_clearance", "version": "lift2.measure_surface_clearance@1", "signature": "(P_surface: 'np.ndarray', surface_kind: 'str' = 'tabletop_edge') -> 'dict'", "purpose": "Observation-only fine-docking primitive. Given a segmented world-frame surface point cloud P_surface shaped (N,3), report the signed clearance from its nearest XY boundary to the Lift2 chassis/torso collision footprint; arms and grippers are excluded. surface_kind is 'tabletop_edge' or 'vertical_front'. The tool does not move any joint and does not call a vision model. This estimate depends on the supplied partial surface and body model; it does not verify full-scene clearance or a safe next movement.", "locked": true, "side_effect": "read", "interface": {"behavior": "fit the nearest XY convex-hull boundary from the caller-supplied segmented world-frame point cloud and subtract the directional Lift2 chassis/torso collision extent; arms and grippers are excluded; perform no motion and invoke no perception service", "parameters": ["P_surface", "surface_kind"], "returns": "structured chassis/torso-to-surface clearance measurement in world coordinates", "scope": "Estimate from the supplied partial point cloud and chassis/torso footprint. Excludes arms, grippers, carried objects and unobserved scene surfaces; it does not certify a safe next motion.", "surface_kind_default": "tabletop_edge"}, "dependencies": ["base_state"], "contract_query": {"tools": ["measure_surface_clearance"]}}, {"alias": "move_hand", "version": "lift2.move_hand@1", "signature": "(target_pose: 'tuple[np.ndarray, np.ndarray]', arm: 'int' = 0, allow_lift: 'bool' = True) -> 'bool'", "purpose": "Collision-aware motion to a world XYZ/XYZW TCP target. By default CuRobo may coordinate joint4 with the selected arm while the base and other arm remain fixed; set allow_lift=False to lock joint4. Collision checks cover robot self-collision and joint limits only; external scene obstacles are ignored. True reports motion completion, not object retention or task success.", "locked": true, "side_effect": "robot_motion", "interface": {"allow_lift_default": true, "behavior": "CuRobo motion toward the requested Cartesian target over the selected arm and optionally joint4, followed by settling; non-commanded arm and mobile base remain fixed. Planning checks robot self-collision and joint limits only; external obstacles are ignored. True reports robot-motion completion, not object retention or task success.", "coordinate_ref": "lift2_tcp", "frame": "world", "quaternion": "xyzw", "reference_point": "gripper_center", "returns": "bool", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["curobo_arm_planner", "trajectory_execution"], "contract_query": {"tools": ["move_hand"]}}, {"alias": "move_lift", "version": "lift2.move_lift@1", "signature": "(target_position: 'float', max_steps: 'int' = 240) -> 'bool'", "purpose": "Move the shared dual-arm platform to an absolute joint4 position within [0.0, 0.46] meters. target_position is not a world Z coordinate or TCP/end-effector height. max_steps is a simulation control-step budget, not seconds. Returns True only when measured joint4 reaches the target within tolerance; otherwise False. Invalid or out-of-range values raise ValueError.", "locked": true, "side_effect": "robot_motion", "interface": {"behavior": "control the real shared joint4 platform within configured limits", "returns": "bool"}, "dependencies": ["lift_platform"], "contract_query": {"tools": ["move_lift"]}}, {"alias": "move_to_joint_positions", "version": "lift2.move_to_joint_positions@1", "signature": "(target_joint_positions: 'np.ndarray', max_steps: 'int' = 20, settle_steps: 'int' = 10) -> 'bool'", "purpose": "Directly execute the lift and arm entries of a complete 20D Lift2 joint target. Wheel changes are rejected and finger entries ignored. True reports joint-target completion within tolerance, not a collision-free path or continued object holding.", "locked": true, "side_effect": "robot_motion", "interface": {"constraints": "wheel-joint changes are rejected; gripper entries are ignored and the active open/close command is preserved; joint4 and both arms can be executed together from a complete solve_ik target", "joint_order": "Complete 20D target in the same order as get_current_joint_positions and solve_ik. Lift is index 3, left arm is [4:10], and right arm is [10:16]; both arm blocks are contiguous.", "max_steps_default": 20, "returns": "bool indicating joint-target completion within tolerance; no external-obstacle path planning or retained-object verification", "settle_steps_default": 10}, "dependencies": ["joint_execution"], "contract_query": {"tools": ["move_to_joint_positions"]}}, {"alias": "navigate_relative", "version": "lift2.navigate_relative@1", "signature": "(forward_m: 'float' = 0.0, lateral_m: 'float' = 0.0, delta_yaw: 'float' = 0.0, *, final_xy_tolerance: 'float' = 0.01, final_yaw_tolerance: 'float' = 0.05235987755982989) -> 'dict'", "purpose": "Attempt one bounded base adjustment in the robot's current local frame: +forward_m is forward, +lateral_m is left, and +delta_yaw turns left. Translation is limited to 1 m and yaw to 45 degrees per call. It uses the same full-scene 2 cm occupancy map and Lift2 footprint as navigate_to_pose, tries no fallback candidates, and reports success only within 0.01 m and 3 degrees by default. Optional final_xy_tolerance (0.002..0.01 m) and final_yaw_tolerance (0.25..3 degrees, in radians) can tighten the goal. Intermediate path is not guaranteed to be a hinge arc. Read the result's success field.", "locked": true, "side_effect": "robot_motion", "interface": {"behavior": "convert one robot-local delta to a world-frame goal, use the same full-scene 0.02 m occupancy map and current Lift2 footprint as navigate_to_pose, try exactly one goal with no fallback candidates, and report success only within 0.01 m and 3 degrees; optional keyword-only tolerances can only tighten endpoint acceptance within the documented bounds, and are passed unchanged to the same collision-checked runtime follower; no intermediate hinge-arc guarantee The shared furniture/appliance/wall map still excludes free manipulation props in every grasp state.", "bounds": {"absolute_delta_yaw_degrees": 45.0, "final_xy_tolerance_m": [0.002, 0.01], "final_yaw_tolerance_radians": [0.004363323129985824, 0.05235987755982989], "translation_m": 1.0}, "defaults": [0.0, 0.0, 0.0, 0.01, 0.05235987755982989], "parameters": ["forward_m", "lateral_m", "delta_yaw", "final_xy_tolerance", "final_yaw_tolerance"], "returns": "structured navigation mapping with final errors and underlying planner diagnostics; inspect the explicit success field"}, "dependencies": ["base_motion", "base_state"], "contract_query": {"tools": ["navigate_relative"]}}, {"alias": "navigate_to_pose", "version": "lift2.navigate_to_pose@1", "signature": "(pose_2d)", "purpose": "Navigate toward a requested world-frame (x, y, yaw) using five candidates: the requested goal followed by poses 10 cm left, right, back, and forward in its local frame. Each candidate route is checked once before execution by sweeping the selected current Lift2 body/full footprint over the furniture/appliance/wall obstacle grid, including articulated doors/drawers. Free manipulation props are excluded from both occupancy and robot footprint in every grasp state. Execution monitors bilateral contact; loss stops motion, refreshes state and returns PAYLOAD_CONTACT_LOST without another candidate. It performs no online collision replanning. Read the explicit success field, not bool(result). success=True only when the requested goal is reached within its tolerances. Grid/footprint checks are not full-3D or future collision guarantees. A reached nearby pose returns success=False and alternative_candidate_reached=True; inspect candidate_number, selected_candidate_pose, requested_goal_reached, movement_performed, and candidate_attempts, then let the calling agent decide what to do next.", "locked": true, "side_effect": "robot_motion", "interface": {"alternative_candidates": "a reached nearby candidate returns success=false, requested_goal_reached=false, and alternative_candidate_reached=true so the calling agent decides whether to continue", "behavior": "Try requested world XY-yaw then0.10m left/right/back/forward, planning and sweeping the selected body/full robot footprint over the shared furniture/appliance/wall grid. Free manipulation props never enter occupancy or robot footprint, held or released. Jointed doors/drawers remain live obstacles. Contact loss stops/brakes and aborts with PAYLOAD_CONTACT_LOST; no fallback after loss. Inspect explicit success.", "failure": "ALL_CANDIDATES_UNREACHABLE when all candidates fail planning; PAYLOAD_CONTACT_LOST explicitly aborts after loss of a previously verified bilateral payload contact, without trying another candidate.", "parameters": ["pose_2d"], "returns": "diagnostic mapping with strict requested-goal success, candidate_number 1-5, candidate_count, selected_candidate_pose, requested_goal_reached, alternative_candidate_reached, movement_performed, zero_motion_fallback, final_pose, and candidate_attempts; each candidate attempt contains its planned/executed/reached status"}, "dependencies": ["base_motion", "base_state"], "contract_query": {"tools": ["navigate_to_pose"]}}, {"alias": "open_gripper", "version": "lift2.open_gripper@1", "signature": "(arm: 'int' = 0) -> 'None'", "purpose": "Command the selected gripper open for a bounded control interval. When its prior command and measured aperture are already fully open, maintain opening and confirm it over three control steps; otherwise use the normal interval of up to 32 steps. Returns None, without confirming measured opening or object release.", "locked": true, "side_effect": "robot_motion", "interface": {"arm_default": 0, "behavior": "Command open for up to 32 simulation control steps. If the previous command was already fully open and both measured fingers meet the existing open threshold, maintain full opening without the half-open transition and finish after three stable confirmation steps. If confirmation fails, retain full opening for the original interval. Other commands retain their original transition and interval. None does not confirm measured opening or object release; use subsequent public feedback.", "maximum_steps": 32, "returns": "None"}, "dependencies": ["gripper"], "contract_query": {"tools": ["open_gripper"]}}, {"alias": "point_prompt_molmo", "version": "lift2.point_prompt_molmo@1", "signature": "(image: 'np.ndarray', text_prompt: 'str') -> 'dict[str, tuple[int | None, int | None]]'", "purpose": "Request Molmo's estimated pixel location for a described object; the optional coordinates do not verify identity or visibility.", "locked": true, "side_effect": "read", "interface": {"returns": "mapping from prompt to optional pixel coordinates", "scope": "Optional model-estimated image coordinates; do not treat these as verified identity, visibility or world geometry."}, "dependencies": ["perception"], "contract_query": {"tools": ["point_prompt_molmo"]}}, {"alias": "sample_grasp_pose", "version": "lift2.sample_grasp_pose@1", "signature": "(object_name: 'str', pregrasp_distance_m: 'float' = 0.06, graspnet_top_k: 'int' = 3, grasp_depth_adjustment_m: 'float' = 0.0) -> 'tuple[list[tuple[np.ndarray, np.ndarray]], list[tuple[np.ndarray, np.ndarray]]] | tuple[None, None]'", "purpose": "Call sample_grasp_pose(object_name, pregrasp_distance_m=0.06, graspnet_top_k=3, grasp_depth_adjustment_m=0.0). It returns (pregrasp_candidates, grasp_candidates), two aligned lists of world-frame Lift2 TCP (position, quaternion_xyzw) pairs. Up to graspnet_top_k direction-filtered, diverse GraspNet proposals come first; hard-rejected proposals are not backfilled. These are followed by a pregrasp-IK-screened subset of fourteen geometric templates when the planner supports screening: robot-relative 44-, 60-, and 72-degree front-down, object-OBB-width-aligned top-down, forward-horizontal, left-side, right-side, and two OBB-long-axis diagonal-down geometric candidates, then front-down, top-down, forward-horizontal, clearance left-side, and clearance right-side variants shifted 15 mm away from the camera to compensate single-view near-surface center bias; corrected side poses also add 20-25 mm of OBB-scaled table clearance. Standoff is bounded to 0.03-0.18 m, GraspNet top_k to 1-5, and the optional signed grasp-depth adjustment to -0.02 through +0.04 m along each candidate's approach axis. Select the same index from both lists before calling grasp_object. The normal CuRobo screen checks left-arm (arm=0) pregrasp IK with a requested 10 cm joint4 reserve. It does not validate the grasp pose, full approach/lift trajectory, external scene obstacles or physical grasp stability. Backends without that screen may return unscreened geometric proposals. Candidates rejected by the available screen are omitted, so indices are local; do not assume fixed negative indices. A low-score detection returns (None, None); no detections raises ValueError.", "locked": true, "side_effect": "read", "interface": {"coordinate_ref": "lift2_tcp", "failure": "ValueError when there are no SAM3 detections or arguments are out of bounds; service/geometry errors propagate. A below-threshold detection returns (None, None). No feasible pose candidates returns two empty lists.", "frame": "world", "grasp_depth_adjustment_bounds_m": [-0.02, 0.04], "graspnet_top_k_bounds": [1, 5], "low_score": "(None, None)", "no_graspnet_result": "geometric pose proposals, screened by available pregrasp IK support", "pregrasp_distance_bounds_m": [0.03, 0.18], "quaternion": "xyzw", "reference_point": "gripper_center", "returns": "aligned world-frame Lift2 TCP pregrasp and grasp lists; grasp_depth_adjustment_m applies a bounded signed translation along each candidate's physical approach axis before its pregrasp is computed; up to graspnet_top_k direction-filtered diverse GraspNet poses come first (hard-rejected poses are never backfilled), followed by a pregrasp-IK-screened subset (when supported by the planner) of fourteen geometric templates: robot-relative 44-, 60-, and 72-degree front-down approaches, object-OBB-width-aligned top-down, forward-horizontal, left-side, right-side, two OBB-long-axis diagonal-down approaches with width-aligned closing, visibility-centered front-down, visibility-centered object-OBB-width-aligned top-down, visibility-centered forward-horizontal, visibility-centered clearance left-side, and visibility-centered clearance right-side; known-infeasible templates are omitted, so every candidate index is local to the current observation and fixed negative indices must not be assumed; visibility-centered poses shift 15 mm horizontally away from the camera using only observed geometry, and clearance side poses add 20-25 mm of OBB-scaled table clearance; the caller selects one shared index", "screening_scope": "Normal CuRobo screening checks arm=0 pregrasp IK with joint4 enabled and a requested 0.10 m lift reserve. It does not check the grasp pose, complete approach/lift trajectory, external scene obstacles or stable holding. Backends without check_pose_ik may return unscreened geometric templates; these are proposals, not verified grasps.", "signature": "sample_grasp_pose(object_name, pregrasp_distance_m=0.06, graspnet_top_k=3, grasp_depth_adjustment_m=0.0)", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["camera", "perception"], "contract_query": {"tools": ["sample_grasp_pose"]}}, {"alias": "save_current_observation", "version": "lift2.save_current_observation@1", "signature": "(name: 'str') -> 'None'", "purpose": "Save the active head RGB observation as public evidence. In full mode an external view is also saved for the operator only; it is not a public robot observation. Returns None.", "locked": true, "side_effect": "artifact", "interface": {"artifacts": "<name>_rgb.png is saved in the public output directory; its path is printed and archived in Agent Evidence. The full-mode external view is an operator-only artifact, not a public observation.", "returns": "None"}, "dependencies": ["artifacts"], "contract_query": {"tools": ["save_current_observation"]}}, {"alias": "segment_sam3_point_prompt", "version": "lift2.segment_sam3_point_prompt@1", "signature": "(rgb: 'np.ndarray', point_coords: 'tuple[float, float]') -> 'list[dict[str, Any]]'", "purpose": "Return SAM3 candidate masks from one image point; masks and scores are model estimates, not verified object boundaries.", "locked": true, "side_effect": "read", "interface": {"debug_artifacts": "raw and mask-overlay images in diagnostic/full modes only", "returns": "SAM3 result list", "scope": "Masks and scores are model estimates, not verified object identities or exact physical boundaries."}, "dependencies": ["perception"], "contract_query": {"tools": ["segment_sam3_point_prompt"]}}, {"alias": "segment_sam3_text_prompt", "version": "lift2.segment_sam3_text_prompt@1", "signature": "(rgb: 'np.ndarray', text_prompt: 'str') -> 'list[dict[str, Any]]'", "purpose": "Return SAM3 candidate image masks and model scores for a text prompt; these do not verify object identity.", "locked": true, "side_effect": "read", "interface": {"debug_artifacts": "raw and mask-overlay images in diagnostic/full modes only", "returns": "SAM3 result list", "scope": "Masks and scores are model estimates, not verified object identities or exact physical boundaries."}, "dependencies": ["perception"], "contract_query": {"tools": ["segment_sam3_text_prompt"]}}, {"alias": "solve_ik", "version": "lift2.solve_ik@1", "signature": "(position: 'np.ndarray', quaternion_wxyz: 'np.ndarray', arm: 'int' = 0, offset_translation: 'np.ndarray | tuple[float, float, float]' = (0.0, 0.0, 0.0), include_lift: 'bool' = True) -> 'np.ndarray'", "purpose": "Solve one arm IK with current-state warm start and deterministic multi-start recovery, then return a complete 20D target. This is a read-only IK query: it does not plan a trajectory or move the robot. include_lift=True jointly solves the selected arm and joint4 while keeping the mobile base fixed.", "locked": true, "side_effect": "read", "interface": {"coordinate_ref": "lift2_tcp", "failure": "Solver/validation errors propagate as exceptions; unreachable targets are not represented by a documented None return. Inspect the recorded exception and IK diagnostics.", "frame": "world", "include_lift_default": true, "joint_order": "Same 20D order as get_current_joint_positions: wheels [0:3], lift index 3, left arm [4:10], right arm [10:16], fingers [16:20]. Pass the complete returned target to move_to_joint_positions; the selected arm and lift entries already contain the solution.", "offset_translation": "metres in the requested EEF frame; the world gripper-center goal is position - R(quaternion_wxyz) @ offset_translation, where R rotates from the requested EEF frame to world", "offset_translation_default": [0.0, 0.0, 0.0], "quaternion": "wxyz", "reference_point": "position specifies the requested EEF origin in world coordinates; it coincides with gripper_center only when offset_translation is zero", "returns": "complete joint target while preserving the mobile base, other arm, and grippers; joint4 is included by default and can be locked with include_lift=false", "scope": "A returned target is an IK result, not a planned collision-free trajectory or a grasp certificate.", "units": "metres; orientation as the interface quaternion order"}, "dependencies": ["lift2_ik"], "contract_query": {"tools": ["solve_ik"]}}, {"alias": "write_video", "version": "lift2.write_video@1", "signature": "(name: 'str') -> 'None'", "purpose": "Write available previously recorded RGB frames for streams enabled by the evaluation mode; this does not start a new recording. Ego and wrist videos are public; shoulder RGB and external views are operator-only. A saved video does not imply complete episode coverage.", "locked": true, "side_effect": "artifact", "interface": {"coverage": "Writes already recorded frames for available streams; does not start recording or guarantee continuous full-episode coverage.", "returns": "None", "streams": "Available public ego/left_wrist/right_wrist streams are saved in the public output directory with paths printed and archived in Agent Evidence. rgb is the shoulder camera; rgb and external_ego are operator-only streams saved under operator_videos."}, "dependencies": ["artifacts"], "contract_query": {"tools": ["write_video"]}}]

## program_source

{"program_id": "f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44", "complete": true, "files": {"program:policy.py": {"file": "inputs/programs/f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44/policy.py", "sha256": "dda37fe572e44a9a3b7bf602157f422396de4151b1f0d624957edd1be1c8d5f6"}}, "query": {"source": "incumbent"}}

### "program:policy.py"

```python
"""Lift2 policy - pull open the drawer of the white bedside table.

Revision 9 (this program) keeps revision 6 and changes only the remedy a failed
GRIP gets.  Revision 5/6 re-seat at a new tangential offset and revision 7/8
advance the pads deeper, but BOTH of those spend their retries from the SAME
base pose.  The A12 analysis of the sampled traces names that as the remaining
unseparated assumption: the measured drawer front does not move after a
two-sided close, whether the aperture reads shallow or not, and every subsequent
seat is solved and executed from the base pose where the failed grip was taken.
Reachability, seat depth and pad attitude are all functions of that pose, so
this program tests the OTHER supported remedy at the SAME trigger:

  1. the trigger is identical to revision 7's deeper re-grip - a seat whose
     measured aperture is two-sided (so the pads are on the part) whose measured
     front travel is below MIN_ANY_GAIN_M;
  2. the remedy is a bounded LATERAL BASE STEP: the base is side-stepped with
     navigate_relative along the panel-parallel direction, sized from the
     measured knob tangential span (8..20 mm), at most SHIFT_BUDGET = 2 times
     per episode and only while the seat window is open;
  3. the step is measured, not assumed: the base pose is read before and after,
     the achieved displacement along the measured panel tangent is logged, and a
     step that did not achieve half the commanded distance is reported as not
     achieved and the previous re-seat ladder continues from wherever the base
     actually is;
  4. after ANY achieved base motion the IK solution, IK-failure and stuck-target
     memories are cleared (reachability is a base-pose property), the scene is
     re-observed, and the drawer front is re-localized with the revision-5
     acceptance test, so the next plan is built from the new standoff rather
     than from a stale one.

Nothing else changes: no depth refinement, no geometric handle search, no
change to the pull loop, the aperture test, the docking ladder or the budgets.

Revision 6 (kept)Revision 6 (this program) keeps revision 5 and changes only the SEAT
EXECUTION path - the failure class the sampled traces leave open: the seat point
solves, but move_to_joint_positions does not arrive, and the failed plan is then
retried at the SAME approach orientation from a new depth until the grip window
closes.  Four bounded changes:

  1. A seat target is probed BEFORE the gripper is opened or any joint motion is
     commanded, so an unreachable seat costs one read-only query instead of an
     open plus a pregrasp plus an IK query plus a move.
  2. A rejected seat target is remembered for the current base pose (_IKFAIL).
     The previous revision re-asked the same geometry and burned its IK budget
     on identical failures; now each query probes a DIFFERENT geometry.
  3. A joint target that the measured arm state shows did not execute is
     remembered too (_STUCK), with the residual read back from
     get_current_joint_positions, so a later plan try cannot re-adopt it.
  4. After a seat plan fails to EXECUTE, the next try changes the approach
     ORIENTATION (straight -> +18 deg -> -18 deg -> other arm) instead of only
     sliding the aim along the drawer tangent at the orientation that just
     failed.
Both memories are cleared whenever the base moves, because reachability is a
function of the base pose.  Commanded and measured values stay separate: a
solution is evidence of reachability, never of arrival; only the measured joint
residual and TCP residual decide.

Revision 5 (kept).  The twelve sampled episodes of revision 4 (6 success
/ 6 failure, mean progress 1/2) split the residual failures into two measured
local defects, and this revision changes exactly those:

  1. DOCKING GAVE UP TOO EARLY (the seed-2 trace).  The base crept in 0.05 m
     steps only while a fixed pool of three seat probes lasted, and once it
     stood 0.47 m from the aim - 0.011 m above the 0.46 m floor - the
     "need > NAV_STOP_GAP_M" test suppressed the base call entirely, so the seat
     point was never re-probed from a new pose although 3 of the 6 permitted base
     calls and most of the IK budget were unused.  The creep now continues with a
     0.030 m minimum step down to a 0.42 m floor over up to nine base calls, and
     every one of those creep steps is gated by the read-only seat probe.
  2. THE PADS CLOSED ON AIR OR ONLY HALF-CLAMPED THE PART (the seed-1 trace).
     The seat was reached and close_gripper returned True, but the measured
     apertures were 2.5e-6..5.7e-3 rad (both pads on air) or <= 1.2e-2 rad (one
     pad only) and the measured drawer-front travel stayed 0, while every
     successful episode read 0.008..0.030 rad.  So: the seat depth now carries
     the measured half protrusion PLUS a 5 mm straddle margin with a 9..22 mm
     floor/ceiling, the re-seat offsets come from the MEASURED knob tangential
     span instead of a fixed +/-13 mm grid, a two-sided aperture above the empty
     threshold is REQUIRED before any drag segment is commanded, and a grip whose
     pads read shallow while the measured front does not move is abandoned inside
     the pull loop instead of burning the remaining grip budget on it.
  3. A RE-SEGMENTED KNOB CLOUD MAY MOVE THE AIM ONLY BY A BOUNDED STEP (60 mm,
     and 100 mm only with a well-populated cloud), so one bad SAM3 mask at the
     new standoff cannot throw away a good running estimate.

Commanded, measured and historical values stay separate: the drawer-front travel
is only ever the measured front-plane offset minus its baseline, and a commanded
drag segment is never credited as measured motion.  close_gripper's True is a
command/contact signal only; the measured pads and the measured front plane
decide.

Revision 4 (kept; revision 5 builds on it).  The twelve sampled episodes of the
previous program
(2 success / 10 failure, mean progress 1/6) put the earliest unmet condition at
the SEAT reachability of the standoff the policy committed to: 9 of the 10
failures never closed the gripper and each recorded a dozen rejected seat IK
probes (best position error 0.025-0.062 m).  The two successes solved the seat
from a 0.574-0.581 m planar base->aim radius with an ESSENTIALLY HORIZONTAL
approach quaternion, while the failures probed from 0.62 m and beyond, and one
failure only solved after a pitched 0.049-normal probe at a closer standoff.

So this revision changes four things, each tied to a measured failure:

  1. The drawer-front frame is forced HORIZONTAL.  The previous SVD accepted a
     front normal with up to 26 deg of pitch; the seat quaternion inherited that
     pitch and the wrist could not solve it.  The plane normal is projected onto
     the world XY plane before any plan is built (a pitched approach survives
     only as a bounded explicit fallback).
  2. The base drives to a 0.55 m planar base->aim radius and may creep to 0.46 m
     in 0.05 m steps, asking the read-only seat probe before every extra base
     call (previous: commit to 0.62 m, floor 0.52 m, 4 calls, then burn the IK
     budget re-probing the same geometry from the same standoff).
  3. The seat depth comes from the MEASURED knob protrusion instead of a fixed
     6 mm, and a knob candidate is only used when its front-band geometry lands
     inside the drawer's tangential and height band.
  4. The grip is accepted or rejected by the MEASURED finger aperture, not by
     the close command's return value: a pinch reads 0.008-0.011 rad while a
     miss reads 0.001-0.003 rad, and the drag loop keeps pulling while the pads
     still straddle something even when the front-plane re-segmentation fails
     (that is exactly how the successful episode reached the open target).

Commanded, measured and historical values stay separate: the drawer-front travel
is only ever the measured front-plane offset minus its baseline, and a commanded
drag segment is never credited as measured motion.

Every project tool is reached through the ``public`` argument of ``run_task``;
nothing is read from module globals.  A tool error is evidence, never a crash,
and a task termination latches a halt so no further command is issued.
"""

import time
import traceback

import numpy as np
from scipy.spatial.transform import Rotation as Rot

# ------------------------------------------------------------------ module state
_T0 = [time.time()]
_HALT = [False]
_API = {}
_SOLVED = {}
_IKFAIL = {}
_STUCK = {}
_IK = [0]
_MOVE = [0]
_PROBE = [0]
_IKERR = [0]
_SHIFT = [0]
_RES = {}


def _blank_result():
    return {"opened_m": 0.0, "measured_m": 0.0, "commanded_m": 0.0,
            "attempts": 0, "measurements": 0, "handle_source": None,
            "nav_calls": 0, "radius_m": None, "reach_ok": False,
            "tilt_deg": None, "pads": None, "span_t": None,
            "reseat_off_m": None, "grips_rejected": 0, "slack": 0,
            "ik_errors": 0, "stuck": 0, "orientation_retries": 0,
            "base_shifts": 0, "shift_m": None, "notes": []}


# ------------------------------------------------------------------ budgets
T_NAV_END = 100.0          # do not start a base move after this
T_SEAT_END = 168.0         # do not start a new grip after this
T_PULL_END = 208.0         # stop commanding drag segments after this
T_HARD_END = 232.0         # absolute stop for any new command
IK_BUDGET = [18]           # non-cached solve_ik queries per episode
MOVE_BUDGET = [30]         # joint-space executions per episode

# ------------------------------------------------------------- reach geometry
PREGRASP_GAP_M = 0.060     # standoff along the approach direction
TARGET_RADIAL_M = 0.55     # base->aim planar radius to work from
NAV_MIN_RADIUS_M = 0.42    # never drive closer than this to the aim
NAV_REACH_STEP_M = 0.05    # creep this much closer when the seat is unsolvable
NAV_STOP_GAP_M = 0.025     # this close to the wanted radius counts as arrived
NAV_LATERAL_TOL_M = 0.05   # aim this close to the base centreline
NAV_FORWARD_MIN = 0.05
NAV_FORWARD_MAX = 0.26
NAV_LATERAL_MAX = 0.20
NAV_YAW_MAX = 0.30
NAV_YAW_DONE_RAD = 0.10
NAV_MIN_STEP_M = 0.020
NAV_MAX_CALLS = 9          # a creep step is cheap; the seat probe gates it
NAV_PROBE_BUDGET = [8]     # seat probes spent while docking (time/IK bound)
NAV_FINE_GAP_M = 0.006     # a creep this small still earns a base call
NAV_CREEP_MIN_M = 0.030    # ... but never command less than this forward step

TILT_STRAIGHT = 0.0
TILT_DEGS = (18.0, -18.0)
PREGRASP_TOL_M = 0.035
SEAT_TOL_M = 0.030
MAX_SEAT_TOL_M = 0.050
PULL_TOL_M = 0.020

# --------------------------------------------------- the failed-grip base step
# The measured front does not move after a two-sided close: revision 7 advances
# the pads deeper, this program side-steps the BASE instead, at the same trigger
# and within one shared, small budget, so the two remedies stay comparable.
SHIFT_BUDGET = 2           # lateral base steps taken for failed grips per episode
SHIFT_MIN_M = 0.008        # floor on one commanded lateral step
SHIFT_MAX_M = 0.020        # ceiling on one commanded lateral step
SHIFT_ACHIEVED_FRAC = 0.50  # a step counts only if this much motion was measured
SHIFT_ALIGN_MIN = 0.50     # the base must be mostly side-on to the panel front

# ------------------------------------------------------------------- the pull
MAX_ATTEMPTS = 3           # seats whose pads measured a real two-sided grip
MAX_PLAN_TRIES = 7         # seat plans tried at all
# Fallback re-seat grid only: the offsets actually used are derived at run time
# from the MEASURED knob tangential span (see RESEAT_OFF_*).
GRIP_TRIES = ((0.000, 0.000), (0.013, 0.000), (-0.013, 0.000),
              (0.000, 0.006), (0.000, -0.006))
RESEAT_OFF_MIN_M = 0.008   # floor on the measured half-span re-seat offset
RESEAT_OFF_MAX_M = 0.020   # ceiling on the measured half-span re-seat offset
FIRST_STEP_M = 0.030       # shorter first segment: test the grip before pulling
STEP_LEN_M = 0.032
RETRY_STEP_M = 0.024
MAX_PULL_STEPS = 6
MAX_VDZ_M = 0.015          # cap on one commanded height correction
PULL_JOINT_GUARD_RAD = 0.60
OPEN_TARGET_M = 0.130      # measured drawer-front travel that counts as open
MIN_ANY_GAIN_M = 0.005
EMPTY_GRIP_RAD = 0.005     # both pads met on air
OPEN_FINGER_RAD = 0.040    # a pad still at (or near) its open stop
SHALLOW_GRIP_RAD = 0.012   # one pad touching the part, the other on air

# ------------------------------------------------------------------ the aim
AIM_JUMP_ACCEPT_M = 0.060  # bounded step a re-segmented cloud may move the aim
AIM_JUMP_HARD_M = 0.100    # beyond this the cloud must be well populated
AIM_JUMP_MIN_PTS = 12
SEAT_MARGIN_M = 0.005      # seat this far past the measured half protrusion
SEAT_DEPTH_MIN_M = 0.009
SEAT_DEPTH_MAX_M = 0.022

# the seat EXECUTION ladder: a failed seat is retried at the next orientation
# instead of at the same orientation from another depth (arm 1 is the right arm)
RECOVER_VARIANTS = ((0, TILT_STRAIGHT), (0, TILT_DEGS[0]), (0, TILT_DEGS[1]),
                    (1, TILT_STRAIGHT))

PANEL_PROMPTS = ("drawer", "nightstand drawer", "white drawer",
                 "white bedside table", "bedside table", "nightstand", "table")
HANDLE_PROMPTS = ("drawer knob", "white drawer knob", "drawer handle",
                  "drawer pull", "knob", "handle")
MOLMO_PROMPTS = ("the drawer knob of the white bedside table",
                 "the small handle on the front of the white drawer",
                 "the knob on the drawer")

PUBLIC_OPERATIONS = (
    "get_env_observation", "get_object_pose", "get_sam3_mask",
    "get_current_joint_positions", "get_current_eef_pose",
    "get_robot_relative_eef_pose", "get_robot_position", "get_room_context",
    "check_object_in_hand", "close_gripper", "open_gripper", "solve_ik",
    "move_hand", "move_lift", "move_to_joint_positions", "lift_arm",
    "goto_home_joint_position", "grasp_object", "navigate_relative",
    "navigate_to_pose", "get_navigation_pose", "get_room_navigation_route",
    "measure_surface_clearance", "find_object_base_rotate",
    "point_prompt_molmo", "segment_sam3_point_prompt",
)


# ------------------------------------------------------------------ plumbing
def log(message):
    print("[%7.2f] %s" % (time.time() - _T0[0], message), flush=True)


def elapsed():
    return time.time() - _T0[0]


def reset(public):
    _T0[0] = time.time()
    _HALT[0] = False
    _SOLVED.clear()
    _IKFAIL.clear()
    _STUCK.clear()
    _IK[0] = int(IK_BUDGET[0])
    _IKERR[0] = 0
    _MOVE[0] = int(MOVE_BUDGET[0])
    _PROBE[0] = int(NAV_PROBE_BUDGET[0])
    _SHIFT[0] = int(SHIFT_BUDGET)
    _RES.clear()
    _RES.update(_blank_result())
    bind(public)


def bind(public):
    """Collect the authorized public operations from the ``public`` argument."""
    api = {}
    for name in PUBLIC_OPERATIONS:
        fn = None
        try:
            fn = getattr(public, name, None)
        except Exception:  # noqa: BLE001 - an absent operation is not a crash
            fn = None
        if fn is None:
            for attr in ("tools", "api", "ops", "methods"):
                try:
                    holder = getattr(public, attr, None)
                except Exception:  # noqa: BLE001
                    holder = None
                if holder is None:
                    continue
                try:
                    candidate = getattr(holder, name, None)
                except Exception:  # noqa: BLE001
                    candidate = None
                if candidate is not None:
                    fn = candidate
                    break
        if fn is not None:
            api[name] = fn
    _API.clear()
    _API.update(api)
    log("bound %d public operation(s)" % len(api))
    return api


def call(label, name, *args, **kwargs):
    """Invoke one project tool; a tool error becomes evidence, never a crash."""
    if _HALT[0]:
        log("%s skipped: episode already terminated" % label)
        return None
    fn = _API.get(name)
    if fn is None:
        log("%s skipped: public operation %s is unavailable" % (label, name))
        return None
    try:
        return fn(*args, **kwargs)
    except Exception as exc:  # noqa: BLE001 - tool errors are evidence
        text = repr(exc)
        if "ToolContextExpired" in text or "disabled after termination" in text:
            _HALT[0] = True
            log("%s: episode already terminated (%s)" % (label, text))
        else:
            log("%s raised %s" % (label, text))
        return None


def vec(value, size=None):
    if value is None:
        return None
    try:
        out = np.asarray(value, dtype=float).reshape(-1)
    except Exception:  # noqa: BLE001
        return None
    if out.size == 0 or not np.all(np.isfinite(out)):
        return None
    if size is not None and out.size != size:
        return None
    return out


def as_point3(value, fill_z=0.0):
    out = vec(value)
    if out is None:
        return None
    if out.size >= 3:
        return np.array([out[0], out[1], out[2]], dtype=float)
    if out.size == 2:
        return np.array([out[0], out[1], float(fill_z)], dtype=float)
    return None


# ------------------------------------------------------------- robot frames
def base_frame():
    out = call("robot_position", "get_robot_position")
    if not isinstance(out, (tuple, list)) or len(out) < 3:
        return None
    pos = vec(out[0], 3)
    quat = vec(out[1], 4)
    if pos is None or quat is None:
        return None
    try:
        rotation = Rot.from_quat(quat).as_matrix()
    except Exception:  # noqa: BLE001
        return None
    yaw_vec = vec(out[2])
    yaw = None if yaw_vec is None or yaw_vec.size < 1 else float(yaw_vec[0])
    return {"pos": pos, "rotation": rotation, "yaw": yaw}


def base_xyz():
    frame = base_frame()
    return None if frame is None else as_point3(frame["pos"])


def tcp_now(arm):
    out = call("eef:arm%d" % arm, "get_current_eef_pose", arm)
    if not isinstance(out, (tuple, list)) or len(out) < 2:
        return None
    pos = vec(out[0], 3)
    quat = vec(out[1], 4)
    if pos is None or quat is None:
        return None
    return {"pos": pos, "quat": quat}


def fingers(arm):
    out = call("joints", "get_current_joint_positions")
    if out is None:
        return None
    joints = vec(out)
    if joints is None or joints.size < 20:
        return None
    idx = (16, 17) if int(arm) == 0 else (18, 19)
    return np.array([float(joints[idx[0]]), float(joints[idx[1]])], dtype=float)


def arm_joints(arm):
    out = call("joints", "get_current_joint_positions")
    joints = vec(out)
    if joints is None or joints.size < 20:
        return None
    lo = 4 if int(arm) == 0 else 10
    return np.array([float(joints[lo + i]) for i in range(6)], dtype=float)


# --------------------------------------------------------------- perception
def cloud_of(result, label, min_pts=4, max_span=None):
    if not isinstance(result, (tuple, list)) or len(result) < 5 or result[0] is None:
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
    if max_span is not None and span > float(max_span):
        log("%s: span %.3f m above the %.2f m gate" % (label, span, max_span))
        return None
    pos = vec(result[0], 3)
    if pos is None:
        pos = np.median(pts, axis=0)
    return {"pts": pts, "pos": pos, "span": span}


def pose_cloud(prompt, label=None, min_pts=4, max_span=None):
    tag = label or prompt
    out = call("pose:%s" % tag, "get_object_pose", prompt, True)
    return cloud_of(out, tag, min_pts=min_pts, max_span=max_span)


def masked_cloud(mask, label, min_pts=4, max_span=None):
    out = call("pose:%s" % label, "get_object_pose", label, True, None, mask)
    return cloud_of(out, label, min_pts=min_pts, max_span=max_span)


def front_frame(points, bxy):
    """Front-face frame with a HORIZONTAL outward normal.

    The outward normal points from the part toward the robot.  The plane fit is
    used only for its horizontal bearing: a normal with any pitch is projected
    onto world XY, because a pitched seat quaternion is exactly what the wrist
    failed to solve in nine of the ten sampled failures.
    """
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
        top = float(np.percentile(projection, 80.0))
        band = pts[projection >= top]
        if len(band) >= 15:
            try:
                _u, _s, vt = np.linalg.svd(band - band.mean(axis=0))
                normal = np.asarray(vt[2], dtype=float).reshape(3)
                if float(normal @ n_out) < 0.0:
                    normal = -normal
                flat = np.array([float(normal[0]), float(normal[1]), 0.0])
                flat_norm = float(np.linalg.norm(flat))
                if flat_norm > 1e-6:
                    flat = flat / flat_norm
                    if float(flat @ n_out) > 0.70:
                        n_out = flat
            except Exception:  # noqa: BLE001 - a bad fit must not end the run
                pass
    t_axis = np.cross(np.array([0.0, 0.0, 1.0]), n_out)
    t_norm = float(np.linalg.norm(t_axis))
    if t_norm < 1e-6:
        return None
    t_axis = t_axis / t_norm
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
            distance = float(float(base_pt @ frame["n"]) - frame["front_proj"])
        except Exception as exc:  # noqa: BLE001
            log("panel %r: frame geometry failed (%r)" % (prompt, exc))
            continue
        if not (0.15 <= distance <= 2.60):
            log("panel %r rejected: base distance %.2f m" % (prompt, distance))
            continue
        frame["prompt"] = prompt
        frame["distance"] = distance
        frame["n_points"] = len(got["pts"])
        frame["n"][2] = 0.0
        log("panel %r: %d pts, base distance %.3f m, front z %.3f..%.3f, "
            "tangential span %.3f m, horizontal normal %s"
            % (prompt, len(got["pts"]), distance, frame["z_lo"],
               frame["z_hi"], frame["span_t"], np.round(frame["n"], 3)))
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
        log("knob candidate outside the drawer band: tang %+0.3f z %.3f" % (tang, z))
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
    if not (-0.035 <= protrusion <= 0.070):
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
    tang_all = np.asarray(points, dtype=float).reshape(-1, 3) @ frame["t"]
    return {"aim": aim, "h_proj": h_proj, "h_tang": h_tang, "h_z": h_z,
            "protrusion": protrusion,
            "span_t": float(np.max(tang_all) - np.min(tang_all))}


def molmo_point(rgb, text):
    out = call("molmo:%s" % text, "point_prompt_molmo", rgb, text)
    if not isinstance(out, dict):
        return None
    height, width = rgb.shape[:2]
    for value in out.values():
        if value is None:
            continue
        try:
            u, v = value[0], value[1]
        except Exception:  # noqa: BLE001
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
    out = call("sam3-point:%s" % (point,), "segment_sam3_point_prompt", rgb, point)
    if not out:
        return []
    try:
        ranked = sorted(out, key=lambda item: float(item.get("score", 0.0)),
                        reverse=True)
    except Exception:  # noqa: BLE001
        return []
    masks = []
    for item in ranked[:3]:
        try:
            mask = item.get("mask")
        except Exception:  # noqa: BLE001
            continue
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


def _accept_candidate(frame, got, source, store):
    if got is None:
        return False
    if not inside_panel(frame, got["pts"]):
        return False
    found = measured_face(frame, got["pts"], "knob[%s]" % source)
    if found is None:
        return False
    found["source"] = source
    found["n_points"] = int(len(got["pts"]))
    store.append(found)
    return int(len(got["pts"])) >= 8


def knob_candidates(frame, rgb):
    """Text-prompt ladder first: a knob-sized cloud inside the drawer band."""
    store = []
    for prompt in HANDLE_PROMPTS:
        got = pose_cloud(prompt, min_pts=4, max_span=0.11)
        if got is None:
            continue
        if _accept_candidate(frame, got, prompt, store):
            break
    return store


def molmo_candidates(frame, rgb):
    """Molmo point -> small box / point mask, same frame, knob-sized only."""
    store = []
    if rgb is None:
        return store
    height, width = rgb.shape[:2]
    for text in MOLMO_PROMPTS:
        point = molmo_point(rgb, text)
        if point is None:
            continue
        if not (0 <= point[0] < width and 0 <= point[1] < height):
            continue
        log("molmo %r -> pixel %s" % (text, (point,)))
        for radius in (2, 3, 1):
            mask = box_mask(rgb.shape[:2], point[0], point[1], radius)
            got = masked_cloud(mask, "knob-box%d" % radius, min_pts=4,
                               max_span=0.13)
            if _accept_candidate(frame, got, "molmo-box%d" % radius, store):
                return store
        for _score, mask in point_masks(rgb, point):
            if int(mask.sum()) > 400:
                continue
            got = masked_cloud(mask, "knob-pt", min_pts=4, max_span=0.13)
            if _accept_candidate(frame, got, "molmo-point-mask", store):
                return store
    return store


def locate_knob(frame, rgb):
    """Best measured knob candidate in the panel frame, or None."""
    if frame is None:
        return None
    store = []
    try:
        store = knob_candidates(frame, rgb)
    except Exception as exc:  # noqa: BLE001
        log("knob prompt ladder failed (%r)" % (exc,))
        store = []
    if not store:
        try:
            store = molmo_candidates(frame, rgb)
        except Exception as exc:  # noqa: BLE001
            log("knob molmo ladder failed (%r)" % (exc,))
            store = []
    if not store:
        return None
    best = max(store, key=lambda c: (int(c["n_points"]),
                                     float(c["protrusion"])))
    log("knob chosen from %d candidate(s): source %r, %d pts, protrusion "
        "%+0.3f m, aim %s"
        % (len(store), best.get("source"), int(best["n_points"]),
           float(best["protrusion"]), np.round(best["aim"], 3)))
    return best


# ------------------------------------------------------------------ motion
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
    """Base-local forward/lateral offset, planar radius and bearing to `anchor`."""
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
    return (not _HALT[0]) and (not clock_out())


def contact_plan(aim, n_out, t_axis, arm, depth, tilt_deg=0.0, kind="handle",
                 source="aim"):
    """Pinch plan: seat `depth` behind the aim, pregrasp PREGRASP_GAP_M in front."""
    aim = np.asarray(aim, dtype=float).reshape(3)
    n_out = np.asarray(n_out, dtype=float).reshape(3)
    n_out = n_out / max(float(np.linalg.norm(n_out)), 1e-9)
    t_axis = np.asarray(t_axis, dtype=float).reshape(3)
    tilt = np.deg2rad(float(tilt_deg))
    point_dir = (-n_out * float(np.cos(tilt))
                 + np.array([0.0, 0.0, float(np.sin(tilt))]))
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
    return float(np.linalg.norm(np.asarray(here["pos"], dtype=float)
                                - np.asarray(target, dtype=float).reshape(3))), here


def ik_key(plan, target):
    point = np.round(np.asarray(target, dtype=float).reshape(3), 4)
    quat = np.round(np.asarray(plan["q_wxyz"], dtype=float).reshape(4), 3)
    return (int(plan["arm"]), float(point[0]), float(point[1]), float(point[2]),
            float(quat[0]), float(quat[1]), float(quat[2]), float(quat[3]))


def ik_solve(plan, target, label):
    """Read-only solve_ik with a cache, so a reach probe is reused by the move.

    A REJECTED target is cached as well: at one base pose the same geometry is
    rejected again, and re-asking it only spends the IK budget that a different
    orientation could have used.
    """
    key = ik_key(plan, target)
    if key in _SOLVED:
        log("%s: reusing the IK solution from the reach probe" % label)
        return _SOLVED[key]
    if key in _IKFAIL:
        log("%s: this seat geometry already failed to solve at this base pose; "
            "not asking again" % label)
        return None
    if _IK[0] <= 0:
        log("%s: no IK budget left" % label)
        return None
    _IK[0] -= 1
    joints = call(label + "-ik", "solve_ik",
                  np.asarray(target, dtype=float).reshape(3),
                  np.asarray(plan["q_wxyz"], dtype=float).reshape(4),
                  int(plan["arm"]), include_lift=True)
    out = vec(joints, 20)
    if out is None:
        _IKFAIL[key] = True
        _IKERR[0] += 1
        _RES["ik_errors"] = int(_IKERR[0])
        log("%s: IK rejected (arm %d, seat %s, tilt %+.0f deg); remembered for "
            "this base pose" % (label, int(plan["arm"]),
                                np.round(np.asarray(target, dtype=float).reshape(3), 3),
                                float(plan["tilt_deg"])))
        return None
    _SOLVED[key] = out
    return out


def joint_step(plan, target, label, guard=None):
    """solve_ik on `target` + move_to_joint_positions: the working primitive.

    Every command is followed by a read of the measured joint state, so the
    residual is measured evidence rather than the command's own echo.  A target
    the arm demonstrably could not execute is not offered to a later plan.
    """
    if not motion_ok():
        return False
    if _MOVE[0] <= 0:
        log("%s: no joint-move budget left" % label)
        return False
    lo = 4 if int(plan["arm"]) == 0 else 10
    key = ik_key(plan, target)
    if key in _STUCK:
        log("%s: this joint target already failed to execute at this base pose; "
            "not commanding it again" % label)
        return False
    before = arm_joints(plan["arm"])
    target_joints = ik_solve(plan, target, label)
    if target_joints is None:
        return False
    if guard is not None and before is not None:
        delta = float(np.max(np.abs(target_joints[lo:lo + 6] - before)))
        if delta > float(guard):
            log("%s: IK solution jumps the arm by %.2f rad; rejected"
                % (label, delta))
            return False
    log("%s: IK ok (arm %d, joint4 %.3f m, tilt %+.0f deg)"
        % (label, int(plan["arm"]), float(target_joints[3]),
           float(plan["tilt_deg"])))
    _MOVE[0] -= 1
    moved = bool(call(label + "-move", "move_to_joint_positions",
                      target_joints, 40, 10))
    after = arm_joints(plan["arm"])
    residual = None
    if after is not None:
        residual = float(np.max(np.abs(after - target_joints[lo:lo + 6])))
        log("%s: joint move=%s, measured joint residual %.3f rad (arm %d)"
            % (label, moved, residual, int(plan["arm"])))
    else:
        log("%s: joint move=%s, joint state unreadable after the move"
            % (label, moved))
    if not moved and (residual is None or residual > 0.20):
        # a target the measured arm state did not execute must not be re-adopted
        _STUCK[key] = True
        _RES["stuck"] = int(_RES.get("stuck", 0)) + 1
        log("%s: remembering this joint target as unexecutable at this base pose"
            % label)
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
    if _IK[0] <= 0 or _MOVE[0] <= 0:
        return error
    joint_step(plan, target, label, guard=guard)
    error, here = tcp_residual(plan["arm"], target)
    log("%s: tcp %s, residual %s m"
        % (label, None if here is None else np.round(here["pos"], 3),
           "n/a" if error is None else "%.3f" % error))
    return error


def base_lateral_axis(base):
    """The base's own left/right axis in world XY, or None."""
    if not isinstance(base, dict):
        return None
    rotation = np.asarray(base["rotation"], dtype=float)
    if rotation.shape != (3, 3):
        return None
    axis = rotation[:, 1].copy()
    axis[2] = 0.0
    norm = float(np.linalg.norm(axis))
    if norm < 1e-6:
        return None
    return axis / norm


def shift_base(frame, tag):
    """Side-step the base by one measured step; return the achieved motion.

    The commanded lateral distance is sized from the MEASURED knob tangential
    span and the sign is chosen so the step moves the base along the measured
    panel-parallel direction.  What the episode then uses is the MEASURED
    displacement along that panel direction: a command the planner rejects, or
    one the chassis does not execute, must read as "not achieved" and leaves the
    previous re-seat ladder to continue from wherever the base actually stands.
    """
    if _HALT[0] or _SHIFT[0] <= 0 or elapsed() > T_SEAT_END:
        return None
    base = base_frame()
    if base is None:
        log("%s: no base reading before the side-step; not moving" % tag)
        return None
    tangent = None
    if isinstance(frame, dict) and frame.get("t") is not None:
        tangent = np.asarray(frame["t"], dtype=float).reshape(3).copy()
        tangent[2] = 0.0
        if float(np.linalg.norm(tangent)) < 1e-6:
            tangent = None
        else:
            tangent = tangent / float(np.linalg.norm(tangent))
    if tangent is None:
        log("%s: no measured panel tangent; not side-stepping" % tag)
        return None
    lateral_axis = base_lateral_axis(base)
    if lateral_axis is None:
        log("%s: base lateral axis unreadable; not side-stepping" % tag)
        return None
    size = float(np.clip(float(_RES.get("reseat_off_m") or 0.0),
                         SHIFT_MIN_M, SHIFT_MAX_M))
    want = tangent * size
    alignment = float(want @ lateral_axis) / max(size, 1e-6)
    if abs(alignment) < SHIFT_ALIGN_MIN:
        # the chassis lateral axis is not the panel direction here, so the same
        # command would drive the base INTO or AWAY FROM the drawer front; that
        # is not the remedy this program tests, so no step is taken
        log("%s: the base lateral axis is only %+.2f aligned with the measured "
            "panel tangent; not side-stepping" % (tag, alignment))
        return None
    # the chassis moves along its own lateral axis, so command the signed
    # distance whose projection on the panel tangent is the wanted direction
    sign = 1.0 if alignment >= 0.0 else -1.0
    _SHIFT[0] -= 1
    label = "%s-side%d" % (tag, int(SHIFT_BUDGET) - int(_SHIFT[0]))
    result = call(label, "navigate_relative", forward_m=0.0,
                  lateral_m=sign * size, delta_yaw=0.0)
    after = base_frame()
    # a base move invalidates every joint target solved at the old pose, and
    # every rejection recorded there: reachability is a base-pose property
    _SOLVED.clear()
    _IKFAIL.clear()
    _STUCK.clear()
    if after is None:
        log("%s: no base reading after the side-step; the base pose is unknown"
            % label)
        return None
    delta = np.asarray(after["pos"], dtype=float) - np.asarray(base["pos"],
                                                              dtype=float)
    along = float(delta @ tangent)
    total = float(np.linalg.norm(delta))
    ok = bool(isinstance(result, dict) and result.get("success"))
    achieved = abs(along) >= SHIFT_ACHIEVED_FRAC * size
    _RES["shift_m"] = round(float(along), 4)
    log("%s: navigate_relative(forward=+0.000 lateral=%+.3f yaw=+0.000) -> "
        "success=%s, base moved %.3f m, %.3f m along the measured panel tangent "
        "of the %+.3f m step: %s"
        % (label, sign * size, ok, total, along, size,
           "achieved" if achieved else "NOT achieved"))
    if not achieved:
        return None
    _RES["base_shifts"] = int(_RES.get("base_shifts") or 0) + 1
    return {"pos": np.asarray(after["pos"], dtype=float), "along": along}


def probe_seat(plan, budget=None):
    """Can the SEAT point be solved for this plan, at the current base pose?"""
    if plan is None or not motion_ok():
        return False
    if budget is not None:
        if budget[0] <= 0:
            return False
        budget[0] -= 1
    elif _IK[0] <= 0:
        return False
    solved = ik_solve(plan, plan["target"], "probe") is not None
    log("seat probe (arm %d, tilt %+.0f deg, seat %s): %s"
        % (int(plan["arm"]), float(plan["tilt_deg"]),
           np.round(plan["target"], 3), "solvable" if solved else "rejected"))
    return solved


def approach(base, anchor, probe=None, tag="nav"):
    """Turn the base onto the aim bearing, drive in, and creep until the seat solves."""
    calls = 0
    stagnant = 0
    reached = False
    while (not _HALT[0] and calls < NAV_MAX_CALLS
           and elapsed() <= T_NAV_END and not clock_out()):
        geo = planar_geometry(base, anchor)
        if geo is None:
            break
        aligned = (abs(float(geo["lateral"])) <= NAV_LATERAL_TOL_M
                   and abs(float(geo["bearing"])) <= NAV_YAW_DONE_RAD)
        if (float(geo["forward"]) < 0.15
                and abs(float(geo["bearing"])) <= NAV_YAW_DONE_RAD):
            log("%s: the aim sits %.3f m forward and %+.2f rad off the heading; "
                "no base move can improve that"
                % (tag, float(geo["forward"]), float(geo["bearing"])))
            break
        if aligned and float(geo["radius"]) <= TARGET_RADIAL_M + NAV_STOP_GAP_M:
            if probe is None:
                reached = True
                log("%s: aim at a %.3f m radius, lateral %+.3f m, bearing "
                    "%+.2f rad" % (tag, float(geo["radius"]),
                                   float(geo["lateral"]),
                                   float(geo["bearing"])))
                break
            if probe():
                reached = True
                log("%s: SEAT point reachable at a %.3f m radius, lateral "
                    "%+.3f m, bearing %+.2f rad after %d base call(s)"
                    % (tag, float(geo["radius"]), float(geo["lateral"]),
                       float(geo["bearing"]), calls))
                break
            if float(geo["radius"]) <= NAV_MIN_RADIUS_M + 1e-3:
                log("%s: at the closest allowed standoff (%.3f m) and the seat "
                    "point is still unsolvable" % (tag, float(geo["radius"])))
                break
            want = max(float(geo["radius"]) - NAV_REACH_STEP_M, NAV_MIN_RADIUS_M)
            log("%s: standoff reached but the seat point is unsolvable; creeping "
                "to a %.3f m radius" % (tag, want))
        else:
            want = max(TARGET_RADIAL_M, NAV_MIN_RADIUS_M)
        need = float(geo["radius"]) - want
        forward = 0.0
        # Never drive at an aim that is beside or behind the base: turn first.
        # A creep of a few millimetres is still worth a base call: the seat probe
        # is re-run from the new pose and the stale IK cache is cleared, which is
        # exactly what the fixed three-probe budget used to prevent.
        if need > NAV_FINE_GAP_M and float(geo["forward"]) >= 0.15:
            forward = float(np.clip(need, NAV_CREEP_MIN_M, NAV_FORWARD_MAX))
        dyaw = 0.0
        if abs(float(geo["bearing"])) > NAV_YAW_DONE_RAD:
            dyaw = float(np.clip(float(geo["bearing"]), -NAV_YAW_MAX, NAV_YAW_MAX))
        lateral = 0.0
        # A turn and a sideways step both cancel the same bearing error, so while
        # the heading is off only the turn is commanded.
        if (abs(dyaw) < 1e-9
                and abs(float(geo["lateral"])) > NAV_LATERAL_TOL_M):
            lateral = float(np.clip(float(geo["lateral"]),
                                    -NAV_LATERAL_MAX, NAV_LATERAL_MAX))
        if abs(forward) + abs(lateral) + abs(dyaw) < 1e-3:
            log("%s: no base correction is warranted from this geometry" % tag)
            break
        label = "%s-call%d" % (tag, calls + 1)
        result = call(label, "navigate_relative", forward_m=forward,
                      lateral_m=lateral, delta_yaw=dyaw)
        before = np.asarray(base["pos"], dtype=float)
        after = base_frame()
        calls += 1
        _RES["nav_calls"] = int(calls)
        if after is None:
            log("%s: no base reading after the move; stopping the approach"
                % label)
            break
        # a base move invalidates every joint target solved at the old pose, and
        # every rejection recorded there: reachability is a base-pose property
        _SOLVED.clear()
        _IKFAIL.clear()
        _STUCK.clear()
        step = float(np.linalg.norm(np.asarray(after["pos"], dtype=float) - before))
        turned = 0.0
        if base.get("yaw") is not None and after.get("yaw") is not None:
            turned = abs(wrap_angle(float(after["yaw"]) - float(base["yaw"])))
        ok = bool(isinstance(result, dict) and result.get("success"))
        log("%s: navigate_relative(forward=%+.3f lateral=%+.3f yaw=%+.3f) -> "
            "success=%s, base moved %.3f m, turned %.2f rad"
            % (label, forward, lateral, dyaw, ok, step, turned))
        if not ok:
            log("%s: the planner rejected that delta; working from this standoff"
                % label)
        base = after
        if step >= NAV_MIN_STEP_M or turned >= 0.04:
            stagnant = 0
        else:
            stagnant += 1
            log("%s: the base did not advance (%d)" % (label, stagnant))
        if stagnant >= 2:
            log("%s: the base will not advance; working from this standoff" % tag)
            break
    _RES["reach_ok"] = bool(reached)
    return base


def seat(plan, tag):
    """Probe, open, pregrasp, seat behind the aim, close; verify by measurement.

    The read-only seat probe runs FIRST.  The failure class that the sampled
    traces leave open is a seat point that does not solve or does not execute;
    paying an open plus a pregrasp move before learning that only spends the
    grip window the drawer needs.
    """
    arm = plan["arm"]
    pregrasp = np.asarray(plan["pregrasp"], dtype=float)
    target = np.asarray(plan["target"], dtype=float)
    if not probe_seat(plan):
        log("%s: the seat point does not solve at this base pose; no open, no "
            "approach" % tag)
        return None
    call(tag + "-open", "open_gripper", arm)
    pre_err = go_to(plan, pregrasp, tag + "-pre", PREGRASP_TOL_M)
    if pre_err is None or pre_err > MAX_SEAT_TOL_M:
        log("%s: arm %d pregrasp not reached (%s m); no close"
            % (tag, arm, "n/a" if pre_err is None else "%.3f" % pre_err))
        return None
    seat_err = go_to(plan, target, tag + "-seat", SEAT_TOL_M)
    if seat_err is None or seat_err > MAX_SEAT_TOL_M:
        log("%s: pads measured %s from the seat point; not closing"
            % (tag, "at an unknown distance" if seat_err is None
               else "%.3f m" % seat_err))
        return None
    closed = call(tag + "-close", "close_gripper", arm)
    held = call(tag + "-held", "check_object_in_hand", arm)
    pads = fingers(arm)
    empty = bool(pads is not None and float(np.max(pads)) <= EMPTY_GRIP_RAD)
    two_sided = (pads is not None and float(np.max(pads)) < OPEN_FINGER_RAD
                 and float(np.min(pads)) > EMPTY_GRIP_RAD)
    shallow = bool(two_sided and float(np.max(pads)) <= SHALLOW_GRIP_RAD)
    _RES["pads"] = None if pads is None else np.round(pads, 4).tolist()
    log("%s: closed=%s, held=%s, pads=%s, empty=%s, two_sided=%s, shallow=%s, "
        "seat residual %.3f m, seat point %s, tilt %+.0f deg"
        % (tag, closed, held, None if pads is None else np.round(pads, 4),
           empty, two_sided, shallow, seat_err, np.round(target, 3),
           float(plan["tilt_deg"])))
    return {"closed": bool(closed), "held": bool(held), "pads": pads,
            "two_sided": bool(two_sided), "empty": empty, "shallow": shallow,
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
    advance_total = 0.0
    holding = False
    slack = False
    z_part = float(plan["aim"][2])
    for index in range(MAX_PULL_STEPS):
        if not motion_ok() or _MOVE[0] <= 1 or elapsed() > T_PULL_END:
            break
        travel_at_start = float(_RES["measured_m"])
        pads = fingers(plan["arm"])
        holding = bool(pads is not None and float(np.max(pads)) > EMPTY_GRIP_RAD)
        held = call("%s-held%d" % (tag, index + 1), "check_object_in_hand",
                    plan["arm"])
        here = tcp_now(plan["arm"])
        if here is None:
            break
        target = np.asarray(here["pos"], dtype=float) + plan["n"] * step_len
        target[2] = max(z_part, float(here["pos"][2]) - MAX_VDZ_M)
        go_to(plan, target, "%s-pull%d" % (tag, index + 1), PULL_TOL_M,
              guard=PULL_JOINT_GUARD_RAD)
        after = tcp_now(plan["arm"])
        advance = 0.0
        if after is not None:
            advance = float((np.asarray(after["pos"], dtype=float)
                             - np.asarray(here["pos"], dtype=float)) @ plan["n"])
        advance_total = float(advance_total + advance)
        _RES["commanded_m"] = float(_RES["commanded_m"] + step_len)
        front_now = None
        if elapsed() < T_PULL_END and _MOVE[0] > 1:
            front_now = measure_front(reference, prompt, bxy)
        if front_now is not None and baseline is not None:
            travel = float(front_now - baseline)
            _RES["measurements"] = int(_RES["measurements"]) + 1
            if travel > float(_RES["measured_m"]):
                _RES["measured_m"] = travel
            log("%s-pull%d: advance %.3f m, held=%s, pads=%s, measured travel "
                "%.3f m (front %.3f, baseline %.3f)"
                % (tag, index + 1, advance, held,
                   None if pads is None else np.round(pads, 4),
                   float(_RES["measured_m"]), front_now, baseline))
        else:
            log("%s-pull%d: advance %.3f m, held=%s, pads=%s, no usable fresh "
                "front mask; the %.3f m command is NOT credited"
                % (tag, index + 1, advance, held,
                   None if pads is None else np.round(pads, 4), step_len))
        if float(_RES["measured_m"]) >= OPEN_TARGET_M:
            log("%s: measured travel %.3f m reached the open target"
                % (tag, float(_RES["measured_m"])))
            break
        # a one-sided shallow aperture plus a front plane that did not move is a
        # RETENTION failure, not a pull that needs more segments
        if (float(_RES["measured_m"]) - travel_at_start < MIN_ANY_GAIN_M
                and pads is not None
                and float(np.max(pads)) <= SHALLOW_GRIP_RAD):
            log("%s-pull%d: pads %s are shallow (one-sided) and the measured "
                "front did not move (%.3f -> %.3f m); abandoning this grip"
                % (tag, index + 1, np.round(pads, 4), travel_at_start,
                   float(_RES["measured_m"])))
            slack = True
            break
        if advance < 0.4 * step_len:
            stalled += 1
            step_len = RETRY_STEP_M
            if stalled >= 2:
                log("%s: the pads stopped following the segments" % tag)
                break
        else:
            stalled = 0
            if index >= 0:
                step_len = STEP_LEN_M
        if (not holding) and (not held) and advance_total < MIN_ANY_GAIN_M:
            log("%s: no reported contact, no pad pinch and no TCP advance; "
                "stop dragging" % tag)
            break
    return {"travel": float(_RES["measured_m"]), "advance": advance_total,
            "holding": holding, "slack": slack}


# -------------------------------------------------------------------- main
def observe():
    out = call("observe", "get_env_observation")
    if not isinstance(out, (tuple, list)) or len(out) < 2:
        return None, None
    try:
        rgb = np.asarray(out[0])
        depth = np.asarray(out[1])
    except Exception:  # noqa: BLE001
        return None, None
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


def seat_depth(protrusion):
    """Seat depth from the MEASURED protrusion plus an explicit straddle margin.

    A knob cloud is a thin visible patch, so half its protrusion lands the pads
    in front of the widest part of the handle: the sampled seats that closed on
    air (pads 2.5e-6..5.7e-3 rad) were seated 5..6 mm behind the front plane,
    while the successful ones pinched 0.008..0.030 rad.  The margin pushes the
    pads past the measured half depth, bounded by a floor and a ceiling.
    """
    return float(np.clip(0.5 * float(protrusion) + SEAT_MARGIN_M,
                         SEAT_DEPTH_MIN_M, SEAT_DEPTH_MAX_M))


def _run():
    rgb, _depth = observe()
    if rgb is None:
        log("no observation available; nothing to do")
        _RES["notes"].append("no observation")
        return

    base = base_frame()
    log("base world %s" % (None if base is None else np.round(base["pos"], 3)))
    frame = locate_panel(prompts=PANEL_PROMPTS, bxy=base_xyz())
    if frame is None:
        log("drawer front not localized; ending without motion")
        _RES["notes"].append("no drawer front")
        return
    prompt = frame["prompt"]

    knob = locate_knob(frame, rgb)
    depth = SEAT_DEPTH_MIN_M
    if knob is not None:
        aim = np.asarray(knob["aim"], dtype=float).reshape(3)
        depth = seat_depth(knob["protrusion"])
        _RES["handle_source"] = knob.get("source")
        log("knob aim %s (source %s, seat depth %.3f m, %s m base radius)"
            % (np.round(aim, 3), knob.get("source"), depth,
               "n/a" if horizontal_radius(base, aim) is None
               else "%.3f" % horizontal_radius(base, aim)))
    else:
        aim = face_point(frame)
        log("no knob localized in the initial view; the drawer front is the aim")
    if aim is None:
        log("no aim available; ending without motion")
        _RES["notes"].append("no aim")
        return

    arm = 0
    probe_plan = contact_plan(aim, frame["n"], frame["t"], arm, depth,
                              TILT_STRAIGHT, "handle", "aim")
    base = approach(base, aim, probe=lambda: probe_seat(probe_plan, _PROBE), tag="nav")
    _RES["radius_m"] = horizontal_radius(base, aim)
    log("approach done after %d base call(s); reach_ok=%s, aim at a %s m radius"
        % (int(_RES["nav_calls"]), _RES["reach_ok"],
           None if _RES["radius_m"] is None else "%.3f" % float(_RES["radius_m"])))

    rgb, _depth = observe()
    bxy = base_xyz()
    fresh = relocalize(frame, bxy)
    if fresh is not frame:
        frame = fresh
        prompt = frame["prompt"]
    knob = locate_knob(frame, rgb) if rgb is not None else None
    if knob is not None:
        measured = np.asarray(knob["aim"], dtype=float).reshape(3)
        delta = float(np.linalg.norm(measured - aim))
        n_pts = int(knob.get("n_points") or 0)
        if delta <= AIM_JUMP_ACCEPT_M:
            aim = 0.5 * (aim + measured)
            depth = seat_depth(knob["protrusion"])
            log("knob re-measured %s (%.3f m from the parked estimate); using "
                "the midpoint %s" % (np.round(measured, 3), delta,
                                     np.round(aim, 3)))
            _RES["handle_source"] = knob.get("source")
        elif delta > AIM_JUMP_HARD_M and n_pts < AIM_JUMP_MIN_PTS:
            log("knob re-measured %s but that is %.3f m from the parked estimate "
                "with only %d point(s); keeping the running estimate %s"
                % (np.round(measured, 3), delta, n_pts, np.round(aim, 3)))
        else:
            step = float(np.clip(delta, AIM_JUMP_ACCEPT_M, AIM_JUMP_HARD_M))
            aim = np.asarray(aim, dtype=float) + (measured - aim) * (step / delta)
            depth = seat_depth(knob["protrusion"])
            log("knob re-measured %s, %.3f m from the parked estimate with %d "
                "point(s); moving the aim by a bounded %.3f m step to %s"
                % (np.round(measured, 3), delta, n_pts, step, np.round(aim, 3)))
            _RES["handle_source"] = knob.get("source")
    else:
        log("knob not re-measured from the new standoff; keeping %s"
            % np.round(aim, 3))

    # variant ladder: straight left arm first, then bounded pitched / other-arm
    variants = list(RECOVER_VARIANTS)
    tilt = TILT_STRAIGHT
    recover_idx = 0
    for v_index, (want_arm, want_tilt) in enumerate(variants):
        if _IK[0] <= 2 or elapsed() > T_SEAT_END:
            log("probe budget spent; stopping the variant search")
            break
        candidate = contact_plan(aim, frame["n"], frame["t"], want_arm, depth,
                                 want_tilt, "handle", _RES["handle_source"] or "aim")
        if probe_seat(candidate):
            arm = want_arm
            tilt = want_tilt
            recover_idx = v_index
            log("reachable grip variant: arm %d, tilt %+.0f deg"
                % (arm, tilt))
            break
        log("grip variant arm %d tilt %+.0f deg: the seat point does not solve"
            % (want_arm, want_tilt))
    _RES["tilt_deg"] = float(tilt)

    baseline = measure_front(frame, prompt, bxy)
    if baseline is None:
        log("front-plane baseline unavailable; measured travel will stay 0")
    else:
        log("front-plane baseline %.3f m" % baseline)

    attempts = 0
    tries = 0
    # re-seat offsets from the MEASURED knob tangential span; the fixed
    # millimetre grid survives only as the fallback when no span was measured
    span_t = 0.0 if knob is None else float(knob.get("span_t") or 0.0)
    off_a = float(np.clip(0.5 * span_t, RESEAT_OFF_MIN_M, RESEAT_OFF_MAX_M))
    _RES["span_t"] = float(span_t)
    _RES["reseat_off_m"] = float(off_a)
    if span_t > 0.0:
        ladder = ((0.000, 0.000), (off_a, 0.000), (-off_a, 0.000),
                  (0.000, 0.006), (0.000, -0.006))
        log("re-seat ladder from the measured knob span %.3f m: tangential "
            "offsets %+.3f / %+.3f m" % (span_t, off_a, -off_a))
    else:
        ladder = GRIP_TRIES
        log("no knob span measured; the fixed re-seat grid is the fallback")
    for offset, extra_depth in ladder:
        if attempts >= MAX_ATTEMPTS or tries >= MAX_PLAN_TRIES:
            break
        if not motion_ok() or elapsed() > T_SEAT_END:
            log("seat window closed after %d plan(s)" % tries)
            break
        tries += 1
        plan = contact_plan(np.asarray(aim, dtype=float) + frame["t"] * float(offset),
                            frame["n"], frame["t"], arm,
                            max(0.003, float(depth) + float(extra_depth)),
                            tilt, "handle", _RES["handle_source"] or "aim")
        tag = "grip%d[%+0.3f/%+0.3f]" % (tries, float(offset), float(extra_depth))
        log("%s: arm %d, aim %s, %.3f m behind the measured face, tilt %+.0f "
            "deg, pregrasp %s"
            % (tag, int(arm), np.round(plan["aim"], 3), float(plan["depth"]),
               float(plan["tilt_deg"]), np.round(plan["pregrasp"], 3)))
        try:
            seated = seat(plan, tag)
        except Exception as exc:  # noqa: BLE001 - one grip must not end the run
            log("%s: seat raised %r" % (tag, exc))
            seated = None
        if seated is None:
            log("%s: plan rejected (%d of %d plan tries used)"
                % (tag, tries, MAX_PLAN_TRIES))
            # the seat did not EXECUTE here: change the approach ORIENTATION
            # (finally the arm) instead of sliding the aim along the tangent at
            # the orientation that just failed to execute
            if recover_idx < len(RECOVER_VARIANTS) - 1:
                recover_idx += 1
                arm, tilt = RECOVER_VARIANTS[recover_idx]
                _RES["orientation_retries"] = int(_RES["orientation_retries"]) + 1
                _RES["tilt_deg"] = float(tilt)
                log("%s: next try changes the approach orientation to arm %d, "
                    "tilt %+.0f deg" % (tag, int(arm), float(tilt)))
            continue
        # the aperture decides, not the close command's return value: a seat is
        # only given a drag budget when BOTH pads read above the empty threshold
        if seated["empty"] or not seated["two_sided"]:
            _RES["grips_rejected"] = int(_RES["grips_rejected"]) + 1
            log("%s: measured aperture %s is %s; no drag segment from this seat "
                "(%d of %d plan tries used)"
                % (tag, _RES["pads"],
                   "both pads on air" if seated["empty"] else "not two-sided",
                   tries, MAX_PLAN_TRIES))
            call(tag + "-reopen", "open_gripper", arm)
            continue
        attempts += 1
        _RES["attempts"] = int(attempts)
        if seated.get("shallow"):
            log("%s: aperture %s is two-sided but shallow (<= %.3f rad); the pull "
                "loop must show measured travel at the first segment"
                % (tag, _RES["pads"], SHALLOW_GRIP_RAD))
        before_attempt = float(_RES["measured_m"])
        outcome = pull(plan, frame, prompt, baseline, tag, bxy)
        # the gain of THIS attempt: the episode-level maximum cannot say whether
        # this grip moved anything (an earlier attempt may already have scored)
        gain = float(_RES["measured_m"]) - float(before_attempt)
        if float(outcome["travel"]) >= OPEN_TARGET_M:
            break
        if float(outcome["advance"]) >= 0.050 and outcome["holding"]:
            log("%s: the pads still straddle the part after %.3f m of TCP "
                "travel; keeping this grip" % (tag, float(outcome["advance"])))
            break
        if (gain < MIN_ANY_GAIN_M and not seated["empty"] and _SHIFT[0] > 0
                and motion_ok() and elapsed() <= T_SEAT_END):
            # the pads read as holding something but the MEASURED front did not
            # move: instead of another seat from this base pose, side-step the
            # base along the measured panel direction and re-localize
            log("%s: two-sided aperture %s but this attempt moved the measured "
                "front %.3f m; side-stepping the base instead of re-seating "
                "from the same pose" % (tag, _RES["pads"], gain))
            call(tag + "-shift-open", "open_gripper", arm)
            shifted = shift_base(frame, tag)
            if shifted is not None:
                observe()
                bxy = base_xyz()
                fresh = relocalize(frame, bxy)
                if fresh is not frame:
                    frame = fresh
                    prompt = frame["prompt"]
                log("%s: base side-stepped %+.3f m along the measured panel "
                    "tangent; re-seating from the new pose" % (tag, shifted["along"]))
                continue
            log("%s: the base side-step was not achieved; the re-seat ladder "
                "continues from the measured pose" % tag)
        if outcome.get("slack"):
            _RES["slack"] = int(_RES["slack"]) + 1
            log("%s: shallow one-sided aperture with no measured travel; "
                "re-seating instead of dragging on" % tag)
        else:
            log("%s: the drawer front did not follow this grip (advance %.3f m, "
                "pads %s)" % (tag, float(outcome["advance"]),
                              _RES["pads"]))
        call(tag + "-reopen", "open_gripper", arm)

    _RES["opened_m"] = float(_RES["measured_m"])
    log("RESULT %s" % _RES)


def run_task(public, tools):
    """Entry point: public carries the authorized Lift2 operations."""
    reset(public)
    try:
        _run()
    except Exception:  # noqa: BLE001 - never let a policy error fail the episode
        log("policy raised:\n%s" % traceback.format_exc())
        _RES["notes"].append("exception")
    finally:
        _RES["seconds"] = round(elapsed(), 2)
        log("END %s" % _RES)
    return dict(_RES)

```

## trace_sources

[{"execution_id": "35ae6044fd45282c48761563bce4dfb8b245a41b6d947a5a0731f1ccd8688b70", "view_program_id": "2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0", "source_program_hash": "2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0", "record_id": "global:T01", "source_query": {"source": "sample:2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0"}}, {"execution_id": "acaf36ac5e6fa3c98d5c8b75c40e78d685d7ab5dc2a6f1c3b4766cca593d4813", "view_program_id": "db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d", "source_program_hash": "db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d", "record_id": "global:T02", "source_query": {"source": "sample:db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d"}}, {"execution_id": "4a3a5630ff2e5d111ed0d16c6eaa4e0238567bb0e08bb518284b0dfde4d49d87", "view_program_id": "db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d", "source_program_hash": "db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d", "record_id": "global:T03", "source_query": {"source": "sample:db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d"}}, {"execution_id": "7a0e4c1f52385a6ab8d25444153c54bba7092aa49672e87b5455a822bd8699e4", "view_program_id": "f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44", "source_program_hash": "f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44", "record_id": "global:T04", "source_query": {"source": "sample:f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44"}}, {"execution_id": "f8b143488981aa4c45388001648e15caf8ac48aead5eabad9562a63a8161142b", "view_program_id": "f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44", "source_program_hash": "f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44", "record_id": "global:T05", "source_query": {"source": "sample:f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44"}}, {"execution_id": "e3af57ee50a98a895f9326702732852d55c89e29b31b188a36926b8d6f5c7754", "view_program_id": "2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0", "source_program_hash": "2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0", "record_id": "global:T06", "source_query": {"source": "sample:2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0"}}, {"execution_id": "83d2dad3474d7e464ee115a8ff00456a958d8e783a3c148f9fe8ab955b9c5227", "view_program_id": "f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85", "source_program_hash": "f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85", "record_id": "global:T07", "source_query": {"source": "sample:f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85"}}, {"execution_id": "0ab749467396889df54ab9e8806f42bdb83af88bd167a13cd428dca40278067e", "view_program_id": "f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85", "source_program_hash": "f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85", "record_id": "global:T08", "source_query": {"source": "sample:f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85"}}, {"execution_id": "96a3db8acde850c7712f52c616e8049df8669e5962138c93623df965cb43ac68", "view_program_id": "f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85", "source_program_hash": "f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85", "record_id": "global:T09", "source_query": {"source": "sample:f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85"}}, {"execution_id": "4f400228e1ad7b64bb37ba52d3302987e8a1c12a2575d78c59cdfdaf75daf7d6", "view_program_id": "f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44", "source_program_hash": "f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44", "record_id": "global:T10", "source_query": {"source": "sample:f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44"}}, {"execution_id": "8ad0cb591d994e2c98ec28793328bc2261b9b03ee937c8eab0a94559e75c9f74", "view_program_id": "db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d", "source_program_hash": "db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d", "record_id": "global:T11", "source_query": {"source": "sample:db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d"}}, {"execution_id": "98902bd02d77f22ce5f50c63b3160296c418d7aba6425733f5aaabbbcaea68f6", "view_program_id": "db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d", "source_program_hash": "db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d", "record_id": "global:T12", "source_query": {"source": "sample:db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d"}}, {"execution_id": "377feaf9e851491bea89a4cabd7b42625837f600beb861e006ae5fb570a15fcc", "view_program_id": "2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0", "source_program_hash": "2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0", "record_id": "global:T13", "source_query": {"source": "sample:2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0"}}, {"execution_id": "5e825aa40ac9ba23a50706f6b432de579067a4f054d545b70726e20fa9264d72", "view_program_id": "2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0", "source_program_hash": "2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0", "record_id": "global:T14", "source_query": {"source": "sample:2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0"}}, {"execution_id": "bd0a7e632e074c5efc901d15954677ce0432d391f65fe2d5d9607d199d2d3a6d", "view_program_id": "f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44", "source_program_hash": "f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44", "record_id": "global:T15", "source_query": {"source": "sample:f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44"}}, {"execution_id": "d09512cf6699d8689e146e214466fb7c9493f3ff8e5a54b4f01b541bf4a2e183", "view_program_id": "f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85", "source_program_hash": "f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85", "record_id": "global:T16", "source_query": {"source": "sample:f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85"}}, {"execution_id": "bc951e0504d3b7ea1fb34053872588b975e75a01271d7fb88539ebdc7358e20a", "view_program_id": "f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44", "source_program_hash": "f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44", "record_id": "global:T17", "source_query": {"source": "sample:f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44"}}, {"execution_id": "cdc96313006e0f821c97576e27c26310ba478417f5c4e5bb0af866a29eb746c5", "view_program_id": "2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0", "source_program_hash": "2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0", "record_id": "global:T18", "source_query": {"source": "sample:2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0"}}, {"execution_id": "b03713879551a986f8a8f1fb709d3d563062ff9edd4da581796545f16c453072", "view_program_id": "db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d", "source_program_hash": "db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d", "record_id": "global:T19", "source_query": {"source": "sample:db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d"}}, {"execution_id": "a973dc99b7188ce981ff13fa0274c0f70bd9d643832face163663fc936dc453b", "view_program_id": "db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d", "source_program_hash": "db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d", "record_id": "global:T20", "source_query": {"source": "sample:db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d"}}, {"execution_id": "cf87970a106e406b1cf92e405608ddd17c68d01523ab648b588328f965d40577", "view_program_id": "2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0", "source_program_hash": "2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0", "record_id": "global:T21", "source_query": {"source": "sample:2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0"}}, {"execution_id": "6143db7db9be4bc0825ba69f8ab13bccc18d1b096e957bc95d705d5ded19cd3d", "view_program_id": "f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85", "source_program_hash": "f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85", "record_id": "global:T22", "source_query": {"source": "sample:f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85"}}, {"execution_id": "4b8859797f61505870aac13f1506c825422b76eadb16ada54ee9a48931cd634f", "view_program_id": "f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85", "source_program_hash": "f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85", "record_id": "global:T23", "source_query": {"source": "sample:f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85"}}, {"execution_id": "4dba2432afd57bf0a8dc7ee447ab16f619e39c2a8ab1d80a1a7bc151a3ea5a3e", "view_program_id": "db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d", "source_program_hash": "db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d", "record_id": "global:T24", "source_query": {"source": "sample:db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d"}}, {"execution_id": "144ee0291f28e90dacd916a4f51e304fe4d43534927394526d1078f071c4f4f7", "view_program_id": "f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85", "source_program_hash": "f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85", "record_id": "global:T25", "source_query": {"source": "sample:f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85"}}, {"execution_id": "8ba0694ace4284e0b3588f9aac56747a0c820423c07bd4a140f4e6a1010ebe95", "view_program_id": "2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0", "source_program_hash": "2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0", "record_id": "global:T26", "source_query": {"source": "sample:2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0"}}, {"execution_id": "af4567ccab8ef084d9a6132aa3376572efd45c3cc19aed7dc4522424a7924575", "view_program_id": "2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0", "source_program_hash": "2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0", "record_id": "global:T27", "source_query": {"source": "sample:2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0"}}, {"execution_id": "c99dccc79f4ad19fe536dfcccd8aa96ee86e799f8a61e42151ea6e4d1bb89f9d", "view_program_id": "db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d", "source_program_hash": "db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d", "record_id": "global:T28", "source_query": {"source": "sample:db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d"}}, {"execution_id": "54e569cc1abc50e83284da31d9a3a34bd41a8517b8af5f6c4cc21dca539e8a8c", "view_program_id": "f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44", "source_program_hash": "f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44", "record_id": "global:T29", "source_query": {"source": "sample:f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44"}}, {"execution_id": "37ea5a1dfb350507db21aadee33724c0f6e989e1dd5138d4d662b1457dc02eba", "view_program_id": "2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0", "source_program_hash": "2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0", "record_id": "global:T30", "source_query": {"source": "sample:2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0"}}, {"execution_id": "6c1886222b575f19de393fa1cb40aea5c231eca1272d7055cee62eca03e8dd64", "view_program_id": "db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d", "source_program_hash": "db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d", "record_id": "global:T31", "source_query": {"source": "sample:db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d"}}, {"execution_id": "92ddb28f15fba677e85059c3bc8ac232127063541bc6610bb546fb9cae858b67", "view_program_id": "f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85", "source_program_hash": "f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85", "record_id": "global:T32", "source_query": {"source": "sample:f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85"}}, {"execution_id": "1b9bb3a5e3c91032a73d471d82494237e5f8870559594c1c8a14e62bd1a25f5f", "view_program_id": "f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44", "source_program_hash": "f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44", "record_id": "global:T33", "source_query": {"source": "sample:f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44"}}, {"execution_id": "b2ed4245c29c9b6fdc266cb550219b3f43815c03e40085f25cb5478c907e2cf0", "view_program_id": "f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85", "source_program_hash": "f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85", "record_id": "global:T34", "source_query": {"source": "sample:f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85"}}, {"execution_id": "bfb91262d9dba851a3ae5c2f15755f65c9c88686998e5a321188c25ca42a1aab", "view_program_id": "2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0", "source_program_hash": "2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0", "record_id": "global:T35", "source_query": {"source": "sample:2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0"}}, {"execution_id": "8f1f0356563ce6315bbc46ff082d8c5009970986749a65eabc9440e36dbd59c1", "view_program_id": "f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44", "source_program_hash": "f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44", "record_id": "global:T36", "source_query": {"source": "sample:f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44"}}]

## sampled_programs

[{"source_program_hash": "2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0", "record_ids": ["global:T01", "global:T06", "global:T13", "global:T14", "global:T18", "global:T21", "global:T26", "global:T27", "global:T30", "global:T35"], "execution_ids": ["35ae6044fd45282c48761563bce4dfb8b245a41b6d947a5a0731f1ccd8688b70", "e3af57ee50a98a895f9326702732852d55c89e29b31b188a36926b8d6f5c7754", "377feaf9e851491bea89a4cabd7b42625837f600beb861e006ae5fb570a15fcc", "5e825aa40ac9ba23a50706f6b432de579067a4f054d545b70726e20fa9264d72", "cdc96313006e0f821c97576e27c26310ba478417f5c4e5bb0af866a29eb746c5", "cf87970a106e406b1cf92e405608ddd17c68d01523ab648b588328f965d40577", "8ba0694ace4284e0b3588f9aac56747a0c820423c07bd4a140f4e6a1010ebe95", "af4567ccab8ef084d9a6132aa3376572efd45c3cc19aed7dc4522424a7924575", "37ea5a1dfb350507db21aadee33724c0f6e989e1dd5138d4d662b1457dc02eba", "bfb91262d9dba851a3ae5c2f15755f65c9c88686998e5a321188c25ca42a1aab"], "view_program_ids": ["2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0"], "source_query": {"source": "sample:2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0"}}, {"source_program_hash": "db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d", "record_ids": ["global:T02", "global:T03", "global:T11", "global:T12", "global:T19", "global:T20", "global:T24", "global:T28", "global:T31"], "execution_ids": ["acaf36ac5e6fa3c98d5c8b75c40e78d685d7ab5dc2a6f1c3b4766cca593d4813", "4a3a5630ff2e5d111ed0d16c6eaa4e0238567bb0e08bb518284b0dfde4d49d87", "8ad0cb591d994e2c98ec28793328bc2261b9b03ee937c8eab0a94559e75c9f74", "98902bd02d77f22ce5f50c63b3160296c418d7aba6425733f5aaabbbcaea68f6", "b03713879551a986f8a8f1fb709d3d563062ff9edd4da581796545f16c453072", "a973dc99b7188ce981ff13fa0274c0f70bd9d643832face163663fc936dc453b", "4dba2432afd57bf0a8dc7ee447ab16f619e39c2a8ab1d80a1a7bc151a3ea5a3e", "c99dccc79f4ad19fe536dfcccd8aa96ee86e799f8a61e42151ea6e4d1bb89f9d", "6c1886222b575f19de393fa1cb40aea5c231eca1272d7055cee62eca03e8dd64"], "view_program_ids": ["db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d"], "source_query": {"source": "sample:db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d"}}, {"source_program_hash": "f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44", "record_ids": ["global:T04", "global:T05", "global:T10", "global:T15", "global:T17", "global:T29", "global:T33", "global:T36"], "execution_ids": ["7a0e4c1f52385a6ab8d25444153c54bba7092aa49672e87b5455a822bd8699e4", "f8b143488981aa4c45388001648e15caf8ac48aead5eabad9562a63a8161142b", "4f400228e1ad7b64bb37ba52d3302987e8a1c12a2575d78c59cdfdaf75daf7d6", "bd0a7e632e074c5efc901d15954677ce0432d391f65fe2d5d9607d199d2d3a6d", "bc951e0504d3b7ea1fb34053872588b975e75a01271d7fb88539ebdc7358e20a", "54e569cc1abc50e83284da31d9a3a34bd41a8517b8af5f6c4cc21dca539e8a8c", "1b9bb3a5e3c91032a73d471d82494237e5f8870559594c1c8a14e62bd1a25f5f", "8f1f0356563ce6315bbc46ff082d8c5009970986749a65eabc9440e36dbd59c1"], "view_program_ids": ["f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44"], "source_query": {"source": "sample:f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44"}}, {"source_program_hash": "f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85", "record_ids": ["global:T07", "global:T08", "global:T09", "global:T16", "global:T22", "global:T23", "global:T25", "global:T32", "global:T34"], "execution_ids": ["83d2dad3474d7e464ee115a8ff00456a958d8e783a3c148f9fe8ab955b9c5227", "0ab749467396889df54ab9e8806f42bdb83af88bd167a13cd428dca40278067e", "96a3db8acde850c7712f52c616e8049df8669e5962138c93623df965cb43ac68", "d09512cf6699d8689e146e214466fb7c9493f3ff8e5a54b4f01b541bf4a2e183", "6143db7db9be4bc0825ba69f8ab13bccc18d1b096e957bc95d705d5ded19cd3d", "4b8859797f61505870aac13f1506c825422b76eadb16ada54ee9a48931cd634f", "144ee0291f28e90dacd916a4f51e304fe4d43534927394526d1078f071c4f4f7", "92ddb28f15fba677e85059c3bc8ac232127063541bc6610bb546fb9cae858b67", "b2ed4245c29c9b6fdc266cb550219b3f43815c03e40085f25cb5478c907e2cf0"], "view_program_ids": ["f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85"], "source_query": {"source": "sample:f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85"}}]

## Available materials

{"available_sections": ["analysis_summary", "candidate_associations", "candidate_contracts", "coordinate_definitions", "deliverables", "feedback", "incumbent_sample_coverage", "objective", "pool_notes", "problem_summaries", "program", "program_results", "program_source", "record_binding", "record_summary", "results", "sampled_programs", "tools", "trace_sources"], "sources": ["incumbent", "program:policy.py", "runtime:ours_public_api.py", "runtime:public_codec.py", "runtime:runtime.py", "runtime:validation.py", "sample:2c0a6ec11e592e8cbe6a824da4b476e4da3f582f0f0e9d3e0af86263326c6fb0", "sample:db4d4f3d707a54f2a493063771243aec32bf4cddaf8fd4120622d07d56a9069d", "sample:f0222028aab4f0079b809c9f9e76381d0fc258562241ba94f2a91fc39aae9c44", "sample:f747fc0991d8dd7df23a64a8b00743851eaa5d9737db408923c64829bfd02f85"], "query_types": ["sections", "tools", "records", "source"]}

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

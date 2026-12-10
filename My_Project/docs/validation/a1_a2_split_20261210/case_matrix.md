# 65 项用例与当时检查方法

开发测试脚本已按用户要求清理，下列方法名仅保留当时的验收映射。结果见最终验收 JSON、专项和全量日志；模拟的是 writer/provider/physics 运输，prepare、自测、接受、评分与 OS 隔离均执行真实 CPU 路径。每项可复用多个已有方法，非每项新增一个框架。

| ID | 场景 | 当时检查方法 |
|---|---|---|
| C01 | 合法功能失败输出仍READY | `test_a1_a2_split.VersionsAndNative.test_C01_C02_C03_T03_native_functional_calibration_and_repair` |
| C02 | 修critic后失败False、成功True且更高分 | `test_a1_a2_split.VersionsAndNative.test_C01_C02_C03_T03_native_functional_calibration_and_repair` |
| C03 | 好坏同分/反向 | `test_a1_a2_split.VersionsAndNative.test_C01_C02_C03_T03_native_functional_calibration_and_repair` |
| C04 | 用非法schema/拒绝冒充functional_failure | `test_a1_a2_split.VersionsAndNative.test_C04_C06_missing_or_illegal_calibration_is_rejected` |
| C05 | 唯一正确答案但有方法搜索空间 | `test_a1_a2_split.SplitStages.test_S02_S06_T01_T02_one_actual_chain_and_public_a3` |
| C06 | 无诚实同I/O旧方法基线 | `test_a1_a2_split.VersionsAndNative.test_C04_C06_missing_or_illegal_calibration_is_rejected` |
| C07 | 无解case或正确拒绝 | `test_inner_loop_correctness.PreparationAndSubgoals.test_declared_rejection_chain_is_reachable_and_filtering_fails` |
| C08 | 弱/空/难但合法公开输入 | `test_inner_loop_correctness.PreparationAndSubgoals.test_legal_difficult_inputs_reach_original_sampler_and_public_disk_values` |
| C09 | 公开输入完整、缺私有评价参考 | `test_a12_critic_self_test.A2CriticSelfTest.test_binding_and_explicit_functions_keep_low_scores_and_missing_effect_unknown` |
| C10 | 合成fixture混入正式case | `test_codex_optimization.CodexOptimization.test_t16_t29_frozen_schema_and_plan_roundtrip_and_tampering_rejected` |
| C11 | evaluate与output_quality功能条件不一致 | `test_inner_loop_correctness.NativeFunctionalAcceptance.test_shared_assessment_and_independent_bad_function_rejections` |
| C12 | 子目标schema合法但整体功能失败 | `test_inner_loop_correctness.PreparationAndSubgoals.test_schema_guaranteed_subgoal_can_pass_without_overall_ready` |
| C13 | execution_effect未到checkpoint/缺测/强停 | `test_inner_loop_correctness.BusinessContext.test_sealed_closed_and_interrupted_scopes_recover_original_anchor` |
| C14 | 用历史后效给替代输出评分 | `test_inner_loop_correctness.IndependentEffectAndDisplay.test_output_quality_pass_does_not_turn_failed_action_into_pass` |
| C15 | 只改置信度/解释标签、不改实际功能 | `test_inner_loop_correctness.NativeFunctionalAcceptance.test_label_cannot_improve_unchanged_numeric_output` |
| C16 | 检查失败后部分项未执行 | `test_a12_critic_self_test.A2CriticSelfTest.test_import_failure_reports_unfinished_selected_checks` |
| C17 | A3首轮真正全达标 / 未达标 | `test_problem_evolution.ProblemEvolution.test_second_round_ready_and_three_problem_nine_round_cache` |
| C18 | A3发现critic缺陷 | `test_a1_a2_split.SplitStages.test_S12_P11_accepted_resume_uses_seals_and_fixed_versions`<br>`record_acceptance.chain` |
| M01 | Fix 只有 public calls，没有 generated Q effects | `test_a1_a2_split.SplitStages.test_S02_S06_T01_T02_one_actual_chain_and_public_a3` |
| M02 | trace 同时是 Q 命中和 A1 anchor | `test_a1_a2_split.EvidenceAndUsage.test_M02_anchor_background_does_not_create_q_effects` |
| M03 | global 引用在 direction 重编号 | `test_a1_a2_split.SplitStages.test_S03_M03_M04_M05_same_q_independent_anchor_views` |
| M04 | 相同 Q 不同 anchors / 相同 Q 相同 anchors | `test_a1_a2_split.SplitStages.test_S03_M03_M04_M05_same_q_independent_anchor_views` |
| M05 | A2 请求未选 execution 或 p02 case | `test_a1_a2_split.SplitStages.test_S03_M03_M04_M05_same_q_independent_anchor_views` |
| M06 | 同 trace 早期合法 context / 跨执行或未来 context | `test_context_bindings.OrderedBindings.test_nearest_same_execution_strict_past_and_exact_entity`<br>`test_context_bindings.OrderedBindings.test_gap_counts_public_invocations_and_never_falls_back` |
| M07 | 同一公开输入在线/离线使用 | `test_inner_loop_correctness.BusinessContext.test_projection_codec_bindings_idempotence_and_original_leaves` |
| M08 | L2 普通值和 L3 大数组混合 | `test_three_level_records.ThreeLevelReader.test_l1_is_compact_and_l2_small_values_do_not_load_l3` |
| M09 | A3 挂载由 A2 公共投影生成 | `test_a1_a2_split.SplitStages.test_S02_S06_T01_T02_one_actual_chain_and_public_a3` |
| M10 | 参考未发布但原记录存在 | `test_a1_a2_split.EvidenceAndUsage.test_M10_M11_M13_inventory_reads_only_small_index_once` |
| M11 | 无privateindex但context有capture_id | `test_a1_a2_split.EvidenceAndUsage.test_M11_no_private_index_with_capture_is_unavailable`<br>`test_reference_boundaries.CriticEvidenceBoundaries.test_payload_checksum_failure_remains_error_in_both_paths` |
| M12 | 多相机，输入帧不属于reference subject相机 | `test_a1_a2_split.EvidenceAndUsage.test_M12_reference_subject_camera_uses_its_own_frame` |
| M13 | 批量同源inventory查询+分页 | `test_a1_a2_split.EvidenceAndUsage.test_M10_M11_M13_inventory_reads_only_small_index_once`<br>`test_reader_tool_feedback.ReaderContinuations.test_generated_queries_keep_selectors_projection_and_export_identity` |
| M14 | 工作包结构检查 | `test_package_io.PackagePreparationIO.test_six_history_sets_shared_catalog_single_reads_and_stage_references` |
| P01 | prepare V1 后相同请求重试 | `test_a1_a2_split.VersionsAndNative.test_P01_P02_P03_P04_T06_current_versions_and_receipts` |
| P02 | 改 target/preparer 后未prepare | `test_a1_a2_split.VersionsAndNative.test_P01_P02_P03_P04_T06_current_versions_and_receipts` |
| P03 | 修preparer后prepare V2 | `test_a1_a2_split.VersionsAndNative.test_P01_P02_P03_P04_T06_current_versions_and_receipts` |
| P04 | 只改critic/fixtures | `test_a1_a2_split.VersionsAndNative.test_P01_P02_P03_P04_T06_current_versions_and_receipts` |
| P05 | V2失败/零case | `test_a1_a2_split.VersionsAndNative.test_P05_failed_new_draft_cannot_expose_old_cases` |
| P06 | 别名切换前/切换后head写前中断 | `test_a1_a2_split.VersionsAndNative.test_P06_atomic_alias_head_interruption_requires_explicit_repair` |
| P07 | 自测期间改源/输入/submit/notes | `test_a1_a2_split.VersionsAndNative.test_P07_P08_submit_notes_and_siblings_binding` |
| P08 | 兄弟 A2 文件变化 | `test_a1_a2_split.VersionsAndNative.test_P07_P08_submit_notes_and_siblings_binding` |
| P09 | eligible最终seal后epoch发布到一半中断 | `test_a1_a2_split.SplitStages.test_P09_P10_partial_acceptance_recovers_only_eligible_seal` |
| P10 | 普通 interrupted seal / writer未停 / 非eligible | `test_a1_a2_split.SplitStages.test_P09_P10_partial_acceptance_recovers_only_eligible_seal` |
| P11 | 已accepted后草稿变化或head变化 | `test_a1_a2_split.SplitStages.test_S12_P11_accepted_resume_uses_seals_and_fixed_versions` |
| P12 | 新runtime恢复旧A12已issued会话 | `test_stage_sessions.StageSessions.test_legacy_frozen_input_is_not_migrated_to_new_conversation` |
| S01 | A1 0 个问题、合法 note | `test_a1_a2_split.SplitStages.test_S01_S11_zero_problem_public_only_stage` |
| S02 | A1 一个问题 | `test_a1_a2_split.SplitStages.test_S02_S06_T01_T02_one_actual_chain_and_public_a3` |
| S03 | A1 三问题，其中同 Q 不同 anchors | `test_a1_a2_split.SplitStages.test_S03_M03_M04_M05_same_q_independent_anchor_views` |
| S04 | A1 缺 tool_goal、空必要字段、未知 Q、重复/非连续 ID | `test_a1_a2_split.SplitStages.test_S04_goal_and_reference_parser_is_strict` |
| S05 | evidence_refs 越权、路径、未知 fragment/错 packet | `test_a1_a2_split.SplitStages.test_S05_unknown_global_fragment_rejected_before_a2` |
| S06 | A2 prepared 根五文件+submit+当前receipt | `test_a1_a2_split.SplitStages.test_S02_S06_T01_T02_one_actual_chain_and_public_a3` |
| S07 | prepared 缺文件/receipt/当前准备版本 | `record_acceptance.rejected_deliveries` |
| S08 | p02 blocked，p01/p03 prepared | `test_a1_a2_split.SplitStages.test_S08_mixed_parallel_chains_preserve_problem_ids` |
| S09 | 所有问题合法 blocked | `test_a1_a2_split.SplitStages.test_S09_all_blocked_produces_explicit_unresolved_feedback` |
| S10 | A2 timeout/隔离/SHA错误/非法提交 | `test_a1_a2_split.SplitStages.test_S10_blocked_is_not_a_generic_error_catcher` |
| S11 | A1 有 packet_read host_tools，无 self_test | `test_a1_a2_split.SplitStages.test_S01_S11_zero_problem_public_only_stage` |
| S12 | summary 被篡改或来自 draft | `test_a1_a2_split.SplitStages.test_S12_P11_accepted_resume_uses_seals_and_fixed_versions` |
| T01 | 实际装配A1/A2 workspace | `test_a1_a2_split.SplitStages.test_S02_S06_T01_T02_one_actual_chain_and_public_a3` |
| T02 | A1初始/各A2初始 | `test_a1_a2_split.SplitStages.test_S02_S06_T01_T02_one_actual_chain_and_public_a3` |
| T03 | guide+materials / guide+cases 合并读 | `test_a1_a2_split.VersionsAndNative.test_C01_C02_C03_T03_native_functional_calibration_and_repair` |
| T04 | Codex CLI与DeepSeek harness transport | `test_reader_tool_feedback.StageContracts.test_a2_guides_through_codex_and_harness_transport_assembly` |
| T05 | exact query分页/修改selector后读取 | `test_reader_tool_feedback.ReaderContinuations.test_generated_queries_keep_selectors_projection_and_export_identity` |
| T06 | 同请求准备/缓存receipt/恢复 | `test_a1_a2_split.VersionsAndNative.test_P01_P02_P03_P04_T06_current_versions_and_receipts` |
| T07 | CPU装配成本脚本 | `benchmark_r2_cpu.worker` |
| T08 | usage和报告汇总 | `test_a1_a2_split.EvidenceAndUsage.test_T08_native_response_roles_keep_historical_a12_and_all_a2` |
| T09 | 原A4/A5、选择规则、validation/held-out回归 | `test_final_flow.FinalFlow.test_campaign_completes_validation_heldout_and_task_batch_barrier` |

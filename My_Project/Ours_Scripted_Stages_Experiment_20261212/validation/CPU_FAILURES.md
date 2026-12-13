CPU 开发过程失败记录：

1. H1 默认摘要测试第一次失败：mock 重复返回同一可变字典，首次摘要覆盖了 mock 的 cases 字段，第二次显式字段测试 KeyError: cases。修正测试为每次返回 deepcopy；生产 Reader 每次创建新 result，未改生产行为来通过测试。首次命令日志被后续同名重跑覆盖，以上依据当时工具输出重建。
2. H1_full_cpu_tests.txt 保留一次导入失败：test_a2_authoring 的辅助模块 score_ready_helpers 不在搜索路径。使用 PYTHONPATH=.:scripts/ours/tests 后，56项全部通过，见 H1_full_cpu_tests_pass.txt。

H3 第一次CPU验证66项，1项fixture路径错误：自测输出必须在 outputs/self_test 下，测试写到 outputs/recipe_pass，未生成summary。修正测试路径后重跑；生产规则未放宽。

# 手写任务程序

单 skill 只保留一套正式24项任务的固定程序：

- [代码、成功率与运行说明](single_skill/README.md)
- [固定代码清单与SHA-256](single_skill/MANIFEST.json)
- [384次测试记录、耗时和视频](/data-training/lyt/outputs/manual_single_skill_final_20261020/README.md)

使用公开30个Tool API、正式ASPIRE/Ours执行配置、原始16个seed和300秒策略预算。每个任务保留一个完整验证版本，成功和失败记录都保留。用户已决定接受当前结果并停止优化；整理过程不启动新评测。

组合任务当前的公开 API、600s 重测集合见 [combo_skill_formal/README.md](combo_skill_formal/README.md)。旧 `combo_skill/` 的 oracle 代码和历史成绩仅作参考，不混入新测试。

# A2 轻量化实验（2026-12-11）

状态：S/P2/W2 已实现并冻结；基线 64 项、E0 67 项、E1 70 项、E2 77 项 CPU 测试通过。三臂共 45 次实际 Stages.run 装配通过（零模型）。三臂输入 SHA 与配置绑定 check 均通过；E0 模型筛查运行中，E1/E2 按预登记顺序等待。

本轮使用新共同基线，不复用旧实验 token。所有运行记录归档于本目录，单个文件不超过 100 MB。完整执行目录为 /data-training/lyt/outputs/ours_a2_lightweight_20261211。

source_inputs.json 是实际授权输入与依赖内容 SHA 集合的汇总身份，source_inputs.json.gz 保存完整 708928 个路径的 SHA 及原不可变身份，压缩文件约 26 MB。源 resolved SHA 已核对与方案一致。

validation/ 保留 CPU 测试和失败日志；后续补全 manifest、运行统计、接受工件及独立功能结果。历史集成实验不改写。

三臂冻结提交：

- E0 / S：4218ecbf243fde7f14acc463408bf7b083bdc44c
- E1 / S+P2：b5141175112c7ef1848ea6acdc63770a9b4f07b8
- E2 / S+P2+W2：62870842d262e2f8a6c9a199f0a450f0b5b4f27d

首次筛查预登记：E0 → E1 → E2，Task12 outer_02/p01/repeat_1，并发 1；CLI 0.170.0、DeepSeek Flash/low、context 131072、压缩 104857、阶段预算 3000 秒及原两次技术修复上限不变。

独立检查器已用正确双结果夹具和故意漏掉第二个必要测量的坏夹具自验证：正确实现通过，遗漏测量被检出。此结果不代替生成 critic 的独立检查。

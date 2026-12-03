# 当前正式评测说明

旧版流程与部署正文已清理。请阅读 [三方法共同评测流程](../../BENCHMARK_WORKFLOW.md)。

任务以 `configs/benchmark/single_skill_tasks.yaml` 或 `combo_tasks.yaml` 为准；Ours 默认 `ours_default.yaml`（Codex CLI＋DeepSeek），其他方法及显式配置按所选 profile；感知服务配置为 `services_local_models.yaml` 或 `services_remote_models.yaml`，由 `services.config` 指定；使用统一入口 `./scripts/benchmark.sh`。

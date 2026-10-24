# Ours：Qwen / Codex 双后端试验

本目录是模型后端的独立入口，复用正式方法和评测流程。存储路径使用共享的 `robolab/benchmark/storage.py`，新实验写入数据盘；历史配置、源码快照和结果保持原样，新运行记录当前来源哈希。

`config.yaml` 默认选择 **Codex / gpt-6-astra / medium**，任务为 `task_31_open_doorA1` 和 `task_35_open_microwaveA`。用 `--backend qwen` 或修改 `model_backend` 切回原本的本地 Qwen。Qwen 端点继承 `benchmark_config`，也可通过 `model_backends.qwen` 覆盖；Codex 使用当前 `CODEX_HOME` 的登录或显式的 API key。账号配置、插件和历史对话不会被放入模型工作区。

两条模型路径复用相同的 `FixContinuationCampaign`、Ours 提示、方法预算、工具、Isaac 执行器和成功判定。Codex 只替换 agent session；Qwen 直接使用原 `OursAgent`。公共阶段时间预算保持 1800 秒分析加 1200 秒收尾。Codex 使用原生上下文管理，不使用 Qwen `/tokenize` 或 Qwen 专属 thinking-token 参数；不把 Qwen 的单请求 token 限制错误地当成整个 Codex 阶段上限。

## 配置和运行

在项目根目录执行，使用现有 Isaac Python：

```bash
OURS_PYTHON=/home/lyt/miniconda3/envs/lyt_isaac50/bin/python

# 只查看实际模型、任务、GPU 和输出路径，不请求服务或创建实验。
$OURS_PYTHON experiments/ours_model_backends/run.py --plan
$OURS_PYTHON experiments/ours_model_backends/run.py --backend qwen --plan

# 小规模模型接入检查：两次文件工具交付，Codex 进程重启后恢复同一 thread。
# 不启动 Isaac，不执行机器人任务。
$OURS_PYTHON experiments/ours_model_backends/run.py --smoke-model \
  --output /data-training/lyt/ours_model_backends/connection_check

# 检查 GPU 之前，先冻结 Ours 源码并原样导入两个任务的 Fix。
$OURS_PYTHON experiments/ours_model_backends/run.py --prepare-only \
  --output /data-training/lyt/ours_model_backends/door_microwave

# 正式执行本次双任务试验。按实际空闲设备指定 GPU；每任务四个 seed worker。
$OURS_PYTHON experiments/ours_model_backends/run.py --gpus 6 7 \
  --output /data-training/lyt/ours_model_backends/door_microwave

# 同一配置/源码下续跑；已消耗和失败的模型尝试不会获得免费重试。
$OURS_PYTHON experiments/ours_model_backends/run.py --gpus 6 7 \
  --output /data-training/lyt/ours_model_backends/door_microwave --resume

# 选择原 Qwen 后端，输出会进入同一试验父目录的另一个子目录。
$OURS_PYTHON experiments/ours_model_backends/run.py --backend qwen --gpus 6 7 \
  --output /data-training/lyt/ours_model_backends/door_microwave
```

输出自动分成 `<output>/codex/` 和 `<output>/qwen/`。默认父目录为 `/data-training/lyt/ours_model_backends/`，也兼容已迁移的历史双后端父目录；指向正式实验的输出路径会被拒绝。运行持有原有 benchmark 全局锁与资源锁；遇到正在运行的正式评测会退出，不会停止它或绕过锁。Qwen 的模型连接检查也遵守该锁。若希望两个机器人任务同时执行，需要两个可用的 GPU group；传一个 GPU 则排队执行两项任务。这里的两个模型后端是可选择的独立路径，不会自动同时运行两套试验。

Fix 来源为 `outputs/histroy/aspire24_single_skill_20261001_goal03`，导入代码、development findings 和最终 Fix 技能库，不导入 Evo/heldout。开发 seed 1–4，验证 seed 5–8，最终 seed 9–16；最终评测包含继承 Fix 的配对对照。

若历史任务文件只修改了 docstring，可以在独立实验配置中显式提供 `task_source_revisions`，按 task ID 声明 `source_file`、`source_sha256`、`current_sha256` 和 `reason`。导入器核验历史源码哈希，并比较去除 docstring 后的可执行 AST；任何其他语法、种子或场景身份变化仍会拒绝导入。原历史清单不改写，旧任务结果不复用，当前运行重新执行对照。

默认仍独占全局 benchmark 锁。显式 `--concurrent-with <owner-directory>` 可使用共享入口已有的并发核验：目录中的 `run.json` 必须对应真实存活的锁持有者，`resolved.json` 必须准确描述其资源，且 GPU/模型端点不得重叠。旧 `flock` 包装作业可在新实验中保存来源可核验的只读 owner 描述，保留原作业文件；不能用伪造 PID 或少报资源绕过检查。

## 验证和记录

```bash
$OURS_PYTHON -m pytest -q experiments/ours_model_backends/test_backends.py \
  tests/ours/test_delivery.py tests/ours/test_fix_continuation.py \
  tests/harness/test_codex_cli_agent.py
```

`--check` 只检查感知服务、部署程序和模型登录，不验证推理权限；`--smoke-model` 才会真实调用选定模型。模型目录或登录状态不能证明账号可以调用指定模型。Codex 的完整运行也会先自动执行模型连接检查；失败时在启动 Isaac/MPS 和消耗 Ours 搜索额度之前退出。

Codex 的阶段提示、文件工具调用、原始 app-server 事件、response 和真实 thread ID 记在各角色目录中。每个阶段持久保存期限；取消、失败和中断都会留记录。收尾阶段沿用原来的文件范围限制和交付检查，模型内置命令、联网、跨 agent 工具不作为试验工具。Codex 进程读取的系统 DNS/TLS 配置仅用于模型连接，模型的 workspace 工具保持原来的隔离策略。

Codex token 用量按累计 thread counter 的增量计量，重复通知不重复计费，已失败阶段的测得用量仍保留。完整试验的 `backend_usage.json` 为 Ours 开发阶段的 Codex token 汇总；模型预检用量另记在 `model_smoke_usage.json`，连接检查结果为 `model_smoke.json`。共享 Harness 报表没有 Codex 的逐请求/compaction 计数；这类计数在后端汇总中明确记为未知，不用共享报表里的零值解释 Codex 成本。机器人成功率仍以原 `ours/tasks/<task>/report.json` 和 `selected_result.json` 为准。

新试验默认写入 `/data-training/lyt/ours_model_backends/`。显式 `--output` 也应使用该目录下的新实验名；历史 `outputs/histroy/ours_model_backends/` 的数据盘软链接路径仍可解析。私有 Codex runtime home、沙箱、缓存和导航地图均保存在各试验目录中；恢复所需的 thread 日志不会放入模型工作区。试验结束关闭 app-server，保留恢复材料。更换账号、模型或源码时使用新试验目录。

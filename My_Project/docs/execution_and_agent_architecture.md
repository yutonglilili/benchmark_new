# 执行与 Agent 职责

manual、ASPIRE、Ours、CAP-X 的公开 Lift2 工具共用同一运行时；方法层不覆盖
持物识别、导航障碍过滤或 WorldState 几何缓存。当前共享修复的行为、缓存版本和
新旧结果比较规则见 [共享导航与几何修复](../BENCHMARK_WORKFLOW.md#shared-navigation-geometry)。
导航地图和机器人导航轮廓均排除自由可抓取小物体，门/抽屉等关节部件保留；
持物识别仍用于接触丢失停止与手臂规划附件，不新增 agent 可调用的物体真值接口。

单skill触发原生成功后，episode 标记为终止，后续运动工具会被拒绝。因此单skill
成功只验证了成功发生前的执行前缀，不能证明 helper 在持续仿真中会正常返回或完成
后续收尾。组合任务的中间阶段记录里程碑，只有最终成功才终止整个任务；复用
单skill代码时，还需验证组件的公开反馈、停止条件、正常返回和持物/手臂交接。
宿主可以记录原生阶段结果用于诊断，部署程序不能读取这些真值来决定动作。实现见
[工具终止检查](../robolab/agent_tools/registry.py)、
[终止回调绑定](../policies/ASPIRE/aspire/sim/cap/envs/simulators/lift2_robolab.py)和
[组合阶段评估](../robolab/tasks/combo_skill_tasks/common.py)。

|责任|所属实现|边界|
|---|---|---|
|入口与配置|`scripts/benchmark.py`、`robolab/benchmark/unified.py`|解析任务/服务/部署/方法配置，创建 MPS 和模型请求池，持有运行锁与取消信号。|
|Ours 方法|[campaign.py](../policies/ours/campaign.py)、[tool_pool](../policies/ours/tool_pool/)|按批次管理工具池。A1–A5 脚本化阶段使用 `stage_read`、`stage_deliver`，Host 负责读写和检查。详见 [Ours](ours/README.md)。|
|ASPIRE 方法|`robolab/benchmark/aspire.py`|决定阶段、prompt、三轮 Fix、五代 Evo、父代/最终选择、技能晋升时机；不处理 HTTP 重试或物理仿真细节。|
|Agent 会话与工具|`agent_session.py`、`model_runtime.py`、`model_policy.py`、两个后端适配、`harness_native_tools.py/.mjs` 与 `workspace_tools.py`|持久会话、阶段完成事实、公共交付检查、工具调用与错误传递；各后端使用自己的原生上下文管理。|
|Provider 与传输|`codex_runtime.py`/`codex_cli_agent.py`；可选 Harness 的 `harness_transport.mjs`|Ours 默认 Codex app-server＋DeepSeek；Harness/Qwen 为可选。所选后端处理传输、租约和 usage；参数差异见 README。|
|物理执行|`aspire_execution.py`、原生 `run_frozen_program.py` / `persistent_evaluate.py`|代码版本、seed、worker/resident 生命周期，读取原生 benchmark_results；模型不可控制 GPU 或访问 held-out 执行。|
|公开证据|`aspire_workspace.py`|只读任务/API 和指定公开源码副本，以及当前共享技能视图；发布公开 traces、summaries、RGB-D/关键帧，隔离私有几何与 predicate。独立文件副本，无 hardlink 相互覆盖。|
|最终评测与报告|`evaluation_selection.py`、`aspire_reports.py`|ASPIRE／Ours 共用 validation 编排、仅赢家 held-out；ASPIRE 平均进度优先、成功率次之，同分选最终版；Ours 仅比较成功率，同率选演化历史最优；validation 缺失保持未完成，不用 held-out 补选。|

ASPIRE 的 Harness Actor 使用官方 read/read_image/write/edit/glob/grep/bash 及 job 工具，在一个复用的工作区隔离执行器内执行，模型/API 会话在外侧；ASPIRE 的 Codex 路径接入共享工作区工具。工具进程无模型密钥、不可访问主机网络或未挂载数据，命名空间根默认只读。Actor 仅 outputs/ 与任务 /tmp 可写，Coordinator 可写 working/。Bash 与文件工具使用同一 workspace 权限范围。`inputs/replay.py` 是公开回放命令，任务进程拥有真实执行服务；Agent 不需要手写请求 JSON。`--interactive` 返回 session ID，后续片段以该 ID 继续使用原变量与物理现场；新建会话才重置。workspace 恢复时刷新程序所有的静态参考文件，保留已有研究输出和历史。Fix/Evo 的任务会话独立且连续，共享技能只有 Coordinator 提交。

原有 wave、parallel、rolling ASPIRE 主控已移除。旧三批实验包装入口与 campaign 清单已移除。冻结迁移仍是独立可选能力，不能替代当前共享 Fix 后分别演化的实验。旧单独 Responses Agent 及自写压缩循环没有正式调用者，已移除。其他研究工具不作为正式 ASPIRE 的失败回退路径。

安装目录中的 provider/SDK 修改与版本见 `configs/harness/README.md`；只复制项目仓库不能自动获得这些部署依赖修改。

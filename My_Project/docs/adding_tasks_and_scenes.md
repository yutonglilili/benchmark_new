# 新增场景与任务

## 场景

1. 为新任务选择清晰的资产目录，并在 Benchmark 任务表中显式绑定 scene_usd 与 seed_file。当前单技能原场景在 `assets/single_skill_tasks/`，组合原场景在 `assets/combo_skills_tasks/`，正式入口使用各自 optimized 目录；`assets/lyt_scenes/` 仅是旧任务约定。
2. 将场景专用物体放在其子目录；共享物体可放入 `assets/extwin/`。
3. USD 引用必须相对当前 layer，例如 `@../objects/example/model.usd@`，禁止 `/home/...` 绝对路径。
4. 完整场景需要一个 Lift2 mount prim；任务的 `RobotProfileCfg.mount_name` 必须与它同名。
5. 使用 `scripts/assets/validate_single_skill_tasks.py` 和对应 seed 校验入口检查任务场景；优化背景见[场景优化方案](assets/USD_SCENE_OPTIMIZATION_PLAN.md)。

## 任务

以任务表中同类正式任务为模板，在 single_skill_tasks 或 combo_skill_tasks 下新增任务；不要直接修改既有任务身份、冻结 seed 或成功阈值。正式 48 seed 按 12/12/24 分区，新任务须在对应任务表登记。并遵循以下规则：

- 场景路径从 `robolab.constants` 导入；
- Task 子类使用明确且唯一的类名；
- `contact_object_list` 中的名字必须能被场景 importer 暴露；
- 需要评测的任务必须定义 `terminations.success`；
- 需要分阶段分数时同时定义 `subtasks`；
- 自动技能写在 `skill_plan`，不要把轨迹硬编码在执行器中。

注册单个任务：

```python
from robolab.registrations.full_scene import (
    register_full_scene_envs,
)

register_full_scene_envs("robolab/tasks/single_skill_tasks/task_01_nav2_microwave.py")
```

## 初态与可达性验收

开关任务按实际加载的关节关闭侧与锚点重建零位。打开任务的初态须在关闭区间内。关闭任务可从有实际行程的半开状态开始。检查全量 seed 的场景哈希和分区，保持初态至少一个完整稳定窗口，确认不会直接成功。

取物场景用容器自身坐标系核对网格净空。16 的生成和验证共用 `extraction_gap`，检查顶板前缘、两侧内壁和前板。2 cm 为此任务专用的筛选值。验证接收目标时检查真实开口和支撑面，做落座、滑出和边缘反例。只改有几何证据的问题场景，保留旧版，更新正式清单和评测子集。参考[资产记录](assets/SIM_ASSET_ISSUES.md#stable-assets)。

## 成功判定

正式 Benchmark 复用[统一判定规范](benchmark/TASK_INSTRUCTION_SUCCESS_ASSET_INDEX.md#geometry-rules)和[共享几何实现](../robolab/tasks/benchmark_geometry.py)。导航使用统一距离，抓取采用指间区域相交，放置声明 surface、tray 或 inside 模式。不检查工具层接触、抬升或松手。速度由统一的稳定窗口检查。开关使用 `joint_opening.py`。组合任务同时声明阶段依赖、最终状态和计分项。自定义判定需要同时支持 `env_id=None` 的批量环境和指定 `env_id` 的单环境查询。

## 数据与推理契约

新增相机或改变 action schema 后，至少同步检查：

- `robolab/robots/lift2.py`；
- `lift2_teleop/control/lift2_mapper.py`；
- `robolab/agent_tools/` 及 CAP-X、ASPIRE、Ours 的共享执行适配；
- `lift2_teleop/replay_episodes.py` 和评测录像。

最终状态统一调用 `settled` 连续检查 0.5 秒，组合阶段通过 `after` 回填。成功只要求全部最终状态同时稳定成立。

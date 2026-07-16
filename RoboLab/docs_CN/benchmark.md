# Benchmark

RoboLab Benchmark 在三个**能力轴**和三个**难度等级**上评测通用机器人操作策略。它包含定义在 [`robolab/tasks/benchmark/`](../robolab/tasks/benchmark/) 中的 **120 个任务**。

## 概览

| 统计项 | 数值 |
|:--|:--|
| 任务数 | 120 |
| 每个任务平均子任务数 | 2.02 |
| 每个任务平均物体数 | 9.0 |
| 平均难度分数 | 2.90 |
| 评测时间 | 约 40 GPU 小时 / 120 个任务（假设推理 step 约 200ms） |
| 平均速度 | 1.4 it/s（假设推理 step 约 200ms） |

难度分布：**simple** 64（53.3%）· **moderate** 39（32.5%）· **complex** 17（14.2%）

## 能力轴

该 benchmark 沿三个能力轴评测策略：

- **Visual** — 对视觉属性的识别：颜色、语义和尺寸
- **Relational** — 对物体间时间、数量和空间关系的理解
- **Procedural** — 面向动作的推理，包括 affordance、reorientation 和 stacking

### 任务属性

属性被组织成三个更高层级的类别（映射定义在 [`robolab/constants.py`](../robolab/constants.py) → `BENCHMARK_TASK_CATEGORIES`）：

| 类别 | 属性 | 任务数 |
|:--|:--|:--|
| **Visual** | color (26), semantics (60), size (6) | 84 |
| **Relational** | conjunction (8), counting (7), spatial (29) | 42 |
| **Procedural** | affordance (12), reorientation (6), sorting (12), stacking (6) | 34 |

任务可以同时携带跨多个能力轴的多个属性。额外的 `vague` 标签（7 个任务）表示语言指令存在歧义。另有 3 个任务未打标签。

## 与 DROID 数据集的比较

与 DROID 训练分布相比，该 benchmark 更强调多步任务和两步任务。此外，benchmark 物体中只有 **68.7%** 出现在 DROID 训练词汇中（词级重叠：99 个 benchmark 物体词中有 68 个出现在 DROID 的 2,760 词词表中）。

## 难度评分

任务难度分数由操作量和技能复杂度共同决定：

```text
difficulty_score = num_subtasks + max(skill_weight)
```

其中 `num_subtasks` 是子任务动作数量，`max(skill_weight)` 是该任务非难度属性中的最大权重。技能权重为：

| 权重 | 属性 |
|:--|:--|
| 0 | color, semantics, size, conjunction, vague |
| +1 | spatial |
| +2 | counting, sorting, stacking, affordance |
| +3 | reorientation |

分数会使用固定阈值映射到标签（定义在 `DIFFICULTY_THRESHOLDS` 中）：

| 标签 | 分数范围 |
|:--|:--|
| **simple** | score ≤ 2 |
| **moderate** | score 3–4 |
| **complex** | score ≥ 5 |

## 关键文件

| 文件 | 描述 |
|:--|:--|
| [`robolab/constants.py`](../robolab/constants.py) | `SKILL_WEIGHTS`、`DIFFICULTY_THRESHOLDS`、`BENCHMARK_TASK_CATEGORIES` |
| [`robolab/core/task/subtask_utils.py`](../robolab/core/task/subtask_utils.py) | `compute_difficulty_score(num_subtasks, attributes)` |
| [`robolab/tasks/_utils/load_task_info.py`](../robolab/tasks/_utils/load_task_info.py) | Metadata pipeline — 填充 `num_subtasks`、`difficulty_score`、`difficulty_label` |
| [`robolab/tasks/_utils/generate_task_metadata.py`](../robolab/tasks/_utils/generate_task_metadata.py) | 生成 `task_metadata.json`、`task_report.txt`、`task_table.csv` |
| [`robolab/tasks/_utils/compute_task_statistics.py`](../robolab/tasks/_utils/compute_task_statistics.py) | 将汇总统计打印到 stdout |
| [`robolab/tasks/_metadata/`](../robolab/tasks/_metadata/) | 预生成 metadata：`task_metadata.json`、`task_report.txt`、`task_table.csv` |

## 生成统计

```bash
# 打印难度分布
python robolab/tasks/_utils/compute_task_statistics.py --difficulty

# 包含逐任务细分
python robolab/tasks/_utils/compute_task_statistics.py --difficulty -v

# 重新生成 metadata 文件（task_metadata.json, task_report.txt, task_table.csv）
python robolab/tasks/_utils/generate_task_metadata.py
```

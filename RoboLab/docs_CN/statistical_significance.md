# 统计显著性和自适应采样

大多数 RoboLab eval run 会报告每个任务在固定 episode 数上的成功率 `k / n`。当 `n` 很小时，这个点估计会很嘈杂：6/10 和 60/100 都会四舍五入成 60%，但它们的不确定性完全不同。本页介绍 RoboLab 使用的工具，用于：（a）为每个成功率附加 credible interval；（b）自动为每个任务选择 `n`，让区间足够有信息量，同时避免在已经稳定的任务上浪费额外计算。

## 自适应采样

`policies/<policy>/run.py` 下的每个 per-policy runner 都可以使用同一个 Beta posterior 来决定一个任务应该在什么时候停止运行 episode。通过 `--num-episodes-adaptive` 启用：

```bash
python policies/<policy>/run.py --num-envs 50 --num-episodes-adaptive 200
```

当设置 `--num-episodes-adaptive MAX_N` 时：

- 它会**覆盖** `--num-runs`。每个任务的循环会变成一个 `while`，持续启动 `--num-envs` 个 episode 的 batch。
- 每个 batch 后，我们计算 95% Beta credible interval `Beta(k+1, n-k+1)`，以检查是否需要继续运行。推荐的 `MAX_N` 是 **200**，与 TRI LBM sim protocol 对齐（见 [为什么使用这些默认值？](#为什么使用这些默认值)）。
- 一旦 95% Beta credible interval `<= --ci-pp-width`（默认 `0.14`，约 14 个百分点宽），或者 `n >= MAX_N`，该任务就会停止。

停止规则只取决于区间**宽度**，不取决于 `k/n` 的值，因此最终估计器仍然是无偏的。明显简单的任务（成功率接近 0% 或 100%）会很快稳定，因为 posterior 集中得很快；接近 50% 的任务需要更多 episode，因为 Beta 方差在那里最大。

### 为什么使用这些默认值？

默认值（`--ci-pp-width 0.14`、`MAX_N = 200`）遵循 [TRI LBM sim evaluation](https://arxiv.org/abs/2507.05331)，该评测在**仿真中每个任务运行 200 次 rollout**（真实世界中 50 次）。当 `n=200` 且最坏情况 `k/n=0.5` 时，95% Beta CI 宽度约为 14pp，因此使用 `MAX_N=200` 和 `--ci-pp-width 0.14` 可以复现 TRI 的有效精度，同时允许简单任务（成功率接近 0% 或 100%）更早停止以节省计算。`--ci-pp-width 0.14` 必须在 `(0, 1]` 内。调参建议：

| `--ci-pp-width` | `MAX_N` | 使用场景 | 效果 |
|-----------------|---------|----------|--------|
| 0.30 | 50 | 快速 triage / smoke runs | 大多数任务会在接近 `n_min` 时稳定 |
| 0.27 | 50 | 匹配 TRI LBM 真实世界协议 | 困难任务约 50 个 episode |
| **0.14** *(默认)* | **200** *(默认)* | 匹配 TRI LBM 仿真协议 | 标准 benchmark |
| 0.10 | 400+ | 论文级精度 | 将大多数任务推向 `n_max` |

### 边界

- `n_min = 10` — 无论 CI 宽度如何，都不会在 10 个 episode 之前停止。避免早期幸运的 0/2 或 2/2 过早终止任务。
- `n_max = MAX_N`（来自 CLI）— 硬上限，即使 CI 一直没有变窄也会停止。限制内在高方差任务的 wall-clock 花费。

> ⚠️ **计算成本与 `MAX_N` 线性增长。** 将 `MAX_N` 从 100 翻倍到 200，大致也会让任何 CI 未能在预算内变窄的任务的最坏 wall-clock 翻倍（大多数成功率接近 50% 的“困难”任务会达到 `MAX_N`）。如果 GPU 受限，请先提高 `--num-envs` 来探索你的 GPU 能并行运行多少 episode，然后再提高 `MAX_N`。

Batch 总是完整的 `--num-envs` 宽度，因此实际最终 `n` 会向上取整到 `num_envs` 的下一个倍数（例如 `n_min=10` 且 `--num-envs 8` 时，最少会运行 16 个 episode）。

## 成功率的 Beta credible interval

`analysis/read_results.py` 中的每个成功率列都会同时报告 95% Bayesian credible interval。估计器使用带均匀 `Beta(1, 1)` 先验的 Beta posterior：

```text
p ~ Beta(k + 1, n - k + 1)
```

其中 `k` 是成功 episode 数，`n` 是总数。95% 区间是该 posterior 的 `[Beta.ppf(0.025), Beta.ppf(0.975)]`。这与默认 summary 中 `95% CI` 列显示的区间相同，也与 CSV 模式中的 `LCB %` / `UCB %` 列相同（见 [Analysis and Results Parsing](analysis.md#sample-output)）。

具体示例：

| `k / n`  | 点估计 | 95% CI       |
|----------|----------------|--------------|
| 0 / 10   | 0.0%           | [0.2 – 28.5] |
| 6 / 10   | 60.0%          | [30.8 – 83.3] |
| 10 / 10  | 100.0%         | [71.5 – 99.8] |
| 60 / 100 | 60.0%          | [49.9 – 69.4] |

区间在接近 0 和 1 时是不对称的，这对于有界比例来说是正确行为。


## API

```python
from robolab.core.utils.adaptive_sampling import should_continue_sampling, count_task_episodes

# 单个任务的停止决策
k, n = count_task_episodes(episode_results, env_name="BananaInBowlTask")
if should_continue_sampling(k, n, target_width=0.14, n_min=10, n_max=200):
    ...  # 再运行一个 batch
```

## 另见

- [Analysis and Results Parsing](analysis.md) — `read_results.py` 以及它打印的 `95% CI` 列
- [Running Environments](environment_run.md) — `policies/<policy>/run.py` 下 per-policy runners 的完整 CLI 参考
- [Policy backends](policy.md) — per-policy runners 位于 `policies/<policy>/run.py`
- [TRI LBM paper (arXiv:2507.05331)](https://arxiv.org/abs/2507.05331) — 我们默认参数所遵循的 200-rollout 仿真 / 50-rollout 真实评测协议来源

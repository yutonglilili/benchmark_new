# Dashboard

一个自包含的网页 dashboard，用于浏览 RoboLab benchmark 并检查评测结果。它可以在几秒内启动，并绑定到 `0.0.0.0`，因此局域网内的其他人可以通过你的 IP 访问。

<video src="https://github.com/user-attachments/assets/5992e61b-9043-4602-8402-04459da38421" autoplay controls muted loop playsinline width="800">
  你的查看器不支持内联视频渲染 — 请查看 <a href="https://github.com/user-attachments/assets/5992e61b-9043-4602-8402-04459da38421">robolab_dashboard.mp4</a>。
</video>

## 快速开始

```bash
# 如果你已经运行过 `uv sync` / `uv pip install -e .`，则它已经安装完成 —
# dashboard 包含在默认 RoboLab 依赖集合中。

# 最小启动方式：空启动，然后从侧边栏添加输出目录。
uv run robolab-dashboard

# 或者启动时预先添加一个目录（之后仍可在 UI 中编辑）：
uv run robolab-dashboard --output-dir /path/to/output
# → Serving /path/to/output on http://0.0.0.0:8080
```

然后在本机打开 `http://localhost:8080`，或在另一台机器上打开 `http://<your-lan-ip>:8080`。

### CLI 参数

| 参数 | 默认值 | 用途 |
|---|---|---|
| `--output-dir <path>` | *无 — 可选* | 可选的初始结果目录。如果省略，dashboard 会使用你之前从侧边栏添加过的 sources（持久化到 `~/.config/robolab-dashboard/sources.json`）。运行时可以从侧边栏添加或移除 sources。 |
| `--scenes-metadata-dir <path>` | 自动检测（见下方解析顺序） | 查找 `scene_metadata.json` 和 `_images/` 的位置。仅当从一个 sparse-excluded 了 `assets/` 的 worktree 运行时需要。也会读取 `$ROBOLAB_SCENES_METADATA_DIR`。解析顺序：CLI 参数 → 环境变量 → `<PACKAGE_DIR>/assets/scenes/_metadata` → 相邻的 `robolab/` checkout。 |
| `--port <int>` | `8080` | 绑定端口。 |
| `--host <ip>` | `0.0.0.0` | 绑定 host。使用 `127.0.0.1` 可限制为仅本机访问。 |
| `--reload` | 关闭 | Python 代码编辑时自动重载（开发用）。 |

## 显示内容

### Scenes

浏览资产库中的所有 USD 场景。页面以卡片网格展示，每个场景都有预览缩略图、物体数量，以及引用该场景的任务数量。点击任意场景可查看完整 prim 列表（名称、payload USD 路径、描述、static-body 标志），并看到所有使用该场景的任务反向链接。

数据来源：

- `assets/scenes/_metadata/scene_metadata.json` — 每个场景的 prim manifest
- `assets/scenes/_metadata/scene_statistics.json` — 聚合统计
- `assets/scenes/_images/<scene>.png` — 通过 `/api/scenes/<file>/image` 提供的预览图片

### Tasks

浏览定义在 `robolab/tasks/<folder>/` 下的 benchmark tasks。文件夹下拉框默认选择 `constants.DEFAULT_TASK_SUBFOLDERS[0]`（即 `benchmark`）；任何包含 `.py` 文件的其他子文件夹（例如 `test_tasks`、`randomize_initial_pose`）也可以选择。

任务列表上方的 summary card 展示聚合计数（Tasks · Unique scenes · Avg variants/task · Avg episode length），并提供可叠加的 **mini-card filters**：点击难度（simple / moderate / complex）或属性（semantics、spatial、color 等）即可过滤列表。`Ctrl/Cmd-click` 可以叠加多个选择（同类内部 OR，不同类之间 AND）。

每个任务详情页会展示所有 instruction variants、可点击的场景预览、contact objects、terminations、subtasks 以及 subtask-stage 计数。点击场景可跳转到对应场景详情页。

数据来源：

- `robolab/tasks/_metadata/task_metadata.json` — 预生成的任务 manifest（运行标准 `task_metadata` 重新生成步骤来更新）
- `robolab/tasks/_metadata/task_timing.json` — 可选的每任务 wall-clock timing
- 这些 JSON 会被直接读取；dashboard 不会 import IsaacLab。

### Results

把实验输出目录添加到左侧边栏。每个实验文件夹必须包含 Task 输出文件夹以及一个 `episode_results.jsonl`。dashboard 会解析每个 `hdf5`，并基于数据生成报告。如果视频可用，也会显示视频。

所有 SR / Score 单元格都会带有 **95% 置信区间**及半宽标注：`29.7% [24.5–35.4] ±5.4`。SR 使用精确 Beta credible interval（见 `robolab.core.logging.results.beta_ci_bounds`）；Score 使用 Student-t。

## 在局域网托管

默认的 `--host 0.0.0.0` 绑定会让 dashboard 可以通过你机器的局域网 IP 访问。把 URL 分享给同事（例如 `http://<your-lan-ip>:8080`），他们无需本地配置即可浏览。如果你只想允许本机访问，可以收紧为 `--host 127.0.0.1`。

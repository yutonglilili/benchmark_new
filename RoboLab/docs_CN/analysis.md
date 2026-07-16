# 分析与结果解析

RoboLab 在 `analysis/` 目录下提供了一组脚本，用于在评测运行结束后汇总、比较和审计结果。主要入口会读取 `episode_results.jsonl`（或旧版 `.json`）文件，并可以按任务、属性、难度、场景、失败类型等维度聚合指标。

相关输出格式请参见 [数据存储与输出](data.md)。

## `analysis/read_results.py`

这是读取和汇总评测结果的主脚本。它可以：

- 读取一个或多个输出文件夹
- 支持 JSONL 与旧版 JSON 结果格式
- 按任务、属性、难度、场景、错误物体、指令类型等维度汇总
- 导出 CSV
- 聚合多个运行目录
- 展示逐 episode 结果

### 基本用法

```bash
python analysis/read_results.py <folder> [<folder> ...]
```

`<folder>` 可以是：

- 默认输出目录下的相对文件夹名
- 绝对路径
- glob 模式
- 多个文件夹（结果会聚合）

### 汇总模式

| 模式 | 作用 |
|---|---|
| 默认 | 按任务显示成功率、episode 数、平均分数 |
| `--by-attributes` | 按任务属性汇总 |
| `--by-difficulty` | 按任务难度汇总 |
| `--by-scene` | 按场景汇总 |
| `--by-wrong-objects` | 汇总错误交互物体 |
| `--by-instruction-type` | 按指令类型汇总 |
| `--show-episodes` | 显示逐 episode 结果 |

### 过滤

| 参数 | 作用 |
|---|---|
| `--task TASK` | 只显示匹配任务名的结果 |
| `--filter-pattern REGEX` | 使用正则过滤结果 |
| `--filter-field FIELD` | 指定过滤字段，默认是任务名 |

### 输出格式

| 参数 | 作用 |
|---|---|
| `--csv` | 输出 CSV 到标准输出 |
| `--show-stddev-compact` | 在紧凑表格中显示标准差 |
| `--output-csv FILE` | 将 CSV 写入文件 |

### 显示选项

| 参数 | 作用 |
|---|---|
| `--verbose` | 显示更多细节 |
| `--metrics NAME [NAME ...]` | 只显示指定指标 |
| `--show-stddev` | 显示每个指标的标准差 |
| `--exclude-containers` | 汇总错误物体时排除容器类物体 |

### 置信区间

成功率始终会带有 95% Beta 后验可信区间 `[lcb-ucb]`。如果有 `k` 次成功、`n` 次试验，则使用：

```text
Beta(k + 1, n - k + 1)
```

这样在样本数较小时也能得到更稳健的区间估计。

### 示例

```bash
# 汇总一个运行目录
python analysis/read_results.py outputs/my_run

# 汇总多个运行目录
python analysis/read_results.py outputs/run_a outputs/run_b

# 使用 glob
python analysis/read_results.py "outputs/2024_*"

# 按属性汇总
python analysis/read_results.py outputs/my_run --by-attributes

# 按难度汇总
python analysis/read_results.py outputs/my_run --by-difficulty

# 按场景汇总
python analysis/read_results.py outputs/my_run --by-scene

# 查看逐 episode 结果
python analysis/read_results.py outputs/my_run --show-episodes

# 过滤某个任务
python analysis/read_results.py outputs/my_run --task pick_banana

# 导出 CSV
python analysis/read_results.py outputs/my_run --csv > results.csv

# 写入 CSV 文件
python analysis/read_results.py outputs/my_run --output-csv results.csv
```

### 示例输出

```text
Task                          Success Rate        Episodes    Score
pick_banana_into_bowl          0.80 [0.52-0.96]       10       0.83
open_drawer                    0.60 [0.31-0.83]       10       0.65
```

分数字段来自 episode 结果中的数值指标，例如成功、子任务完成度、条件得分等。具体可用指标取决于运行时保存的字段。

## `analysis/check_results.py`

该脚本用于检查 episode 结果是否与 `run_*.hdf5` 文件一致。它会验证：

- 每个结果是否有对应的 demo
- HDF5 中是否缺少 episode
- 文件是否损坏或无法读取
- 结果文件与数据文件是否匹配

### 用法

```bash
python analysis/check_results.py <folder>
```

### 参数

| 参数 | 作用 |
|---|---|
| `folder` | 输出文件夹 |
| `--verbose` | 打印详细诊断信息 |
| `--diagnose` | 尝试定位常见损坏或不一致原因 |

### 示例

```bash
python analysis/check_results.py outputs/my_run
python analysis/check_results.py outputs/my_run --verbose
python analysis/check_results.py outputs/my_run --diagnose
```

## `analysis/compile_results.py`

该脚本用于编译或合并结果。

### 模式 1：编译单个结果文件

```bash
python analysis/compile_results.py outputs/my_run
```

### 模式 2：合并多个文件夹

```bash
python analysis/compile_results.py outputs/run_a outputs/run_b --merge -o outputs/merged
```

### 参数

| 参数 | 作用 |
|---|---|
| `folders` | 一个或多个输入文件夹 |
| `-o, --output` | 输出文件夹 |
| `--merge` | 合并多个运行目录 |
| `--keep` | 保留原始文件 |
| `-y, --yes` | 跳过确认 |
| `--task FILTER` | 只编译或合并匹配的任务 |

### 示例

```bash
# 编译一个文件夹
python analysis/compile_results.py outputs/my_run

# 合并多个运行目录
python analysis/compile_results.py outputs/run_a outputs/run_b --merge -o outputs/merged

# 只合并特定任务
python analysis/compile_results.py outputs/run_a outputs/run_b --merge --task banana -o outputs/banana_merged
```

## `analysis/extract_initial_poses.py`

该脚本从 HDF5 文件中提取初始相机位姿与物体位姿，并写入 `episode_initial_poses.json`。

### 用法

```bash
python analysis/extract_initial_poses.py <folder>
```

### 参数

| 参数 | 作用 |
|---|---|
| `folder` | 包含 HDF5 文件的输出文件夹 |
| `--overwrite` | 覆盖已有输出文件 |
| `--csv` | 额外导出 CSV |
| `--summary` | 打印汇总信息 |
| `--all` | 处理所有匹配文件 |
| `--compact` | 写入紧凑 JSON |
| `--output-file FILE` | 指定输出文件 |

### 示例

```bash
python analysis/extract_initial_poses.py outputs/my_run
python analysis/extract_initial_poses.py outputs/my_run --summary
python analysis/extract_initial_poses.py outputs/my_run --csv --overwrite
```

## `scripts/read_subtask_status_from_hdf5.py`

该脚本读取并显示 HDF5 中保存的子任务完成状态。

### 用法

```bash
python scripts/read_subtask_status_from_hdf5.py <file>
```

### 参数

| 参数 | 作用 |
|---|---|
| `file` | HDF5 文件路径 |
| `-e, --episode` | 只显示指定 episode |

### 示例

```bash
python scripts/read_subtask_status_from_hdf5.py outputs/my_run/run_000000.hdf5
python scripts/read_subtask_status_from_hdf5.py outputs/my_run/run_000000.hdf5 -e demo_0
```

## 另请参阅

- [数据存储与输出](data.md)

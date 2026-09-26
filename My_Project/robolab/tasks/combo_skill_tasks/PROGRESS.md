# 组合任务执行进度

CAP-X 组合任务默认把进度写到各 seed 的原生输出目录，与
`bounded_rounds.json` 同级。记录独立于旧的 `--enable-subtask` 开关。
成功终止判定每个控制步调用现有任务谓词，记录器只观察其结果，不向
模型提供额外信息，不改变动作、任务条件或独立物体的操作顺序。

- `subtask_progress.json`：原子替换的快照。每个环境分别记录历史完成数、
  总数、当前谓词值、首次完成步/时间、缺失依赖、接近条件和当前整体成功。
- `subtask_events.jsonl`：追加的完成、条件变化、成功变化和重置事件。
  `run_id`、`episode`、`env_id`、`step`、`context.round` 用于区分运行与轮次。
- 普通快照最多每秒写一次；条件变化、里程碑、真正重置时立即写入，
  每轮开始/结束/超时强制刷新。长代码未返回时也会记录。
- `fraction=1` 只代表全部历史里程碑已达到。若物体随后掉出容器等，
  `task_success` 仍可为 false。总数不包含外层人为增加的 `final_state`。
- 重复读取同一步不产生重复完成事件；仅真实环境重置清除该环境进度。
  下一轮代码、录制缓冲刷新和冻结终止不清除历史。
- 生成阶段没有仿真推进时 `observed_at` 不变。判断停滞应同时检查轮次阶段，
  不能把生成等待视为仿真卡死。进程被强杀时保留最后一次已写快照和事件，
  不伪造最终状态；磁盘写失败会发出 warning，但不改变任务判定。

查看现有记录：

```bash
python scripts/summarize_combo_progress.py outputs/<run>/run/capx
```

非 CAP-X 调用可设置 `ROBOLAB_COMBO_PROGRESS_DIR` 或 `OUTPUT_DIR`。
`ROBOLAB_COMBO_PROGRESS=0` 仅关闭记录，不关闭里程碑或成功判定。
旧评测没有这些文件时，不能据此推断其子任务为零；需另行重放验证。
这里的 `current` 等诊断是布尔谓词，不是连续距离或接触力测量。

验证包括全部十个任务开启/关闭记录后的成功一致性、完成后最终条件回退、
同一步重复查询、部分重置、文件写失败，以及一次代码执行期间已生成快照、
超时后下一轮保留历史的 CAP-X 集成测试。另有 `check_combo_tasks_isaac.py`
的 `--live 30 --progress-check`，验证关闭旧记录器时真实仿真步仍写进度。

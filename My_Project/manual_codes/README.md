# 手写程序运行

`evaluate_lift2.py` 支持用 `--code-file` 跳过 LLM，直接在正常的 Lift2
Isaac 仿真、tool registry、reward、tool trace 和视频记录流程中执行一个
Python 文件。

示例：

```bash
cd /home/lyt/benchmark_new/My_Project
conda activate lyt_isaac50
OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y \
python policies/capx_family/evaluate_lift2.py \
  --task-file robolab/tasks/open_airfryer.py \
  --code-file manual_codes/open_airfryer.py \
  --service-config configs/agent_tools/services_remote_models.yaml \
  --total-trials 1 --headless --evaluation-mode fast
```

手写文件必须是纯 Python 源码，不要包含 Markdown code fence。运行时任务
声明的 Lift2 tools 会直接注入全局命名空间，例如 `get_object_pose`、
`solve_ik`、`move_hand`、`move_to_joint_positions`、`open_gripper` 等；
`numpy` 等第三方包需要在文件中自行导入。

输出仍然位于 `outputs/capx_<task>/.../run_<timestamp>/`，可查看
`benchmark_results.json`、`summaries.txt`、`tool_trace.jsonl`、
`trial_*/code.py` 和录制视频。

手写模式只执行一个固定代码文件，不请求 LLM，也不进行多轮 regenerate。
如果需要多阶段调试，建议先运行一次、查看 observation/tool trace，再修改
文件并启动一个新的 run；每个 run 会重新初始化仿真环境。

## Go-home 大幅度关节运动回归

下面的诊断使用和 CaP-X/ASPIRE 完全相同的公开 Tool API，不请求 LLM。它先将
左臂 `left_joint11` 从 home 移动到 `0.8 rad`，确认实测位移至少为 `0.5 rad`，
然后调用 `goto_home_joint_position(arm=0)` 并检查六个左臂关节是否回到初始
home 实测值的 `0.01 rad` 范围内。

```bash
cd /home/lyt/benchmark_new/My_Project
conda activate lyt_isaac50
python policies/capx_family/evaluate_lift2.py \
  --task-file robolab/tasks/apple_plate.py \
  --code-file manual_codes/verify_goto_home_large_motion.py \
  --service-config configs/agent_tools/services_remote_models.yaml \
  --total-trials 1 \
  --headless \
  --evaluation-mode diagnostic
```

终端中的 `MANUAL_GO_HOME_RESULT={...}` 是该测试的结构化结果。只有同时满足
以下条件才会得到 `"passed": true`：

- `left_joint11` 的实测位移不小于 `0.5 rad`；
- `goto_home_joint_position` 返回 `True`；
- home 后左臂六个关节相对 home 基线的最大误差不超过 `0.01 rad`。

任何条件失败都会令手写程序抛出 `RuntimeError`，对应 run 的 Tool trace 可用于
继续检查 action target、实测关节位置和 `stalled` 诊断。

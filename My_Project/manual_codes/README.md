# 手写程序运行

`evaluate_lift2.py` 支持用 `--code-file` 跳过 LLM，直接在正常的 Lift2
Isaac 仿真、tool registry、reward、tool trace 和视频记录流程中执行一个
Python 文件。

示例：

```bash
cd /home/lyt/benchmark_new/My_Project
conda activate lyt_isaac50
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

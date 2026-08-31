# ASPIRE family evaluation

`evaluate.py` is the ASPIRE counterpart of `capx_family/evaluate_lift2.py`.
It registers ASPIRE's `ApiBase` with the project-owned `BoundToolPool`,
validates the task's literal `agent_tools` selection against the independent
`ASPIRE_LIFT2_PROFILE`, writes a run-local copy of the YAML, and then calls
ASPIRE's native `aspire.sim.cap.envs.launch` runner.  Trial retries, videos,
summaries, and completion markers therefore remain ASPIRE-owned; CaP-X files
and registration are never modified.

Example (after Isaac/ASPIRE dependencies are installed):

```bash
python -m policies.aspire_family.evaluate \
  --config-path policies/ASPIRE/aspire/sim/env_configs/r1pro/r1pro_pick_up_trash_aspire.yaml \
  --task-file robolab/tasks/apple_plate.py \
  --output-dir outputs/aspire_apple
```

For the normal workflow, use the single repository-wide shell wrapper; the
config path is already defaulted and only task/model/trial/output settings
need changing:

```bash
ARCHITECTURE=aspire TASK_FILE=robolab/tasks/apple_plate.py \
GPT_MODEL=gpt-5.4 TOTAL_TRIALS=1 \
./scripts/run_evaluation.sh
```

The wrapper also accepts `OUTPUT_DIR`, `GPT_SERVER_URL`,
`GPT_SERVER_API_KEY`, `EVOLVE_SKILL_LIBRARY=1`, and `SKILL_LIBRARY_PATH`.
Pass any additional evaluator flags after the script name.

All families can also be selected through the non-invasive unified dispatcher:

```bash
python scripts/evaluate.py \
  --architecture aspire \
  --task-file robolab/tasks/apple_plate.py \
  --evaluation-mode diagnostic \
  --total-trials 1
```

`--architecture capx` forwards to the existing cap-x script unchanged;
`--architecture pi0` forwards to the existing Pi0 evaluator unchanged.

## Campaign/coordinator mode

For the paper-style task-level loop use a campaign manifest instead of
`TASK_FILE`:

```bash
ARCHITECTURE=aspire \
ASPIRE_CAMPAIGN_FILE=campaigns/aspire_lift2_15tasks.example.yaml \
GPT_MODEL=gpt-5.4 \
./scripts/run_evaluation.sh
```

首次运行或修改 manifest 后建议加 `ASPIRE_NO_RESUME=1`；继续中断的 campaign
则省略该变量以从 `campaign_state.json` 恢复。

当前三个真实 RoboLab task 的最小 campaign 可以直接用：

```bash
ARCHITECTURE=aspire \
ASPIRE_CAMPAIGN_FILE=campaigns/aspire_lift2_3tasks.yaml \
GPT_MODEL=gpt-5.4 \
./scripts/run_evaluation.sh
```

该配置按 `apple_plate → open_airfryer` 构建 skill，再用冻结的 `snapshot-N2`
评测 `open_drawer`。每个 task 使用一个可复现 trial index `1`。由于当前场景没有
随机化，它是闭环 smoke/重复实例鲁棒性测试，不是严格的 held-out seed 泛化实验；
要做真正 held-out，需在 task manifest 中提供独立的场景实例。

原版 `SkillLibrary` 默认要求 occurrence≥2 才标记为 promoted。这个三任务配置
每个 source task 默认只运行一次，因此 source 成功后可能只有“已提取但未
promoted”的候选函数；这不等于 target task 已经使用了可复用 skill。要验证
实际 prompt 复用，需要让相同函数在多个 source task/trial 中出现，或在明确
审核后通过 `add_skill/promote` 写入正式 snapshot。

`policies.aspire_family.coordinator` persists `campaign_state.json`, writes a
manifest, isolates each task/stage output, and resumes completed jobs.  The
supported protocols are `skill_build` (chunk barriers and frozen transfer),
`fix_loop` (debug run followed by frozen replay on held-out instances), and
`evosearch` (K candidates per generation with a generation barrier).  Set
`parallelism` and optional `gpu_ids` in the manifest to use independent
simulator subprocesses; setting `parallelism: 1` is valid and preserves the
same protocol semantics.

The coordinator deliberately calls the unchanged ASPIRE trial/runner for each
job.  It does not duplicate RoboLab tools or CaP-X logic.  A task instance is
represented by a stable trial index in the manifest; if the scene has no
randomization, report repeated-instance robustness rather than seed
generalization.

## Skill library lifecycle

ASPIRE's `SkillLibrary` is opt-in (`evolve_skill_library: true`). At the end
of a trial, it checks `task_completed`; only then does it parse the final
generated Python with `extract_functions`, increment occurrences, and save JSON.
The default path is `.capx_skills.json` in the process working directory;
`skill_library_path` can point to a campaign-shared file. A skill is marked
promoted after two occurrences (configurable when querying) and stores its
latest source, docstring, count, and source-task list.

Campaign mode explicitly loads the selected frozen snapshot, recomputes
promotion from occurrence counts, and appends `get_skill_docs()` to the next
task's prompt. Consumers can also call `get_skill_docs()` or
`claude_integration.format_skills_for_prompt()` to add promoted code to a
prompt, or `inject_into_namespace()` / `format_skills_as_python()` to make it
available to execution code. Thus accumulation happens after successful
episodes and coordinator admission; frozen transfer evaluation never writes
back to the snapshot it reads.

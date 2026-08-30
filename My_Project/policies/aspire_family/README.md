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

## Skill library lifecycle

ASPIRE's `SkillLibrary` is opt-in (`evolve_skill_library: true`). At the end
of a trial, it checks `task_completed`; only then does it parse the final
generated Python with `extract_functions`, increment occurrences, and save JSON.
The default path is `.capx_skills.json` in the process working directory;
`skill_library_path` can point to a campaign-shared file. A skill is marked
promoted after two occurrences (configurable when querying) and stores its
latest source, docstring, count, and source-task list.

Promotion is not currently injected automatically into new prompts by the
headless runner. Consumers can call `get_skill_docs()` or
`claude_integration.format_skills_for_prompt()` to add promoted code to a
prompt, or `inject_into_namespace()` / `format_skills_as_python()` to make it
available to execution code. Thus accumulation happens after successful
episodes, while reuse requires the prompt/executor integration to opt in.

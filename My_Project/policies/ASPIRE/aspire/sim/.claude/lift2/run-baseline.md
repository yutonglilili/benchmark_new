# Lift2 Native Baseline

This is the Lift2 form of the suite baseline. It invokes ASPIRE's native
launcher, runner, trial recorder, multi-turn controller, optional differencing,
ensemble settings, skill hooks, and summary code through the project bootstrap.

After completing the suite preflight, run one manifest task/partition with:

```bash
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python scripts/evaluate.py \
  --architecture aspire \
  --task-file <task-file> \
  --instance-ids <ordered-instance-ids> \
  --config-path policies/ASPIRE/aspire/sim/env_configs/lift2/lift2_agent.yaml \
  --model <model> \
  --server-url <chat-completions-url> \
  --service-config configs/agent_tools/services_remote_models.yaml \
  --output-dir <fresh-output-root> \
  --protocol aspire_native \
  --headless
```

Feature variants must be expressed through an ASPIRE YAML derived from the
canonical Lift2 config. The bootstrap fixes only the Lift2 env/API boundary;
ASPIRE's native `use_visual_feedback`, `use_img_differencing`,
`use_video_differencing`, `use_parallel_ensemble`, `use_multimodel`, and skill
settings remain owned by the native config/runner.

Acceptance requires `preflight_report.json`, `aspire_task_config.yaml`,
`agent_tool_manifest.json`, `tool_contract_validation.json`,
`instance_map.json`, `benchmark_results.json`, native trial folders,
summaries, code/responses, traces, and requested videos. A manual
`--replay-code` run validates execution and recording only; it is not a native
agent-generation baseline.

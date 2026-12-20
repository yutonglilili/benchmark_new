# One-shot Evo development diagnostics

During Evo research, choose one seed from the current development_seeds for a specific
question. Set DEV_SEED in each Bash call. Each request starts a fresh episode and
Python interpreter. Only files persist. Wait for the result before diagnosing it.

## Check an observation

Write a short standalone Python script in the bound scratch directory. Print the
measurements you need, then submit the complete script in one call.

```bash
python inputs/replay.py --probe "$TMPDIR/probe.py" --seed "$DEV_SEED"
```

Use this to verify segmentation prompts and observed geometry. Only the following
task-selected public tools are available when probing:

- get_env_observation, segment_sam3_text_prompt, segment_sam3_point_prompt
- point_prompt_molmo, get_sam3_mask, get_object_pose
- get_current_joint_positions, get_robot_relative_eef_pose

A probe cannot move the robot. Use the next scheduled population to test new strategies.

## Replay an evaluated candidate

After the population evaluation, select a frozen candidate by its iteration and name.
For example, to investigate a previously evaluated first-generation candidate:

```bash
python inputs/replay.py --candidate iter_00/candidate_A --seed "$DEV_SEED"
```

The controller supplies the evaluated code and its saved dependencies. Use this
only to resolve a specific question left by the recorded evidence. Do not repeat
a population sweep. Validation and held-out seeds are unavailable.

Both commands return an evidence directory and an execution status. Read stdout.txt,
stderr.txt, trace.json and available public images under that directory. The status
indicates whether the program ran normally. Use the scheduled population results
for task completion and scores. Diagnostics share the current research time budget.

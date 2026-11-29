## A1 goal
Define one useful computational tool goal for this direction. Inspect the task,
current program and relevant execution evidence. When no direction-labelled tool
trace exists, execution_baseline_file supplies W0 summaries and public observation
examples. It is not an empty experiment. Assets and supplied API contracts can
help interpret names, return shapes, units and coordinate frames.

## Deliverables
Write target.json and prepare_inputs.py. target.json needs objective (text).
input_description and output_description explain fields, units and frames.
Optional context_operations lists the exact saved context.operation names the
preparer can accept. Public calls normally use bare API names; the automatic
initial capture uses initial_observation, which is also a valid filter value.
Inspect the actual operation fields. If you only support particular operations,
list them so the script filters other operations before launching the preparer.
Omit the list only when inspecting all available operations is useful; this can
launch many preparation calls as execution history grows. The preparer still
checks data availability within the selected operations.
A preparer receives ONE saved context, not the complete episode. It cannot fetch
new observations or combine unrelated captures. Its context has operation, args,
kwargs and observation; target_entity, input_camera, input_frame and capture_stamp
may be present. Return a tool-input dictionary. Raise
ours_public_api.InputUnavailable(reason) for an incompatible context.

Generic structural example, not a task solution:
  target.json:
    {"objective":"Estimate a scalar from a public observation",
     "input_description":"value: finite scalar in the observation's units",
     "output_description":"value: scalar estimate in the same units"}
  prepare_inputs.py:
    from ours_public_api import InputUnavailable
    def prepare_inputs(context):
        obs = context.get("observation")
        if not isinstance(obs, dict) or "value" not in obs:
            raise InputUnavailable("scalar value not present")
        return {"value": float(obs["value"])}
If no useful goal is supported, deliver target.json as
  {"defer":true,"reason":"Explain why the current evidence is insufficient"}
No preparer is needed for defer.

## Work sequence and self-check
Choose relevant recorded contexts, inspect their actual structure, define the
computational goal, implement its preparer, and test on representative compatible
and incompatible contexts. Use public_codec.restore_public when loading encoded
records. Do not guess fields from unrelated API returns. A2 receives actual
preparer outputs; it does not repair this target or preparer.

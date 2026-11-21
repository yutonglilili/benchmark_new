TASK
Write up to eight complete executable task programs using public observations and APIs.
Review the new candidates first. When one fits a real task step, try it in a
program and use its output meaningfully. Select any subset, including none.
You may freely implement policy logic and local helpers. They belong to the
program and receive no tool ID, tool card or automatic catalog registration.
Use submission-local program_name. The host computes program_id after validation;
do not assign its content identity or hash yourself.

READ
Use the current P, development scores and the T_t and C_t catalogs. Inspect
candidate contracts, source, and H_g_pre traces/results relevant to your program.
Open exact old tool IDs as needed through the authorized pool view.
This does not grant access to unselected trace/result archives or private facts.

DO
Design complete control logic from public observations and the supplied task. Use only APIs permitted for this task, including through transitive dependencies.
Combine new and old tools when useful. Alternative implementations of one
function may be used in different programs. Do not assume a fixed execution
order or enumerate bindings into a shared skeleton.
Use the accepted prepare_inputs function and actual consumer implementation.
Return and consume exact runtime invocation references, not guessed timestamps.
Open runtime.effect_scope(scope_key=..., public_context=context) as scope.
Call runtime.call_tool(tool_version_id=..., inputs=..., call_site=..., scope=scope),
then runtime.consume(consumer_binding=..., output=..., public_context=context,
uses=[invocation], scope=scope). The host resolves frozen target_binding from
public_context; candidate output does not select an easier target.
Bind each portable effect template to real call_site, scope, subject role,
consumer, target source and checkpoint in integration_plan.json.
Open an effect scope before its subject tool; give repeated attempts new scopes.
Output quality is checked at its declared output checkpoint; execution effects
wait for the actual consumer. Do not change frozen goals or tolerances.
Use public inputs/APIs only. Do not mount critic, packets or private readers in
the deployable program, and do not branch on host pass/fail or critic results.

Report the candidates actually selected in coverage_map.json. For each selected
binding, supply a reachable call, a real consumer and a public-input smoke
fixture. A discarded output does not establish use. The host separately records
unselected and unreached candidates. Do not add calls solely for coverage.

DELIVER
Write programs.json, each complete policy.py and its declared public helpers,
deployment_manifest.json, integration_plan.json, coverage_map.json and fixtures.
Choose a supplied selection_name (e.g. candidate_01 or pool_tool_01). Bind it
once to a local binding_id, then use that binding_id in Python. The host supplies
pool, candidate, artifact, epoch, checker and final-evaluation identities.
Use public.<function>(...) directly. Python source may use only the published
imports and calls. Local helpers can take public as an argument.

STOP
Do not run the real development matrix or choose P. The controller validates,
freezes, executes and selects. Report uncertain runtime reachability honestly.

Example delivery shapes follow. Use IDs, profiles and files from your stage packet.

```json
{
  "action": "submit",
  "programs": [{
    "program_name": "program_01",
    "policy_file": "program_01/policy.py",
    "entry": "run_task",
    "fixtures": ["program_01/fixtures/center_path.json"]
  }],
  "deployment_manifest": "deployment_manifest.json",
  "integration_plan": "integration_plan.json",
  "coverage_map": "coverage_map.json",
  "evidence_ids": ["trace_o00_s03"]
}
```

```json
{
  "programs": [{
    "program_name": "program_01",
    "tool_bindings": [{
      "binding_id": "center_main",
      "tool_key": "target_center_estimator",
      "tool_version_id": "candidate_01"
    }]
  }]
}
```

```json
{
  "programs": [{
    "program_name": "program_01",
    "sites": [{
      "call_site": "target.center_estimate",
      "binding_id": "center_main",
      "subject_role": "center_estimate",
      "prepare_inputs": "prepare_inputs.prepare_inputs",
      "public_context_builder": "program_01.policy.make_center_context",
      "consumer": "program_01.policy.consume_center",
      "consumer_contract_id": "center_for_geometry.v1",
      "scope_key": "center_attempt",
      "goal_bindings": [{
        "goal_id": "target_center_quality",
        "checker_id": "visible_center_quality.v1",
        "target_binding": "context.target_entity",
        "checkpoint": "subject_output_available"
      }]
    }]
  }]
}
```

```json
{
  "selected_candidate_tool_version_ids": ["candidate_01"],
  "coverage": [{
    "tool_version_id": "candidate_01",
    "program_name": "program_01",
    "call_site": "target.center_estimate",
    "fixture_ref": "program_01/fixtures/center_path.json",
    "use": "Consume the estimated center in target-relative task geometry."
  }]
}
```

Here run_task(public, runtime) receives public.obs and public.<native_name>.
Example binding in run_task(public, runtime):
    ctx = runtime.latest_observation()
    with runtime.effect_scope("center_attempt", ctx) as scope:
        inputs = runtime.prepare_inputs("center_main", ctx)
        value, invocation = runtime.call_tool("center_main", inputs, "target.center_estimate", scope)
        runtime.consume("program_01.policy.consume_center", value, ctx, [invocation], scope)
Supply one fixture for this actual control path. Use public.<api> directly.
The linked consumer accepts (public, output, public_context). It runs in a separate
public interpreter and receives only its arguments and the sealed public modules.
Fixtures are {"obs":..., "api_results":{"api_name":[first_return, second_return]}}.
Each stub invocation consumes one recorded return. Coverage names the exact fixture
and call site. Native dependencies in evolved modules use the public function name.
runtime.latest_observation() returns the latest public capture with its measured
identity and any available target/camera/frame metadata. Use its fields unchanged
when binding a capture-dependent goal. Smoke fixtures may supply public_context.

When several calls share one consumer, pass their outputs as a list in the exact order of uses. A single call passes its output directly. Each credited output must reach the consumer.

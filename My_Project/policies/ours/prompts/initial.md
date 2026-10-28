# Initial complete policy

Read inputs/task.md, inputs/api-reference.md, frozen skills and evidence/scene.
Read inputs/execution-budget.json for the complete policy execution duration;
it is separate from this model stage's deadline. Use only the bound training_seeds
and supplied training records for development; do not infer a fixed seed count.
Write a real complete policy and actual useful pure computations in the bound directory:
- policy.py: robot program using public APIs injected as globals.
- registry.json: {"tools":{"t001":{"name":"geometry","origin":"policy:function_name",
  "call_sites":["grasp_pose"]}}}. Empty tools is allowed for a policy-only program.
- tools/t001.py: self-contained run(inputs), using installed numerical libraries.
- contracts/t001.json: {"name":"geometry","purpose":"actual downstream use",
  "replayable":true,"input_notes":"types/frames/units","output_notes":"types/frames/units"}.

Call tools using `from runtime import call_tool` then
`call_tool("t001", captured_inputs, call_site_id="grasp_pose")`.
Every call site must be registered. Stable tool IDs and origin strings survive renames.
Optional output_schema supports type (dict/list/tuple/array/number/string/bool), required,
properties, items (one schema for every sequence element, or positional schema list),
shape (null for unconstrained dimension), finite, minimum, maximum,
nullable (boolean; true explicitly permits None).
Only include externally necessary structural constraints, not a preferred algorithm.
Optional output_kind='rigid_transform' permits reuse of rigid-transform diagnostics.

Do not create runtime.py, code.py, execution metadata, extra dependency files or direct
imports of tool implementations; the controller owns dispatch and recording. Keep
perception and actions in policy.py. Unsupported hidden state means replayable=false.
Do not invent an irrelevant or empty tool to satisfy package structure.

Write a complete package once the necessary API contracts and public observations
are understood, then perform focused local interface/numerical checks. Robot APIs
already implement their documented services; do not reimplement their internals or
read every source module before writing code. Batch related reads and tests. Local
fake-API tests verify code/interfaces only, never task success or physical feasibility.
Before finishing validate nested schemas against the exact supported fields. Use
items for a list of poses; preserve each element's required fields/shapes/finite checks.
Do not remove meaningful constraints merely to bypass a contract validation error.

Declared output container types must match actual run(inputs) returns: array is
NumPy ndarray, list is Python list, tuple is tuple. The supplied codec preserves
these types; array fields must not be converted with .tolist(). Inspect return
values against all nested contract constraints during local interface checks.

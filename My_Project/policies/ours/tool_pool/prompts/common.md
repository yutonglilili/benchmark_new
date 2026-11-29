## Current workspace
Use inputs/stage_context.json as the index for this turn. Large records, catalogs,
code and statistics are files referenced by that index. Read relevant portions
as needed; no requirement to read every file, trace or case. Previous conversation
memory can help, but current paths and tool aliases are authoritative. Scratch
and writable files from another stage are not mounted here.

## Available information and boundaries
All reasoning roles may inspect assets/index.json and the listed USDA, mesh and
asset dependencies. Inputs and published evidence are read-only. You may read
this workspace and its published references, write under outputs/, and use the
isolated /tmp for scratch. Final deliverables belong in outputs/submission/.
Do not search the host repository or other task directories. Live robot APIs are
available when submitted programs execute, not in reasoning-stage Bash commands.
Recorded development snapshots may be analyzed here, but private snapshot
readers and reference truth are not available to deployed tool/program code.
Benchmark scoring rules and held-out evidence are not supplied for development.

## Public API argument contracts
Use each public tool's signature and contract in formal_tools_file when
constructing calls, including parameter variants. Bounds describe valid input
values. In sample_grasp_pose, graspnet_top_k is a count of GraspNet proposals:
it accepts integers 1 through 5, not a zero-based candidate index. A value of 0
does not disable GraspNet and is rejected. The returned candidate lists use
ordinary list indices; select one shared index only after receiving the lists.

## Data and optional local tests
Add inputs and inputs/dependencies to PYTHONPATH. Use
public_codec.restore_public to decode __ours_type__ arrays and public values.
self_test.load_case("cases/case_01.json", parameters) loads referenced inputs and
context, returning (case, api); A2 uses preview/case_01.json instead. Read the
actual case index for available filenames. case.inputs and case.context are
dictionaries; api.resolve(name) returns an object with .available, .value, .unit,
.frame and .semantic. A case's snapshot_file, when present, names recorded L2
facts: load its JSON and construct snapshot.SnapshotScene(facts, phase="after").

Optional format check: python inputs/self_test.py A1 outputs/submission
Replace A1 with the current role. This uses the controller's field/entry checks;
it does not run a simulator or prove algorithm quality. Test useful numerical
cases yourself, edit and rerun within this turn, then submit. No self-test report,
read receipt, hashes, dependency list or source-version declaration is required.
The controller owns identities, storage, statistics and publication. Stop after
saving the current role's deliverables; do not perform the next role's work.

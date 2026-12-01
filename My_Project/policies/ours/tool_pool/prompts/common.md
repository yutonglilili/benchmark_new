## Current workspace
Start with inputs/overview.json for the short directory, then use
inputs/stage_context.json and the referenced files for details. The overview gives
counts and short previews; its overview_* index files are JSONL, readable by
start_line/end_line pages. Full schemas are in the named input_schemas_file.
Read only pages relevant to this stage. Large records, catalogs,
code and statistics are files referenced by that index. Read relevant portions
as needed; no requirement to read every file, trace or case. Each logical stage
has its own conversation. Use this task and its current authorized packet;
current paths and tool aliases are authoritative. Scratch and writable files
from another stage are not mounted here.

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
context, returning (case, api); A12 uses self_test.load_a2_case("case_01"). Read the
actual case index for available filenames. case.inputs and case.context are
dictionaries; api.resolve(name) returns an object with .available, .value, .unit,
.frame and .semantic. Transport files and case_ref are metadata, not extra fields
of the critic's case object. A12's loader returns their locations in diagnostics.

Batch checks: python inputs/self_test.py A12 outputs/submission --cases all
Use A3 for candidate batches. Or call the host self_test tool to run and await
the same checks. A12 calls prepare_cases before critic tests. The script loads
cases/references and assembles fixtures; do not write your own loader. It uses
the controller's field/entry checks and isolated single-call core;
it does not run a simulator or prove algorithm quality. Test useful numerical
cases yourself, edit and rerun within this turn, then submit. No self-test report,
read receipt, hashes, dependency list or source-version declaration is required.
The controller owns identities, storage, statistics and publication. Stop after
saving the current role's deliverables; do not perform the next role's work.

## Focused code work and output
Use grep to locate a function or error, then read_file with start_line/end_line
to read the relevant lines. Use edit_file against exact current text, or copy_file
to reuse an authorized implementation with local edits. If an edit fails, inspect
the current text and correct it; do not guess old_text from an earlier summary.
Avoid whole-file echoes when only a function changed. Bash already saves large
output and returns its preview/path; inspect that file instead of copying the
same log again. The optional test_report.TestReport helper saves numerical details
and prints a summary when used by the A12/A3 self-test CLI; other local tests may use
it too. No additional tests, reports, repairs or stage budget are required.

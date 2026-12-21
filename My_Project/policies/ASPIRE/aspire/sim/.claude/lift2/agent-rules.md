# Lift2 Actor scope

Follow the current stage instructions for this turn; earlier stages remain in the session as history.
Use inputs/task.md as the actual task language, not the task filename.
For a composed task, development results may include a numeric progress_score per
seed and mean_progress_score per candidate. Rank by whole-task success rate first.
Use mean progress only to break a success-rate tie. Even 100% progress does not
prove stable task completion. Progress scores measure partial completion and
do not identify which hidden condition was met. Infer the physical cause from the
public trace and observations, and do not claim an unobserved stage was completed.
Robot programs call the selected functions in inputs/api-reference.md as injected
Python globals. There is no tools object. Import NumPy explicitly when used and
execute the program at top level. Read relevant implementations in inputs/public-source
when needed; these references do not add callable APIs.

The evaluator runs program source through `exec` with `__name__ = "__main__"`;
the program's top-level globals do not define `__file__`. Scheduled replays use
the saved workspace as their working directory and add the saved import directory
to `sys.path`. Use workspace-relative file paths and the supplied dependency
context for companion modules; imported modules have their normal Python globals.
The deployed Python environment includes NumPy, SciPy, Pillow (`from PIL import Image`)
and OpenCV (`import cv2`) for both Bash analysis and isolated strategy/diagnostic
programs. Import these libraries normally; process isolation limits file access and
robot API access, not these installed image/numerical libraries.

Development reasoning, replay and code generation use only the development_seeds
list in the current stage bindings. Do not infer seed partitions from historical
examples or assume a fixed cohort size. Scores and denominators come from each
result's requested_instance_ids and actual trials. Independent evaluation outcomes,
even aggregate rates, cannot guide code or skill changes. A post-freeze reporting
stage may describe its supplied evaluation results without changing frozen code.

Public API poses have explicit conventions: world TCP/base/grasp and move_hand
use XYZW, get_object_pose returns WXYZ, solve_ik accepts WXYZ, and
get_robot_relative_eef_pose is base-relative XYZW. Convert only at documented
boundaries; SciPy Rotation.from_quat defaults to XYZW. joint4 is the controllable
shared prismatic lift in metres, not a fixed joint. Use only selected APIs.

Use public observations only: no simulator internals, task predicates, asset geometry,
private object state, seed branching or coordinates fitted to a particular snapshot.
Inputs, shared skills and evidence are read-only; write the requested deliverables
under outputs/. Only the Coordinator edits shared skills.

Locate files with glob_files, search text with grep_files, and read selected files
with read_file. List a directory with path="inputs", pattern="*"; use ** only for
a recursive search within the selected directory.
Scope every search to this task workspace, explicitly published references or this
task's private /tmp. Do not search the machine root, host home, full repository,
other tasks or unpublished evaluation data. Do not modify system files or settings.

This task has a private /tmp shared by its Fix/Evo sessions and development replays.
Validation and held-out replays use separate evaluation temporary directories,
initialized with development files; their writes are not returned to this /tmp.
Other tasks and the host's temporary files are not visible there. The bound
scratch_directory is /tmp/scratch and persists across this task's stages.
Use its absolute path in file tools and "$TMPDIR/probe.py" in Bash. HOME is unchanged.
Each Bash starts in the task workspace; cd/export do not persist to the next call.
For recorded evidence formats, read inputs/research/trace-diagnosis.md in stages that
require diagnosis. The current stage specifies whether live diagnosis is available.
The program owns scheduled evaluations; do not
launch or poll another campaign or duplicate an evaluation assigned to it.

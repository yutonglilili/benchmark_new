# Lift2 recorded evidence diagnosis

Use run-local Agent Evidence operation manifests and structured returns. Tool
names are task-selected; do not assume every entry below is present.

| Signal | Interpretation to test |
|---|---|
| SAM3 result empty or below threshold | prompt/visibility/localization failure |
| `sample_grasp_pose` returns no aligned pair | perception or grasp-service failure |
| `solve_ik` fails | target/frame/orientation/workspace hypothesis is wrong |
| motion returns `false` | planner or trajectory execution did not reach target |
| `grasp_object.failure_phase` | earliest structured grasp failure |
| contact at close but not after lift | object was not retained |
| navigation candidate differs from requested goal | fallback reached, requested docking not proven |
| task incomplete after successful commands | policy omitted goal verification or final interaction |

Compare state, synchronized camera observations, and public result artifacts
immediately before, during, and after the earliest divergent Tool call. Separate
infrastructure errors from policy failures, but preserve both records. Never
infer success from stdout, a nonempty grasp, or a planned trajectory alone.

## Programs and evidence files

Supplied evaluated programs have an adjacent .context.json with their original working
and import directories. Read those helpers when inspecting a parent. Put the next
revision's runtime helpers beside its code under outputs/; /tmp is live scratch.
Each evaluated program has independent writable files; trial results provide its actual
program_workspace. Read the recorded files without launching a new execution.

- Use each supplied trial's `evidence` path as its recorded run directory. For a
  completed frozen-code replay, read `trial_*/summary.txt` beneath that directory:
  its `Environment response` contains stdout, stderr, reward and task completion.
  The preceding part embeds the evaluated source code: a log string found there
  does not prove that branch ran. Search the `Environment response` stdout/stderr
  for executed log messages, or inspect the corresponding operation manifests.
  The same `trial_*` directory contains the evaluated `code.py`. Discover its name
  with glob_files; do not infer it from a candidate's score or an older attempt.
- `trial_*/trace.json` is a JSON list of calls, not a dictionary with an
  `operations` field. Iterate over the list and select `entry["function"]`;
  entries include `args`, `timestamp` (seconds) and `duration_ms`, with `result`
  or an error for the call. `entry["result"]` is the trace logger's summary,
  not always the API return itself. Its generic branch wraps a serializable return
  in another `result`: for `get_room_context`, read
  `entry["result"]["result"]["map_origin_world_xy"]`, for example. Specialized
  summaries (such as segmentation) have different fields; inspect the recorded
  summary instead of applying this extra lookup to every function.
  Arguments and results may be simplified: for example,
  `args.arg0` can be the string `"<class 'tuple'>"`, not a pose to index or convert
  to floats. Read the corresponding `agent_evidence/` operation manifest and its
  recorded arrays for numeric arguments, results and state. Do not infer argument
  names such as `arg1`; inspect the actual record or the public API signature.
  One-shot diagnostics may also emit `stdout.txt` or
  `stderr.txt`; these are not the frozen evaluation's output layout. Use the files
  actually present in the supplied evidence directory.
- agent_evidence/evidence-index.jsonl lists operations in order. Use the tool_id and
  manifest path from the index, rather than guessing operation directory names.
  Manifest paths are relative to agent_evidence/.
- Follow the manifest's recorded `capture_profile`: arm motion, home, arm lift,
  and gripper open/close now record head/left-wrist/right-wrist RGB only.
  Their observations do not include depth. Older records may include depth;
  perception and grasp calls retain their own declared camera payloads.
- Each operation manifest contains public arguments, result, exception, capability_events
  and state_before/state_after. A tool may return None while capability_events records
  its motion/gripper feedback; do not assume every result is an array or dictionary.
  Read the API return directly with `json.load(open(manifest_path))["result"]`.
  Robot state can precede this field; printing only the first characters of the JSON
  does not show which return fields exist. For `get_room_context`, map origin, grid
  resolution, grid size and destinations are in this result alongside the map image
  reference. The API reference documents the PNG-to-world cell mapping.
- Array/image references are relative to agent_evidence/. Public API paths are also
  readable as returned. Read images with read_file, arrays through NumPy allow_pickle=False.
- Recorded NumPy values are references such as `{"array": {"path": "operations/...npy"}}`,
  not inline coordinates. Load the referenced array before slicing or rounding it.
- For `navigate_to_pose`, `arguments.pose_2d` can be an `(x, y, yaw)` sequence or
  the route mapping returned by `get_room_navigation_route`. For a route mapping,
  its requested destination is `goal_pose_world_xyyaw`; do not index the mapping
  with `0`/`1` or treat it as an array. The actual achieved pose is in the recorded
  result and `state_after`, not necessarily the requested destination.
- A direct `get_env_observation` call returns uint8 RGB (H, W, 3) and float32 depth
  (H, W) in metres from the selected head or wrist camera. With `include_calibration=True`,
  result[2] is K and result[3] maps optical coordinates to the robot base at capture time.
  Motion keyframes can be RGB-only. Recorded sensor depth may retain a singleton channel.
  New captures are natively 160 x 120 pixels (W x H), including depth; older evidence
  retains its original size. Read each recorded shape and intrinsics rather than
  reusing pixel coordinates across observations of different sizes.
  Use the observation's camera/time and matching intrinsics/extrinsics. For metric Z,
  camera XYZ is ((u-cx)*Z/fx, (v-cy)*Z/fy, Z); extrinsics_world maps ROS optical camera
  coordinates (+X right, +Y down, +Z forward) into world. Check finite depth first.
- Only actually recorded streams exist. Missing images are not evidence of task success.

After episode termination, robot-motion calls raise `ToolContextExpiredError`
("Robot motion is disabled after termination") before operation recording; they
neither move the robot nor create operation manifests. Read-only calls can still
run until the episode is closed. A program that catches and discards this exception
can therefore leave later read-only records but no records for its attempted
motion calls. Check the native summary's `Task Completed` and `Terminated` fields
and the evaluated program's exception handling before interpreting such gaps as
missing APIs or recorder loss. A missing manifest alone does not establish why a
call did not execute.

Example: inspect grasp feedback and base pose from one supplied seed's evidence.
Replace the example root with that seed's published `agent_evidence/` directory;
both manifest paths and array paths below are relative to this same root.

```python
import json
from pathlib import Path
import numpy as np

root = Path("path/to/agent_evidence")
for line in (root / "evidence-index.jsonl").read_text().splitlines():
    entry = json.loads(line)
    manifest = json.loads((root / entry["manifest"]).read_text())
    name, result = manifest["public_name"], manifest["result"]
    if manifest["exception"] is not None:
        print(entry["operation_id"], manifest["exception"])
    elif name == "grasp_object":
        print(entry["operation_id"], result["success"],
              result["failure_phase"], result["object_retained"])
    elif name == "get_robot_position":
        position, quaternion_xyzw, yaw = (
            np.load(root / ref["array"]["path"], allow_pickle=False)
            for ref in result
        )
        print(entry["operation_id"], position, quaternion_xyzw, yaw)
```

Pose conventions are API-specific: world metres; arm 0 left/1 right; solve_ik and
get_object_pose use WXYZ, while TCP pose getters and move_hand use XYZW. TCP approach
is +X, closing direction +Y, binormal +Z. Robot-self collision checking is not full-scene
obstacle avoidance; inspect observed motion and the public return values.

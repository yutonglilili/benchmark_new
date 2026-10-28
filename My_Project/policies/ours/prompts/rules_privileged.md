# Working rules

Use the supplied task, API reference, code and recorded evidence. Write only this
stage's authorized files. Inputs and earlier submissions are read-only. Do not
edit or bypass controller-supplied runtime.py, pose_api.py or code.py, or launch
simulator runs or services.

Deployed tools expose run(inputs), keep helpers in their modules and use only
public inputs and installed numerical libraries. Keep private snapshot values,
reader imports and instance-specific answers out of deployed code and handoffs.
Import runtime (or import call_tool from runtime) before calling registered tools;
the runner does not inject the name runtime. Use registered IDs and call sites.

Use world metres, XYZW quaternions and radians through Pose/PublicPoseAPI. Raw
robot APIs keep their documented conventions: get_object_pose and solve_ik use
WXYZ, while TCP pose getters and move_hand use XYZW. Convert explicitly at those
boundaries using inputs/api-reference.md; never assume all raw quaternions are XYZW.
Develop only from the bound training_seeds and supplied training records; do not
infer a fixed cohort size or special-case seed IDs in deployed code. Decode
recorded arrays/tuples with replay_codec. Inspect relevant records rather than
dumping large arrays. Cite exact supplied case/execution IDs.

Separate facts, hypotheses and unknowns. A valid output or offline improvement does
not prove physical success. Distinguish an unreached tool from a locally useful
tool whose surrounding actions failed. Historical comments are not current evidence.

When the stage binding says `human_policy_enabled=true`, the inner workspace also
contains `inputs/human_policy.py` and its declared `human_policy_rules.json`.
This optional L3 interface combines those strategy rules with the current L2
pose, authored geometry and part hierarchy. It can therefore return a concrete
world contact point and `ours.pose/v1` candidate: for example, a microwave
front-handle horizontal-leading grasp, a drawer top-down grasp, a bowl/cup rim
pinch, a support-aligned place pose, or a support-near-edge docking pose. For an
articulated part it may also return a direction computed from the observed joint
axis and contact point. The rule supplies the local axis, surface selector,
relative height band, entry retreat and clearance; L2 supplies the scene-specific
transform and geometry. Treat the result as a candidate to check and generalize in a
public tool, never as a success label or action trace. Do not copy its
coordinates, pose, or rule implementation into delivered code, or import it
from a candidate tool. When disabled, those files do not exist.

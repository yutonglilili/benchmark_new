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

Use world metres, XYZW quaternions and radians through Pose/PublicPoseAPI. Decode
recorded arrays/tuples with replay_codec. Inspect relevant records rather than
dumping large arrays. Cite exact supplied case/execution IDs.

Separate facts, hypotheses and unknowns. A valid output or offline improvement does
not prove physical success. Distinguish an unreached tool from a locally useful
tool whose surrounding actions failed. Historical comments are not current evidence.

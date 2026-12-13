"""Variant 01: measured-residual seat closure, base actuator only.

Revision-4 draw-pull pipeline (helpers/core.py) plus one new consumer step:
when the measured post-approach seat shortfall is outside the IK-solvable set,
`trial_w04_p01` is asked for exactly one bounded base step with a predicted
post-step residual. The step runs only for verdict corrective_step with
motion_commanded false, predicted_inside true, every base component inside
the declared caps and the clearance/standoff floor preserved. The pose is then
MEASURED again and the pads close only on that fresh measurement. The pinch-
refinement and reach-placement consumers stay disabled.
"""

from helpers.core import CFG, run_task as _core_run

CFG.update({
    "planner": True,
    "planner_alias": "trial_w04_p01",
    "refine": False,
    "refine_alias": "trial_w01_p01",
    "reach": False,
    "reach_alias": "trial_w01_p02",
    "closure_rounds": 2,
    "closure_joint4": False,
    "closure_min_radius_m": 0.42,
    "closure_min_standoff_m": 0.05,
    "closure_caps": {"forward_m": 0.10, "lateral_m": 0.08, "delta_yaw_rad": 0.20},
})


def run_task(public, tools):
    return _core_run(public, tools)

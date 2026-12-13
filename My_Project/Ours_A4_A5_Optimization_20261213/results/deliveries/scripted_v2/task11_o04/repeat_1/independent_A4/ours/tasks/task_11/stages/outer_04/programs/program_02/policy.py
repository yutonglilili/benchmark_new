"""Variant 02: seat closure with joint4 as a second actuator.

Same revision-4 pipeline and the same `trial_w04_p01` consumer as variant 01,
but the tool's in-range absolute joint4_target_m is executed when it names the
lift as actuator (closure_joint4 true). That command is taken only from the
returned field, only inside the published travel range, and only together with
a verdict predicting the corrected pose inside the gates; otherwise joint4 is
left alone. Base caps unchanged, so one bounded base step plus one lift move
are the whole correction budget. The pose is re-measured after either actuator
and the grip decision uses that measurement, never the predicted residual.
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
    "closure_joint4": True,
    "closure_min_radius_m": 0.42,
    "closure_min_standoff_m": 0.05,
    "closure_caps": {"forward_m": 0.10, "lateral_m": 0.08, "delta_yaw_rad": 0.20},
})


def run_task(public, tools):
    return _core_run(public, tools)

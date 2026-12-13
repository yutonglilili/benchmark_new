"""Variant 04: seat closure plus the reach-placement docking model.

Revision-4 reach consumer re-enabled next to the new closure planner. When the
standoff is reached and the read-only IK probe still rejects the seat point,
`trial_w01_p02` is asked where the base should stand; one navigate_relative-
shaped delta is executed only from a placement reporting feasible, reach_ok and
clearance_ok true (a clearance success with reach_ok false is the recorded
failure mode and is skipped), each component inside the frozen caps. If it
names nothing, the measured creep decides. `trial_w04_p01` then owns the
residual-driven base step from the MEASURED post-docking shortfall, base
actuator only. The pinch-refinement model stays off here.
"""

from helpers.core import CFG, run_task as _core_run

CFG.update({
    "planner": True,
    "planner_alias": "trial_w04_p01",
    "refine": False,
    "refine_alias": "trial_w01_p01",
    "reach": True,
    "reach_alias": "trial_w01_p02",
    "closure_rounds": 2,
    "closure_joint4": False,
    "closure_min_radius_m": 0.42,
    "closure_min_standoff_m": 0.05,
    "closure_caps": {"forward_m": 0.10, "lateral_m": 0.08, "delta_yaw_rad": 0.20},
})


def run_task(public, tools):
    return _core_run(public, tools)

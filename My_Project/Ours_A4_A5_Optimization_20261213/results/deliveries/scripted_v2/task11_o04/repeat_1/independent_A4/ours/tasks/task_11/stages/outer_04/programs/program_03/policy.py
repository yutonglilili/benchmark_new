"""Variant 03: seat closure plus the earlier pinch-pose refinement fallback.

Revision-4 refinement consumer re-enabled next to the new closure planner: a
seat the joint-space path could not reach is handed to `trial_w01_p01` with the
published six pinch limits. A feasible verdict closes the pads where they
actually are and requires a complete 20D joint target; infeasible_within_cone
buys one bounded base reposition instead of more tilt/arm variants; an
unverifiable answer leaves the measured 0.030 m seat tolerance in charge.
`trial_w04_p01` still owns the residual-driven base step (base actuator only),
and the reach-placement model stays off in this variant.
"""

from helpers.core import CFG, run_task as _core_run

CFG.update({
    "planner": True,
    "planner_alias": "trial_w04_p01",
    "refine": True,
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

"""Measured hold + graded (escape-margin) retention gate: a positive margin
keeps the bite with halved increments instead of tearing it off the bar."""
import math
import time

import numpy as np

import helpers.core as _core
for _n, _v in (("math", math), ("time", time), ("np", np)):
    if not hasattr(_core, _n):
        setattr(_core, _n, _v)

from helpers.core import run_task_cfg

CFG = {"name": "measured-hold-and-graded-retention",
       "use_ret1": True,
       "use_ret2": True}


def run_task(public, tools):
    return run_task_cfg(public, tools, CFG)

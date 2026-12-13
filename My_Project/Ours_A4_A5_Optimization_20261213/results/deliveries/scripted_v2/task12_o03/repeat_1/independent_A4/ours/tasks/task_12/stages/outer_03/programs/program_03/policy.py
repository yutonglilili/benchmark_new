"""Graded retention alone: the escape-margin estimate decides continue /
re-seat / abandon, with the older per-step retention gate kept off."""
import math
import time

import numpy as np

import helpers.core as _core
for _n, _v in (("math", math), ("time", time), ("np", np)):
    if not hasattr(_core, _n):
        setattr(_core, _n, _v)

from helpers.core import run_task_cfg

CFG = {"name": "graded-retention-only",
       "use_ret1": False,
       "use_ret2": True}


def run_task(public, tools):
    return run_task_cfg(public, tools, CFG)

# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Evaluation orchestration: episode runner, agent interfaces, and summaries.

Concrete policy adapters live in ``policies/<policy>/*_adapter.py`` and are
imported by the corresponding ``evaluate_*.py`` entry point. There is no
central policy registry.

Submodules are loaded lazily via :pep:`562` ``__getattr__`` so that callers can
``from robolab.eval.runner import add_common_eval_args`` *before* ``AppLauncher``
launches without triggering the isaaclab-dependent imports in :mod:`episode`
and :mod:`summarize`. Public names resolve at attribute-access time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .agent import Agent
    from .inference_client import InferenceClient
    from .episode import run_episode
    from .runner import add_common_eval_args, run_evaluation
    from .summarize import summarize_run

__all__ = [
    "Agent",
    "InferenceClient",
    "add_common_eval_args",
    "run_episode",
    "run_evaluation",
    "summarize_run",
]


def __getattr__(name: str):
    if name == "Agent":
        from .agent import Agent

        return Agent
    if name == "InferenceClient":
        from .inference_client import InferenceClient

        return InferenceClient
    if name == "run_episode":
        from .episode import run_episode

        return run_episode
    if name == "summarize_run":
        from .summarize import summarize_run

        return summarize_run
    if name in ("add_common_eval_args", "run_evaluation"):
        from . import runner

        return getattr(runner, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

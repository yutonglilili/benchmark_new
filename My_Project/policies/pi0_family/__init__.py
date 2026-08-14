# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

__all__ = ["Pi0DroidLift2Agent", "Pi0AlohaLift2Agent"]


def __getattr__(name: str):
    if name == "Pi0DroidLift2Agent":
        from .droid_adapter import Pi0DroidLift2Agent

        return Pi0DroidLift2Agent
    if name == "Pi0AlohaLift2Agent":
        from .aloha_adapter import Pi0AlohaLift2Agent

        return Pi0AlohaLift2Agent
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

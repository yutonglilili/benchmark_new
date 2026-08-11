# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

__all__ = ["Pi0DroidJointposClient", "Pi0Lift2JointposClient"]


def __getattr__(name: str):
    if name == "Pi0DroidJointposClient":
        from .client import Pi0DroidJointposClient

        return Pi0DroidJointposClient
    if name == "Pi0Lift2JointposClient":
        from .lift2_client import Pi0Lift2JointposClient

        return Pi0Lift2JointposClient
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

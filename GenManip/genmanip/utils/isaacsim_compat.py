"""
Compatibility helpers for running GenManip on Isaac Sim 6.

This module installs lightweight legacy import shims so the existing
`omni.isaac.*` imports in GenManip keep resolving to Isaac Sim 6 classes.
The shims are intentionally narrow and only cover the APIs currently used
inside this repository.
"""

from __future__ import annotations

import sys
from types import ModuleType
from typing import Any

_SHIMS_INSTALLED = False


def _ensure_module(name: str) -> ModuleType:
    module = sys.modules.get(name)
    if module is None:
        module = ModuleType(name)
        module.__dict__.setdefault("__path__", [])
        sys.modules[name] = module
        parent_name, _, child_name = name.rpartition(".")
        if parent_name:
            parent = _ensure_module(parent_name)
            setattr(parent, child_name, module)
    return module


def _load_runtime_bindings() -> dict[str, Any]:
    from isaacsim.core.api import World
    from isaacsim.core.api.materials import PhysicsMaterial
    from isaacsim.core.api.materials.omni_pbr import OmniPBR
    from isaacsim.core.api.objects import VisualCuboid
    from isaacsim.core.prims import (
        SingleArticulation,
        SingleGeometryPrim,
        SingleRigidPrim,
        SingleXFormPrim,
    )
    from isaacsim.core.utils import extensions as extensions_utils
    from isaacsim.core.utils import prims as prims_utils
    from isaacsim.core.utils import semantics as semantics_utils
    from isaacsim.core.utils import stage as stage_utils
    from isaacsim.core.utils import types as types_utils
    from isaacsim.sensors.camera import Camera

    class Robot(SingleArticulation):
        """Drop-in replacement for the removed omni.isaac.core Robot wrapper."""

        def __init__(
            self,
            prim_path: str,
            name: str = "robot",
            position=None,
            translation=None,
            orientation=None,
            scale=None,
            visible=None,
        ) -> None:
            super().__init__(
                prim_path=prim_path,
                name=name,
                position=position,
                translation=translation,
                orientation=orientation,
                scale=scale,
                visible=visible,
            )

    class Franka(Robot):
        """Minimal Franka compatibility wrapper backed by SingleArticulation."""

        def __init__(self, prim_path: str, name: str = "franka", **kwargs) -> None:
            super().__init__(prim_path=prim_path, name=name, **kwargs)

    def add_update_semantics(
        prim: Any, semantic_label: str, type_label: str = "class"
    ) -> None:
        semantics_utils.add_labels(
            prim,
            [semantic_label],
            instance_name=type_label,
            overwrite=True,
        )

    return {
        "World": World,
        "Articulation": SingleArticulation,
        "GeometryPrim": SingleGeometryPrim,
        "RigidPrim": SingleRigidPrim,
        "SingleArticulation": SingleArticulation,
        "XFormPrim": SingleXFormPrim,
        "PhysicsMaterial": PhysicsMaterial,
        "OmniPBR": OmniPBR,
        "VisualCuboid": VisualCuboid,
        "Camera": Camera,
        "Robot": Robot,
        "Franka": Franka,
        "add_update_semantics": add_update_semantics,
        "enable_extension": extensions_utils.enable_extension,
        "prims_utils": prims_utils,
        "stage_utils": stage_utils,
        "types_utils": types_utils,
        "semantics_utils": semantics_utils,
    }


def install_legacy_isaacsim_shims(silent: bool = False) -> bool:
    """Install `omni.isaac.*` aliases that point to Isaac Sim 6 modules."""

    global _SHIMS_INSTALLED
    if _SHIMS_INSTALLED:
        return True

    try:
        runtime = _load_runtime_bindings()
    except Exception:
        if silent:
            return False
        raise

    try:
        import omni  # noqa: F401
    except Exception:
        _ensure_module("omni")

    _ensure_module("omni.isaac")

    core_module = _ensure_module("omni.isaac.core")
    core_module.World = runtime["World"]

    articulations_module = _ensure_module("omni.isaac.core.articulations")
    articulations_module.Articulation = runtime["Articulation"]

    prims_module = _ensure_module("omni.isaac.core.prims")
    prims_module.Articulation = runtime["Articulation"]
    prims_module.GeometryPrim = runtime["GeometryPrim"]
    prims_module.RigidPrim = runtime["RigidPrim"]
    prims_module.XFormPrim = runtime["XFormPrim"]

    materials_module = _ensure_module("omni.isaac.core.materials")
    materials_module.PhysicsMaterial = runtime["PhysicsMaterial"]
    materials_module.OmniPBR = runtime["OmniPBR"]

    omni_pbr_module = _ensure_module("omni.isaac.core.materials.omni_pbr")
    omni_pbr_module.OmniPBR = runtime["OmniPBR"]

    objects_module = _ensure_module("omni.isaac.core.objects")
    objects_module.VisualCuboid = runtime["VisualCuboid"]

    robots_module = _ensure_module("omni.isaac.core.robots")
    robots_module.Robot = runtime["Robot"]

    robot_module = _ensure_module("omni.isaac.core.robots.robot")
    robot_module.Robot = runtime["Robot"]

    utils_module = _ensure_module("omni.isaac.core.utils")
    utils_module.prims = _ensure_module("omni.isaac.core.utils.prims")
    utils_module.stage = _ensure_module("omni.isaac.core.utils.stage")
    utils_module.types = _ensure_module("omni.isaac.core.utils.types")
    utils_module.semantics = _ensure_module("omni.isaac.core.utils.semantics")
    utils_module.extensions = _ensure_module("omni.isaac.core.utils.extensions")

    prims_utils_module = sys.modules["omni.isaac.core.utils.prims"]
    for name in (
        "create_prim",
        "delete_prim",
        "get_prim_at_path",
        "get_prim_parent",
        "get_prim_path",
        "is_prim_path_valid",
    ):
        setattr(prims_utils_module, name, getattr(runtime["prims_utils"], name))

    stage_utils_module = sys.modules["omni.isaac.core.utils.stage"]
    for name in ("add_reference_to_stage", "get_current_stage"):
        setattr(stage_utils_module, name, getattr(runtime["stage_utils"], name))

    types_utils_module = sys.modules["omni.isaac.core.utils.types"]
    types_utils_module.JointsState = runtime["types_utils"].JointsState

    semantics_utils_module = sys.modules["omni.isaac.core.utils.semantics"]
    semantics_utils_module.add_update_semantics = runtime["add_update_semantics"]

    extensions_utils_module = sys.modules["omni.isaac.core.utils.extensions"]
    extensions_utils_module.enable_extension = runtime["enable_extension"]

    sensor_module = _ensure_module("omni.isaac.sensor")
    sensor_module.Camera = runtime["Camera"]

    franka_module = _ensure_module("omni.isaac.franka")
    franka_module.Franka = runtime["Franka"]

    _SHIMS_INSTALLED = True
    return True


__all__ = ["install_legacy_isaacsim_shims"]

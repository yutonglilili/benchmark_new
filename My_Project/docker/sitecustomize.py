"""Runtime-only compatibility hooks for the Isaac Sim project image.

This file is installed only inside the Docker image.  The project robot YAML
contains the three virtual holonomic base joints for the BASE planner.  The
ARM planner uses ``base_link`` as its kinematic root, so those virtual joints
are outside its tree and newer CuRobo releases correctly reject them when
they are listed in ``lock_joints``.  Older CuRobo releases silently ignored
the entries, which is why the same project worked on the previous machine.

Keep the source YAML unchanged: filter only this one project-owned config at
runtime, and leave all other CuRobo configurations untouched.
"""

from __future__ import annotations

from pathlib import Path


try:
    import curobo.config_io as _config_io

    _original_load_yaml = _config_io.load_yaml
    _robot_config_suffix = Path("assets/robots/ARX-lift2/curobo/robot.yaml")

    def _load_yaml_compat(file_path):
        config = _original_load_yaml(file_path)
        if isinstance(file_path, (str, Path)):
            try:
                path = Path(file_path).resolve()
            except (OSError, RuntimeError):
                path = Path(str(file_path))
            if path.as_posix().endswith(_robot_config_suffix.as_posix()):
                kinematics = config.get("robot_cfg", {}).get("kinematics", {})
                locks = kinematics.get("lock_joints")
                if isinstance(locks, dict):
                    for name in (
                        "base_footprint_x_joint",
                        "base_footprint_y_joint",
                        "base_footprint_rz_joint",
                    ):
                        locks.pop(name, None)
        return config

    _config_io.load_yaml = _load_yaml_compat
except Exception:
    # sitecustomize must never prevent Isaac Sim itself from starting.  The
    # normal CuRobo error remains visible if this hook cannot be installed.
    pass

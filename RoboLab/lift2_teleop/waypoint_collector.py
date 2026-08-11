from __future__ import annotations

from pathlib import Path

import torch
from isaaclab.utils import math as math_utils

from robolab.core.skills.waypoints import (
    PoseRecord,
    WaypointRecord,
    WaypointSkillTemplate,
    save_waypoint_skill,
)


class WaypointCollector:
    """Capture actual Lift2 TCP poses for one fixed-scene waypoint skill."""

    def __init__(
        self,
        output_path: str,
        *,
        skill_id: str,
        reference_name: str,
        reference_prim_path: str | None,
        target_body_name: str | None,
        target_body_prim_path: str | None,
        tcp_offset: tuple[float, float, float],
        max_steps: int,
    ):
        self.output_path = Path(output_path).expanduser().resolve()
        if self.output_path.exists():
            raise FileExistsError(
                f"Waypoint output already exists: {self.output_path}. "
                "Choose another path or remove it before starting a new capture."
            )
        self.skill_id = skill_id
        self.reference_name = reference_name
        self.reference_prim_path = reference_prim_path
        self.target_body_name = target_body_name
        self.target_body_prim_path = target_body_prim_path
        self.tcp_offset = tuple(float(value) for value in tcp_offset)
        self.max_steps = int(max_steps)
        self.waypoints: list[WaypointRecord] = []
        self.capture_count = 0
        self._physics_body_views: dict[str, object] = {}

    def capture(self, env, mapper, arm: str) -> WaypointRecord:
        """Capture one arm (kept for the keyboard P/O workflow)."""

        self._validate_capture(env, mapper)
        if arm not in mapper.schema.arms:
            raise ValueError(f"Arm {arm!r} is not active; available arms: {mapper.schema.arms}.")
        context = self._capture_context(env)
        waypoint = self._capture_arm(env, mapper, arm, context, name=f"waypoint_{len(self.waypoints):03d}")
        self.waypoints.append(waypoint)
        self.capture_count += 1
        save_waypoint_skill(self.template, self.output_path)
        return waypoint

    def capture_all(self, env, mapper) -> tuple[WaypointRecord, WaypointRecord]:
        """Atomically snapshot both arms plus the shared base and all joints."""

        self._validate_capture(env, mapper)
        missing = [arm for arm in ("left", "right") if arm not in mapper.schema.arms]
        if missing:
            raise ValueError(f"Dual-arm capture requires left and right arms; missing: {tuple(missing)}.")
        group = f"capture_{self.capture_count:03d}"
        context = self._capture_context(env)
        records = tuple(
            self._capture_arm(
                env,
                mapper,
                arm,
                context,
                name=f"waypoint_{self.capture_count:03d}_{arm}",
                capture_group=group,
            )
            for arm in ("left", "right")
        )
        self.waypoints.extend(records)
        self.capture_count += 1
        # Write only after both records exist, so one X press can never leave a
        # half-captured left/right pair in the JSON.
        save_waypoint_skill(self.template, self.output_path)
        return records

    @staticmethod
    def _validate_capture(env, mapper) -> None:
        if env.num_envs != 1:
            raise ValueError("Waypoint capture requires --num_envs 1.")
        if mapper.schema.mode not in ("relative_ik", "absolute_ik"):
            raise ValueError(
                "Waypoint capture requires an IK action mode, got "
                f"{mapper.schema.mode!r}."
            )

    def _capture_context(self, env) -> dict:
        reference_pos_w, reference_quat_w = _scene_pose_w(
            env,
            self.reference_name,
            self.reference_prim_path,
            role="Reference",
            physics_body_views=self._physics_body_views,
        )
        target_body_world = self.target_body_pose(env)
        robot = env.scene["robot"]
        base_pos_reference, base_quat_reference = math_utils.subtract_frame_transforms(
            reference_pos_w,
            reference_quat_w,
            robot.data.root_pos_w[:, :3],
            robot.data.root_quat_w,
        )
        joint_names = tuple(str(name) for name in getattr(robot.data, "joint_names", ()))
        joint_positions = tuple(float(value) for value in robot.data.joint_pos[0].detach().cpu().tolist())
        joint_velocities = tuple(float(value) for value in robot.data.joint_vel[0].detach().cpu().tolist())
        if not (len(joint_names) == len(joint_positions) == len(joint_velocities)):
            raise ValueError(
                "Robot joint state length mismatch: "
                f"names={len(joint_names)}, positions={len(joint_positions)}, velocities={len(joint_velocities)}."
            )
        return {
            "reference_pos_w": reference_pos_w,
            "reference_quat_w": reference_quat_w,
            "base_world": _pose_record(robot.data.root_pos_w[0, :3], robot.data.root_quat_w[0]),
            "base_reference": _pose_record(base_pos_reference[0], base_quat_reference[0]),
            "lift_position": _lift_position(robot),
            "joint_names": joint_names,
            "joint_positions": joint_positions,
            "joint_velocities": joint_velocities,
            "target_body_world": target_body_world,
        }

    def target_body_pose(self, env) -> PoseRecord | None:
        """Read the selected target body's current pose from simulation state."""

        if self.target_body_name is None:
            return None
        target_body_pos_w, target_body_quat_w = _scene_pose_w(
            env,
            self.target_body_name,
            self.target_body_prim_path,
            role="Target body",
            physics_body_views=self._physics_body_views,
            require_rigid_body=True,
        )
        return _pose_record(target_body_pos_w[0], target_body_quat_w[0])

    def _capture_arm(self, env, mapper, arm: str, context: dict, *, name: str, capture_group: str | None = None):
        robot = env.scene["robot"]
        term = env.action_manager.get_term(mapper.schema.arm_term(arm))
        control_pos_b, control_quat_b = term._compute_frame_pose()
        control_pos_w, control_quat_w = math_utils.combine_frame_transforms(
            robot.data.root_pos_w[:, :3],
            robot.data.root_quat_w,
            control_pos_b,
            control_quat_b,
        )
        tcp_offset = torch.tensor(
            self.tcp_offset,
            dtype=control_pos_w.dtype,
            device=control_pos_w.device,
        ).unsqueeze(0)
        tcp_pos_w = control_pos_w + math_utils.quat_apply(control_quat_w, tcp_offset)
        tcp_quat_w = control_quat_w

        tcp_pos_reference, tcp_quat_reference = math_utils.subtract_frame_transforms(
            context["reference_pos_w"],
            context["reference_quat_w"],
            tcp_pos_w,
            tcp_quat_w,
        )
        return WaypointRecord(
            name=name,
            tcp_world=_pose_record(tcp_pos_w[0], tcp_quat_w[0]),
            tcp_reference=_pose_record(tcp_pos_reference[0], tcp_quat_reference[0]),
            base_world=context["base_world"],
            base_reference=context["base_reference"],
            gripper_closed=bool(mapper.gripper_closed[arm]),
            max_steps=self.max_steps,
            arm=arm,
            lift_position=context["lift_position"],
            capture_group=capture_group,
            joint_names=context["joint_names"],
            joint_positions=context["joint_positions"],
            joint_velocities=context["joint_velocities"],
            target_body_world=context["target_body_world"],
        )

    @property
    def template(self) -> WaypointSkillTemplate:
        return WaypointSkillTemplate(
            skill_id=self.skill_id,
            arm="mixed",
            reference_name=self.reference_name,
            reference_prim_path=self.reference_prim_path,
            tcp_offset=self.tcp_offset,
            waypoints=tuple(self.waypoints),
            target_body_name=self.target_body_name,
            target_body_prim_path=self.target_body_prim_path,
        )


def _pose_record(position: torch.Tensor, quaternion_wxyz: torch.Tensor) -> PoseRecord:
    return PoseRecord(
        position=tuple(float(value) for value in position.detach().cpu().tolist()),
        quaternion_wxyz=tuple(float(value) for value in quaternion_wxyz.detach().cpu().tolist()),
    )


def _lift_position(robot) -> float:
    joint_names = list(getattr(robot.data, "joint_names", ()))
    if "joint4" not in joint_names:
        raise KeyError(f"Lift2 waypoint capture requires joint4; available joints: {tuple(joint_names)}")
    return float(robot.data.joint_pos[0, joint_names.index("joint4")].item())


def _scene_pose_w(
    env,
    entity_or_body_name: str,
    prim_path: str | None,
    *,
    role: str,
    physics_body_views: dict[str, object] | None = None,
    require_rigid_body: bool = False,
):
    for collection_name in ("rigid_objects", "articulations", "extras"):
        collection = getattr(env.scene, collection_name, {})
        if entity_or_body_name not in collection:
            continue
        entity = collection[entity_or_body_name]
        data = getattr(entity, "data", None)
        if data is not None and hasattr(data, "root_pos_w"):
            return data.root_pos_w[:, :3].detach().clone(), data.root_quat_w.detach().clone()
        positions, quaternions = entity.get_world_poses()
        return (
            torch.as_tensor(positions[:1], dtype=torch.float32, device=env.device),
            torch.as_tensor(quaternions[:1], dtype=torch.float32, device=env.device),
        )

    # A moving door is commonly one rigid body inside an articulation rather
    # than a separately registered scene entity. Resolve such body names from
    # PhysX state so the saved pose follows the simulated articulation.
    matches = []
    for articulation_name, articulation in getattr(env.scene, "articulations", {}).items():
        data = getattr(articulation, "data", None)
        body_names = tuple(str(name) for name in getattr(data, "body_names", ()))
        if entity_or_body_name not in body_names:
            continue
        body_index = body_names.index(entity_or_body_name)
        if not (hasattr(data, "body_pos_w") and hasattr(data, "body_quat_w")):
            continue
        matches.append((articulation_name, data, body_index))
    if len(matches) > 1:
        owners = tuple(name for name, _, _ in matches)
        raise KeyError(
            f"{role} body {entity_or_body_name!r} is ambiguous across articulations {owners}. "
            "Pass its USD prim path instead."
        )
    if matches:
        _, data, body_index = matches[0]
        return (
            data.body_pos_w[:, body_index, :3].detach().clone(),
            data.body_quat_w[:, body_index].detach().clone(),
        )

    if prim_path is None:
        raise KeyError(
            f"{role} {entity_or_body_name!r} is neither a scene entity nor an articulation body. "
            "Pass its scene USD prim path."
        )
    return _prim_pose_w(
        env,
        prim_path,
        role=role,
        physics_body_views=physics_body_views,
        require_rigid_body=require_rigid_body,
    )


def _prim_pose_w(
    env,
    prim_path: str,
    *,
    role: str,
    physics_body_views: dict[str, object] | None,
    require_rigid_body: bool,
):
    import omni.usd
    from pxr import Usd, UsdGeom, UsdPhysics

    stage = omni.usd.get_context().get_stage()
    prim = None
    live_prim_path = None
    for candidate in _live_prim_path_candidates(stage, prim_path, env_id=0):
        candidate_prim = stage.GetPrimAtPath(candidate)
        if candidate_prim.IsValid() and candidate_prim.IsActive():
            prim = candidate_prim
            live_prim_path = candidate
            break
    if prim is None:
        raise KeyError(f"{role} prim does not exist on the live stage: {prim_path}")

    rigid_prim = prim
    while rigid_prim.IsValid() and not rigid_prim.IsPseudoRoot():
        if rigid_prim.HasAPI(UsdPhysics.RigidBodyAPI):
            break
        rigid_prim = rigid_prim.GetParent()
    if rigid_prim.IsValid() and not rigid_prim.IsPseudoRoot():
        rigid_body_path = str(rigid_prim.GetPath())
        return _physics_body_pose_w(
            env,
            rigid_body_path,
            role=role,
            physics_body_views=physics_body_views,
            requested_prim_path=live_prim_path,
        )
    if require_rigid_body:
        raise ValueError(
            f"{role} prim {live_prim_path!r} has no rigid-body ancestor. "
            "Select the moving rigid link (for example the refrigerator door), "
            "or one of its child prims."
        )

    # Static reference frames are safe to read from USD. Dynamic bodies never
    # reach this fallback: with Fabric enabled, their authored USD transform is
    # not guaranteed to track the current PhysX pose.
    matrix = UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default())
    translation = matrix.ExtractTranslation()
    quaternion = matrix.ExtractRotationQuat()
    position = torch.tensor(
        [[float(translation[0]), float(translation[1]), float(translation[2])]],
        dtype=torch.float32,
        device=env.device,
    )
    imaginary = quaternion.GetImaginary()
    rotation = torch.tensor(
        [[float(quaternion.GetReal()), float(imaginary[0]), float(imaginary[1]), float(imaginary[2])]],
        dtype=torch.float32,
        device=env.device,
    )
    return position, rotation


def _physics_body_pose_w(
    env,
    rigid_body_path: str,
    *,
    role: str,
    physics_body_views: dict[str, object] | None,
    requested_prim_path: str | None,
):
    from isaacsim.core.simulation_manager import SimulationManager

    if physics_body_views is None:
        physics_body_views = {}
    view = physics_body_views.get(rigid_body_path)
    if view is None:
        simulation_view = SimulationManager.get_physics_sim_view()
        if simulation_view is None:
            raise RuntimeError(f"Cannot read {role.lower()} pose before the PhysX simulation view is initialized.")
        view = simulation_view.create_rigid_body_view(rigid_body_path)
        if getattr(view, "_backend", None) is None or int(view.count) != 1:
            count = int(view.count) if getattr(view, "_backend", None) is not None else 0
            raise RuntimeError(
                f"Could not create a unique PhysX rigid-body view for {role.lower()} "
                f"{rigid_body_path!r}; matched {count} bodies."
            )
        physics_body_views[rigid_body_path] = view
        requested_note = (
            f" (resolved from {requested_prim_path})"
            if requested_prim_path is not None and requested_prim_path != rigid_body_path
            else ""
        )
        print(f"[WaypointCollector] {role} uses live PhysX body {rigid_body_path}{requested_note}.")

    transforms = torch.as_tensor(view.get_transforms(), device=env.device)
    if transforms.shape != (1, 7) or not bool(torch.isfinite(transforms).all()):
        raise RuntimeError(
            f"Invalid PhysX transform for {role.lower()} {rigid_body_path!r}: "
            f"shape={tuple(transforms.shape)}."
        )
    position = transforms[:, :3].detach().clone()
    quaternion_xyzw = transforms[:, 3:7]
    quaternion_wxyz = torch.cat((quaternion_xyzw[:, 3:4], quaternion_xyzw[:, :3]), dim=-1)
    return position, quaternion_wxyz.detach().clone()


def _live_prim_path_candidates(stage, prim_path: str, env_id: int):
    """Yield the scene paths used by task object_prim_paths on the live stage."""
    if prim_path.startswith("/World/envs/"):
        yield prim_path
        return
    if not prim_path.startswith("/root"):
        raise ValueError(
            "The prim path must be a scene path beginning with '/root' "
            "or a complete live path beginning with '/World/envs/'."
        )
    expected_prefix = f"/World/envs/env_{int(env_id)}"
    if stage.GetPrimAtPath(expected_prefix).IsValid():
        env_prefix = expected_prefix
    else:
        env_token = f"/env_{int(env_id)}"
        env_prefix = None
        for prim in stage.Traverse():
            path = str(prim.GetPath())
            if env_token in path:
                env_prefix = path[: path.index(env_token) + len(env_token)]
                break
        if env_prefix is None:
            raise KeyError(f"Could not find live environment prefix for env_id={env_id}.")

    scene_prefix = env_prefix + "/scene"
    # Task files address objects in the source scene as /root/<path>. The
    # imported scene is mounted below /scene, where the source /root wrapper is
    # omitted in the replicated live stage. Keep the wrapper form as a fallback
    # for assets that preserve it.
    if prim_path.startswith("/root/"):
        yield scene_prefix + prim_path[len("/root"):]
        yield scene_prefix + prim_path
    else:
        yield scene_prefix + "/" + prim_path.lstrip("/")

from __future__ import annotations

import math
from dataclasses import dataclass

import torch
from isaaclab.utils import math as math_utils

from lift2_teleop.control.input import EdgeTracker, TeleopInputState


KEYBOARD_MOVE_STEP = 0.01
KEYBOARD_ROT_STEP = 0.05
QUEST_DEADZONE = 0.18
QUEST_TRIGGER_THRESHOLD = 0.5
QUEST_MAX_POSITION_STEP = 0.400
QUEST_MAX_ROTATION_STEP = 2.000
QUEST_POSITION_FOLLOW_ALPHA = 1.0
QUEST_ROTATION_FOLLOW_ALPHA = 0.9
QUEST_BASE_LINEAR_SPEED = 1.90
QUEST_BASE_FINE_LINEAR_SPEED = 0.60
QUEST_BASE_YAW_SPEED = 3.60
DEFAULT_LIFT_PRESETS = (0.10, 0.28, 0.46)
LIFT_POSITION_MIN = 0.0
LIFT_POSITION_MAX = 0.46


def action_term_slices(action_manager) -> dict[str, slice]:
    start = 0
    slices = {}
    for name, dim in zip(action_manager.active_terms, action_manager.action_term_dim):
        slices[name] = slice(start, start + dim)
        start += dim
    return slices


def _is_joint_position_term(term) -> bool:
    return term.__class__.__name__ == "JointPositionAction"


def _normalize_quat(quat: torch.Tensor) -> torch.Tensor:
    return quat / torch.clamp(torch.linalg.vector_norm(quat, dim=-1, keepdim=True), min=1.0e-8)


def _quat_xyzw_to_wxyz(values, *, device, dtype=torch.float32) -> torch.Tensor:
    x, y, z, w = [float(v) for v in values[:4]]
    return torch.tensor([w, x, y, z], device=device, dtype=dtype)


def _quat_wxyz_to_xyzw(quat: torch.Tensor) -> torch.Tensor:
    return torch.stack((quat[..., 1], quat[..., 2], quat[..., 3], quat[..., 0]), dim=-1)


def _quat_xyzw_mul(a: torch.Tensor, b: torch.Tensor) -> torch.Tensor:
    ax, ay, az, aw = a.unbind(-1)
    bx, by, bz, bw = b.unbind(-1)
    return torch.stack(
        (
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz,
        ),
        dim=-1,
    )


def _quat_xyzw_inv(q: torch.Tensor) -> torch.Tensor:
    return torch.stack((-q[..., 0], -q[..., 1], -q[..., 2], q[..., 3]), dim=-1)


def _quat_xyzw_to_wxyz_tensor(q: torch.Tensor) -> torch.Tensor:
    return torch.stack((q[..., 3], q[..., 0], q[..., 1], q[..., 2]), dim=-1)


def _quat_xyzw_to_rotvec(q: torch.Tensor) -> torch.Tensor:
    q = _normalize_quat(q)
    xyz = q[..., :3]
    w = q[..., 3].clamp(-1.0, 1.0)
    sin_half = torch.linalg.vector_norm(xyz, dim=-1, keepdim=True)
    angle = 2.0 * torch.atan2(sin_half, w.unsqueeze(-1))
    angle = torch.where(angle > math.pi, angle - 2.0 * math.pi, angle)
    axis = xyz / torch.clamp(sin_half, min=1.0e-8)
    return axis * angle


def _quat_wxyz_inv(q: torch.Tensor) -> torch.Tensor:
    return torch.stack((q[..., 0], -q[..., 1], -q[..., 2], -q[..., 3]), dim=-1)


def _quat_wxyz_to_rotvec(q: torch.Tensor) -> torch.Tensor:
    return _quat_xyzw_to_rotvec(_quat_wxyz_to_xyzw_tensor(q))


def _quat_wxyz_to_xyzw_tensor(q: torch.Tensor) -> torch.Tensor:
    return torch.stack((q[..., 1], q[..., 2], q[..., 3], q[..., 0]), dim=-1)


def _axis_angle_quat(axis_idx: int, angle: float, *, device, dtype=torch.float32) -> torch.Tensor:
    quat = torch.zeros(4, device=device, dtype=dtype)
    quat[0] = math.cos(angle / 2.0)
    quat[1 + axis_idx] = math.sin(angle / 2.0)
    return quat


def _quat_slerp(q0: torch.Tensor, q1: torch.Tensor, fraction: float) -> torch.Tensor:
    q0 = _normalize_quat(q0)
    q1 = _normalize_quat(q1)
    dot = torch.sum(q0 * q1, dim=-1, keepdim=True)
    q1 = torch.where(dot < 0.0, -q1, q1)
    dot = torch.abs(dot).clamp(max=0.9995)
    linear = _normalize_quat(q0 + float(fraction) * (q1 - q0))
    theta_0 = torch.acos(dot)
    sin_theta_0 = torch.sin(theta_0)
    theta = theta_0 * float(fraction)
    sin_theta = torch.sin(theta)
    s0 = torch.cos(theta) - dot * sin_theta / torch.clamp(sin_theta_0, min=1.0e-8)
    s1 = sin_theta / torch.clamp(sin_theta_0, min=1.0e-8)
    spherical = _normalize_quat(s0 * q0 + s1 * q1)
    return torch.where(dot > 0.999, linear, spherical)


@dataclass
class QuestAnchor:
    controller_pos: torch.Tensor
    controller_rot_xyzw: torch.Tensor
    ee_pos: torch.Tensor
    ee_quat: torch.Tensor


class Lift2TeleopMapper:
    """Convert keyboard/Quest input into RoboLab Lift2 action tensors."""

    def __init__(
        self,
        env,
        env_cfg,
        input_state: TeleopInputState,
        *,
        move_step: float = KEYBOARD_MOVE_STEP,
        rot_step: float = KEYBOARD_ROT_STEP,
        quest_position_scale: float = 1.0,
        quest_stick_scale: float = 1.0,
        quest_max_position_step: float = QUEST_MAX_POSITION_STEP,
        quest_max_rotation_step: float = QUEST_MAX_ROTATION_STEP,
        quest_position_follow_alpha: float = QUEST_POSITION_FOLLOW_ALPHA,
        quest_rotation_follow_alpha: float = QUEST_ROTATION_FOLLOW_ALPHA,
        lift_presets: tuple[float, float, float] = DEFAULT_LIFT_PRESETS,
    ):
        self.env = env
        self.env_cfg = env_cfg
        self.input_state = input_state
        self.schema = getattr(env_cfg, "robot_action_schema", None)
        if self.schema is None:
            raise ValueError("env_cfg.robot_action_schema is required for Lift2 teleoperation.")
        if self.schema.robot_name != "lift2":
            raise ValueError(f"Lift2 teleop requires robot_name='lift2', got {self.schema.robot_name!r}.")
        if self.schema.mode not in ("relative_ik", "absolute_ik"):
            raise ValueError(f"Lift2 teleop requires relative_ik or absolute_ik, got {self.schema.mode!r}.")

        self.term_slices = action_term_slices(env.action_manager)
        self.robot = env.scene["robot"]
        self.move_step = float(move_step)
        self.rot_step = float(rot_step)
        self.quest_position_scale = float(quest_position_scale)
        self.quest_stick_scale = float(quest_stick_scale)
        self.quest_max_position_step = float(quest_max_position_step)
        self.quest_max_rotation_step = float(quest_max_rotation_step)
        self.quest_position_follow_alpha = float(quest_position_follow_alpha)
        self.quest_rotation_follow_alpha = float(quest_rotation_follow_alpha)
        self.lift_presets = tuple(float(value) for value in lift_presets)
        if len(self.lift_presets) != 3:
            raise ValueError(f"lift_presets must contain exactly three heights, got {self.lift_presets!r}.")
        if any(not LIFT_POSITION_MIN <= value <= LIFT_POSITION_MAX for value in self.lift_presets):
            raise ValueError(
                f"lift_presets must be within [{LIFT_POSITION_MIN}, {LIFT_POSITION_MAX}], "
                f"got {self.lift_presets!r}."
            )
        self.edge = EdgeTracker()
        self.gripper_closed = {"left": False, "right": False}
        self.quest_anchor: dict[str, QuestAnchor | None] = {"left": None, "right": None}
        self._last_recenter_count = -1
        self.absolute_targets: dict[str, tuple[torch.Tensor, torch.Tensor]] = {}
        self._relative_arm_commanded = {"left": False, "right": False}
        self._relative_hold_initialized = {"left": False, "right": False}
        self._lift_target: float | None = None

    def reset_targets(self):
        self.quest_anchor = {"left": None, "right": None}
        self.gripper_closed = {"left": False, "right": False}
        self.absolute_targets = self._capture_current_arm_poses()
        self._relative_arm_commanded = {"left": False, "right": False}
        self._relative_hold_initialized = {"left": False, "right": False}
        self._lift_target = self.current_lift_position()
        for arm in self.schema.arms:
            term_name = self.schema.arm_term(arm)
            if term_name not in self.term_slices:
                continue
            term = self.env.action_manager.get_term(term_name)
            set_override = getattr(term, "set_joint_position_override", None)
            if callable(set_override):
                set_override(None)

    def make_action(self) -> torch.Tensor:
        if not self.absolute_targets:
            self.reset_targets()
        action = self._make_hold_action()
        if self.schema.mode == "relative_ik":
            self._relative_arm_commanded = {"left": False, "right": False}
            self._apply_relative_keyboard(action)
            self._apply_relative_quest(action)
            self._update_relative_arm_holds()
        else:
            self._apply_absolute_keyboard()
            self._apply_absolute_quest(action)
            for arm in self.schema.arms:
                term_name = self.schema.arm_term(arm)
                if term_name in self.term_slices and term_name in self.absolute_targets:
                    pos, quat = self.absolute_targets[term_name]
                    action[:, self.term_slices[term_name]] = torch.cat((pos, quat), dim=-1)
        self._apply_lift_presets(action)
        self._apply_grippers(action)
        return action

    def current_lift_position(self) -> float | None:
        joint_names = list(getattr(self.robot.data, "joint_names", ()))
        joint_pos = getattr(self.robot.data, "joint_pos", None)
        if joint_pos is None or "joint4" not in joint_names:
            return None
        return float(joint_pos[0, joint_names.index("joint4")].item())

    @property
    def lift_target_position(self) -> float | None:
        return self._lift_target

    def step_lift_preset(self, direction: int) -> float | None:
        """Move the lift target down/up by exactly one configured preset.

        Returns the new target, or ``None`` when the lift is already at the
        requested end of the preset range.  The target (rather than the
        lagging measured position) is used while a previous move is active so
        repeated button presses always advance one deterministic step.
        """

        if direction not in (-1, 1):
            raise ValueError(f"Lift preset direction must be -1 or 1, got {direction}.")
        reference = self._lift_target
        if reference is None:
            reference = self.current_lift_position()
        if reference is None:
            return None
        nearest = min(range(len(self.lift_presets)), key=lambda index: abs(self.lift_presets[index] - reference))
        target_index = nearest + direction
        if target_index < 0 or target_index >= len(self.lift_presets):
            return None
        self._lift_target = self.lift_presets[target_index]
        print(f"[Lift2Teleop] Lift preset {target_index + 1}: joint4 target={self._lift_target:.3f} m")
        return self._lift_target

    def _apply_lift_presets(self, action: torch.Tensor) -> None:
        term_name = self.schema.terms.get("lift") if hasattr(self.schema, "terms") else None
        if term_name not in self.term_slices:
            return
        term_slice = self.term_slices[term_name]
        if term_slice.stop - term_slice.start != 1:
            raise ValueError(f"Lift action term {term_name!r} must be one-dimensional.")

        for index, height in enumerate(self.lift_presets, start=1):
            if self.edge.rising(f"lift_preset_{index}", self.input_state.is_pressed(str(index))):
                self._lift_target = height
                print(f"[Lift2Teleop] Lift preset {index}: joint4 target={height:.3f} m")
        if self._lift_target is None:
            self._lift_target = self.current_lift_position()
        if self._lift_target is not None:
            action[:, term_slice] = float(self._lift_target)

    def _make_hold_action(self) -> torch.Tensor:
        action = torch.zeros(self.env.num_envs, self.env.action_manager.total_action_dim, device=self.env.device)
        for term_name in self.env.action_manager.active_terms:
            term = self.env.action_manager.get_term(term_name)
            term_slice = self.term_slices[term_name]
            if _is_joint_position_term(term):
                joint_ids = getattr(term, "_joint_ids", None)
                if joint_ids is not None and term_slice.stop - term_slice.start == len(joint_ids):
                    action[:, term_slice] = self.robot.data.joint_pos[:, joint_ids]
        if self.schema.mode == "absolute_ik":
            for term_name, (pos, quat) in self._capture_current_arm_poses().items():
                action[:, self.term_slices[term_name]] = torch.cat((pos, quat), dim=-1)
        return action

    def _capture_current_arm_poses(self) -> dict[str, tuple[torch.Tensor, torch.Tensor]]:
        poses = {}
        for arm in self.schema.arms:
            term_name = self.schema.arm_term(arm)
            if term_name not in self.term_slices:
                continue
            term = self.env.action_manager.get_term(term_name)
            pos_b, quat_b = term._compute_frame_pose()
            poses[term_name] = (pos_b.detach().clone(), _normalize_quat(quat_b.detach().clone()))
        return poses

    def _speed_scale(self) -> float:
        return 2.0 if self.input_state.is_pressed("shift") else 1.0

    def _apply_relative_keyboard(self, action):
        scale = self._speed_scale()
        move = self.move_step * scale
        rot = self.rot_step * scale
        left = [0.0] * 6
        right = [0.0] * 6
        key = self.input_state.is_pressed

        left[0] += move if key("w") else 0.0
        left[0] -= move if key("s") else 0.0
        left[1] += move if key("a") else 0.0
        left[1] -= move if key("d") else 0.0
        left[2] += move if key("e") else 0.0
        left[2] -= move if key("q") else 0.0
        left[4] += rot if key("z") else 0.0
        left[4] -= rot if key("c") else 0.0

        right[0] += move if key("u") else 0.0
        right[0] -= move if key("j") else 0.0
        right[1] += move if key("h") else 0.0
        right[1] -= move if key("k") else 0.0
        right[2] += move if key("i") else 0.0
        right[2] -= move if key("y") else 0.0
        right[4] += rot if key("b") else 0.0
        right[4] -= rot if key("m") else 0.0

        self._toggle_keyboard_grippers()
        self._write_arm_delta(action, "left", left)
        self._write_arm_delta(action, "right", right)
        self._relative_arm_commanded["left"] |= any(abs(value) > 0.0 for value in left)
        self._relative_arm_commanded["right"] |= any(abs(value) > 0.0 for value in right)

    def _apply_relative_quest(self, action):
        quest = self.input_state.quest_state()
        if quest.recenter_count != self._last_recenter_count:
            self._last_recenter_count = quest.recenter_count
            self.quest_anchor = {"left": None, "right": None}
        left_state = quest.controllers.get("left")
        right_state = quest.controllers.get("right")
        self._apply_quest_base(action, left_state, right_state)
        self._apply_relative_quest_arm(action, "left", left_state, reserve_primary=True, reserve_secondary=True)
        self._apply_relative_quest_arm(action, "right", right_state, reserve_primary=True, reserve_secondary=True)

    def _apply_quest_base(self, action, left_state, right_state):
        if action is None or not getattr(self.schema, "has_base", False):
            return
        term_name = self.schema.terms.get("base") if hasattr(self.schema, "terms") else None
        if term_name not in self.term_slices:
            return

        left_stick = left_state.thumbstick if left_state is not None else (0.0, 0.0)
        right_stick = right_state.thumbstick if right_state is not None else (0.0, 0.0)
        lx = self._deadzone(left_stick[0])
        ly = self._deadzone(left_stick[1])
        rx = self._deadzone(right_stick[0])
        fine = bool(left_state.primary) if left_state is not None else False

        if fine and (abs(lx) > 0.0 or abs(ly) > 0.0):
            if abs(ly) >= abs(lx):
                lx = 0.0
                ly = 1.0 if ly > 0.0 else -1.0
            else:
                ly = 0.0
                lx = 1.0 if lx > 0.0 else -1.0
            linear_speed = QUEST_BASE_FINE_LINEAR_SPEED
        else:
            linear_speed = QUEST_BASE_LINEAR_SPEED

        yaw = 0.0
        if abs(rx) > 0.0:
            yaw = QUEST_BASE_YAW_SPEED if rx < 0.0 else -QUEST_BASE_YAW_SPEED

        # WebXR/gamepad axes: stick up is negative Y. Base action is local x/y/yaw velocity.
        values = torch.tensor(
            [-ly * linear_speed, -lx * linear_speed, yaw],
            device=self.env.device,
            dtype=action.dtype,
        ).unsqueeze(0)
        action[:, self.term_slices[term_name]] = values

    def _apply_relative_quest_arm(self, action, arm: str, state, *, reserve_primary=False, reserve_secondary=False):
        # The desktop client still leaves an empty Quest controller state in
        # TeleopInputState.  Do not let that default squeeze=0 overwrite an
        # X/N keyboard toggle on every simulation frame.
        if state is None or not state.connected:
            self.quest_anchor[arm] = None
            return
        self.gripper_closed[arm] = state.squeeze > 0.5
        if state.trigger >= QUEST_TRIGGER_THRESHOLD and state.tracked and state.pose:
            self._relative_arm_commanded[arm] = True
            self._apply_relative_quest_pose_delta(action, arm, state)
            return

        self.quest_anchor[arm] = None
        self._write_arm_delta(action, arm, [0.0] * 6)

    def _update_relative_arm_holds(self):
        """Latch idle arms at their current joints, matching Quest trigger clutching."""

        for arm in self.schema.arms:
            term_name = self.schema.arm_term(arm)
            if term_name not in self.term_slices:
                continue
            term = self.env.action_manager.get_term(term_name)
            set_override = getattr(term, "set_joint_position_override", None)
            joint_ids = getattr(term, "_joint_ids", None)
            if not callable(set_override) or joint_ids is None:
                continue
            if self._relative_arm_commanded.get(arm, False):
                set_override(None)
                self._relative_hold_initialized[arm] = False
            elif not self._relative_hold_initialized.get(arm, False):
                joint_pos = self.robot.data.joint_pos[:, joint_ids].detach().clone()
                set_override(joint_pos)
                self._relative_hold_initialized[arm] = True

    def _apply_relative_quest_pose_delta(self, action, arm: str, state):
        pose = state.pose or {}
        position = pose.get("position")
        orientation = pose.get("orientation")
        if not isinstance(position, (list, tuple)) or len(position) < 3:
            return
        if not isinstance(orientation, (list, tuple)) or len(orientation) < 4:
            return

        term_name = self.schema.arm_term(arm)
        if term_name not in self.term_slices:
            return

        controller_pos = torch.tensor(position[:3], device=self.env.device, dtype=torch.float32)
        controller_rot_xyzw = torch.tensor(orientation[:4], device=self.env.device, dtype=torch.float32)
        anchor = self.quest_anchor.get(arm)
        current = self._capture_current_arm_poses().get(term_name)
        if current is None:
            return
        current_pos, current_quat = current
        if anchor is None:
            self.quest_anchor[arm] = QuestAnchor(
                controller_pos,
                controller_rot_xyzw,
                current_pos[0].clone(),
                current_quat[0].clone(),
            )
            return

        controller_delta = controller_pos - anchor.controller_pos
        mapped_delta = torch.stack((-controller_delta[2], -controller_delta[0], controller_delta[1]))
        target_pos = anchor.ee_pos + mapped_delta * self.quest_position_scale
        pos_delta = self._limit_vec(target_pos - current_pos[0], self.quest_max_position_step) * self.quest_position_follow_alpha

        delta_xyzw = _quat_xyzw_mul(controller_rot_xyzw, _quat_xyzw_inv(anchor.controller_rot_xyzw))
        mapped_delta_xyzw = torch.stack((-delta_xyzw[2], -delta_xyzw[0], delta_xyzw[1], delta_xyzw[3]))
        mapped_delta_wxyz = _quat_xyzw_to_wxyz_tensor(_normalize_quat(mapped_delta_xyzw))
        target_quat = math_utils.quat_mul(mapped_delta_wxyz.unsqueeze(0), anchor.ee_quat.unsqueeze(0))[0]
        delta_wxyz = math_utils.quat_mul(target_quat.unsqueeze(0), _quat_wxyz_inv(current_quat[0]).unsqueeze(0))[0]
        rot_delta = self._limit_vec(_quat_wxyz_to_rotvec(delta_wxyz), self.quest_max_rotation_step) * self.quest_rotation_follow_alpha

        delta = torch.cat((pos_delta, rot_delta), dim=0).tolist()
        self._write_arm_delta(action, arm, [float(v) for v in delta])

    def _apply_absolute_keyboard(self):
        scale = self._speed_scale()
        move = self.move_step * scale
        rot = self.rot_step * scale
        self._toggle_keyboard_grippers()
        self._nudge_absolute("left", (self.input_state.is_pressed("w") - self.input_state.is_pressed("s")) * move, 0)
        self._nudge_absolute("left", (self.input_state.is_pressed("a") - self.input_state.is_pressed("d")) * move, 1)
        self._nudge_absolute("left", (self.input_state.is_pressed("e") - self.input_state.is_pressed("q")) * move, 2)
        self._rotate_absolute("left", 1, (self.input_state.is_pressed("z") - self.input_state.is_pressed("c")) * rot)
        self._nudge_absolute("right", (self.input_state.is_pressed("u") - self.input_state.is_pressed("j")) * move, 0)
        self._nudge_absolute("right", (self.input_state.is_pressed("h") - self.input_state.is_pressed("k")) * move, 1)
        self._nudge_absolute("right", (self.input_state.is_pressed("i") - self.input_state.is_pressed("y")) * move, 2)
        self._rotate_absolute("right", 1, (self.input_state.is_pressed("b") - self.input_state.is_pressed("m")) * rot)

    def _apply_absolute_quest(self, action):
        quest = self.input_state.quest_state()
        if quest.recenter_count != self._last_recenter_count:
            self._last_recenter_count = quest.recenter_count
            self.quest_anchor = {"left": None, "right": None}
        left_state = quest.controllers.get("left")
        right_state = quest.controllers.get("right")
        self._apply_quest_base(action, left_state, right_state)
        self._apply_absolute_quest_arm("left", left_state, reserve_primary=True, reserve_secondary=True)
        self._apply_absolute_quest_arm("right", right_state, reserve_primary=True, reserve_secondary=True)

    def _apply_absolute_quest_arm(self, arm: str, state, *, reserve_primary=False, reserve_secondary=False):
        # Only a real, connected controller may take ownership of the gripper.
        # Otherwise its default squeeze=0 would immediately undo X/N.
        if state is None or not state.connected:
            self.quest_anchor[arm] = None
            return
        self.gripper_closed[arm] = state.squeeze > 0.5
        term_name = self.schema.arm_term(arm)
        if term_name not in self.absolute_targets:
            return
        if state.trigger >= QUEST_TRIGGER_THRESHOLD and state.tracked and state.pose:
            self._apply_quest_pose_follow(arm, state)
            return
        self.quest_anchor[arm] = None
        return

    def _apply_quest_pose_follow(self, arm: str, state):
        pose = state.pose or {}
        position = pose.get("position")
        orientation = pose.get("orientation")
        if not isinstance(position, (list, tuple)) or len(position) < 3:
            return
        if not isinstance(orientation, (list, tuple)) or len(orientation) < 4:
            return
        term_name = self.schema.arm_term(arm)
        ee_pos, ee_quat = self.absolute_targets[term_name]
        controller_pos = torch.tensor(position[:3], device=self.env.device, dtype=torch.float32)
        controller_rot_xyzw = torch.tensor(orientation[:4], device=self.env.device, dtype=torch.float32)
        anchor = self.quest_anchor.get(arm)
        if anchor is None:
            self.quest_anchor[arm] = QuestAnchor(controller_pos, controller_rot_xyzw, ee_pos[0].clone(), ee_quat[0].clone())
            return

        controller_delta = controller_pos - anchor.controller_pos
        mapped_delta = torch.stack((-controller_delta[2], -controller_delta[0], controller_delta[1]))
        target_pos = anchor.ee_pos + mapped_delta * self.quest_position_scale
        delta_xyzw = _quat_xyzw_mul(controller_rot_xyzw, _quat_xyzw_inv(anchor.controller_rot_xyzw))
        mapped_delta_xyzw = torch.stack((-delta_xyzw[2], -delta_xyzw[0], delta_xyzw[1], delta_xyzw[3]))
        mapped_delta_wxyz = _quat_xyzw_to_wxyz_tensor(_normalize_quat(mapped_delta_xyzw))
        target_quat = math_utils.quat_mul(mapped_delta_wxyz.unsqueeze(0), anchor.ee_quat.unsqueeze(0))[0]
        current_pos = ee_pos[0]
        current_quat = ee_quat[0]
        target_pos = current_pos + self._limit_vec(target_pos - current_pos, self.quest_max_position_step) * self.quest_position_follow_alpha
        target_quat = _quat_slerp(current_quat.unsqueeze(0), target_quat.unsqueeze(0), self.quest_rotation_follow_alpha)[0]
        self.absolute_targets[term_name] = (
            target_pos.unsqueeze(0).repeat(self.env.num_envs, 1),
            _normalize_quat(target_quat.unsqueeze(0).repeat(self.env.num_envs, 1)),
        )

    def _write_arm_delta(self, action, arm: str, values: list[float]):
        if arm not in self.schema.arms:
            return
        term_name = self.schema.arm_term(arm)
        if term_name not in self.term_slices:
            return
        term_slice = self.term_slices[term_name]
        width = min(term_slice.stop - term_slice.start, len(values))
        action[:, term_slice.start : term_slice.start + width] += torch.tensor(
            values[:width], device=self.env.device, dtype=action.dtype
        ).unsqueeze(0)

    def _nudge_absolute(self, arm: str, value: float, axis_idx: int):
        if abs(value) <= 0.0:
            return
        term_name = self.schema.arm_term(arm)
        if term_name not in self.absolute_targets:
            return
        pos, quat = self.absolute_targets[term_name]
        pos = pos.clone()
        pos[:, axis_idx] += float(value)
        self.absolute_targets[term_name] = (pos, quat)

    def _rotate_absolute(self, arm: str, axis_idx: int, angle: float):
        if abs(angle) <= 0.0:
            return
        term_name = self.schema.arm_term(arm)
        if term_name not in self.absolute_targets:
            return
        pos, quat = self.absolute_targets[term_name]
        delta = _axis_angle_quat(axis_idx, float(angle), device=self.env.device, dtype=quat.dtype)
        delta = delta.unsqueeze(0).repeat(self.env.num_envs, 1)
        self.absolute_targets[term_name] = (pos, _normalize_quat(math_utils.quat_mul(delta, quat)))

    def _toggle_keyboard_grippers(self):
        if self.edge.rising("left_gripper_key", self.input_state.is_pressed("x")):
            self.gripper_closed["left"] = not self.gripper_closed["left"]
            state = "closed" if self.gripper_closed["left"] else "open"
            print(f"[Lift2Teleop] Left gripper: {state}")
        if self.edge.rising("right_gripper_key", self.input_state.is_pressed("n")):
            self.gripper_closed["right"] = not self.gripper_closed["right"]
            state = "closed" if self.gripper_closed["right"] else "open"
            print(f"[Lift2Teleop] Right gripper: {state}")

    def _apply_grippers(self, action):
        for arm in ("left", "right"):
            if arm not in self.schema.arms:
                continue
            term_name = self.schema.gripper_term(arm)
            if term_name in self.term_slices:
                action[:, self.term_slices[term_name]] = 1.0 if self.gripper_closed[arm] else 0.0

    def _handle_quest_commands(self, left_state, right_state):
        # Quest A/B/Y button commands are handled at websocket receive time so
        # monitor status updates immediately instead of waiting for action mapping.
        return

    @staticmethod
    def _deadzone(value: float) -> float:
        value = float(value)
        return 0.0 if abs(value) < QUEST_DEADZONE else value

    @staticmethod
    def _limit_vec(delta: torch.Tensor, max_norm: float) -> torch.Tensor:
        norm = torch.linalg.vector_norm(delta)
        if float(norm.item()) <= max_norm or float(norm.item()) < 1.0e-8:
            return delta
        return delta * (max_norm / norm)

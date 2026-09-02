# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class WaypointFollowerConfig:
    linear_speed: float = 0.25
    angular_speed: float = 0.5
    max_linear_acceleration: float = 2.0
    max_angular_acceleration: float = 3.0
    step_dt: float = 1.0 / 15.0
    waypoint_tolerance: float = 0.12
    final_xy_tolerance: float = 0.08
    final_yaw_tolerance: float = math.radians(8.0)
    linear_gain: float = 1.5
    angular_gain: float = 2.0
    orient_to_path: bool = True


@dataclass
class WaypointFollowerState:
    waypoint_index: int = 0
    hold_count: int = 0
    done: bool = False
    velocity_w: tuple[float, float] = (0.0, 0.0)
    angular_velocity: float = 0.0


@dataclass(frozen=True)
class WaypointCommand:
    xyyaw: tuple[float, float, float]
    waypoint_index: int
    distance_to_goal: float
    yaw_error: float | None
    done: bool


def compute_waypoint_command(
    current_xy: tuple[float, float],
    current_yaw: float,
    waypoints_xy: list[tuple[float, float]],
    goal_yaw: float | None,
    state: WaypointFollowerState,
    config: WaypointFollowerConfig,
    *,
    arrive_hold_steps: int = 5,
) -> WaypointCommand:
    if state.done:
        return WaypointCommand((0.0, 0.0, 0.0), state.waypoint_index, 0.0, 0.0, True)
    if not waypoints_xy:
        state.done = True
        state.velocity_w = (0.0, 0.0)
        state.angular_velocity = 0.0
        return WaypointCommand((0.0, 0.0, 0.0), state.waypoint_index, 0.0, None, True)

    current_xy = (float(current_xy[0]), float(current_xy[1]))
    current_yaw = float(current_yaw)
    while state.waypoint_index < len(waypoints_xy) - 1:
        waypoint = waypoints_xy[state.waypoint_index]
        if _distance(current_xy, waypoint) > config.waypoint_tolerance:
            break
        state.waypoint_index += 1

    goal_xy = waypoints_xy[-1]
    distance_to_goal = _distance(current_xy, goal_xy)
    if distance_to_goal <= config.final_xy_tolerance:
        yaw_error = _angle_error(goal_yaw, current_yaw) if goal_yaw is not None else 0.0
        if goal_yaw is None or abs(yaw_error) <= config.final_yaw_tolerance:
            state.hold_count += 1
            command = _limit_command(state, config, (0.0, 0.0), 0.0, current_yaw)
            if state.hold_count >= arrive_hold_steps and _is_stopped(state):
                state.done = True
                return WaypointCommand((0.0, 0.0, 0.0), state.waypoint_index, distance_to_goal, yaw_error, True)
            return WaypointCommand(command, state.waypoint_index, distance_to_goal, yaw_error, False)
        else:
            state.hold_count = 0
        command = _limit_command(
            state,
            config,
            (0.0, 0.0),
            _clamp(config.angular_gain * yaw_error, -config.angular_speed, config.angular_speed),
            current_yaw,
        )
        return WaypointCommand(
            command,
            state.waypoint_index,
            distance_to_goal,
            yaw_error,
            False,
        )

    state.hold_count = 0
    waypoint = waypoints_xy[min(state.waypoint_index, len(waypoints_xy) - 1)]
    dx_w = float(waypoint[0]) - current_xy[0]
    dy_w = float(waypoint[1]) - current_xy[1]
    distance_to_waypoint = math.hypot(dx_w, dy_w)
    if distance_to_waypoint < 1e-6:
        velocity_w = (0.0, 0.0)
    else:
        speed = min(config.linear_speed, config.linear_gain * distance_to_waypoint)
        velocity_w = (dx_w / distance_to_waypoint * speed, dy_w / distance_to_waypoint * speed)

    yaw_error = None
    wz = 0.0
    if config.orient_to_path and distance_to_waypoint > config.final_xy_tolerance:
        desired_yaw = math.atan2(dy_w, dx_w)
        yaw_error = _angle_error(desired_yaw, current_yaw)
        wz = _clamp(config.angular_gain * yaw_error, -config.angular_speed, config.angular_speed)

    command = _limit_command(state, config, velocity_w, wz, current_yaw)
    return WaypointCommand(
        command,
        state.waypoint_index,
        distance_to_goal,
        yaw_error,
        False,
    )


def compute_pose_waypoint_command(
    current_xy: tuple[float, float],
    current_yaw: float,
    waypoints_xyyaw: list[tuple[float, float, float]],
    state: WaypointFollowerState,
    config: WaypointFollowerConfig,
    *,
    arrive_hold_steps: int = 5,
) -> WaypointCommand:
    """Follow a prevalidated planar-pose route without changing its geometry."""

    if state.done:
        return WaypointCommand(
            (0.0, 0.0, 0.0), state.waypoint_index, 0.0, 0.0, True
        )
    if not waypoints_xyyaw:
        state.done = True
        state.velocity_w = (0.0, 0.0)
        state.angular_velocity = 0.0
        return WaypointCommand(
            (0.0, 0.0, 0.0), state.waypoint_index, 0.0, None, True
        )

    current_xy = (float(current_xy[0]), float(current_xy[1]))
    current_yaw = float(current_yaw)
    while state.waypoint_index < len(waypoints_xyyaw) - 1:
        waypoint = waypoints_xyyaw[state.waypoint_index]
        if (
            _distance(current_xy, waypoint[:2]) > config.waypoint_tolerance
            or abs(_angle_error(waypoint[2], current_yaw))
            > config.final_yaw_tolerance
        ):
            break
        state.waypoint_index += 1

    waypoint = waypoints_xyyaw[
        min(state.waypoint_index, len(waypoints_xyyaw) - 1)
    ]
    goal = waypoints_xyyaw[-1]
    distance_to_waypoint = _distance(current_xy, waypoint[:2])
    distance_to_goal = _distance(current_xy, goal[:2])
    yaw_error = _angle_error(waypoint[2], current_yaw)
    at_final = state.waypoint_index == len(waypoints_xyyaw) - 1
    position_tolerance = (
        config.final_xy_tolerance if at_final else config.waypoint_tolerance
    )

    if distance_to_waypoint <= position_tolerance:
        if abs(yaw_error) <= config.final_yaw_tolerance:
            if at_final:
                state.hold_count += 1
                command = _limit_command(
                    state, config, (0.0, 0.0), 0.0, current_yaw
                )
                if state.hold_count >= arrive_hold_steps and _is_stopped(state):
                    state.done = True
                    return WaypointCommand(
                        (0.0, 0.0, 0.0),
                        state.waypoint_index,
                        distance_to_goal,
                        yaw_error,
                        True,
                    )
                return WaypointCommand(
                    command,
                    state.waypoint_index,
                    distance_to_goal,
                    yaw_error,
                    False,
                )
            state.waypoint_index += 1
            return compute_pose_waypoint_command(
                current_xy,
                current_yaw,
                waypoints_xyyaw,
                state,
                config,
                arrive_hold_steps=arrive_hold_steps,
            )
        state.hold_count = 0
        command = _limit_command(
            state,
            config,
            (0.0, 0.0),
            _clamp(
                config.angular_gain * yaw_error,
                -config.angular_speed,
                config.angular_speed,
            ),
            current_yaw,
        )
        return WaypointCommand(
            command,
            state.waypoint_index,
            distance_to_goal,
            yaw_error,
            False,
        )

    state.hold_count = 0
    # The SE(2) planner validates rotations and translations as separate
    # transitions.  Complete the planned rotation before translating so the
    # executed motion stays within the precomputed footprint sweep.
    if abs(yaw_error) > config.final_yaw_tolerance:
        command = _limit_command(
            state,
            config,
            (0.0, 0.0),
            _clamp(
                config.angular_gain * yaw_error,
                -config.angular_speed,
                config.angular_speed,
            ),
            current_yaw,
        )
        return WaypointCommand(
            command,
            state.waypoint_index,
            distance_to_goal,
            yaw_error,
            False,
        )

    dx_w = float(waypoint[0]) - current_xy[0]
    dy_w = float(waypoint[1]) - current_xy[1]
    speed = min(config.linear_speed, config.linear_gain * distance_to_waypoint)
    velocity_w = (
        dx_w / distance_to_waypoint * speed,
        dy_w / distance_to_waypoint * speed,
    )
    command = _limit_command(
        state,
        config,
        velocity_w,
        _clamp(
            config.angular_gain * yaw_error,
            -config.angular_speed,
            config.angular_speed,
        ),
        current_yaw,
    )
    return WaypointCommand(
        command,
        state.waypoint_index,
        distance_to_goal,
        yaw_error,
        False,
    )


def estimate_navigation_steps(
    *,
    path_length: float,
    linear_speed: float,
    step_dt: float,
    safety_factor: float = 2.5,
    min_steps: int = 60,
) -> int:
    if linear_speed <= 0.0 or step_dt <= 0.0:
        return int(min_steps)
    estimated = int(math.ceil(float(path_length) / (float(linear_speed) * float(step_dt)) * float(safety_factor)))
    return max(int(min_steps), estimated)


def _distance(lhs: tuple[float, float], rhs: tuple[float, float]) -> float:
    return math.hypot(float(lhs[0]) - float(rhs[0]), float(lhs[1]) - float(rhs[1]))


def _angle_error(target: float, current: float) -> float:
    return math.atan2(math.sin(float(target) - float(current)), math.cos(float(target) - float(current)))


def _clamp(value: float, lower: float, upper: float) -> float:
    return min(max(float(value), float(lower)), float(upper))


def _limit_command(
    state: WaypointFollowerState,
    config: WaypointFollowerConfig,
    velocity_w: tuple[float, float],
    angular_velocity: float,
    current_yaw: float,
) -> tuple[float, float, float]:
    max_linear_delta = max(0.0, config.max_linear_acceleration * config.step_dt)
    delta_x = float(velocity_w[0]) - state.velocity_w[0]
    delta_y = float(velocity_w[1]) - state.velocity_w[1]
    delta_norm = math.hypot(delta_x, delta_y)
    if delta_norm > max_linear_delta and delta_norm > 0.0:
        scale = max_linear_delta / delta_norm
        delta_x *= scale
        delta_y *= scale
    state.velocity_w = (state.velocity_w[0] + delta_x, state.velocity_w[1] + delta_y)

    max_angular_delta = max(0.0, config.max_angular_acceleration * config.step_dt)
    angular_delta = _clamp(
        float(angular_velocity) - state.angular_velocity,
        -max_angular_delta,
        max_angular_delta,
    )
    state.angular_velocity += angular_delta

    cos_yaw = math.cos(current_yaw)
    sin_yaw = math.sin(current_yaw)
    vx_b = cos_yaw * state.velocity_w[0] + sin_yaw * state.velocity_w[1]
    vy_b = -sin_yaw * state.velocity_w[0] + cos_yaw * state.velocity_w[1]
    return (float(vx_b), float(vy_b), float(state.angular_velocity))


def _is_stopped(state: WaypointFollowerState) -> bool:
    return math.hypot(*state.velocity_w) < 1e-9 and abs(state.angular_velocity) < 1e-9

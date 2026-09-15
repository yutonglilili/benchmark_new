"""Atomic joint4 motion/hold diagnostic through the public tool API."""

before = get_current_joint_positions()
lower_target = max(float(before[3]) - 0.10, 0.01)
lower_reached = move_lift(lower_target, max_steps=480)
after_lower = get_current_joint_positions()
target = min(float(after_lower[3]) + 0.10, 0.45)
reached = move_lift(target, max_steps=480)
after = get_current_joint_positions()
RESULT = {
    "success": bool(
        lower_reached
        and abs(float(after_lower[3]) - lower_target) <= 0.01
        and reached
        and abs(float(after[3]) - target) <= 0.01
    ),
    "before_joint4_m": float(before[3]),
    "lower_target_joint4_m": lower_target,
    "after_lower_joint4_m": float(after_lower[3]),
    "lower_move_lift_return": bool(lower_reached),
    "target_joint4_m": target,
    "after_joint4_m": float(after[3]),
    "move_lift_return": bool(reached),
}

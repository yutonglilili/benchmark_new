"""Public signal that an observation lacks required tool inputs."""


class InputUnavailable(ValueError):
    pass


FROZEN_READS = frozenset({
    "get_env_observation", "get_object_pose", "get_sam3_mask", "get_current_joint_positions",
    "get_current_eef_pose", "get_robot_relative_eef_pose", "get_robot_position",
    "get_room_context", "check_object_in_hand",
})

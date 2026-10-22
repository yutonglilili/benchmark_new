"""Explicit capture policy; tool inputs/results are recorded without recapture."""
from dataclasses import dataclass

@dataclass(frozen=True)
class EvidenceProfile:
    cameras: tuple[tuple[str, str], ...] = ()
    before: bool = False
    after: bool = False
    phases: tuple[str, ...] = ()

NONE = EvidenceProfile()
HEAD_RGB = (("head_camera", "rgb"),)
HEAD_RGBD = (("head_camera", "rgbd"),)
MOTION_RGB = HEAD_RGB + (("left_wrist_camera", "rgb"), ("right_wrist_camera", "rgb"))
MANIPULATION = HEAD_RGBD + (("left_wrist_camera", "rgb"), ("right_wrist_camera", "rgb"))
# Tools taking images or returning observations retain those exact arrays; they
# do not acquire another camera frame solely for logging.
PROFILES = {name: NONE for name in (
    "get_env_observation", "segment_sam3_text_prompt", "segment_sam3_point_prompt",
    "point_prompt_molmo", "get_current_joint_positions", "get_current_eef_pose",
    "get_robot_relative_eef_pose", "solve_ik", "get_navigation_pose",
    "get_robot_position", "get_room_context", "get_room_navigation_route",
    "measure_surface_clearance", "write_video", "save_current_observation",
)}
PROFILES.update({
    "get_sam3_mask": EvidenceProfile(HEAD_RGB, before=True),
    "get_object_pose": EvidenceProfile(HEAD_RGBD, before=True),
    "sample_grasp_pose": EvidenceProfile(HEAD_RGBD, before=True),
    "check_object_in_hand": EvidenceProfile(MANIPULATION, before=True),
    "navigate_relative": EvidenceProfile(HEAD_RGB, before=True, after=True),
    "navigate_to_pose": EvidenceProfile(HEAD_RGB, before=True, after=True),
    "find_object_base_rotate": EvidenceProfile(HEAD_RGB, before=True, after=True),
    "move_lift": EvidenceProfile(HEAD_RGB, before=True, after=True),
})
for name in ("move_to_joint_positions", "goto_home_joint_position", "move_hand",
             "lift_arm", "open_gripper", "close_gripper"):
    PROFILES[name] = EvidenceProfile(MOTION_RGB, before=True, after=True)
PROFILES["grasp_object"] = EvidenceProfile(
    MANIPULATION, before=True, after=True,
    phases=("grasp_phase", "postgrasp_carriage_lift_result"),
)

def profile_for(public_name: str) -> EvidenceProfile:
    return PROFILES.get(public_name, NONE)

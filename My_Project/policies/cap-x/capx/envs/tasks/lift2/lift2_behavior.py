"""Generic native CaP-X code environment for ARX Lift2 tasks."""

from capx.envs.tasks.base import CodeExecutionEnvBase


PROMPT = """
You are controlling an ARX Lift2 mobile dual-arm robot with the APIs described below.
arm=0 selects the left 6DoF arm and left gripper; arm=1 selects the right 6DoF arm and right gripper.
The physical TCPs are left_gripper_center and right_gripper_center. get_current_eef_pose, get_robot_relative_eef_pose, get_robot_position, move_hand, sample_grasp_pose, and grasp_object use Isaac world XYZ and XYZW quaternions. solve_ik alone accepts WXYZ.
Grasp and placement poses use the same physical Lift2 TCP convention; preserve the grasp/current TCP quaternion when transporting and placing an object unless the task intentionally requires reorientation.
The mobile base is controlled with absolute world (x, y, yaw) poses. joint4 is fixed by the task, is not agent-controllable, and is not an IK variable.
Goal: ${oc.env:CAPX_TASK_INSTRUCTION}
You may write Python comments for reasoning, but output only executable Python code and do not use code fences.
After execution you will receive a new observation and may write another code block if the task is incomplete.
The API functions below are already imported. Import numpy or any other library explicitly before using it.
""".strip()


class Lift2BehaviorCodeEnv(CodeExecutionEnvBase):
    """High-level CaP-X environment for RoboLab/IsaacSim Lift2 tasks."""

    prompt = PROMPT
    oracle_code = None


__all__ = ["Lift2BehaviorCodeEnv"]

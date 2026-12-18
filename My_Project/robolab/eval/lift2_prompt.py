"""Public robot conventions shared by native Lift2 prompt entry points."""
from robolab.agent_tools.contracts import coordinate_guidance

PUBLIC_ROBOT_CONTEXT = """You control an ARX Lift2 mobile dual-arm robot.
arm=0 is the left arm/gripper; arm=1 is the right arm/gripper.
""" + coordinate_guidance() + """
Convert quaternion order explicitly at documented boundaries; SciPy defaults to XYZW.
Motion targets and perceived geometry are relative to the current robot base (+X forward, +Y left, +Z up).
After moving the base, refresh observations or transform old targets. get_robot_position returns world pose.
Only check_navigation_reachability takes a world navigation goal. Use metres and radians.
The complete joint state has 20 entries; joint4 at index 3 is the shared lift in
metres. solve_ik includes the lift by default; move_hand may use it. move_lift
controls it when that function is selected. This description adds no callable APIs.
EEF is the wrist flange. TCP is the gripper center 0.145 m along flange +X.
For grasp/placement, hand movement and IK use TCP. The EEF query defaults to the flange.
Request reference='tcp' for hand control. Motion commands return bool. Verify motion and retention
using public returns/observations rather than assuming a commanded move succeeded.
Use selected public APIs and public observations only, without simulator handles,
private asset/task state or seed-specific answers. Import numerical libraries
explicitly and check the documented failure returns, units and frames.
""".strip()

CAPX_CODE_PROMPT = PUBLIC_ROBOT_CONTEXT + """
Goal: ${oc.env:CAPX_TASK_INSTRUCTION}
For the initial response write executable Python only, without code fences.
For a later feedback turn follow that turn's REGENERATE/FINISH response format.
Comments may contain reasoning.
After execution you receive another observation and may write another code block.
Functions listed below are injected globals. Variables persist across code turns
in this scene, and reset at the next trial. Code runs without __file__.
"""

ASPIRE_CODE_PROMPT = PUBLIC_ROBOT_CONTEXT + """
Complete the task with the functions documented below, already imported as globals.
Import NumPy, SciPy, OpenCV or other installed libraries explicitly when needed.
Inspect documented failure returns and use bounded retries or alternative exposed
tools. Return executable Python only, without Markdown code fences.
"""

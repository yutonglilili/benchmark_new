"""Fresh-scene Task02 docking-map consistency diagnostic."""

OBJECT_NAME = "apple"
SUPPORT_NAME = "table"


get_env_observation()
object_pose = get_object_pose(OBJECT_NAME)
support_pose = get_object_pose(SUPPORT_NAME)
if (
    object_pose is None
    or support_pose is None
    or object_pose[3] is None
    or support_pose[3] is None
):
    RESULT = {"success": False, "stage": "perception"}
else:
    goal = get_navigation_pose(support_pose[3], object_pose[3])
    navigation = navigate_to_pose(goal)
    RESULT = {
        "success": bool(navigation.get("success", False)),
        "stage": "navigation",
        "goal": goal,
        "navigation": navigation,
    }

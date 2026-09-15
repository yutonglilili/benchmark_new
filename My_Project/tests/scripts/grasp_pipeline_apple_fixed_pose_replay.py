"""Task02 seed-1 contact-control A/B replay with a fixed reachable TCP pose."""

OBJECT_NAME = "apple"
SUPPORT_NAME = "table"
PREGRASP = (
    [-0.4198765308987158, -0.36797784386859067, 0.4909962616644189],
    [0.27384951400540763, 0.6519251825777265, -0.27384951400540763, 0.6519251825777265],
)
# Test-only depth offset for centering the pads on this apple's collision hull.
GRASP_Z_OFFSET_M = -0.012
GRASP = (
    [-0.4198765308987158, -0.36797784386859067, 0.4109962616644189 + GRASP_Z_OFFSET_M],
    [0.27384951400540763, 0.6519251825777265, -0.27384951400540763, 0.6519251825777265],
)


get_env_observation()
object_pose = get_object_pose(OBJECT_NAME)
support_pose = get_object_pose(SUPPORT_NAME)
if object_pose is None or support_pose is None or object_pose[3] is None or support_pose[3] is None:
    RESULT = {"success": False, "stage": "perception"}
else:
    navigation = navigate_to_pose(get_navigation_pose(support_pose[3], object_pose[3]))
    if not navigation.get("success", False):
        RESULT = {"success": False, "stage": "navigation", "navigation": navigation}
    else:
        grasp = grasp_object(PREGRASP, GRASP, OBJECT_NAME, arm=0)
        RESULT = {
            "success": bool(grasp.get("success", False)),
            "stage": "grasp",
            "navigation": navigation,
            "grasp": grasp,
        }

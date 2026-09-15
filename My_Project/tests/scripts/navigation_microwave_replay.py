"""Public-tool navigation smoke test for Task 41's standalone microwave."""


TARGET_NAME = "microwave"


try:
    get_env_observation()
    found = bool(find_object_base_rotate(TARGET_NAME))
    target = get_object_pose(TARGET_NAME, return_bbox_extent=True)
    if target is None or target[0] is None or target[3] is None:
        RESULT = {"success": False, "stage": "perception", "search_found": found}
    else:
        # A standalone object has no separate supporting surface.  Supplying
        # its segmented cloud in both roles exercises the current generic
        # behavior and reveals whether a dedicated target-docking primitive is
        # required.
        goal = get_navigation_pose(target[3], target[3])
        navigation = navigate_to_pose(goal)
        RESULT = {
            "success": bool(navigation.get("success", False)),
            "stage": "navigation",
            "search_found": found,
            "goal": goal,
            "navigation": navigation,
        }
finally:
    write_video("task41_microwave_navigation")

"""CaP-X transport support bound for the Lift2 benchmark tool pool."""

from robolab.agent_tools import AgentToolProfile


CAPX_LIFT2_PROFILE = AgentToolProfile(
    profile_id="capx-lift2-python-v1",
    supported_tool_ids=frozenset(
        {
            "lift2.get_env_observation@1",
            "lift2.segment_sam3_text_prompt@1",
            "lift2.segment_sam3_point_prompt@1",
            "lift2.point_prompt_molmo@1",
            "lift2.navigate_to_pose@1",
            "lift2.get_navigation_pose@1",
            "lift2.get_room_context@1",
            "lift2.get_room_navigation_route@1",
            "lift2.measure_surface_clearance@1",
            "lift2.navigate_relative@1",
            "lift2.get_sam3_mask@1",
            "lift2.get_object_pose@1",
            "lift2.sample_grasp_pose@1",
            "lift2.grasp_object@1",
            "lift2.get_current_joint_positions@1",
            "lift2.get_current_eef_pose@1",
            "lift2.get_robot_relative_eef_pose@1",
            "lift2.solve_ik@1",
            "lift2.move_to_joint_positions@1",
            "lift2.goto_home_joint_position@1",
            "lift2.move_hand@1",
            "lift2.lift_arm@1",
            "lift2.open_gripper@1",
            "lift2.close_gripper@1",
            "lift2.check_object_in_hand@1",
            "lift2.get_robot_position@1",
            "lift2.find_object_base_rotate@1",
            "lift2.save_current_observation@1",
            "lift2.write_video@1",
            "lift2.move_lift@1",
        }
    ),
    transport="python_callable",
    preserve_public_contract=True,
)

__all__ = ["CAPX_LIFT2_PROFILE"]

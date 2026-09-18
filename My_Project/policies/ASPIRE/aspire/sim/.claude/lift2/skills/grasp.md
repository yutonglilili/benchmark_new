# Lift2 Grasping

Re-observe after docking. Use `sample_grasp_pose` to obtain candidate poses and
select a candidate whose approach direction, gripper closing axis, and clearance
match the visible object geometry. Elongated objects normally require closing
across the short axis; containers and clutter may require a tilted rather than
strictly vertical approach. Use `solve_ik` to test a pose without motion when
useful. `grasp_object` performs the actual pregrasp, grasp, closure, lift, and
verified retention sequence; a false result is not success. Avoid fixed scene
coordinates and do not assume the top network score is geometrically feasible.


# Lift2 Articulated Manipulation

Localize the actionable handle or panel, not merely the parent appliance. Test
reachability before contact and use short, observable motion segments. Opening
requires maintaining contact while following the prismatic or revolute motion;
closing may use a controlled push when the public Tool contract permits it.
If contact is lost, re-observe and reacquire rather than continuing an assumed
trajectory. Do not use `grasp_object` as a generic push/pull primitive; compose
lower-level IK, hand motion, gripper, and joint-control Tools when the task needs
explicit contact motion.


# Lift2 Motion Efficiency

Minimize redundant perception, planning, and home motions while preserving
observable checkpoints at strategy-changing events. Cache results only while
the robot and scene have not moved. Prefer one feasible planned approach plus a
small number of purposeful Cartesian segments over repeated identical planning
calls. A timeout or structured planner failure is a completed failed trial, not
a reason to loop indefinitely. Keep policies bounded and free of unbounded
retry loops.


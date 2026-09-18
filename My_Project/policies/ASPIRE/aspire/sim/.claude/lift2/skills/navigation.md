# Lift2 Navigation

Use room context and room-route Tools for cross-room travel, then reacquire the
target from a current observation. For local docking, derive a navigation pose
from current object/support geometry and execute it with `navigate_to_pose`.
Treat a Tool's structured failure as evidence: re-observe and revise the target
instead of repeating an identical command. Use `measure_surface_clearance` or a
small `navigate_relative` adjustment only when the public observation supports
the direction and clearance. Never treat an intermediate route waypoint as the
task goal.


# Lift2 System Pipeline

The only legal control surface is the task-selected project Tool API rendered
from the run-local `BoundToolPool`. Read `agent_tool_manifest.json` and the
generated API documentation; do not assume a tool exists because another task
exposed it.

General pipeline:

1. Observe with the selected project observation tools.
2. Localize through selected SAM3/Molmo/object-pose tools.
3. Select one aligned pregrasp/grasp candidate pair explicitly.
4. Execute and inspect structured motion/grasp return values.
5. Verify current contact/task evidence instead of assuming command success.

The repository seed also provides task-agnostic localization, navigation,
grasping, transport, articulated-manipulation, and motion-efficiency guidance.
Campaign-specific knowledge is added only through development-evidence-backed
promotion.

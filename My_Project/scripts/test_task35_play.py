#!/usr/bin/env python3
from isaacsim import SimulationApp

app = SimulationApp({"headless": True})
import omni
from omni.isaac.core import SimulationContext

ctx = omni.usd.get_context()
if not ctx.open_stage("assets/frozen_tasks/Task_35_xxx_base_optimized.usda"):
    raise RuntimeError("failed to open Task35 optimized stage")
for _ in range(20):
    app.update()
timeline = omni.timeline.get_timeline_interface()
timeline.play()
for _ in range(180):
    app.update()
timeline.stop()
print("TASK35_PLAY_OK")
app.close()

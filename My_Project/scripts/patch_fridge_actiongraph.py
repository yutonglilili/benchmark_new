#!/usr/bin/env python3
"""Fix the fridge ActionGraph's absolute door paths in an optimization layer."""
from isaacsim import SimulationApp


def main() -> int:
    app = SimulationApp({"headless": True})
    from pxr import Usd

    path = "assets/frozen_tasks/Task_35_xxx_base_optimized.usda"
    stage = Usd.Stage.Open(path, Usd.Stage.LoadAll)
    replacements = {
        "/root/E_door_1": "/root/kitchen/model_fridge_1/E_door_1",
        "/root/E_door2_9": "/root/kitchen/model_fridge_1/E_door2_9",
    }
    changed = 0
    for prim in stage.TraverseAll():
        if "/root/kitchen/model_fridge_1/ActionGraph" not in str(prim.GetPath()):
            continue
        for attr in prim.GetAuthoredAttributes():
            value = attr.Get()
            if not isinstance(value, str):
                continue
            updated = value
            for old, new in replacements.items():
                updated = updated.replace(old, new)
            if updated != value:
                attr.Set(updated)
                changed += 1
    stage.GetRootLayer().Save()
    print(f"patched {changed} fridge ActionGraph attributes")
    app.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

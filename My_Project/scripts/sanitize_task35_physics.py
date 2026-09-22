#!/usr/bin/env python3
"""Remove non-target physics constructs from the Task35 optimization layer."""
from isaacsim import SimulationApp


def under(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip("/") + "/")


def main() -> int:
    app = SimulationApp({"headless": True})
    from pxr import Usd, UsdPhysics, PhysxSchema

    file_path = "assets/frozen_tasks/Task_35_xxx_base_optimized.usda"
    stage = Usd.Stage.Open(file_path, Usd.Stage.LoadAll)
    keep_dynamic = [
        "/root/kitchen/model_airfryer002",
        "/root/kitchen/model_microwave004",
        "/root/kitchen/model_fridge_1",
        "/root/living_room/model_B07YPV6SNV_69323",
    ]
    keep_fridge_joints = {
        "/root/kitchen/model_fridge_1/E_door_1/RevoluteJoint_fridge_1_up",
        "/root/kitchen/model_fridge_1/E_door2_9/RevoluteJoint_fridge_1_down",
    }
    removed_bodies = 0
    deactivated_joints = 0
    for prim in stage.TraverseAll():
        if not prim.IsValid() or not prim.IsActive():
            continue
        path = str(prim.GetPath())
        if prim.IsA(UsdPhysics.Joint):
            if path not in keep_fridge_joints:
                prim.SetActive(False)
                deactivated_joints += 1
            continue
        if any(under(path, root) for root in keep_dynamic):
            continue
        if UsdPhysics.RigidBodyAPI(prim):
            prim.RemoveAPI(UsdPhysics.RigidBodyAPI)
            removed_bodies += 1
        if PhysxSchema.PhysxRigidBodyAPI(prim):
            prim.RemoveAPI(PhysxSchema.PhysxRigidBodyAPI)
    stage.GetRootLayer().Save()
    print(f"removed rigid-body APIs: {removed_bodies}; deactivated joints: {deactivated_joints}")
    app.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

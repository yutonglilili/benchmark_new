#!/usr/bin/env python3
"""Repair missing static collision APIs on room-shell meshes in source USDs."""
from pathlib import Path
from isaacsim import SimulationApp

app = SimulationApp({"headless": True})
from pxr import Usd, UsdGeom, UsdPhysics

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "assets/single_skill_tasks"

def structural(path, prim):
    p = path.lower()
    if any(x in p for x in ("/model_", "/e_", "/p_", "/looks/", "/materials/")):
        return False
    tokens = ("wall", "floor", "ground", "ceiling", "window_wall", "frame", "room")
    return any(x in p or x in str(prim.GetName()).lower() for x in tokens)

total = 0
for file in sorted(SRC.glob("*.usd*")):
    stage = Usd.Stage.Open(str(file), Usd.Stage.LoadAll)
    if stage is None:
        continue
    changed = 0
    for prim in stage.TraverseAll():
        if not prim.IsValid() or not prim.IsActive() or not prim.IsA(UsdGeom.Mesh):
            continue
        path = str(prim.GetPath())
        if not structural(path, prim):
            continue
        api = UsdPhysics.CollisionAPI(prim)
        if not api:
            api = UsdPhysics.CollisionAPI.Apply(prim)
            changed += 1
        api.CreateCollisionEnabledAttr().Set(True)
        mesh = UsdPhysics.MeshCollisionAPI(prim)
        if not mesh:
            mesh = UsdPhysics.MeshCollisionAPI.Apply(prim)
        if mesh.GetApproximationAttr().Get() in (None, ""):
            mesh.CreateApproximationAttr().Set("none")
    if changed:
        stage.GetRootLayer().Save()
        print(f"{file.name}: added {changed} structural collider APIs")
    total += changed
print(f"TOTAL_ADDED={total}")
app.close()

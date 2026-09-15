"""Print support-collider geometry for one optimized seed source scene."""

import argparse
import importlib.util
from pathlib import Path
import sys

from isaacsim import SimulationApp


parser = argparse.ArgumentParser()
parser.add_argument("scene")
parser.add_argument("object_path", nargs="+")
args = parser.parse_args()

app = SimulationApp({"headless": True})

from pxr import Usd, UsdGeom, UsdPhysics  # noqa: E402

repo_root = Path(__file__).resolve().parents[2]
module_path = repo_root / "scripts" / "build_single_skill_seeds.py"
spec = importlib.util.spec_from_file_location("project_build_single_skill_seeds", module_path)
if spec is None or spec.loader is None:
    raise RuntimeError(f"Cannot load seed builder from {module_path}")
seeds = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = seeds
spec.loader.exec_module(seeds)


stage = Usd.Stage.Open(args.scene, Usd.Stage.LoadAll)
for object_path in args.object_path:
    object_box = seeds._aabb(stage, object_path, Usd, UsdGeom)
    result = seeds._support_coverage(
        stage, object_path, Usd, UsdGeom, UsdPhysics
    )
    print("OBJECT_PATH", object_path)
    print("OBJECT_AABB", object_box)
    print("SUPPORT", result)

# Collider details below are for the first requested object.
object_box = seeds._aabb(stage, args.object_path[0], Usd, UsdGeom)

cache = UsdGeom.BBoxCache(
    Usd.TimeCode.Default(),
    [UsdGeom.Tokens.default_, UsdGeom.Tokens.render, UsdGeom.Tokens.proxy],
)
nearby = []
for prim in stage.TraverseAll():
    path = str(prim.GetPath())
    if not UsdPhysics.CollisionAPI(prim) or seeds._under(path, args.object_path[0]):
        continue
    try:
        box = cache.ComputeWorldBound(prim).ComputeAlignedBox()
        lower = [float(value) for value in box.GetMin()]
        upper = [float(value) for value in box.GetMax()]
    except Exception:
        continue
    gap = object_box[0][2] - upper[2]
    if abs(gap) < 0.15:
        nearby.append((abs(gap), gap, path, lower, upper))
print("NEAREST_VERTICAL_COLLIDERS")
for record in sorted(nearby)[:30]:
    print(record)

app.close()

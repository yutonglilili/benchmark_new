#!/usr/bin/env python3
"""Full-composed-stage PhysX smoke tests without rendering/loading a user GUI."""
import argparse
import json
import math
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--task", type=int, action="append")
parser.add_argument("--frames", type=int, default=180)
parser.add_argument("--seeds", action="store_true")
parser.add_argument("--all-seeds", action="store_true")
parser.add_argument("--retry", type=int, default=0, help="Resample failed seeds; never loosen validation limits")
parser.add_argument("--resume", action="store_true")
parser.add_argument("--include-base", action="store_true")
parser.add_argument("--output", default="output/frozen_seed_pipeline_20261020/physics.json")
args = parser.parse_args()
from isaacsim import SimulationApp
app = SimulationApp({"headless": True, "width": 160, "height": 120, "limit_cpu_threads": 4})
from pxr import Sdf, Usd, UsdGeom, UsdPhysics, UsdUtils
from omni.physx import get_physx_interface, get_physx_simulation_interface
from build_frozen_task_scenes import digest, save_json
from build_frozen_task_seeds import build as rebuild_seeds

ROOT = Path(__file__).resolve().parents[1]
results = []
out = ROOT / args.output
out.parent.mkdir(parents=True, exist_ok=True)
if args.resume and out.exists():
    results = json.loads(out.read_text())
iface = get_physx_interface()
sim = get_physx_simulation_interface()
cache = UsdUtils.StageCache.Get()
errors = []
sub = iface.get_error_event_stream().create_subscription_to_pop(lambda e: errors.append({"type": int(e.type), "payload": str(e.payload)}), name="frozen_seed_validation")


def positions(stage, paths):
    x = UsdGeom.XformCache()
    return {p: list(x.GetLocalToWorldTransform(stage.GetPrimAtPath(p)).ExtractTranslation()) for p in paths}


try:
    for folder in sorted((ROOT / "assets/optimized_frozen_tasks").glob("Task_*")):
        if args.task and int(folder.name.split("_")[1]) not in args.task:
            continue
        meta = json.loads((folder / "task_manifest.json").read_text())
        jobs = [folder / "scene.usda"]
        if args.seeds or args.all_seeds:
            jobs = sorted((folder / "seeds").glob("*/*.usda"))
            if not args.all_seeds:
                jobs = [p for p in jobs if int(p.stem.split("_")[1]) in (1, 5, 9, 16)]
            if args.include_base:
                jobs.insert(0, folder / "scene.usda")
        attempts = {}
        for job in jobs:
            fingerprint = digest(job) + digest(folder / "scene.usda") + digest(ROOT / meta["source"])
            if args.resume and any(r.get("passed") and r["scene"] == str(job.relative_to(ROOT)) and r.get("composition_fingerprint") == fingerprint for r in results):
                continue
            errors.clear()
            cached = Sdf.Layer.Find(str(job))
            if cached:
                cached.Reload()
            stage = Usd.Stage.Open(str(job))
            stage.SetEditTarget(stage.GetSessionLayer())
            dynamic = meta["dynamic_bodies"]
            fixed = meta["fixed_joint_bases"] + meta["frozen_bodies"]
            initial = positions(stage, dynamic + fixed)
            sid = cache.Insert(stage).ToLongInt()
            sim.attach_stage(sid)
            max_drop, max_drift, max_free_displacement = 0., 0., 0.
            min_z = {p: initial[p][2] for p in dynamic}
            near_end = None
            for i in range(args.frames):
                sim.simulate(1/60, i/60)
                sim.fetch_results()
                if i % 10 == 0 or i == args.frames-1:
                    now = positions(stage, dynamic + fixed)
                    if not all(math.isfinite(v) for xyz in now.values() for v in xyz):
                        errors.append("nonfinite body transform")
                        break
                    for p in dynamic:
                        min_z[p] = min(min_z[p], now[p][2])
                    max_drop = max(max_drop, *(initial[p][2]-min_z[p] for p in dynamic))
                    max_drift = max([max_drift] + [math.dist(initial[p], now[p]) for p in fixed])
                    free_paths = [p for p in dynamic if any(p == r or p.startswith(r+"/") for r in meta["roles"]["free"])]
                    max_free_displacement = max([max_free_displacement] + [math.dist(initial[p], now[p]) for p in free_paths])
                    if i == (args.frames-60)//10*10:
                        near_end = now
                if errors:
                    break
            final = positions(stage, dynamic)
            matrices = {p: [list(row) for row in UsdGeom.XformCache().GetLocalToWorldTransform(stage.GetPrimAtPath(p))] for p in dynamic}
            tail_motion = max([0.] + [math.dist(near_end[p], final[p]) for p in free_paths]) if near_end else None
            record = {"scene": str(job.relative_to(ROOT)), "frames": i+1,
                      "scene_sha256": digest(job),
                      "composition_fingerprint": fingerprint,
                      "errors": list(errors), "maximum_dynamic_drop_m": max_drop,
                      "maximum_fixed_drift_m": max_drift, "initial": {p: initial[p] for p in dynamic}, "final": final,
                      "maximum_free_displacement_m": max_free_displacement,
                      "final_world_matrices": matrices, "last_second_free_motion_m": tail_motion,
                      "passed": not errors and max_drop < .05 and max_drift < .002 and max_free_displacement < .10 and (tail_motion is None or tail_motion < .01)}
            results.append(record)
            save_json(out, results)
            print("RESULT", meta["task_id"], job.stem, record["passed"], "drop", round(max_drop, 5), "errors", len(errors), flush=True)
            sim.detach_stage()
            cache.Erase(stage)
            stage = None
            if errors:
                raise RuntimeError("PhysX error; stop this process rather than reuse a damaged CUDA context")
            if job.name != "scene.usda":
                manifest_path = folder / "seeds/manifest.json"
                manifest = json.loads(manifest_path.read_text())
                sid = int(job.stem.split("_")[1])
                seed_record = next(r for r in manifest["seeds"] if r["seed_id"] == sid)
                seed_record["validation_status"] = "physics_smoke_passed" if record["passed"] else "physics_smoke_failed"
                seed_record["validation_report"] = str(out.relative_to(ROOT))
                save_json(manifest_path, manifest)
                if not record["passed"] and attempts.get(str(job), 0) < args.retry:
                    attempts[str(job)] = attempts.get(str(job), 0) + 1
                    config = json.loads((ROOT / "configs/benchmark/frozen_task_seed_pipeline.json").read_text())
                    rebuild_seeds(folder, config, [sid], seed_record["attempt"]+1)
                    jobs.append(job)
finally:
    app.close()

# Rejected candidates remain in the audit trail; only the latest candidate for
# each file determines success. Do not return success with exhausted retries.
latest = {r["scene"]: r for r in results}
if any(not r["passed"] for r in latest.values()):
    raise SystemExit(1)

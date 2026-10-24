#!/usr/bin/env python3
"""Finalize only when every current scene/seed has a matching successful physics record."""
import json
from datetime import datetime, timezone
from audit_frozen_task_roles import ROOT
from build_frozen_task_scenes import digest, save_json

output = ROOT / "assets/optimized_frozen_tasks"
evidence = ROOT / "output/frozen_seed_pipeline_20261020"
physics = json.loads((evidence / "all_physics.json").read_text())
latest = {r["scene"]: r for r in physics}
inventory = json.loads((evidence / "inventory.json").read_text())
original = {r["source"]: r["source_sha256"] for r in inventory}
static = json.loads((evidence / "static_validation.json").read_text())
assert len(static) == 30 and all(r["static_checks_passed"] for r in static)
rows, failures = [], []
for folder in sorted(output.glob("Task_*")):
    meta = json.loads((folder / "task_manifest.json").read_text())
    assert digest(ROOT / meta["source"]) == original[meta["source"]] == meta["source_sha256"], meta["source"]
    manifest = json.loads((folder / "seeds/manifest.json").read_text())
    assert manifest["base_scene_sha256"] == digest(folder / "scene.usda")
    assert manifest["partitions"] == {"development": 4, "validation": 4, "evaluation": 8}
    assert len(manifest["seeds"]) == 16
    paths = [folder / "scene.usda"] + [ROOT / r["scene_usd"] for r in manifest["seeds"]]
    for path in paths:
        relative = str(path.relative_to(ROOT))
        record = latest.get(relative)
        fingerprint = digest(path) + digest(folder / "scene.usda") + digest(ROOT / meta["source"])
        if (not record or not record["passed"] or record["frames"] < 360
                or record["scene_sha256"] != digest(path)
                or record.get("composition_fingerprint") != fingerprint):
            failures.append(relative)
    rows.append({"task": meta["task_id"], "scene": str((folder/"scene.usda").relative_to(ROOT)),
        "dynamic_bodies": len(meta["dynamic_bodies"]), "joints": len(meta["enabled_joints"]),
        "seeds": 16, "resampled_seeds": sum(s["attempt"] > 0 for s in manifest["seeds"]),
        "rest_pose_corrections": list(meta.get("rest_pose_corrections", {}))})
report = {"completed": len(rows) == 30 and not failures,
    "created_utc": datetime.now(timezone.utc).isoformat(), "task_count": len(rows),
    "seed_count": sum(r["seeds"] for r in rows), "partitions_per_task": {"development": 4, "validation": 4, "evaluation": 8},
    "before_dynamic_bodies": sum(b["enabled"] and not b["kinematic"] for r in inventory for b in r["bodies"]),
    "after_dynamic_bodies": sum(r["dynamic_bodies"] for r in rows),
    "physics_steps_per_scene": 360, "physics_dt_seconds": 1/60,
    "original_frozen_files_unchanged": True, "failures": failures, "tasks": rows,
    "verification_scope": "Static composition and motion allowlist checks for every output; full-scene Isaac Sim 5.0 PhysX no-input stability smoke tests. Direct PhysX stepping does not exercise Kit timeline/OmniGraph execution, robot grasp/place task completion, or GUI rendering.",
    "physics_report": "output/frozen_seed_pipeline_20261020/all_physics.json",
    "static_report": "output/frozen_seed_pipeline_20261020/static_validation.json",
    "unrelated_warnings": "Inherited mesh cooking/scale-orientation and extension warnings are not eliminated; no blanket claim of all-GPU collision compatibility.",
    "source_policy": "Task-local override layers reference their original frozen source; seeds reference only their own optimized base. No references to another generated task and no shared extwin edits."}
save_json(output / "validation_summary.json", report)
print(json.dumps({k: report[k] for k in ("completed", "task_count", "seed_count", "after_dynamic_bodies", "failures")}, indent=2))
raise SystemExit(0 if report["completed"] else 1)

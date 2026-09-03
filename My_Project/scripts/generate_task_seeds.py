#!/usr/bin/env python3
"""Generate deterministic, offline seed results for a benchmark task.

The generated JSON is the runtime source of truth: evaluation code reads the
stored poses instead of sampling again.  The script has no Isaac Sim
dependency, so all seed generation can be reviewed and tested offline.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any



ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "configs/benchmark/seed_randomization_protocol.json"


def load_data(path: Path) -> dict[str, Any]:
    """Load JSON config using only the Python standard library."""
    return json.loads(path.read_text(encoding="utf-8"))


def _hash_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _quat_from_yaw(degrees: float) -> list[float]:
    half = math.radians(degrees) / 2.0
    return [math.cos(half), 0.0, 0.0, math.sin(half)]


def _sample_object(rng, spec: dict[str, Any], protocol: dict[str, Any]) -> dict[str, Any]:
    base = [float(x) for x in spec["base_position_world_m"]]
    position_cfg = protocol["object"]["position"]
    jitter_limit = float(position_cfg["xy_jitter_m"])
    jitter = [rng.uniform(-jitter_limit, jitter_limit) for _ in range(2)]
    position = list(base)
    if position_cfg.get("mode") == "six_zones":
        zones = position_cfg["zone_offsets_m"]
        zone = str(rng.choice(sorted(zones)))
        offset = [float(x) for x in zones[zone]]
        position[0] += offset[0]
        position[1] += offset[1]
    else:
        zone = None
    position[0] += jitter[0]
    position[1] += jitter[1]

    # Drawer/door appliances keep their authored facing direction.  Their
    # orientation randomization is a small local perturbation, not the
    # generic object's 0/90/180/270-degree reorientation.
    kind = str(spec.get("kind", "object"))
    if kind in {"drawer", "door", "articulated"}:
        yaw_delta = float(rng.uniform(-float(protocol["articulation"].get("yaw_jitter_deg", 5.0)),
                                      float(protocol["articulation"].get("yaw_jitter_deg", 5.0))))
        yaw = yaw_delta
        orientation_mode = "delta"
    else:
        yaw_cfg = protocol["object"]["yaw"]
        yaw_base = float(rng.choice(yaw_cfg["base_angles_deg"]))
        yaw = yaw_base + float(rng.uniform(-float(yaw_cfg["jitter_deg"]), float(yaw_cfg["jitter_deg"])))
        orientation_mode = "absolute"
    return {
        "zone": zone,
        "position_delta_m": [jitter[0], jitter[1], 0.0],
        "position_world_m": [float(x) for x in position],
        "yaw_deg": yaw,
        "quaternion_wxyz": _quat_from_yaw(yaw),
        "orientation_mode": orientation_mode,
    }


def generate(task: dict[str, Any], protocol: dict[str, Any], num_seeds: int, seed_start: int) -> dict[str, Any]:
    objects = task.get("randomize", {}).get("objects", {})
    if not objects:
        raise ValueError("Task must declare at least one randomize.objects entry")
    results = []
    for seed_id in range(seed_start, seed_start + num_seeds):
        import random
        rng = random.Random(seed_id)
        object_states = {
            name: _sample_object(rng, spec, protocol)
            for name, spec in objects.items()
            if spec.get("position") or spec.get("orientation")
        }
        results.append({"seed_id": seed_id, "rng_seed": seed_id, "object_states": object_states})
    return {
        "schema_version": 1,
        "protocol_version": protocol["protocol_version"],
        "task_id": task["task_id"],
        "scene_id": task["scene_id"],
        "scene_usd": task["scene_usd"],
        "scene_sha256": _hash_file(ROOT / task["scene_usd"]),
        "task_config_sha256": None,
        "lighting_randomization": False,
        "num_seeds": num_seeds,
        "seed_start": seed_start,
        "seeds": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-config", type=Path, required=True)
    parser.add_argument("--protocol", type=Path, default=PROTOCOL)
    parser.add_argument("--num-seeds", type=int, default=None)
    parser.add_argument("--seed-start", type=int, default=1)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    task_path = args.task_config.expanduser().resolve()
    protocol_path = args.protocol.expanduser().resolve()
    task = load_data(task_path) or {}
    protocol = load_data(protocol_path) or {}
    num_seeds = int(args.num_seeds or task.get("num_seeds", 0))
    if num_seeds <= 0:
        raise ValueError("num_seeds must be positive")
    payload = generate(task, protocol, num_seeds, args.seed_start)
    payload["task_config_sha256"] = _hash_file(task_path)
    payload["protocol_sha256"] = _hash_file(protocol_path)
    output = args.output.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {num_seeds} seeds for {task['task_id']} to {output}")


if __name__ == "__main__":
    main()

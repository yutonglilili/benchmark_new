#!/usr/bin/env python3
"""Deterministically rebuild invalid v8 seed layouts from declarations.

Repairs never patch USDA text. A task is regenerated with the versioned seed
builder, after which the independent validator checks composition and physics.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = ROOT / "configs/benchmark/single_skill_seed_pipeline_24.json"


def _manifest_needs_rebuild(path: Path, protocol: str, seed_count: int) -> bool:
    if not path.is_file():
        return True
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return True
    if payload.get("protocol_version") != protocol:
        return True
    seeds = payload.get("seeds") or []
    if int(payload.get("num_seeds", -1)) != seed_count or len(seeds) != seed_count:
        return True
    for record in seeds:
        for state in (record.get("root_states") or {}).values():
            edge = state.get("accessible_edge")
            if edge is None:
                continue
            if float(edge["aabb_clearance_m"]) < 0.03 - 1.0e-6:
                return True
            if float(edge["center_distance_m"]) > 0.20 + 1.0e-6:
                return True
    return False


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--task", action="append", help="force rebuild of one Task_XX")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    config_path = args.config.resolve()
    config = json.loads(config_path.read_text(encoding="utf-8"))
    catalog_path = (ROOT / config["task_catalog"]).resolve()
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    scene_root = (ROOT / config["scene_root"]).resolve()
    expected = sum(int(value) for value in config["partitions"].values())
    forced = set(args.task or ())
    selected: set[str] = set()
    for task in catalog["tasks"]:
        task_id = task["task_id"]
        manifest = scene_root / Path(task["source"]).stem / "seeds" / "manifest.json"
        if task_id in forced or _manifest_needs_rebuild(
            manifest, config["protocol_version"], expected
        ):
            selected.add(task_id)
    if not selected:
        print("[seed-repair] no invalid layouts found")
        return
    print(f"[seed-repair] rebuild: {', '.join(sorted(selected))}")
    if args.dry_run:
        return
    try:
        from pxr import Usd  # noqa: F401
    except ModuleNotFoundError:
        os.environ.setdefault("OMNI_KIT_ACCEPT_EULA", "YES")
        from isaacsim import SimulationApp
        app = SimulationApp({"headless": True})
    else:
        app = None
    try:
        from scripts.build_single_skill_seeds import build
        build(config_path, selected, clean=True)
    finally:
        if app is not None:
            app.close()


if __name__ == "__main__":
    main()

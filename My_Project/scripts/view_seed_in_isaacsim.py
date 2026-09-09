#!/usr/bin/env python3
"""Open one persisted benchmark seed layer in the Isaac Sim GUI."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = PROJECT_ROOT / "configs/benchmark/single_skill_seed_pipeline.json"


def _resolve(path: str | Path) -> Path:
    value = Path(path).expanduser()
    return value.resolve() if value.is_absolute() else (PROJECT_ROOT / value).resolve()


def _seed_scene(config_path: Path, task_id: str, seed_id: int, partition: str | None = None) -> Path:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    catalog = json.loads(_resolve(config["task_catalog"]).read_text(encoding="utf-8"))
    matches = [task for task in catalog["tasks"] if task["task_id"] == task_id]
    if len(matches) != 1:
        raise ValueError(f"unknown task ID: {task_id}")
    task_dir = _resolve(config["scene_root"]) / Path(matches[0]["source"]).stem
    manifest_path = task_dir / "seeds/manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    matches = [
        record for record in manifest["seeds"]
        if int(record["seed_id"]) == seed_id
        and (partition is None or record.get("partition") == partition)
    ]
    if len(matches) != 1:
        raise ValueError(f"seed {seed_id} is unavailable for {task_id}")
    return _resolve(matches[0]["scene_usd"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--task", required=True, help="Task ID such as Task_01")
    parser.add_argument("--seed-id", required=True, type=int, choices=range(1, 49))
    parser.add_argument("--partition", choices=("development", "validation", "evaluation"))
    args = parser.parse_args()

    scene_path = _seed_scene(_resolve(args.config), args.task, args.seed_id, args.partition)

    from isaacsim import SimulationApp

    app = SimulationApp({"headless": False})
    try:
        import omni.usd

        context = omni.usd.get_context()
        if not context.open_stage(str(scene_path)):
            raise RuntimeError(f"could not open seed scene: {scene_path}")
        for _ in range(600):
            app.update()
            loading = context.is_loading() if hasattr(context, "is_loading") else False
            if context.get_stage() is not None and not loading:
                break
        print(f"[seed-viewer] opened fixed scene: {scene_path}")
        while app.is_running():
            app.update()
    finally:
        app.close()


if __name__ == "__main__":
    main()

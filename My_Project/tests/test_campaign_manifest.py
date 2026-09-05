from pathlib import Path

import yaml

from robolab.benchmark.campaign_manifest import load_campaign_manifest


ROOT = Path(__file__).resolve().parents[1]


def test_load_apple_plate_manifest():
    manifest = load_campaign_manifest(ROOT / "campaigns/aspire_apple_plate.yaml")
    task = manifest.tasks[0]
    assert task.task_id == "apple_plate"
    assert task.development == (1, 2, 3, 4, 5, 6, 7, 8)
    assert task.validation == (9, 10, 11, 12)
    assert task.evaluation == (13, 14, 15, 16, 17, 18)
    assert task.task_file.is_file()
    assert task.scene_usd is not None and task.scene_usd.is_file()
    assert task.seed_file is not None and task.seed_file.is_file()


def test_manifest_does_not_assume_seed_846(tmp_path):
    task_file = ROOT / "robolab/tasks/apple_plate.py"
    manifest_path = tmp_path / "custom.yaml"
    manifest_path.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "suite": "lift2",
                "tasks": [
                    {
                        "task_id": "arbitrary_task",
                        "task_file": str(task_file),
                        "instances": {
                            "development": [26, 42],
                            "validation": [105],
                            "evaluation": [901, 902, 1001],
                        },
                    }
                ],
                "protocol": {"evolutionary_search": False},
            }
        ),
        encoding="utf-8",
    )
    task = load_campaign_manifest(manifest_path).tasks[0]
    assert task.development == (26, 42)
    assert task.validation == (105,)
    assert task.evaluation == (901, 902, 1001)

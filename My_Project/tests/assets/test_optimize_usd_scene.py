import re
from pathlib import Path

from scripts.assets.optimize_usd_scene import (
    Rule,
    _action_for,
    _load_rules,
    _targets_from_task_file,
    _under,
)


ROOT = Path(__file__).resolve().parents[2]


def test_default_rules_classify_asset_source_directories():
    rules = _load_rules(ROOT / "configs/usd_optimization_rules.json")
    examples = {
        "/project/assets/scene_assets/dynamic/apple.usd": "dynamic",
        "/project/assets/scene_assets/articulated/fridge.usd": "static_proxy",
        "/project/assets/scene_assets/static_proxy/cabinet.usd": "static_proxy",
        r"C:\assets\scene_assets\visual_only\lamp.usd": "visual_only",
    }

    for source_path, expected in examples.items():
        rule = _action_for("/root/object", [source_path], rules)
        assert rule is not None
        assert rule.action == expected


def test_dynamic_target_overrides_static_parent_rule():
    static_rule = Rule("static_proxy", re.compile(r"^/root/fridge"), "static")
    target = "/root/fridge/door"

    parent_rule = _action_for("/root/fridge", [], [static_rule], [target])
    target_rule = _action_for(target, [], [static_rule], [target])
    child_rule = _action_for(f"{target}/collision", [], [static_rule], [target])

    assert parent_rule is not None and parent_rule.action == "static_proxy"
    assert target_rule is not None and target_rule.action == "dynamic"
    assert child_rule is not None and child_rule.action == "dynamic"


def test_under_respects_prim_path_boundaries():
    assert _under("/root/cabinet/door", "/root/cabinet")
    assert not _under("/root/cabinet_other", "/root/cabinet")


def test_task_targets_are_read_without_importing_isaac():
    targets = _targets_from_task_file(ROOT / "robolab/tasks/open_microwave.py")
    assert targets == ["/root/kitchen/model_microwave001/E_door_2"]

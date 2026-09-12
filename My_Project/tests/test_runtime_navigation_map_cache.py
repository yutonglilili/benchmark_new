from __future__ import annotations

from pathlib import Path

from robolab.core.navigation.agent_tool import runtime_map
from robolab.core.navigation.agent_tool.map_builder import ObstacleRecord
from robolab.core.navigation.constants import NAVIGATION_GRID_RESOLUTION


def _record(name: str, path: str, lower: tuple[float, float, float], upper: tuple[float, float, float]):
    return ObstacleRecord(
        name=name,
        prim_path=path,
        lower=lower,
        upper=upper,
        category="obstacle",
        reason="test",
    )


def test_runtime_navigation_map_defaults_to_two_centimeter_cells():
    assert NAVIGATION_GRID_RESOLUTION == 0.02
    assert runtime_map.RuntimeNavigationMapConfig().resolution == 0.02


def test_runtime_map_cache_excludes_dynamic_objects_and_reuses_static_geometry(monkeypatch, tmp_path: Path):
    scene = tmp_path / "optimized.usda"
    scene.write_text("scene-v1\n", encoding="utf-8")
    static = _record("wall", "/World/envs/env_0/scene/wall", (0, 0, 0), (4, 4, 1))
    dynamic = _record("apple", "/World/envs/env_0/scene/apple", (1, 1, 0), (2, 2, 1))
    calls = {"stage": 0}

    def collect_stage(_env, _env_id, _config):
        calls["stage"] += 1
        return [static, dynamic]

    monkeypatch.setattr(runtime_map, "_collect_live_stage_records", collect_stage)
    monkeypatch.setattr(runtime_map, "_collect_scene_entity_records", lambda *_args: [dynamic])
    config = runtime_map.RuntimeNavigationMapConfig(
        persistent_cache_dir=str(tmp_path / "cache"),
        dynamic_object_names=("apple",),
    )

    first_grid, first_records = runtime_map.build_runtime_navigation_map(
        object(), config=config, scene=str(scene)
    )
    assert first_grid.metadata["navigation_cache"]["status"] == "miss"
    assert calls["stage"] == 1
    assert [record.name for record in first_records].count("apple") == 1

    def fail_stage(*_args):
        raise AssertionError("stage traversal should not run on a cache hit")

    monkeypatch.setattr(runtime_map, "_collect_live_stage_records", fail_stage)
    second_grid, second_records = runtime_map.build_runtime_navigation_map(
        object(), config=config, scene=str(scene)
    )
    assert second_grid.metadata["navigation_cache"]["status"] == "hit"
    assert second_grid.metadata["navigation_cache"]["schema_version"] == runtime_map.RUNTIME_CACHE_SCHEMA_VERSION
    assert [record.name for record in second_records].count("apple") == 1
    assert second_grid.occupied.shape == first_grid.occupied.shape
    assert list((tmp_path / "cache").glob("navigation_*.npz"))

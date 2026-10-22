"""Furniture navigation excludes free props without deleting fixture meshes."""
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from robolab.core.navigation.agent_tool import runtime_map
from robolab.core.navigation.agent_tool.map_builder import ObstacleRecord
from robolab.core.runtime.isaac_lift2 import IsaacLift2Runtime


def record(name, path, lo, hi):
    return ObstacleRecord(name, path, lo, hi, 'obstacle', 'test')


@pytest.mark.parametrize('cached', [False, True])
def test_free_prop_subtree_stays_absent_before_grasp_held_released_and_moved(
        tmp_path, monkeypatch, cached):
    scene = tmp_path/'scene.usda'
    scene.write_text('test scene')
    walls = [record('wall', '/wall', (0, 0, 0), (4, .1, 1)),
             record('far', '/far', (0, 3.9, 0), (4, 4, 1)),
             record('leg', '/table/leg', (3, 1, 0), (3.03, 1.03, 1))]
    props = [record('mesh', '/root/apple/mesh', (1, 1, .5), (1.2, 1.2, .7)),
             record('door', '/root/door', (2, 2, 0), (2.2, 2.5, 1))]
    monkeypatch.setattr(runtime_map, '_collect_live_stage_records', lambda *a: walls+props)
    monkeypatch.setattr(runtime_map, '_collect_scene_entity_records', lambda *a: props)
    config = runtime_map.RuntimeNavigationMapConfig(
        persistent_cache_dir=str(tmp_path/'cache') if cached else None,
        dynamic_object_prim_paths=('/root/apple', '/root/door'),
        excluded_object_names=('apple',), excluded_object_prim_paths=('/root/apple',),
        robot_footprint_radius=0, safety_margin=0)
    static = runtime_map.RuntimeNavigationStaticLayer()
    for held, x in [((), 1.), (('apple',), 1.), ((), 1.5)]:
        props[0] = replace(props[0], lower=(x, 1, .5), upper=(x+.2, 1.2, .7))
        grid, rows = runtime_map.build_runtime_navigation_map(
            object(), scene=str(scene), config=config, static_layer=static,
            carried_object_names=held)
        assert not grid.occupied[grid.world_to_grid((x+.1, 1.1))]
        assert grid.occupied[grid.world_to_grid((2.1, 2.2))]
        assert grid.occupied[grid.world_to_grid((3.01, 1.01))]
        assert any(r.reason == 'free_manipulation_prop' for r in rows)
    # A moving door still refreshes through the same static cache.
    props[1] = replace(props[1], lower=(2.8, 2, 0), upper=(3, 2.5, 1))
    grid, _ = runtime_map.build_runtime_navigation_map(
        object(), scene=str(scene), config=config, static_layer=static)
    assert not grid.occupied[grid.world_to_grid((2.1, 2.2))]
    assert grid.occupied[grid.world_to_grid((2.9, 2.2))]


def test_exclusion_is_component_exact_and_not_a_mesh_size_filter():
    rows = [record('mesh', '/apple/mesh', (0, 0, 0), (1, 1, 1)),
            record('mesh', '/apple_cabinet/mesh', (0, 0, 0), (.01, .01, 1))]
    config = runtime_map.RuntimeNavigationMapConfig(excluded_object_prim_paths=('/apple',))
    filtered = runtime_map._navigation_object_records(rows, config)
    assert filtered[0].category == 'rejected'
    assert filtered[1].category == 'obstacle'
    assert rows[0].category == 'obstacle'  # Do not mutate shared cache input.


def test_exclusion_changes_persistent_key(tmp_path):
    scene = tmp_path/'scene.usda'; scene.write_text('test')
    config = runtime_map.RuntimeNavigationMapConfig(persistent_cache_dir=str(tmp_path))
    base = config.to_build_config(str(scene))
    key = runtime_map._runtime_cache_key(str(scene), base, config)
    assert key != runtime_map._runtime_cache_key(str(scene), base,
        replace(config, excluded_object_prim_paths=('/apple',)))


def test_runtime_filter_preserves_jointed_fixture_and_static_furniture(monkeypatch):
    import sys
    runtime = object.__new__(IsaacLift2Runtime)
    runtime.env = SimpleNamespace(scene=SimpleNamespace(rigid_objects={
        'apple': object(), 'door': object(), 'table': object()}))
    runtime.env_cfg = SimpleNamespace(contact_object_list=['apple', 'door', 'table'])
    runtime._navigation_jointed_rigid_names = frozenset({'door'})
    world = SimpleNamespace(_get_prim=lambda name, **kw: SimpleNamespace(GetPath=lambda: '/root/'+name))
    monkeypatch.setitem(sys.modules, 'robolab.core.world.world_state',
                        SimpleNamespace(get_world=lambda env: world))
    assert runtime._navigation_free_prop_filter() == (('apple',), ('/root/apple',))


def test_payload_snapshot_retains_identity_without_querying_object_bbox():
    runtime = object.__new__(IsaacLift2Runtime)
    runtime._navigation_carried_rigid_names = lambda: ('apple',)
    result = runtime._navigation_payload_snapshot()
    assert result['names'] == ('apple',)
    assert result['polygons'] == () and result['prim_paths'] == ()

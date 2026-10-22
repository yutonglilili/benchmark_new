from __future__ import annotations

from pathlib import Path
from dataclasses import replace
import hashlib
import json

import numpy as np
import pytest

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


def _seed_case(monkeypatch, tmp_path):
    scene=tmp_path/'seed-scene.usda';scene.write_text('fixture-scene-v1')
    walls=[_record('near_wall','/near_wall',(.123456789,.234567891,0.),(4.123456789,.334567891,1.)),
           _record('far_wall','/far_wall',(.123456789,4.,0.),(4.123456789,4.1,1.))]
    dynamic=[_record('door','/door',(1.,1.,0.),(1.2,1.4,1.))]
    calls={'static':0}
    def stage(*args):calls['static']+=1;return walls+dynamic
    monkeypatch.setattr(runtime_map,'_collect_live_stage_records',stage)
    monkeypatch.setattr(runtime_map,'_collect_scene_entity_records',lambda *args:dynamic)
    seed=tmp_path/'seed'
    config=runtime_map.RuntimeNavigationMapConfig(persistent_cache_dir=str(seed),dynamic_object_names=('door',))
    cold,_=runtime_map.build_runtime_navigation_map(object(),config=config,scene=str(scene))
    files={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in seed.iterdir() if p.suffix in ('.npz','.json')}
    (seed/'static_seed_manifest.json').write_text(json.dumps({'cache_schema_version':runtime_map.RUNTIME_CACHE_SCHEMA_VERSION,'file_sha256':files}))
    calls['static']=0
    return scene,seed,config,cold,dynamic,calls


def test_seeded_static_cache_preserves_exact_cold_coordinates_and_refreshes_current_door(monkeypatch,tmp_path):
    scene,seed,config,old,dynamic,calls=_seed_case(monkeypatch,tmp_path)
    before={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in seed.iterdir()}
    dynamic[:]=[_record('door','/door',(2.,2.,0.),(2.2,2.4,1.))]
    destination=tmp_path/'new-run'
    new_config=replace(config,persistent_cache_dir=str(destination),static_seed_cache_dir=str(seed))
    grid,_=runtime_map.build_runtime_navigation_map(object(),config=new_config,scene=str(scene))
    assert calls['static']==0
    assert grid.metadata['navigation_cache']['static_seed_status']=='hit'
    assert grid.metadata['navigation_cache']['status']=='hit'
    assert not grid.occupied[grid.world_to_grid((1.1,1.2))]
    assert grid.occupied[grid.world_to_grid((2.1,2.2))]
    assert grid.resolution==config.resolution and grid.origin_xy==old.origin_xy
    reference,_=runtime_map.build_runtime_navigation_map(object(),config=replace(config,persistent_cache_dir=str(tmp_path/'cold-reference')),scene=str(scene))
    assert grid.origin_xy==reference.origin_xy
    np.testing.assert_array_equal(grid.occupied,reference.occupied)
    np.testing.assert_array_equal(grid.inflated,reference.inflated)
    np.testing.assert_array_equal(grid.ignored,reference.ignored)
    assert before=={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in seed.iterdir()}
    for p in destination.glob('navigation_*'):
        if p.suffix in ('.npz','.json'):assert p.read_bytes()==(seed/p.name).read_bytes()


@pytest.mark.parametrize('damage',['checksum','schema','key','config','shape','records','missing_manifest'])
def test_invalid_seed_falls_back_to_real_cold_build(monkeypatch,tmp_path,damage):
    scene,seed,config,_,_,calls=_seed_case(monkeypatch,tmp_path)
    path=next(seed.glob('navigation_*.npz'));records=path.with_suffix('.json')
    if damage=='missing_manifest':(seed/'static_seed_manifest.json').unlink()
    elif damage=='checksum':path.write_bytes(b'incomplete npz')
    else:
        grid=runtime_map.OccupancyGrid.load(path)
        if damage=='schema':grid.metadata['cache_schema_version']='obsolete'
        elif damage=='key':grid.metadata['cache_key']='not-this-scene'
        elif damage=='config':grid.metadata['config']['height_cutoff']=100.
        elif damage=='shape':
            grid.occupied=grid.occupied[:1];grid.inflated=grid.inflated[:1];grid.ignored=grid.ignored[:1]
        elif damage=='records':
            data=json.loads(records.read_text());data[0]['lower'][0]-=1.;records.write_text(json.dumps(data))
        grid.save(path)
        manifest=json.loads((seed/'static_seed_manifest.json').read_text())
        for p in (path,records):manifest['file_sha256'][p.name]=hashlib.sha256(p.read_bytes()).hexdigest()
        (seed/'static_seed_manifest.json').write_text(json.dumps(manifest))
    grid,_=runtime_map.build_runtime_navigation_map(object(),scene=str(scene),config=replace(
        config,persistent_cache_dir=str(tmp_path/'new'),static_seed_cache_dir=str(seed)))
    assert calls['static']>=1
    assert grid.metadata['navigation_cache']['status']=='miss'
    assert grid.metadata['navigation_cache']['static_seed_status']=='invalid'


@pytest.mark.parametrize('changed',['scene','dynamic_filter'])
def test_seed_does_not_cross_scene_content_or_dynamic_filter_keys(monkeypatch,tmp_path,changed):
    scene,seed,config,_,_,calls=_seed_case(monkeypatch,tmp_path)
    current=replace(config,persistent_cache_dir=str(tmp_path/'current'),static_seed_cache_dir=str(seed))
    if changed=='scene':scene.write_text('different-scene-v2')
    else:current=replace(current,dynamic_object_names=('other',))
    grid,_=runtime_map.build_runtime_navigation_map(object(),scene=str(scene),config=current)
    assert calls['static']>=1
    assert grid.metadata['navigation_cache']['static_seed_status']=='missing'


def test_valid_local_cache_does_not_depend_on_seed_remaining_available(monkeypatch,tmp_path):
    scene,seed,config,old,_,calls=_seed_case(monkeypatch,tmp_path)
    current=replace(config,persistent_cache_dir=str(tmp_path/'current'),static_seed_cache_dir=str(seed))
    runtime_map.build_runtime_navigation_map(object(),scene=str(scene),config=current)
    for p in seed.iterdir():p.unlink()
    grid,_=runtime_map.build_runtime_navigation_map(object(),scene=str(scene),config=current)
    assert calls['static']==0 and grid.metadata['navigation_cache']['status']=='hit'
    assert grid.metadata['navigation_cache']['static_seed_status'] is None
    assert grid.resolution==config.resolution and grid.origin_xy==old.origin_xy


def test_dynamic_body_children_are_excluded_without_matching_similarly_named_siblings():
    config = runtime_map.RuntimeNavigationMapConfig(dynamic_object_prim_paths=('/root/door',))
    record = lambda path: _record('mesh', path, (0, 0, 0), (1, 1, 1))
    assert runtime_map._is_dynamic_record(record('/World/envs/env_0/scene/root/door/handle'), config)
    assert runtime_map._is_dynamic_record(record('/World/envs/env_0/scene/root/door'), config)
    assert not runtime_map._is_dynamic_record(record('/World/envs/env_0/scene/root/door_frame/mesh'), config)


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


def test_runtime_refreshes_moved_door_without_reloading_static_scene(monkeypatch, tmp_path):
    from robolab.core.runtime.isaac_lift2 import IsaacLift2Runtime

    scene = tmp_path / 'scene.usda'
    scene.write_text('immutable-test-scene')
    walls = [_record('wall', '/wall', (0, 0, 0), (4, .1, 1)),
             _record('far_wall', '/far_wall', (0, 3.9, 0), (4, 4, 1))]
    door = [_record('door', '/door', (1, 1, 0), (1.2, 1.5, 1))]
    monkeypatch.setenv('LYT_NAVIGATION_MAP_CACHE_DIR', str(tmp_path/'cache'))
    monkeypatch.setattr(runtime_map, '_collect_live_stage_records', lambda *_: walls+door)
    monkeypatch.setattr(runtime_map, '_collect_scene_entity_records', lambda *_: door)
    runtime = object.__new__(IsaacLift2Runtime)
    runtime.env = object()
    runtime.scene_usd = str(scene)
    runtime.dynamic_object_names = ('door',)
    runtime.dynamic_object_prim_paths = ('/door',)
    runtime._agent_navigation_grid = None
    runtime._agent_navigation_map_error = None
    runtime._sim_step_count = 0
    first, _, _ = runtime._agent_navigation_map()
    old_cell = first.world_to_grid((1.1, 1.25))
    new_cell = first.world_to_grid((2.1, 2.25))
    assert first.occupied[old_cell] and not first.occupied[new_cell]

    def static_rebuild_is_a_bug(*_):
        raise AssertionError('Repeated navigation must not traverse/hash/load the static scene')

    monkeypatch.setattr(runtime_map, '_collect_live_stage_records', static_rebuild_is_a_bug)
    monkeypatch.setattr(runtime_map, '_runtime_cache_key', static_rebuild_is_a_bug)
    monkeypatch.setattr(runtime_map.OccupancyGrid, 'load', static_rebuild_is_a_bug)
    runtime._prepared_navigation_plan = {'route': 'computed before door moved'}
    door[:] = [_record('door', '/door', (2, 2, 0), (2.2, 2.5, 1))]
    runtime._sim_step_count += 1
    second, _, hit = runtime._agent_navigation_map()
    assert hit and second.metadata['navigation_cache']['tier'] == 'memory'
    assert not second.occupied[old_cell] and second.occupied[new_cell]
    assert runtime._prepared_navigation_plan is None
    # Past plans remain snapshots. The reusable base contains walls only.
    assert first.occupied[old_cell] and not first.occupied[new_cell]
    base = runtime._agent_navigation_static_layer.grid
    assert not base.occupied[old_cell] and not base.occupied[new_cell]
    wall_cell = base.world_to_grid((2., .05))
    assert first.occupied[wall_cell] and second.occupied[wall_cell]
    np.testing.assert_array_equal(base.occupied, first.occupied & second.occupied)
    unchanged_route = {'route': 'computed after door moved'}
    runtime._prepared_navigation_plan = unchanged_route
    runtime._sim_step_count += 1
    runtime._agent_navigation_map()
    assert runtime._prepared_navigation_plan is unchanged_route
    monkeypatch.setattr(runtime_map, '_collect_scene_entity_records', static_rebuild_is_a_bug)
    # Rechecking another docking candidate at the same physics step is cheap.
    assert runtime._agent_navigation_map()[0] is runtime._agent_navigation_grid

"""Build the benchmark's immutable static navigation maps outside evaluation."""
import argparse
import ast
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import os
from pathlib import Path

import yaml
from pxr import Usd

from robolab.core.navigation.agent_tool import runtime_map as maps
from robolab.core.navigation.agent_tool.map_builder import _collect_obstacles_with_pxr
from robolab.core.navigation.agent_tool.payload import jointed_rigid_names


def task_config(task, output):
    """Read benchmark literals without initializing Kit or the physics scene."""
    tree = ast.parse(Path(task['task_file']).read_text())
    objects = {node.targets[0].id: ast.literal_eval(node.value) for node in tree.body
               if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
               and node.targets[0].id in ('MOVABLE', 'TARGETS')}
    paths = objects['MOVABLE'] | objects.get('TARGETS', {})
    contacts = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', '') == 'contact_object_list':
            contacts = (set(objects['MOVABLE']) if ast.unparse(node.value) == 'list(MOVABLE)'
                        else set(ast.literal_eval(node.value)))
    stage = Usd.Stage.Open(str(Path(task['scene_usd']).resolve()))
    prims = {name: stage.GetPrimAtPath(paths[name]) for name in contacts}
    free = sorted(contacts - jointed_rigid_names(prims) - {'table'})
    prefix = str(stage.GetDefaultPrim().GetPath())
    return maps.RuntimeNavigationMapConfig(
        robot_footprint_radius=0., safety_margin=0., persistent_cache_dir=str(output),
        dynamic_object_names=tuple(paths), dynamic_object_prim_paths=tuple(paths.values()),
        excluded_object_names=tuple(free),
        excluded_object_prim_paths=tuple('/World/envs/env_0/scene' + paths[k].removeprefix(prefix) for k in free))


def build_task(job):
    task, output = job
    config = task_config(task, output)
    mesh_cache = {}
    checksums = {}
    for entry in json.loads(Path(task['seed_file']).read_text())['seeds']:
        scene = Path(entry['scene_usd']).resolve(strict=True)
        build = config.to_build_config(str(scene))
        key = maps._runtime_cache_key(str(scene), build, config)
        grid_file = output / f'navigation_{key}.npz'
        records_file = grid_file.with_suffix('.json')
        raw = _collect_obstacles_with_pxr(scene, build, mesh_cache=mesh_cache)
        records = [r for r in maps._navigation_object_records(raw, config) if not maps._is_dynamic_record(r, config)]
        grid = maps.build_navigation_grid_from_records(records, build, metadata={
            'cache': 'static', 'cache_key': key, 'cache_schema_version': maps.RUNTIME_CACHE_SCHEMA_VERSION,
            'static_parser': 'pxr'})
        grid.save(grid_file)
        maps._write_records_atomic(records_file, records)
        maps._load_static_cache(grid_file, records_file, key, build)
        for path in (grid_file, records_file):
            checksums[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
        if entry['seed_id'] in (1, 25, 48):
            print(task['task_id'], entry['seed_id'], key, flush=True)
    return checksums


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--catalog', type=Path, help='Build only the selected benchmark catalog')
    args = parser.parse_args()
    tasks = []
    catalogs = [args.catalog] if args.catalog else [
        Path(f'configs/benchmark/{name}_tasks.yaml') for name in ('single_skill', 'combo')
    ]
    for catalog in catalogs:
        tasks.extend(yaml.safe_load(catalog.read_text())['tasks'])
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(f'Choose a new cache release directory: {output}')
    staging = output.with_name(f'.{output.name}.{os.getpid()}')
    staging.mkdir(parents=True)
    checksums = {}
    with ProcessPoolExecutor(max_workers=4) as pool:
        for part in pool.map(build_task, [(task, staging) for task in tasks]):
            checksums.update(part)
    manifest = dict(cache_schema_version=maps.RUNTIME_CACHE_SCHEMA_VERSION, file_sha256=checksums)
    (staging / 'static_seed_manifest.json').write_text(json.dumps(manifest, sort_keys=True) + '\n')
    staging.rename(output)
    print(output, len(checksums) // 2, 'maps')


if __name__ == '__main__':
    main()

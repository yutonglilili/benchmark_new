"""Compare evaluator geometry across every original/optimized seed, read only."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
import argparse
import ast
import glob
import hashlib
import json
import multiprocessing
import os
import sys
import time
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]


def compare(job):
    import numpy as np
    import torch
    from scipy.spatial import ConvexHull, cKDTree
    sys.path.insert(0, glob.glob(sys.prefix + '/lib/python3.11/site-packages/isaacsim/extscache/omni.usd.libs-*')[0])
    from pxr import Usd
    source = ROOT / 'robolab/core/task/predicate_logic.py'
    node = next(n for n in ast.parse(source.read_text()).body
                if isinstance(n, ast.FunctionDef) and n.name == '_read_local_mesh_points')
    namespace = {'np': np}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), 'exec'), namespace)
    stages = [Usd.Stage.Open(str(ROOT / job[k])) for k in ['original_scene', 'optimized_scene']]
    rows = []
    for name, path in job['entities'].items():
        values = []
        for stage in stages:
            world = SimpleNamespace(_get_prim=lambda body_name, env_id, stage=stage: stage.GetPrimAtPath(body_name))
            points = namespace['_read_local_mesh_points'](world, path)
            hull = ConvexHull(points)
            centroid = torch.tensor(points[hull.vertices], dtype=torch.float32).mean(dim=0).numpy()
            values.append((points, hull, centroid))
        old, new = values
        row = {'entity': name, 'hull_centroid_delta_m': float(np.linalg.norm(new[2] - old[2])),
               'aabb_coordinate_delta_max_m': float(max(np.max(np.abs(new[0].min(0) - old[0].min(0))),
                                                        np.max(np.abs(new[0].max(0) - old[0].max(0))))),
               'original_hull_vertices': len(old[1].vertices), 'optimized_hull_vertices': len(new[1].vertices),
               'relative_hull_volume_change': abs(new[1].volume - old[1].volume) / old[1].volume}
        if row['hull_centroid_delta_m'] > 1e-7:
            original_vertices = old[0][old[1].vertices]
            distances = cKDTree(new[0]).query(original_vertices)[0]
            missing = original_vertices[distances != 0]
            row['source_hull_points_without_exact_coordinate_match'] = len(missing)
            row['source_hull_point_nearest_candidate_vertex_max_m'] = float(distances.max())
            if len(missing):
                equations = new[1].equations
                # Distance to a nearest retained vertex measures spacing along
                # a surface, not missing surface thickness. Test supporting
                # planes separately, only for the few missing hull vertices.
                signed = missing @ equations[:, :3].T + equations[:, 3]
                row['source_hull_point_positive_plane_violation_max_m'] = max(0., float(signed.max()))
        rows.append(row)
    return {'task': job['task'], 'seed': job['seed'], 'original_scene': job['original_scene'],
            'optimized_scene': job['optimized_scene'], 'entities': rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--assets', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--workers', type=int, default=4)
    args = parser.parse_args()
    assert 1 <= args.workers <= 4
    tasks = json.loads((args.assets / 'task_catalog.json').read_text())['selected_tasks']
    assert tasks
    jobs = []
    for task in tasks:
        entities = {}
        for n in ast.parse((ROOT / task['task_file']).read_text()).body:
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and n.targets[0].id in ['MOVABLE', 'TARGETS']:
                entities.update(ast.literal_eval(n.value))
        manifest = json.loads((ROOT / task['seed_file']).read_text())
        seed_ids = {s['seed_id'] for s in manifest['seeds']}
        assert len(seed_ids) == len(manifest['seeds'])
        assert seed_ids == set(range(1, len(manifest['seeds']) + 1))
        for seed in manifest['seeds']:
            jobs.append({'task': task['task_id'], 'seed': seed['seed_id'],
                         'entities': entities, 'original_scene': seed['geometry_source_scene_usd'],
                         'optimized_scene': seed['scene_usd']})
    assert len(jobs) == sum(
        len(json.loads((ROOT / task['seed_file']).read_text())['seeds'])
        for task in tasks
    )
    reader = ROOT / 'robolab/core/task/predicate_logic.py'
    reader_hash = hashlib.sha256(reader.read_bytes()).hexdigest()
    state = {'status': 'running', 'pid': os.getpid(), 'started_at': time.time(),
             'required_scene_seeds': len(jobs), 'results': [],
             'production_mesh_reader_sha256': reader_hash, 'worker_limit': args.workers,
             'scope': 'Exact production mesh reader and float32 hull-vertex mean in every original/optimized initial scene seed. No simulator, task policy, source mutation or evaluator change.'}
    target = args.output / 'seed_geometry_review.json'
    assert not target.exists()
    def save():
        temporary = target.with_suffix('.tmp')
        temporary.write_text(json.dumps(state, indent=2) + '\n')
        temporary.replace(target)
    save()
    try:
        # USD initializes worker threads; spawn avoids inheriting native locks.
        with ProcessPoolExecutor(max_workers=args.workers, mp_context=multiprocessing.get_context('spawn')) as pool:
            futures = [pool.submit(compare, job) for job in jobs]
            for future in as_completed(futures):
                state['results'].append(future.result())
                save()
        assert hashlib.sha256(reader.read_bytes()).hexdigest() == reader_hash
        rows = [e for r in state['results'] for e in r['entities']]
        state.update(status='measured_all_seed_geometry_pending_review', finished_at=time.time(),
                     entities_measured=len(rows),
                     max_centroid_delta_m=max(r['hull_centroid_delta_m'] for r in rows),
                     max_aabb_coordinate_delta_m=max(r['aabb_coordinate_delta_max_m'] for r in rows),
                     max_relative_hull_volume_change=max(r['relative_hull_volume_change'] for r in rows),
                     max_source_hull_point_positive_plane_violation_m=max((r.get('source_hull_point_positive_plane_violation_max_m', 0.) for r in rows), default=0.))
        save()
        print(json.dumps({k: v for k, v in state.items() if k != 'results'}))
    except BaseException as exc:
        state.update(status='requires_review', error=f'{type(exc).__name__}: {exc}', finished_at=time.time())
        save()
        raise


if __name__ == '__main__':
    main()

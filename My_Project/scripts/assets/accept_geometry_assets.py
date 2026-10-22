"""Run all-scene native asset comparisons against saved original baselines."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--assets', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--original-validation', type=Path, required=True)
    parser.add_argument('--after', type=Path, help='Wait for an earlier native queue to finish; never overlap its worker')
    args = parser.parse_args()
    assets, out, original = (p.resolve() for p in [args.assets, args.output, args.original_validation])
    assert out.is_relative_to(Path('/data-training/lyt/outputs')) and assets.is_relative_to(ROOT / 'assets')
    read = lambda p: json.loads(p.read_text())
    tasks = read(assets / 'task_catalog.json')['selected_tasks']
    source = read(original / 'remaining_contact_baselines.json')
    assert source['status'] == 'complete' and len(source['results']) == len(tasks) == 34
    assert {r['task'] for r in source['results']} == {t['task_id'] for t in tasks}
    composition = read(out / 'composition_verification.json')
    assert composition['status'] == 'passed_static_composition' and len(composition['tasks']) == 34
    assert sum(t['seed_count'] for t in composition['tasks']) == 544
    state_path = out / 'physical_acceptance.json'
    assert not state_path.exists(), 'preserve earlier native results; use an explicit continuation for a failed queue'
    state = {'status': 'starting', 'pid': os.getpid(), 'started_at': time.time(),
             'results': [], 'contact_comparisons': [], 'original_validation': str(original),
             'expected_optimized_invocations': 34, 'main_asset_paths_changed': False,
             'scope': 'All34 scene native mass, actual rigid-body/robot shape contact properties, fixed source rays/sphere sweeps and passive observations. No task policy or default-asset replacement.'}

    def save():
        temporary = state_path.with_suffix('.tmp')
        temporary.write_text(json.dumps(state, indent=2) + '\n')
        temporary.replace(state_path)

    def gpu():
        while True:
            output = subprocess.check_output(['nvidia-smi', '--query-gpu=index,utilization.gpu,memory.free', '--format=csv,noheader,nounits'], text=True)
            options = [(u, -m, g) for line in output.splitlines() for g, u, m in [map(int, line.split(','))]
                       if g in [1, 2, 3, 4, 6, 7] and u <= 30 and m >= 25000]
            if options:
                return min(options)[2]
            state['status'] = 'waiting_for_light_gpu'
            save()
            time.sleep(15)

    def rows(value):
        assert len(value['contact_offsets_m']) == len(value['rest_offsets_m']) == len(value['material_properties']) == value['shape_count']
        return sorted((c, r, *m) for c, r, m in zip(value['contact_offsets_m'], value['rest_offsets_m'], value['material_properties']))

    save()
    try:
        if args.after:
            while True:
                previous = read(args.after)
                assert previous['status'] != 'requires_review', previous.get('error')
                proc = Path('/proc/' + str(previous['pid']) + '/stat')
                try:
                    live = proc.read_text().rpartition(') ')[2].split()[0] != 'Z'
                except FileNotFoundError:
                    live = False
                if previous['status'] == 'native_asset_checks_complete_pending_review' and not live:
                    assert len(previous['results']) == len(previous['contact_comparisons']) == 34
                    break
                assert live, 'prior native queue exited before all checks completed'
                state.update(status='waiting_for_prior_native_queue', prerequisite_pid=previous['pid'])
                save()
                time.sleep(5)
        for task in tasks:
            name = task['task_id']
            baseline = original / 'native' / name / 'baseline_contact'
            prior = read(baseline / 'report.json')
            assert prior['status'].startswith('passed')
            assert Path(prior['scene']).resolve() == (ROOT / task['source_scene_usd']).resolve()
            destination = out / 'native' / name / 'optimized'
            assert not destination.exists()
            destination.parent.mkdir(parents=True, exist_ok=True)
            command = [sys.executable, '-u', 'scripts/assets/validate_geometry_assets_isaac.py',
                       '--task-file', task['task_file'], '--scene', task['scene_usd'], '--output', str(destination),
                       '--steps', str(prior['steps']), '--headless', '--device', 'cuda:0',
                       '--native-contact-properties', '--reference', str(baseline), '--expected-mass',
                       str(original.parent / 'native_mass/tasks' / (name + '.json'))]
            rays = original.parent / 'v3/native_contact_pairs' / name / 'baseline'
            if (rays / 'collision_scan.json').exists():
                command += ['--collision-scan', '--reference-collision-scan', str(rays)]
            chosen = gpu()
            env = dict(os.environ, CUDA_VISIBLE_DEVICES=str(chosen), OMNI_KIT_ACCEPT_EULA='YES',
                       LD_LIBRARY_PATH=str(Path(sys.executable).resolve().parents[1] / 'lib'),
                       OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1', PXR_WORK_THREAD_LIMIT='8')
            with destination.with_suffix('.log').open('wb') as stream:
                process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=stream, stderr=stream, start_new_session=True)
                state.update(status='running', active={'task': name, 'gpu': chosen, 'pid': process.pid})
                save()
                try:
                    code = process.wait(timeout=600)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()
                    raise
            report = read(destination / 'report.json')
            state['results'].append({'task': name, 'status': report['status'], 'returncode': code,
                                     'report': str(destination / 'report.json')})
            state['active'] = None
            save()
            assert code == 0 and report['status'].startswith('passed'), 'native load failed: ' + name
            assert report['native_mass_roundtrip']['status'] == 'passed', 'native mass changed: ' + name
            assert report.get('collision_scan', {}).get('status') != 'requires_review', 'native collision changed: ' + name
            old, new = read(baseline / 'native_contact_properties.json'), read(destination / 'native_contact_properties.json')
            assert old.keys() == new.keys(), 'native body/articulation catalog changed: ' + name
            comparison = {'task': name, 'status': 'passed', 'bodies': []}
            for entity in old:
                a, b = rows(old[entity]), rows(new[entity])
                comparison['bodies'].append({'entity': entity, 'source_shape_count': len(a),
                                             'optimized_shape_count': len(b), 'exact_property_multiset_equal': a == b})
                if a != b:
                    comparison['status'] = 'requires_review'
            state['contact_comparisons'].append(comparison)
            save()
            print(json.dumps({'task': name, 'status': comparison['status']}), flush=True)
            assert comparison['status'] == 'passed', 'native contact parameters changed: ' + name
        checks = read(original / 'original_source_integrity.json')['checks']
        assert all(hashlib.sha256((ROOT / c['path']).read_bytes()).hexdigest() == c['sha256'] for c in checks)
        state.update(status='native_asset_checks_complete_pending_review', finished_at=time.time())
        save()
    except BaseException as exc:
        state.update(status='requires_review', error=f'{type(exc).__name__}: {exc}', finished_at=time.time())
        save()
        raise


if __name__ == '__main__':
    main()

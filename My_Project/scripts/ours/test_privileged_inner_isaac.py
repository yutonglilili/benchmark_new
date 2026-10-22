#!/usr/bin/env python3
"""Real Ours resident/privilege isolation smoke, not a door-success experiment."""
import argparse
import ctypes
import hashlib
import json
import os
import shutil
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--gpu', type=int, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    from robolab.benchmark.storage import output_path, prepare_storage
    output = output_path(args.output); output.mkdir(parents=True, exist_ok=False)
    snapshots = {}
    for path in (ROOT/'policies/ours').rglob('*.py'):
        relative = path.relative_to(ROOT)
        saved = output/'source'/relative
        saved.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, saved)
        snapshots[str(relative)] = hashlib.sha256(path.read_bytes()).hexdigest()
    source_package = output/'source/policies/ours'
    import policies.ours as ours_package
    ours_package.__path__ = [str(source_package)]
    cpp = Path(sys.prefix)/'lib/libstdc++.so.6'
    if cpp.exists(): ctypes.CDLL(str(cpp), mode=ctypes.RTLD_GLOBAL)
    from robolab.benchmark.unified import resolve, environment
    from policies.ours.artifacts import seal_bundle, write_json, collect_cases
    from policies.ours.config import resolve_method
    from policies.ours.simulation import OursTrialExecutor
    from policies.ours.inner.evidence import attach
    from policies.ours.inner.snapshot import SnapshotScene
    from policies.ours.inner.evaluate import FactualEvaluator
    from policies.ours.registry import tool_view
    from policies.ours.offline import OfflineRunner
    from robolab.benchmark.readonly_evidence import bind_task_tmp
    config = resolve(ROOT/'configs/benchmark/default.yaml', 'ours', tasks=['task_31_open_doorA1'], gpus=[[args.gpu]])
    config['runtime'].update(workers_per_task=1, evaluation_mode='diagnostic', record_video=False)
    config['services']['config'] = 'configs/agent_tools/services_remote_models.yaml'
    config['ours'] = resolve_method({'inner_mode': 'privileged'})
    config['runtime']['execution_seconds']['single_skill'] = 180
    # Keep public tool contracts, avoid starting or health-checking perception services.
    task = dict(config['selected_tasks'][0])
    original = ROOT/task['task_file']
    source = original.read_text()
    start, end = source.index('    agent_tools = ('), source.index('    robot_profile =')
    source = source[:start] + '    agent_tools = ("lift2.get_current_eef_pose@1", "lift2.move_hand@1", "lift2.get_current_joint_positions@1")\n' + source[end:]
    task_copy = output/'task'/original.name
    task_copy.parent.mkdir(); task_copy.write_text(source)
    task['task_file'] = str(task_copy)
    os.environ.update(prepare_storage(environment(config, output)))
    os.environ['LYT_NAVIGATION_MAP_CACHE_DIR'] = str(output/'navigation_cache')
    workspace = output/'actors/actor/workspace'
    for name in ('inputs','outputs','evidence'): (workspace/name).mkdir(parents=True)
    (workspace/'inputs/teacher_secret.txt').write_text('TEACHER_MUST_NOT_DEPLOY')
    scratch = output/'tmp'; bind_task_tmp(workspace, scratch)
    protected = [ROOT/'robolab/benchmark/policy_execution.py', ROOT/'robolab/benchmark/aspire_execution.py',
                 ROOT/'policies/aspire_family/persistent_evaluate.py', original]
    before = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
    bundles = {}
    policy = '''import numpy as np
from runtime import call_tool
from pathlib import Path
assert not (Path('inputs')/'teacher_secret.txt').exists()
assert not (Path('inputs')/'privileged_api.py').exists()
position, orientation = get_current_eef_pose(arm=0)
result = call_tool('t001', {'start': position}, call_site_id='motion')
print('PUBLIC_TARGET', result)
print('PUBLIC_MOTION', move_hand((result[-1], orientation), arm=0, allow_lift=False))
position, orientation = get_current_eef_pose(arm=0)
call_tool('t001', {'start': position}, call_site_id='motion')
RESULT = False
'''
    for version, step in [('baseline', .005), ('candidate', .01)]:
        package = workspace/'outputs'/version
        (package/'tools').mkdir(parents=True); (package/'contracts').mkdir()
        (package/'policy.py').write_text(policy)
        (package/'tools/t001.py').write_text(f'import numpy as np\ndef run(inputs):\n    p = np.asarray(inputs["start"])\n    return np.stack([p, p + np.array([0.,0.,{step}])])\n')
        write_json(package/'registry.json', {'tools': {'t001': {'name':'trajectory','origin':'policy:motion', 'call_sites':['motion']}}})
        write_json(package/'contracts/t001.json', {'name':'trajectory','purpose':'public TCP target', 'replayable':True,
                    'output_schema':{'type':'array','shape':[2,3],'finite':True}})
        bundles[version] = seal_bundle(package, output/'bundles'/version, config['ours'])
    executor = OursTrialExecutor(config, task, [args.gpu], task_tmp=scratch, workspace=workspace, source_snapshot=source_package)
    bounds = [[-2., -7., .5], [-1., -5., 2.]]
    executor.fact_queries = [{'method':'get_collision_geometry','args':[bounds],'kwargs':{'detail':'bounds'}}]
    began = time.monotonic()
    report = {'scope':'real resident capture and candidate public execution; no task-success claim',
              'status':'running', 'checks':[], 'source_sha256':snapshots}
    try:
        summary = executor.evaluate({v: Path(b['code']) for v,b in bundles.items()}, [1], output/'executions', 'ours_development', media=False)
        report['trials'] = [{k:r[k] for k in ('candidate','complete','execution_success_count','success_count')} for r in summary['candidates']]
        assert all(r['complete'] and r['execution_success_count'] == 1 for r in summary['candidates']), report['trials']
        report['checks'].append('both_public_policies_executed')
        baseline = next(r for r in summary['candidates'] if r['candidate']=='baseline')
        cases, executions = collect_cases({'candidates':[baseline]}, bundles['baseline'], workspace,
            task['task_id'], config['ours'], execution_tmp=scratch)
        trials = {e['id']: baseline['trials'][0] for e in executions}
        attach(cases, executions, trials)
        report['case_count'] = len(cases)
        report['privileged_statuses'] = [c.get('privileged_status') for c in cases]
        assert len(cases) == 2 and all(c.get('privileged_status') == 'captured' for c in cases), report
        report['checks'].append('nonce_and_call_id_joined_to_real_facts')
        for c in cases:
            scene = SnapshotScene(c['privileged'])
            assert scene.get_pose('door').source != 'controlled_fixture'
            joints = [q['args'][0] for q in c['privileged']['before']['queries'] if q['method']=='get_joint_axis' and q['status']=='ok']
            assert joints
            scene.get_joint_axis(joints[0])
            scene.get_collision_geometry(bounds, detail='bounds')
            terminal = SnapshotScene(c['privileged'], phase='terminal')
            terminal.get_pose('door')
            queries = c['privileged']['before']['queries']
            assert any(q['method']=='get_joint_position' and q['status']=='unavailable' for q in queries)
        report['checks'].append('native_pose_axis_and_explicit_unavailable_joint_state')
        report['checks'].append('targeted_extra_query_and_fresh_terminal_state')
        report['queries'] = [{'method':q['method'],'status':q['status'],'code':q.get('code')} for q in cases[0]['privileged']['before']['queries']]
        diagnostics = FactualEvaluator(OfflineRunner(config['ours'])).evaluate(
            tool_view(bundles['baseline'], task['task_id'], 't001'), tool_view(bundles['candidate'], task['task_id'], 't001'),
            {'cases':cases,'executions':executions}, [{'kind':'trajectory','name':'arc','joint':joints[0],
                'output_path':[],'start_input_path':['start']}], output/'offline/report.json')
        assert diagnostics['candidate_valid_count'] == 2 and not diagnostics['hard_errors'] and not diagnostics['tool_errors']
        assert all(row['diagnostics'] for row in diagnostics['rows']), diagnostics
        report['checks'].append('isolated_candidate_replay_with_real_asset_diagnostics')
        assert before == {str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
        report['checks'].append('shared_sources_unchanged')
        report['status'] = 'passed'
    except Exception as exc:
        report.update(status='failed',error=f'{type(exc).__name__}: {exc}')
        raise
    finally:
        executor.close()
        report['wall_seconds'] = time.monotonic() - began
        write_json(output/'report.json', report)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

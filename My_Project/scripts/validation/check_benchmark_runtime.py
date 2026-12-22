"""CPU regressions for the shared evaluation hot paths. No services or Kit."""
import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from robolab.agent_tools.context import ToolContext
from robolab.agent_tools.contracts import definition
from robolab.agent_tools.registry import ToolRegistry
from robolab.benchmark import storage
from robolab.core.navigation.agent_tool import runtime_map as maps
from robolab.core.runtime.isaac_lift2 import IsaacLift2Runtime


class RuntimeChecks(unittest.TestCase):
    def test_aspire_task_keeps_skill_snapshot_across_turns_and_resume(self):
        from robolab.benchmark.aspire import AspireCampaign, promotion
        from robolab.benchmark.unified import resolve
        config = resolve(ROOT / 'configs/benchmark/aspire10_combo_deepseek_v4_1_flash_20261112.yaml',
                         'aspire', tasks=['combo_25', 'combo_26'])
        self.assertIs(config['aspire']['independent_fix'], True)
        a, b = config['selected_tasks']
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = AspireCampaign(config, root)
            workspace = run.workspace(a, 'evo')
            first = run.refresh_inputs(a, workspace)
            turn = workspace.parent / 'turn_001'
            turn.mkdir()
            (turn / 'input-manifest.json').write_text(json.dumps(first))
            self.assertEqual({p.name for p in (workspace/'inputs/research').iterdir()},
                             {'trace-diagnosis.md'})
            self.assertTrue(all(len(p.read_text().splitlines()) == 1
                                for p in (workspace/'inputs/skills').glob('*.md')))
            promotion.begin_promotion(root, suite='lift2', task='combo_27', stage='evo')
            (run.skills / 'grasp.md').write_text('# Updated snapshot\n')
            promotion.finish_promotion(root, suite='lift2', task='combo_27', stage='evo', reason='test')
            promotion.verify_promotion(root, suite='lift2', task='combo_27', stage='evo')
            promotion.publish_library(root)
            self.assertEqual(first, run.refresh_inputs(a, workspace))
            (workspace / 'inputs/skills').unlink()
            resumed = AspireCampaign(config, root)
            self.assertEqual(first, resumed.refresh_inputs(a, resumed.workspace(a, 'evo')))
            next_task = resumed.refresh_inputs(b, resumed.workspace(b, 'evo'))
            self.assertNotEqual(first['skill_version'], next_task['skill_version'])
            self.assertNotIn('Updated snapshot', (workspace / 'inputs/skills/grasp.md').read_text())
            (workspace / 'inputs/skills').unlink()
            (workspace / 'inputs/skills').symlink_to(root / 'skill-library/published')
            self.assertEqual(first, resumed.refresh_inputs(a, resumed.workspace(a, 'evo')))
            original = workspace / 'inputs/skills/grasp.md'
            original.chmod(0o644)
            original.write_text('# Corrupted snapshot\n')
            with self.assertRaisesRegex(ValueError, 'snapshot contents changed'):
                resumed.refresh_inputs(a, workspace)

    def test_aspire_parents_are_previous_generation_only(self):
        from robolab.benchmark.aspire import evo_parents
        def row(score, progress):
            return dict(success_rate=score, mean_progress_score=progress)
        old = dict(candidates=[row(1., 1.)])
        a, b, c, d = row(.4, .4), row(.3, .6), row(.3, .5), row(.1, .9)
        self.assertEqual(evo_parents([]), [])
        self.assertEqual(evo_parents([old, dict(candidates=[d, c, b, a])]), [a, b, c])

    def test_aspire_final_generation_and_historical_a_gate(self):
        from robolab.benchmark.aspire import select_evo
        with TemporaryDirectory() as tmp:
            fix = Path(tmp) / 'fix.py'
            fix.write_text('pass')
            def row(name, score, path):
                return dict(candidate='candidate_' + name, success_rate=score,
                            mean_progress_score=score, code_path=str(path),
                            code_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            early, late = Path(tmp) / 'early.py', Path(tmp) / 'late.py'
            early.write_text('# early')
            late.write_text('# late')
            generations = [dict(candidates=[row('A', .2, fix), row('B', .9, early)]),
                           dict(candidates=[row('A', .4, early), row('B', .6, late)])]
            self.assertEqual(select_evo(generations, fix)[0], late)
            generations[-1]['candidates'][0] = row('A', .9, early)
            self.assertEqual(select_evo(generations, fix)[0], fix)

    def test_validation_success_then_progress(self):
        from robolab.benchmark.evaluation_selection import select_validation_winner
        rows = [dict(candidate=name, complete=True, missing_seeds=[], success_rate=.5,
                     mean_progress_score=progress) for name, progress in [('fix', .8), ('evo', .6)]]
        results = dict(candidates=rows)
        self.assertEqual(select_validation_winner(results, 'fix', 'evo')['winner'], 'fix')
        rows[1]['success_rate'] = .6
        self.assertEqual(select_validation_winner(results, 'fix', 'evo')['winner'], 'evo')
        rows[1]['success_rate'] = .5
        rows[1]['mean_progress_score'] = .8
        self.assertEqual(select_validation_winner(results, 'fix', 'evo')['winner'], 'evo')
        rows[1]['mean_progress_score'] = .9
        self.assertEqual(select_validation_winner(results, 'fix', 'evo')['winner'], 'evo')
        del rows[1]['mean_progress_score']
        with self.assertRaises(RuntimeError):
            select_validation_winner(results, 'fix', 'evo')

    def test_ours_validation_progress_selects_only_heldout_program(self):
        from policies.ours.tool_pool.services import TaskServices
        from robolab.benchmark.aspire_execution import summarize
        calls = []
        def evaluate(native, bundles, manifest, seeds, output, phase, **kwargs):
            calls.append((phase, sorted(bundles)))
            candidates = []
            for pid in bundles:
                trials = [dict(status='complete', instance_id=seed, execution_success=True,
                               execution_wall_seconds=1., task_completed=False,
                               progress={'score': .75 if pid == 'fix' else .25}) for seed in seeds]
                candidates.append(dict(summarize(trials, seeds, combo_task=True), candidate=pid))
            return dict(candidates=candidates)
        with TemporaryDirectory() as tmp, patch(
                'policies.ours.tool_pool.evaluation.evaluate_programs', side_effect=evaluate):
            root = Path(tmp)
            service = SimpleNamespace(root=root, manifest={}, native=SimpleNamespace(gpus=[1]),
                cache=SimpleNamespace(resume=False), method={'protocol_id':'test'},
                task={'task_id':'combo_25'}, config={'model':{'name':'test'},
                'seeds':{'validation':[13,14], 'evaluation':[25,26]}})
            programs = [dict(program_id=k, program_hash=k, code=str(root/k)) for k in ('fix', 'evo')]
            outcome = TaskServices.evaluate_frozen(service, *programs, {})
            self.assertEqual(calls, [('ours_validation', ['evo','fix']), ('ours_heldout', ['fix'])])
            report = outcome['evaluation']
            self.assertEqual(report['winner'], 'fix')
            self.assertEqual(report['selection_scores']['fix'], [0., .75])
            self.assertEqual(report['selection_score_fields'], ['task_success_rate','mean_progress_score'])
            self.assertEqual(report['heldout_not_evaluated'], ['evo'])
            self.assertEqual(json.loads((root/'final/selection.json').read_text())['winner'], 'fix')
            self.assertEqual(TaskServices.evaluate_frozen(service, *programs, {}), outcome)
            self.assertEqual(len(calls), 2)

    def test_aspire_success_before_progress(self):
        from concurrent.futures import ThreadPoolExecutor
        from robolab.benchmark.aspire import select_evo
        from robolab.benchmark.aspire_execution import TrialExecutor
        from robolab.benchmark.aspire_reports import compare_methods
        from robolab.benchmark.evaluation_selection import policy_rank, select_validation_winner
        with TemporaryDirectory() as tmp, ThreadPoolExecutor(4) as pool:
            root = Path(tmp)
            codes = {f'candidate_{k}': root / k for k in 'ABC'}
            for path in codes.values():
                path.write_text('# ' + path.name)
            def run(code, seed, *args):
                passed = seed <= (6 if code.name == 'A' else 9)
                progress = 1. if passed else {'A': .85, 'B': .1, 'C': .2}[code.name]
                return dict(status='complete', execution_success=True, instance_id=seed,
                            task_completed=passed, progress={'score': progress})
            fake = SimpleNamespace(pool=pool, _run=run, task=dict(task_file='combo_skill_tasks/task.py'))
            seeds = list(range(1, 13))
            result = TrialExecutor.evaluate(fake, codes, seeds, root / 'eval', 'aspire_evosearch_development')
            c, b, a = result['candidates']
            self.assertEqual([r['candidate'] for r in (c, b, a)], ['candidate_C', 'candidate_B', 'candidate_A'])
            self.assertGreater(a['mean_progress_score'], c['mean_progress_score'])
            self.assertGreater(policy_rank(b), policy_rank(a))
            self.assertGreater(policy_rank(c), policy_rank(b))
            for timeout in (False, True):
                selected, info = select_evo([result], codes['candidate_A'], use_best_completed=timeout)
                self.assertEqual(selected, codes['candidate_C'])
                self.assertEqual(info['cross_generation_best_rate'], .75)
            for left, right, expected in [(a,b,'evo'), (c,a,'fix'), (c,b,'fix'), (b,c,'evo'), (b,b,'evo')]:
                validation = {'candidates': [dict(left,candidate='fix'), dict(right,candidate='evo')]}
                report = compare_methods(left, right, validation, expected_validation_seeds=seeds)
                self.assertEqual(report['winner'], expected)
                self.assertEqual(report['selection_score_fields'], ['task_success_rate', 'mean_progress_score'])
            with self.assertRaises(RuntimeError):
                select_validation_winner({'candidates': [dict(b,candidate='fix'),
                    dict(a,candidate='evo',mean_progress_score=None)]}, 'fix', 'evo')

    def test_independent_fix_blocks_early_evo_on_resume(self):
        from robolab.benchmark.aspire import AspireCampaign
        from robolab.benchmark.unified import resolve
        config = resolve(ROOT / 'configs/benchmark/aspire24_single_skill_deepseek_v4_1_flash_20261110.yaml',
                         'aspire', tasks=['task_01', 'task_02'])
        self.assertIs(config['aspire']['independent_fix'], True)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            campaign = AspireCampaign(config, root, executor_type=Mock())
            campaign.phases = ('evo',)
            campaign.evo = Mock()
            (root / 'state.json').write_text(json.dumps({'tasks': {
                'task_01': {'fix': 'complete'}, 'task_02': {'fix': 'failed'}}}))
            self.assertEqual(campaign.run(task_ids=['task_01']), 1)
            campaign.evo.assert_not_called()
            campaign.executor_type.assert_not_called()

    def test_startup_timeout_only_retries_before_policy(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        from robolab.benchmark.aspire_execution import TrialExecutor
        with TemporaryDirectory() as tmp, ThreadPoolExecutor(1) as pool:
            root = Path(tmp)
            code = root / 'code.py'
            code.write_text('pass')
            timeout = dict(status='infrastructure_error', error='ResidentInfrastructureTimeout: timeout')
            ok = dict(status='complete', task_completed=True, execution_success=True, instance_id=1)
            run = Mock(side_effect=[dict(timeout, failure_phase='startup'), ok,
                                    dict(timeout, failure_phase='execution')])
            obj = SimpleNamespace(pool=pool, _run=run, cancelled=Event(), task=dict(task_file='single'))
            result = TrialExecutor.evaluate(obj, {'fix': code}, [1, 2], root, 'aspire_validation')
            self.assertEqual([c.args[1] for c in run.call_args_list], [1, 1, 2])
            self.assertEqual(result['candidates'][0]['missing_seeds'], [2])

    def test_evo_stops_before_submitting_next_candidate(self):
        from concurrent.futures import ThreadPoolExecutor
        from robolab.benchmark.aspire_execution import TrialExecutor
        with TemporaryDirectory() as tmp, ThreadPoolExecutor(4) as pool:
            root = Path(tmp)
            codes = {k: root / k for k in 'ABC'}
            for path in codes.values():
                path.write_text('pass')
            calls = []
            def run(code, seed, *args):
                calls.append(code.name)
                return dict(status='complete', execution_success=True, instance_id=seed,
                            task_completed=code.name != 'A' or seed != 12)
            obj = SimpleNamespace(pool=pool, _run=run, task=dict(task_file='single'))
            for step in (1, 2):
                calls.clear()
                result = TrialExecutor.evaluate(obj, codes, list(range(1,13)), root / 'eval',
                                                'aspire_evosearch_development')
                self.assertEqual(calls, ['A']*12 + ['B']*12)
                self.assertEqual(result['skipped_candidates'], ['C'])
                self.assertEqual(result['best_candidate'], 'B')
            calls.clear()
            TrialExecutor.evaluate(obj, codes, list(range(1,13)), root / 'validation', 'aspire_validation')
            self.assertEqual(len(calls), 36)

    def test_truncated_fix_continues_once_with_remaining_time(self):
        self._check_truncated_turn('fix', 'shared_repair_1')

    def test_truncated_evo_continues_once_with_remaining_time(self):
        self._check_truncated_turn('evo', 'iter_00')

    def _check_truncated_turn(self, role, stage):
        from robolab.benchmark import agent_session as module
        with TemporaryDirectory() as tmp:
            agent = module.AgentSession(dict(name='deepseek-flash', provider='codex_cli',
                reasoning_effort='low'), Path(tmp), Path(tmp), role=role)
            policy = dict(time_budget=dict(stage_seconds=3000))
            error = dict(terminal_reason='cli_error', time_budget=dict(remaining_seconds=517),
                         result='Incomplete response returned, reason: max_output_tokens')
            with patch.object(module, 'run_model_agent', return_value=(1, error)) as call:
                with self.assertRaisesRegex(RuntimeError, 'max_output_tokens'):
                    agent.run(stage, 'fix', request_policy=policy)
                self.assertEqual(call.call_count, 2)
                first, second = [c.kwargs for c in call.call_args_list]
                self.assertEqual(first['session_id'], second['session_id'])
                self.assertAlmostEqual(first['request_policy']['deadline_at'] -
                    second['request_policy']['deadline_at'], 2483, delta=2)
                self.assertEqual(len(agent.state['stages'][stage]['responses']), 2)

    def test_mps_late_exit_requires_verified_owners_and_empty_pipe(self):
        from robolab.benchmark import cuda_mps as mps
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            jobs = Mock()
            jobs.directory.return_value = root
            owners = [dict(pid=i, started='1', boot_id='boot') for i in (1, 2)]
            state = dict(state='terminal', result=dict(job_id='job', request_identity='binding',
                stop_scope='subreaper_owned_descendants_v2', process_tree_stopped=False,
                inspection_errors=[], process_owners=owners))
            def confirmed():
                return mps._confirmed_stop({}, jobs, 'job', 'binding', state)
            self.assertFalse(confirmed())
            mps._json(root / 'worker.json', dict(owner=owners[0]))
            mps._json(root / 'supervisor_reaped.json', dict(owner=owners[1], job_id='job'))
            with (patch.object(mps, '_process_identity', return_value=owners[0]) as identity,
                  patch.object(mps, '_external_controllers', return_value=[3]) as scan):
                self.assertFalse(confirmed())
                identity.return_value = None
                self.assertFalse(confirmed())
                scan.return_value = []
                self.assertTrue(confirmed())
                self.assertTrue((root / 'late-exit.json').exists())
                state['result']['inspection_errors'] = ['unreadable']
                self.assertFalse(confirmed())

    def test_aspire_fix_uses_only_full_cohort_revisions(self):
        from robolab.benchmark.aspire import AspireCampaign
        from robolab.benchmark.aspire_execution import summarize
        from robolab.benchmark.unified import resolve

        config = resolve(ROOT / 'configs/benchmark/aspire24_single_skill_deepseek_v4_1_flash_20261110.yaml',
                         'aspire', tasks=['task_01'])
        seeds = config['seeds']['development']
        self.assertEqual(config['aspire']['fix_rounds'], 2)
        for success_at, rounds in ((None, 2), ('initial', 0), ('round_01', 1), ('round_02', 2), ('seven', 2)):
            with self.subTest(success_at=success_at), TemporaryDirectory() as tmp:
                workspace = Path(tmp) / 'workspace'
                (workspace / 'inputs').mkdir(parents=True)
                (workspace / 'outputs').mkdir()
                stages, evaluations = [], []

                def run(stage, templates, facts):
                    stages.append(stage)
                    if 'output' in facts:
                        (workspace / facts['output']).write_text(f'# {stage}\n')
                    return {}

                def evaluate(executor, codes, cohort, destination, workspace, name, **kwargs):
                    self.assertLess(len(evaluations), 2 + rounds)
                    self.assertEqual(cohort, [1] if name == 'scene' else seeds)
                    evaluations.append((name, cohort))
                    passed = 8 if name == success_at else 7 if success_at == 'seven' else 0
                    trials = [dict(instance_id=s, status='complete', task_completed=s <= passed,
                                   execution_success=name == 'scene' or passed > 0) for s in cohort]
                    row = summarize(trials, cohort)
                    row['code_path'] = str(next(iter(codes.values())))
                    return {'candidates': [row]}, {'results': f'inputs/{name}.json'}

                campaign = SimpleNamespace(root=Path(tmp), config=config, seeds={'development': seeds},
                    workspace=Mock(return_value=workspace), actor=Mock(return_value=SimpleNamespace(run=run)),
                    evaluate_public=evaluate, promote=Mock())
                AspireCampaign.fix(campaign, {'task_id': 'task_01'}, Mock())
                revisions = range(1, rounds + 1)
                self.assertEqual(stages, ['initial', *[f'shared_repair_{i}' for i in revisions]])
                campaign.promote.assert_not_called()
                self.assertEqual(evaluations, [('scene', [1]), ('initial', seeds)] +
                                 [(f'round_{i:02d}', seeds) for i in revisions])

    def test_evo_one_shot_diagnostics(self):
        import subprocess
        from robolab.benchmark.aspire import ReplayService

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            workspace = root / 'workspace'
            for name in ('inputs', 'outputs', 'evidence'):
                (workspace / name).mkdir(parents=True)
            candidate = root / 'evaluated.py'
            candidate.write_text('move_hand()')
            probe = root / 'probe.py'
            probe.write_text('print(get_env_observation())')
            executions = []

            def evaluate(codes, seeds, output, phase, *, media, diagnostic):
                executions.append((codes['replay'], seeds, diagnostic))
                trial = output / 'trial_01_sandboxrc_0_reward_1.000_taskcompleted_1'
                trial.mkdir(parents=True)
                (trial / 'trace.json').write_text('[]')
                (trial / 'summary.txt').write_text('Reward: 1.0')
                (output / 'stdout.txt').write_text('public observation')
                return {'candidates': [dict(complete=True, execution_success_count=1)]}

            service = ReplayService(SimpleNamespace(evaluate=evaluate), workspace, root, [1, 2],
                                    phase='aspire_evosearch_development')
            def cli(*args):
                return subprocess.run([sys.executable, 'inputs/replay.py', *args],
                                      cwd=workspace, capture_output=True, text=True, timeout=5)

            def research(*args):
                for flag in ('--interactive', '--session', '--close', '--code'):
                    self.assertNotEqual(cli('--seed', '1', flag).returncode, 0)
                for extra in ({'inspection': 'pass'}, {'session': 'old'}, {'close': True},
                              {'candidate': 'iter_00/candidate_A'}, {'source': 'move_hand()'}):
                    with self.assertRaises(ValueError):
                        service.replay({'seed': 1, 'probe': 'pass', **extra})
                for seed in ('13', '25'):
                    self.assertNotEqual(cli('--probe', str(probe), '--seed', seed).returncode, 0)
                key = 'iter_00/candidate_A'
                self.assertNotEqual(cli('--candidate', key, '--seed', '1').returncode, 0)
                self.assertFalse(executions)
                service.candidates[key] = candidate
                for flag, value in (('--probe', str(probe)), ('--candidate', key)):
                    result = cli(flag, value, '--seed', '2')
                    self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
                    reply = json.loads(result.stdout)
                    self.assertEqual(set(reply), {'ok', 'evidence'})
                    visible = workspace / reply['evidence']
                    self.assertEqual((visible / 'stdout.txt').read_text(), 'public observation')
                    self.assertTrue((visible / 'trial_01/trace.json').is_file())
                    self.assertFalse(list(visible.rglob('summary.txt')))
                    self.assertFalse(list(visible.rglob('*reward*')))

            try:
                service.run_stage(SimpleNamespace(run=research), 'iter_01', [], {})
                self.assertEqual(executions[0][0].read_text(), probe.read_text())
                self.assertEqual(executions[0][1:], ([2], 'probe'))
                self.assertEqual(executions[1], (candidate, [2], 'replay'))
                with self.assertRaises(PermissionError):
                    service.replay({'seed': 1, 'probe': 'pass'})
            finally:
                service.close()

    def test_evo_probe_tools(self):
        with patch.object(sys, 'path', [str(ROOT / 'policies/ASPIRE'), *sys.path]):
            from aspire.sim.cap.integrations.lift2.control import Lift2ToolPoolApi
        api = Lift2ToolPoolApi.__new__(Lift2ToolPoolApi)
        api._env = SimpleNamespace(observation_only=True)
        names = ('get_env_observation', 'get_object_pose', 'get_robot_relative_eef_pose',
                 'move_hand', 'navigate_relative', 'open_gripper', 'get_robot_position', 'future_tool')
        api._pool = SimpleNamespace(functions=lambda: dict.fromkeys(names))
        self.assertEqual(set(api.functions()), set(names[:3]))
        api._env.observation_only = False
        self.assertEqual(set(api.functions()), set(names))

    def test_shared_warp_cache(self):
        a, b = [storage.storage_environment(ROOT / name) for name in ("a", "b")]
        self.assertEqual(a["WARP_CACHE_PATH"], b["WARP_CACHE_PATH"])
        self.assertTrue(Path(a["WARP_CACHE_PATH"]).is_relative_to(storage.RUNTIME_ROOT))
        self.assertNotEqual(a["ROBOLAB_KIT_PORTABLE_ROOT"], b["ROBOLAB_KIT_PORTABLE_ROOT"])

    def test_private_kit_slots(self):
        with TemporaryDirectory() as directory, patch.object(storage, 'OUTPUT_ROOT', Path(directory)):
            root = Path(directory)
            source = root / 'kit_5.0_rtx_20261218'
            source.mkdir()
            (source / 'index').write_bytes(b'warm')
            first, a = storage.acquire_kit_cache(root)
            second, b = storage.acquire_kit_cache(root)
            with a, b:
                self.assertNotEqual(first, second)
                (Path(first) / 'cache/index').write_bytes(b'private')
                self.assertEqual((Path(second) / 'cache/index').read_bytes(), b'warm')
                self.assertEqual((source / 'index').read_bytes(), b'warm')
            new, lease = storage.acquire_kit_cache(root)
            with lease:
                self.assertEqual(first, new)
                self.assertEqual((Path(new) / 'cache/index').read_bytes(), b'private')

    def test_published_cache(self):
        with TemporaryDirectory() as directory, patch.object(maps, 'collect_obstacle_records') as cold:
            root = Path(directory)
            scene = root / 'test.usda'
            scene.write_text('#usda 1.0')
            cfg = maps.RuntimeNavigationMapConfig(static_seed_cache_dir=directory,
                persistent_cache_dir=str(root / 'local'), include_scene_entities=False)
            build = cfg.to_build_config(str(scene))
            key = maps._runtime_cache_key(str(scene), build, cfg)
            grid = root / f'navigation_{key}.npz'
            records = grid.with_suffix('.json')
            data = [maps._classify_record('wall', '/wall', (0, 0, 0), (1, 2, 1), build)]
            maps.build_navigation_grid_from_records(data, build, metadata=dict(
                cache_key=key, cache_schema_version=maps.RUNTIME_CACHE_SCHEMA_VERSION)).save(grid)
            maps._write_records_atomic(records, data)
            (root / 'static_seed_manifest.json').write_text(json.dumps(dict(
                cache_schema_version=maps.RUNTIME_CACHE_SCHEMA_VERSION,
                file_sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (records, grid)})))
            result, _ = maps.build_runtime_navigation_map(None, config=cfg, scene=str(scene))
            self.assertEqual(result.metadata['navigation_cache']['static_seed_status'], 'hit')
            records.write_text('[]')
            with self.assertRaises(ValueError):
                maps.build_runtime_navigation_map(None, config=cfg, scene=str(scene))
            scene.write_text('#usda 1.0\n')
            with self.assertRaises(ValueError):
                maps.build_runtime_navigation_map(None, config=cfg, scene=str(scene))
            cold.assert_not_called()
            self.assertFalse((root / 'local').exists())

    def test_evidence_and_read_only_state(self):
        def get_robot_position(ctx):
            callback = getattr(ctx.motion, '_agent_evidence_phase_callback', None)
            if callback:
                callback('unused_phase', {})
            return 123

        name = 'lift2.get_robot_position@1'
        registry = ToolRegistry([definition(name, get_robot_position, summary='test', conformance_ref='test')])
        for enabled in (False, True):
            with TemporaryDirectory() as directory, patch('robolab.agent_tools.registry.state_snapshot', return_value={}) as snapshot:
                ctx = ToolContext(*[SimpleNamespace() for _ in range(6)], diagnostic_level='fast',
                                  diagnostic_output_dir=Path(directory), record_agent_evidence=enabled)
                pool = registry.bind([name], ctx)
                pool.begin_episode()
                self.assertEqual(pool.invoke(name, {}), 123)
                self.assertEqual(snapshot.call_count, int(enabled))
                self.assertEqual((Path(directory) / 'agent_evidence/evidence-index.jsonl').exists(), enabled)

    @patch.dict(os.environ, ROBOLAB_BENCHMARK_ENTRY='1')
    def test_motion_cadence_and_restoration(self):
        b = object.__new__(IsaacLift2Runtime)
        b._torch = torch
        b._sim_step_count = b._base_motion_render_depth = 0
        b._base_motion_video_stride = 6
        b._base_motion_camera_period_s = .4
        b._termination_callback = None
        b._head_video_captures = {}
        b.evaluation_mode = 'fast'
        camera = SimpleNamespace(cfg=SimpleNamespace(data_types=['rgb'], update_period=.1))
        contact = SimpleNamespace(cfg=SimpleNamespace(update_period=0.))
        b.env = SimpleNamespace(sim=SimpleNamespace(render=Mock(), has_gui=lambda: False),
            scene=SimpleNamespace(sensors=dict(camera=camera, contact=contact)),
            cfg=SimpleNamespace(sim=SimpleNamespace(render_interval=16)))
        b._record_frame = Mock()
        b._tool_times = dict(sim_steps=0, env_step_s=0., frame_capture_s=0.)
        for enabled in (False, True):
            b._record_frames = enabled
            b._begin_base_motion_camera_throttle()
            self.assertEqual(camera.cfg.update_period, .4)
            self.assertEqual(contact.cfg.update_period, 0.)
            for _ in range(7):
                b._update_step_result((None, torch.tensor([.5]), torch.tensor([False]), torch.tensor([False]), {}))
            b._end_base_motion_camera_throttle()
            self.assertEqual(b.env.cfg.sim.render_interval, 16)
            self.assertEqual(camera.cfg.update_period, .1)
            self.assertEqual(b._record_frame.call_count, 2 if enabled else 0)
            self.assertEqual(b.env.sim.render.call_count, 2 if enabled else 0)
            self.assertEqual(b._last_reward, .5)

    def test_direct_gripper_commands(self):
        b = object.__new__(IsaacLift2Runtime)
        b._action = torch.zeros((1, 2))
        b._last_terminated = b._last_truncated = False
        b._gripper_opening_fraction_command = {0: 1., 1: 1.}
        drive = SimpleNamespace(velocity_limit_sim=.05)
        robot = SimpleNamespace(actuators={"left_gripper": drive, "right_gripper": drive})
        b.env = SimpleNamespace(cfg=SimpleNamespace(scene=SimpleNamespace(robot=robot)))
        b.get_sim_step_dt = lambda: 1/15
        b.schema = SimpleNamespace(gripper_term=lambda arm: arm)
        b._term_slice = lambda arm, width: 0 if arm == "left" else 1
        steps = []
        b._step_once = lambda: steps.append(b._action.tolist()[0])
        b._gripper_joint_positions = lambda arm: np.full(2, b._gripper_opening_fraction_command[arm] * .044)
        for arm in (0, 1):
            steps.clear()
            self.assertTrue(b.command_gripper(arm, 0.))
            self.assertEqual(steps, [[1 - arm, arm]] * 3)
            self.assertTrue(b.command_gripper(arm, 1.))
            self.assertEqual(steps[3:], [[0, 0]] * 3)
        b._gripper_joint_positions = lambda arm: np.full(2, .02)
        self.assertTrue(b.command_gripper(0, 0., max_steps=6))
        self.assertEqual(b._gripper_opening_fraction_command[0], 0.)
        self.assertEqual(b._action[0, 0].item(), 1.)
        self.assertFalse(b.command_gripper(0, 1., max_steps=6))
        for speed, expected in ((.05,30), (.015,72)):
            drive.velocity_limit_sim = speed
            steps.clear()
            self.assertFalse(b.command_gripper(0, 1.))
            self.assertEqual(len(steps), expected)
        b._last_truncated = True
        self.assertFalse(b.command_gripper(0, 0.))

    def test_grasp_motion_outcome(self):
        from robolab.core.capabilities import Lift2ToolCapabilities
        runtime = SimpleNamespace(command_gripper=Mock(return_value=True), get_sim_step_dt=lambda: 1/15)
        cap = Lift2ToolCapabilities(runtime)
        cap.move_hand = Mock(return_value=True)
        cap._arm_ik_motion = Mock(return_value=True)
        cap.lift_arm = Mock(return_value=True)
        pose = (np.array([.1, .2, .3]), np.array([0., 0., 0., 1.]))
        self.assertIs(cap.grasp_object(pose, pregrasp_pose=pose), True)
        self.assertEqual([call.args for call in runtime.command_gripper.call_args_list],
                         [(0, 1.), (0, 0.)])
        cap.lift_arm.return_value = False
        self.assertIs(cap.grasp_object(pose), False)
        runtime.command_gripper.side_effect = [True, False]
        self.assertIs(cap.grasp_object(pose), False)
        runtime.command_gripper.side_effect = [False]
        self.assertIs(cap.grasp_object(pose), False)
        self.assertEqual(cap._diagnostic_events[-1]["phase_name"], "open_gripper")
        with self.assertRaisesRegex(ValueError, "grasp_pose"):
            cap.grasp_object(None)
        with self.assertRaises(TypeError):
            cap.grasp_object(pose, object_name="example")
        self.assertEqual(cap.lift_arm.call_count, 2)

    def test_approach_and_frames(self):
        from robolab.core.capabilities import Lift2ToolCapabilities
        from robolab.core.motion.frames import planar_pose
        runtime = SimpleNamespace(command_gripper=Mock(return_value=True), get_sim_step_dt=lambda: 1/15)
        cap = Lift2ToolCapabilities(runtime)
        cap.move_hand = Mock(return_value=True)
        cap._arm_ik_motion = Mock(return_value=True)
        cap.lift_arm = Mock(return_value=True)
        pose = (np.array([.1, .2, .3]), np.array([0., 0., 0., 1.]))
        self.assertTrue(cap.grasp_object(grasp_pose=pose))
        np.testing.assert_allclose(cap.move_hand.call_args.args[0][0], [.04,.2,.3])
        cap.lift_arm.assert_called_once_with(0, height_m=.1)
        result = cap.grasp_object(grasp_pose=pose, approach_offset=(0,.04,.02,0,0,np.pi/2),
                                  planning_scope="arm", lift_height_m=0.)
        self.assertIs(result, True)
        self.assertFalse(cap.move_hand.call_args.kwargs["allow_lift"])
        xyz, quat = cap.move_hand.call_args.args[0]
        np.testing.assert_allclose(xyz, [.1,.24,.32])
        np.testing.assert_allclose(quat, [0,0,2**-.5,2**-.5])
        self.assertEqual(cap.lift_arm.call_count, 1)
        base = np.array([4.,-3.,.4])
        cap.get_robot_position = lambda: (base, None, np.pi/2)
        cap._navigate_to_pose_candidates = Mock(return_value={"success": True})
        cap.navigate_to_pose([.2,.1,-.2], fallback_offset_m=0.)
        goal = cap._navigate_to_pose_candidates.call_args.args[0]
        np.testing.assert_allclose(goal, [3.9,-2.8,np.pi/2-.2])
        np.testing.assert_allclose(planar_pose(goal, base, np.pi/2, to_world=False), [.2,.1,-.2])
        self.assertEqual(cap._navigate_to_pose_candidates.call_args.kwargs["fallback_offset_m"], 0.)

    def test_lift2_joint_names_and_limits(self):
        from robolab.core.motion.lift2_model import FULL_JOINT_NAMES, Lift2Kinematics
        model = Lift2Kinematics()
        self.assertEqual(model.lift_limits, (0., .46))
        contract = json.loads((ROOT / 'configs/agent_tools/contracts/lift2_tool_contract.json').read_text())
        state = contract["tools"]["get_current_joint_positions"]
        self.assertEqual(list(FULL_JOINT_NAMES), state["joint_order"])
        b = object.__new__(IsaacLift2Runtime)
        b._robot_joint_configuration = lambda: dict(reversed(list(zip(FULL_JOINT_NAMES, range(20)))))
        np.testing.assert_array_equal(b.get_joint_positions(), np.arange(20))
        low, high = np.asarray(state["arm_limits_rad"]).T
        for arm in (0, 1):
            model.validate_arm_positions(arm, low)
            model.validate_arm_positions(arm, high)
            for i in range(6):
                target = high.copy()
                target[i] += .001
                with self.assertRaisesRegex(ValueError, FULL_JOINT_NAMES[4+arm*6+i]):
                    model.validate_arm_positions(arm, target)

    def test_grasp_sampling_base_frame(self):
        from robolab.core.capabilities import Lift2ToolCapabilities
        from robolab.core.motion.frames import pose_matrix
        base = np.array([3., 5., .2]), np.array([2**-.5, 0., 0., 2**-.5]), np.pi/2
        camera = dict(images=dict(depth=np.ones((3,3)), rgb=np.zeros((3,3,3))),
                      pose_mat=pose_matrix(*base[:2]), intrinsics=np.eye(3))
        runtime = SimpleNamespace(get_base_pose_world=lambda: base, debug_enabled=False,
                                  get_camera_observation=lambda name: camera)
        planner = SimpleNamespace(check_pose_ik=Mock(return_value=True))
        cap = Lift2ToolCapabilities(runtime, motion_planner=planner)
        pose = np.array([.5,0.,.1]), np.array([0.,0.,0.,1.])
        world = cap._world_tcp(pose)
        obb = SimpleNamespace(center=world[0], R=np.eye(3), extent=np.full(3,.05))
        cap._filtered_object_geometry = Mock(return_value=(None,obb))
        cap._sample_simple_grasp_poses = Mock(return_value=[
            ("simple",cap._pregrasp_from_grasp(*world), world)])
        mask = np.ones((3,3), bool)
        for count in (0, 1):
            cap._plan_grasp = Mock(return_value=([np.eye(4)]*count, [.9]*count))
            with patch("robolab.core.capabilities.lift2.contact_grasp_camera_to_tcp_world",
                       return_value=camera["pose_mat"] @ pose_matrix(pose[0], [1,0,0,0])):
                pre, grasps = cap.sample_grasp_pose(mask=mask, arm=1, allow_lift=False)
            self.assertEqual(len(grasps), count+1)
            self.assertEqual(planner.check_pose_ik.call_args.kwargs["arm"], 1)
            self.assertFalse(planner.check_pose_ik.call_args.kwargs["allow_lift"])
            for approach, goal in zip(pre, grasps):
                np.testing.assert_allclose(approach[0], [.44,0,.1], atol=1e-7)
                np.testing.assert_allclose(goal[0], pose[0], atol=1e-7)
                np.testing.assert_allclose(abs(goal[1][3]), 1.)

    def test_navigation_scope_and_fallback(self):
        from robolab.core.capabilities import Lift2ToolCapabilities
        from robolab.agent_tools.tools.navigation import get_navigation_pose
        runtime = SimpleNamespace(get_joint_positions=lambda: np.zeros(20),
                                  navigation_pose_is_reachable=Mock(return_value=True),
                                  navigate_to_pose=Mock(return_value={"reached": False}))
        cap = Lift2ToolCapabilities(runtime)
        cap.get_robot_position = lambda: (np.array([2., 4., 0.]), None, np.pi/2)
        ctx = SimpleNamespace(navigation=cap, execution_check=None, runtime=None)
        table = np.array([[.55,.3,.8],[.55,-.3,.8],[1.,.3,.8],[1.,-.3,.8]])
        target = np.array([[.66,0.,.9]])
        goal = get_navigation_pose(ctx, table, target, min_distance_m=.6, max_distance_m=.7)
        world = runtime.navigation_pose_is_reachable.call_args.args[0]
        np.testing.assert_allclose(world, [2-goal[1],4+goal[0],np.pi/2+goal[2]])
        self.assertTrue(.6-1e-7 <= np.linalg.norm(target[0,:2]-goal[:2]) <= .7+1e-7)
        self.assertFalse(cap.navigate_to_pose(goal, fallback_offset_m=0))
        self.assertEqual(runtime.navigate_to_pose.call_count, 1)
        self.assertEqual(runtime.navigate_to_pose.call_args.kwargs["footprint_scope"], "body")
        cap.begin_episode()
        runtime.navigate_to_pose.reset_mock()
        cap.navigate_to_pose(goal, fallback_offset_m=.15)
        self.assertEqual(runtime.navigate_to_pose.call_count, 5)
        self.assertEqual(runtime.navigate_to_pose.call_args.kwargs["footprint_scope"], "full")
        runtime.navigate_to_pose.return_value = {"reached": True, "task_success_terminated": True}
        self.assertFalse(cap.navigate_to_pose([.5,0.,0.]))

    def test_flange_and_tcp(self):
        from scipy.spatial.transform import Rotation
        from robolab.core.capabilities import Lift2ToolCapabilities
        from robolab.core.motion.lift2_model import FULL_JOINT_NAMES, Lift2Kinematics
        from robolab.core.runtime import Lift2RuntimeFacade
        from policies.ours.pose_api import Pose
        b = object.__new__(IsaacLift2Runtime)
        b._kinematics = Lift2Kinematics()
        q = [0,0,0,.3] + [1.1,1.,.6,-.5,.3,.2]*2 + [.03]*4
        b._robot_joint_configuration = lambda: dict(zip(FULL_JOINT_NAMES, np.asarray(q)))
        cap = Lift2ToolCapabilities(Lift2RuntimeFacade(b))
        for arm in (0,1):
            flange = cap.get_robot_relative_eef_pose(arm)
            tcp = cap.get_robot_relative_eef_pose(arm, reference="tcp")
            delta = Rotation.from_quat(flange[1]).inv().apply(tcp[0] - flange[0])
            np.testing.assert_allclose(delta, [.145,0,0], atol=1e-8)
            self.assertAlmostEqual(abs(tcp[1] @ flange[1]), 1.)
            with self.assertRaises(ValueError):
                Pose.move_hand_argument(Pose.eef(flange))
            Pose.move_hand_argument(Pose.eef(tcp, reference="tcp"))
        with self.assertRaises(ValueError):
            cap.get_robot_relative_eef_pose(reference="world")

    def test_relative_odometry_across_wheel_wraps(self):
        from robolab.core.capabilities import Lift2ToolCapabilities
        b = object.__new__(IsaacLift2Runtime)
        b._action = torch.zeros((1,3))
        b._last_terminated = b._last_truncated = False
        b.schema = SimpleNamespace(terms={"base":"base"}, has_base=True)
        b._term_slice = lambda name, count: slice(0,count)
        axes = np.array([[.5,np.sqrt(.75)],[.5,-np.sqrt(.75)],[-1.,0.]])
        cfg = SimpleNamespace(wheel_axes_xy=axes, wheel_positions_xy=axes*.33,
                              wheel_joint_signs=(1.,1.,-1.), wheel_radius=.075)
        b.env = SimpleNamespace(action_manager=SimpleNamespace(
            get_term=lambda name: SimpleNamespace(cfg=cfg)))
        b.get_sim_step_dt = lambda: 1/15
        b._settle_robot = Mock()
        wheels = np.zeros(3)
        b._joint_positions_tensor = lambda names: torch.from_numpy(
            (wheels+2*np.pi) % (4*np.pi)-2*np.pi)
        def advance():
            vx, vy, yaw_rate = b._action[0].numpy()
            speeds = -axes[:,1]*vx + axes[:,0]*vy + .33*yaw_rate
            wheels[:] -= speeds * cfg.wheel_joint_signs / cfg.wheel_radius / 15
        b._step_base_once = advance
        cap = Lift2ToolCapabilities(b)
        self.assertIs(cap.navigate_relative(forward_m=1.20, lateral_m=-.20, delta_yaw=6.4), True)
        self.assertIs(cap.navigate_relative(delta_yaw=-7.), True)
        self.assertAlmostEqual(cap._diagnostic_events[-1]["final_local_xyyaw"][2], -7., places=2)
        self.assertFalse(b._action.any())
        with self.assertRaises(ValueError):
            cap.navigate_relative(forward_m=float("inf"))

    def test_planner_warmup_restores_gc_on_failure(self):
        from robolab.core.motion import lift2_curobo
        planner = Mock()
        planner.warmup.side_effect = RuntimeError("capture failed")
        with patch.object(lift2_curobo, "gc") as gc:
            gc.get_freeze_count.return_value = 0
            with self.assertRaisesRegex(RuntimeError, "capture failed"):
                lift2_curobo._warmup_single_goal(planner)
            gc.collect.assert_called_once()
            gc.freeze.assert_called_once()
            gc.unfreeze.assert_called_once()
            gc.reset_mock()
            gc.get_freeze_count.return_value = 1
            planner.warmup.side_effect = None
            lift2_curobo._warmup_single_goal(planner)
            gc.freeze.assert_not_called()
            gc.unfreeze.assert_not_called()
            planner.warmup.assert_called_with(enable_graph=False, num_warmup_iterations=1)

    def test_collision_checked_control_waypoints(self):
        from robolab.core.motion.trajectory_executor import control_waypoints
        for width in (13, 16):
            path = np.zeros((110, width))
            path[10:100, -1] = np.linspace(0., .16, 90)
            path[100:, -1] = .16
            path[:, -13] = .3
            validate = Mock(return_value=(True, {}))
            commands = control_waypoints(path, 1 / 15, validate)
            np.testing.assert_allclose(commands[[0,-1]], path[[0,-1]])
            self.assertLess(len(commands), 10)
            self.assertLessEqual(np.abs(np.diff(commands[:, -1])).max(), .080001)
            checked = validate.call_args.args[0]
            self.assertLessEqual(np.abs(np.diff(checked, axis=0)).max(), .010001)
            validate.return_value = (False, {})
            np.testing.assert_array_equal(control_waypoints(path, 1 / 15, validate), path)
        path = np.zeros((2, 16))
        path[1, :4] = [.6, -.6, 1., .36]
        commands = control_waypoints(path, 1 / 15, lambda _: (True, {}))
        self.assertGreater(len(commands), 24)
        delta = np.diff(commands, axis=0)
        self.assertLessEqual(np.linalg.norm(delta[:, :2], axis=1).max(), .020001)
        self.assertLessEqual(np.abs(delta[:, 3]).max(), .008001)

    def test_benchmark_tool_sets(self):
        import yaml
        from policies.aspire_family.tool_profile import ASPIRE_LIFT2_PROFILE
        from policies.capx_family.tool_profile import CAPX_LIFT2_PROFILE
        from robolab.agent_tools import create_default_registry, read_literal_agent_tools
        registry = create_default_registry()
        ids = registry.ids
        contract = json.loads((ROOT / 'configs/agent_tools/contracts/lift2_tool_contract.json').read_text())
        self.assertEqual(len(ids), 29)
        documentation = (ROOT / 'docs/runtime/AGENT_TOOL_API.md').read_text()
        self.assertNotIn("lift2.get_current_eef_pose@1", ids)
        self.assertNotIn("lift2.check_object_in_hand@1", ids)
        for tool_id in sorted(ids):
            spec = registry.definition(tool_id)
            name = tool_id.split(".")[1].split("@")[0]
            self.assertEqual(contract["tools"][name]["signature"], name+str(spec.signature))
            self.assertIn(spec.spec.summary, documentation)
        self.assertEqual(ids, {f'lift2.{name}@1' for name in contract['tools']})
        for profile in (ASPIRE_LIFT2_PROFILE, CAPX_LIFT2_PROFILE):
            self.assertEqual(ids, profile.supported_tool_ids)
        for suite in ('single_skill', 'combo'):
            path = ROOT / f'configs/benchmark/{suite}_tasks.yaml'
            for task in yaml.safe_load(path.read_text())['tasks']:
                with self.subTest(task=task['task_id']):
                    tools = read_literal_agent_tools(ROOT / task['task_file'])
                    self.assertEqual(ids, set(tools))
                    self.assertEqual(len(tools), len(ids))

    def test_agent_tool_descriptions(self):
        from policies.agent_tool_preflight import _render_docs
        from robolab.agent_tools import create_default_registry, read_literal_agent_tools, render_bound_tool_docs
        from robolab.benchmark.aspire_workspace import prepare_task_agent_workspace

        task = ROOT / "robolab/tasks/single_skill_tasks/task_01_nav2_microwave.py"
        registry = create_default_registry()
        ids = read_literal_agent_tools(task)
        pool = registry.bind(ids, ToolContext(*([None] * 6)))
        prompt = render_bound_tool_docs(pool)
        self.assertEqual(prompt, _render_docs(registry, ids))
        with TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            skills = Path(directory) / "skills"
            skills.mkdir()
            inputs = workspace / "inputs"
            inputs.mkdir(parents=True)
            (inputs / "workspace-manifest.json").write_text('{"tool_schema_sha256":"old"}')
            manifest = prepare_task_agent_workspace(task_file=task, skill_library=skills, workspace=workspace)
            self.assertEqual(manifest["tool_schema_sha256"], registry.schema_hash(ids))
            reference = (inputs / "api-reference.md").read_text()
        for spec in pool.specs:
            with self.subTest(tool=spec.public_name):
                summary = spec.summary
                self.assertEqual(pool.functions()[spec.public_name].__doc__, summary)
                self.assertIn(summary, prompt)
                self.assertIn(summary, reference)
                self.assertEqual([line.split("**")[1] for line in summary.splitlines() if line.startswith("- **")],
                                 ["Use", "Required", "Optional", "Output", "Steps"])
                required, optional = summary.split("- **Optional**")
                choices = spec.public_name in ("get_object_pose", "sample_grasp_pose")
                self.assertEqual("Choose one." in required, choices)
                for key, prop in spec.input_schema["properties"].items():
                    if key in spec.input_schema["required"] or (choices and key in ("mask", "object_name")):
                        self.assertIn(f"  - `{key}` ", required)
                    else:
                        self.assertIn(f"  - `{key}={prop['default']}` ", optional)

    def test_versioned_codex_executable(self):
        from robolab.benchmark.model_runtime import verified_codex
        model = dict(executable='codex', codex_version='0.170.0')
        with TemporaryDirectory() as d, patch.object(Path, 'home', return_value=Path(d)):
            pinned = Path(d) / '.local/share/robolab/codex-0.170.0/bin/codex'
            pinned.parent.mkdir(parents=True)
            default = Path(d) / 'codex'
            for path, version in ((default, '0.179.0'), (pinned, '0.170.0')):
                path.write_text('#!/bin/sh\necho codex-cli ' + version + '\n')
                path.chmod(0o700)
            self.assertEqual(verified_codex(model, dict(PATH=d))[0], str(pinned))
            with self.assertRaisesRegex(ValueError, 'version differs'):
                verified_codex(model, dict(ROBOLAB_CODEX_EXECUTABLE=str(default)))

    def test_capx_model_silence_and_trial_deadline(self):
        from robolab.benchmark.codex_cli_agent import _CodexAppServerSession
        for mode, expected in [('stream', 'completed'), ('silent', 'idle_timeout'), ('trial', 'timeout')]:
            with self.subTest(mode=mode):
                session = object.__new__(_CodexAppServerSession)
                session.thread_id = 'thread'
                session.model, session.reasoning_effort, session.workspace = 'test', 'low', ROOT
                session._usage_totals, session._stderr_lines, session._next_id = {}, [], 1
                session.environment = {'BENCHMARK_COMPLETION_IDLE_SECONDS': '200'}
                session._request = Mock(return_value={'turn': {'id': 'turn'}})
                session._send = Mock()
                now = [0.]
                def read(timeout, *, settlement):
                    params = dict(threadId='thread', turnId='turn')
                    if settlement or now[0] >= 300:
                        return dict(method='turn/completed', params=dict(params, turn={'id':'turn'}))
                    if timeout <= 100:
                        now[0] += timeout
                        raise TimeoutError()
                    now[0] += 100
                    kind = 'item/reasoning/textDelta' if now[0] < 300 else 'item/agentMessage/delta'
                    return dict(method='keepalive' if mode == 'silent' else kind,
                                params=dict(params, delta='progress'))
                session._read_line = read
                with patch('robolab.benchmark.codex_cli_agent.time.monotonic', lambda: now[0]):
                    result = session.turn('test', timeout=250 if mode == 'trial' else 1800)
                self.assertEqual(result['terminal_status'], expected)
                self.assertEqual(now[0], {'stream':300, 'silent':200, 'trial':250}[mode])

    def test_capx_continue_truncated_turn(self):
        from robolab.benchmark import codex_cli_agent as cli
        import time
        failure = "failed: Incomplete response returned, reason: max_output_tokens"
        for prefix, status in [('abc', 'completed'), ('', 'completed'), ('abc', failure)]:
            with self.subTest(prefix=prefix, status=status), TemporaryDirectory() as tmp:
                root = Path(tmp)
                session = SimpleNamespace(thread_id='same', environment={})
                def response(turn, text, terminal):
                    return dict(turn=turn, text=text, terminal_status=terminal,
                                shutdown=dict(terminal_seen=True, unsettled=False),
                                usage_reported=True, usage=dict(output_tokens=12))
                session.turn = Mock(side_effect=[response('a', prefix, failure),
                                                 response('b', 'def', status)])
                with patch.object(cli, '_SESSION_REGISTRY', {}), patch.object(
                        cli, '_prepare_private_codex_home', return_value=root), patch.object(
                        cli, '_CodexAppServerSession', return_value=session) as factory:
                    rc, data = cli.run_codex_cli_agent(
                        prompt='', model='test', reasoning_effort='low', workspace=root,
                        response_path=root/'response.json', log_path=root/'runtime.log',
                        timeout_seconds=60, deadline_at=time.time()+30, max_output_tokens=20,
                        enforce_output_budget=False, max_transient_attempts=1,
                        input_items=[dict(type='text', text='original request')],
                        environment={'BENCHMARK_COMPLETION_CONTRACT':'1'})
                factory.assert_called_once()
                self.assertEqual(session.turn.call_count, 2)
                follow = session.turn.call_args_list[1]
                self.assertNotIn('input_items', follow.kwargs)
                self.assertNotIn('original request', follow.args[0])
                self.assertLessEqual(follow.kwargs['timeout'], 30)
                self.assertEqual(data['capx_continuation']['thread_id'], 'same')
                self.assertEqual(data['usage_known']['output_tokens'], 24)
                self.assertEqual(bool(rc), status != 'completed')
                if not rc:
                    self.assertEqual(data['result'], prefix + 'def')
        session.turn.reset_mock()
        self.assertIsNone(cli._continue_capx_turn(session, response('a','',failure), 0, None, {}))
        self.assertIsNone(cli._continue_capx_turn(session, response('a','','completed'),
                                                time.monotonic()+60, None, {}))
        session.turn.assert_not_called()

    def test_capx_idle_retry_preserves_trial_deadline(self):
        from robolab.benchmark.model_completion import query_model_completion
        args = SimpleNamespace(server_url='http://localhost', max_tokens=20480,
                               api_key=None, model='test', temperature=.1, reasoning_effort='low')
        messages = [dict(role='system', content='test'), dict(role='user', content='test')]
        idle = (1, dict(terminal_reason='timeout', idle_timeout=True, result='idle'))
        with TemporaryDirectory() as tmp, patch.dict(os.environ, dict(CAPX_MODEL_ROOT=tmp), clear=True):
            continued = (1, dict(idle[1], capx_continuation={'second_turn': 'b'}))
            for reason, count in [(idle, 2), (continued, 1), ((1, dict(terminal_reason='timeout', result='expired')), 1)]:
                with patch('robolab.benchmark.model_completion.run_model_agent', return_value=reason) as run:
                    with self.assertRaises(TimeoutError):
                        query_model_completion(args, messages)
                    self.assertEqual(run.call_count, count)
                    calls = [c.kwargs for c in run.call_args_list]
                    self.assertEqual(len({c['session_id'] for c in calls}), count)
                    for c in calls:
                        self.assertEqual(c['completion_contract'], calls[0]['completion_contract'])
                        self.assertIsNone(c['timeout_seconds'])
                        self.assertEqual(c['request_timeout_seconds'], 200)

    def test_lift2_analytic_jacobian_and_reach(self):
        from robolab.core.motion.lift2_model import Lift2Kinematics
        from scipy.spatial.transform import Rotation
        model = Lift2Kinematics()
        for arm in (0, 1):
            angles = np.array([.2, -.3, .4, .1, -.05, .7])
            pose = model.forward(arm, angles, .35).copy()
            rotation = Rotation.from_matrix(pose[:3, :3])
            for lift in (.35, None):
                q = angles if lift else np.r_[angles, .35]
                f, jac = model._objective(arm, q, np.ones_like(q), lift, pose[:3, 3], rotation, .03)
                np.testing.assert_allclose(f(q), 0., atol=1e-10)
                x = q + .12
                diff = np.column_stack([(f(x+d)-f(x-d))/2e-6 for d in np.eye(len(x))*1e-6])
                np.testing.assert_allclose(jac(x), diff, atol=1e-6)
            pose[0, 3] = 10.
            with self.assertRaisesRegex(RuntimeError, 'maximum reach'):
                model.solve_arm_and_lift(arm, pose, angles, .35)
            self.assertEqual(model.last_solve_diagnostics['attempt_count'], 0)

    def test_navigation_cached_narrow_gap_and_safe_route(self):
        from robolab.core.navigation.agent_tool.se2_planner import (
            plan_footprint_path, ReachabilityCache, OccupancyGrid, PlanarFootprint)
        fp = PlanarFootprint((np.array([[-.13,-.17],[.18,-.17],[.18,.17],[-.13,.17]]),))
        for gap in (2, 10):
            cells = np.zeros((38, 45), dtype=bool)
            cells[:, 20:22] = True
            cells[16:16+gap, 20:22] = False
            grid = OccupancyGrid(.08, (0., 0.), cells)
            cache = ReachabilityCache()
            for goal in [(2.5,2.,.1), (2.6,1.,1.25), (1.,2.,-2.)]:
                def plan():
                    return plan_footprint_path(grid, fp, (.55,.77,.2), goal, cache=cache)
                if gap == 2 and goal[0] > 2:
                    with self.assertRaisesRegex(ValueError, 'No footprint-safe path'):
                        plan()
                else:
                    self.assertTrue(plan().sweep.collision_free)

    def test_graspnet_cache_uses_exact_inputs_and_resets(self):
        from robolab.core.capabilities import Lift2ToolCapabilities
        client = Mock(return_value=(np.eye(4)[None], np.ones(1), None))
        cap = Lift2ToolCapabilities(SimpleNamespace(), graspnet_plan=client)
        depth, mask = np.ones((3,3)), np.ones((3,3))
        cap._plan_grasp(depth, np.eye(3), mask)[1][0] = 0
        self.assertEqual(cap._plan_grasp(depth, np.eye(3), mask)[1][0], 1)
        self.assertEqual(client.call_count, 1)
        mask[1, 1] = 0
        cap._plan_grasp(depth, np.eye(3), mask)
        cap.begin_episode()
        cap._plan_grasp(depth, np.eye(3), mask)
        self.assertEqual(client.call_count, 3)

    def test_capx_shared_trial_budget(self):
        from robolab.benchmark.unified import capx_request_seconds, environment, resolve
        presets = ROOT / 'configs/benchmark'
        stale = dict(CAPX_REPLAY_SOURCE='/old/trajectory', CAPX_MODEL_ROOT='/old/output',
                     CAPX_ROUND_DEADLINE_EPOCH='1', CAPX_ACTIVE_BUDGET_FILE='/old/deadline',
                     CAPX_HARNESS_TEMPERATURE='2', INSTANCE_IDS='3,4')
        with TemporaryDirectory() as directory, patch.dict(
                os.environ, **stale, CAPX_TRIAL_TIMEOUT_SECONDS='3600', QWEN_MAX_TOKENS='1',
                CAPX_MODEL_REQUEST_TIMEOUT_SECONDS='7'):
            for path in [presets / 'default.yaml', presets / 'frozen_eval.yaml', *presets.glob('capx*.yaml')]:
                with self.subTest(path=path.name):
                    config = resolve(path, 'capx')
                    expected = 3600 if 'combo' in path.name or 'frozen' in path.name else 1800
                    if 'frozen' in path.name:
                        self.assertEqual(config['seeds'], dict(development=[], validation=[], evaluation=list(range(25, 49))))
                        self.assertEqual(len(config['selected_tasks']), 30)
                    self.assertEqual(config['capx']['trial_timeout_seconds'], expected)
                    env = environment(config, Path(directory))
                    self.assertEqual(env['CAPX_TRIAL_TIMEOUT_SECONDS'], str(expected))
                    frozen = 'frozen' in path.name
                    self.assertEqual(config['capx']['parallel_samples'], 1 if frozen else 9)
                    self.assertIs(config['capx']['synthesis'], not frozen)
                    self.assertIs(config['capx']['image_differencing'], not frozen)
                    self.assertIs(config['capx']['visual_feedback'], frozen)
                    self.assertEqual(env['CAPX_IMAGE_MODE'], 'direct' if frozen else 'difference')
                    self.assertEqual(env['CAPX_FEEDBACK_CAMERAS'],
                                     'head_camera,left_wrist_camera,right_wrist_camera' if frozen else '')
                    self.assertEqual(env['ENSEMBLE_MODE'], 'off' if frozen else 'single')
                    self.assertEqual(env['CAPX_BOUNDED_ROUNDS'], '1')
                    self.assertEqual(env['CAPX_MAX_TRIAL_ATTEMPTS'], '1')
                    self.assertEqual(env['CAPX_MAX_CODE_ROUNDS'], '10')
                    with patch.dict(os.environ, env, clear=True):
                        self.assertEqual(capx_request_seconds(), 200)
                    self.assertFalse(stale.keys() & env.keys())
                    self.assertEqual(int(env['QWEN_MAX_TOKENS']), config['model']['max_tokens'])
                    self.assertEqual(env['ROBOLAB_EVAL_PYTHON'], config['deployment']['python'])

    def test_capx_worker_trial_budget(self):
        from robolab.benchmark.unified import capx_protocol, environment, resolve
        from scripts.capx import run_capx_qwen_pilot_parallel as pilot
        presets = ROOT / 'configs/benchmark'
        with TemporaryDirectory() as tmp:
            for path, expected in ((presets/'default.yaml', 1800),
                                   (next(presets.glob('capx_combo*.yaml')), 3600),
                                   (presets/'frozen_eval.yaml', 3600)):
                cfg = resolve(path, 'capx')
                task = cfg['selected_tasks'][0]
                self.assertEqual(capx_protocol(task['task_file'])['trial_timeout_seconds'], expected)
                seed = cfg['seeds']['evaluation'][-1]
                job = (task['task_id'], task['task_file'], task['seed_file'], seed, Path(tmp))
                env = environment(cfg, Path(tmp))
                env.update(CAPX_TRIAL_TIMEOUT_SECONDS='900', CAPX_MAX_TRIAL_ATTEMPTS='3', ENSEMBLE_MODE='multi', CAPX_IMAGE_MODE='stale',
                           CAPX_FEEDBACK_CAMERAS='head_camera')
                with patch.object(pilot, 'gpu_environment', side_effect=lambda e, gpu: e), \
                        patch.object(pilot.subprocess, 'Popen', side_effect=InterruptedError) as launch:
                    with self.assertRaises(InterruptedError):
                        pilot._run_job('test', job, 0, None, None, 'services.yaml', [], False,
                                       base_environment=env)
                child = launch.call_args.kwargs['env']
                self.assertEqual(child['ENSEMBLE_MODE'], 'off' if 'frozen' in path.name else 'single')
                self.assertEqual(child['CAPX_IMAGE_MODE'], 'direct' if 'frozen' in path.name else 'difference')
                self.assertEqual(child['CAPX_FEEDBACK_CAMERAS'],
                                 'head_camera,left_wrist_camera,right_wrist_camera' if 'frozen' in path.name else '')
                self.assertEqual(child['CAPX_TRIAL_TIMEOUT_SECONDS'], str(expected))
                self.assertEqual(child['CAPX_MODEL_REQUEST_TIMEOUT_SECONDS'], '200')
                self.assertEqual(child['CAPX_MAX_CODE_ROUNDS'], '10')
                self.assertEqual(child['TOTAL_TRIALS'], '1')
                self.assertEqual(child['MAX_TRIAL_ATTEMPTS'], '1')
                self.assertEqual(child['SEED_ID'], str(seed))
                self.assertEqual(env['CAPX_TRIAL_TIMEOUT_SECONDS'], '900')

    def test_capx_stable_success_stops_remaining_policy_queries(self):
        from robolab.benchmark.policy_execution import PolicyProcess, _encode
        proc = object.__new__(PolicyProcess)
        proc.prepare = Mock()
        proc.channel = Mock()
        proc.process = Mock()
        proc.close = Mock()
        proc.channel.receive.side_effect = [
            dict(kind='call', name=name, args=_encode(()), kwargs=_encode({}))
            for name in ('observe', 'move', 'late_query')]
        calls = []
        functions = {name: (lambda name=name: calls.append(name))
                     for name in ('observe', 'move', 'late_query')}
        result = proc.execute('', None, {}, functions, lambda: None, {},
                              task_completed=lambda: 'move' in calls)
        self.assertTrue(result['ok'])
        self.assertEqual(calls, ['observe', 'move'])
        proc.close.assert_called_once()

    def test_capx_motion_result_does_not_replace_stable_success(self):
        from robolab.benchmark.policy_execution import PolicyProcess, _encode
        for completed in (False, True):
            with self.subTest(completed=completed):
                proc = object.__new__(PolicyProcess)
                proc.prepare = Mock()
                proc.channel = Mock()
                proc.process = Mock()
                proc.close = Mock()
                proc.channel.receive.side_effect = [
                    dict(kind='call', name=name, args=_encode(()), kwargs=_encode({}))
                    for name in ('move', 'late_query')
                ] + [dict(kind='finished', ok=True)]
                # A tool may encounter a disabled motion after the scene has
                # terminated. A successful motion alone must never stop code.
                move = Mock(return_value=True, side_effect=RuntimeError('motion disabled') if completed else None)
                query = Mock(return_value=False)
                result = proc.execute('', None, {}, {'move': move, 'late_query': query},
                                      lambda: None, {}, task_completed=lambda: completed)
                self.assertTrue(result['ok'])
                self.assertEqual(query.called, not completed)
                self.assertEqual(proc.close.called, completed)

    def test_capx_result_matches_model_and_instance(self):
        from scripts.capx.run_capx_qwen_pilot_parallel import _validate_finished_job

        with TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / 'seed_25'
            output.mkdir()
            log = output / 'pilot.log'
            trial = dict(task='task_02_nav2_apple', instance_id=25, task_completed=False)
            result = dict(architecture='capx', model='other', trial_count=1,
                          benchmark_seed=dict(seed_id=25), tasks={trial['task']: dict(trials=[trial])})
            other = root / 'other' / output.name / 'benchmark_results.json'
            other.parent.mkdir(parents=True)
            other.write_text(json.dumps(result))
            self.assertFalse(_validate_finished_job(output, log, 25, 'org/model')[0])
            path = root / 'org_model' / output.name / 'benchmark_results.json'
            path.parent.mkdir(parents=True)
            result['model'] = 'org/model'
            path.write_text(json.dumps(result))
            # A legitimately failed task is still a completed evaluation.
            self.assertTrue(_validate_finished_job(output, log, 25, 'org/model')[0])
            trial['instance_id'] = 26
            path.write_text(json.dumps(result))
            self.assertFalse(_validate_finished_job(output, log, 25, 'org/model')[0])

    def test_capx_recording_flags(self):
        from robolab.benchmark.unified import environment, resolve
        from scripts.capx import run_capx_qwen_pilot_parallel as pilot

        config = resolve(ROOT / 'configs/benchmark/default.yaml', 'capx')
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for video, evidence in ((True, False), (False, True), (False, False)):
                config['runtime'].update(record_video=video, record_agent_evidence=evidence)
                env = environment(config, root)
                env['QWEN_BASE_URL'] = 'http://localhost'
                job = ('test', 'task.py', 'seeds.json', 1, root)
                with patch.object(pilot, 'gpu_environment', side_effect=lambda e, gpu: e), \
                        patch.object(pilot.subprocess, 'Popen', side_effect=InterruptedError) as launch:
                    with self.assertRaises(InterruptedError):
                        pilot._run_job('test', job, 0, None, None, 'services.yaml', [], False,
                                       base_environment=env)
                actual = launch.call_args.kwargs['env']
                self.assertEqual(actual['CAPX_TRIAL_TIMEOUT_SECONDS'], '1800')
                self.assertEqual(actual['CAPX_MODEL_ROOT'], str(root / 'model-requests'))
                self.assertEqual(actual['CAPX_STAGE_STATUS'], str(root / 'stage-status.json'))
                self.assertEqual(actual['RECORD_VIDEO'], str(video).lower())
                self.assertEqual(actual['RECORD_AGENT_EVIDENCE'], str(evidence).lower())
                self.assertEqual(actual['LYT_NAVIGATION_MAP_CACHE_SEED_DIR'],
                                 config['runtime']['navigation_cache_seed_dir'])

    def test_public_camera_selection_and_calibration(self):
        from robolab.agent_tools import create_default_registry
        from robolab.core.capabilities.lift2 import Lift2ToolCapabilities
        from policies.ours.tool_pool.monitor import Monitor

        names = ("head_camera", "left_wrist_camera", "right_wrist_camera")
        frames = {}
        for i, name in enumerate(names):
            T = np.eye(4)
            T[0, 3] = i
            frames[name] = dict(images=dict(rgb=np.full((3, 4, 3), i, dtype=np.uint8),
                                            depth=np.full((3, 4, 1), i + 1, dtype=np.float32)),
                                intrinsics=np.diag([50+i, 50+i, 1]), pose_mat_base=T, pose_mat_world=-T)
        capture = Mock(side_effect=frames.__getitem__)
        runtime = SimpleNamespace(get_camera_observation=capture, drive_relative=Mock(return_value={"success": True}))
        caps = Lift2ToolCapabilities(runtime)
        pool = create_default_registry().bind(
            ["lift2.get_env_observation@1", "lift2.navigate_relative@1"], ToolContext(*([caps] * 6)))
        observe = pool.functions()["get_env_observation"]
        rgb, depth = observe()
        capture.assert_called_once_with("head_camera")
        np.testing.assert_array_equal(rgb, 0)
        np.testing.assert_array_equal(depth, 1)
        monitor = Monitor(ROOT, {"registry": {"sites": [], "required_tool_sites": []}}, lambda *args: None)
        for i, name in enumerate(names):
            result = observe(name, include_calibration=True)
            rgb, depth, K, T = result
            np.testing.assert_array_equal(rgb, i)
            np.testing.assert_array_equal(depth, i + 1)
            np.testing.assert_array_equal(K, frames[name]["intrinsics"])
            np.testing.assert_array_equal(T, frames[name]["pose_mat_base"])
            monitor.save_context("get_env_observation", result, args=(name,))
            self.assertEqual(monitor.contexts[-1]["input_camera"], name)
        with self.assertRaises(ValueError):
            observe("over_shoulder_left_camera")
        with self.assertRaises(TypeError):
            observe(include_calibration="False")
        self.assertEqual(capture.call_count, 4)
        self.assertTrue(pool.functions()["navigate_relative"](delta_yaw=.2))
        self.assertEqual(runtime.drive_relative.call_args.args[2], 0.052)

    def test_wrist_switch(self):
        b = object.__new__(IsaacLift2Runtime)
        b.evaluation_mode = 'fast'
        b._video_frame_buffers = {k: [] for k in ('ego', 'left_wrist', 'right_wrist')}
        b._camera_rgb = Mock(return_value=np.zeros((4, 4, 3), dtype=np.uint8))
        for enabled, wrists, count in [(False, False, 0), (True, False, 1), (True, True, 3)]:
            b.enable_video_capture(enabled, wrist_camera=wrists)
            b.get_video_frames_by_camera()
            self.assertEqual(b._camera_rgb.call_count, count)
            b._camera_rgb.reset_mock()


from scripts.validation.check_skill_series import SeriesChecks  # noqa: E402,F401


if __name__ == '__main__':
    unittest.main()

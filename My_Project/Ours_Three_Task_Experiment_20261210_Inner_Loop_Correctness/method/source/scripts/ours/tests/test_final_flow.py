import json
"""Final evaluation, task barriers and recovery use the same native cohort path."""
import hashlib
from pathlib import Path
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_tool_pool import trace_row, work, PYTHON, write_program
from policies.ours.campaign import OursCampaign
from policies.ours.tool_pool.agent import ModelCalls
from policies.ours.tool_pool.config import DEFAULTS
from policies.ours.tool_pool.execution import EXECUTION_FIELDS, NativeExecutionError, run_native_slots, execution_key
from policies.ours.tool_pool.monitor import Monitor, checkpoints
from policies.ours.tool_pool.runtime_public import Runtime
from policies.ours.tool_pool.services import TaskServices
from policies.ours.tool_pool.storage import identity, publish, read_json
from policies.ours.tool_pool.manifest import refresh_execution_manifest, import_fix


class FinalFlow(unittest.TestCase):
    def test_cancelled_task_resume_is_recorded_without_cancelling_other_tasks(self):
        root = work()
        tasks = [dict(task_id=tid) for tid in ("cancelled", "healthy")]
        config = dict(ours=dict(DEFAULTS, task_batch_size=2,
                               development_task_order=[t["task_id"] for t in tasks]),
                      selected_tasks=tasks,
                      runtime=dict(gpu_groups=[[4], [5]], workers_per_task=6))

        class Services:
            def __init__(self, config, task, task_root, *args):
                self.task, self.root = task, task_root
                self.cache = SimpleNamespace()

        def develop(service, pool):
            if service.task["task_id"] == "cancelled":
                raise InterruptedError("stage cancelled")
            return dict(status="complete"), pool

        with patch("policies.ours.campaign.public_tool_catalog", return_value=[]), \
                patch.object(OursCampaign, "_manifest", lambda campaign, task: task), \
                patch("policies.ours.campaign.run_task", side_effect=develop):
            campaign = OursCampaign(config, root / "campaign", fix_source=root,
                                    services_type=Services, resume=True)
            self.assertEqual(campaign.run(), 1)
        state = read_json(campaign.root / "state.json")
        self.assertEqual(state["tasks"], dict(cancelled=dict(status="interrupted"),
                                              healthy=dict(status="complete")))
        self.assertEqual(read_json(campaign.root / "tasks/cancelled/interruption.json")["error"],
                         "InterruptedError: stage cancelled")
        self.assertTrue((campaign.root / "tasks/healthy/pool_end.json").is_file())
        self.assertFalse((campaign.root / "library/batches/batch_01/merge.json").exists())
        self.assertFalse(campaign.cancelled.is_set())

    def test_campaign_cancellation_still_propagates(self):
        root = work()
        config = dict(ours=dict(DEFAULTS, development_task_order=["task"]),
                      selected_tasks=[dict(task_id="task")],
                      runtime=dict(gpu_groups=[[4]], workers_per_task=6))
        with patch("policies.ours.campaign.public_tool_catalog", return_value=[]):
            campaign = OursCampaign(config, root / "campaign", fix_source=root)
            campaign.cancel()
            with self.assertRaisesRegex(InterruptedError, "campaign cancelled"):
                campaign.run()

    def test_fix_local_imports_are_copied_without_agent_dependency_declarations(self):
        root=work(); modules=root/'source/workspace/outputs';modules.mkdir(parents=True)
        entry=root/'source/fix.py';entry.write_text('from helpers import read_value\n')
        (modules/'helpers.py').write_text('from sub.value import read_value\n')
        (modules/'sub').mkdir();(modules/'sub/__init__.py').write_text('')
        (modules/'sub/value.py').write_text('def read_value(): return 3\n')
        publish(entry.with_name('fix.py.context.json'),dict(working_directory=str(modules.parent),import_directory=str(modules)))
        publish(root/'source/resolved.json',dict(task_assets=dict(task={})))
        directory=root/'imported_fix'
        with patch('policies.ours.tool_pool.manifest._selected_fix_program',return_value=entry), \
                patch('policies.ours.tool_pool.manifest.make_task_manifest',return_value=dict(initial={})):
            manifest=import_fix({},dict(task_id='task'),root/'source',directory)
        deps=manifest['initial']['public_files']
        self.assertEqual(set(deps),{'helpers.py','sub/__init__.py','sub/value.py'})
        self.assertTrue(all(Path(spec['path']).is_relative_to(directory) for spec in deps.values()))
        (modules/'sub/value.py').write_text('def read_value(): return 4\n')
        self.assertEqual(Path(deps['sub/value.py']['path']).read_text(),'def read_value(): return 3\n')

    def test_resume_stamps_executor_repairs_but_checks_frozen_inputs_and_scorer(self):
        root=work()
        runtime=root/'runtime.py';runtime.write_text('fixed runtime')
        scorer=root/'scorer.py';scorer.write_text('frozen scorer')
        initial=root/'fix.py';initial.write_text('frozen Fix')
        digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
        frozen=dict(task_id='task',dev_seeds=[1],task_inputs=dict(task='unchanged'),
            initial=dict(path=str(initial),sha256=digest(initial)),runtime_source_checksums={},
            scorer_source_checksums={str(scorer):digest(scorer)},asset_checksums={},public_runtime_hash='old')
        config=dict(seeds=dict(development=[1]),deployment=dict(python=PYTHON))
        with patch('policies.ours.tool_pool.manifest.physical_checksums',return_value=({str(runtime):digest(runtime)},{})), \
                patch('policies.ours.tool_pool.manifest.current_task_inputs',return_value=frozen['task_inputs']), \
                patch('policies.ours.tool_pool.manifest.native_config_hash',return_value='current'), \
                patch('policies.ours.tool_pool.manifest.deployment_facts',return_value=dict(dependencies={},environment={},simulator={})): 
            current=refresh_execution_manifest(frozen,config,dict(task_id='task'))
            self.assertNotEqual(current['public_runtime_hash'],frozen['public_runtime_hash'])
            self.assertEqual(current['execution_config_hash'],'current')
            self.assertEqual(frozen['public_runtime_hash'],'old')
            scorer.write_text('changed official scorer')
            with self.assertRaisesRegex(RuntimeError,'physical execution source changed'):
                refresh_execution_manifest(frozen,config,dict(task_id='task'))

    def test_input_contexts_reuse_cached_real_observations_without_duplication(self):
        root=work(); monitor=root/'monitor.json'; trace=root/'trace.json'
        publish(monitor,dict(contexts=[dict(capture_id='capture_1',operation='observe',observation=dict(value=3))]))
        publish(trace,dict(monitor_ref=str(monitor)))
        row=trace_row(trace,monitor,execution='same-physical-execution',program='program')
        service=TaskServices.__new__(TaskServices)
        service.root,service.outer=root,1
        waves=[dict(rows=[row],fresh=[row]),dict(rows=[row],fresh=[]),dict(rows=[row],fresh=[])]
        result=service.contexts(waves)
        self.assertEqual(len(result),1)
        self.assertEqual(result.load(result[0])['context']['observation'],dict(value=3))

    def test_effect_exception_keeps_after_operation_but_not_completion(self):
        monitor = Monitor(work(), dict(registry=dict(sites=[],required_tool_sites=[])), lambda *args: None)
        with self.assertRaisesRegex(ValueError, 'policy error'):
            with Runtime({}, monitor.invoke).effect({'observation': {}}):
                event = monitor.scopes[monitor.open_scopes[-1]]['event']
                event['operations'].append(dict(name='move', capture_id='moved'))
                raise ValueError('policy error')
        self.assertFalse(event['completed'])
        self.assertEqual(checkpoints(event, 'consumer_completed'), [])
        self.assertEqual(checkpoints(event, 'after_move'), ['moved'])
        self.assertEqual(monitor.open_scopes, [])

    def test_native_conversations_are_stage_local_and_recovery_reuses_identity(self):
        from policies.ours.tool_pool.config import DIRECTIONS
        root = work(); calls = ModelCalls(root, {})
        stages = ['outer_01/analysis'] + [f'outer_01/problems/p0{p}/inner_0{r}' for p in (1,2,3) for r in (1,2,3)]
        stages += ['outer_01/programs','outer_01/maintenance','outer_02/analysis']
        for name in stages:
            first = calls.conversation_turn(name, name+'_first')
            # A native provider assigns its own real thread after the first turn.
            native_id = name+'-native-thread'
            publish(root/'calls'/identity(name+'_first')/'response.json', dict(payload=dict(session_id=native_id)))
            publish(Path(first['conversation_root'])/'native_thread.json', dict(session_id=native_id))
            second = calls.conversation_turn(name, name+'_recover')
            self.assertEqual(second['session_id'], native_id)
            self.assertEqual([first['turn'],second['turn']], [1,2])
            self.assertEqual(calls.conversation_turn(name, name+'_recover'), second)
        self.assertEqual(len(list((root/'conversations/stages').rglob('native_thread.json'))),len(stages))
        for name in ('motion','outer','../target','outer_01/nope/target','/outer_01/analysis'):
            with self.assertRaisesRegex(RuntimeError,'invalid logical stage'):
                calls.conversation_turn(name,'invalid')

    def test_mps_recovery_joins_slots_and_only_touches_this_tasks_gpu(self):
        cache = SimpleNamespace(workers=4, gpus=[7]*4, resume=False)
        finished = threading.Event(); completed = {}; lock = threading.Lock(); recovered = []
        entered=threading.Barrier(4);failed=threading.Event();active=[0]
        jobs = [('program', None, seed) for seed in range(1,9)]
        def run(job):
            seed = job[2]
            with lock:active[0]+=1
            try:
                if not cache.resume:
                    if seed<=4:entered.wait(timeout=5)
                    if seed==1:
                        failed.set()
                        raise NativeExecutionError('lost client acknowledgement')
                    self.assertTrue(failed.wait(5))
                with lock:
                    completed[seed] = completed.get(seed,0)+1
                    if {2,3,4} <= completed.keys():finished.set()
                return seed
            finally:
                with lock:active[0]-=1
        def quarantined(gpus):
            self.assertEqual(gpus, [7]*4)
            return ['7']
        def recover(gpu):
            self.assertTrue(finished.is_set(), 'recovery overlapped a running sibling slot')
            self.assertEqual(active[0],0)
            recovered.append(gpu)
        with patch('robolab.benchmark.cuda_mps.quarantined_mps_gpus', side_effect=quarantined), \
                patch('robolab.benchmark.cuda_mps.recover_quarantined_mps', side_effect=recover):
            rows = run_native_slots(jobs,cache,run)
        self.assertEqual(sorted(rows), list(range(1,9)))
        self.assertEqual(recovered, ['7'])
        self.assertTrue(cache.resume)

    def test_infrastructure_failure_stops_pending_dispatch_until_original_recovery(self):
        cache=SimpleNamespace(workers=1,gpus=[4],resume=False)
        jobs=[('program',None,seed) for seed in range(1,5)];calls=[];retired=[]
        def run(job):
            calls.append((cache.resume,job[2]))
            if not cache.resume:raise NativeExecutionError('infrastructure fault')
            self.assertEqual(retired,[True])
            return job[2]
        cache.retire_native=lambda:retired.append(True)
        with patch('robolab.benchmark.cuda_mps.quarantined_mps_gpus',return_value=[]):
            self.assertEqual(run_native_slots(jobs,cache,run),[1,2,3,4])
        self.assertEqual(calls,[(False,1),(True,1),(True,2),(True,3),(True,4)])

    def test_unhandled_fault_or_cancel_stops_dispatch_without_automatic_recovery(self):
        for failure in (RuntimeError('damaged frozen input'),KeyboardInterrupt('cancel')):
            cache=SimpleNamespace(workers=1,gpus=[4],resume=False);calls=[]
            def run(job):
                calls.append(job[2])
                raise failure
            with patch('robolab.benchmark.cuda_mps.quarantined_mps_gpus') as recover:
                with self.assertRaises(type(failure)):
                    run_native_slots([('program',None,i) for i in (1,2,3)],cache,run)
            self.assertEqual(calls,[1]);recover.assert_not_called()
            self.assertFalse(cache.resume)

    def test_isolated_native_failure_retries_without_resetting_healthy_mps(self):
        cache = SimpleNamespace(workers=2, gpus=[4]*2, resume=False)
        jobs = [('program', None, seed) for seed in (1, 2)]
        trusted = {}; attempts = []
        def run(job):
            seed = job[2]
            if seed in trusted:
                return trusted[seed]
            attempts.append(seed)
            if seed == 1 and not cache.resume:
                raise NativeExecutionError('isolated PhysX allocator failure')
            trusted[seed] = seed
            return seed
        with patch('robolab.benchmark.cuda_mps.quarantined_mps_gpus', return_value=[]), \
                patch('robolab.benchmark.cuda_mps.recover_quarantined_mps') as reset:
            rows = run_native_slots(jobs, cache, run)
        self.assertEqual(sorted(rows), [1, 2])
        self.assertEqual(attempts.count(1), 2)
        self.assertEqual(attempts.count(2), 1)
        reset.assert_not_called()

    def test_persistent_isolated_native_failure_reports_after_one_retry(self):
        cache = SimpleNamespace(workers=1, gpus=[4], resume=False)
        calls = []
        def run(job):
            calls.append(job)
            raise NativeExecutionError('process cleanup is still unconfirmed')
        with patch('robolab.benchmark.cuda_mps.quarantined_mps_gpus', return_value=[]), \
                patch('robolab.benchmark.cuda_mps.recover_quarantined_mps') as reset:
            with self.assertRaisesRegex(NativeExecutionError, 'still unconfirmed'):
                run_native_slots([('program', None, 1)], cache, run)
        self.assertEqual(len(calls), 2)
        reset.assert_not_called()

    def test_native_workers_share_gpu_queue_when_seed_groups_have_unequal_cost(self):
        cache = SimpleNamespace(workers=2, gpus=[4, 4], resume=False)
        reached_five = threading.Event()
        def run(job):
            seed = job[2]
            if seed == 1:
                self.assertTrue(reached_five.wait(5), 'idle worker could not take seed 5')
            if seed == 5:
                reached_five.set()
            return seed
        rows = run_native_slots([('program', None, s) for s in range(1, 7)], cache, run)
        self.assertEqual(sorted(rows), list(range(1, 7)))

    def test_native_shared_queues_preserve_gpu_assignment_and_worker_limit(self):
        cache = SimpleNamespace(workers=4, gpus=[4, 4, 7, 7], resume=False)
        barrier = threading.Barrier(4, timeout=5)
        owners = {}; counts = {}; peak = {}; lock = threading.Lock()
        def run(job):
            seed = job[2]; gpu = cache.gpus[(seed-1) % cache.workers]
            worker = threading.get_ident()
            with lock:
                if worker in owners:
                    self.assertEqual(owners[worker], gpu)
                owners[worker] = gpu
                counts[gpu] = counts.get(gpu, 0)+1
                peak[gpu] = max(peak.get(gpu, 0), counts[gpu])
            barrier.wait()
            with lock:
                counts[gpu] -= 1
            return seed
        # GPU 7 workers must bypass pending GPU 4 jobs, not consume them.
        rows = run_native_slots([('program', None, s) for s in [1, 2, 5, 6, 3, 4, 7, 8]], cache, run)
        self.assertEqual(sorted(rows), list(range(1, 9)))
        self.assertEqual(peak, {4: 2, 7: 2})

    def test_campaign_completes_validation_heldout_and_task_batch_barrier(self):
        root = work(); source = root/'fix.py'; source.write_text('# fixed source\n')
        tids = ['one','two','three','four']
        config = dict(ours=dict(DEFAULTS, task_batch_size=3, max_outer_rounds=1),
            selected_tasks=[dict(task_id=t,task_file='single_skill_tasks/'+t+'.py',tier='single_skill') for t in tids],
            runtime=dict(gpu_groups=[[4],[5],[6]],workers_per_task=4,execution_seconds=dict(single_skill=300)),
            deployment=dict(python=PYTHON),model=dict(name='controlled'),
            seeds=dict(development=list(range(1,13)),validation=list(range(13,25)),evaluation=list(range(25,49))))
        api=[dict(tool_id='lift2.observe@1',name='observe')]
        manifests={t:dict({field:'fixed' for field in EXECUTION_FIELDS},task_id=t,
            dev_seeds=config['seeds']['development'],public_api=api,task_instruction='Controlled task',
            agent_assets=dict(files={},entities={}),initial=dict(path=str(source),public_files={})) for t in tids}
        native_calls=[]; stages=[]; task_starts=[]; guard=threading.Lock()
        class Native:
            def __init__(self, task_root, cfg, task, gpus, **kwargs):
                self.config,self.task,self.gpus=cfg,task,gpus
                self.root=task_root
            def run(self,bundle,physical,directory,sequence,*,phase='ours_development'):
                if phase=='ours_heldout' and not (self.root/'final/selection.json').is_file():
                    raise AssertionError('held-out started before selection was persisted')
                seed=physical['seed']; tid=self.task['task_id']
                with guard:native_calls.append((tid,phase,bundle['program_id'],seed))
                monitor=directory/'monitor.json'
                publish(monitor,dict(calls=[],contexts=[dict(capture_id='capture_1',operation='observe',observation={})]))
                trace=directory/'trace.json'
                publish(trace,dict(complete=True,files={str(monitor):hashlib.sha256(monitor.read_bytes()).hexdigest()},
                    tool_call_index=[],monitor_ref=str(monitor)))
                trial=dict(status='complete',instance_id=seed,task_completed=False,execution_success=True,
                           execution_wall_seconds=.01,model='controlled',reward=0.)
                return dict(execution_id=identity([tid,phase,bundle['program_id'],seed,sequence]),
                    execution_key=execution_key(physical),original_execution_manifest=physical,
                    task_id=tid,seed_id=seed,source_program_hash=bundle['program_hash'],
                    attempt_sequence=sequence,origin='real_execution',phase=phase,
                    terminal_label='F',trusted_terminal=True,process_tree_stopped=True,progress=0.,
                    trace_ref=str(trace),trace_checksum=hashlib.sha256(trace.read_bytes()).hexdigest(),
                    tool_call_index=[],native_trial=trial)
        class Services(TaskServices):
            def __init__(self,*args):
                super().__init__(*args)
                with guard:task_starts.append((self.task['task_id'],len(self.prior_waves)))
                def deliver(job,**kwargs):
                    workspace=kwargs['workspace']; submission=workspace/'outputs/submission'
                    packet=read_json(workspace/'inputs/stage_context.json')
                    for helper in ('ours_public_api.py','packet_reader.py'):
                        if not (workspace/'inputs'/helper).is_file():raise AssertionError('missing self-test interface '+helper)
                    if (workspace/'inputs/ours_critic_api.py').exists():raise AssertionError('private critic API leaked')
                    role='A4' if workspace.parent.name=='programs' else 'A5'
                    with guard:stages.append((self.task['task_id'],role,packet))
                    self_test_paths=[p.relative_to(workspace/'inputs').parts[0]
                                     for p in (workspace/'inputs').rglob('*.json')]
                    self_test = {'results','diagnostics','cases','preview'} & set(self_test_paths)
                    if self_test:raise AssertionError('offline records leaked to global package')
                    if role=='A4':
                        (submission/'program').mkdir(exist_ok=True)
                        write_program((submission/'program/policy.py').parent, 'def run_task(public,tools): pass\n', aliases=[])
                    else:(submission/'pool_update.json').write_text('{}')
                    from robolab.benchmark.stage_tools import StageTools
                    result=json.loads(StageTools(workspace,kwargs['host_tools']).execute('self_test',{}))
                    if not result['passed']:raise AssertionError(result)
                    return dict(process_stop_cause='returned',process_tree_stopped=True)
                self.stages.backend.run=deliver
        def program_only_analysis(service, outer, *args):
            publish(service.root/f'outer_{outer:02d}/analysis_summary.json',dict(problem_count=0,problem_ids=[],
                integration_note='Use the existing public interfaces and repair program integration.',kind='agent_judgment',
                manifest_identity='fixture-sealed-manifest',source_stage=f'outer_{outer:02d}/analysis'))
            return {}
        with patch('policies.ours.tool_pool.services.NativeTrials',Native), \
                patch('policies.ours.campaign.public_tool_catalog',return_value=api), \
                patch.object(OursCampaign,'_manifest',lambda campaign,task:manifests[task['task_id']]), \
                patch('policies.ours.tool_pool.evaluation.native_config_hash',side_effect=lambda c,t,p:p), \
                patch('policies.ours.tool_pool.controller.read_analysis_summary',side_effect=lambda root,outer:read_json(root/f'outer_{outer:02d}/analysis_summary.json')), \
                patch('policies.ours.tool_pool.controller._search_problems',side_effect=program_only_analysis):
            campaign=OursCampaign(config,root/'campaign',fix_source=root,services_type=Services)
            self.assertEqual(campaign.run(),0)
            count=len(native_calls)
            # Resume reuses the complete frozen phases; no physical trial is replayed.
            campaign=OursCampaign(config,root/'campaign',fix_source=root,services_type=Services,resume=True)
            self.assertEqual(campaign.run(),0)
            self.assertEqual(len(native_calls),count)
        self.assertEqual([t for t,_ in task_starts[:4]][-1],'four')
        for tid in tids:
            report=read_json(root/'campaign/tasks'/tid/'final/report.json')
            frozen=read_json(root/'campaign/tasks'/tid/'freeze.json')
            self.assertEqual(report['status'],'complete')
            self.assertEqual(report['evaluation']['winner'], frozen['final'])
            self.assertEqual(report['evaluation']['selected_result']['trial_count'],24)
            calls=[call for call in native_calls if call[0]==tid]
            self.assertEqual(sum(call[1]=='ours_validation' for call in calls),24)
            self.assertEqual(sum(call[1]=='ours_heldout' for call in calls),24)
            self.assertTrue(all(call[2]==frozen['final'] for call in calls if call[1]=='ours_heldout'))
        self.assertEqual(read_json(root/'campaign/state.json')['tasks'],{t:dict(status='complete') for t in tids})
        self.assertTrue((root/'campaign/library/batches/batch_02/merge.json').is_file())

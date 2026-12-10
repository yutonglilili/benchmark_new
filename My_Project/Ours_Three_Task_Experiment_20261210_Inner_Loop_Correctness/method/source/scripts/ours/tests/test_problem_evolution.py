from test_tool_pool import tool_contract, critic_contract
"""v5 real CPU preparation/scoring/building; provider and physics are fixtures."""
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_tool_pool import work, PYTHON, write_program
from test_current_protocol import indexed, PREPARE, CRITIC
from policies.ours.tool_pool.agent import Stages, DeliveryError
from policies.ours.tool_pool.builder import Builder
from policies.ours.tool_pool.config import DEFAULTS, resolve_config
from policies.ours.tool_pool.controller import _search_problems, run_task
from policies.ours.tool_pool.delivery import candidate_names, problem_manifest
from policies.ours.tool_pool.pool import Pool
from policies.ours.tool_pool.preparation import prepare, problem_capability
from policies.ours.tool_pool.sandbox import IsolatedCalls
from policies.ours.tool_pool.search import ProblemSearch
from policies.ours.tool_pool.services import TaskServices
from policies.ours.tool_pool.storage import publish, read_json
from robolab.benchmark.stage_tools import StageTools


def problem(n=1, q='perception'):
    return dict(id=f'p{n:02d}',Q=q,
                problem='Estimate the observed scalar robustly',use_plan='Read observe.value, call on that context and consume value in the next move')


def service_fixture(count=1, ready=True, q_sequence=None, interleaved_checks=False):
    root=work(); task=root/'ours/tasks/fixture'; shared=root/'ours/library'
    pool=Pool(shared,[])
    svc=TaskServices.__new__(TaskServices)
    svc.root,svc.shared,svc.pool,svc.outer=task,shared,pool,1
    svc.seed=0;svc.seeds=list(range(1,13));svc.formal=pool.load(pool.initial)
    svc.calls=IsolatedCalls(task/'offline',python=PYTHON,execution_seconds=10)
    svc.manifest=dict(public_api=[],dependency_lock_hash='fixture',task_instruction='scalar task')
    svc.builder=Builder(task,pool,svc.manifest)
    svc.method=dict(DEFAULTS,max_outer_rounds=1);svc.cache=None;svc.prior_waves=[]
    svc.task=dict(task_id='fixture',task_file='single_skill_tasks/fixture.py')
    svc.stages=Stages(task,{},3000,None)
    contexts=[dict(context=dict(operation='observe',args=[],kwargs={},observation={'value':n}),seed=n,
                   execution_id=f'fix_{n}',capture_id=f'capture_{n}',source={},outcome='failure',program='fix') for n in (1,2)]
    index=indexed(root,contexts)
    svc.contexts=lambda waves:index
    def packet(waves,q,role,reference,**kwargs):
        files={}; formal=svc.describe(svc.offered_tools(),files)
        return dict(task_instruction='scalar',formal_tools=formal,history={'traces':[]},current_program=None),files
    svc.packet=packet
    def analysis_packet(waves, reference, contexts=None):
        # This fixture replaces execution/record publication; still exercise the
        # production direction summary against explicit frozen input identities.
        issued = [dict(w, wave_id=w.get("wave_id", f"fixture-{i}"), interpretation_revision="fixture",
            rows=[(dict(trace_checksum="fixture",classification_ref="fixture",registry_id="fixture",effects=[]) | r)
                  for r in w["rows"]]) for i,w in enumerate(waves)]
        return TaskServices.analysis_packet(svc, issued, reference, contexts)
    svc.analysis_packet=analysis_packet
    svc.lightweight_packet=lambda waves,reference,role,contexts=None: svc.packet(waves,None,role,reference)
    roles=[];prepared=[]
    svc.seen_packets=[]
    def backend(job,*,workspace,host_tools=None,**kwargs):
        packet=read_json(workspace/'inputs/stage_context.json')
        role=read_json(workspace.parent/'capability.json')['role']
        svc.seen_packets.append((role,packet))
        roles.append((role,str(workspace)))
        draft=workspace/'outputs/submission'
        if role=='A12':
            manifest=dict(problems=[problem(n, q=q_sequence[n-1] if q_sequence else "perception") for n in range(1,count+1)])
            if not count:
                manifest['integration_note']='Observed scalar API already supplies the value; update the consumer branch and retain uncertainty about the remaining task failure.'
            publish(draft/'problems.json',manifest)
            host=StageTools(workspace,host_tools)
            for n in range(1,count+1):
                folder=draft/'problems'/f'p{n:02d}';folder.mkdir(parents=True)
                publish(folder/'target.json',tool_contract(dict(objective=f'Estimate value {n}',context_operations=['observe'],output_schema={'normal':{},'rejection':None})))
                (folder/'prepare_inputs.py').write_text(PREPARE)
                result=json.loads(host.execute('prepare_cases',{'problem_id':f'p{n:02d}'}))
                if not result.get('ok'):raise AssertionError(result)
                prepared.append((n,result))
                publish(folder/'critic.json',critic_contract({}))
                code=CRITIC.replace('"ready":False','"ready":'+(ready if isinstance(ready,str) else str(ready)))
                (folder/'critic.py').write_text(code)
                fixture_rows=[]
                for fid,value in [('better',2),('worse',0),('boundary',1)]:
                    is_ready=ready if type(ready) is bool else value>=10
                    fixture_rows.append(dict(id=fid,role=fid,pair_id="scalar_pair",answer_source={"kind":"analytic_literal","explanation":"Analytic identity: score equals output value; READY supplied independently by fixture."},case_ref='case_01',output={'value':value},
                        expected=dict(score_min=value,score_max=value,ready=is_ready)))
                fixture_rows.extend([
                    dict(id='preparation',prepare_from_context=True,case=dict(inputs={'value':7},context={'observation':{'value':7}}),
                        expected=dict(evaluation_status='quality'),answer_source=dict(kind='analytic_literal',explanation='Independent scalar extraction from the public return.')),
                    dict(id='quality_event',event=dict(checker_id='goal_1',goal_kind='output_quality',public_context={},
                        checkpoint=dict(reached=True,event='subject_output_available'),subjects=[dict(inputs={},output={},subject_role='output')]),
                        references={},expected=dict(status='pass'),answer_source=dict(kind='analytic_literal',explanation='Explicit scalar checker assertion.'))])
                (folder/'critic_fixtures.jsonl').write_text('\n'.join(json.dumps(r) for r in fixture_rows)+'\n')
                if interleaved_checks:
                    result=json.loads(host.execute('self_test',{'problem_id':f'p{n:02d}'}))
                    if not result.get('passed'):raise AssertionError(result)
            # Exercise the actual published loader and jailed batch test.
            for n in ([] if interleaved_checks else range(1,count+1)):
                result=json.loads(host.execute('self_test',{'problem_id':f'p{n:02d}'}))
                if not result.get('passed'):raise AssertionError(result)
        elif role=='A3':
            publish(draft/'submit.json',dict(candidates=['one','two','three']))
            for i,name in enumerate(['one','two','three'],1):
                folder=draft/name;folder.mkdir()
                (folder/'tool.py').write_text(f'def run(inputs): return {{"value":{i+10*(packet["inner"]-1)}}}\n')
                publish(folder/'card.json',dict(name='scalar estimate',purpose='Reusable scalar computation'))
        elif role=='A4':
            catalog=read_json(workspace/'inputs'/packet['candidates_file'])
            ids=[c['problem_id'] for c in catalog.values()]
            variants=[dict(folder='baseline',candidates=[],relation='shared_control')]
            for pid in ids:
                variants.append(dict(folder=pid,candidates=[pid],relation='tool_ablation'))
            for row in variants:
                folder=draft/row['folder'];folder.mkdir()
                code='def run_task(public, tools):\n    pass\n'
                if row['candidates']:
                    alias=next(c['selection_name'] for c in catalog.values() if c['problem_id']==row['candidates'][0])
                    code=f'def run_task(public, tools):\n    with tools.effect({{}}) as scope:\n        return scope.call({alias!r})\n'
                write_program((folder/'policy.py').parent, code, aliases=[alias] if row['candidates'] else [])
        elif role=='A5':
            catalog=read_json(workspace/'inputs'/packet['candidates_file'])
            publish(draft/'pool_update.json',dict(add=[c['selection_name'] for c in catalog.values()]))
        if role != 'A12':
            result=json.loads(StageTools(workspace,host_tools).execute('self_test',{}))
            if not result.get('passed'):raise AssertionError(result)
        return dict(process_stop_cause='returned',process_tree_stopped=True)
    svc.stages.backend.run=backend
    return svc,roles,prepared


class ProblemEvolution(unittest.TestCase):
    def test_manifest_limits_and_three_distinct_folders(self):
        for n in (1,2,3):self.assertEqual(len(problem_manifest(dict(problems=[problem(i) for i in range(1,n+1)]))),n)
        for rows in ([],[problem(i) for i in range(1,5)],[problem(2)]):
            with self.assertRaises(ValueError):problem_manifest(dict(problems=rows))
        self.assertEqual(set(problem_manifest(dict(problems=[problem()]))[0]),{'id','Q','problem','use_plan'})
        self.assertEqual(problem_manifest(dict(problems=[],integration_note='Repair the existing consumer.')),[])
        for note in (None,False,0,[],{},'','   ','x'*4001):
            with self.assertRaises(ValueError):problem_manifest(dict(problems=[],integration_note=note))
        for names in ([],['a'],['a','b'],['a','b','c','d'],['a','a','b'],['../a','b','c']):
            with self.assertRaises(ValueError):candidate_names(names)
        self.assertEqual(candidate_names(['a','b','c']),['a','b','c'])
        with self.assertRaises(ValueError):resolve_config({'protocol_id':'ours-tool-pool-v5-problem-evolution'},list(range(12)))
        with self.assertRaises(ValueError):resolve_config({'direction_round_allocation':{}},list(range(12)))
        self.assertEqual(resolve_config({},list(range(12)))["max_inner_rounds"],3)
        for cap in (0,4,True,"1"):
            with self.assertRaises(ValueError):resolve_config({'max_inner_rounds':cap},list(range(12)))

    def test_explicit_one_inner_round_keeps_three_candidates_top1_and_frozen_cases(self):
        svc,roles,_=service_fixture(ready=False)
        svc.method=resolve_config(dict(max_inner_rounds=1,max_outer_rounds=2),svc.seeds)
        wave=dict(fresh=[],rows=[dict(program_id='fix',seed=n,execution_id=f'fix_{n}',task_outcome='failure',progress=0,calls=[]) for n in (1,2)])
        result=_search_problems(svc,1,[wave],None,{})
        self.assertEqual([role for role,_ in roles],['A12','A3'])
        self.assertEqual(len(result),1)
        root=svc.root/'outer_01/problems/p01'
        exit=read_json(root/'search_exit.json')
        self.assertEqual((exit['inner_cap'],exit['inner_used'],exit['stop_reason']),(1,1,'MAX_ROUNDS'))
        receipt=read_json(root/'inner_01/receipt.json')
        self.assertEqual(len(receipt['new_versions']),3)
        self.assertFalse(receipt['ready'])
        self.assertEqual(receipt['epoch_id'],read_json(root/'problem_state.json')['epoch_id'])
        self.assertFalse((root/'inner_02').exists())

    def test_one_analysis_same_q_independence_ready_and_resume(self):
        svc,roles,prepared=service_fixture(2)
        wave=dict(fresh=[],rows=[dict(program_id='fix',seed=n,execution_id=f'fix_{n}',task_outcome='failure',progress=0,calls=[]) for n in (1,2)])
        result=_search_problems(svc,1,[wave],None,{})
        self.assertEqual(len(result),2)
        self.assertEqual([r for r,_ in roles].count('A12'),1)
        self.assertEqual([r for r,_ in roles].count('A3'),2)
        states=[read_json(svc.root/f'outer_01/problems/p0{n}/problem_state.json') for n in (1,2)]
        self.assertNotEqual(states[0]['epoch_id'],states[1]['epoch_id'])
        self.assertTrue(set(states[0]['case_ids']).isdisjoint(states[1]['case_ids']))
        for n,state in enumerate(states,1):
            path=svc.root/f'outer_01/problems/p0{n}'
            self.assertEqual(read_json(path/'search_exit.json')['stop_reason'],'READY')
            self.assertFalse((path/'inner_02').exists())
            cfg=state['preparation_capability']
            self.assertEqual(prepare(cfg,cfg['workspace'],None)['case_count'],2)
            self.assertEqual(state['facts']['final_contract']['Q'],['perception'])
        # Re-entering the outer search reuses the sealed stage and handoffs.
        count=len(roles)
        self.assertEqual(_search_problems(svc,1,[wave],None,{}),result)
        self.assertEqual(len(roles),count)
        cfg=states[0]['preparation_capability'];workspace=Path(cfg['workspace'])
        target=workspace/'outputs/submission/problems/p01/target.json'
        # Stage outputs were sealed; attempt against a fresh mutable copy instead.
        copy=work();(copy/'outputs/submission/problems/p01').mkdir(parents=True)
        (copy/'outputs/submission/problems/p01/target.json').write_bytes(target.read_bytes())
        (copy/'outputs/submission/problems/p01/prepare_inputs.py').write_text(PREPARE+'# changed\n')
        with self.assertRaisesRegex(ValueError,'frozen'):prepare(cfg,copy,None)
        with self.assertRaises(ValueError):problem_capability(cfg,workspace,'../../heldout')

    def test_elite_ties_reuse_scores_and_max_rounds(self):
        svc,_,_=service_fixture()
        search=ProblemSearch(svc,1,problem(),{}, {},[],{})
        search.result_rows={'old':[{'seed':1,'score':2}],'new':[{'seed':1,'score':2}],'ready_low':[{'seed':1,'score':1,'ready':True}]}
        search.case_plan=[dict(case_id='x',seed=1,evaluation_status='quality',reason='fixture')]
        for rows in search.result_rows.values():
            for row in rows:row.update(case_id='x',evaluation_status='scored',hard_contract_ok=True,ready=row.get('ready',False))
        search.versions={'old':(1,0),'new':(2,0),'ready_low':(2,1)};search.champion='old'
        self.assertEqual(search.ranked()[0],'old')
        search.cases=[{'case_id':'x'}];search.epoch='epoch';search.problem_state={};search.preparation_version='prep'
        search.target={};search.contract={};search.prepare='';search.critic=critic_contract({'parameters':{}});search.critic_code=''
        calls=[]
        search.stage_call=lambda *args:calls.append(args[1])
        search.score_all=lambda:None;search.final=lambda:{'old':{}}
        self.assertEqual(search.run(),{'old':{}})
        self.assertEqual(calls,['inner_01','inner_02','inner_03'])
        self.assertEqual(read_json(search.root/'search_exit.json')['stop_reason'],'MAX_ROUNDS')

    def test_complete_outer_cpu_pipeline_and_fix_incumbent(self):
        self.complete_outer(1,1)

    def test_five_program_only_rounds_keep_a4_execution_a5_and_next_a12(self):
        self.complete_outer(0,5)

    def complete_outer(self, count, outer_cap):
        svc,roles,_=service_fixture(count)
        private='HOST_PRIVATE_SCORER_AND_MIGRATION_SENTINEL_13f27a17'
        svc.manifest['private_completion_spec']={'scorer_source':private,'threshold':private,'evaluation_revision':private}
        svc.method['max_outer_rounds']=outer_cap
        initial=svc.builder.seal({'code.py':'pass\n','tool_requirements.json':'{"aliases":[]}'},dict(tools={},aliases={},api={},sites=[]))
        svc.builder.initial=lambda:initial
        matrices=[];evidence={}
        def execute(programs,incumbent,*args,**kwargs):
            matrices.append(incumbent['program_id'] if incumbent else None)
            rows=[]
            for bundle in {p['program_id']:p for p in programs+([incumbent] if incumbent else [])}.values():
                sites=bundle['registry']['sites']
                for seed in svc.seeds:
                    calls=[];effects=[]
                    for site in sites:
                        v=site['version'];ep=read_json(svc.shared/'epochs'/(site['epoch_id']+'.json'))
                        goal=ep['contract']['primary_goal_ids'][0]
                        calls.append(dict(invocation_id='call',version=v,status='returned'))
                        effects.append(dict(effect_id='effect',subjects=['call'],goal_id=goal,epoch_id=site['epoch_id'],status='pass'))
                    rows.append(dict(task_id='fixture',program_id=bundle['program_id'],seed=seed,
                                     execution_id=f'{bundle["program_id"]}_{seed}',calls=calls,effects=effects,
                                     task_outcome='success' if seed <= (8 if sites else 4) else 'failure',progress=float(bool(sites))))
                    from test_tool_pool import trace_row
                    row=rows[-1];eid=row['execution_id']
                    if eid not in evidence:
                        folder=svc.root/'public-facts-fixture'/eid;folder.mkdir(parents=True)
                        monitor=folder/'monitor.json';publish(monitor,dict(calls=[],contexts=[]))
                        trace=folder/'trace.json';publish(trace,dict(files={},monitor_ref=str(monitor)))
                        evidence[eid]=trace_row(trace,monitor,execution=eid,seed=seed,
                            program=bundle['program_id'],outcome=row['task_outcome'],task_id='fixture')
                    row.update(evidence[eid])
            return dict(complete=True,rows=rows)
        svc.wave=lambda matrix,programs,incumbent,outer,**kwargs:dict(wave_id=f'w{outer}',interpretation_revision="fixture",outer=outer,rows=matrix['rows'],fresh=matrix['rows'])
        svc.stats=lambda *args,**kwargs:{}
        svc.evaluate_frozen=lambda initial,final,state:dict(final=final['program_id'])
        with patch('policies.ours.tool_pool.controller.execute_wave',side_effect=execute):
            _,ref=run_task(svc,svc.pool.initial)
        self.assertEqual([r for r,_ in roles],(['A12','A3','A4','A5'] if count else ['A12','A4','A5'])*outer_cap)
        self.assertEqual(matrices[:2],[None,initial['program_id']])
        self.assertEqual(len(matrices),outer_cap+1)
        self.assertEqual(len(svc.pool.load(ref)['tools']),count)
        for role,workspace in roles:
            for file in (Path(workspace)/'inputs').rglob('*'):
                if file.is_file():
                    self.assertNotIn(private.encode(),file.read_bytes(),str(file))
                    self.assertNotIn('robolab/tasks/',str(file.relative_to(Path(workspace)/'inputs')))
                    self.assertNotEqual(file.name,'fix_evaluation_revisions.json')
        for role,packet in svc.seen_packets:
            if role in ('A4','A5'):
                self.assertEqual(packet['analysis_summary']['problem_count'],count)
                self.assertEqual(packet['analysis_summary']['kind'],'agent_judgment')
            if not count and role=='A12' and 'previous_maintenance' in packet:
                self.assertEqual(packet['previous_analysis']['problem_count'],0)
                self.assertIn('consumer branch',packet['previous_analysis']['integration_note'])
        self.assertFalse((svc.root/'outer_01/trial_report.json').exists())
        self.assertFalse((svc.root/'outer_01/program_plan.json').exists())
        self.assertFalse((svc.root/'outer_01/direction_budget.json').exists())

    def test_agent_may_add_unknown_or_untested_candidate_with_structural_checks(self):
        svc,_,_=service_fixture()
        impl=dict(code='def run(x): return x',prepare=PREPARE,public_dependencies=[],
                  contract=tool_contract(dict(primary_goal_ids=['goal'],Q=['perception'])))
        v=svc.pool.store_tool(impl,{})
        candidates={v:dict(evaluation='ev',epoch_id='epoch',problem_id='p01')}
        accepted=svc.pool.transaction(svc.pool.initial,candidates,dict(add=['new']),'wave','stats',selections={'new':v})
        self.assertIn(v,svc.pool.load(accepted)['tools'])
        with self.assertRaises(DeliveryError):
            svc.pool.transaction(accepted,candidates,dict(remove=['new'],add=['missing']),'later','stats',selections={'new':v})
        self.assertIn(v,svc.pool.load(accepted)['tools'])
        removed=svc.pool.transaction(accepted,{},dict(remove=['old']),'later','stats',selections={'old':v})
        self.assertNotIn(v,svc.pool.load(removed)['tools'])
        self.assertTrue((svc.shared/'artifacts'/(v+'.json')).exists())

    def test_alias_inheritance_unpromoted_dependency_and_conflict(self):
        svc,_,_=service_fixture()
        def tool(value):
            v=svc.pool.store_tool(dict(code=f'def run(x): return {value}',prepare=PREPARE,public_dependencies=[],
                                      contract=tool_contract(dict(primary_goal_ids=[],Q=['perception']))),{})
            return v,dict(version=v,locked=False,evaluation='ev',epoch_id='epoch',checkers=[],reference_profiles=[])
        a,old=tool(1);b,new=tool(2)
        publish(svc.shared/'epochs/epoch.json',dict(critic=dict(effect_checkers=[],references=[])))
        draft=work();write_program((draft/'policy.py').parent, 'def run_task(public,tools): return tools.call("candidate_01")', aliases=['candidate_01'])
        incumbent=svc.builder.build(draft,{a:old},{'candidate_01':a})
        candidates={b:dict(new,problem_id='p01',selection_name='trial_w02_p01')}
        offered,aliases=svc.program_tools(candidates,candidates,incumbent)
        self.assertEqual(aliases['candidate_01'],a)
        copied=svc.builder.build(draft,offered,{'trial_w02_p01':b},inherited=incumbent)
        self.assertEqual(copied['registry']['aliases']['candidate_01'],a)
        self.assertIn(a,copied['registry']['tools'])
        with self.assertRaises(DeliveryError):svc.builder.build(draft,offered,{'candidate_01':b},inherited=incumbent)
        with self.assertRaises(DeliveryError):svc.program_tools({b:new},{b:dict(new,selection_name='candidate_01')},incumbent)
        self.assertNotIn(a,svc.formal['tools'])
        Builder.verify(incumbent)

    def test_w0_all_success_invokes_no_agents_and_keeps_fix(self):
        svc,roles,_=service_fixture()
        initial=svc.builder.seal({'code.py':'pass\n','tool_requirements.json':'{"aliases":[]}'},dict(tools={},aliases={},api={},sites=[]))
        svc.builder.initial=lambda:initial
        rows=[dict(program_id=initial['program_id'],seed=s,execution_id=str(s),task_outcome='success',progress=1.) for s in svc.seeds]
        svc.wave=lambda *args,**kwargs:dict(rows=rows,fresh=rows,wave_id='w0')
        svc.evaluate_frozen=lambda initial,final,freeze:freeze
        with patch('policies.ours.tool_pool.controller.execute_wave',return_value={'complete':True}):
            freeze,_=run_task(svc,svc.pool.initial)
        self.assertEqual(roles,[])
        self.assertEqual(freeze['reason'],'DEVELOPMENT_ALL_SUCCESS')
        self.assertIsNone(freeze['final'])
        self.assertEqual(freeze['evolution_status'],'NOT_ENTERED')

    def test_second_round_ready_and_three_problem_nine_round_cache(self):
        for count,ready,expected_rounds in ((1,"output['value']>=10",2),(3,False,9)):
            svc,roles,_=service_fixture(count,ready)
            wave=dict(fresh=[],rows=[dict(program_id='fix',seed=n,execution_id=f'fix_{n}',task_outcome='failure',progress=0,calls=[]) for n in (1,2)])
            original=IsolatedCalls.execute;counted=[]
            def counting(calls,mode,*args,**kwargs):
                if str(calls.root).endswith('/problems/p01/offline'):
                    counted.append(mode)
                return original(calls,mode,*args,**kwargs)
            with patch.object(IsolatedCalls,'execute',new=counting):
                candidates=_search_problems(svc,1,[wave],None,{})
            self.assertEqual(len(candidates),count)
            self.assertEqual([r for r,_ in roles].count('A12'),1)
            self.assertEqual([r for r,_ in roles].count('A3'),expected_rounds)
            self.assertEqual(counted.count('tool'),12 if count==1 else 18)
            self.assertEqual(counted.count('critic'),12 if count==1 else 18)
            exit=read_json(svc.root/'outer_01/problems/p01/search_exit.json')
            self.assertEqual(exit['stop_reason'],'READY' if count==1 else 'MAX_ROUNDS')
            self.assertEqual(exit['inner_used'],2 if count==1 else 3)
            self.assertEqual(len({path for role,path in roles if role=='A3'}),expected_rounds)

    def test_no_compatible_problem_cannot_pass_analysis(self):
        from policies.ours.tool_pool.search import Analysis
        svc,roles,_=service_fixture()
        analysis=Analysis(svc,1,dict(formal_tools={}),{},svc.contexts([]),{})
        draft=work();publish(draft/'problems.json',dict(problems=[problem()]))
        folder=draft/'problems/p01';folder.mkdir(parents=True)
        publish(folder/'target.json',tool_contract(dict(objective='unavailable',context_operations=['observe'],output_schema={'normal':{},'rejection':None})))
        (folder/'prepare_inputs.py').write_text('def prepare_inputs(context): return {}')
        with self.assertRaisesRegex(DeliveryError,'prepare_cases'):analysis.accept(draft)
        empty=work();publish(empty/'problems.json',dict(problems=[]))
        with self.assertRaisesRegex(ValueError,'integration_note'):analysis.accept(empty)
        for entries in ([problem(),dict(problem(2),use_plan='')],[problem(),problem()],
                        [problem(),problem(3)]):
            bad=work();publish(bad/'problems.json',dict(problems=entries))
            with self.assertRaises(ValueError):analysis.accept(bad)

    def test_zero_problems_skips_direction_packets_and_worker_pool_and_resumes(self):
        svc,roles,_=service_fixture(0)
        wave=dict(fresh=[],rows=[dict(program_id='fix',seed=1,execution_id='fix_1',task_outcome='failure',progress=0,calls=[])])
        with patch('policies.ours.tool_pool.controller.ThreadPoolExecutor',side_effect=AssertionError('no workers for zero problems')):
            self.assertEqual(_search_problems(svc,1,[wave],None,{}),{})
            summary=read_json(svc.root/'outer_01/analysis_summary.json')
            self.assertEqual(summary['problem_ids'],[])
            self.assertEqual(summary['kind'],'agent_judgment')
            self.assertEqual(_search_problems(svc,1,[wave],None,{}),{})
        self.assertEqual([r for r,_ in roles],['A12'])
        self.assertFalse((svc.root/'outer_01/problems').exists())
        from policies.ours.tool_pool.trusted_checks import stage_status
        cap=read_json(svc.root/'stages/outer_01/analysis/capability.json')['host_tools']
        status=stage_status(cap)
        self.assertEqual(status['problem_count'],0)
        self.assertEqual(status['frozen_problem_ids'],[])
        self.assertEqual(status['final_manifest_acceptance'],'not_performed_by_stage_status')
        self.assertNotIn('passed',status)
        from policies.ours.tool_pool.search import read_analysis_summary
        draft=svc.root/'stages/outer_01/analysis/workspace/outputs/submission/problems.json'
        content=read_json(draft);content['integration_note']='Changed mutable draft after sealing.'
        draft.unlink();draft.write_text(json.dumps(content))
        self.assertEqual(read_analysis_summary(svc.root,1),summary)
        path=svc.root/'outer_01/analysis_summary.json';path.unlink();path.write_text(json.dumps(dict(summary,integration_note='Unbound note')))
        with self.assertRaisesRegex(RuntimeError,'sealed manifest'):read_analysis_summary(svc.root,1)

    def test_nonempty_search_failure_cannot_become_program_only_route(self):
        svc,roles,_=service_fixture(1)
        wave=dict(fresh=[],rows=[dict(program_id='fix',seed=1,execution_id='fix_1',task_outcome='failure',progress=0,calls=[])])
        with patch.object(ProblemSearch,'run',return_value={}):
            with self.assertRaisesRegex(DeliveryError,'all problem searches failed'):
                _search_problems(svc,1,[wave],None,{})
        self.assertEqual([r for r,_ in roles],['A12'])
        self.assertEqual(read_json(svc.root/'outer_01/analysis_summary.json')['problem_count'],1)

    def test_private_completion_sentinel_is_not_added_to_stage_inputs(self):
        svc,_,_=service_fixture(0)
        sentinel='PRIVATE_SCORER_SENTINEL_8157a'
        svc.manifest['private_completion_spec']={'threshold':sentinel,'scorer_source':sentinel}
        wave=dict(fresh=[],rows=[dict(program_id='fix',seed=1,execution_id='fix_1',task_outcome='failure',progress=0,calls=[])])
        _search_problems(svc,1,[wave],None,{})
        for path in (svc.root/'stages/outer_01/analysis/workspace/inputs').rglob('*'):
            if path.is_file():self.assertNotIn(sentinel.encode(),path.read_bytes(),str(path))

    def test_prepared_problem_cannot_be_deleted_for_program_only_submission(self):
        from policies.ours.tool_pool.search import Analysis
        svc,_,_=service_fixture()
        analysis=Analysis(svc,1,{}, {},svc.contexts([]),{})
        root=work();publish(root/'problems.json',dict(problems=[],integration_note='Try integration only.'))
        publish(svc.root/'outer_01/problems/p01/target_critic/prepared.json',dict(version='host-frozen'))
        with self.assertRaisesRegex(DeliveryError,'already-prepared'):analysis.accept(root)

    def test_direction_tags_do_not_hide_cross_q_tools_and_packets_keep_references(self):
        from policies.ours.tool_pool.storage import encode
        import hashlib
        svc,_,_=service_fixture()
        offered={}
        for q in ('perception','motion'):
            v=svc.pool.store_tool(dict(code='def run(x): return x',prepare=PREPARE,public_dependencies=[],
                                      contract=tool_contract(dict(Q=[q],primary_goal_ids=[]))),{})
            offered[v]=dict(version=v,locked=False)
        svc.offered_tools=lambda:offered;svc.stats=lambda *args,**kwargs:{}
        # Use the real packet method, which still routes the original Q history.
        packet,files=TaskServices.packet(svc,[],'perception','A3',None)
        self.assertEqual(set(packet['formal_tools']),set(offered))
        del svc.packet
        shared,material=svc.analysis_packet([],None)
        self.assertEqual(set(shared['formal_tools']),set(offered))
        self.assertEqual(len(shared['direction_overview']),5)
        self.assertFalse(any(name.startswith('history/directions/') for name in material))

    def test_free_program_folders_one_to_five_and_six_rejected(self):
        svc,_,_=service_fixture()
        for n in (1,2,3,5,6):
            draft=work()
            for i in range(n):
                folder=draft/f'p{i}';folder.mkdir()
                write_program((folder/'policy.py').parent, f'def run_task(public,tools): return {i}\n', aliases=[])
            if n>5:
                with self.assertRaisesRegex(DeliveryError,'one to five'):svc._build_programs(draft,{}, {})
            else:
                programs,errors=svc._build_programs(draft,{}, {})
                self.assertEqual(len(programs),n);self.assertEqual(errors,{})
                self.assertFalse((draft/'program_plan.json').exists())

    def test_selected_unique_q_packets_are_built_only_after_analysis_and_are_independent(self):
        svc,roles,_=service_fixture(3,q_sequence=['manipulation','manipulation','navigation'])
        calls=[];original=svc.packet;received={}
        def packet(waves,q,role,*args,**kwargs):
            calls.append((q,role,len(roles)))
            pp,pm=original(waves,q,role,*args,**kwargs)
            pp['isolation_probe']={'value':1}
            return pp,pm
        svc.packet=packet
        class ObservedSearch(ProblemSearch):
            def __init__(self,service,outer,problem,pp,pm,*args):
                received[problem['id']]=(pp,pm)
                super().__init__(service,outer,problem,pp,pm,*args)
        wave=dict(fresh=[],rows=[dict(program_id='fix',seed=n,execution_id=f'fix_{n}',task_outcome='failure',progress=0,calls=[]) for n in (1,2)])
        with patch('policies.ours.tool_pool.controller.ProblemSearch',ObservedSearch):
            result=_search_problems(svc,1,[wave],None,{})
        self.assertEqual(len(result),3)
        self.assertEqual([(q,r) for q,r,_ in calls],[(None,'A12'),('manipulation','A3'),('navigation','A3')])
        self.assertTrue(all(count>=1 for q,_,count in calls if q is not None))
        self.assertEqual([r for r,_ in roles].count('A3'),3)
        states=[read_json(svc.root/f'outer_01/problems/p0{n}/problem_state.json') for n in (1,2,3)]
        self.assertEqual(len({s['epoch_id'] for s in states}),3)
        a,am=received['p01'];b,bm=received['p02']
        self.assertIsNot(a,b);self.assertIsNot(am,bm)
        a['isolation_probe']['value']=2;am['new']=b'new'
        self.assertEqual(b['isolation_probe']['value'],1);self.assertNotIn('new',bm)

"""Follow-up protocol acceptance with generic CPU cases; no GPU/model inference."""
import hashlib
import json
import shlex
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from test_tool_pool import work, PYTHON, tool_contract, critic_contract, diagnostic_runtime, write_program
from test_offline_scoring import batch_workspace
import test_a12_critic_self_test as a12_fixture
from test_problem_evolution import service_fixture
from policies.ours.tool_pool.agent import Stages
from policies.ours.tool_pool.delivery import normalize_critic
from policies.ours.tool_pool.storage import read_json, encode, identity
from policies.ours.tool_pool.trusted_checks import receipt_for, run
from policies.ours.tool_pool.validation import validate_input, validate_metrics, fixture_preflight, FixtureError
from robolab.benchmark.workspace_tools import execute_workspace_tool


def replace(path, value):
    path = Path(path)
    if path.exists():
        path.unlink()
    path.write_text(json.dumps(value))


def query(workspace, *arguments):
    command = shlex.join([PYTHON, '-B', 'inputs/packet_reader.py', *arguments])
    response = json.loads(execute_workspace_tool(workspace, 'bash', json.dumps(dict(command=command))))
    assert not response.get('truncated'), response
    return response


def metric(**extra):
    return dict(name='confidence',role='gate',semantic='Declared output confidence',unit='fraction',
        reference='analytic public field',applicability='usable public input',missing='unknown',
        scopes=['quality','output_quality'],operator='ge',threshold=.5,output_pointer='/confidence',**extra)


class Followup(unittest.TestCase):
    def test_t01_four_role_briefs_through_real_workspace_transport(self):
        for role, stage in [('A12','analysis'),('A3','problems/p01/inner_01'),('A4','programs'),('A5','maintenance')]:
            with self.subTest(role=role):
                stages=Stages(work()/'ours/tasks/task',{},30,None);saved=[]
                def backend(job,*,workspace,prompt,**kw):
                    brief=(workspace/'inputs/brief.md').read_text()
                    self.assertEqual(prompt,brief)
                    self.assertIn(('# ' if role=='A12' else '## ')+role,kw['system_prompt'])
                    self.assertNotIn(brief,kw['system_prompt'])
                    issued=read_json(workspace.parent/'capability.json')
                    self.assertEqual(issued['system_prompt_sha256'],hashlib.sha256(kw['system_prompt'].encode()).hexdigest())
                    self.assertNotIn('Start with inputs/task_packet.json',prompt)
                    response=json.loads(execute_workspace_tool(workspace,'bash',json.dumps(dict(command='cat inputs/brief.md'))))
                    self.assertEqual(response['returncode'],0,response)
                    self.assertFalse(response.get('truncated'),response)
                    self.assertEqual(response['stdout'],brief)
                    saved.append(workspace)
                    return dict(process_stop_cause='returned',process_tree_stopped=True)
                with patch.object(stages.backend,'run',side_effect=backend):
                    stages.run('outer_01/'+stage,role,dict(task_instruction='Numeric CPU task',formal_tools={},contract=tool_contract()))
                p=read_json(saved[0]/'inputs/task_packet.json')
                self.assertIn(p['source_version'],(saved[0]/'inputs/brief.md').read_text())
                self.assertFalse((saved[0]/'inputs/self_test.py').exists())
                self.assertFalse((saved[0]/'inputs/call_core.py').exists())
                if role != 'A12':
                    self.assertFalse((saved[0]/'inputs/published_references.py').exists())
                    self.assertFalse((saved[0]/'inputs/ours_critic_api.py').exists())

    def test_t02_t03_schema_enum_pages_progress_without_losing_contract_fields(self):
        w=batch_workspace({'one':'def run(x):return 1'})
        p=read_json(w/'inputs/task_packet.json')
        schema={'type':'object','required':['values','mode'],'properties':{'mode':{'enum':['label_'+str(i) for i in range(6000)]},
            'values':{'type':'array','items':{'anyOf':[{'type':'number'},{'type':'null'}]}}}}
        p['facts']['contract']['value']['input_schema']=schema
        p['tool_definitions']={'alias_a':dict(version='v_a',contract=tool_contract({'input_schema':schema})),
                               'alias_b':dict(version='v_b',signature='(x=3)->int',contract={'unit':'m','frame':'world','raises':'ValueError'})}
        replace(w/'inputs/task_packet.json',p)
        args=['--sections','contract','--tools','alias_a','alias_b'];offset=0;version=None;seen=[]
        while True:
            result=query(w,*args,*(['--offset',str(offset),'--version',version] if version else []))
            self.assertEqual(result['returncode'],0,result)
            page=json.loads(result['stdout']);seen.extend(page['records'])
            self.assertEqual(page['requested']['tools'],['alias_a','alias_b'])
            if page['complete']:break
            self.assertGreater(page['next_offset'],offset)
            offset,version=page['next_offset'],page['export_version']
        self.assertGreater(offset,0)
        exported=read_json(w/page['export_file'])
        self.assertEqual(exported['sections']['contract']['value']['input_schema'],schema)
        self.assertEqual(exported['tools']['alias_a']['contract']['input_schema'],schema)
        self.assertTrue(page['exported_complete']);self.assertTrue(page['displayed_complete'])
        self.assertTrue(any('enum' in r['pointer'] for r in seen))
        self.assertNotEqual(query(w,'--sections','contract','--offset','1','--version','wrong')['returncode'],0)

    def test_t03_qualified_source_batch_and_authorization(self):
        w=batch_workspace({});file=w/'inputs/registered.py'
        file.write_text('class First:\n def value(self): return 1\nclass Second:\n def value(self): return 2\n')
        p=read_json(w/'inputs/task_packet.json');p['sources']={'incumbent':dict(file='inputs/registered.py',sha256=hashlib.sha256(file.read_bytes()).hexdigest())}
        replace(w/'inputs/task_packet.json',p)
        r=query(w,'--source','incumbent','--functions','First.value','Second.value')
        self.assertEqual(r['returncode'],0,r);data=json.loads(r['stdout'])['records'][0]['value']
        self.assertIn('return 2',data['source']['functions']['Second.value']['source'])
        for args in (['--source','incumbent','--functions','value'],['--source','/etc/passwd','--functions','value']):
            self.assertNotEqual(query(w,*args)['returncode'],0)

    def test_t02_full_array_export_has_bounded_transport_and_exact_original(self):
        w=batch_workspace({});p=read_json(w/'inputs/cases/case1.json')
        from policies.ours.runtime import encode as public_encode,restore_public
        values=np.arange(20000,dtype=np.float32)
        ref=p['inputs_ref'];replace(w/'inputs'/ref['file'],public_encode({'value':values}))
        raw=(w/'inputs'/ref['file']).read_bytes();p['inputs_ref']['sha256']=hashlib.sha256(raw).hexdigest()
        replace(w/'inputs/cases/case1.json',p)
        r=query(w,'--cases','case_01','--full');self.assertEqual(r['returncode'],0,r)
        page=json.loads(r['stdout']);self.assertFalse(page['complete']);self.assertTrue(page['exported_complete'])
        exported=read_json(w/page['export_file'])
        array=exported['cases'][0]['case']['inputs']['value']
        self.assertEqual(array['dtype'],'float32');self.assertEqual(array['shape'],[20000])
        np.testing.assert_array_equal(np.asarray(array['items'],dtype=array['dtype']),values)

    def test_t05_t06_complete_deep_input_schema_and_valid_negative_forms(self):
        schema={'type':'object','required':['rows'],'properties':{'rows':{'type':'array','items':{'type':'object','required':['value'],
            'properties':{'value':{'type':['number','null'],'minimum':0}},'additionalProperties':False}}}}
        x={'rows':[{'value':i} for i in range(12)]};validate_input(x,schema)
        x['rows'][8]['value']=-1
        with self.assertRaisesRegex(ValueError,'rows/8/value'):validate_input(x,schema)
        for value in ({'rows':[]},{'rows':[{'value':None}]}):validate_input(value,schema)
        for value in ({},{'rows':None},{'rows':[{}]}):
            with self.assertRaises(ValueError):validate_input(value,schema)
        with self.assertRaises(ValueError):validate_input({'rows':[{'value':float('nan')}]},schema)

    def test_t02_raw_observation_nonfinite_and_complex_values_survive_reader(self):
        from policies.ours.runtime import encode as public_encode
        w=batch_workspace({});record=read_json(w/'inputs/cases/case1.json')
        values=np.array([1,complex(2,3),complex(float('nan'),0),complex(0,float('inf'))])
        ref=record['context_ref']
        replace(w/'inputs'/ref['file'],public_encode({'raw_cloud':values,'missing_depth':float('nan')}))
        record['context_ref']['sha256']=hashlib.sha256((w/'inputs'/ref['file']).read_bytes()).hexdigest()
        replace(w/'inputs/cases/case1.json',record)
        for flag in ('--full','--view'):
            args=['--cases','case_01']+([flag] if flag=='--full' else [flag,'summary'])
            response=query(w,*args);self.assertEqual(response['returncode'],0,response)
            page=json.loads(response['stdout']);self.assertTrue(page['complete'])
            case=page['records'][0]['value']['cases'][0]['case']
            cloud=case['context']['raw_cloud']
            if flag=='--full':
                self.assertEqual(cloud['items'][1],{'__ours_complex__':[2.0,3.0]})
                self.assertEqual(cloud['items'][2]['__ours_complex__'][0],{'__ours_type__':'float','value':'nan'})
            else:
                self.assertEqual(cloud['finite_count'],2)
                self.assertEqual(cloud['sample'][1],{'__ours_complex__':[2.0,3.0]})
            self.assertEqual(case['context']['missing_depth'],{'__ours_type__':'float','value':'nan'})

    def test_t03_a12_diagnostic_file_paths_are_workspace_relative(self):
        w,*_=a12_fixture.A12CriticSelfTest().package()
        response=query(w,'--cases','case_01','--problem-id','p01','--view','summary')
        self.assertEqual(response['returncode'],0,response)
        diagnostics=json.loads(response['stdout'])['records'][0]['value']['cases'][0]['diagnostics']
        for key in ('case_file','snapshot_file'):
            self.assertTrue(diagnostics[key].startswith('inputs/'),diagnostics)
            self.assertTrue((w/diagnostics[key]).is_file())
        for file in diagnostics['assets'].values():
            self.assertFalse(Path(file).is_absolute());self.assertTrue((w/file).is_file())

    def test_t12_cross_case_pair_rejected_before_workers_and_same_case_fake_critic_fails(self):
        w,*_=a12_fixture.A12CriticSelfTest().package(config={},code='def evaluate(output,case,api):\n return {"score":1,"ready":False,"measurements":{}}\ndef check_effect(event,api):\n return {"status":"unknown","measurements":{}}\n')
        f=w/'outputs/submission/problems/p01/critic_fixtures.jsonl';samples=[json.loads(s) for s in f.read_text().splitlines()]
        for sample in samples:
            if 'output' in sample:sample['expected']={'score_min':0,'score_max':5,'ready':False}
            elif 'event' in sample:sample['expected']={'status':'unknown'}
        f.write_text('\n'.join(json.dumps(s) for s in samples))
        result,summary=a12_fixture.A12CriticSelfTest().run_cli(w,[])
        self.assertNotEqual(result.returncode,0)
        self.assertIn('same-case independent better/worse ordering',json.dumps(summary))
        samples[1].pop('case_ref');samples[1]['case']={'inputs':{'other':1},'context':{}}
        with self.assertRaisesRegex(FixtureError,'SAME input'):
            fixture_preflight(samples,tool_contract(),normalize_critic({'metrics':[]},{},'perception'),{'case_01'})

    def test_t13_t14_numeric_gate_field_boundary_and_diagnostic_separation(self):
        m=metric();
        for value,ready in ((.7,True),(.5,True),(.4,False)):
            validate_metrics(dict(ready=ready,measurements={'confidence':value}),[m],output={'confidence':value})
        for value in (.4,0):
            with self.assertRaisesRegex(ValueError,'necessary gate'):
                validate_metrics(dict(ready=True,measurements={'confidence':value}),[m],output={'confidence':value})
        with self.assertRaisesRegex(ValueError,'missing declared'):
            validate_metrics(dict(ready=True,measurements={}),[m],output={})
        with self.assertRaisesRegex(ValueError,'contradicts output'):
            validate_metrics(dict(ready=True,measurements={'confidence':1}),[m],output={'confidence':0})
        for role in ('ranking','diagnostic'):
            d=dict(m,role=role)
            validate_metrics(dict(ready=True,measurements={'confidence':0}),[d],output={'confidence':0})
        with self.assertRaises(ValueError):
            validate_metrics(dict(status='pass',measurements={'confidence':0}),[m],scope='output_quality',output={'confidence':0})

    def test_t20_static_short_error_preserves_line_pointer_and_zero_workers(self):
        w,*_=a12_fixture.A12CriticSelfTest().package();f=w/'outputs/submission/problems/p01/critic_fixtures.jsonl'
        samples=[json.loads(s) for s in f.read_text().splitlines()];samples[2]['expected']['ready']='yes'
        f.write_text('\n'.join(json.dumps(s) for s in samples))
        cap=dict(role='A12',stage='outer_01/analysis',workspace=str(w),python=PYTHON,root=str(w.parent/'host'),parent_budget_path=str(w.parent/'budget.json'))
        result=run(cap,w,{'problem_id':'p01'})
        self.assertFalse(result['passed'],result)
        failure=result['failures'][0];self.assertEqual(failure['line'],3)
        self.assertEqual(failure['json_pointer'],'/expected/ready');self.assertEqual(failure['fixture_id'],'boundary')
        self.assertTrue((w/failure['details_file']).is_file())
        self.assertIn('summary',read_json(w/failure['details_file']))
        self.assertFalse(list(w.parent.glob('host_checks/runs/**/calls/*/input/request.json')))

    def test_t24_a3_public_reader_works_without_checker_and_has_no_private_api(self):
        w=batch_workspace({},values=[(n,n) for n in range(1,13)])
        self.assertFalse((w/'inputs/self_test.py').exists())
        self.assertFalse((w/'inputs/ours_critic_api.py').exists())
        self.assertFalse(list((w/'inputs').glob('**/*critic*.py')))
        r=query(w,'--cases','case_01','case_12','--view','summary')
        self.assertEqual(r['returncode'],0,r)
        code="import sys;sys.path.insert(0,'inputs');from packet_reader import read_case;r=read_case('case_12');assert r.api is None;assert set(r.diagnostics)=={'case_file'}"
        r=subprocess.run([PYTHON,'-B','-c',code],cwd=w,capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stderr)

    def test_t19_diagnostic_cli_unique_attempts_and_structured_collision(self):
        stages=Stages(work()/'ours/tasks/task',{},30,None);saved=[]
        def backend(job,*,workspace,**kw):
            d=workspace/'outputs/submission/program';d.mkdir();write_program(d,'def run_task(public,tools): pass\n')
            saved.append(workspace);return dict(process_stop_cause='returned',process_tree_stopped=True)
        with patch.object(stages.backend,'run',side_effect=backend):stages.run('outer_01/programs','A4',dict(formal_tools={}))
        w=saved[0];diagnostic_runtime(w);seen=[]
        for _ in range(2):
            r=subprocess.run([PYTHON,'-B','inputs/self_test.py','A4','outputs/submission'],cwd=w,capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stderr);summary=json.loads(r.stdout);self.assertTrue(summary['passed']);seen.append(summary['detail_directory'])
        self.assertNotEqual(*seen)
        out=Path(seen[0]);before=(out/'summary.json').read_bytes()
        r=subprocess.run([PYTHON,'-B','inputs/self_test.py','A4','outputs/submission','--out',str(out)],cwd=w,capture_output=True,text=True)
        self.assertNotEqual(r.returncode,0);self.assertEqual(json.loads(r.stdout)['failures'][0]['reason_code'],'check_initialization_error')
        self.assertEqual((out/'summary.json').read_bytes(),before)
        self.assertFalse(list((w/'outputs/submission').rglob('__pycache__')))

    def test_t17_t18_interleaved_problem_receipts_have_exact_dependency_scope(self):
        from policies.ours.tool_pool.controller import _search_problems
        svc,_,_=service_fixture(2,interleaved_checks=True)
        wave=dict(fresh=[],rows=[dict(program_id='fix',seed=n,execution_id=f'fix_{n}',task_outcome='failure',progress=0,calls=[]) for n in (1,2)])
        result=_search_problems(svc,1,[wave],None,{})
        self.assertEqual(len(result),2)
        w=svc.root/'stages/outer_01/analysis/workspace';cap=read_json(w.parent/'capability.json')['host_tools'];submission=w/'outputs/submission'
        one=receipt_for(cap,submission,'p01');two=receipt_for(cap,submission,'p02')
        # A valid receipt for p01 must never authenticate p02, even when placed
        # at p02's expected filename in this fresh CPU fault-injection fixture.
        path=w.parent/'host_checks/receipts'/(identity(two['binding'])+'.json')
        original=path.read_bytes();path.unlink();path.write_text(json.dumps(one))
        try:
            with self.assertRaisesRegex(ValueError,'did not pass'):receipt_for(cap,submission,'p02')
        finally:
            path.unlink();path.write_bytes(original)
        self.assertEqual(len(list((w.parent/'host_checks/runs').iterdir())),2)
        self.assertNotEqual(one['binding']['inputs'],two['binding']['inputs'])
        self.assertNotIn('problems.json',one['binding']['sources'])
        for name in ['problems/p01/critic.py','problems/p01/target.json','problems/p01/helpers/local.py']:
            path=submission/name;path.parent.mkdir(parents=True,exist_ok=True)
            old=path.read_bytes() if path.exists() else None
            if path.exists():path.unlink()
            path.write_bytes((old or b'')+b' ')
            with self.assertRaisesRegex(ValueError,'missing or stale'):receipt_for(cap,submission,'p01')
            self.assertEqual(receipt_for(cap,submission,'p02')['binding'],two['binding'])
            path.unlink()
            if old is not None:path.write_bytes(old)
        bundle=read_json(w/'inputs/prepared/p01/bundle.json')
        path=w/'inputs'/bundle['preview'][0]['file'];old=path.read_bytes();path.unlink();path.write_bytes(old+b' ')
        with self.assertRaisesRegex(ValueError,'missing or stale'):receipt_for(cap,submission,'p01')
        self.assertEqual(receipt_for(cap,submission,'p02')['binding'],two['binding'])

    def test_t23_explicit_and_preparer_inputs_use_the_same_frozen_runtime_schema(self):
        from policies.ours.tool_pool.builder import Builder
        from policies.ours.tool_pool.pool import Pool
        root=work();pool=Pool(root/'library',[])
        contract=tool_contract({'input_schema':{'type':'object','required':['value'],'properties':{'value':{'type':'integer','minimum':0}},'additionalProperties':False}})
        code='calls=0\ndef run(inputs):\n global calls\n calls+=1\n return inputs["value"]\n'
        version=pool.store_tool(dict(code=code,prepare='def prepare_inputs(context): return context\n',contract=contract,public_dependencies=[]),{})
        folder=root/'program';folder.mkdir();write_program(folder,'def run_task(public,tools): pass\n',aliases=['exact'])
        offered={version:dict(evaluation='ev',epoch_id='epoch',checkers=[],reference_profiles=[])}
        bundle=Builder(root,pool,dict(public_api=[],dependency_lock_hash='fixture'),python=PYTHON).build(folder,offered,{'exact':version})
        Builder.verify(bundle)
        package=Path(bundle['files']['runtime.py']).parent
        program=f'''import sys,json,importlib
sys.path.insert(0,{str(package)!r})
import runtime
registry=json.load(open({bundle['files']['registry.json']!r}))
errors=[]
def invoke(op,scope,key,payload):
 if op=='scope': return 'scope'
 if op=='close': return
 try: return runtime.dispatch(dict(version=key),None,payload['inputs'],registry)
 except ValueError as exc:
  errors.append(str(exc));raise
tools=runtime.Runtime(registry,invoke)
with tools.effect({{'value':1}}) as scope:
 assert scope.call('exact')==1
 assert scope.call('exact',inputs={{'value':2}})==2
 try:scope.call('exact',inputs={{'value':-1}})
 except ValueError:pass
 else:raise AssertionError('explicit invalid input ran')
with tools.effect({{'value':-2}}) as scope:
 try:scope.call('exact')
 except ValueError:pass
 else:raise AssertionError('invalid prepared input ran')
assert len(errors)==2 and all('input_contract_error' in x for x in errors),errors
assert importlib.import_module('tool_'+{version!r}).calls==2
'''
        r=subprocess.run([PYTHON,'-B','-c',program],cwd=root,capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stderr)

    def test_t08_mutating_candidate_cannot_change_later_inputs_in_either_order(self):
        from policies.ours.tool_pool.sandbox import IsolatedCalls
        from policies.ours.runtime import restore_public
        calls=IsolatedCalls(work()/'offline',python=PYTHON,execution_seconds=10)
        original={'values':[1,2,3]}
        mutate='def run(inputs):\n inputs["values"][0]=99\n return sum(inputs["values"])\n'
        read='def run(inputs): return sum(inputs["values"])\n'
        for order in [(mutate,read),(read,mutate)]:
            actual=[restore_public(calls.execute('tool',source,dict(inputs=original))['output']) for source in order]
            self.assertEqual(actual,[104,6] if order[0]==mutate else [6,104])
            self.assertEqual(original,{'values':[1,2,3]})

    def test_t07_submission_cannot_override_frozen_contract_or_preparer(self):
        w=batch_workspace({})
        command='echo changed > inputs/details/contract.json'
        r=json.loads(execute_workspace_tool(w,'bash',json.dumps(dict(command=command))))
        self.assertNotEqual(r['returncode'],0)
        (w/'outputs/submission/extra_0/prepare_inputs.py').write_text('def prepare_inputs(x):return {}')
        cap=dict(role='A3',stage='outer_01/problems/p01/inner_01',workspace=str(w),python=PYTHON,parent_budget_path=str(w.parent/'budget.json'))
        r=run(cap,w,{})
        self.assertFalse(r['passed'],r)
        self.assertIn('candidate layout',json.dumps(r))

    def test_t13_declared_gate_acceptance_includes_boundary_and_missing_hard_negative(self):
        code='def evaluate(output,case,api):\n v=output["confidence"]\n return {"score":v,"ready":v>=.5,"measurements":{"confidence":v}}\ndef check_effect(event,api):\n v=event.subjects[0].output["confidence"]\n return {"status":"pass" if v>=.5 else "fail","measurements":{"confidence":v}}\n'
        w,*_=a12_fixture.A12CriticSelfTest().package(config={'metrics':[metric()],'references':[]},code=code)
        directory=w/'outputs/submission/problems/p01';target=read_json(directory/'target.json')
        target['output_schema']={'normal':{'type':'object','required':['confidence'],'properties':{'confidence':{'type':'number','minimum':0,'maximum':1}},'additionalProperties':False},'rejection':None}
        (directory/'target.json').write_text(json.dumps(target))
        bundle=read_json(w/'inputs/prepared/p01/bundle.json');bundle['target'].update(target)
        replace(w/'inputs/prepared/p01/bundle.json',bundle)
        fixtures=[]
        for role,value,probe in [('better',.8,'satisfied'),('worse',.2,'failed'),('boundary',.5,'boundary')]:
            fixtures.append(dict(id=role,role=role,pair_id='confidence_pair',case_ref='case_01',output={'confidence':value},
                expected={'score_min':value,'score_max':value,'ready':value>=.5},gate_cases={'confidence':probe},
                answer_source={'kind':'analytic_literal','explanation':'Independent scalar identity and threshold comparison against 0.5.'}))
        fixtures.append(dict(id='missing',role='example',case_ref='case_01',output={},expected={'contract_error':True},gate_cases={'confidence':'missing'},answer_source={'kind':'analytic_literal','explanation':'Required confidence field is absent; JSON Schema must reject before critic.'}))
        fixtures.extend([
            dict(id='preparation',prepare_from_context=True,case=dict(inputs={'value':7},context={'value':7}),
                expected=dict(evaluation_status='quality'),answer_source=dict(kind='analytic_literal',explanation='Independent identity extraction.')),
            dict(id='quality_event',event=dict(checker_id='goal_1',goal_kind='output_quality',public_context={},
                checkpoint=dict(reached=True,event='subject_output_available'),subjects=[dict(inputs={},output={'confidence':.8},subject_role='output')]),
                references={},expected=dict(status='pass',measurements={'confidence':.8}),answer_source=dict(kind='analytic_literal',explanation='Independent numeric gate is satisfied.'))])
        (directory/'critic_fixtures.jsonl').write_text('\n'.join(json.dumps(f) for f in fixtures))
        result,summary=a12_fixture.A12CriticSelfTest().run_cli(w,[])
        self.assertEqual(result.returncode,0,result.stderr+str(summary));self.assertTrue(summary['passed'])
        fixtures[2]['gate_cases']['confidence']='failed'
        (directory/'critic_fixtures.jsonl').write_text('\n'.join(json.dumps(f) for f in fixtures))
        result,summary=a12_fixture.A12CriticSelfTest().run_cli(w,[])
        self.assertNotEqual(result.returncode,0);self.assertIn('gate requires satisfied/boundary/failed/missing',json.dumps(summary))


if __name__=='__main__':unittest.main()


class NativePacketReader(unittest.TestCase):
    """A12/A4 execution-plan acceptance through the real native dispatcher."""
    def stage(self, count=6):
        from test_a12_demand_protocol import setup_stage
        from policies.ours.tool_pool.views import task_packet
        from policies.ours.tool_pool.storage import publish
        root, cap, workspace, index = setup_stage(count=count)
        from test_tool_pool import packet_material
        publish(workspace/'inputs/task_packet.json', task_packet(cap['stage'],'A12',{}, {},packet_material('A12')))
        return root,cap,workspace,index

    def native(self, workspace, cap, **arguments):
        from robolab.benchmark.stage_tools import StageTools
        return json.loads(StageTools(workspace,cap).execute('packet_read',arguments))

    def value(self, page):
        self.assertTrue(page['complete'],page)
        return page['records'][0]['value']

    def test_t01_t12_materials_before_problem_never_prepare_or_cancel(self):
        root,cap,w,index=self.stage()
        from policies.ours.tool_pool.packet_reader import Reader
        from robolab.benchmark.stage_tools import StageTools
        with patch('policies.ours.tool_pool.preparation.prepare',side_effect=AssertionError('read prepared')), \
             patch('robolab.benchmark.workspace_tools.finish_workspace_jobs') as stop:
            barrier=unittest.mock.Mock()
            page=json.loads(StageTools(w,cap).execute('packet_read',{'sections':['context_catalog'],'materials':{'operations':['observe']}},before_publish=barrier))
            value=self.value(page)
            self.assertEqual(value['materials']['matched_contexts'],len(index))
            self.assertEqual(len(value['sections']['context_catalog']['value']['entries']),len(index))
            self.assertNotIn(str(root),json.dumps(value))
            stop.assert_not_called();barrier.assert_not_called()
        self.assertFalse((Path(cap['root'])/'prepared.json').exists())
        self.assertFalse((w/'inputs/prepared').exists())
        self.assertEqual(self.value(self.native(w,cap,sections=['prepared'],problem_id='p01'))['sections']['prepared']['value']['status'],'not_prepared')

    def test_t03_reads_do_not_change_formal_preparation_identity_or_selection(self):
        from policies.ours.tool_pool.preparation import prepare
        root,cap,w,index=self.stage(count=8)
        modes=[[],[index[0]['entry_id']],[r['entry_id'] for r in index],list(reversed([r['entry_id'] for r in index]))]
        results=[]
        for n,entries in enumerate(modes):
            from shutil import copytree
            clone=root/('read_order_'+str(n));copytree(w,clone)
            cfg=dict(cap,workspace=str(clone),root=str(root/('host_'+str(n))))
            for eid in entries:self.native(clone,cfg,materials={'entry_ids':[eid]},view='full')
            summary=prepare(cfg,clone,None)
            frozen=read_json(Path(cfg['root'])/'prepared.json')
            cases=read_json(frozen['result'])['cases']
            results.append((summary['preparation_version'],[(c['case_id'],c['source_context_ref'],c['inputs']) for c in cases],summary['seed_counts'],summary['exclusion_counts']))
        self.assertTrue(all(r==results[0] for r in results[1:]),results)

    def test_t05_roles_unknown_identifiers_paths_and_symlinks_rejected(self):
        root,cap,w,index=self.stage()
        for role in ('A3','A4','A5'):
            from policies.ours.tool_pool.packet_reader import Reader
            with self.assertRaisesRegex(ValueError,'unsupported'):
                Reader(w/'inputs',capability=dict(cap,role=role)).query({'materials':{'operations':['observe']}})
        for selection in ({'entry_ids':['../private']},{'operations':['/etc/passwd']},{'operations':['observe'],'entry_ids':['x']},{'entry_ids':[]}):
            with self.assertRaises(ValueError):self.native(w,cap,materials=selection)
        from policies.ours.tool_pool.case_data import declared_path
        (w/'inputs/alias').symlink_to(root,target_is_directory=True)
        with self.assertRaises(RuntimeError):declared_path('alias/source.json',inputs_root=w/'inputs')

    def test_t06_interleaved_workspace_roots_and_aliases_remain_independent(self):
        from concurrent.futures import ThreadPoolExecutor
        from policies.ours.tool_pool.packet_reader import Reader
        import sys
        first=batch_workspace({},values=[(1,17)]);second=batch_workspace({},values=[(1,91)])
        readers=[Reader(w/'inputs',capability={'role':'A3'}) for w in (first,second)]
        before=list(sys.path)
        with ThreadPoolExecutor(max_workers=4) as pool:
            values=list(pool.map(lambda n:readers[n%2].read_case('case_01').case.inputs['value'],range(16)))
        self.assertEqual(values,[17,91]*8);self.assertEqual(sys.path,before)
        self.assertIsNone(readers[0].read_case('case_01').api)

    def test_t07_full_long_source_pages_and_export_integrity(self):
        from policies.ours.tool_pool.packet_reader import Reader
        w=batch_workspace({});file=w/'inputs/long.py';text='VALUE='+repr('x'*70000)+'\n'
        file.write_text(text);p=read_json(w/'inputs/task_packet.json');p['sources']={'incumbent':{'file':'inputs/long.py','sha256':hashlib.sha256(file.read_bytes()).hexdigest()}}
        p['program_source_ids']=[];replace(w/'inputs/task_packet.json',p)
        # Explicitly registered legacy packets use a single incumbent file.
        del p['program_source_ids'];replace(w/'inputs/task_packet.json',p)
        reader=Reader(w/'inputs',capability={'role':'A3'});page=reader.query({'source':'incumbent'});offset=0;pieces=[]
        while True:
            pieces.extend(r.get('value_part','') for r in page['records'] if r['pointer'].endswith('/source'))
            if page['complete']:break
            self.assertGreater(page['next_offset'],offset);offset=page['next_offset']
            page=reader.query({'source':'incumbent','offset':offset,'version':page['export_version']})
        self.assertEqual(''.join(pieces),text)
        export=read_json(w/page['export_file']);self.assertEqual(export['source']['files']['incumbent']['source'],text)
        replace(w/page['export_file'],{'forged':True})
        with self.assertRaisesRegex(ValueError,'identity'):reader.query({'source':'incumbent'})

    def test_t09_unknown_sections_list_actual_available_sections(self):
        _,cap,w,_=self.stage()
        with self.assertRaisesRegex(ValueError,'available_sections=.*objective'):self.native(w,cap,sections=['contract'])
        for args in ({'functions':['run']},{'fields':['x'],'tools':['x']},{'sections':['objective'],'unexpected':1},{'sections':['objective'],'full':1},{'sections':['objective'],'view':'wrong'}):
            with self.assertRaises(ValueError):self.native(w,cap,**args)

    def test_t10_diagnostic_reads_preserve_trusted_self_test_receipt(self):
        from policies.ours.tool_pool.trusted_checks import run,receipt_for
        from policies.ours.tool_pool.packet_reader import Reader
        w=batch_workspace({'a':'def run(x):return 1','b':'def run(x):return 2','c':'def run(x):return 3'})
        cap=dict(role='A3',workspace=str(w),stage='outer_01/problems/p01/inner_01',python=PYTHON,parent_budget_path=str(w.parent/'budget.json'))
        result=run(cap,w,{})
        self.assertTrue(result['passed'],result);before=receipt_for(cap,w/'outputs/submission')
        Reader(w/'inputs',capability=cap).query({'sections':['objective','contract']})
        (w/'outputs/reads/generated.json').write_text('{}')
        self.assertEqual(receipt_for(cap,w/'outputs/submission'),before)
        with (w/'outputs/submission/a/tool.py').open('a') as f:f.write('\n# actual mutation\n')
        with self.assertRaisesRegex(ValueError,'stale'):receipt_for(cap,w/'outputs/submission')

    def test_t11_original_issued_packet_and_runtime_mutation_rejected(self):
        from robolab.benchmark.stage_tools import StageTools
        from policies.ours.tool_pool.agent import stage_runtime_revision
        w=batch_workspace({});cap=dict(role='A3',workspace=str(w),validator_revision=stage_runtime_revision())
        self.native(w,cap,sections=['objective'])
        p=read_json(w/'inputs/task_packet.json');p['facts']['objective']['value']={'forged':True};replace(w/'inputs/task_packet.json',p)
        with self.assertRaisesRegex(RuntimeError,'packet changed'):self.native(w,cap,sections=['objective'])
        with self.assertRaisesRegex(RuntimeError,'validator changed'):StageTools(w,dict(cap,validator_revision='changed')).execute('packet_read',{'sections':['objective']})

    def test_t12_mutating_tools_retain_publication_barrier(self):
        _,cap,w,_=self.stage()
        from robolab.benchmark.stage_tools import StageTools
        with patch('robolab.benchmark.workspace_tools.finish_workspace_jobs') as stop, \
             patch('policies.ours.tool_pool.preparation.problem_capability',return_value=cap), \
             patch('policies.ours.tool_pool.preparation.prepare',return_value={'ok':True}), \
             patch('policies.ours.tool_pool.trusted_checks.run',return_value={'passed':True}):
            barrier=unittest.mock.Mock();host=StageTools(w,cap)
            host.execute('prepare_cases',{'problem_id':'p01'},before_publish=barrier)
            host.execute('self_test',{'problem_id':'p01'},before_publish=barrier)
            self.assertEqual(stop.call_count,2);self.assertEqual(barrier.call_count,2)

    def test_t16_prepared_case_does_not_require_critic_and_diagnostics_are_explicit(self):
        from policies.ours.tool_pool.packet_reader import Reader
        import sys
        w,*_=a12_fixture.A12CriticSelfTest().package();reader=Reader(w/'inputs',capability={'role':'A12'})
        critic=w/'outputs/submission/problems/p01/critic.json';valid=critic.read_text();critic.unlink()
        before=list(sys.path)
        loaded=reader.read_case('case_01',problem_id='p01');self.assertIsNone(loaded.api)
        self.assertNotIn('references',loaded.diagnostics)
        loaded=reader.read_case('case_01',problem_id='p01',include_reference_diagnostics=True)
        self.assertEqual(loaded.diagnostics['reference_diagnostics']['status'],'not_configured')
        critic.write_text('{"references":[{}]}')
        loaded=reader.read_case('case_01',problem_id='p01',include_reference_diagnostics=True)
        self.assertEqual(loaded.diagnostics['reference_diagnostics']['status'],'invalid_configuration')
        critic.write_text(valid)
        loaded=reader.read_case('case_01',problem_id='p01',include_reference_diagnostics=True)
        self.assertEqual(loaded.diagnostics['reference_diagnostics']['status'],'available');self.assertIsNone(loaded.api)
        self.assertEqual(sys.path,before)
        case=read_json(w/'inputs/preview/case_01.json');ref=w/'inputs'/case['context_ref']['file'];ref.unlink();ref.write_text('invalid JSON')
        with self.assertRaises(RuntimeError):reader.read_case('case_01',problem_id='p01',include_reference_diagnostics=True)

    def test_t18_clean_host_process_reads_without_workspace_imports(self):
        w=batch_workspace({},values=[(1,123)])
        code='''import json,sys
from robolab.benchmark.stage_tools import StageTools
from pathlib import Path
w=Path(sys.argv[1]);before=list(sys.path)
p=json.loads(StageTools(w,{'workspace':str(w),'role':'A3'}).execute('packet_read',{'cases':['case_01']}))
assert p['records'][0]['value']['cases'][0]['case']['inputs']['value']==123
assert sys.path==before
'''
        result=subprocess.run([PYTHON,'-B','-c',code,str(w)],capture_output=True,text=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_native_draft_and_export_symlinks_never_reach_host_targets(self):
        from policies.ours.tool_pool.packet_reader import Reader
        w,*_=a12_fixture.A12CriticSelfTest().package()
        file=w/'outputs/submission/problems/p01/critic.json';file.unlink()
        outside=work()/'critic.json';outside.write_text('{"private":true}')
        file.symlink_to(outside)
        with self.assertRaisesRegex(RuntimeError,'indirect critic'):
            Reader(w/'inputs',capability={'role':'A12'}).read_case('case_01',problem_id='p01',include_reference_diagnostics=True)
        w=batch_workspace({});directory=w/'outputs/reads';directory.rmdir()
        outside=work()/'export';outside.mkdir();directory.symlink_to(outside,target_is_directory=True)
        with self.assertRaisesRegex(ValueError,'indirect export'):
            Reader(w/'inputs',capability={'role':'A3'}).response({'long':'x'*40000})
        self.assertEqual(list(outside.iterdir()),[])

    def test_context_index_and_context_bytes_mutation_rejected(self):
        from policies.ours.tool_pool.storage import publish
        root,cap,w,index=self.stage()
        self.native(w,cap,materials={'entry_ids':[index[0]['entry_id']]})
        row=index[0];data=Path(row['data_file']);data.chmod(0o644);data.write_bytes(b'corrupt')
        with self.assertRaisesRegex(RuntimeError,'checksum'):
            self.native(w,cap,materials={'entry_ids':[row['entry_id']]})
        record=read_json(index.path);index.path.unlink();record['entries']=[];publish(index.path,record)
        with self.assertRaisesRegex(RuntimeError,'index changed'):
            self.native(w,cap,sections=['context_catalog'])

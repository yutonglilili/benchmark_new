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
from policies.ours.tool_pool.storage import read_json, encode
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
                    self.assertIn('## '+role,kw['system_prompt'])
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
        w,*_=a12_fixture.A12CriticSelfTest().package(code='def evaluate(output,case,api):\n return {"score":1,"ready":False,"measurements":{}}\ndef check_effect(event,api):\n return {"status":"unknown","measurements":{}}\n')
        f=w/'outputs/submission/problems/p01/critic_fixtures.jsonl';samples=[json.loads(s) for s in f.read_text().splitlines()]
        for sample in samples:sample['expected']={'score_min':0,'score_max':5,'ready':False}
        f.write_text('\n'.join(json.dumps(s) for s in samples))
        result,summary=a12_fixture.A12CriticSelfTest().run_cli(w,[])
        self.assertNotEqual(result.returncode,0)
        self.assertIn('same-case independent better/worse ordering',json.dumps(summary))
        samples[1].pop('case_ref');samples[1]['case']={'inputs':{'other':1},'context':{}}
        with self.assertRaisesRegex(FixtureError,'SAME input'):
            fixture_preflight(samples,tool_contract(),dict(metrics=[],effect_checkers=[]),{'case_01'})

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
        (directory/'critic_fixtures.jsonl').write_text('\n'.join(json.dumps(f) for f in fixtures))
        result,summary=a12_fixture.A12CriticSelfTest().run_cli(w,[])
        self.assertEqual(result.returncode,0,result.stderr+str(summary));self.assertTrue(summary['passed'])
        fixtures[2]['gate_cases']['confidence']='failed'
        (directory/'critic_fixtures.jsonl').write_text('\n'.join(json.dumps(f) for f in fixtures))
        result,summary=a12_fixture.A12CriticSelfTest().run_cli(w,[])
        self.assertNotEqual(result.returncode,0);self.assertIn('gate requires satisfied/boundary/failed/missing',json.dumps(summary))


if __name__=='__main__':unittest.main()

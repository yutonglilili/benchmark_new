"""R1–R6 regressions through production publication, readers and CPU isolation."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from scipy.spatial.transform import Rotation

from test_tool_pool import work, PYTHON, diagnostic_runtime
from test_a12_demand_protocol import setup_stage, host_fixture
import test_a12_critic_self_test as critic_fixtures
from test_public_authoring import value
from policies.ours.tool_pool.agent import Stages, DeliveryError, published_runtime_files
from policies.ours.tool_pool.packet_reader import Reader, ProjectionError
from policies.ours.tool_pool.preparation import prepare, problem_capability
from policies.ours.tool_pool.sandbox import IsolatedCalls
from policies.ours.tool_pool.storage import publish, read_json
from robolab.benchmark.stage_tools import StageTools


SUMMARY_FIELDS = {'ok','preparation_version','case_count','seeds','seed_counts',
    'source_seed_count','seed_coverage','exclusion_counts','attempted',
    'index_path','field_schemas_path','errors_path'}


class PreparedPublication(unittest.TestCase):
    def test_no_compatible_input_does_not_announce_freeze_or_critic_navigation(self):
        root,cfg,w,index=setup_stage(count=2);host_fixture(cfg,w)
        (w/'outputs/submission/problems/p01/prepare_inputs.py').write_text('from ours_public_api import InputUnavailable\ndef prepare_inputs(context):raise InputUnavailable("no observed value")\n')
        stages=Stages(w.parents[3],{},30,None)
        def backend(job,*,workspace,host_tools,**kwargs):
            tools=StageTools(workspace,host_tools)
            combined=value(Reader(w/'inputs',capability=host_tools),dict(sections=['a12_guide_prepare'],materials={'operations':['observe']},view='summary'))
            self.assertIsInstance(combined['sections']['a12_guide_prepare']['value'],str)
            self.assertEqual(combined['materials']['matched_contexts'],2)
            for _ in range(2):
                result=json.loads(tools.execute('prepare_cases',{'problem_id':'p01'}))
                self.assertTrue(result['ok'])
                self.assertFalse(result['input_contract_frozen'])
                self.assertEqual(result['workflow_hint']['query'],{'sections':['a12_guide_prepare']})
                self.assertFalse((Path(host_tools['root'])/'problems/p01/target_critic/prepared.json').exists())
                self.assertFalse((workspace/'inputs/prepared/p01/bundle.json').exists())
            return dict(process_stop_cause='returned',process_tree_stopped=True)
        with patch.object(stages.backend,'run',side_effect=backend):
            stages.run(cfg['stage'],'A12',{},host_tools=cfg)

    def test_real_stage_generated_queries_are_consumed_directly(self):
        root,cfg,w,index=setup_stage(count=3);host_fixture(cfg,w)
        stages=Stages(w.parents[3],{},30,None);seen=[]
        def backend(job,*,workspace,host_tools,**kwargs):
            self.assertEqual(workspace,w);tools=StageTools(w,host_tools)
            summary=json.loads(tools.execute('prepare_cases',{'problem_id':'p01'}))
            self.assertTrue(summary['input_contract_frozen'])
            self.assertEqual(summary['workflow_hint']['query'],{'sections':['a12_guide_critic']})
            reader=Reader(w/'inputs',capability=host_tools)
            status=value(reader,{'sections':['stage_status']})['sections']['stage_status']['value']['problems'][0]
            packet=read_json(w/'inputs/task_packet.json')
            brief=(w/'inputs/brief.md').read_text()
            section=brief.split('## Deliver and check\n\n',1)[1]
            _,end=json.JSONDecoder().raw_decode(section)
            examples,_=json.JSONDecoder().raw_decode(section[end:].lstrip())
            example=examples['prepared_reader'];self.assertEqual(example,packet['examples']['prepared_reader'])
            queries=[status['prepared_query'],json.loads(example[len('packet_read('):-1])]
            for query in queries:
                response=json.loads(tools.execute('packet_read',query))
                self.assertNotIn('error',response)
                public=value(reader,query)['sections']['prepared']['value']['summary']
                self.assertEqual(set(public),SUMMARY_FIELDS)
                self.assertEqual(public,{k:summary[k] for k in SUMMARY_FIELDS})
            current=w/'inputs/prepared/p01/bundle.json';before=current.read_bytes()
            combined=value(reader,dict(sections=['a12_guide_critic'],problem_id='p01',cases=['case_01'],case_fields=['inputs','context']))
            self.assertIsInstance(combined['sections']['a12_guide_critic']['value'],str)
            self.assertEqual(set(combined['cases'][0]['case']),{'inputs','context'})
            version=w/summary['index_path'];self.assertEqual(version.read_bytes(),before)
            with patch.object(IsolatedCalls,'execute',side_effect=AssertionError('prepared again')):
                self.assertEqual(json.loads(tools.execute('prepare_cases',{'problem_id':'p01'})),summary)
            self.assertEqual(current.read_bytes(),before)
            self.assertFalse(any(k in public for k in ('diagnostics','request','source_index','traceback')))
            for key in ('index_path','field_schemas_path','errors_path'):
                self.assertTrue(public[key].startswith('inputs/'));self.assertTrue((w/public[key]).is_file())
            self.assertNotIn(str(root),json.dumps(public))
            for query in (queries[0]|{'fields':['unknown_field']},):
                result=json.loads(tools.execute('packet_read',query));self.assertEqual(result['error_type'],'ProjectionError')
            seen.append(summary)
            return dict(process_stop_cause='returned',process_tree_stopped=True)
        with patch.object(stages.backend,'run',side_effect=backend):
            stages.run(cfg['stage'],'A12',{'reference_profiles':{}},host_tools=cfg)
        self.assertEqual(len(seen),1)

    def test_publication_before_freeze_interrupt_reuses_exact_bundle_bytes(self):
        root,cfg,w,index=setup_stage(count=2)
        import policies.ours.tool_pool.preparation as module
        original=module.publish;failed=[]
        def interrupt(path,data):
            if Path(path)==Path(cfg['root'])/'prepared.json':
                failed.append(data);raise InterruptedError('after publication, before freeze')
            return original(path,data)
        with patch.object(module,'publish',side_effect=interrupt):
            with self.assertRaises(InterruptedError):prepare(cfg,w,None)
        version=w/failed[0]['summary']['index_path'];before=version.read_bytes()
        with patch.object(IsolatedCalls,'execute',side_effect=AssertionError('saved complete result was rerun')):
            result=prepare(cfg,w,None)
        self.assertEqual(version.read_bytes(),before)
        public=read_json(version)['summary']
        self.assertEqual(public,{k:result[k] for k in SUMMARY_FIELDS})
        self.assertNotEqual(result['diagnostics']['elapsed_seconds'],failed[0]['summary']['diagnostics']['elapsed_seconds'])

    def test_seed_denominator_keeps_unselected_source_seeds(self):
        from test_current_protocol import indexed
        root,cfg,w,_=setup_stage(count=1)
        index=indexed(root/'other_index',[dict(context=dict(operation=op,observation={'value':7}),
            capture_id=str(seed),execution_id='neutral',seed=seed,outcome='failure',program='neutral',source={})
            for seed,op in ((1,'observe'),(2,'unselected_read'))])
        cfg=dict(cfg,source_index=str(index.path),source_identity=index.digest)
        result=prepare(cfg,w,None);public=read_json(w/result['index_path'])['summary']
        self.assertEqual(public['seeds'],[1]);self.assertEqual(public['source_seed_count'],2)
        self.assertEqual(public['seed_coverage'],.5);self.assertEqual(public['attempted'],1)

    def test_empty_and_incompatible_inputs_do_not_freeze(self):
        for count in (0,2):
            with self.subTest(count=count):
                _,cfg,w,_=setup_stage(count=count)
                (w/'outputs/submission/prepare_inputs.py').write_text('from ours_public_api import InputUnavailable\ndef prepare_inputs(context):raise InputUnavailable("explicit missing input")\n')
                if count:
                    result=prepare(cfg,w,None);self.assertEqual(result['case_count'],0)
                    self.assertEqual(result['exclusion_counts'],{'input_unavailable':2})
                else:
                    with self.assertRaises(ValueError):prepare(cfg,w,None)
                self.assertFalse((Path(cfg['root'])/'prepared.json').exists())
                self.assertFalse((w/'inputs/prepared_bundle.json').exists())


class HelperProductionWiring(unittest.TestCase):
    def test_actual_stage_publishes_and_registers_identical_helper_bytes(self):
        root=work();stages=Stages(root/'ours/tasks/neutral',{},30,None);seen=[]
        def backend(job,*,workspace,**kwargs):
            packet=read_json(workspace/'inputs/task_packet.json')
            tools=StageTools(workspace,dict(workspace=str(workspace),role='A12'))
            for name,function in [('authoring.py','event_fixture'),('critic_math.py','distance3'),('case_data.py','load_prepared_case')]:
                source='helper:'+name;entry=packet['sources'][source]
                self.assertEqual(entry['sha256'],hashlib.sha256((workspace/entry['file']).read_bytes()).hexdigest())
                response=json.loads(tools.execute('packet_read',dict(source=source,functions=[function])))
                body=response['records'][0]['value']['source']['functions'][function]['source']
                self.assertIn('def '+function+'(',body)
            with self.assertRaises(ValueError):tools.execute('packet_read',dict(source='helper:authoring.py',functions=['no_such_function']))
            self.assertFalse((workspace/'inputs/self_test.py').exists());self.assertFalse((workspace/'inputs/call_core.py').exists())
            seen.append(workspace)
            return dict(process_stop_cause='returned',process_tree_stopped=True)
        with patch.object(stages.backend,'run',side_effect=backend),patch('policies.ours.tool_pool.agent.published_runtime_files',wraps=published_runtime_files) as runtime:
            stages.run('outer_01/analysis','A12',{})
        self.assertEqual(runtime.call_count,1);self.assertEqual(len(seen),1)

    def test_other_roles_do_not_gain_a12_helpers_or_sources(self):
        for role,stage in [('A3','outer_01/problems/p01/inner_01'),('A4','outer_01/programs'),('A5','outer_01/maintenance')]:
            with self.subTest(role=role):
                stages=Stages(work()/'ours/tasks/neutral',{},30,None)
                def backend(job,*,workspace,**kwargs):
                    packet=read_json(workspace/'inputs/task_packet.json')
                    self.assertNotIn('helper:authoring.py',packet['sources'])
                    self.assertNotIn('helper:case_data.py',packet['sources'])
                    self.assertFalse((workspace/'inputs/authoring.py').exists())
                    self.assertFalse((workspace/'inputs/self_test_worker.py').exists())
                    self.assertFalse((workspace/'inputs/stage/a12_guides').exists())
                    tools=StageTools(workspace,dict(workspace=str(workspace),role=role))
                    with self.assertRaises(ValueError):tools.execute('packet_read',dict(sections=['prepared'],problem_id='p01'))
                    with self.assertRaises(ValueError):tools.execute('packet_read',dict(sections=['a12_guide_design']))
                    return dict(process_stop_cause='returned',process_tree_stopped=True)
                with patch.object(stages.backend,'run',side_effect=backend):stages.run(stage,role,{})

    def test_material_assets_and_runtime_conflicts_fail_before_backend(self):
        for supplied,assets in [({'authoring.py':b'foreign content'},{}),
                                ({'stage/a12_guides/02_contract_evaluation.md':b'foreign guide'},{}),
                                ({},{'authoring.py':b'foreign asset'}),
                                ({'assets/shared.txt':b'one'},{'assets/shared.txt':b'two'})]:
            with self.subTest(material=list(supplied),assets=list(assets)):
                stages=Stages(work()/'ours/tasks/neutral',{},30,None);stages.asset_files=assets
                with patch.object(stages.backend,'run') as backend:
                    with self.assertRaisesRegex(DeliveryError,'conflicting stage input'):
                        stages.run('outer_01/analysis','A12',{},supplied)
                    backend.assert_not_called()

    def test_identical_duplicate_content_is_allowed(self):
        stages=Stages(work()/'ours/tasks/neutral',{},30,None)
        raw=published_runtime_files('A12')['authoring.py'].read_bytes()
        with patch.object(stages.backend,'run',return_value=dict(process_stop_cause='returned',process_tree_stopped=True)) as backend:
            stages.run('outer_01/analysis','A12',{},{'authoring.py':raw})
        self.assertEqual(backend.call_count,1)

    def test_missing_required_helper_cannot_be_silently_registered(self):
        from policies.ours.tool_pool.views import task_packet
        with self.assertRaisesRegex(ValueError,'missing required A12 helper'):
            task_packet('outer_01/analysis','A12',{}, {},{})


class FullQuerySemantics(unittest.TestCase):
    def test_returned_full_query_keeps_real_diagnostics_and_projection(self):
        w,*_=critic_fixtures.A12CriticSelfTest().package()
        reader=Reader(w/'inputs',capability={'role':'A12'})
        for selection in (None,False,True):
            query=dict(cases=['case_01'],problem_id='p01',case_fields=['inputs','context'])
            if selection is not None:query['include_reference_diagnostics']=selection
            first=value(reader,query)['cases'][0];follow=first['full_query']
            self.assertEqual('include_reference_diagnostics' in follow,selection is not None)
            if selection is not None:self.assertIs(follow['include_reference_diagnostics'],selection)
            self.assertNotIn('offset',follow);self.assertNotIn('version',follow)
            self.assertEqual(follow['case_fields'],query['case_fields'])
            full=value(reader,follow)['cases'][0]
            self.assertEqual(full['id'],first['id']);self.assertEqual(full['diagnostics'],first['diagnostics'])
            if selection:
                self.assertEqual(full['diagnostics']['reference_diagnostics']['status'],'available')
                self.assertTrue(full['diagnostics']['references']);self.assertIn('assets',full['diagnostics'])
                self.assertIn('unavailable',full['diagnostics']);self.assertIn('config',full['diagnostics'])
            else:self.assertNotIn('references',full['diagnostics'])
        for role in ('A3','A4','A5'):
            with self.assertRaises(ValueError):Reader(w/'inputs',capability={'role':role}).query(query)

    def test_large_full_followup_keeps_versioned_pagination(self):
        w,*_=critic_fixtures.A12CriticSelfTest().package(inputs={'points':np.arange(12000,dtype=np.float64).reshape(-1,3)})
        reader=Reader(w/'inputs',capability={'role':'A12'})
        first=value(reader,dict(cases=['case_01'],problem_id='p01',case_fields=['inputs'],include_reference_diagnostics=True))['cases'][0]
        query=first['full_query'];page=reader.query(query)
        self.assertTrue(page['exported_complete']);self.assertFalse(page['displayed_complete'])
        complete=read_json(w/page['export_file']);case=complete['cases'][0]
        self.assertEqual(case['case']['inputs']['points']['items'][-1],[11997.,11998.,11999.])
        self.assertEqual(case['diagnostics'],first['diagnostics']);count=page['returned_blocks'];version=page['export_version']
        while not page['complete']:
            page=reader.query(query|dict(offset=page['next_offset'],version=version));count+=page['returned_blocks']
        self.assertEqual(count,page['total_blocks']);self.assertEqual(page['export_version'],version)


class CoordinateMetadataBoundary(unittest.TestCase):
    def test_business_schema_and_examples_are_untouched(self):
        from robolab.agent_tools.contracts import load_public_contract,resolve_coordinates
        schema={'type':'object','properties':{'coordinate_ref':{'type':'string'},'coordinate_definition':{'type':'object'},
            'nested':{'$ref':'#/$defs/record'}},'$defs':{'record':{'items':{'$dynamicRef':'#anchor'}}}}
        data={'coordinate_ref':'ordinary business value','coordinate_definition':{'coordinate_ref':'business'}}
        meta=dict(coordinate_ref='tcp',input_schema=schema,output_schema=schema,examples=[data])
        document=dict(coordinate_definitions={'tcp':{'origin':'neutral center'}},tools={'one':meta,'two':meta},business=data)
        path=work()/'contract.json';path.write_text(json.dumps(document));resolved=load_public_contract(path)
        self.assertEqual(resolved['tools']['one']['input_schema'],schema)
        self.assertEqual(resolved['tools']['one']['output_schema'],schema)
        self.assertEqual(resolved['tools']['one']['examples'],[data]);self.assertEqual(resolved['business'],data)
        self.assertEqual(resolve_coordinates(schema,{}),schema)
        resolved['tools']['one']['coordinate_definition']['origin']='changed'
        self.assertEqual(resolved['tools']['two']['coordinate_definition']['origin'],'neutral center')
        self.assertEqual(load_public_contract(path)['tools']['one']['coordinate_definition']['origin'],'neutral center')

    def test_unknown_cycles_and_explicit_definition_conflict_fail(self):
        from robolab.agent_tools.contracts import resolve_coordinates
        for obj,defs in [({'coordinate_ref':'unknown'},{}),({'coordinate_ref':'a'},{'a':{'coordinate_ref':'b'},'b':{'coordinate_ref':'a'}}),
                         ({'coordinate_ref':'a','coordinate_definition':{'origin':'other'}},{'a':{'origin':'declared'}})]:
            with self.assertRaises(ValueError):resolve_coordinates(obj,defs)

    def test_real_public_contract_changes_only_the_requested_reference_point(self):
        from robolab.agent_tools.contracts import load_public_contract
        from policies.ours.tool_pool.manifest import public_tool_catalog
        document=load_public_contract();raw=json.loads((Path(__file__).resolve().parents[3]/'configs/agent_tools/contracts/lift2_tool_contract.json').read_text())
        for name,contract in document['tools'].items():
            expected=deepcopy(raw['tools'][name])
            if 'coordinate_ref' in expected:expected['coordinate_definition']=raw['coordinate_definitions'][expected['coordinate_ref']]
            self.assertEqual(contract,expected)
        point=document['tools']['solve_ik']['reference_point']
        self.assertIn('only when offset_translation is zero',point)
        self.assertEqual(public_tool_catalog(['lift2.solve_ik@1'])[0]['contract']['reference_point'],point)


class SolveIkReferencePoint(unittest.TestCase):
    def target(self,offset,include_lift):
        from robolab.core.runtime.isaac_lift2 import IsaacLift2Runtime
        from robolab.core.motion.lift2_model import FULL_JOINT_NAMES
        class Solver:
            def solve(self,arm,target,joints,lift):self.target=target.copy();return joints
            def solve_arm_and_lift(self,arm,target,joints,lift):self.target=target.copy();return joints,lift
        base=np.array([.4,-.7,.2]);base_q=Rotation.from_euler('xyz',[.1,-.3,.8]).as_quat()[[3,0,1,2]]
        position=np.array([1.2,.3,.9]);q=Rotation.from_euler('xyz',[.5,.7,-.4]).as_quat()[[3,0,1,2]]
        robot=SimpleNamespace(joint_names=list(FULL_JOINT_NAMES),data=SimpleNamespace(root_pos_w=base[None,:],root_quat_w=base_q[None,:],joint_pos=np.zeros((1,20))))
        runtime=object.__new__(IsaacLift2Runtime);runtime.env=SimpleNamespace(scene={'robot':robot});runtime._kinematics=Solver()
        result=runtime.solve_lift2_ik_world(position,q,arm=0,offset_translation=offset,include_lift=include_lift)
        rb=Rotation.from_quat(base_q[[1,2,3,0]]).as_matrix();rw=Rotation.from_quat(q[[1,2,3,0]]).as_matrix()
        target=runtime._kinematics.target;np.testing.assert_allclose(target[:3,:3],rb.T@rw)
        expected=position-rw@offset;np.testing.assert_allclose(base+rb@target[:3,3],expected)
        self.assertEqual(result.shape,(20,));return position,expected

    def test_zero_offset_is_gripper_center_through_real_target_path(self):
        for include_lift in (False,True):
            p,goal=self.target(np.zeros(3),include_lift);np.testing.assert_allclose(p,goal)

    def test_rotated_offset_and_nonzero_base_use_local_offset(self):
        offset=np.array([.03,-.02,.06])
        for include_lift in (False,True):
            p,goal=self.target(offset,include_lift)
            self.assertGreater(np.linalg.norm(goal-(p-offset)),.01)

    def test_ours_reader_eval_and_real_aspire_document_use_same_contract(self):
        from robolab.agent_tools.contracts import load_public_contract,coordinate_guidance
        from robolab.benchmark.aspire_workspace import prepare_task_agent_workspace
        from policies.ours.tool_pool.manifest import public_tool_catalog
        from robolab.eval.lift2_prompt import PUBLIC_ROBOT_CONTEXT,ASPIRE_CODE_PROMPT,CAPX_CODE_PROMPT
        point=load_public_contract()['tools']['solve_ik']['reference_point'];ids=['lift2.solve_ik@1']
        catalog=public_tool_catalog(ids);stages=Stages(work()/'ours/tasks/neutral',{},30,None)
        def backend(job,*,workspace,**kwargs):
            reader=Reader(workspace/'inputs',capability={'role':'A12'})
            contract=reader.read_tools(['solve_ik'])['solve_ik']['contract']
            self.assertEqual(contract['reference_point'],point);self.assertEqual(contract['quaternion'],'wxyz')
            self.assertIn(point,(workspace/'inputs/brief.md').read_text())
            return dict(process_stop_cause='returned',process_tree_stopped=True)
        with patch.object(stages.backend,'run',side_effect=backend):
            stages.run('outer_01/analysis','A12',dict(formal_tools={t['tool_id']:dict(t,locked=True) for t in catalog}))
        root=work();task=root/'neutral_task.py';task.write_text('class NeutralTask:\n agent_tools=("lift2.solve_ik@1",)\n instruction="Inspect the declared numerical interface."\n')
        library=root/'skills';library.mkdir();workspace=root/'aspire_workspace'
        manifest=prepare_task_agent_workspace(task_file=task,skill_library=library,workspace=workspace,reference_revision='neutral-interface-regression')
        self.assertEqual(manifest['selected_tool_ids'],ids)
        self.assertIn(point,(workspace/'inputs/api-reference.md').read_text())
        for text in (coordinate_guidance(),PUBLIC_ROBOT_CONTEXT,ASPIRE_CODE_PROMPT,CAPX_CODE_PROMPT):self.assertIn(point,text)


class CliFixtureSelection(unittest.TestCase):
    def package(self):return critic_fixtures.A12CriticSelfTest().package({'metrics':[],'references':[]})[0]

    def cli(self,w,path=None,label='check'):
        args=['--out','outputs/self_test/'+label]
        if path is not None:args+=['--fixtures',str(path)]
        result,summary=critic_fixtures.A12CriticSelfTest().run_cli(w,args)
        return result,summary,read_json(w/('outputs/self_test/'+label+'/index.json'))['records']

    def test_default_keeps_existing_full_checks_and_actual_hash(self):
        w=self.package();default=w/'outputs/submission/problems/p01/critic_fixtures.jsonl'
        result,summary,_=self.cli(w)
        self.assertEqual(result.returncode,0,result.stderr);self.assertTrue(summary['passed'],summary)
        self.assertEqual(summary['fixture_sha256'],hashlib.sha256(default.read_bytes()).hexdigest())

    def test_legal_alternate_ignores_missing_or_damaged_default_and_keeps_scope(self):
        for mode in ('missing','damaged'):
            with self.subTest(default=mode):
                w=self.package();default=w/'outputs/submission/problems/p01/critic_fixtures.jsonl'
                alternate=w/'outputs/submission/shared/alternate.jsonl';alternate.parent.mkdir();alternate.write_bytes(default.read_bytes()+b'\n')
                if mode=='missing':default.unlink()
                else:default.write_text('{broken default\n')
                selected=alternate.relative_to(w) if mode=='missing' else alternate
                result,summary,_=self.cli(w,selected)
                self.assertEqual(result.returncode,0,(result.stderr,summary));self.assertTrue(summary['passed'],summary)
                self.assertEqual(summary['fixture_sha256'],hashlib.sha256(alternate.read_bytes()).hexdigest())

    def test_invalid_alternate_aggregates_its_own_filenames_and_lines(self):
        w=self.package();default=w/'outputs/submission/problems/p01/critic_fixtures.jsonl'
        alternate=w/'outputs/submission/shared/broken.jsonl';alternate.parent.mkdir()
        rows=[json.loads(line) for line in default.read_text().splitlines() if line.strip()]
        rows[0]['expected']['atol']=.5;rows[1]['answer_source']={}
        alternate.write_text('\n'.join(json.dumps(r) for r in rows)+'\n{bad json\n')
        result,summary,records=self.cli(w,alternate)
        self.assertNotEqual(result.returncode,0);self.assertFalse(summary['passed'])
        errors=[r for r in records if r['status']=='error']
        self.assertEqual({r['line'] for r in errors},{1,2,len(rows)+1})
        self.assertEqual({r['file'] for r in errors},{str(alternate.relative_to(w))})
        self.assertEqual(summary['fixture_sha256'],hashlib.sha256(alternate.read_bytes()).hexdigest())
        self.assertFalse(any(r['kind']=='import' for r in records))

    def test_outside_paths_and_outside_symlinks_are_never_read_or_hashed(self):
        for symlink in (False,True):
            with self.subTest(symlink=symlink):
                w=self.package();outside=w/'evidence/foreign.jsonl';outside.write_text('outside secret data')
                selected=outside
                if symlink:
                    selected=w/'outputs/submission/foreign_link.jsonl';selected.symlink_to(outside)
                diagnostic_runtime(w)
                script='''import sys,json
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,'inputs')
import self_test as checker
outside=Path(sys.argv[2]).resolve()
old_bytes,old_text=Path.read_bytes,Path.read_text
def guard_bytes(path,*args,**kwargs):
 if path.resolve()==outside:raise AssertionError('outside bytes were read or hashed')
 return old_bytes(path,*args,**kwargs)
def guard_text(path,*args,**kwargs):
 if path.resolve()==outside:raise AssertionError('outside text was read')
 return old_text(path,*args,**kwargs)
with patch.object(Path,'read_bytes',guard_bytes),patch.object(Path,'read_text',guard_text):
 rc=checker.run_critic_self_test('outputs/submission',problem_id='p01',fixtures=sys.argv[1],out='outputs/self_test/denied')
assert rc==1
assert json.loads(Path('outputs/self_test/denied/summary.json').read_text())['fixture_sha256'] is None
'''
                result=subprocess.run([PYTHON,'-B','-c',script,str(selected),str(outside)],cwd=w,capture_output=True,text=True,
                    env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',TMPDIR=str(w/'.tmp')),timeout=30)
                self.assertEqual(result.returncode,0,result.stderr)
                summary=read_json(w/'outputs/self_test/denied/summary.json');self.assertFalse(summary['passed'])
                self.assertIsNone(summary['fixture_sha256'])

    def test_native_self_test_still_rejects_fixture_override(self):
        from test_public_authoring import DerivedStageStatus
        w,cap=DerivedStageStatus().package()
        schema=next(s for s in StageTools(w,cap).schemas if s['name']=='self_test')
        self.assertEqual(set(schema['parameters']['properties']),{'problem_id'})
        with self.assertRaisesRegex(ValueError,'unsupported self_test arguments'):
            StageTools(w,cap).execute('self_test',dict(problem_id='p01',fixtures='alternate.jsonl'))


if __name__=='__main__':unittest.main()

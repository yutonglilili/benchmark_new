"""Public contracts, display-only projections and canonical A12 authoring; CPU only."""
import ast
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
from scipy.spatial.transform import Rotation

from test_tool_pool import work, PYTHON, tool_contract, packet_material
from test_current_protocol import indexed
from test_offline_scoring import batch_workspace
from policies.ours.runtime import encode, restore_public
from policies.ours.tool_pool.storage import publish, read_json, identity
from policies.ours.tool_pool.packet_reader import Reader, ProjectionError
from policies.ours.tool_pool.delivery import normalize_critic
from policies.ours.tool_pool.validation import fixture_preflight, FixtureError, a12_static_diagnostics
from policies.ours.tool_pool import authoring


def replace(path, value):
    path=Path(path)
    if path.exists():path.unlink()
    path.write_text(json.dumps(value))


def decode_records(records):
    """Consume the Reader's documented lossless structural block protocol."""
    rebuilt=None
    def parts(pointer):return [p.replace('~1','/').replace('~0','~') for p in pointer[1:].split('/')] if pointer else []
    def at(pointer):
        node=rebuilt
        for key in parts(pointer):node=node[int(key)] if isinstance(node,list) else node[key]
        return node
    def assign(pointer,value):
        nonlocal rebuilt
        keys=parts(pointer)
        if not keys:rebuilt=value;return
        node=rebuilt
        for key in keys[:-1]:node=node[int(key)] if isinstance(node,list) else node[key]
        node[int(keys[-1]) if isinstance(node,list) else keys[-1]]=value
    for block in records:
        pointer=block['pointer']
        if 'container' in block:assign(pointer,{} if block['container']=='object' else [None]*block['length'])
        elif 'array_offset' in block:
            node=at(pointer);start=block['array_offset'];node[start:start+len(block['items'])]=block['items']
        elif 'string_offset' in block:assign(pointer,('' if block['string_offset']==0 else at(pointer))+block['value_part'])
        else:assign(pointer,block['value'])
    return rebuilt


def value(reader, query):
    page=reader.query(query)
    if 'export_file' in page:return read_json(reader.inputs_root.parent/page['export_file'])
    if not page['complete']:raise AssertionError(page)
    return decode_records(page['records'])


class PublicCoordinates(unittest.TestCase):
    def test_active_rotation_matches_independent_vectors_and_scipy(self):
        from policies.ours.tool_pool.critic_math import rotate_vector_xyzw
        vector=np.array([.7,-.2,1.1]);original=vector.copy()
        for rotation in [Rotation.identity(), *[Rotation.from_euler(axis,angle,degrees=True)
                for axis in 'xyz' for angle in (-90,90)], Rotation.from_euler('xyz',[.3,-.8,.7])]:
            q=rotation.as_quat();before=q.copy()
            for scale in (1.,-1.,1e300,1e-300):
                actual=rotate_vector_xyzw(q*scale,vector)
                self.assertEqual(actual.dtype,np.float64)
                np.testing.assert_allclose(actual,rotation.apply(vector),atol=1e-14)
            np.testing.assert_array_equal(q,before)
        np.testing.assert_array_equal(vector,original)
        np.testing.assert_allclose(rotate_vector_xyzw([.5,.5,.5,.5],[1,2,3]),[3,1,2])
        np.testing.assert_array_equal(rotate_vector_xyzw([0,0,0,9],[0,0,0]),[0,0,0])
        for q in ([0,0,0,0],[0,0,float('nan'),1],[0,0,float('inf'),1],[0,0,1],[[0,0],[0,1]]):
            with self.assertRaises(ValueError):rotate_vector_xyzw(q,vector)
        for v in ([0,0],[[1,2,3]],[0,float('inf'),0]):
            with self.assertRaises(ValueError):rotate_vector_xyzw([0,0,0,1],v)

    def test_context_binding_contract_uses_complete_catalog_and_exact_locations(self):
        from policies.ours.tool_pool.validation import context_binding_contract
        binding=dict(operation='read',required=True,max_public_calls=3,invalidated_by=['move'])
        self.assertEqual(context_binding_contract({'value':binding},{'read','move'}),{'value':binding})
        self.assertEqual(context_binding_contract({'value':dict(binding,operation='legal_but_absent')},
                                                {'read','move','legal_but_absent'})['value']['operation'],'legal_but_absent')
        for field,value in [('operation','read@1'),('operation','unknown'),('required',1),('max_public_calls',True),
                            ('max_public_calls',-1),('invalidated_by',None),('invalidated_by',['unknown']),
                            ('target_entity',''),('extra',0)]:
            with self.subTest(field=field,value=value):
                with self.assertRaises(ValueError) as raised:
                    context_binding_contract({'value':dict(binding,**{field:value})},{'read','move'})
                self.assertTrue(raised.exception.location['json_pointer'].startswith('/context_bindings/value/'+field))
        for invalid in ({},None,[],{'../path':binding},{'v'*65:binding},{'value':{'operation':'read'}}):
            with self.assertRaises(ValueError):context_binding_contract(invalid,{'read','move'})
        self.assertEqual(context_binding_contract({'value':binding}),{'value':binding})
        reference=authoring.reference()
        self.assertEqual(authoring.reference_for_step('prepare')['context_bindings'],reference['context_bindings'])
        self.assertIn('rotate_vector_xyzw',authoring.reference_for_step('critic')['numerical_helpers'])

    def test_public_reference_resolution_copy_cycle_unknown_and_schema_ref(self):
        from robolab.agent_tools.contracts import load_public_contract, resolve_coordinates
        contract=load_public_contract();copy=load_public_contract()
        tcp=contract['tools']['sample_grasp_pose']['coordinate_definition']
        self.assertEqual(tcp['axes'],{'+X':'approach','+Y':'gripper opening/closing','+Z':'binormal'})
        tcp['axes']['+X']='mutated'
        self.assertEqual(copy['coordinate_definitions']['lift2_tcp']['axes']['+X'],'approach')
        schema={'$ref':'#/$defs/local','properties':{'pose':{'$ref':'#/$defs/local'}}}
        self.assertEqual(resolve_coordinates(schema,{}),schema)
        for ref,definitions in [('missing',{}),('a',{'a':{'coordinate_ref':'b'},'b':{'coordinate_ref':'a'}})]:
            with self.assertRaises(ValueError):resolve_coordinates({'coordinate_ref':ref},definitions)

    def test_actual_grasp_conversion_and_nontrivial_pregrasp_axis(self):
        from robolab.core.motion.frames import contact_grasp_camera_to_tcp_world, CONTACT_GRASP_TO_LIFT2_TCP, CONTACT_GRASP_GRIPPER_DEPTH
        from robolab.core.capabilities.lift2 import Lift2ToolCapabilities
        camera=np.eye(4);camera[:3,:3]=Rotation.from_euler('xyz',[.4,.7,-.3]).as_matrix();camera[:3,3]=[.3,-.2,1.1]
        model=np.eye(4);model[:3,:3]=Rotation.from_euler('zyx',[.2,-.6,.5]).as_matrix();model[:3,3]=[.1,.2,.4]
        tcp=contact_grasp_camera_to_tcp_world(camera,model)
        np.testing.assert_allclose(tcp[:3,:3],camera[:3,:3]@model[:3,:3]@CONTACT_GRASP_TO_LIFT2_TCP)
        np.testing.assert_allclose(tcp[:3,3],(camera@model@np.array([0,0,CONTACT_GRASP_GRIPPER_DEPTH,1]))[:3])
        q=Rotation.from_matrix(tcp[:3,:3]).as_quat();p=tcp[:3,3]
        pre,pre_q=Lift2ToolCapabilities._pregrasp_from_grasp(p,q,standoff_distance_m=.123)
        np.testing.assert_allclose(pre,p-.123*tcp[:3,0]);np.testing.assert_array_equal(pre_q,q)
        self.assertGreater(np.linalg.norm(pre-(p-.123*tcp[:3,2])),.1)

    def test_world_base_and_quaternion_orders_remain_api_specific(self):
        from robolab.agent_tools.contracts import load_public_contract, coordinate_guidance
        from robolab.core.motion.frames import world_pose_to_base,base_pose_to_world
        from policies.ours.tool_pool.critic_math import orientation_error_xyzw
        tools=load_public_contract()['tools']
        self.assertEqual(tools['get_object_pose']['quaternion'],'wxyz');self.assertNotIn('coordinate_ref',tools['get_object_pose'])
        self.assertEqual(tools['get_robot_relative_eef_pose']['frame'],'robot base')
        self.assertEqual(tools['get_current_eef_pose']['frame'],'world')
        q=Rotation.from_euler('xyz',[.2,-.5,.8]).as_quat();qw=q[[3,0,1,2]]
        bq=Rotation.from_euler('z',.9).as_quat()[[3,0,1,2]];p=np.array([1.,2.,3.]);base=np.array([.4,-.2,.3])
        bp,bquat=world_pose_to_base(p,qw,base,bq);rp,rq=base_pose_to_world(bp,bquat,base,bq)
        np.testing.assert_allclose(rp,p);self.assertAlmostEqual(orientation_error_xyzw(q,rq[[1,2,3,0]]),0,places=6)
        generic={'tools':{'generic_sensor':{'frame':'sensor','units':'pixels'}}}
        self.assertNotIn('Lift2',coordinate_guidance(generic))

    def test_orientation_sign_and_invalid_values_raise(self):
        from policies.ours.tool_pool.critic_math import orientation_error_xyzw
        q=Rotation.from_euler('xyz',[.2,.6,.8]).as_quat()
        self.assertAlmostEqual(orientation_error_xyzw(q,-q),0,places=6)
        for invalid in ([0,0,0,0],[0,0,float('nan'),1],[0,float('inf'),0,1],[[0,0],[0,1]],[0,0,1]):
            with self.assertRaises(ValueError):orientation_error_xyzw(q,invalid)

    def test_public_sources_and_projection_are_part_of_runtime_identity(self):
        from policies.ours.tool_pool.agent import stage_runtime_revision
        original=Path.read_bytes;before=stage_runtime_revision()
        for name in ('authoring.py','packet_reader.py','manifest.py','contracts.py','lift2_tool_contract.json'):
            def changed(path, name=name):
                raw=original(path)
                return raw+b'\nchanged source semantics' if path.name==name else raw
            with patch.object(Path,'read_bytes',changed):self.assertNotEqual(stage_runtime_revision(),before,name)

    def test_catalog_pool_packet_briefs_and_reader_retain_shared_contract(self):
        from policies.ours.tool_pool.manifest import public_tool_catalog
        from policies.ours.tool_pool.pool import Pool
        from policies.ours.tool_pool.views import task_packet,render_brief
        from robolab.agent_tools.contracts import load_public_contract
        ids=['lift2.get_current_eef_pose@1','lift2.get_robot_relative_eef_pose@1','lift2.solve_ik@1','lift2.get_object_pose@1']
        catalog=public_tool_catalog(ids);root=work();pool=Pool(root/'library',catalog);tools=pool.load(pool.initial)['tools']
        self.assertEqual(set(tools),set(ids))
        original=load_public_contract()['tools']
        for role in ('A12','A3','A4'):
            p=task_packet('outer_01/analysis',role,{'formal_tools_file':'formal.json'},{'formal_tools':tools},packet_material(role))
            brief=render_brief(p);self.assertIn('gripper_center',brief);self.assertIn('"+X": "approach"',brief)
            self.assertEqual(p['facts']['coordinate_definitions']['value']['lift2_tcp'],original['solve_ik']['coordinate_definition'])
            for entry in catalog:
                self.assertEqual(p['tool_definitions'][entry['name']]['dependencies'],entry['dependencies'])
            folder=root/role;folder.mkdir();(folder/'task_packet.json').write_text(json.dumps(p));reader=Reader(folder)
            for entry in catalog:
                expected={k:v for k,v in original[entry['name']].items() if k not in ('example','examples','sequence','solver')}
                self.assertEqual(reader.read_tools([entry['name']])[entry['name']]['contract'],expected)
        from robolab.eval.lift2_prompt import PUBLIC_ROBOT_CONTEXT,ASPIRE_CODE_PROMPT,CAPX_CODE_PROMPT
        self.assertIn('lift2_tcp',PUBLIC_ROBOT_CONTEXT)
        self.assertIn(PUBLIC_ROBOT_CONTEXT,ASPIRE_CODE_PROMPT);self.assertIn(PUBLIC_ROBOT_CONTEXT,CAPX_CODE_PROMPT)


class PublicReaderProjection(unittest.TestCase):
    def materials(self, observation):
        from policies.ours.tool_pool.views import task_packet
        root=work();context=dict(capture_id='record-A',operation='numeric_read',observation=encode(observation),args=[],kwargs={})
        index=indexed(root,[dict(context=context,capture_id='record-A',execution_id='execution-A',seed=17,outcome='failure',program='program-A',source={})])
        w=root/'workspace';(w/'inputs').mkdir(parents=True);publish(w/'inputs/task_packet.json',task_packet('outer_01/analysis','A12',{}, {},packet_material('A12')))
        cap=dict(role='A12',source_index=str(index.path),source_identity=index.digest)
        return Reader(w/'inputs',capability=cap),index

    def test_material_decode_preserves_array_tuple_precision_nonfinite(self):
        observation=dict(samples=np.array([[.123456789123456,float('nan')],[float('inf'),float('-inf')]],dtype=np.float64),pair=(np.int64(19),None),empty=[])
        reader,index=self.materials(observation);before=Path(index[0]['data_file']).read_bytes()
        result=value(reader,dict(materials={'operations':['numeric_read']},material_fields=['observation'],view='full'))
        shown=result['materials']['entries'][0]['context']['observation']
        self.assertNotIn('npy',json.dumps(shown));self.assertNotIn('base64',json.dumps(shown))
        a=shown['samples'];self.assertEqual(a['dtype'],'float64');self.assertEqual(a['shape'],[2,2]);self.assertEqual(a['items'][0][0],observation['samples'][0,0])
        self.assertEqual(shown['pair'],{'__ours_tuple__':[19,None]})
        self.assertEqual(a['items'][0][1]['__ours_type__'],'float');self.assertEqual(shown['empty'],[])
        self.assertEqual(Path(index[0]['data_file']).read_bytes(),before)
        np.testing.assert_equal(restore_public(index.load(index[0],source=False)['context'])['observation']['samples'],observation['samples'])

    def test_summary_bounded_and_selected_fields_do_not_expand_images(self):
        reader,index=self.materials(dict(image=np.zeros((120,160,3),dtype=np.uint8),points=np.ones((40000,3))))
        result=value(reader,dict(materials={'operations':['numeric_read']}));text=json.dumps(result)
        self.assertLess(len(text),4000);self.assertIn('uint8',text);self.assertIn('full_query',text)
        with self.assertRaises(ProjectionError):reader.query(dict(materials={'operations':['numeric_read']},material_fields=['not_a_field']))
        with self.assertRaises(ProjectionError):reader.query(dict(material_fields=['observation'],sections=['objective']))
        for role in ('A3','A4','A5'):
            other=Reader(reader.inputs_root,capability=dict(reader.capability,role=role))
            with self.assertRaises(ValueError):other.query(dict(materials={'operations':['numeric_read']}))

    def test_decode_corruption_names_record_and_never_returns_success(self):
        reader,_=self.materials({'value':2})
        with patch('policies.ours.runtime.restore_public',side_effect=ValueError('broken codec')):
            with self.assertRaisesRegex(ValueError,'entry '):reader.query(dict(materials={'operations':['numeric_read']}))

    def test_selected_full_material_export_and_pages_reconstruct_losslessly(self):
        reader,_=self.materials({'samples':np.arange(12000,dtype=np.float64),'unselected':np.zeros((100,100))})
        query=dict(materials={'operations':['numeric_read']},material_fields=['observation'],view='full')
        first=reader.query(query);self.assertTrue(first['exported_complete']);self.assertFalse(first['displayed_complete'])
        complete=read_json(reader.inputs_root.parent/first['export_file'])
        page=first;blocks=[]
        while True:
            blocks.extend(page['records'])
            if page['complete']:break
            page=reader.query(query|dict(offset=page['next_offset'],version=first['export_version']))
        rebuilt=decode_records(blocks)
        self.assertEqual(len(blocks),first['total_blocks']);self.assertEqual(rebuilt,complete)
        shown=rebuilt['materials']['entries'][0]['context']['observation']
        self.assertEqual(shown['samples']['items'],list(np.arange(12000,dtype=np.float64)))

    def test_native_projection_errors_are_structured_without_publication(self):
        from robolab.benchmark.stage_tools import StageTools
        reader,_=self.materials({'value':7})
        tools=StageTools(reader.inputs_root.parent,dict(reader.capability,workspace=str(reader.inputs_root.parent)))
        for fields in (['unknown'],[], 'observation'):
            result=json.loads(tools.execute('packet_read',dict(materials={'operations':['numeric_read']},material_fields=fields),
                before_publish=lambda: self.fail('read-only query published inputs')))
            self.assertFalse(result['ok']);self.assertEqual(result['error']['code'],'invalid_field_projection')

    def test_case_fields_deduplicate_content_but_keep_all_identities(self):
        w=batch_workspace({},values=[(1,7),(2,7)]);reader=Reader(w/'inputs',capability={'role':'A3'})
        result=value(reader,dict(cases=['case_01','case_02'],case_fields=['inputs'],view='full'))
        self.assertEqual(len(result['cases']),2);self.assertEqual(len(result['shared_inputs']),1)
        refs=[c['case']['inputs']['display_ref'] for c in result['cases']];self.assertEqual(refs[0],refs[1])
        self.assertNotEqual(result['cases'][0]['id'],result['cases'][1]['id'])
        self.assertEqual(reader.read_case('case_01').case.inputs,reader.read_case('case_02').case.inputs)
        self.assertIsNone(reader.read_case('case_01').api)
        with self.assertRaises(ProjectionError):reader.query(dict(cases=['case_01'],case_fields=['references']))

    def test_different_values_with_same_shape_never_deduplicate(self):
        w=batch_workspace({},values=[(1,7),(2,8)]);reader=Reader(w/'inputs',capability={'role':'A3'})
        result=value(reader,dict(cases=['case_01','case_02'],case_fields=['inputs']))
        self.assertNotIn('shared_inputs',result)
        self.assertEqual(value(reader,dict(cases=['case_01'],case_fields=['context']))['cases'][0]['case'].keys(),{'context'})


class AuthoringConveniences(unittest.TestCase):
    def test_operations_type_rejected_by_normalizer_helper_event_and_raw_preflight(self):
        from policies.ours.tool_pool.ours_critic_api import normalize_effect_checkpoint,effect_event
        rows,config=self.samples();checker=config['effect_checkers'][0]
        args=dict(checker=checker,public_context={},subjects=[dict(inputs={},output={},subject_role='output')],
            reached=True,references={},expected={'status':'pass'},
            answer_source=dict(kind='analytic_literal',explanation='Explicit independent fixture answer'))
        for operations in ({},'',None,0,False,(),[None],[1],['x']):
            value=dict(reached=True,event='subject_output_available',operations=operations)
            before=deepcopy(value)
            with self.subTest(operations=operations):
                with self.assertRaises(ValueError):normalize_effect_checkpoint(value)
                with self.assertRaises(ValueError):effect_event(dict(subjects=[],checkpoint=value))
                with self.assertRaises(ValueError):authoring.event_fixture(**args,checkpoint_details={'operations':operations})
                self.assertEqual(value,before)
                raw=deepcopy(rows);event=restore_public(raw[-1]['event']);event['checkpoint']['operations']=operations;raw[-1]['event']=encode(event)
                with self.assertRaises(FixtureError) as caught:fixture_preflight(raw,tool_contract(),config,set())
                self.assertEqual(caught.exception.location['json_pointer'],'/event/checkpoint/operations')
        generator=iter([{}])
        with self.assertRaises(ValueError):normalize_effect_checkpoint({'operations':generator})
        self.assertEqual(next(generator),{})

    def test_operations_copy_is_shallow_and_fixture_copy_remains_independent(self):
        from policies.ours.tool_pool.ours_critic_api import normalize_effect_checkpoint
        class Operations(list):pass
        class Operation(dict):pass
        op=Operation(name='move',output={'value':[1,2]});operations=Operations([op,{}])
        value=dict(reached=False,event='after_move',ref='capture',seq=5,operation_invocation_id='call',operations=operations)
        original=deepcopy(value);normal=normalize_effect_checkpoint(value)
        self.assertEqual(normal,value);self.assertIsNot(normal,value)
        self.assertIsNot(normal['operations'],operations);self.assertIs(normal['operations'][0],op)
        normal['operations'].append({});self.assertEqual(value,original)
        first=normalize_effect_checkpoint({});second=normalize_effect_checkpoint({})
        first['operations'].append({});self.assertEqual(second['operations'],[])
        self.assertIsNone(second['ref']);self.assertIsNone(second['seq']);self.assertIsNone(second['operation_invocation_id'])
        rows,config=self.samples();checker=config['effect_checkers'][0]
        args=dict(checker=checker,public_context={},subjects=[dict(inputs={},output={},subject_role='output')],
            reached=True,references={},expected={'status':'pass'},
            answer_source=dict(kind='analytic_literal',explanation='Explicit independent fixture answer'))
        for details in (None,{}, {'operations':[]},{'operations':operations}):
            fixture=authoring.event_fixture(**args,checkpoint_details=details)
            fixture_preflight(rows[:-1]+[fixture],tool_contract(),config,set())
        saved=deepcopy(fixture);op['output']['value'].append(3)
        self.assertEqual(fixture,saved)

    def test_four_fix_helper_rejects_wrong_operations_before_encoding(self):
        checker=normalize_critic({'metrics':[]},{},'motion')['effect_checkers'][0]
        args=dict(checker=checker,public_context={},subjects=[dict(inputs={},output={},subject_role='output')],
            reached=True,references={},expected={'status':'pass'},
            answer_source=dict(kind='analytic_literal',explanation='Explicit fixture answer'))
        for value in ({},''):
            with self.subTest(value=value),self.assertRaises(ValueError):
                authoring.event_fixture(**args,checkpoint_details={'operations':value})

    def test_real_checkpoint_and_fixture_have_the_same_public_object_shape(self):
        from policies.ours.tool_pool.ours_critic_api import effect_event
        from test_effect_intervals import MonitorEffectIntervals
        monitor,payloads,effects=MonitorEffectIntervals().two_outputs()
        real=payloads[0]
        checker=dict(checker_id=real['checker_id'],goal_kind=real['goal_kind'],checkpoint=real['checkpoint']['event'],reference_ids=[])
        args=dict(checker=checker,public_context=real['public_context'],subjects=real['subjects'],reached=True,
            expected={'status':'pass'},answer_source=dict(kind='analytic_literal',explanation='Explicit format fixture; this does not establish physical success.'),references={})
        details={k:real['checkpoint'][k] for k in ('ref','seq','operation_invocation_id','operations')}
        fixture=authoring.event_fixture(**args,checkpoint_details=details)
        actual,sample=effect_event(real),effect_event(restore_public(fixture['event']))
        self.assertEqual(vars(actual.checkpoint),vars(sample.checkpoint))
        self.assertTrue(all(isinstance(op,dict) for op in sample.checkpoint.operations))
        self.assertEqual([vars(s) for s in actual.subjects],[vars(s) for s in sample.subjects])
        config=dict(metrics=[],effect_checkers=[checker],references=[])
        required_output_rows=self.samples()[0][:-1]
        fixture_preflight(required_output_rows+[fixture],tool_contract(),config,set())
        old=effect_event(dict(real,checkpoint={'reached':True,'event':'after_move'}))
        self.assertIsNone(old.checkpoint.ref);self.assertIsNone(old.checkpoint.seq)
        self.assertIsNone(old.checkpoint.operation_invocation_id);self.assertEqual(old.checkpoint.operations,[])
        first=authoring.event_fixture(**args);second=authoring.event_fixture(**args)
        first_event=effect_event(restore_public(first['event']));second_event=effect_event(restore_public(second['event']))
        first_event.checkpoint.operations.append({'test':True})
        self.assertEqual(second_event.checkpoint.operations,[])
        for forbidden in ('event','reached','checker_id','goal_kind'):
            with self.assertRaises(ValueError):authoring.event_fixture(**args,checkpoint_details={forbidden:'override'})
        for bad in ({'seq':True},{'seq':0},{'seq':-1},{'ref':''},{'operation_invocation_id':4},
                    {'operations':{}},{'operations':[None]},
                    {'operations':[{'started_seq':3,'finished_seq':2}]},
                    {'operations':[{'started_seq':True,'finished_seq':2}]},
                    {'seq':4,'operations':[{'started_seq':3,'finished_seq':5}]}):
            with self.subTest(bad=bad):
                broken=deepcopy(fixture);event=restore_public(broken['event']);event['checkpoint'].update(bad);broken['event']=encode(event)
                with self.assertRaises(FixtureError) as caught:fixture_preflight(required_output_rows+[broken],tool_contract(),config,set())
                self.assertTrue(caught.exception.location['json_pointer'].startswith('/event/checkpoint'))

    def test_step_references_are_shared_metadata_and_standalone_importable(self):
        from policies.ours.tool_pool.delivery import problem_manifest_reference
        from policies.ours.tool_pool.views import A12_GUIDES, a12_guide_files
        from policies.ours.tool_pool.agent import published_runtime_files
        import subprocess
        full=authoring.reference()
        self.assertEqual(authoring.reference_for_step('diagnose')['manifest'],problem_manifest_reference())
        self.assertEqual(authoring.reference_for_step('design')['critic']['metrics'],full['critic']['metrics'])
        self.assertEqual(authoring.reference_for_step('prepare')['returns'],full['returns']['prepare_inputs'])
        self.assertEqual(authoring.reference_for_step('critic')['fixtures'],full['fixtures'])
        for step,(_,filename) in A12_GUIDES.items():
            text=a12_guide_files()['stage/a12_guides/'+filename].decode()
            appendix=json.loads(text.split('## Authoritative format reference\n\n```json\n',1)[1].split('\n```',1)[0])
            self.assertEqual(appendix,authoring.reference_for_step(step))
        with self.assertRaises(ValueError):authoring.reference_for_step('invented-step')
        root=work()
        for name,path in published_runtime_files('A12').items():(root/name).write_bytes(path.read_bytes())
        fixture_args=dict(checker=dict(checker_id='goal',goal_kind='execution_effect',checkpoint='after_move'),
            public_context={},subjects=[dict(inputs={},output={},subject_role='output')],reached=True,references={},
            expected={'status':'pass'},answer_source=dict(kind='analytic_literal',explanation='Explicit independent fixture answer'),
            checkpoint_details=dict(ref='capture',seq=5,operation_invocation_id='public',operations=[dict(started_seq=3,finished_seq=5)]))
        script="import json,sys,authoring; print(json.dumps({'reference':authoring.reference(),'steps':{step:authoring.reference_for_step(step) for step in ('diagnose','design','prepare','critic')},'fixture':authoring.event_fixture(**json.loads(sys.argv[1]))}))"
        result=subprocess.run([PYTHON,'-B','-c',script,json.dumps(fixture_args)],cwd=root,capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        public=json.loads(result.stdout)
        self.assertEqual(public['reference'],full)
        self.assertEqual(public['fixture'],authoring.event_fixture(**fixture_args))
        self.assertEqual(public['steps'],{step:authoring.reference_for_step(step) for step in A12_GUIDES})
        rejection_script="""import authoring,ours_delivery,validation
args=dict(checker=dict(checker_id='g',goal_kind='output_quality',checkpoint='subject_output_available'),public_context={},subjects=[dict(inputs={},output={},subject_role='output')],reached=True,references={},expected={'status':'pass'},answer_source=dict(kind='analytic_literal',explanation='Explicit independent answer'))
for operations in ({},'',None,0,False,(),[None],[1],['x']):
    try:authoring.event_fixture(**args,checkpoint_details={'operations':operations})
    except ValueError:pass
    else:raise AssertionError('Invalid operations escaped helper')
assert ours_delivery.effect_checkpoint('execution_effect','after_move')=='after_move'
try:ours_delivery.effect_checkpoint('execution_effect','after_move',public_operations=set())
except ValueError:pass
else:raise AssertionError('Empty public catalog bypassed')
"""
        rejected=subprocess.run([PYTHON,'-B','-c',rejection_script],cwd=root,capture_output=True,text=True)
        self.assertEqual(rejected.returncode,0,rejected.stderr)

    def samples(self):
        source=dict(kind='analytic_literal',explanation='Caller supplies the independent numeric identity answer.')
        case=dict(inputs=dict(value=7),context=dict(operation='numeric_read'))
        rows=[]
        for role,n in [('better',9),('worse',3),('boundary',7)]:
            rows.append(authoring.output_fixture(case=case,output={'value':n},role=role,pair_id='explicit_numeric_pair',
                expected=dict(score_min=n,score_max=n,ready=False),answer_source=source))
        rows.append(authoring.classification_fixture(case=case,expected={'evaluation_status':'quality'},answer_source=source,prepare_from_context=True))
        config=normalize_critic({'metrics':[]}, {}, 'perception')
        rows.append(authoring.event_fixture(checker=config['effect_checkers'][0],public_context={'operation':'numeric_read'},
            subjects=[dict(inputs={'value':7},output={'value':7},subject_role='output')],reached=True,references={},
            expected={'status':'pass'},answer_source=source))
        return rows,config

    def test_three_fixture_kinds_pass_existing_preflight_and_write_canonical(self):
        rows,config=self.samples();target=tool_contract({'input_schema':{'type':'object','required':['value']}})
        self.assertIn('explicit_numeric_pair',fixture_preflight(rows,target,config,set()))
        out=work()/'critic_fixtures.jsonl';summary=authoring.write_fixtures(out,rows)
        self.assertEqual(summary['records'],5);decoded=[json.loads(s) for s in out.read_text().splitlines()]
        self.assertEqual(rows,decoded);fixture_preflight(decoded,target,config,set())
        example=deepcopy(authoring.reference()['example']);example['id']='format_example'
        metrics=[dict(name='value',role='diagnostic',semantic='Supplied integer identity',unit='count',reference='analytic literal',applicability='numeric input',missing='error',scopes=['quality'])]
        fixture_preflight(rows+[example],target,normalize_critic({'metrics':metrics},{},'perception'),set())

    def test_missing_answers_bad_enums_and_wrong_atol_fail_without_execution(self):
        source=dict(kind='analytic_literal',explanation='Independent literal')
        kwargs=dict(output={'value':7},role='example',case={'inputs':{},'context':{}},expected={'ready':False},answer_source=source)
        for update in ({'expected':{}},{'answer_source':{}},{'expected':{'ready':'false'}},{'expected':{'ready':False,'atol':.1}}):
            with self.assertRaises(ValueError):authoring.output_fixture(**(kwargs|update))
        rows,config=self.samples()
        with self.assertRaises(ValueError):authoring.write_fixtures(work()/'bad.jsonl',[rows[0],rows[0]])
        rows[0]['case_ref']='unknown';rows[0].pop('case')
        with self.assertRaises(FixtureError):fixture_preflight(rows,tool_contract(),config,{'case_01'})
        with patch('importlib.util.spec_from_file_location',side_effect=AssertionError('submitted code import')):
            self.samples()

    def test_fixture_values_are_independent_and_ids_deterministic(self):
        rows,_=self.samples();again,_=self.samples();self.assertEqual(rows,again)
        rows[0]['case']['items']['inputs']['items']['value']=99
        self.assertEqual(restore_public(rows[1]['case'])['inputs']['value'],7)
        rows[0]['expected']['ready']=True;self.assertFalse(rows[1]['expected']['ready'])

    def test_explicit_parameter_binding_conflicts_and_unbound_values(self):
        metric=dict(name='error',role='gate',operator='le',semantic='Caller-defined numerical error',unit='count',reference='independent literal',applicability='usable numeric input',missing='error',scopes=['quality'])
        original={'parameters':{'unbound':19},'metrics':[metric]}
        bound=authoring.bind_parameter(original,parameter='chosen_limit',metric='error',value=2.5)
        self.assertEqual(bound['parameters'],{'unbound':19,'chosen_limit':2.5});self.assertEqual(bound['metrics'][0]['threshold'],2.5)
        self.assertNotIn('threshold',original['metrics'][0])
        self.assertEqual(authoring.bind_parameter(bound,parameter='chosen_limit',metric='error',value=2.5),bound)
        for change in ({'parameter':'unbound','metric':'error','value':2.5},{'parameter':'other','metric':'error','value':3.5},{'parameter':'x','metric':'unknown','value':2.5}):
            with self.assertRaises(ValueError):authoring.bind_parameter(bound,**change)

    def test_authoring_only_published_to_a12_and_reference_json_stable(self):
        from policies.ours.tool_pool.agent import published_runtime_files
        self.assertIn('authoring.py',published_runtime_files('A12'))
        for role in ('A3','A4','A5'):self.assertNotIn('authoring.py',published_runtime_files(role))
        reference=authoring.reference();self.assertEqual(json.loads(json.dumps(reference)),reference)
        tree=ast.parse(Path(authoring.__file__).read_text())
        self.assertFalse(any(isinstance(n,ast.Import) and any(x.name.startswith(('critic','candidate')) for x in n.names) for n in ast.walk(tree)))


class StaticDiagnosticsAndFacts(unittest.TestCase):
    def test_null_object_missing_fields_and_other_valid_fixture_lines_reported(self):
        root=work();publish(root/'target.json',dict(tool_contract(),objective='Neutral numeric interface',context_operations=['read']))
        (root/'prepare_inputs.py').write_text('def prepare_inputs(context):return context\n')
        (root/'critic.py').write_text('def classify_case(case,api):return {}\ndef evaluate(output,case,api):return {}\ndef check_effect(event,api):return {}\n')
        publish(root/'critic.json',{'metrics':[]})
        (root/'critic_fixtures.jsonl').write_text('{broken\n'+json.dumps({'id':'invalid_header','case':{'inputs':{},'context':{}},'expected':{}})+'\n')
        errors=a12_static_diagnostics(root,{},'perception',set())
        self.assertEqual({e['line'] for e in errors if e['file']=='critic_fixtures.jsonl'},{1,2})
        self.assertFalse(any('pairs and boundary' in e['message'] for e in errors))
        replace(root/'target.json',None)
        self.assertTrue(any(e.get('expected')=='object' for e in a12_static_diagnostics(root,{},'perception',set())))
        replace(root/'target.json',{})
        errors=a12_static_diagnostics(root,{},'perception',set())
        self.assertTrue(any(e['json_pointer']=='/input_schema' and e.get('actual')=='missing' for e in errors))
    def test_static_errors_aggregate_independent_files_and_skip_parse_dependents(self):
        root=work();(root/'target.json').write_text('{invalid JSON')
        (root/'prepare_inputs.py').write_text('def prepare_inputs(:\n pass')
        (root/'critic.json').write_text('{"metrics":[]}')
        (root/'critic.py').write_text('def evaluate(a):return {}\ndef classify_case(c,a):return {}\ndef check_effect(e,a):return {}')
        (root/'critic_fixtures.jsonl').write_text('{broken fixture\n')
        with patch('importlib.util.spec_from_file_location',side_effect=AssertionError('unisolated import')):
            errors=a12_static_diagnostics(root,{},'perception',set())
        self.assertEqual({e['file'] for e in errors},{'target.json','prepare_inputs.py','critic.py','critic_fixtures.jsonl'})
        self.assertTrue(any(e.get('line')==1 for e in errors));self.assertFalse(any('pair requires' in e['message'] for e in errors))

    def test_fixture_diagnostics_report_multiple_record_locations(self):
        rows,config=AuthoringConveniences().samples();rows[0]['expected']['atol']=.1;rows[1]['answer_source']={}
        for i,row in enumerate(rows):row['_line']=i+1
        from policies.ours.tool_pool.validation import StaticValidationErrors
        with self.assertRaises(StaticValidationErrors) as caught:
            fixture_preflight(rows,tool_contract(),config,set(),collect_errors=True)
        self.assertEqual({e['line'] for e in caught.exception.errors},{1,2})
        self.assertEqual({e['json_pointer'] for e in caught.exception.errors},{'/expected','/answer_source'})

    def test_public_result_false_zero_null_missing_and_raised_distinct(self):
        from policies.ours.tool_pool.summaries import result_observations
        result=result_observations([(True,False),(True,0),(True,None),(False,None),(True,[]),(True,{'success':False,'failure_code':'MISSING'}),(True,{'success':None})],['success','failure_code'])
        self.assertEqual(result['output_kinds']['bool_false'],1);self.assertEqual(result['output_kinds']['number_zero'],1)
        self.assertEqual(result['output_kinds']['null'],1);self.assertEqual(result['output_kinds']['not_recorded'],1)
        self.assertEqual(result['result_fields']['success']['kinds']['bool_false'],1)
        self.assertEqual(result['result_fields']['success']['kinds']['null'],1)
        self.assertEqual(result['result_fields']['failure_code']['kinds']['missing'],1)


class DerivedStageStatus(unittest.TestCase):
    def test_unfinished_p02_does_not_block_current_p01_receipt(self):
        from policies.ours.tool_pool.trusted_checks import stage_status,run,require_receipts
        w,cap=self.package()
        self.assertTrue(run(cap,w,{'problem_id':'p01'})['passed'])
        manifest=read_json(w/'outputs/submission/problems.json')
        manifest['problems'].append(dict(manifest['problems'][0],id='p02',use_plan=''))
        replace(w/'outputs/submission/problems.json',manifest)
        status=stage_status(cap,'p01')
        self.assertFalse(status['manifest_valid'])
        self.assertEqual(status['problems'][0]['status'],'checked_current_bytes')
        with self.assertRaises(ValueError):require_receipts(cap,w/'outputs/submission')

    def test_draft_errors_are_local_while_formal_receipts_remain_strict(self):
        from policies.ours.tool_pool.trusted_checks import stage_status,run,require_receipts
        w,cap=self.package();path=w/'outputs/submission/problems.json'
        original=read_json(path);p01=original['problems'][0]
        self.assertTrue(run(cap,w,{'problem_id':'p01'})['passed'])
        for entries,note in [([p01,dict(p01,id='p02',use_plan='')],None),
                             ([p01,dict(p01,id='p02'),dict(p01,id='p02')],None),
                             ([p01,dict(p01,id='p03')],None),([p01,{'id':'../../bad'}],None),
                             ([p01],42)]:
            with self.subTest(entries=entries,note=note):
                draft=dict(problems=entries)
                if note is not None:draft['integration_note']=note
                replace(path,draft)
                status=stage_status(cap,'p01')
                self.assertFalse(status['manifest_valid']);self.assertTrue(status['manifest_error'])
                self.assertEqual(status['problems'][0]['receipt_status'],'passed')
                self.assertIsNone(status['zero_problem_route'])
                with self.assertRaises(ValueError):require_receipts(cap,w/'outputs/submission')
        replace(path,dict(problems=[p01,dict(p01,id='p02'),dict(p01,id='p02')]))
        all_rows={r['problem_id']:r for r in stage_status(cap)['problems']}
        self.assertEqual(all_rows['p02']['status'],'declaration_invalid')
        self.assertEqual(all_rows['p02']['receipt_status'],'not_checked')
        replace(path,dict(problems=[p01,p01]))
        invalid=stage_status(cap,'p01')['problems'][0]
        self.assertEqual(invalid['status'],'declaration_invalid');self.assertEqual(invalid['receipt_status'],'invalid')
        self.assertTrue(invalid['prepared']);self.assertEqual(invalid['preparation_version'],'fixture_preparation')

    def test_draft_keeps_unprepared_frozen_stale_and_changed_statuses(self):
        from policies.ours.tool_pool.trusted_checks import stage_status,run
        w,cap=self.package();path=w/'outputs/submission/problems.json'
        data=read_json(path);data['problems'].append(dict(data['problems'][0],id='p02',use_plan=''))
        replace(path,data)
        frozen=Path(cap['root'])/'problems/p01/target_critic/prepared.json';raw=frozen.read_bytes();frozen.unlink()
        self.assertEqual(stage_status(cap,'p01')['problems'][0]['status'],'not_prepared')
        frozen.write_bytes(raw)
        self.assertEqual(stage_status(cap,'p01')['problems'][0]['status'],'prepared_no_valid_check')
        self.assertTrue(run(cap,w,{'problem_id':'p01'})['passed'])
        critic=w/'outputs/submission/problems/p01/critic.py';critic.write_text(critic.read_text()+'\n# changed bytes\n')
        self.assertEqual(stage_status(cap,'p01')['problems'][0]['status'],'changed_after_pass')
        data['problems'][0]['use_plan']='Changed the frozen use plan';replace(path,data)
        self.assertEqual(stage_status(cap,'p01')['problems'][0]['status'],'frozen_declaration_changed')

    def test_missing_malformed_and_zero_manifests_do_not_hide_frozen_problems(self):
        from policies.ours.tool_pool.trusted_checks import stage_status
        w,cap=self.package();path=w/'outputs/submission/problems.json';path.unlink()
        missing=stage_status(cap)
        self.assertEqual(missing['status'],'not_declared');self.assertIsNone(missing['manifest_valid'])
        self.assertIsNone(missing['problem_count']);self.assertEqual(missing['frozen_problem_ids'],['p01'])
        self.assertEqual(missing['problems'][0]['status'],'declaration_missing')
        for raw in (None,{},'wrong',4):
            replace(path,{'problems':raw})
            status=stage_status(cap,'p01')
            self.assertFalse(status['manifest_valid']);self.assertIsNone(status['problem_count'])
            self.assertIsNone(status['unlisted_frozen_problem_ids']);self.assertIsNone(status['zero_problem_route'])
            self.assertTrue(status['problems'][0]['prepared'])
        for note in (None,'', 'Useful integration judgment'):
            draft={'problems':[]}
            if note is not None:draft['integration_note']=note
            replace(path,draft);status=stage_status(cap)
            self.assertEqual(status['manifest_valid'],bool(note));self.assertEqual(status['problem_count'],0)
            self.assertEqual(status['unlisted_frozen_problem_ids'],['p01'])
            self.assertIsNone(status['zero_problem_route'])
            self.assertEqual(status['problems'][0]['receipt_status'],'invalid')
        (Path(cap['root'])/'problems/p01/target_critic/prepared.json').unlink()
        self.assertTrue(stage_status(cap)['zero_problem_route'])
        self.assertEqual(stage_status(cap,'p03')['problems'][0]['status'],'declaration_missing')

    def test_bad_json_indirection_query_and_host_integrity_still_raise(self):
        from policies.ours.tool_pool.trusted_checks import stage_status
        w,cap=self.package();path=w/'outputs/submission/problems.json';original=path.read_text()
        for text in ('{broken','[]'):
            path.unlink();path.write_text(text)
            with self.assertRaises(ValueError):stage_status(cap)
        path.unlink();path.symlink_to(w/'missing-file')
        with self.assertRaises(ValueError):stage_status(cap)
        path.unlink();path.write_text(original)
        for pid in ('p00','../p01',False):
            with self.assertRaises(ValueError):stage_status(cap,pid)
        with self.assertRaises(ValueError):stage_status(dict(cap,role='A4'))
        source=path.parent;source.rename(source.with_name('original_submission'));source.symlink_to('original_submission',target_is_directory=True)
        with self.assertRaises(ValueError):stage_status(cap)
        source.unlink();source.with_name('original_submission').rename(source)
        with patch('policies.ours.tool_pool.trusted_checks.binding',side_effect=RuntimeError('issued input integrity failure')):
            with self.assertRaisesRegex(RuntimeError,'integrity failure'):stage_status(cap,'p01')

    def test_draft_repair_changes_dynamic_version_without_mutating_issue(self):
        w,cap=self.package();path=w/'outputs/submission/problems.json';data=read_json(path)
        data['problems'].append(dict(data['problems'][0],id='p02',use_plan=''));replace(path,data)
        reader=Reader(w/'inputs',capability=cap);query={'sections':['stage_status'],'problem_id':'p01'}
        issued=(w/'inputs/task_packet.json').read_bytes();first=reader.query(query)
        data['problems'][1]['use_plan']='A valid second problem consumer';replace(path,data)
        current=reader.query(query)
        self.assertNotEqual(first['export_version'],current['export_version'])
        with self.assertRaisesRegex(ValueError,'different export version'):reader.query(query|{'version':first['export_version']})
        self.assertEqual((w/'inputs/task_packet.json').read_bytes(),issued)

    def test_workflow_hint_cached_check_and_top_note_preserve_problem_receipt(self):
        from robolab.benchmark.stage_tools import StageTools
        from policies.ours.tool_pool.trusted_checks import binding
        w,cap=self.package();tools=StageTools(w,cap)
        first=json.loads(tools.execute('self_test',{'problem_id':'p01'}))
        self.assertTrue(first['passed'],first)
        self.assertEqual(first['workflow_hint']['query'],{'sections':['a12_guide_critic']})
        old=binding(cap,w/'outputs/submission','p01')
        manifest=read_json(w/'outputs/submission/problems.json');manifest['integration_note']='The unchanged tool is still usable; revise the consumer.'
        replace(w/'outputs/submission/problems.json',manifest)
        self.assertEqual(binding(cap,w/'outputs/submission','p01'),old)
        cached=json.loads(tools.execute('self_test',{'problem_id':'p01'}))
        self.assertTrue(cached['cached']);self.assertEqual(cached['workflow_hint'],first['workflow_hint'])
        path=w/'outputs/submission/problems/p01/critic.py'
        source=path.read_text();path.unlink();path.write_text(source+'\nthis is not python !\n')
        failed=json.loads(tools.execute('self_test',{'problem_id':'p01'}))
        self.assertFalse(failed['passed']);self.assertFalse(failed['cached'])
        self.assertEqual(failed['workflow_hint']['query'],{'sections':['a12_guide_critic']})
        self.assertTrue(failed['details_file'])

    def package(self):
        import test_a12_critic_self_test as fixtures
        from policies.ours.tool_pool.preparation import draft,preparation_revision
        from policies.ours.tool_pool.sandbox import IsolatedCalls
        w,*_=fixtures.A12CriticSelfTest().package({'metrics':[],'references':[]})
        cap=dict(role='A12',stage='outer_01/analysis',workspace=str(w),python=PYTHON,
                 root=str(w.parent/'prepare'),parent_budget_path=str(w.parent/'budget.json'))
        problem=read_json(w/'outputs/submission/problems.json')['problems'][0]
        request=dict(draft(w/'outputs/submission/problems/p01','outer_01/problems/p01','perception'),
                     problem=problem,preparation_revision=preparation_revision(),dependencies=IsolatedCalls.semantic_identity())
        publish(Path(cap['root'])/'problems/p01/target_critic/prepared.json',dict(version='fixture_preparation',request=request))
        return w,cap

    def test_unprepared_frozen_current_receipt_changed_and_other_problem_independence(self):
        from policies.ours.tool_pool.trusted_checks import stage_status,run,receipt_for
        w,cap=self.package();reader=Reader(w/'inputs',capability=cap)
        self.assertEqual(value(reader,{'sections':['stage_status']})['sections']['stage_status']['value']['problems'][0]['status'],'prepared_no_valid_check')
        result=run(cap,w,{'problem_id':'p01'});self.assertTrue(result['passed'],result)
        status=stage_status(cap);self.assertEqual(status['problems'][0]['status'],'checked_current_bytes')
        before=read_json(w/'inputs/task_packet.json')
        manifest=read_json(w/'outputs/submission/problems.json');manifest['problems'].append(dict(manifest['problems'][0],id='p02'))
        replace(w/'outputs/submission/problems.json',manifest)
        self.assertEqual(stage_status(cap,'p01')['problems'][0]['status'],'checked_current_bytes')
        self.assertEqual(stage_status(cap,'p02')['problems'][0]['status'],'not_prepared')
        receipt_for(cap,w/'outputs/submission','p01')
        file=w/'outputs/submission/problems/p01/critic.py';file.write_text(file.read_text()+'\n# actual byte change\n')
        self.assertEqual(stage_status(cap,'p01')['problems'][0]['status'],'changed_after_pass')
        self.assertEqual(read_json(w/'inputs/task_packet.json'),before)
        body=json.dumps(stage_status(cap));self.assertNotIn(str(w),body)

    def test_fake_pass_and_failed_or_incomplete_receipts_never_pass(self):
        from policies.ours.tool_pool.trusted_checks import stage_status,binding
        w,cap=self.package();expected=binding(cap,w/'outputs/submission','p01');key=identity(expected)
        fake=dict(binding=dict(expected,sources={}),passed=True,state='complete',returncode=0)
        publish(w.parent/'host_checks/receipts'/(key+'.json'),fake)
        self.assertNotEqual(stage_status(cap)['problems'][0]['receipt_status'],'passed')
        for state,expected_status in [('complete','check_failed'),('incomplete','check_incomplete')]:
            root=w.parent/'host_checks/runs'/state
            publish(root/'receipt.json',dict(binding=expected,passed=False,state=state,returncode=1,public={}))
            self.assertEqual(stage_status(cap)['problems'][0]['status'],expected_status)

    def test_not_declared_and_frozen_target_mutation(self):
        from policies.ours.tool_pool.trusted_checks import stage_status
        w,cap=self.package();target=w/'outputs/submission/problems/p01/target.json';data=read_json(target)
        data['objective']='Changed after freezing';replace(target,data)
        self.assertEqual(stage_status(cap)['problems'][0]['status'],'frozen_declaration_changed')
        (w/'outputs/submission/problems.json').unlink()
        self.assertEqual(stage_status(cap)['status'],'not_declared')

    def test_status_export_version_changes_without_mutating_issued_packet(self):
        w,cap=self.package();reader=Reader(w/'inputs',capability=cap);query={'sections':['stage_status']}
        before=(w/'inputs/task_packet.json').read_bytes();first=reader.query(query)
        file=w/'outputs/submission/problems/p01/target.json';data=read_json(file)
        data['objective']='Changed declaration';replace(file,data)
        self.assertNotEqual(reader.query(query)['export_version'],first['export_version'])
        with self.assertRaisesRegex(ValueError,'different export version'):reader.query(query|{'version':first['export_version']})
        self.assertEqual((w/'inputs/task_packet.json').read_bytes(),before)

    def test_shared_case_metadata_and_helper_loading_independent(self):
        import test_a12_critic_self_test as fixtures
        w,*_=fixtures.A12CriticSelfTest().package({'metrics':[],'references':[]})
        a=authoring.prepared_case('p01','case_01',inputs_root=w/'inputs');b=authoring.prepared_case('p01','case_01',inputs_root=w/'inputs')
        a['inputs']['points'][0,0]=99;self.assertEqual(b['inputs']['points'][0,0],1)
        reader=Reader(w/'inputs',capability={'role':'A12'})
        result=value(reader,dict(cases=['case_01','case_01'],problem_id='p01',case_fields=['inputs'],view='full'))
        self.assertEqual(len(result['shared_case_metadata']),1);self.assertEqual(len(result['cases']),2)
        for c in result['cases']:
            self.assertNotIn('preparation_contract',c['diagnostics'])
            self.assertIn(c['diagnostics']['shared_metadata_ref'],result['shared_case_metadata'])


if __name__=='__main__':unittest.main()

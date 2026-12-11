"""Real prepare -> native checker, shared examples and public dependency boundaries."""
import hashlib
import json
from pathlib import Path
import sys
import unittest
from copy import deepcopy
from unittest.mock import patch
from score_ready_helpers import runtime
from policies.ours.tool_pool.authoring import example_files
from policies.ours.tool_pool.storage import publish, identity
from policies.ours.tool_pool.context_index import write_contexts, ContextIndex, VERSION
from policies.ours.tool_pool.preparation import prepare, verify_prepared_request
from policies.ours.tool_pool.trusted_checks import run, receipt_for
from policies.ours.tool_pool.delivery import problem_manifest_reference, A2_PREPARED_FILES
from policies.ours.tool_pool.validation import self_test_samples, SelfTestError

class IntegratedCorrectness(unittest.TestCase):
    def test_example_real_prepare_native_check_and_version_guards(self):
        with runtime() as (base, published):
            root=base/'stage/workspace'; inputs=root/'inputs';inputs.mkdir(parents=True)
            for file in published.iterdir():
                if file.is_file(): (inputs/file.name).write_bytes(file.read_bytes())
            sub=root/'outputs/submission';sub.mkdir(parents=True)
            example=example_files()
            self.assertEqual(set(example),set(A2_PREPARED_FILES))
            for name,value in example.items():
                (sub/name).write_text(value if isinstance(value,str) else json.dumps(value))
            problem=problem_manifest_reference()['example']['problems'][0]
            problem['id']='p01';problem['Q']='perception'
            publish(inputs/'problem.json',problem)
            publish(inputs/'stage_context.json',dict(reference_profiles_file='profiles.json',formal_tools_file='tools.json'))
            publish(inputs/'profiles.json',{})
            publish(inputs/'tools.json',{'read_value@1':dict(name='read_value',locked=True)})
            rows=[]
            for i,obs in enumerate(({'x':1,'y':2},{})):
                folder=root/('source'+str(i));capture='capture_'+str(i)
                entry=write_contexts(folder,[dict(capture_id=capture,operation='read_value',args=[],kwargs={},observation=obs)])['entries'][0]
                trace=folder/'trace.json';publish(trace,dict(files={}))
                rows.append(dict(entry,data_file=str(folder/'contexts.jsonl'),trace_ref=str(trace),trace_sha256=hashlib.sha256(trace.read_bytes()).hexdigest(),entry_id=identity(['exec',capture]),seed=i,outcome='success',program='scalar',execution_id='exec'))
            path=root/'index.json';publish(path,dict(version=VERSION,entries=rows));index=ContextIndex(path)
            cfg=dict(parent_budget_path=None,role='A2',workspace=str(root),root=str(root/'preparation'),stage='outer_01/problems/p01/target_critic',direction_stage='outer_01/problems/p01',q='perception',problem=problem,problem_identity=identity(problem),source_index=str(path),source_identity=index.digest,sampling_seed=0,object_store=str(root/'objects'),python=sys.executable,execution_seconds=10,operation_aliases={},public_operations=['read_value'],publication_prefix='prepared/p01',bundle_path='prepared/p01/bundle.json')
            publish(root.parent/'capability.json',dict(files={'inputs/'+str(p.relative_to(inputs)):p.stat().st_size for p in inputs.rglob('*') if p.is_file()}))
            prepared=prepare(cfg,root,None)
            self.assertEqual(prepared['case_count'],1)
            self.assertEqual(prepared['exclusion_counts'],{'input_unavailable':1})
            # Synthetic context deliberately cannot run this preparer.
            examples=deepcopy(example['self_test_cases.json'])
            for sample in examples: sample['case']['context']={}
            examples.append(dict(case_ref='case_01',output={'first':1,'second':2},expected={'score_min':1}))
            (sub/'self_test_cases.json').write_text(json.dumps(examples))
            checked=run(cfg,root,{})
            self.assertTrue(checked['passed'],checked)
            receipt=receipt_for(cfg,sub)
            self.assertEqual(len(receipt['binding']['sources']),5)
            requests=list((root.parent/'host_checks/runs').rglob('request.json'))
            modes=[json.loads(p.read_text()).get('mode') for p in requests]
            self.assertNotIn('prepare',modes)
            original=(sub/'critic.py').read_text()
            # Keep both declared measurements but omit the second necessary result
            # from aggregation. A final-score expectation must catch this semantic
            # defect through the real isolated Host checker, not a missing-field check.
            broken=original.replace('for e in errors.values()', "for e in (errors['first_error'],)")
            self.assertNotEqual(broken,original)
            (sub/'critic.py').write_text(broken)
            failed=run(cfg,root,{})
            self.assertFalse(failed['passed'],failed)
            self.assertEqual(failed['failures'][0]['reason_code'],'self_test_expectation_invalid')
            self.assertEqual(failed['failures'][0]['json_pointer'],'/expected/score_max')
            self.assertEqual(failed['failures'][0]['expected'],0)
            self.assertEqual(failed['failures'][0]['actual'],1)
            with self.assertRaisesRegex(ValueError,'stale'):receipt_for(cfg,sub)
            (sub/'critic.py').write_text(original+'\n')
            self.assertEqual(verify_prepared_request(cfg,sub)[1]['version'],prepared['preparation_version'])
            with self.assertRaisesRegex(ValueError,'stale'):receipt_for(cfg,sub)
            (sub/'critic.py').write_text(original)
            for name in ('target.json','prepare_inputs.py'):
                before=(sub/name).read_text()
                if name.endswith('.json'):
                    target=json.loads(before);target['objective']+=' Clarified.';changed=json.dumps(target)
                else:changed=before+'\n'
                (sub/name).write_text(changed)
                with self.assertRaisesRegex(ValueError,'prepare_cases'):verify_prepared_request(cfg,sub)
                (sub/name).write_text(before)
            from policies.ours.tool_pool.case_data import load_prepared_case
            bundle=json.loads((inputs/'prepared/p01/bundle.json').read_text())
            case=json.loads((inputs/bundle['preview'][0]['file']).read_text())
            payload=inputs/case['inputs_ref']['file'];payload.unlink();payload.write_text('{}')
            with self.assertRaises(Exception):load_prepared_case('p01','case_01',sub/'critic.json',inputs_root=inputs)

    def test_effect_business_structure_and_exact_pointer(self):
        sample=dict(case=dict(inputs={},context={}),output={},effects={'move':dict(reached=True,operations=[dict(name='move',inputs={},output=False,status='returned')])})
        self_test_samples([sample],set(),{'move'})
        sample['effects']['move']['operations'][0]['observation']={}
        with self.assertRaises(SelfTestError) as ctx:self_test_samples([sample],set(),{'move'})
        self.assertEqual(ctx.exception.location['json_pointer'],'/0/effects/move/operations/0/observation')

    def test_offline_modes_and_executor_boundaries(self):
        from policies.ours.tool_pool.dependency_core import offline_capability, offline_bindings
        from policies.ours.tool_pool.ours_public_api import FROZEN_READS
        from policies.ours.tool_pool.sandbox import IsolatedCalls
        self.assertEqual(offline_capability({})['mode'],'local_code')
        self.assertEqual(offline_capability(dict(locked=True,name='get_object_pose'))['mode'],'matching_capture_replay')
        self.assertEqual(offline_capability(dict(locked=True,name='move'))['mode'],'online_only')
        with runtime() as (root,_):
            calls=IsolatedCalls(root/'calls',python=sys.executable)
            context=dict(operation='get_object_pose',args=['object'],kwargs={},observation={'x':1})
            bindings=offline_bindings(['read'],context,{'read':'get_object_pose'},lambda _:[],FROZEN_READS)
            for argument,expected in [('object','ok'),('different','input_unavailable')]:
                result=calls.execute('tool',"def run(inputs): return public.get_object_pose(inputs['name'])",dict(inputs={'name':argument},**bindings))
                self.assertEqual(result['status'],expected,result)
            online=offline_bindings(['move'],context,{'move':'move'},lambda _:[],FROZEN_READS)
            self.assertEqual(calls.execute('tool','def run(inputs): return public.move()',dict(inputs={},**online))['status'],'input_unavailable')
            with self.assertRaises(ValueError):calls.execute('tool','def run(inputs): return inputs',dict(inputs={},references={'private':{}}))

    def test_reader_exact_alias_and_projection_diagnostics(self):
        from policies.ours.tool_pool.packet_reader import Reader,ProjectionError
        from policies.ours.tool_pool.views import task_packet
        from robolab.benchmark.stage_tools import StageTools
        with runtime() as (root,inputs):
            docs={'formal_tools':{'hash':dict(name='read_value',locked=True,signature='read_value()',contract={'description':'Read scalar'})}}
            packet=task_packet('test','A1',{'formal_tools_file':'tools.json'},docs,{})
            publish(inputs/'task_packet.json',packet)
            reader=Reader(inputs,capability={'role':'A1'})
            self.assertEqual(reader.read_tools(['read_value']),{'read_value':packet['tool_definitions']['read_value']})
            tools=StageTools(root,dict(role='A1',workspace=str(root)))
            for query,pointer in [(dict(tools=['hash']),'/tools'),(dict(sections=['objective'],fields=['/bad']),'/fields'),(dict(sections=['objective'],record_fields=['/x']),'/record_fields'),(dict(records=['x'],material_fields=['observation']),'/material_fields')]:
                with self.subTest(query=query),self.assertRaises(ProjectionError) as exc:reader.query(query)
                result=json.loads(tools.error_response('packet_read',exc.exception))
                self.assertEqual(result['error']['json_pointer'],pointer)

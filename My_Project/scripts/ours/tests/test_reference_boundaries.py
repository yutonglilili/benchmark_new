from test_tool_pool import diagnostic_runtime
from test_tool_pool import tool_contract, critic_contract
"""Domain regression tests using CPU fixtures; no model or GPU execution."""

from pathlib import Path
from policies.ours.privileged.types import Reading, Stamp
from policies.ours.runtime import encode as public_encode
from policies.ours.tool_pool.agent import Stages
from policies.ours.tool_pool.delivery import normalize_critic
from policies.ours.tool_pool.interpretation import interpretation_revision, check_waves, DEPENDENCIES
from policies.ours.tool_pool.reference_bindings import resolve, reference_catalog
from policies.ours.tool_pool.storage import encode, identity, publish, read_json
from policies.ours.tool_pool.storage import identity, encode, read_json
from policies.ours.tool_pool.storage import publish,read_json,identity,encode
from policies.ours.tool_pool.views import value_schema
from robolab.benchmark.workspace_tools import execute_workspace_tool
from test_a12_critic_self_test import fixture, CRITIC, write_samples
from test_tool_pool import work, PYTHON
from test_tool_pool import work, PYTHON, sealed_bundle, trace_row
from test_tool_pool import work,PYTHON,sealed_bundle
from unittest.mock import patch
import hashlib
import json
import numpy as np
import shutil
import subprocess
import test_a12_critic_self_test as critic_tests
import unittest


class StructuralAndSummary(unittest.TestCase):
    def test_references_duplicate_ids_and_default_contract(self):
        from policies.ours.tool_pool.delivery import normalize_critic
        from policies.ours.tool_pool.reference_bindings import reference_catalog
        catalog=reference_catalog()
        ref=dict(name="origin",profile="entity_origin",entity_binding="context.target_entity")
        for config in (dict(references=[ref,ref]),dict(effects=[dict(name="same"),dict(name="same")]),dict(effects=[dict(references=["missing"])])):
            with self.assertRaises(ValueError):normalize_critic(critic_contract(config),catalog,"perception")
        self.assertEqual(len(normalize_critic(critic_contract({}),catalog,"perception")["effect_checkers"]),1)

    def test_operations_null_and_execution_views_and_conflicts(self):
        from policies.ours.tool_pool.preparation import draft
        from policies.ours.tool_pool.context_index import merge_contexts
        root=work();sub=root/"submission";sub.mkdir();(sub/"prepare_inputs.py").write_text('def prepare_inputs(c): return {}')
        values=[]
        for extra in ({},{"context_operations":None},{"context_operations":[]}):
            (sub/"target.json").write_text(json.dumps(tool_contract(dict(objective="same",output_schema={"normal":{},"rejection":None},**extra))))
            with self.assertRaisesRegex(ValueError,"context_operations"):draft(sub,"stage","perception")
        (sub/"target.json").write_text('{"objective":"same","context_operations":"observe"}')
        with self.assertRaises(ValueError):draft(sub,"stage","perception")
        monitor=root/"monitor.json";publish(monitor,dict(contexts=[dict(capture_id="c",operation="observe",observation={})]))
        trace=root/"trace.json";publish(trace,dict(monitor_ref=str(monitor)))
        row=trace_row(trace,monitor,program="a");original=row["execution_record"]
        index=merge_contexts([dict(rows=[row,dict(row,program_id="b")])],root/"merged")
        self.assertEqual(len(index),1)
        other=root/"other_trace.json";publish(other,dict(monitor_ref=str(monitor),conflict=True))
        with self.assertRaisesRegex(RuntimeError,"conflicting"):
            merge_contexts([dict(rows=[row,dict(row,trace_ref=str(other),execution_record=dict(original,trace_ref=str(other)))])],root/"conflict")
        with self.assertRaisesRegex(RuntimeError,"conflicting"):
            merge_contexts([dict(rows=[row,dict(row,seed=2)])],root/"conflicting_seed")

    def test_same_names_preserve_epoch_contract_and_joint_counts(self):
        from policies.ours.tool_pool.summaries import tool_usage
        calls=[dict(invocation_id="one",version="a",status="returned"),dict(invocation_id="two",version="b",status="returned")]
        effects=[dict(goal_kind="output_quality",reason_code="criterion_observed",effect_id=str(i),goal_id="goal_1",checker_id="goal_1",epoch_id=str(i),contract_hash=str(i),Q="motion",status="pass",subjects=[c["invocation_id"]]) for i,c in enumerate(calls)]
        joint=dict(effects[0],effect_id="joint",subjects=["one","two"])
        trial=dict(execution_id="e",program_id="p",seed=1,task_outcome="failure",calls=calls,effects=[*effects,joint,joint])
        [usage]=tool_usage([dict(rows=[trial])],{"p":dict(registry=dict(tools={"a":{},"b":{}}))})
        self.assertEqual(len(usage["output_quality"]),3)
        self.assertEqual(sum(v["count"] for v in usage["output_quality"].values()),3)
        self.assertEqual({v["epoch_id"] for v in usage["output_quality"].values()},{"0","1"})


class EffectContractAuthoringFlow(unittest.TestCase):
    def test_static_native_self_test_and_accept_critic_share_rejections(self):
        from policies.ours.tool_pool.validation import a12_static_diagnostics
        from policies.ours.tool_pool.search import ProblemSearch
        from test_problem_evolution import service_fixture,problem
        catalog={'move@1':dict(locked=True,name='move'),'generated':dict(locked=False,name='typo')}
        w,*_=critic_tests.A12CriticSelfTest().package({'metrics':[]},formal_tools=catalog)
        folder=w/'outputs/submission/problems/p01'
        svc,_,_=service_fixture();svc.manifest['public_api']=[dict(tool_id='move@1',name='move')]
        search=ProblemSearch(svc,1,problem(),{}, {},[],{})
        for effect in (dict(name='wrong',kind='execution_effect'),
                       dict(name='wrong',kind='execution_effect',checkpoint='subject_output_available'),
                       dict(name='wrong',kind='output_quality',checkpoint='after_move'),
                       dict(name='wrong',kind='execution_effect',checkpoint='consumer_complete'),
                       dict(name='wrong',kind='execution_effect',checkpoint='after_typo')):
            config=dict(metrics=[],effects=[{},effect]);(folder/'critic.json').write_text(json.dumps(config))
            errors=a12_static_diagnostics(folder,reference_catalog(),'perception',{'case_01'},public_operations={'move'})
            error=next(e for e in errors if e['file']=='critic.json')
            self.assertIn('effects[1]',error['message']);self.assertIn('wrong',error['message'])
            self.assertEqual(error['json_pointer'],'')
            with self.assertRaises(ValueError) as formal:search.accept_critic(folder)
            self.assertEqual(str(formal.exception),error['message'])
            result,summary=critic_tests.A12CriticSelfTest().run_cli(w,['--cases','all'])
            self.assertNotEqual(result.returncode,0);self.assertIn(error['message'],json.dumps(summary))

    def test_known_public_name_passes_self_test_and_fixed_catalog_faults_stay_fixed_errors(self):
        from policies.ours.tool_pool import authoring
        config=dict(metrics=[],effects=[dict(name='motion',kind='execution_effect',checkpoint='after_move')])
        catalog={'version-not-the-name':dict(locked=True,name='move')}
        helper=critic_tests.A12CriticSelfTest();w,*_=helper.package(config,formal_tools=catalog)
        checker=normalize_critic(config,{},'perception',public_operations={'move'})['effect_checkers'][0]
        event=authoring.event_fixture(checker=checker,public_context={},subjects=[dict(inputs={},output={},subject_role='output')],
            reached=True,references={},expected={'status':'pass'},
            answer_source=dict(kind='analytic_literal',explanation='Explicit deterministic format fixture, no physical claim'))
        samples=w/'outputs/submission/problems/p01/critic_fixtures.jsonl'
        samples.write_text(samples.read_text()+json.dumps(event)+'\n')
        result,summary=helper.run_cli(w,['--cases','all'])
        self.assertEqual(result.returncode,0,(result.stderr,summary));self.assertTrue(summary['passed'])
        context=read_json(w/'inputs/stage_context.json');file=w/'inputs'/context['formal_tools_file']
        for bad in ([],{'move':None},{'move':{'locked':True}},{'move':{'locked':True,'name':'move.bad'}}):
            file.unlink();file.write_text(json.dumps(bad))
            result,summary=helper.run_cli(w,['--cases','all'])
            self.assertNotEqual(result.returncode,0);self.assertIn('DependencyError',summary['error_types'])


class FixedA12Materials(unittest.TestCase):
    def workspace(self):
        from test_a12_critic_self_test import A12CriticSelfTest
        workspace,*_=A12CriticSelfTest().package()
        return workspace
    def run_cli(self,workspace,name,extra=()):
        diagnostic_runtime(workspace)
        result=subprocess.run([PYTHON,'-B','inputs/self_test.py','A12','outputs/submission','--problem-id','p01',
            '--out','outputs/self_test/'+name,*extra],cwd=workspace,capture_output=True,text=True,timeout=30)
        (workspace/'outputs'/f'{name}.stdout').write_text(result.stdout);(workspace/'outputs'/f'{name}.stderr').write_text(result.stderr)
        self.assertTrue(result.stdout,result.stderr)
        return result,json.loads(result.stdout.splitlines()[-1])
    def test_fixed_packet_profiles_prepared_and_snapshot_identity_abort_first_binding(self):
        for damage in ('stage_context','reference_profiles','facts_identity','prepared'):
            with self.subTest(damage=damage):
                workspace=self.workspace();inputs=workspace/'inputs';packet=read_json(inputs/'stage_context.json')
                if damage=='stage_context':file=inputs/'stage_context.json';content='{bad json'
                elif damage=='reference_profiles':file=inputs/packet['reference_profiles_file'];content='{bad json'
                elif damage=='prepared':file=inputs/'prepared/p01/bundle.json';content='{bad json'
                else:
                    file=inputs/'snapshots/exec/capture_1/facts.json';value=read_json(file);del value['execution_id'];content=json.dumps(value)
                file.unlink();file.write_text(content)
                result,summary=self.run_cli(workspace,'fixed')
                self.assertEqual(result.returncode,1);self.assertEqual(summary['state'],'incomplete')
                self.assertEqual(summary['error_types'],dict(DependencyError=1));self.assertEqual(summary['counts']['error'],1)
                if damage!='prepared':
                    self.assertFalse(summary["passed"])
    def test_draft_bad_case_and_fixture_keep_user_error_classification(self):
        for damage in ('draft','case_ref','fixture'):
            workspace=self.workspace()
            if damage=='draft':(workspace/'outputs/submission/problems/p01/critic.json').write_text('{"references":[{"profile":"unknown_profile","name":"origin","entity_binding":"context.target_entity"}]}')
            elif damage=='case_ref':write_samples(workspace,[dict(case_ref='unknown_case',output={'score':2})])
            else:(workspace/'outputs/submission/problems/p01/critic_fixtures.jsonl').write_text('{invalid fixture\n')
            result,summary=self.run_cli(workspace,'user')
            self.assertEqual(result.returncode,1);self.assertNotIn('DependencyError',summary['error_types'])
            self.assertEqual(summary['state'],'incomplete')


class CriticEvidenceBoundaries(unittest.TestCase):
    package = critic_tests.A12CriticSelfTest.package
    run_cli = critic_tests.A12CriticSelfTest.run_cli

    def test_pose_formats_match_all_three_references(self):
        for order in ("xyzw","wxyz"):
            def captured(root):
                source,sample=fixture(root)
                data=dict(position=np.array([1.,2.,3.]), reference_point="origin",prim_path="/World/envs/env_0/scene/item",
                          **{"quaternion_"+order:np.array([0.,0.,0.6,0.8] if order=="xyzw" else [0.8,0.,0.,0.6])})
                base=Path(source["private_fact_index"]).parent
                saved=Reading(data,Stamp(0,0,0,0.),"fixture").save(base/"pose")
                manifest=Path(saved["output"]["artifact"]["manifest_path"])
                q=sample["queries"][0];q["manifest"]=str(manifest.relative_to(base))
                q["files_sha256"]={n:hashlib.sha256((manifest.parent/n).read_bytes()).hexdigest() for n in ("reading.json","arrays.npz")}
                source["files"].update({str(manifest.parent/n):h for n,h in q["files_sha256"].items()})
                index=Path(source["private_fact_index"]);index.write_bytes(encode(dict(calls={identity("capture_1"):dict(after=sample)})))
                source["files"][str(index)]=hashlib.sha256(index.read_bytes()).hexdigest()
                return source,sample
            cfg=dict(references=[dict(profile=p,name=p,entity_id="item") for p in
                ("entity_origin","entity_orientation","rotation_since_reset")])
            with patch("test_a12_critic_self_test.fixture",side_effect=captured):
                w,src,_,ctx=self.package(config=cfg)
            normalized=normalize_critic(critic_contract(cfg),reference_catalog(),"perception")
            refs={s["id"]:resolve(s,ctx,src,"capture_1","after") for s in normalized["references"]}
            self.assertTrue(all(v["available"] for v in refs.values()))
            (w/"outputs/expected.json").write_bytes(encode(refs))
            script='import sys,json;sys.path.insert(0,"inputs");from case_data import load_prepared_case;c,a,d=load_prepared_case("p01","case_01");assert d["references"]==json.load(open("outputs/expected.json"))'
            r=json.loads(execute_workspace_tool(w,"bash",json.dumps(dict(command=PYTHON+" -B -c "+__import__("shlex").quote(script)))))
            self.assertEqual(r.get("returncode"),0,r)

    def test_payload_checksum_failure_remains_error_in_both_paths(self):
        w,source,sample,context=self.package()
        spec=normalize_critic(critic_contract(dict(references=[dict(profile="entity_origin",entity_id="item")])),reference_catalog(),"perception")["references"][0]
        manifest=Path(source["private_fact_index"]).parent/sample["queries"][0]["manifest"]
        payload=manifest.parent/"arrays.npz"
        payload.unlink();payload.write_bytes(b"corrupt synthetic fixture")
        with self.assertRaisesRegex(RuntimeError,"payload changed"):
            resolve(spec,context,source,"capture_1","after")
        facts=read_json(w/"inputs/snapshots/exec/capture_1/facts.json")
        local=w/facts["root"]/Path(sample["queries"][0]["manifest"]).parent/"arrays.npz"
        local.unlink();local.write_bytes(b"corrupt synthetic fixture")
        result,summary=self.run_cli(w,["--cases","all","--out","outputs/self_test/checksum"])
        self.assertEqual(result.returncode,1,result.stderr)
        self.assertIn("DependencyError",summary["error_types"])
        self.assertEqual(summary["state"],"incomplete")

    def test_subject_types_do_not_skip_evaluate(self):
        for subject in ("item","",None,{},[]):
            for supplied in (False,True):
                with self.subTest(subject=subject,supplied=supplied):
                    w,*_=self.package(context=dict(target_entity=subject))
                    p=w/"inputs/stage_context.json";v=read_json(p);v["scene_entity_binding"]=["fixture","fixture"]
                    if supplied:v["scene_entity_validation"]={}
                    p.unlink();p.write_bytes(encode(v))
                    write_samples(w,[dict(case_ref="case_01",output=dict(score=0))])
                    r,s=self.run_cli(w,["--out","outputs/self_test/types"])
                    self.assertEqual(r.returncode,0,r.stderr)
                    self.assertEqual(s["ready_false"],4)

    def test_fd_and_child_output_are_captured_on_exception(self):
        extra='''    import os, subprocess, sys
    print("PYTHON-MARKER")
    os.write(1,b"FD-OUT-MARKER")
    os.write(2,b"FD-ERR-MARKER")
    subprocess.run([sys.executable,"-c","import sys;print('CHILD-MARKER');print('CHILD-ERR',file=sys.stderr)"])
'''
        w,*_=self.package(code=CRITIC.replace('    if output.get("raise"):',extra+'    if output.get("raise"):'))
        write_samples(w,[dict(case_ref="case_01",output={"raise":True})])
        r,s=self.run_cli(w,["--out","outputs/self_test/fds"])
        self.assertEqual(r.returncode,1)
        text="".join(p.read_text() for p in (w/"outputs/self_test/fds").rglob("*.log"))
        for marker in ("PYTHON-MARKER","FD-OUT-MARKER","FD-ERR-MARKER","CHILD-MARKER","CHILD-ERR"):
            self.assertIn(marker,text);self.assertNotIn(marker,r.stdout)
        self.assertIn("ValueError",s["error_types"])

    def test_encoded_list_types_match_without_decoding_arrays(self):
        for v in ([np.ones((2,3))],[(1,2)],[b"abc"],[{"a":1}],{"nested":[[np.ones((2,3)),(1,2),b"x"]]}):
            self.assertEqual(value_schema(v),value_schema(public_encode(v)))

    def test_48_case_directory_readable_and_schema_external(self):
        root=work();stage=Stages(root/"ours/tasks/t",{},30,None)
        packet=dict(primary_Q="motion",formal_tools={},cases=[dict(case_ref=f"case_{i:02}",case_id=str(i),seed=(i-1)//4+1,
            file=f"preview/case_{i:02}.json",input_schema=f"s{i}") for i in range(1,49)],
            input_schemas={f"s{i}":dict(type="dict",fields={f"f{k}":dict(type="ndarray",shape=[i,k],dtype="float32") for k in range(80)}) for i in range(1,49)})
        def backend(job,*,workspace,**kwargs):
            context=read_json(workspace/"inputs/stage_context.json")
            issued=read_json(workspace/"inputs/task_packet.json")
            self.assertEqual(len(issued["facts"]["cases"]["value"]["registered"]),48)
            self.assertEqual(len(read_json(workspace/"inputs"/context["input_schemas_file"])),48)
            for name in ("task_packet.json", "stage_context.json", context["input_schemas_file"]):
                result=json.loads(execute_workspace_tool(workspace,"read_file",json.dumps(dict(path="inputs/"+name,start_line=1,end_line=10))))
                self.assertIs(result.get("ok"),True,result)
            return dict(process_stop_cause="returned",process_tree_stopped=True)
        with patch.object(stage.backend,"run",side_effect=backend):
            stage.run("outer_01/problems/p01/inner_01","A3",packet)

    def test_interpretation_revision_scope_and_incompatible_resume(self):
        root=work()
        source=Path(__file__).resolve().parents[3]
        for name in DEPENDENCIES:
            dst=root/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source/name,dst)
        first=interpretation_revision(root)
        (root/"prompt.md").write_text("not interpretation")
        self.assertEqual(first,interpretation_revision(root))
        for name in ('monitor.py','effects.py','ours_critic_api.py','delivery.py','runtime_public.py'):
            path=root/'policies/ours/tool_pool'/name;original=path.read_bytes()
            path.write_bytes(original+b'\n# changed semantics\n')
            self.assertNotEqual(first,interpretation_revision(root),name)
            path.write_bytes(original)
        p=root/"policies/ours/tool_pool/reference_core.py";p.write_text(p.read_text()+"\n# changed interpretation\n")
        self.assertNotEqual(first,interpretation_revision(root))
        wave=root/"wave_00.json";wave.write_text('{"rows":[]}')
        before=wave.read_bytes()
        with self.assertRaisesRegex(RuntimeError,"incompatible"):
            check_waves(root)
        self.assertEqual(wave.read_bytes(),before)
        wave.write_text(json.dumps(dict(interpretation_revision="incompatible", rows=[])))
        before=wave.read_bytes()
        with self.assertRaisesRegex(RuntimeError,"incompatible"):
            check_waves(root)
        self.assertEqual(wave.read_bytes(),before)
        wave.write_text(json.dumps(dict(interpretation_revision=interpretation_revision(), rows=[])))
        self.assertEqual(check_waves(root),interpretation_revision())
        with self.assertRaisesRegex(RuntimeError,"inherited"):
            check_waves(root,[dict(interpretation_revision="old")])

    def test_monitor_changes_physical_identity_without_changing_scorer(self):
        from policies.ours.tool_pool.manifest import physical_checksums
        from policies.ours.tool_pool.execution import EXECUTION_FIELDS,execution_key
        root=work();name='policies/ours/tool_pool/monitor.py';path=root/name
        path.parent.mkdir(parents=True);path.write_text('old Monitor')
        def sources():return {'source_sha256':{name:hashlib.sha256(path.read_bytes()).hexdigest()}}
        with patch('robolab.benchmark.unified.ROOT',root):
            before,old_scorer=physical_checksums(sources())
            path.write_text('Monitor with actual Host completion sequence')
            after,new_scorer=physical_checksums(sources())
        self.assertEqual(old_scorer,new_scorer)
        self.assertIn(name,after);self.assertNotEqual(identity(before),identity(after))
        original=dict.fromkeys(EXECUTION_FIELDS,'same')|{'public_runtime_hash':identity(before)}
        changed=dict(original,public_runtime_hash=identity(after))
        self.assertNotEqual(execution_key(original),execution_key(changed))

    def test_classification_cache_versions_coexist_without_physical_dispatch(self):
        from types import SimpleNamespace
        from policies.ours.tool_pool.services import TaskServices
        root=work();shared=root/"library";cache=shared/"classifications";cache.mkdir(parents=True)
        native=dict(execution_id="execution",source_program_hash="p",trace_checksum="trace",
                    seed_id=1,trace_ref="not-read",terminal_label="S",progress=1.,task_id="task",phase="development",
                    execution_key="key",original_execution_manifest={},tool_call_index=[])
        program=dict(program_id="p",registry={"sites":[]})
        matrix=dict(records=[native],fresh_known_ids=["execution"])
        service=SimpleNamespace(root=root/"task",shared=shared,task={"task_id":"task"})
        old=cache/(identity(["execution",program["registry"],"trace"])+".json")
        old.write_text('{"calls":[],"effects":[]}')
        original=old.read_bytes()
        with patch("policies.ours.tool_pool.services.verify_trace",return_value=True), \
             patch("policies.ours.tool_pool.effects.classify",return_value=([],[])) as classify:
            with patch("policies.ours.tool_pool.interpretation.interpretation_revision",return_value="A"):
                first=TaskServices.wave(service,matrix,[program],None,0,bootstrap=True)
                TaskServices.wave(service,matrix,[program],None,0,bootstrap=True)
                self.assertEqual(classify.call_count,1)
                key=identity(["execution",program["registry"],"trace","A"])
                receipt=cache/(key+".json")
                saved=receipt.read_bytes()
                receipt.unlink()  # Replace only this new synthetic immutable receipt.
                receipt.write_text('{"calls":[],"effects":[]}')
                with self.assertRaisesRegex(RuntimeError,"revision mismatch"):
                    TaskServices.wave(service,matrix,[program],None,0,bootstrap=True)
                receipt.write_bytes(saved)
            with patch("policies.ours.tool_pool.interpretation.interpretation_revision",return_value="B"):
                second=TaskServices.wave(service,matrix,[program],None,0,bootstrap=True)
                self.assertEqual(classify.call_count,2)
        self.assertEqual(first["interpretation_revision"],"A")
        self.assertEqual(second["interpretation_revision"],"B")
        self.assertEqual(len(list(cache.glob("*.json"))),3)
        self.assertEqual(old.read_bytes(),original)
        from policies.ours.tool_pool.manifest import physical_checksums
        self.assertEqual(physical_checksums({"source_sha256":{"policies/ours/tool_pool/reference_core.py":"unused"}}),({},{}))

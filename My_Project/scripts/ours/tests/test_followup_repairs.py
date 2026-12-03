"""Follow-up regressions: real workspace readers and synthetic sealed data only."""
import json
import hashlib
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch
import numpy as np

import test_a12_critic_self_test as critic_tests
from test_a12_critic_self_test import fixture, CRITIC
from test_tool_pool import work, PYTHON
from policies.ours.privileged.types import Reading, Stamp
from policies.ours.tool_pool.storage import identity, encode, read_json
from policies.ours.tool_pool.reference_bindings import resolve, reference_catalog
from policies.ours.tool_pool.delivery import normalize_critic
from policies.ours.tool_pool.interpretation import interpretation_revision, check_waves, DEPENDENCIES
from policies.ours.tool_pool.agent import Stages
from policies.ours.tool_pool.views import value_schema
from policies.ours.runtime import encode as public_encode
from robolab.benchmark.workspace_tools import execute_workspace_tool


class Followup(unittest.TestCase):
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
            normalized=normalize_critic(cfg,reference_catalog(),"perception")
            refs={s["id"]:resolve(s,ctx,src,"capture_1","after") for s in normalized["references"]}
            self.assertTrue(all(v["available"] for v in refs.values()))
            (w/"outputs/expected.json").write_bytes(encode(refs))
            script='import sys,json;sys.path.insert(0,"inputs");from self_test import load_prepared_case;c,a,d=load_prepared_case("p01","case_01");assert d["references"]==json.load(open("outputs/expected.json"))'
            r=json.loads(execute_workspace_tool(w,"bash",json.dumps(dict(command=PYTHON+" -B -c "+__import__("shlex").quote(script)))))
            self.assertEqual(r.get("returncode"),0,r)

    def test_payload_checksum_failure_remains_error_in_both_paths(self):
        w,source,sample,context=self.package()
        spec=normalize_critic(dict(references=[dict(profile="entity_origin",entity_id="item")]),reference_catalog(),"perception")["references"][0]
        manifest=Path(source["private_fact_index"]).parent/sample["queries"][0]["manifest"]
        payload=manifest.parent/"arrays.npz"
        payload.unlink();payload.write_bytes(b"corrupt synthetic fixture")
        with self.assertRaisesRegex(RuntimeError,"payload changed"):
            resolve(spec,context,source,"capture_1","after")
        facts=read_json(w/"inputs/snapshots/exec/capture_1/facts.json")
        local=w/facts["root"]/Path(sample["queries"][0]["manifest"]).parent/"arrays.npz"
        local.unlink();local.write_bytes(b"corrupt synthetic fixture")
        result,summary=self.run_cli(w,["--cases","case_01","--out","outputs/self_test/checksum"])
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
                    (w/"outputs/f.jsonl").write_text('{"case_ref":"case_01","output":{"score":0}}\n')
                    r,s=self.run_cli(w,["--fixtures","outputs/f.jsonl","--out","outputs/self_test/types"])
                    self.assertEqual(r.returncode,0,r.stderr)
                    self.assertEqual(s["ready_false"],1)

    def test_fd_and_child_output_are_captured_on_exception(self):
        extra='''    import os, subprocess, sys
    print("PYTHON-MARKER")
    os.write(1,b"FD-OUT-MARKER")
    os.write(2,b"FD-ERR-MARKER")
    subprocess.run([sys.executable,"-c","import sys;print('CHILD-MARKER');print('CHILD-ERR',file=sys.stderr)"])
'''
        w,*_=self.package(code=CRITIC.replace('    if output.get("raise"):',extra+'    if output.get("raise"):'))
        (w/"outputs/f.jsonl").write_text('{"case_ref":"case_01","output":{"raise":true}}\n')
        r,s=self.run_cli(w,["--fixtures","outputs/f.jsonl","--out","outputs/self_test/fds"])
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
            overview=read_json(workspace/"inputs/overview.json")
            self.assertEqual(overview["cases_count"],48)
            self.assertEqual(len(read_json(workspace/"inputs"/overview["input_schemas_file"])),48)
            for name in ("overview.json",overview["cases_index_file"],overview["input_schemas_file"]):
                result=json.loads(execute_workspace_tool(workspace,"read_file",json.dumps(dict(path="inputs/"+name,start_line=1,end_line=10))))
                self.assertIs(result.get("ok"),True,result)
            lines=(workspace/"inputs"/overview["cases_index_file"]).read_text().splitlines()
            self.assertEqual(len(lines),48)
            r=json.loads(execute_workspace_tool(workspace,"read_file",json.dumps(dict(path="inputs/"+overview["cases_index_file"],start_line=40,end_line=48))))
            self.assertIs(r.get("ok"),True,r)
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

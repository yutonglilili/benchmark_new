from test_tool_pool import tool_contract, critic_contract
"""v6 acceptance: independent CPU answers; no model/GPU claims (T01–T29)."""
import json
from pathlib import Path
from types import SimpleNamespace
import subprocess
import socket
import os
import unittest
from unittest.mock import patch

import numpy as np

from test_tool_pool import work, PYTHON, write_program
from test_problem_evolution import service_fixture, problem
from test_offline_scoring import batch_workspace, run_batch_cli
from policies.ours.runtime import encode
from policies.ours.tool_pool.agent import DeliveryError, Stages
from policies.ours.tool_pool.builder import Builder
from policies.ours.tool_pool.search import ProblemSearch
from policies.ours.tool_pool.storage import publish, read_json, identity
from policies.ours.tool_pool.trusted_checks import run, receipt_for
from policies.ours.tool_pool.validation import (validate_output, output_contract, smoke_cases,
    candidate_summary, check_fixture, validate_plan, validate_program_submission)
from policies.ours.tool_pool.config import DEFAULTS, resolve_config
from policies.ours.tool_pool.records import statistics
from robolab.benchmark.stage_tools import StageTools


SCHEMA = dict(normal={"type":["number","null"]}, rejection={"type":"object", "required":["rejected"],
    "properties":{"rejected":{"const":True}}, "additionalProperties":False})


def search_fixture(plan, code, schema=SCHEMA, critic=None):
    svc,_,_=service_fixture()
    search=ProblemSearch(svc,1,problem(),{}, {},[],{})
    search.target={"Q":["perception"]}; search.epoch="test_epoch"
    search.contract=tool_contract({"output_schema":schema}); search.case_plan=plan
    search.critic={"parameters":{},"metrics":[]}
    search.critic_code=critic or ('def evaluate(output,case,api):\n'
        ' return {"score":0 if output is None else output,"ready":output is not None and output>=1,"measurements":{}}\n')
    search.cases=[dict(case_id=p["case_id"],seed=p["seed"],inputs={"value":i},context={},refs={}) for i,p in enumerate(plan)]
    version=svc.pool.store_tool(dict(code=code,contract=tool_contract(search.contract),prepare="",public_dependencies=[]),{})
    search.versions={version:(1,0)}
    return search,version


class CodexOptimization(unittest.TestCase):
    def test_host_checker_filters_initial_process_environment(self):
        code = '''def run(x):
 with open('/proc/self/environ', 'rb') as stream:
  if b'HOST_CHECKER_PRIVATE_CANARY=' in stream.read():
   raise RuntimeError('Host-private launch environment inherited')
 return 1
'''
        workspace = batch_workspace({"probe": code})
        cap = dict(role="A3", stage="probe", workspace=str(workspace), python=PYTHON,
                   parent_budget_path=str(workspace.parent / "budget.json"))
        with patch.dict(os.environ, {"HOST_CHECKER_PRIVATE_CANARY": "synthetic-test-only"}):
            result = run(cap, workspace, {})
        self.assertTrue(result["passed"], result)

    def test_host_checker_uses_actual_network_and_pid_namespace(self):
        with socket.socket() as server:
            server.bind(("127.0.0.1",0));server.listen(8)
            port=server.getsockname()[1];pid=os.getpid()
            code=f'''def run(x):
 import socket
 try:
  connection=socket.create_connection(('127.0.0.1',{port}),timeout=.2)
 except OSError:
  pass
 else:
  connection.close()
  raise RuntimeError('Host network visible')
 try:
  open('/proc/{pid}/stat').read()
 except OSError:
  pass
 else:
  raise RuntimeError('Host PID visible')
 return 1
'''
            workspace=batch_workspace({"probe":code})
            cap=dict(role="A3",stage="probe",workspace=str(workspace),python=PYTHON,
                parent_budget_path=str(workspace.parent/"budget.json"))
            result=run(cap,workspace,{})
            self.assertTrue(result["passed"],result)

    def test_readonly_hardlink_publication_changes_ctime_without_changing_check_content(self):
        from policies.ours.tool_pool.checksums import FileDigests
        from policies.ours.tool_pool.trusted_checks import manifest
        import os,hashlib
        root=work();file=root/"shared.py";file.write_bytes(b"immutable code")
        alias=work()/"alias.py";original=FileDigests.__call__
        def during_hash(hasher,path):
            os.link(path,alias)
            return original(hasher,path)
        with patch.object(FileDigests,"__call__",new=during_hash):
            observed=manifest(root)
        self.assertEqual(observed,{"shared.py":hashlib.sha256(b"immutable code").hexdigest()})
        file.write_bytes(b"changed source")
        self.assertNotEqual(manifest(root),observed)

    def test_t01_t02_packet_reader_authorization_and_original_resume(self):
        workspace=batch_workspace({"a":"def run(x): return None"})
        packet=read_json(workspace/"inputs/task_packet.json")
        self.assertEqual(packet["role"],"A3")
        self.assertIn("source",packet["facts"]["objective"])
        for args in (["--sections","objective","tools"],["--cases","case_01"]):
            response=subprocess.run([PYTHON,"-B","inputs/packet_reader.py",*args],cwd=workspace,capture_output=True,text=True)
            self.assertEqual(response.returncode,0,response.stderr)
            json.loads(response.stdout)
        for args in (["--sections","/etc/passwd"],["--cases","../heldout"],["--cases","case_01","--problem-id","p02"]):
            response=subprocess.run([PYTHON,"-B","inputs/packet_reader.py",*args],cwd=workspace,capture_output=True,text=True)
            self.assertNotEqual(response.returncode,0)
        from policies.ours.tool_pool.views import task_packet
        original=(workspace/"inputs/task_packet.json").read_bytes()
        stages=Stages(workspace.parents[3],{},30,None)
        stage="outer_01/problems/p01/inner_01"
        # The actual issued stage above has a sealed terminal and original packet.
        self.assertEqual(read_json(workspace.parent/"capability.json")["stage"],stage)
        root=workspace.parents[5]
        stages=Stages(root,{},30,None)
        with patch.object(stages.backend,"run",side_effect=AssertionError("no redispatch")):
            stages.run(stage,"A3",dict(task_instruction="changed"))
        self.assertEqual((workspace/"inputs/task_packet.json").read_bytes(),original)

    def test_t01_actual_a12_reader_example_and_fixed_payload_errors(self):
        from test_a12_critic_self_test import A12CriticSelfTest
        workspace=A12CriticSelfTest().package()[0]
        packet=read_json(workspace/"inputs/task_packet.json")
        arguments=json.loads(packet["examples"]["case_reader"].removeprefix("packet_read(").removesuffix(")"))
        response=json.loads(StageTools(workspace,dict(role="A12",workspace=str(workspace))).execute("packet_read",arguments))
        self.assertTrue(response["complete"],response)
        workspace=batch_workspace({"one":"def run(x): return None"})
        record=workspace/"inputs/cases/case1.json";value=read_json(record);del value["inputs_ref"]
        record.unlink();record.write_text(json.dumps(value))
        result,summary=run_batch_cli(workspace,"missing_fixed_field")
        self.assertNotEqual(result.returncode,0);self.assertFalse(summary["passed"])
        self.assertEqual(summary["state"],"incomplete")
        self.assertEqual(summary["failures"][0]["error_domain"],"infrastructure")

    def test_t03_t04_trusted_five_case_cache_and_card_only_change(self):
        workspace=batch_workspace({n:f"def run(x): return {i}" for i,n in enumerate(("a","b","c"))},values=[(i,i) for i in range(1,13)])
        capability=dict(role="A3",stage="outer_01/problems/p01/inner_01",workspace=str(workspace),python=PYTHON,
            parent_budget_path=str(workspace.parent/"budget.json"))
        first=run(capability,workspace,{})
        self.assertTrue(first["passed"],first)
        self.assertEqual([c["executed_cases"] for c in first["candidates"]],[5,5,5])
        self.assertTrue(run(capability,workspace,{})["cached"])
        (workspace/"outputs/submission/a/tool.py").write_text("def run(x): return 99")
        second=run(capability,workspace,{})
        self.assertTrue(second["passed"],second)
        self.assertEqual([c["executed_cases"] for c in second["candidates"]],[5,0,0])
        (workspace/"outputs/submission/a/card.json").write_text('{"name":"new explanation"}')
        third=run(capability,workspace,{})
        self.assertTrue(third["passed"],third)
        self.assertEqual([c["executed_cases"] for c in third["candidates"]],[0,0,0])
        self.assertEqual(len(read_json(workspace/"inputs/stage_context.json")["cases"]),12)
        plan=[dict(case_id=str(i), seed=i, evaluation_status="quality", reason="fixed") for i in range(12)]
        search,version=search_fixture(plan,"def run(x): return 1")
        search.score_all()
        self.assertEqual(len(search.result_rows[version]),12)
        self.assertEqual(candidate_summary(search.result_rows[version],plan)["quality_count"],12)

    def test_t05_low_quality_smoke_never_calls_critic_or_displays_quality(self):
        workspace=batch_workspace({n:f'def run(x): return {{"score":{i}}}' for i,n in enumerate(("a","b","c"))},
            critic='raise RuntimeError("smoke must not import me")')
        result,summary=run_batch_cli(workspace,"no_quality")
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertTrue(summary["passed"])
        for key in ("scores","ready_true","score_q"):
            self.assertNotIn(key,summary)
        result=subprocess.run([PYTHON,"-B","inputs/self_test.py","A3","outputs/submission","--cases","all"],
            cwd=workspace,capture_output=True,text=True)
        self.assertNotEqual(result.returncode,0)

    def test_t06_full_schema_scalar_none_tuple_array_and_late_item(self):
        self.assertEqual(validate_output(None,SCHEMA),"normal")
        self.assertEqual(validate_output(3.5,SCHEMA),"normal")
        self.assertEqual(validate_output({"rejected":True},SCHEMA),"rejection")
        array_schema={"normal":{"type":"object","required":["__ours_array__","dtype","shape","items"],
            "properties":{"__ours_array__":{"const":True},"dtype":{"const":"float32"},"shape":{"const":[100]},
                "items":{"type":"array","items":{"type":"number","minimum":0}}}},"rejection":None}
        x=np.ones(100,dtype=np.float32)
        self.assertEqual(validate_output(encode(x),array_schema),"normal")
        for bad in (x.astype(np.float64),np.append(x[:-1],-1).astype(np.float32),np.array([np.nan],dtype=np.float32)):
            with self.assertRaises(ValueError):validate_output(encode(bad),array_schema)
        tuple_schema={"normal":{"const":{"__ours_tuple__":[1,None]}},"rejection":None}
        validate_output((1,None),tuple_schema)
        with self.assertRaises(ValueError):validate_output([1,None],tuple_schema)
        with self.assertRaises(ValueError):output_contract({"normal":{"$ref":"https://example.com/schema"},"rejection":None})
        from policies.ours.tool_pool.validation import canonical_value
        self.assertEqual(canonical_value(np.array([1+2j])),dict(__ours_array__=True,dtype="complex128",shape=[1],items=[{"__ours_complex__":[1.,2.]}]))
        with self.assertRaises(ValueError):canonical_value(np.array([complex(1,float('nan'))]))
        json.dumps(canonical_value(np.array(['2026-12-04'],dtype='datetime64[D]')),allow_nan=False)

    def test_t07_smoke_structure_diversity_stability_and_short_count(self):
        rows=[dict(case_id=str(i),seed=i,operation="read",missing_form="normal") for i in range(12)]
        layouts={str(i):"dense" if i<11 else "missing" for i in range(12)}
        chosen=smoke_cases(rows,layouts)
        self.assertEqual(len(set(chosen["smoke_case_ids"])),5)
        self.assertIn("11",chosen["smoke_case_ids"])
        self.assertEqual(chosen,smoke_cases(list(reversed(rows)),layouts))
        self.assertTrue(smoke_cases(rows[:2],layouts)["insufficient_case_count"])
        self.assertEqual(smoke_cases(rows[:2],layouts)["actual_count"],2)

    def test_t08_fake_reports_and_changed_bytes_do_not_authorize_acceptance(self):
        workspace=batch_workspace({"a":"def run(x): return None"})
        cap=dict(role="A3",stage="s",workspace=str(workspace),python=PYTHON,parent_budget_path=str(workspace.parent/"budget.json"))
        (workspace/"outputs/self_test").mkdir()
        (workspace/"outputs/self_test/passed.json").write_text('{"passed":true,"state":"complete"}')
        with self.assertRaisesRegex(ValueError,"missing or stale"):receipt_for(cap,workspace/"outputs/submission")
        self.assertTrue(run(cap,workspace,{})["passed"])
        (workspace/"outputs/submission/a/tool.py").write_text('def run(x): raise RuntimeError("new failure")')
        with self.assertRaisesRegex(ValueError,"missing or stale"):receipt_for(cap,workspace/"outputs/submission")

    def test_t09_timeout_is_not_pass_and_direct_exit_status_is_authoritative(self):
        workspace=batch_workspace({"a":"import time\ndef run(x): time.sleep(5); return None"})
        result,summary=run_batch_cli(workspace,"timeout","--timeout-seconds","0.2")
        self.assertNotEqual(result.returncode,0)
        self.assertFalse(summary["passed"])
        self.assertEqual(summary["state"],"timeout")

    def test_t09_failed_check_rerun_preserves_reports_without_caching_pass(self):
        workspace=batch_workspace({"a":"def run(x): raise ValueError('broken')"})
        cap=dict(role="A3",stage="s",workspace=str(workspace),python=PYTHON,parent_budget_path=str(workspace.parent/"budget.json"))
        first=run(cap,workspace,{})
        second=run(cap,workspace,{})
        self.assertFalse(first["passed"]);self.assertFalse(second["passed"])
        self.assertEqual(first["source_version"],second["source_version"])
        self.assertNotEqual(first["details_file"],second["details_file"])
        self.assertTrue((workspace/first["details_file"]).is_file())
        self.assertTrue((workspace/second["details_file"]).is_file())

    def test_t10_program_contract_shared_with_builder_dynamic_alias_valid(self):
        files={"policy.py":"def run_task(public,tools):\n name='v'; return getattr(tools,'call')(name)","tool_requirements.json":'{"aliases":["v"]}'}
        self.assertEqual(validate_program_submission(files,{"v":"exact"}),["exact"])
        for source in ("def run_task(): pass","async def run_task(public,tools): pass"):
            with self.assertRaises(ValueError):validate_program_submission(dict(files,**{"policy.py":source}),{"v":"exact"})
        svc,_,_=service_fixture()
        draft=work();write_program(draft,'from helpers.missing import f\ndef run_task(public,tools): pass',aliases=[])
        with self.assertRaisesRegex(DeliveryError,"import contract"):svc.builder.build(draft,{}, {})
        with self.assertRaisesRegex(ValueError,"inherited"):validate_program_submission(files,{"v":"new"},inherited={"v":"old"})

    def test_t11_t12_t13_full_formal_plan_keeps_denominator_and_errors_ineligible(self):
        plan=[dict(case_id=str(i),seed=i%2,evaluation_status=kind,reason="frozen") for i,kind in enumerate(("quality","quality","expected_rejection","unscorable"))]
        code='def run(x):\n v=x["value"]\n return {"rejected":True} if v==2 else None if v==1 else 1'
        search,v=search_fixture(plan,code)
        search.score_all(); rows=search.result_rows[v]
        self.assertEqual([r["evaluation_status"] for r in rows],["scored","scored","checked","unscorable"])
        self.assertEqual([r["score"] for r in rows],[1,0,None,None])
        self.assertEqual(candidate_summary(rows,plan)["score_q"],500000)
        # None is low quality on a quality case, not a moved denominator.
        search,v=search_fixture(plan,code.replace('None if v==1','"bad" if v==1'))
        search.score_all()
        summary=candidate_summary(search.result_rows[v],plan)
        self.assertFalse(summary["eligible"]);self.assertIsNone(summary["score_q"])
        self.assertEqual(search.ranked(),[])

    def test_t14_zero_quality_never_empty_ready(self):
        with self.assertRaisesRegex(ValueError,"insufficient_evaluation_evidence"):
            validate_plan([dict(case_id="x",seed=1,evaluation_status="unscorable",reason="private evidence missing",references={})],[])
        self.assertFalse(candidate_summary([],[])["ready"])

    def test_t15_critic_error_invalidates_comparison_instead_of_zero(self):
        plan=[dict(case_id="x",seed=1,evaluation_status="quality",reason="input")]
        for code in ('def evaluate(output,case,api): raise ValueError("wrong critic")',
            'def evaluate(output,case,api): return {"score":True,"ready":True,"measurements":{}}'):
            search,_=search_fixture(plan,'def run(x): return 1',critic=code)
            with self.assertRaisesRegex(DeliveryError,"critic invalidated"):search.score_all()
            self.assertEqual(search.ranked(),[])

    def test_t16_t29_frozen_schema_and_plan_roundtrip_and_tampering_rejected(self):
        from policies.ours.tool_pool.controller import _search_problems
        svc,_,_=service_fixture(ready=False);svc.method["max_inner_rounds"]=1
        wave=dict(fresh=[],rows=[dict(program_id="fix",seed=1,execution_id="fix_1",task_outcome="failure",progress=0,calls=[])])
        candidates=_search_problems(svc,1,[wave],None,{})
        state=read_json(svc.root/"outer_01/problems/p01/problem_state.json")
        artifact=svc.pool.artifact(next(iter(candidates)))["implementation"]
        self.assertEqual(artifact["contract"]["output_schema"],state["facts"]["final_contract"]["output_schema"])
        self.assertIn("critic_fixtures.jsonl",state["source_files"])
        search=ProblemSearch(svc,1,problem(),{}, {},[],{})
        search.load_state(state)
        state["case_plan"][0]["evaluation_status"]="unscorable"
        with self.assertRaisesRegex(DeliveryError,"case plan"):search.load_state(state)

    def test_t17_independent_geometry_units_ordering_and_discrete_false_negative(self):
        fixture={"expected":{"measurements":{"distance":5}},"invariants":[{"function":"distance3","unit":"m",
            "operands":[[0,0,0],[3,4,0]],"measurement":"distance"}]}
        check_fixture(fixture,{"measurements":{"distance":5}})
        with self.assertRaises(ValueError):check_fixture(fixture,{"measurements":{"distance":4}})
        fixture["invariants"][0]["unit"]="cm"
        with self.assertRaisesRegex(ValueError,"unit mismatch"):check_fixture(fixture,{"measurements":{"distance":5}})
        # A candidate-dependent false rejection cannot satisfy a scored quality case.
        plan=[dict(case_id="x",seed=1,evaluation_status="quality",reason="public input usable")]
        search,v=search_fixture(plan,'def run(x): return {"rejected":True}',critic='def evaluate(output,case,api): return {"score":0,"ready":False,"measurements":{}}')
        search.score_all();self.assertEqual(search.result_rows[v][0]["evaluation_status"],"scored")

    def test_t17_optional_reference_cannot_silently_weight_quality(self):
        from test_a12_critic_self_test import A12CriticSelfTest,CRITIC
        code=CRITIC.replace('"score":output["score"]', '"score":output["score"] if api.resolve("origin").available else 0')
        workspace=A12CriticSelfTest().package(code=code)[0]
        response,summary=A12CriticSelfTest().run_cli(workspace,["--out","outputs/self_test/optional_weight"])
        self.assertNotEqual(response.returncode,0);self.assertFalse(summary["passed"])
        self.assertIn("optional diagnostic reference changed",json.dumps(summary))

    def test_t18_t19_ties_and_private_evidence_stop(self):
        plan=[dict(case_id="x",seed=1,evaluation_status="quality",reason="input"),dict(case_id="y",seed=2,evaluation_status="unscorable",reason="private evidence missing")]
        search,v=search_fixture(plan,'def run(x): return 1')
        search.score_all();summary=candidate_summary(search.result_rows[v],plan)
        self.assertTrue(summary["evaluable_cases_ready"]);self.assertFalse(summary["ready"])
        self.assertFalse(summary["all_fixed_cases_verified"])
        search.result_rows["other"]=list(search.result_rows[v]);search.champion=v
        self.assertEqual(search.ranked()[0],v)
        search.stage_call=lambda *args:None;search.score_all=lambda:None;search.final=lambda:{}
        search.problem_state={};search.prepare="";search.preparation_version="v"
        search.run()
        self.assertEqual(read_json(search.root/"search_exit.json")["stop_reason"],"INSUFFICIENT_EVIDENCE")

    def test_t20_t24_perception_joint_effects_and_current_history_dedup(self):
        calls=[dict(invocation_id=i,version="v",status="returned") for i in ("a","b")]
        effect=dict(effect_id="e",goal_id="g",checker_id="g",epoch_id="ep",contract_hash="h",Q="perception",
            subjects=["a","b"],joint_goal=True,goal_kind="output_quality",status="pass",reason="observed",
            reason_code="criterion_observed",measurements={},checkpoint_ref="b")
        trial=dict(execution_id="x",task_id="generic",task_outcome="failure",calls=calls,effects=[effect,effect])
        entry=statistics([dict(rows=[trial]),dict(rows=[trial])],["v"])["v"]
        self.assertEqual(entry["runtime"]["attempted"],2)
        self.assertEqual(entry["output_quality"]["joint_outcomes"]["pass"],1)
        self.assertFalse(entry["output_quality"]["outcomes"]["pass"])
        self.assertEqual(entry["execution_effect"]["status"],"not_requested")
        self.assertNotIn("display_success_rate",entry)
        self.assertEqual(entry["task_outcomes"]["generic"]["failure"],1)

    def test_t24_maintenance_table_aliases_match_actual_catalogs(self):
        svc,_,_=service_fixture()
        def tool(value):
            return svc.pool.store_tool(dict(code=f"def run(x): return {value}",prepare="",public_dependencies=[],
                contract=tool_contract(dict(primary_goal_ids=[],local_goals=[]))),{})
        old,new=tool(1),tool(2)
        formal={old:dict(locked=False)};candidates={new:dict(selection_name="trial_w01_p01")}
        svc.formal=dict(tools=formal);svc.offered_tools=lambda:formal
        rows={r["version"]:r for r in svc.maintenance_evidence([],candidates)}
        self.assertEqual(rows[old]["alias"],"pool_tool_01")
        self.assertEqual(rows[new]["alias"],"trial_w01_p01")
        self.assertTrue(rows[old]["active"]);self.assertFalse(rows[new]["active"])
        self.assertEqual(rows[new]["current_wave"]["runtime"]["attempted"],0)

    def test_t21_t22_demand_scope_before_and_operation_identity(self):
        from policies.ours.tool_pool.monitor import Monitor,checkpoints
        base=dict(registry=dict(sites=[],tools={},aliases={},api={},required_tool_sites=[]))
        captures=[];monitor=Monitor(work(),base,lambda *args:captures.append(args))
        sid=monitor.invoke("scope",None,None,{})
        self.assertEqual(captures,[])
        monitor.invoke("close",sid,None,{"completed":True})
        self.assertEqual(captures[-1][-1],"after")
        base["registry"]["sites"]=[dict(call_site="v",capture_requirements=[dict(checkpoint="consumer_completed",reference={"sample_phase":"before"})])]
        captures=[];monitor=Monitor(work(),base,lambda *args:captures.append(args))
        monitor.invoke("scope",None,None,{})
        self.assertEqual(captures[0][-1],"before")
        event=dict(operations=[dict(name="move",capture_id="c",invocation_id="public_1")],completed=False,checkpoint="end")
        self.assertEqual(checkpoints(event,"after_move"),["c"])
        self.assertEqual(checkpoints(event,"consumer_completed"),[])

    def test_t27_protocol_mismatch_rejected(self):
        self.assertEqual(DEFAULTS["protocol_id"],"ours-tool-pool-v9-record-audit")
        with self.assertRaises(ValueError):resolve_config({"protocol_id":"ours-tool-pool-v5-explicit-requirements"},list(range(12)))

    def test_t23_reference_binding_checker_error_and_integrity_are_separate(self):
        from test_a12_critic_self_test import fixture
        from test_effect_intervals import MonitorEffectIntervals
        from policies.ours.tool_pool.delivery import normalize_critic
        from policies.ours.tool_pool.reference_bindings import reference_catalog,resolve
        root=work();source,_=fixture(root)
        spec=normalize_critic(critic_contract(dict(references=[dict(profile="joint_position",entity_id="slide",unit="deg")])),reference_catalog(),"motion")["references"][0]
        result=resolve(spec,{},source,"capture_1","after")
        self.assertFalse(result["available"]);self.assertEqual(result["reason_code"],"binding_error")
        missing=resolve(dict(spec,unit="m",sample_phase="before"),{},source,"capture_1","after")
        self.assertFalse(missing["available"]);self.assertEqual(missing["reason_code"],"reference_unavailable")
        helper=MonitorEffectIntervals()
        monitor,public,bundle,service,_=helper.monitor(dict(goal_kind='output_quality',checkpoint='subject_output_available'),isolated=True)
        scope=monitor.invoke('scope',None,None,{})
        monitor.invoke('tool',scope,'v',dict(inputs={},subject_role='output'))
        monitor.invoke('close',scope,None,dict(completed=True))
        with patch("policies.ours.tool_pool.sandbox.IsolatedCalls.execute",return_value=dict(status="error",error="checker failure")):
            effect=helper.classify_monitor(monitor,bundle,service)[1][0]
        self.assertEqual(effect["status"],"unknown");self.assertEqual(effect["reason_code"],"checker_error")
        self.assertEqual(effect["error_domain"],"checker");self.assertFalse(effect["evaluation_complete"])
        index=Path(source["private_fact_index"]);index.write_text('{"calls":{}}')
        with self.assertRaises(RuntimeError):resolve(spec,{},source,"capture_1","after")

    def test_t23_missing_joint_attachment_is_not_observed_binding_error(self):
        from policies.ours.tool_pool.reference_core import resolve_reference
        spec = dict(profile="joint_axis", semantic="joint_axis", frame="world", unit="unit_vector",
                    entity_binding="context.target_entity", joint_id="hinge")
        sample = dict(catalog=dict(entities={"door": "/World/Door"}, joints={"hinge": "/World/Hinge"}))
        evidence = SimpleNamespace(available=True, index={}, sample=lambda ref, phase: sample,
                                   read=lambda *args: None)
        missing = resolve_reference(spec, {"target_entity": "door"}, "capture", "after", evidence)
        self.assertFalse(missing["available"])
        self.assertEqual(missing["reason_code"], "reference_unavailable")
        axis = dict(prim_path="/World/Hinge", body0=["/World/Other"], body1=[], direction_world=[0, 0, 1])
        evidence.read = lambda *args: axis
        wrong = resolve_reference(spec, {"target_entity": "door"}, "capture", "after", evidence)
        self.assertFalse(wrong["available"])
        self.assertEqual(wrong["reason_code"], "binding_error")
        axis["body1"] = ["/World/Door"]
        valid = resolve_reference(spec, {"target_entity": "door"}, "capture", "after", evidence)
        self.assertTrue(valid["available"])
        self.assertEqual(valid["value"], [0, 0, 1])

    def test_t28_a4_a5_real_host_capability_roles(self):
        root=work();stages=Stages(root,{},30,None)
        def backend(job,*,workspace,host_tools,**kwargs):
            role=host_tools["role"];draft=workspace/"outputs/submission"
            if role=="A4":
                (draft/"program").mkdir();write_program(draft/"program","def run_task(public,tools): pass",aliases=[])
            else:publish(draft/"pool_update.json",dict(add=[],remove=[]))
            host=StageTools(workspace,host_tools)
            self.assertTrue(host.handles("self_test"));self.assertFalse(host.handles("prepare_cases"))
            self.assertTrue(json.loads(host.execute("self_test",{}))["passed"])
            return dict(process_stop_cause="returned",process_tree_stopped=True)
        stages.backend.run=backend
        for role in ("A4","A5"):
            stage="outer_01/"+role;workspace=root/"stages"/stage/"workspace"
            cap=dict(role=role,stage=stage,workspace=str(workspace.resolve()),python=PYTHON,parent_budget_path=str(workspace.parent/"budget.json"))
            stages.run(stage,role,{"formal_tools":{}},accept=lambda p:True,host_tools=cap)



class A4CompleteSource(unittest.TestCase):
    def test_interface_directory_keeps_conventions_and_exact_contract_query(self):
        from policies.ours.tool_pool.views import task_packet, render_brief
        from policies.ours.tool_pool.packet_reader import Reader
        contract = dict(returns='pose tuple', quaternion='wxyz', unit='metres',
            frame='world', opaque_frame_id='sensor-A', failure='missing observation raises',
            input_schema={'type':'object','required':['sample']},
            output_schema={'type':'array','minItems':4})
        entry = dict(selection_name='opaque_probe', locked=True, signature='(sample)',
            implementation=dict(contract=contract, public_dependencies=['immutable_upstream']))
        from test_tool_pool import packet_material
        packet = task_packet('outer_01/analysis', 'A12',
            {'formal_tools_file':'formal.json'}, {'formal_tools':{'version_opaque':entry}}, packet_material('A12'))
        brief = render_brief(packet)
        self.assertIn('"quaternion": "wxyz"', brief)
        self.assertIn('"opaque_frame_id": "sensor-A"', brief)
        tool = packet['facts']['tools']['value'][0]
        self.assertEqual(tool['dependencies'], ['immutable_upstream'])
        self.assertEqual(tool['contract_query'], {'tools':['opaque_probe']})
        self.assertNotIn('input_schema', tool['interface'])
        root = work(); (root/'task_packet.json').write_text(json.dumps(packet))
        self.assertEqual(Reader(root).read_tools(['opaque_probe'])['opaque_probe']['contract'], contract)

    def test_t08_all_verified_business_modules_and_qualified_functions(self):
        from policies.ours.tool_pool.pool import Pool
        from policies.ours.tool_pool.services import TaskServices
        from policies.ours.tool_pool.views import task_packet,render_brief
        from policies.ours.tool_pool.packet_reader import Reader
        root=work();svc=TaskServices.__new__(TaskServices);svc.root=root;svc.pool=Pool(root/'library',[])
        builder=Builder(root,svc.pool,{'dependency_lock_hash':'fixture'})
        sources={'code.py':'import auxiliary\nROOT_CONSTANT=7\nvalue=auxiliary.same()\n',
            'auxiliary.py':'"""Example ``` fenced text."""\nCONSTANT=13\ndef same():return CONSTANT\n',
            'helpers/nested/helper.py':'def same():return 17\n','tool_requirements.json':'{"aliases":[]}'}
        bundle=builder.seal(sources,dict(tools={},aliases={},sites=[],api={}))
        material={};current=svc.mount_current_program(bundle,material)
        self.assertEqual(set(current['business_files']),{'code.py','auxiliary.py','helpers/nested/helper.py'})
        p=task_packet('outer_01/programs','A4',{'current_program':current},{},material)
        brief=render_brief(p)
        self.assertEqual(brief.count('ROOT_CONSTANT=7'),1)
        for name in current['business_files']:
            self.assertIn(sources[name], brief)
            self.assertEqual(brief.count(sources[name]), 1)
        self.assertIn('````python', brief)
        w=root/'reader';(w/'inputs').mkdir(parents=True)
        for name,file in material.items():
            target=w/'inputs'/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(file.read_bytes())
        (w/'inputs/task_packet.json').write_text(json.dumps(p))
        reader=Reader(w/'inputs',capability={'role':'A4'})
        full=reader.source('incumbent');self.assertEqual(len(full['files']),3)
        self.assertIn('CONSTANT=13',full['files']['program:auxiliary.py']['source'])
        self.assertIn('ROOT_CONSTANT=7',reader.source('incumbent')['files']['program:code.py']['source'])
        with self.assertRaisesRegex(ValueError,'qualified symbol'):reader.source('incumbent',['same'])
        self.assertIn('return CONSTANT',reader.source('program:auxiliary.py',['same'])['functions']['same']['source'])
        short=render_brief(p,context_window=1)
        self.assertIn('not fully displayed',short);self.assertNotIn('ROOT_CONSTANT=7',short)

    def test_t13_contract_import_never_executes_task_or_hides_missing_helpers(self):
        from policies.ours.tool_pool.agent import Stages
        root=work();stages=Stages(root/'ours/tasks/task',{},30,None);saved=[]
        def backend(job,*,workspace,host_tools,**kwargs):
            folder=workspace/'outputs/submission/only';folder.mkdir()
            (folder/'policy.py').write_text("def run_task(public,tools):raise RuntimeError('TASK_MUST_NOT_RUN')\n")
            (folder/'tool_requirements.json').write_text('{"aliases":[]}')
            cap=dict(host_tools,python=PYTHON,parent_budget_path=str(workspace.parent/'budget.json'))
            ok=json.loads(StageTools(workspace,cap).execute('self_test',{}));self.assertTrue(ok['passed'],ok)
            (folder/'policy.py').write_text('from missing_business_helper import value\ndef run_task(public,tools):return value()\n')
            bad=json.loads(StageTools(workspace,cap).execute('self_test',{}));self.assertFalse(bad['passed'],bad)
            saved.append(workspace)
            return dict(process_stop_cause='returned',process_tree_stopped=True)
        with patch.object(stages.backend,'run',side_effect=backend):
            stages.run('outer_01/programs','A4',{'formal_tools':{}},host_tools=dict(role='A4',stage='outer_01/programs',workspace=str(root/'ours/tasks/task/stages/outer_01/programs/workspace'),python=PYTHON,parent_budget_path=str(root/'ours/tasks/task/stages/outer_01/programs/budget.json')))
        self.assertEqual(len(saved),1)

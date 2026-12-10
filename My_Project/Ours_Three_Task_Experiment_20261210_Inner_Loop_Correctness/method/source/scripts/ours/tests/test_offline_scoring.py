from test_tool_pool import tool_contract, critic_contract
"""Domain regression tests using CPU fixtures; no model or GPU execution."""

from policies.ours.tool_pool.storage import encode, identity, publish, read_json
from test_tool_pool import work, PYTHON, sealed_bundle, trace_row, diagnostic_runtime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import json
import subprocess
import time
import unittest


def batch_workspace(candidates, *, tools=None, pool=None, values=None, critic=None):
    candidates=dict(candidates)
    while len(candidates)<3:
        candidates[f"extra_{len(candidates)}"] = 'def run(x): return {"score":0}\n'
    from policies.ours.tool_pool.agent import Stages
    from policies.ours.tool_pool.pool import Pool
    from policies.ours.tool_pool.services import TaskServices
    from policies.ours.tool_pool.delivery import normalize_critic
    from policies.ours.tool_pool.reference_bindings import reference_catalog
    from policies.ours.tool_pool.views import evidence_ref,mount_ref
    from policies.ours.runtime import encode as public_encode
    root=work();pool=pool or Pool(root/"ours/library",[])
    service=TaskServices.__new__(TaskServices);service.pool=pool;service.manifest=dict(public_api=[])
    material={};catalog=TaskServices.describe(service,tools or {},material)
    packet=dict(contract=tool_contract({"output_schema":{"normal":{},"rejection":None}}),formal_tools=catalog,dependency_graph_file="details/dependency_graph.json",cases=[],
                critic=normalize_critic(critic_contract({}),reference_catalog(),"perception"))
    code=critic or "def evaluate(output, case, api):\n    return {'score': output['score'], 'ready': False, 'measurements': {}}\n\ndef check_effect(event, api):\n    return {'status': 'unknown'}\n"

    for n,(seed,value) in enumerate(values or [(1,1)],1):
        record=dict(seed=seed,case_id=f"case{n}",execution_id="e",capture_id=str(n))
        for field,data in (("inputs",dict(value=value)),("context",{})):
            ref=evidence_ref(pool.root/"objects",public_encode(data) if field!="references" else data)
            record[field+"_ref"]=ref;mount_ref(pool.root/"objects",material,ref)
        file=f"cases/case{n}.json";material[file]=encode(record)
        packet["cases"].append(dict(case_ref=f"case_{n:02d}",case_id=record["case_id"],file=file,seed=seed))
    packet["smoke_case_ids"]=[r["case_id"] for r in packet["cases"][:5]]
    packet["case_plan"]=[dict(case_id=r["case_id"],seed=r["seed"],evaluation_status="quality",reason="fixture") for r in packet["cases"]]
    stages=Stages(root/"ours/tasks/fixture",{},30,None);saved=[]
    def backend(job,*,workspace,**kwargs):
        submission=workspace/"outputs/submission"
        (submission/"submit.json").write_text(json.dumps(dict(candidates=list(candidates))))
        for name,source in candidates.items():
            folder=submission/name;folder.mkdir();(folder/"tool.py").write_text(source);(folder/"card.json").write_text('{}')
        saved.append(workspace)
        return dict(process_stop_cause="returned",process_tree_stopped=True)
    with patch.object(stages.backend,"run",side_effect=backend):stages.run("outer_01/problems/p01/inner_01","A3",packet,material)
    return saved[0]


def run_batch_cli(workspace, name, *extra):
    diagnostic_runtime(workspace)
    result=subprocess.run([PYTHON,"-B","inputs/self_test.py","A3","outputs/submission","--out","outputs/self_test/"+name,*extra],cwd=workspace,capture_output=True,text=True,timeout=40)
    (workspace/"outputs"/(name+".stdout")).write_text(result.stdout)
    (workspace/"outputs"/(name+".stderr")).write_text(result.stderr)
    if not result.stdout:raise AssertionError(result.stderr)
    return result,json.loads(result.stdout.splitlines()[-1])


class DependencyAndScoring(unittest.TestCase):
    def test_deferred_a12_needs_no_critic_and_timer_state_is_restored(self):
        workspace=batch_workspace({})
        diagnostic_runtime(workspace)
        (workspace/"outputs/submission/target.json").write_text('{"defer":true}')
        result=subprocess.run([PYTHON,"-B","inputs/self_test.py","A12","outputs/submission","--out","outputs/self_test/defer"],
                              cwd=workspace,capture_output=True,text=True,timeout=10)
        self.assertNotEqual(result.returncode,0)
        self.assertIn("requires --problem-id",result.stderr)
        probe='''import signal,sys
sys.path.insert(0,'inputs')
from self_test import install_stop_handlers,restore_stop_handlers
handler=lambda *args: None
signal.signal(signal.SIGALRM,handler)
signal.setitimer(signal.ITIMER_REAL,20)
try:
    try:install_stop_handlers(-1,handler)
    except ValueError:pass
    else:raise AssertionError('accepted nonpositive timeout')
    assert signal.getsignal(signal.SIGALRM) is handler
    saved=install_stop_handlers(1,lambda *args: None)
    restore_stop_handlers(saved)
    assert signal.getsignal(signal.SIGALRM) is handler
    assert 10<signal.getitimer(signal.ITIMER_REAL)[0]<=20
finally:signal.setitimer(signal.ITIMER_REAL,0)
'''
        result=subprocess.run([PYTHON,"-B","-c",probe],cwd=workspace,capture_output=True,text=True,timeout=10)
        (workspace/"outputs/timer.stderr").write_text(result.stderr)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_independent_import_error_deep_traceback_and_fixed_file_corruption(self):
        candidates={"bad_import":"import missing_candidate_module\ndef run(x): return {}\n",
                    "deep":'def level6(): raise RuntimeError("actual deepest failure")\n'+
                        ''.join(f'def level{i}(): return level{i+1}()\n' for i in range(5,0,-1))+
                        'def run(x): return level1()\n',
                    "good":'def run(x): return {"score":0}\n'}
        workspace=batch_workspace(candidates)
        result,summary=run_batch_cli(workspace,"deep")
        self.assertEqual(result.returncode,1);self.assertEqual(summary["state"],"complete")
        self.assertTrue(summary["candidates"][2]["passed"]);self.assertNotIn("score_q",summary["candidates"][2])
        from policies.ours.runtime import restore_public
        detail=next(restore_public(read_json(r["detail_file"])) for r in read_json(workspace/"outputs/self_test/deep/index.json")["records"]
                    if r.get("candidate")=="deep" and r["status"]=="error")
        self.assertIn("level6",detail["call_response"]["traceback"])
        self.assertIn("actual deepest failure",detail["call_response"]["traceback"])
        self.assertEqual(detail["case_ref"],"case_01")
        case=read_json(workspace/"inputs/cases/case1.json")
        path=workspace/"inputs"/case["inputs_ref"]["file"];path.unlink();path.write_text('{}')
        result,summary=run_batch_cli(workspace,"corrupted_case")
        self.assertEqual(summary["state"],"incomplete")
        self.assertFalse(summary["passed"])

    def test_interrupted_batch_keeps_partial_rows_without_comparable_total(self):
        workspace=batch_workspace({"one":'def run(x):\n import time\n if x["value"]==2: time.sleep(10)\n return {"score":1}\n'},values=[(1,1),(2,2)])
        diagnostic_runtime(workspace)
        out=workspace/"outputs/self_test/cancel"
        child=subprocess.Popen([PYTHON,"-B","inputs/self_test.py","A3","outputs/submission","--out","outputs/self_test/cancel"],
                               cwd=workspace,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        import signal
        try:
            until=time.monotonic()+15
            while time.monotonic()<until:
                if (out/"summary.json").exists():
                    current=read_json(out/"summary.json")
                    if current["counts"]["completed"]==1 and (current.get("active_check") or {}).get("case_ref")=="case_02":break
                time.sleep(.03)
            else:self.fail("second case never became active")
            child.send_signal(signal.SIGINT)
            stdout,stderr=child.communicate(timeout=10)
        finally:
            if child.poll() is None:child.kill();child.wait()
        (workspace/"outputs/cancel.stdout").write_text(stdout);(workspace/"outputs/cancel.stderr").write_text(stderr)
        summary=json.loads(stdout.splitlines()[-1]);candidate=summary["candidates"][0]
        self.assertEqual(summary["state"],"interrupted");self.assertEqual(child.returncode,1)
        self.assertEqual(candidate["executed_cases"],1);self.assertNotIn("score_q",candidate)
        self.assertFalse(candidate["passed"]);self.assertEqual(summary["counts"]["interrupted"],1)

    def test_pool_replace_keeps_hidden_closure_without_direct_selection(self):
        from policies.ours.tool_pool.pool import Pool
        from policies.ours.tool_pool.services import TaskServices
        from policies.ours.tool_pool.dependency_core import tool_dependencies
        from policies.ours.tool_pool.sandbox import IsolatedCalls
        root=work();pool=Pool(root/"library",[])
        contract=dict(primary_Q="perception",Q=["perception"],primary_goal_ids=[],local_goals=[])
        a=pool.store_tool(dict(code='def run(x): return {"score":2}\n',prepare='def prepare_inputs(c): return {}',contract=tool_contract(contract),public_dependencies=[]),{})
        b=pool.store_tool(dict(code=f'from tool_{a} import run as previous\ndef run(x): return previous(x)\n',prepare='def prepare_inputs(c): return {}',contract=tool_contract(contract),public_dependencies=[a]),{})
        first=pool.transaction(pool.initial,{a:dict(evaluation="a")},dict(add=["a"]),"wave1","stats",selections={"a":a})
        second=pool.transaction(first,{b:dict(evaluation="b")},dict(replace=[dict(old=["a"],new=["b"])]),"wave2","stats",selections={"a":a,"b":b})
        self.assertNotIn(a,pool.load(second)["tools"])
        workspace=batch_workspace({"bad":"this is (", "good":"from tool_pool_tool_01 import run as previous\ndef run(x): return previous(x)\n"},tools={b:dict(evaluation="b")},pool=pool)
        result,summary=run_batch_cli(workspace,"replacement")
        self.assertEqual(result.returncode,1);self.assertEqual(summary["state"],"complete")
        good=summary["candidates"][1];self.assertTrue(good["passed"])
        self.assertTrue(good["passed"])
        with self.assertRaisesRegex(ValueError,"unauthorized"):
            tool_dependencies(f'from tool_{a} import run', {b:{}},{"pool_tool_01":b})
        service=SimpleNamespace(pool=pool,manifest=dict(public_api=[]))
        code,deps=tool_dependencies('from tool_pool_tool_01 import run',{b:{}},{"pool_tool_01":b})
        response=IsolatedCalls(root/"formal",python=PYTHON).execute("tool",code,dict(inputs={}),TaskServices.dependency_files(service,deps))
        from policies.ours.runtime import restore_public
        self.assertEqual(restore_public(response["output"])["score"],2)
        # The frozen graph includes the replaced A; removing it is a package fault.
        index=workspace/"inputs/details/dependency_graph.json";graph=read_json(index);graph.pop(a);index.unlink();index.write_text(json.dumps(graph))
        result,summary=run_batch_cli(workspace,"broken_graph")
        self.assertEqual(summary["state"],"incomplete");self.assertEqual(result.returncode,1)
        self.assertIn("DependencyError",summary["error_types"])

    def test_seed_equal_weight_and_partial_all_error_validity(self):
        from policies.ours.tool_pool.records import aggregate
        candidates={"A":'def run(x): return {"score":x["value"]}\n',"B":'def run(x): return {"score":3}\n'}
        values=[(1,0)]*4+[(2,10)]
        workspace=batch_workspace(candidates,values=values)
        result,summary=run_batch_cli(workspace,"scores")
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertTrue(all(c["passed"] for c in summary["candidates"]))
        self.assertNotIn("ready_false",summary)
        self.assertEqual(aggregate([dict(seed=seed,score=value) for seed,value in values]),5000000)
        result,summary=run_batch_cli(workspace,"subset","--cases","case_01")
        self.assertNotEqual(result.returncode,0);self.assertFalse(summary["passed"])
        workspace=batch_workspace({"partial":'def run(x):\n if x["value"]==0: raise ValueError("case error")\n return {"score":10}\n',
                                   "all_error":'def run(x): raise RuntimeError("all error")\n'},values=values)
        result,summary=run_batch_cli(workspace,"errors")
        self.assertEqual(summary["state"],"complete");self.assertEqual(result.returncode,1)
        self.assertFalse(summary["candidates"][0]["passed"]);self.assertFalse(summary["candidates"][1]["passed"])

    def test_setup_timeout_and_unfinished_json_never_claim_success(self):
        workspace=batch_workspace({"one":'import time\ntime.sleep(5)\ndef run(x): return {"score":1}\n'},critic="import time\ntime.sleep(5)\n\ndef evaluate(o, c, a):\n    return {'score': 1, 'ready': False, 'measurements': {}}\n\ndef check_effect(e, a):\n    return {'status': 'unknown'}\n")
        result,summary=run_batch_cli(workspace,"import_timeout","--timeout-seconds","0.2")
        self.assertEqual(result.returncode,1);self.assertEqual(summary["state"],"timeout")
        self.assertTrue(summary["counts"]["not_run"]);self.assertFalse(summary["passed"])
        result,summary=run_batch_cli(workspace,"bad_timeout","--timeout-seconds","-1")
        self.assertEqual(summary["state"],"incomplete");self.assertIn("ValueError",summary["error_types"])
        self.assertIsNone(summary["planned_checks"])
        submit=workspace/"outputs/submission/submit.json";submit.write_text('{bad')
        result,summary=run_batch_cli(workspace,"bad_setup")
        self.assertEqual(summary["state"],"incomplete");self.assertEqual(summary["counts"]["error"],1)

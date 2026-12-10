from test_tool_pool import tool_contract, critic_contract
"""v4 behavior with real CPU workers and mocked provider/simulator transports."""
import io
import json
import subprocess
import threading
import time
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

import numpy as np

from test_tool_pool import work, PYTHON, write_program, packet_material
from test_current_protocol import indexed, PREPARE, CRITIC
from policies.ours.tool_pool.agent import Stages
from policies.ours.tool_pool.config import DEFAULTS
from policies.ours.tool_pool.context_index import ordered_entries, write_contexts
from policies.ours.tool_pool.preparation import prepare, load_prepared
from policies.ours.tool_pool.storage import identity, publish, read_json
from policies.ours.tool_pool.sandbox import IsolatedCalls
from robolab.benchmark.stage_tools import StageTools


def setup_stage(root=None, count=16):
    root = root or work()
    contexts = []
    for i in range(count):
        contexts.append(dict(context=dict(capture_id=f"capture_{i}", operation="observe", args=[], kwargs={},
            observation=dict(value=i)), seed=1, execution_id="exec", capture_id=f"capture_{i}",
            source={}, outcome="success" if i % 2 else "failure", program=f"p{i % 4}"))
    index = indexed(root, contexts)
    stage = "outer_01/analysis"
    workspace = root / "ours/tasks/task/stages" / stage / "workspace"
    for name in ("inputs", "outputs/submission", "evidence"):
        (workspace / name).mkdir(parents=True, exist_ok=True)
    cfg = dict(role="A12", workspace=str(workspace), root=str(root / "prepare"),
        stage=stage, direction_stage="outer_01/perception", q="perception", source_index=str(index.path),
        source_identity=index.digest, sampling_seed=0, object_store=str(root / "ours/library/objects"),
        python=PYTHON, execution_seconds=10, operation_aliases={})
    draft = workspace / "outputs/submission"
    (draft / "target.json").write_text('{"input_schema": {}, "input_description": "Dimensionless fixture: no physical frame, missing/null/empty/negative as permitted by schema.", "output_description": "Test value; no pose.", "output_handling": {"normal": "Consume value", "rejection": null}, "objective": "estimate", "context_operations": ["observe"], "output_schema": {"normal": {}, "rejection": null}}')
    (draft / "prepare_inputs.py").write_text(PREPARE)
    return root, cfg, workspace, index


def host_fixture(cfg, workspace):
    """Wrap the existing primitive preparation fixture in the v5 problem envelope."""
    sub=Path(workspace)/"outputs/submission"
    sub.mkdir(parents=True,exist_ok=True)
    publish(sub/"problems.json",dict(problems=[dict(id="p01",Q="perception",
        problem="Estimate public value",use_plan="Consume observed value in next control action")]))
    folder=sub/"problems/p01";folder.mkdir(parents=True,exist_ok=True)
    (folder/"target.json").write_text('{"input_schema": {}, "input_description": "Dimensionless fixture: no physical frame, missing/null/empty/negative as permitted by schema.", "output_description": "Test value; no pose.", "output_handling": {"normal": "Consume value", "rejection": null}, "objective": "estimate", "context_operations": ["observe"], "output_schema": {"normal": {}, "rejection": null}}')
    (folder/"prepare_inputs.py").write_text(PREPARE)
    return dict(cfg,formal_tools={},selections={})


class DemandSampler(unittest.TestCase):
    def selected(self, rows, valid=lambda row: True):
        result, attempted = [], []
        generator = ordered_entries(rows, sampling_seed=7, stage="stage")
        row = next(generator, None)
        while row:
            attempted.append(row)
            ok = valid(row)
            if ok:
                result.append(row)
            try:
                row = generator.send(ok)
            except StopIteration:
                row = None
        return result, attempted

    def test_reproducible_balanced_program_rotation_and_stop(self):
        rows = [dict(entry_id=str(i), seed=s, outcome=outcome, program=p)
                for s in (1, 2) for outcome in ("failure", "success") for p in ("p1", "p2") for i in range(20)]
        # Stable identities include seed/outcome/program, as the real index does.
        for row in rows:
            row["entry_id"] = identity(row)
        selected, tried = self.selected(rows)
        reversed_selection, _ = self.selected(list(reversed(rows)))
        self.assertEqual(selected, reversed_selection)
        self.assertEqual(len(tried), 8)
        for seed in (1, 2):
            chosen = [r for r in selected if r["seed"] == seed]
            self.assertEqual([r["outcome"] for r in chosen], ["failure", "success", "failure", "success"])
            for label in ("failure", "success"):
                self.assertEqual({r["program"] for r in chosen if r["outcome"] == label}, {"p1", "p2"})

    def test_exhaustion_invalid_candidates_and_empty(self):
        rows = [dict(entry_id=str(i), seed=1, outcome="failure" if i == 0 else "success", program="p") for i in range(8)]
        chosen, attempted = self.selected(rows, lambda r: r["entry_id"] != "0")
        self.assertEqual(len(chosen), 4)
        self.assertEqual(len(attempted), 5)
        self.assertEqual(len(self.selected(rows[:2])[0]), 2)
        self.assertEqual(self.selected([]), ([], []))

    def test_index_seek_integrity_duplicate_and_conflict(self):
        root, cfg, workspace, index = setup_stage(count=2)
        row = index.entries[0]
        self.assertEqual(index.load(row)["capture_id"], row["capture_id"])
        file = Path(row["data_file"]); file.chmod(0o644)
        data = file.read_bytes();file.write_bytes(data.replace(b'"value":0', b'"value":9'))
        with self.assertRaisesRegex(RuntimeError, "checksum"):
            index.load(row)
        same = dict(capture_id="x", operation="observe", observation={})
        self.assertEqual(len(write_contexts(root/"dup", [same, same])["entries"]), 1)
        with self.assertRaisesRegex(RuntimeError, "conflicting"):
            write_contexts(root/"conflict", [same, dict(same, observation={"x":1})])


class A12Preparation(unittest.TestCase):
    def test_idempotence_freeze_and_no_second_preparation(self):
        root, cfg, workspace, index = setup_stage()
        with patch.object(IsolatedCalls, "execute", wraps=IsolatedCalls(root/"runner", python=PYTHON).execute) as execute:
            first = prepare(cfg, workspace, None)
            self.assertEqual(first["case_count"], 4)
            self.assertEqual(execute.call_count, 4)
            self.assertEqual(prepare(cfg, workspace, None), first)
            self.assertEqual(execute.call_count, 4)
            self.assertTrue((workspace / first["index_path"]).is_file())
            self.assertTrue((workspace / "inputs/prepared_bundle.json").is_file())
            current, cases, version = load_prepared(cfg, workspace/"outputs/submission")
            self.assertEqual(version, first["preparation_version"])
            (workspace/"outputs/submission/prepare_inputs.py").write_text(PREPARE + "# changed\n")
            with self.assertRaisesRegex(ValueError, "frozen"):
                prepare(cfg, workspace, None)
            with self.assertRaisesRegex(ValueError, "differs"):
                load_prepared(cfg, workspace/"outputs/submission")

    def test_interruption_resumes_saved_progress_and_order(self):
        root, cfg, workspace, index = setup_stage()
        actual = IsolatedCalls(root/"runner", python=PYTHON)
        execute = actual.execute
        invocations = []
        def interrupted(mode, code, request):
            invocations.append(request)
            if len(invocations) == 3:
                raise InterruptedError("disconnect")
            return execute(mode, code, request)
        with patch.object(IsolatedCalls, "execute", side_effect=interrupted):
            with self.assertRaises(InterruptedError):
                prepare(cfg, workspace, None)
        with patch.object(IsolatedCalls, "execute", wraps=actual.execute) as resumed:
            result = prepare(cfg, workspace, None)
            self.assertEqual(resumed.call_count, 2)
        self.assertEqual(result["case_count"], 4)
        with patch.object(IsolatedCalls, "execute", side_effect=AssertionError("rerun")):
            self.assertEqual(prepare(cfg, workspace, None), result)

    def test_error_categories_no_input_and_explicit_retry(self):
        root, cfg, workspace, index = setup_stage(count=2)
        file = workspace/"outputs/submission/prepare_inputs.py"
        file.write_text('from ours_public_api import InputUnavailable\ndef prepare_inputs(c): raise InputUnavailable("missing")\n')
        result = prepare(cfg, workspace, None)
        self.assertEqual(result["case_count"], 0)
        self.assertEqual(result["exclusion_counts"], {"input_unavailable":2})
        self.assertFalse((Path(cfg["root"])/"prepared.json").exists())
        file.write_text('def prepare_inputs(c): raise ValueError("bug")\n')
        with self.assertRaisesRegex(ValueError,"preparer execution error.*bug"):
            prepare(cfg, workspace, None)
        self.assertFalse((Path(cfg["root"])/"prepared.json").exists())
        file.write_text(PREPARE)
        self.assertEqual(prepare(cfg, workspace, None)["case_count"], 2)

    def test_helper_revision_changes_cache_and_cannot_reuse_frozen_preparation(self):
        root,cfg,workspace,index=setup_stage(count=1)
        prepare(cfg,workspace,None)
        with patch.object(IsolatedCalls,"semantic_identity",return_value="new-helper-version"):
            with self.assertRaisesRegex(ValueError,"frozen"):
                prepare(cfg,workspace,None)
            with self.assertRaisesRegex(RuntimeError,"helpers version"):
                load_prepared(cfg,workspace/"outputs/submission")
        calls=IsolatedCalls(root/"cache-probe",python=PYTHON)
        code='def run(inputs): return {"ok": True}\n'
        original=calls.execute("tool",code,dict(inputs={}))
        with patch.object(IsolatedCalls,"semantic_identity",return_value="new-helper-version"):
            changed=calls.execute("tool",code,dict(inputs={}))
            self.assertEqual({k:changed[k] for k in ("status","output")},{k:original[k] for k in ("status","output")})
        self.assertEqual(len(list((root/"cache-probe/jobs").glob("*/result.json"))),2)

    def test_timeout_cancel_cleans_actual_prepare_process(self):
        root, cfg, workspace, index = setup_stage(count=1)
        (workspace/"outputs/submission/prepare_inputs.py").write_text('import time\ndef prepare_inputs(c): time.sleep(60); return {}\n')
        stop = threading.Event()
        timer = threading.Timer(.7, stop.set); timer.start()
        try:
            with self.assertRaises(InterruptedError):
                prepare(cfg, workspace, stop)
        finally:
            timer.join()
        receipts = list((Path(cfg["root"])/"offline/jobs").glob("*/result.json"))
        self.assertTrue(receipts)
        self.assertTrue(all(read_json(path)["process_tree_stopped"] for path in receipts))
        cfg["root"] = str(root/"timeout");cfg["execution_seconds"] = 1
        with self.assertRaisesRegex(ValueError,"preparer execution error.*budget exhausted"):
            prepare(cfg, workspace, None)
        self.assertTrue(all(read_json(path)["process_tree_stopped"] for path in (Path(cfg["root"])/"offline/jobs").glob("*/result.json")))

    def test_capability_rejects_paths_and_other_roles_and_preserves_bash_permissions(self):
        root, cfg, workspace, index = setup_stage(count=1)
        cfg=host_fixture(cfg,workspace)
        tools = StageTools(workspace, cfg)
        with self.assertRaisesRegex(ValueError, "no paths"):
            tools.execute("prepare_cases", {"command":"cat /etc/passwd"})
        self.assertFalse(StageTools(workspace, dict(cfg,role="A3")).handles("prepare_cases"))
        from robolab.benchmark.workspace_tools import execute_workspace_tool
        first = json.loads(tools.execute("prepare_cases", {"problem_id":"p01"}))
        result = json.loads(execute_workspace_tool(workspace,"read_file",json.dumps(dict(path=first["index_path"]))))
        self.assertTrue(result["ok"])
        denied = json.loads(execute_workspace_tool(workspace,"read_file",json.dumps(dict(path=str(index.path)))))
        self.assertFalse(denied["ok"])


class ProviderFlows(unittest.TestCase):
    def test_a12_reconnect_keeps_prepared_version_workspace_and_remaining_budget(self):
        root,cfg,_,index=setup_stage(count=1)
        stages=Stages(root/"reconnect-task",{},3000,None)
        cfg=dict(cfg,workspace=str(stages.root/"stages"/cfg["stage"]/"workspace"))
        cfg=host_fixture(cfg,cfg["workspace"])
        now=[100.];records=[]
        def backend(job,*,workspace,budget,purpose,conversation,host_tools,**kwargs):
            budget.clock=lambda:now[0]
            turn=stages.backend.conversation_turn(conversation,job)
            remaining=budget.snapshot()["remaining_seconds"]
            budget.reserve(job,input_hash=job,purpose=purpose);budget.start(job)
            sub=workspace/"outputs/submission"
            if purpose=="business":
                (sub/"target.json").write_text('{"input_schema": {}, "input_description": "Dimensionless fixture: no physical frame, missing/null/empty/negative as permitted by schema.", "output_description": "Test value; no pose.", "output_handling": {"normal": "Consume value", "rejection": null}, "objective": "estimate", "context_operations": ["observe"], "output_schema": {"normal": {}, "rejection": null}}')
                (sub/"prepare_inputs.py").write_text(PREPARE)
            result=json.loads(StageTools(workspace,host_tools).execute("prepare_cases",{"problem_id":"p01"}))
            records.append((str(workspace),remaining,result["preparation_version"],purpose))
            now[0]+=5
            budget.finish(job,stopped_at=now[0],process_tree_stopped=True)
            if purpose=="business":
                publish(Path(turn["conversation_root"])/"native_thread.json",dict(session_id="original-thread"))
                publish(stages.backend.root/"calls"/identity(job)/"response.json",dict(payload=dict(session_id="original-thread")))
                return dict(process_stop_cause="worker_error",process_tree_stopped=True,
                    model_response=dict(payload=dict(terminal_reason="api_error",session_id="original-thread")))
            self.assertEqual(turn["session_id"],"original-thread")
            (sub/"critic.json").write_text('{"metrics":[]}');(sub/"critic.py").write_text(CRITIC)
            return dict(process_stop_cause="returned",process_tree_stopped=True)
        with patch.object(stages.backend,"run",side_effect=backend):
            stages.run(cfg["stage"],"A12",{},host_tools=cfg)
        self.assertEqual([r[1] for r in records],[3000,2995])
        self.assertEqual(records[0][0],records[1][0]);self.assertEqual(records[0][2],records[1][2])
        self.assertEqual([r[3] for r in records],["business","infrastructure_recovery"])

    def test_codex_one_native_turn_prepares_then_continues_critic(self):
        from robolab.benchmark.codex_runtime import run_codex_task
        root, cfg, workspace, index = setup_stage(count=1)
        cfg=host_fixture(cfg,workspace)
        from policies.ours.tool_pool.views import task_packet
        publish(workspace/'inputs/task_packet.json',task_packet(cfg['stage'],'A12',{}, {},packet_material('A12')))
        seen = []
        def native(**kwargs):
            seen.append(kwargs["session_id"])
            names = {t["name"] for t in kwargs["dynamic_tools"]}
            self.assertIn("prepare_cases", names)
            self.assertIn("packet_read", names)
            page=json.loads(kwargs['tool_handler']('packet_read',json.dumps({'sections':['context_catalog']})))
            self.assertEqual(page['records'][0]['value']['sections']['context_catalog']['value']['entry_count'],1)
            result = json.loads(kwargs["tool_handler"]("prepare_cases", '{"problem_id":"p01"}'))
            loaded = json.loads(kwargs["tool_handler"]("read_file", json.dumps(dict(path=result["index_path"]))))
            self.assertTrue(loaded["ok"])
            (workspace/"outputs/submission/critic.py").write_text(CRITIC)
            return 0, dict(session_id="native-thread", usage_unknown=False,native_turn_state="ended",terminal_reason="completed")
        with patch("robolab.benchmark.codex_runtime.run_codex_cli_agent", side_effect=native):
            rc, result = run_codex_task(model_config=dict(max_tokens=100,executable="unused"), prompt="A12",
                model="mock",reasoning_effort="low",workspace=workspace,role_root=root/"conversation",turn=1,
                session_id="placeholder",response_path=root/"response.json",log_path=root/"runtime.log",environment={},
                request_policy=dict(time_budget=dict(stage_seconds=30),deadline_at=time.time()+30),host_tools=cfg)
        self.assertEqual(rc, 0, result)
        self.assertEqual(seen, [None])
        self.assertEqual([r["name"] for r in result["tool_calls"]], ["packet_read","prepare_cases","read_file"])

    def test_harness_one_driver_prepares_then_reads_new_bundle(self):
        from robolab.benchmark.deepseek_harness_agent import run_deepseek_harness_agent
        root, cfg, workspace, index = setup_stage(count=1)
        cfg=host_fixture(cfg,workspace)
        from policies.ours.tool_pool.views import task_packet
        publish(workspace/'inputs/task_packet.json',task_packet(cfg['stage'],'A12',{}, {},packet_material('A12')))
        native = MagicMock(tools=[], sections=[], cleanup_history=[])
        def read(name, args, **kwargs):
            self.assertTrue((workspace/"inputs/prepared/p01/bundle.json").is_file())
            (workspace/"outputs/submission/critic.py").write_text(CRITIC)
            return json.dumps(dict(ok=True))
        native.execute.side_effect = read
        messages = [dict(type="tool",id="catalog",name="packet_read",arguments={"sections":["context_catalog"]}),dict(type="tool",id="prepare",name="prepare_cases",arguments={"problem_id":"p01"}),
                    dict(type="tool",id="read",name="read",arguments={"file_path":"inputs/prepared/p01/bundle.json"}),
                    dict(type="final",payload=dict(is_error=False,terminal_reason="completed",result="critic saved"))]
        child = MagicMock(stdout=io.StringIO("\n".join(json.dumps(m) for m in messages)+"\n"),stdin=io.StringIO())
        child.wait.return_value=0;child.poll.return_value=0
        real_popen = subprocess.Popen
        def popen(argv,*args,**kwargs):
            return child if argv[0] == "mock" else real_popen(argv,*args,**kwargs)
        with patch("robolab.benchmark.deepseek_harness_agent.runtime_paths",return_value=(Path("mock"),root)), \
             patch("robolab.benchmark.deepseek_harness_agent.NativeTools",return_value=native), \
             patch("robolab.benchmark.deepseek_harness_agent.subprocess.Popen",side_effect=popen), \
             patch("robolab.benchmark.deepseek_harness_agent._record_child_cleanup"):
            rc, result = run_deepseek_harness_agent(prompt="A12",model="mock",reasoning_effort="low",workspace=workspace,
                role_root=root/"conversation",turn=1,session_id="one-session",timeout_seconds=None,
                response_path=root/"response.json",log_path=root/"runtime.log",environment={"OPENAI_BASE_URL":"http://mock"},
                host_tools=cfg,request_policy=dict(time_budget=dict(stage_seconds=30),deadline_at=time.time()+30))
        self.assertEqual(rc,0,result)
        self.assertEqual(result["session_id"],"one-session")
        self.assertEqual(native.execute.call_count,1)
        sent=[json.loads(line) for line in child.stdin.getvalue().splitlines()]
        self.assertTrue(any('packet_read' in json.dumps(message) for message in sent))
        self.assertTrue(any('entry_count' in json.dumps(message) for message in sent))
        native.stop_jobs.assert_called_once()

    def test_native_mount_refresh_waits_for_background_jobs(self):
        from robolab.benchmark.harness_native_tools import NativeTools
        native = NativeTools.__new__(NativeTools)
        native.lock=threading.Lock();native.closed=False;native.workspace=work();native.signature="old"
        native._request=MagicMock(side_effect=[{"active":True},{"active":False},{"result":{"ok":True}}])
        native._stop=MagicMock();native._start=MagicMock()
        with patch("robolab.benchmark.harness_native_tools._bindings",return_value="new"):
            self.assertFalse(json.loads(native.execute("read",{}))["ok"])
            native._start.assert_not_called()
            self.assertTrue(json.loads(native.execute("read",{}))["ok"])
            native._stop.assert_called_once();native._start.assert_called_once()

    def test_stages_one_business_budget_and_a12_session_identity(self):
        root, cfg, workspace, index = setup_stage(count=1)
        task = workspace.parents[3]
        # Use a new workspace for the real stage issuer (no pre-issued files).
        stages=Stages(root/"stage-task",{},3000,None)
        cfg=dict(cfg,workspace=str(stages.root/"stages"/cfg["stage"]/"workspace"))
        cfg=host_fixture(cfg,cfg["workspace"])
        calls=[]
        def backend(job,*,workspace,budget,purpose,conversation,host_tools,**kwargs):
            calls.append((job,str(budget.path),purpose,conversation))
            budget.reserve(job,input_hash=job,purpose=purpose);budget.start(job)
            sub=workspace/"outputs/submission"
            (sub/"target.json").write_text('{"input_schema": {}, "input_description": "Dimensionless fixture: no physical frame, missing/null/empty/negative as permitted by schema.", "output_description": "Test value; no pose.", "output_handling": {"normal": "Consume value", "rejection": null}, "objective": "estimate", "context_operations": ["observe"], "output_schema": {"normal": {}, "rejection": null}}')
            (sub/"prepare_inputs.py").write_text(PREPARE)
            result=json.loads(StageTools(workspace,host_tools).execute("prepare_cases",{"problem_id":"p01"}))
            self.assertEqual(result["case_count"],1)
            (sub/"critic.json").write_text('{"metrics":[]}');(sub/"critic.py").write_text(CRITIC)
            budget.finish(job,stopped_at=time.time(),process_tree_stopped=True)
            return dict(process_stop_cause="returned",process_tree_stopped=True)
        with patch.object(stages.backend,"run",side_effect=backend):
            stages.run(cfg["stage"],"A12",{},host_tools=cfg)
            stages.run(cfg["stage"],"A12",{},host_tools=cfg)
        self.assertEqual(len(calls),1)
        budget=read_json(Path(calls[0][1]))
        self.assertEqual(len(budget["jobs"]),1)
        self.assertFalse(list((Path(cfg["root"])/"offline").rglob("budget.json")))
        self.assertEqual(calls[0][2:],("business",cfg["stage"]))


class NumericalHelpers(unittest.TestCase):
    def test_shapes_units_invalid_and_shared_output_measurements(self):
        from policies.ours.tool_pool.critic_math import distance3, orientation_error_xyzw, axial_transverse, boundary_distance
        self.assertEqual(distance3([0,0,0],[3,4,0]),5)
        self.assertAlmostEqual(orientation_error_xyzw([0,0,0,1],[0,0,0,-1]),0)
        self.assertEqual(axial_transverse([2,3,0],[0,0,0],[1,0,0]),(2,3))
        self.assertEqual(boundary_distance([.5,.5,.5],[[0,0,0],[1,1,1]]),-.5)
        for value in ([1,2], [0,0,float("nan")]):
            with self.assertRaises(ValueError):distance3(value,[0,0,0])


class BatchAndHandoff(unittest.TestCase):
    def test_self_test_reaps_detached_children_after_call(self):
        from test_a12_critic_self_test import A12CriticSelfTest, CRITIC as FIXTURE_CRITIC
        import re
        test=A12CriticSelfTest()
        code=FIXTURE_CRITIC.replace('    if output.get("raise"):', '''    import subprocess,sys
    child=subprocess.Popen([sys.executable,"-c","import time;time.sleep(60)"],start_new_session=True)
    print("OWNED_CHILD",child.pid,flush=True)
    if output.get("raise"):''')
        workspace,*_=test.package(code=code)
        (workspace/"outputs/fixture.jsonl").write_text('{"case_ref":"case_01","output":{"score":0}}\n')
        result,summary=test.run_cli(workspace,["--out","outputs/self_test/child"])
        self.assertEqual(result.returncode,0,result.stderr)
        logs="".join(p.read_text() for p in (workspace/"outputs/self_test/child").rglob("stdout.log"))
        pids=re.findall(r"OWNED_CHILD (\d+)",logs)
        self.assertEqual(len(pids),9)
        from robolab.benchmark.process_job import _process_identity
        for pid in pids:self.assertIsNone(_process_identity(int(pid)))

    def test_three_candidates_two_rounds_original_top1_keeps_transitive_dependencies(self):
        from policies.ours.tool_pool.pool import Pool
        from policies.ours.tool_pool.search import ProblemSearch
        from policies.ours.tool_pool.services import TaskServices
        from policies.ours.tool_pool.delivery import normalize_critic
        from policies.ours.tool_pool.reference_bindings import reference_catalog
        root=work();pool=Pool(root/"library",[])
        service=SimpleNamespace(root=root/"task",shared=root/"library",pool=pool,seed=0,method=dict(DEFAULTS),
            calls=IsolatedCalls(root/"offline",python=PYTHON),formal=pool.load(pool.initial),manifest=dict(public_api=[],dependency_lock_hash="fixture"))
        service.dependency_files=lambda ids:TaskServices.dependency_files(service,ids)
        service.offline_bindings=lambda ids,context:TaskServices.offline_bindings(service,ids,context)
        service.outer=1
        direction=ProblemSearch(service,1,dict(id="p01",Q="perception",use_plan="consume value"),{}, {},[],{})
        direction.target=dict(Q=["perception"])
        direction.case_plan=[dict(case_id="case",seed=1,evaluation_status="quality",reason="fixture")]
        direction.prepare=PREPARE;direction.contract=tool_contract(dict(output_schema={"normal":{},"rejection":None},Q=["perception"],primary_Q="perception",local_goals=[],primary_goal_ids=[]))
        direction.critic=normalize_critic(critic_contract({}),reference_catalog(),"perception")
        direction.critic_code=CRITIC;direction.epoch="fixed-epoch"
        direction.cases=[dict(case_id="case",seed=1,inputs={"value":1},context={},source={},refs={},capture_id="capture",execution_id="e")]
        for inner in (1,2):
            draft=root/f"inner{inner}";draft.mkdir()
            names=[f"c{i}" for i in range(1,4)];publish(draft/"submit.json",dict(candidates=names))
            for i,name in enumerate(names,1):
                folder=draft/name;folder.mkdir();publish(folder/"card.json",{})
                source=(f'def run(inputs): return {{"value":{i}}}\n' if inner==1 else
                        'from tool_round_01_tool_03 import run as previous\n'+
                        f'def run(inputs): return {{"value":previous(inputs)["value"]+{i*10}}}\n')
                (folder/"tool.py").write_text(source)
            direction.propose(draft,inner);direction.score_all();direction.champion=direction.ranked()[0]
        self.assertEqual(len(direction.versions),6)
        original=direction.ranked();handoff=direction.final()
        self.assertEqual(list(handoff),original[:1])
        winner=original[0]
        self.assertEqual(direction.result_rows[winner][0]["score"],33)
        dependencies=service.dependency_files(pool.artifact(winner)["implementation"]["public_dependencies"])
        self.assertEqual(len(dependencies),1)
        self.assertIn('"value":3',next(iter(dependencies.values())))


    def test_five_distinct_valid_programs_and_usage_counts_do_not_infer_calls(self):
        from policies.ours.tool_pool.services import TaskServices
        from policies.ours.tool_pool.pool import Pool
        from policies.ours.tool_pool.builder import Builder
        from policies.ours.tool_pool.summaries import tool_usage
        root=work();pool=Pool(root/"library",[])
        service=TaskServices.__new__(TaskServices)
        service.builder=Builder(root,pool,dict(public_api=[],dependency_lock_hash="lock"))
        service.root=root;service.outer=1
        draft=root/"draft";draft.mkdir()
        for n in range(5):
            folder=draft/f"p{n}";folder.mkdir()
            # p1 duplicates p0; p2 is invalid. Both must leave room for five valid programs.
            code='def run_task(public,tools): pass\n' if n==0 else 'invalid (' if n==2 else f'def run_task(public,tools): return {n}\n'
            write_program((folder/"policy.py").parent, code, aliases=[])
        programs,errors=service._build_programs(draft,{}, {})
        self.assertEqual(len(programs),4)
        self.assertIn("p2",errors)
        wave=dict(rows=[dict(program_id="p",execution_id="e",seed=1,task_outcome="failure",calls=[dict(version="used",status="returned",invocation_id="call")],
            effects=[dict(goal_kind="output_quality",reason_code="criterion_observed",checker_id="quality",status="pass",subjects=["call"])])])
        [usage]=tool_usage([wave,wave],{"p":dict(registry=dict(tools={"unused":{},"used":{}}))})
        self.assertEqual(usage["allowed_tools"],["unused","used"])
        self.assertNotIn("unused",usage["runtime"]["actual_calls"])
        self.assertEqual(usage["runtime"]["actual_calls"]["used"]["count"],1)
        self.assertEqual(next(iter(usage["output_quality"].values()))["count"],1)
        wave["rows"][0]["effects"]=[dict(goal_kind="output_quality",reason_code="criterion_observed",checker_id="quality",goal_id=goal,status="pass",subjects=["call"]) for goal in ("first","second")]
        [usage]=tool_usage([wave],{"p":dict(registry=dict(tools={"used":{}},api={"public.read":"read"}))})
        self.assertEqual(usage["public_api"],["public.read"])
        self.assertEqual(len(usage["output_quality"]),2)
        self.assertTrue(all(check["count"]==1 for check in usage["output_quality"].values()))



class PreparationDiagnostics(unittest.TestCase):
    def test_diagnostics_are_outside_frozen_inputs_and_case_identity(self):
        root,cfg,workspace,index=setup_stage(count=2)
        first=prepare(cfg,workspace,None)
        diagnostics=first['diagnostics']
        self.assertEqual(diagnostics['filtered_context_count'],2)
        self.assertGreaterEqual(diagnostics['elapsed_seconds'],0)
        self.assertGreater(diagnostics['isolated_call_count'],0)
        self.assertGreater(diagnostics['isolated_wall_seconds'],0)
        frozen=read_json(Path(cfg['root'])/'prepared.json')
        self.assertNotIn('diagnostics',frozen['request'])
        result=read_json(frozen['result'])
        self.assertNotIn('diagnostics',result)
        second=work();(second/'outputs/submission').mkdir(parents=True)
        (second/'outputs/submission/target.json').write_bytes((workspace/'outputs/submission/target.json').read_bytes())
        (second/'outputs/submission/prepare_inputs.py').write_bytes((workspace/'outputs/submission/prepare_inputs.py').read_bytes())
        other=dict(cfg,root=str(second/'prepare'))
        prepare(other,second,None)
        again=read_json(read_json(second/'prepare/prepared.json')['result'])
        self.assertEqual(result['cases'],again['cases'])

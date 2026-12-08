from test_tool_pool import diagnostic_runtime
"""Retained data, pricing and native-boundary regressions after protocol simplification."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
import numpy as np
from policies.ours.runtime import encode, restore_public
from policies.ours.tool_pool.agent import Stages
from policies.ours.tool_pool.execution import EXECUTION_FIELDS, ExecutionCache, execution_key
from policies.ours.tool_pool.facts import resolve
from policies.ours.tool_pool.sandbox import IsolatedCalls
from policies.ours.tool_pool.services import TaskServices
from policies.ours.tool_pool.native import sha_file
from policies.ours.tool_pool.monitor import Monitor
from policies.ours.tool_pool.storage import identity, publish, read_json
from test_tool_pool import PYTHON, work, sealed_bundle, stopped_attempt, trace_row
from test_tool_pool import work, PYTHON, sealed_bundle, stopped_attempt, trace_row
from unittest.mock import MagicMock, patch
import hashlib
import subprocess
import unittest


class DataBoundaries(TestCase):
    def test_large_output_and_exiting_tool_remain_case_errors(self):
        calls=IsolatedCalls(work()/'offline',python=PYTHON)
        large=calls.execute('tool', 'def run(inputs): return "x"*(34*1024*1024)\n',dict(inputs={}))
        self.assertEqual(large['status'],'resource_limit')
        stopped=calls.execute('tool','import os\ndef run(inputs): os._exit(9)\n',dict(inputs={}))
        self.assertEqual(stopped['status'],'error')

    def test_numerical_worker_uses_one_cpu_and_reports_submitted_native_faults(self):
        calls = IsolatedCalls(work() / "offline", python=PYTHON)
        packet = {"inputs": {}}
        code = ("import os\nfrom scipy.optimize import linprog\n"
                "def run(inputs):\n"
                "    result = linprog([1.], bounds=[(1., 2.)], method='highs')\n"
                "    return [len(os.sched_getaffinity(0)), result.fun]\n")
        response = calls.execute("tool", code, packet)
        self.assertEqual(response["status"], "ok")
        self.assertEqual(restore_public(response["output"]), [1, 1.0])
        response = calls.execute("tool", "import os\ndef run(inputs):\n    os.abort()\n", packet)
        self.assertEqual(response["status"], "error")
        self.assertIn("native fault in submitted code", response["error"])

    def test_shared_object_reuses_immutable_replicas_after_inode_link_limit(self):
        import errno
        import os
        from concurrent.futures import ThreadPoolExecutor
        from threading import Lock
        from policies.ours.tool_pool.views import link_object, store_object

        root = work()
        store = root / "objects"
        primary = store_object(store, b"same archived bytes")
        primary_inode = primary.stat().st_ino
        outputs = [root / "views" / str(i) for i in range(12)]
        real_link = os.link
        lock = Lock()

        def capped_link(source, destination):
            with lock:
                if Path(destination).parent == outputs[0].parent and Path(source).stat().st_nlink >= 4:
                    raise OSError(errno.EMLINK, "inode link limit")
                real_link(source, destination)

        with patch("os.link", side_effect=capped_link), ThreadPoolExecutor(max_workers=4) as writers:
            list(writers.map(lambda dst: link_object(store, dst, primary), outputs))
            inodes = [p.stat().st_ino for p in outputs]
            list(writers.map(lambda dst: link_object(store, dst, primary), outputs))
            self.assertEqual(inodes, [p.stat().st_ino for p in outputs])
            altered = root / "views/conflict"
            altered.write_bytes(b"different")
            with self.assertRaisesRegex(RuntimeError, "identity changed"):
                link_object(store, altered, primary)
        self.assertEqual(primary.stat().st_ino, primary_inode)
        self.assertTrue(all(not p.is_symlink() and p.read_bytes() == primary.read_bytes() for p in outputs))
        self.assertLess(len(set(inodes)), len(outputs))
        replicas = {p.stat().st_ino for p in (root / "link_replicas" / primary.name).iterdir()}
        self.assertEqual(set(inodes), replicas | {primary_inode})

    def test_resumed_turn_keeps_known_tokens_when_a_response_stream_disconnects(self):
        from robolab.benchmark.codex_cli_agent import _CodexAppServerSession

        notice = {"codexErrorInfo": {"responseStreamDisconnected": {"httpStatusCode": 200}}}
        def event(method, turn_id, **kwargs):
            return {"method": method, "params": {"threadId": "thread", "turnId": turn_id, **kwargs}}

        for interrupted, failed in ((False, False), (True, False), (False, True)):
            with self.subTest(interrupted=interrupted, failed=failed):
                session = _CodexAppServerSession.__new__(_CodexAppServerSession)
                session.thread_id, session.model, session.reasoning_effort = "thread", "fixture", "low"
                session.private_home = session.workspace = work()
                session._stderr_lines = []
                session._usage_baseline_known = True
                session._usage_totals = {"inputTokens": 10, "outputTokens": 1, "reasoningOutputTokens": 0}
                messages = [event("error", "previous", error=notice, willRetry=True)]
                if interrupted:
                    messages.append(event("error", "current", error=notice, willRetry=True))
                messages.extend([
                    event("thread/tokenUsage/updated", "current", tokenUsage={
                        "total": {"inputTokens": 22, "outputTokens": 5, "reasoningOutputTokens": 1}}),
                    event("thread/tokenUsage/updated", "previous", tokenUsage={
                        "total": {"inputTokens": 10, "outputTokens": 1, "reasoningOutputTokens": 0}}),
                    event("turn/completed", "current", turn={"id": "current",
                        "status": "failed" if failed else "completed", "error": notice if failed else None}),
                ])
                with patch.object(session, "_request", return_value={"turn": {"id": "current"}}), \
                        patch.object(session, "_read_line", side_effect=messages):
                    result = session.turn("fixture", timeout=30)
                self.assertEqual(result["usage_known"], {"input_tokens": 12, "output_tokens": 4, "thinking_tokens": 1})
                self.assertEqual(result["usage_reported"], not (interrupted or failed))
                self.assertEqual(result["shutdown"]["response_stream_disconnected"], interrupted or failed)
                if not failed:
                    self.assertEqual(result["terminal_status"], "completed")

    def test_provider_response_ids_follow_native_turns_and_exclude_tool_events(self):
        from robolab.benchmark.codex_cli_agent import _provider_response_ids

        home = work()
        sessions = home / "sessions/2026/11/24"
        sessions.mkdir(parents=True)
        events = [
            {"type": "response_item", "payload": {"id": "call_7", "turn_id": "current"}},
            {"type": "token_usage_record", "payload": {"turn_id": "old", "response_id": "old-response"}},
            {"type": "token_usage_record", "payload": {"turn_id": "current", "response_id": "first"}},
            {"type": "token_usage_record", "payload": {"turn_id": "retry", "response_id": "second"}},
        ]
        path = sessions / "rollout-2026-11-24-thread.jsonl"
        path.write_text("".join(json.dumps(e) + "\n" for e in events + events[-1:]) + '{"type":"token_usage_record"')
        (sessions / "rollout-2026-11-24-other.jsonl").write_text(json.dumps({
            "type": "token_usage_record", "payload": {"turn_id": "current", "response_id": "unrelated"},
        }) + "\n")
        self.assertEqual(_provider_response_ids(home, "thread", {"current", "retry"}), ["first", "second"])

    def test_declared_native_dependencies_replay_only_same_capture_and_arguments(self):
        root = work()
        service = TaskServices.__new__(TaskServices)
        service.manifest = {"public_api": [{"tool_id": "read@1", "name": "get_object_pose"},
                                           {"tool_id": "act@1", "name": "open_gripper"}]}
        service.pool = SimpleNamespace(artifact=lambda version: {"implementation": {"public_dependencies": ["read@1"]}})
        calls = IsolatedCalls(root / "offline", python=PYTHON)
        context = {"operation": "get_object_pose", "args": ["cabinet door"], "kwargs": {}, "observation": [1., 2., 3.]}
        deps = service.offline_bindings(["inner", "act@1"], context)
        code = "from tool_inner import run as locate\ndef run(inputs): return locate(inputs)\n"
        helper = {"tool_inner.py": "def run(inputs): return {'center':get_object_pose(inputs['target'])}\n"}
        request = dict(inputs={"target": "cabinet door"}, **deps)
        actual = calls.execute("tool", code, request, helper)
        self.assertEqual(restore_public(actual["output"]), {"center": [1., 2., 3.]})
        wrong = calls.execute("tool", code, dict(request, inputs={"target": "door handle"}), helper)
        self.assertEqual(wrong["status"], "input_unavailable")
        action = calls.execute("tool", "def run(inputs): open_gripper(); return {}\n", request, helper)
        self.assertEqual(action["status"], "input_unavailable")

    def test_public_geometry_keeps_numeric_fields_in_nested_inputs(self):
        box = {"__ours_type__": "oriented_box", "center": encode(np.ones(3)),
               "R": encode(np.eye(3)), "extent": encode(np.arange(3)), "color": encode(np.zeros(3))}
        context = {"observation": [None, None, None, encode(np.ones((4, 3))), box]}
        with patch.dict("sys.modules", {"open3d": None}):
            obs = restore_public(context)["observation"]
        np.testing.assert_array_equal(obs[4]["R"], np.eye(3))
        np.testing.assert_array_equal(obs[3], np.ones((4, 3)))

    def test_policy_entry_projects_reset_observation_inputs_and_native_returns(self):
        from unittest.mock import Mock
        from robolab.benchmark.policy_execution import PublicPolicyExecutionMixin, trial_monitor
        from policies.ours.tool_pool.monitor import Monitor

        raw = {"sensor": [1], "full_prompt": [{"content": "foreign instructions"}]}
        env = SimpleNamespace(_exec_globals={"INPUTS": raw}, _get_observation=lambda: raw,
                              _check_policy_execution=lambda: None, low_level_env=Mock(),
                              _apis={"api": SimpleNamespace(functions=lambda: {"read": lambda: raw})},
                              _policy_api_function=lambda fn: fn, _policy_process=Mock())
        monitor = Monitor(work(), {"registry": {"api": {"read@1": "read"}, "sites": [], "required_tool_sites": []}}, lambda *args: None)
        for active in (None, monitor):
            token = trial_monitor.set(active)
            try:
                PublicPolicyExecutionMixin._exec_user_code(env, "pass")
                _, obs, inputs, functions, *_ = env._policy_process.execute.call_args.args
                expected = {"sensor": [1]} if active else raw
                self.assertEqual((obs, inputs, functions["read"]()), (expected, expected, expected))
            finally:
                trial_monitor.reset(token)
        monitor.finish()
        self.assertNotIn("full_prompt", (monitor.root / "monitor.json").read_text())
        self.assertIn("full_prompt", raw)

    def test_archived_observation_strips_foreign_prompt_before_input_preparation(self):
        root = work()
        raw = {"head_camera": {"images": {"rgb": [1, 2, 3]}}, "full_prompt": [{"content": "foreign recipe"}]}
        monitor = root / "monitor.json"
        publish(monitor, {"contexts": [dict(capture_id="c", operation="initial_observation", observation=raw)]})
        trace = root / "trace.json"
        publish(trace, {"monitor_ref": str(monitor)})
        service = TaskServices.__new__(TaskServices)
        service.root, service.outer = root, 1
        row = trace_row(trace,monitor)
        index = service.contexts([{"rows": [row]}])
        [entry] = index
        case = index.load(entry)
        self.assertEqual(case["context"]["observation"], {"head_camera": raw["head_camera"]})
        self.assertEqual(read_json(monitor)["contexts"][0]["observation"], raw)

    def test_public_catalog_supplies_api_contract_without_worked_examples(self):
        from policies.ours.tool_pool.manifest import public_tool_catalog

        catalog = public_tool_catalog()
        for tool in catalog:
            from robolab.agent_tools import create_default_registry
            self.assertEqual(tool["summary"],create_default_registry().definition(tool["tool_id"]).spec.summary)
            self.assertFalse(set(tool["contract"]) & {"example", "examples", "sequence", "solver"})
        names = {tool["name"]: tool for tool in catalog}
        self.assertIn("(N,3)", names["get_navigation_pose"]["contract"]["input_geometry"])
        self.assertIn("WXYZ", names["get_object_pose"]["contract"]["return_geometry"])
        self.assertNotIn("kitchen counter", str(catalog))
        self.assertEqual(public_tool_catalog([names["get_object_pose"]["tool_id"]]), [names["get_object_pose"]])

    def test_cost_deduplicates_native_receipts_and_prices_disjoint_categories(self):
        from scripts.reporting.codex_cost import summarize
        root = work()
        path = root / "runtime-storage/codex/home/sessions/2026/11/24/s.jsonl"
        path.parent.mkdir(parents=True)
        header = dict(type="turn_context", payload=dict(cwd="/tasks/task_1/stages/a/workspace", model="test", turn_id="t"))
        def row(rid, **fields):
            u = dict(input_tokens=100, cached_input_tokens=70, output_tokens=20, reasoning_output_tokens=8)
            return dict(type="token_usage_record", timestamp="2026-11-24T12:00:00Z",
                        payload=dict(turn_id="t", response_id=rid, usage=u | fields,
                                     thread_token_usage={"total_tokens":99999}))
        events = [header,row("1"),row("1"),row("2"),row("2",input_tokens=150),row("3",cached_input_tokens=None)]
        path.write_text("".join(json.dumps(r)+"\n" for r in events))
        price = [dict(model="test", source="test tariff", currency="USD", cache_hit=1,cache_miss=2,output=3,
                      **{"from":"2026-11-24T00:00:00Z","until":"2026-11-25T00:00:00Z"})]
        report = summarize(root, price)
        self.assertEqual(report["totals"]["total_tokens"],240)
        self.assertEqual(report["totals"]["unclassified_input_tokens"],100)
        self.assertEqual(report["priced_subtotal"],{"USD":"0.00019"})
        self.assertEqual(report["totals"]["unpriced_responses"],1)
        self.assertEqual(report["quarantined_ids"],["2"])
        self.assertEqual(report["duplicates_ignored"],1)
        self.assertEqual(report["tasks"]["task_1"]["counts"],report["totals"])

    def test_deadline_before_final_wrapper_can_continue_registered_thread(self):
        from policies.ours.tool_pool.agent import ModelCalls
        calls = ModelCalls(work() / "model", {})
        first = calls.conversation_turn("outer_01/analysis", "first")
        publish(Path(first["conversation_root"]) / "native_thread.json", {"session_id": "confirmed"})
        second = calls.conversation_turn("outer_01/analysis", "second")
        self.assertEqual((second["turn"], second["session_id"]), (2, "confirmed"))

    def test_direction_trace_preserves_outcome_and_related_consumer_only(self):
        from policies.ours.tool_pool.views import direction_trace
        effect = dict(Q="motion", status="pass", subjects=["local"], checkpoint_ref="local")
        other = dict(Q="recovery", status="fail", subjects=["unrelated"])
        event = dict(uses=["local"], checkpoint="consumer_1", operations=[dict(name="move", capture_id="capture_3")])
        calls = [dict(invocation_id=name, call_site=name, status="returned", **extra)
                 for name, extra in [("read", {"capture_id":"capture_2"}), ("local", dict(scope="1", context={"capture_id":"capture_2"}, consumers=[event])),
                                    ("move", {"capture_id":"capture_3"}), ("unrelated", {"capture_id":"capture_4"})]]
        contexts = [dict(operation=op, capture_id="capture_"+str(i)) for i, op in enumerate(
                    ("initial_observation","read","move","unrelated"), 1)]
        trace = dict(task_id="t", program_id="p", execution_id="e", seed=1, task_outcome="failure", progress=.2,
                     calls=calls, effects=[effect,other])
        summary, details, points = direction_trace(trace, "motion", dict(calls=calls, contexts=contexts))
        self.assertEqual(summary["task_outcome"], "failure")
        self.assertEqual(summary["effect_status_counts"], {"pass":1,"fail":1})
        self.assertEqual(summary["effects"], [effect])
        self.assertEqual([c["invocation_id"] for c in details["calls"]], ["read","local","move"])
        self.assertEqual({c["capture_id"] for c in details["contexts"]}, {"capture_2","capture_3"})
        self.assertIn("consumer_1", points)
        self.assertNotIn("unrelated", points)

    def test_native_reconnect_uses_original_files_budget_and_no_delivery_retry(self):
        stages = Stages(work() / "ours/tasks/flow", {}, 30, None)
        seen = []
        def run(job, *, workspace, purpose, budget, conversation, **kwargs):
            seen.append((workspace, budget.path, conversation, purpose))
            file = workspace / "outputs/submission/tool.py"
            if purpose == "business":
                file.write_text("# partial")
                return {"process_stop_cause": "worker_error", "process_tree_stopped": True,
                        "model_response": {"payload": {"terminal_reason": "cli_error", "session_id": "native"}}}
            self.assertEqual(file.read_text(), "# partial")
            file.write_text("pass")
            return {"process_stop_cause": "returned", "process_tree_stopped": True}
        with patch.object(stages.backend, "run", side_effect=run):
            for _ in range(2):
                archive = stages.run("outer_01/problems/p01/inner_01", "A3", {"primary_Q": "motion"})
                self.assertEqual((archive / "tool.py").read_text(), "pass")
        self.assertEqual([x[-1] for x in seen], ["business", "infrastructure_recovery"])
        self.assertEqual(seen[0][:3], seen[1][:3])

    def test_resume_records_cancellation_before_next_native_attempt(self):
        from robolab.benchmark.process_job import ProcessJobs

        root = work()
        manifest = dict.fromkeys(EXECUTION_FIELDS, "fixed") | dict(task_id="task", seed=1)
        key = execution_key(manifest)
        attempt = root / "executions" / key / "attempts/0"
        job_id = "native_" + identity(dict(key=key, attempt=0, phase="ours_development"))
        job = ProcessJobs(root / "native-jobs").directory(job_id)
        bundle = sealed_bundle(root)
        request = attempt / "request.json"
        publish(request, dict(experiment_root=str(root), phase="ours_development", task=dict(task_id="task"),
                              seed=1, bundle=bundle, execution_manifest=manifest, execution_id=identity(dict(job_id=job_id, root=str(root)))))
        publish(job / "request.json", dict(job_id=job_id, request={"argv": ["native", str(request)]}))
        from robolab.benchmark.process_job import _fingerprint
        publish(job / "result.json", dict(job_id=job_id,request_identity=_fingerprint(read_json(job/"request.json")),
            stop_scope="subreaper_owned_descendants_v2",process_stop_cause="cancelled", process_tree_stopped=True))
        seen = []
        def native(b, m, path, sequence):
            seen.append(sequence)
            return dict(execution_key=key, execution_id="new", task_id="task", seed_id=1,
                        attempt_sequence=sequence, source_program_hash=b["program_hash"], original_execution_manifest=m,
                        terminal_label="F", trusted_terminal=True, process_tree_stopped=True)
        cache = ExecutionCache(root, run_trial=native, trace_verifier=lambda row: True, resume=True)
        for _ in range(2):
            cache.ensure(bundle, manifest)
        self.assertEqual(seen, [1])
        stopped = read_json(attempt / "record.json")
        self.assertEqual((stopped["terminal_label"], stopped["stop_receipt"]), ("UNKNOWN", str(job / "result.json")))

    def test_explicit_retry_requires_stopped_unknown_and_reuses_success_or_failure(self):
        root = work()
        m = dict.fromkeys(EXECUTION_FIELDS, "fixed") | dict(task_id="door", seed=35, capture_requirements={})
        bundle = sealed_bundle(root)
        seen = []

        def native(bundle, manifest, attempt, sequence):
            seen.append(sequence)
            return dict(**stopped_attempt(root,attempt,bundle,m,sequence), execution_key=execution_key(m), task_id="door", seed_id=35,
                        attempt_sequence=sequence, source_program_hash=bundle["program_hash"], original_execution_manifest=m,
                        trusted_terminal=bool(sequence), terminal_label="F" if sequence else "UNKNOWN",
                        process_tree_stopped=True)

        cache = ExecutionCache(root, run_trial=native, trace_verifier=lambda r: True)
        with self.assertRaisesRegex(RuntimeError, "interrupted native job"):
            cache.ensure(bundle, m)
        with self.assertRaisesRegex(RuntimeError, "incomplete"):
            cache.ensure(bundle, m)
        cache.resume = True
        result, _ = cache.ensure(bundle, m)
        self.assertEqual(result["terminal_label"], "F")
        self.assertEqual(cache.ensure(bundle, m)[1], [])
        self.assertEqual(seen, [0, 1])

    def test_joint_opening_uses_fixed_frame_and_preserves_decimal_boundary(self):
        import torch
        from robolab.tasks.single_skill_tasks.joint_opening import joint_measurement, multiply, rotate

        # Three cloned rooms have distinct origins and share a rotated cabinet.
        base_pos = torch.tensor([[1., 2., 3.], [4., 5., 6.], [-2., -1., 0.]])
        base_q = torch.tensor([[.5, .5, .5, .5]]).repeat(3, 1)
        axis = [1., 0., 0.]
        ref = dict(fixed="cabinet", opening_axis=axis, closed_quaternion=[1., 0., 0., 0.], revolute=True)
        half = torch.deg2rad(torch.tensor([30., 60., -65.])) / 2
        q = torch.stack((half.cos(), half.sin(), half*0, half*0), -1)
        poses = {"cabinet": (base_pos, base_q), "panel": (base_pos, multiply(base_q, q))}
        world = SimpleNamespace(get_pose=poses.__getitem__)
        angle, _ = joint_measurement(world, "panel", ref)
        self.assertEqual(angle.tolist(), [30., 60., -65.])
        ref.update(revolute=False, moving_anchor=[0., 0., 0.], closed_anchor=[0., 0., 0.])
        offset = torch.tensor([[.06, .4, 0.], [.12, 0., 0.], [-.2, 0., 0.]])
        poses["drawer"] = (base_pos + rotate(base_q, offset), base_q)
        travel, _ = joint_measurement(world, "drawer", ref)
        self.assertEqual(travel.tolist(), [.06, .12, -.2])
        self.assertEqual((travel >= .12).tolist(), [False, True, False])

    def test_opening_reference_is_bound_to_entity_unit_and_checkpoint(self):
        root = work()
        path = root / "index.json"
        sample = {"joint_openings": {"door": dict(value=60., unit="deg", joint="hinge", closed_side="lower")}}
        publish(path, dict(entity_aliases={"cabinet door":"door"}, calls={identity("action"): {"after": sample}}))
        source = {"private_fact_index":str(path), "files":{str(path):sha_file(path)}}
        name = "opening_angle_from_closed"
        spec = dict(profile=name, semantic=name, frame="joint", unit="deg", entity_binding="context.target")
        def value(entity, phase="after", **fields):
            return resolve(spec | fields, {"target":entity}, source, "action", phase)
        self.assertEqual(value("cabinet door")["value"], 60.)
        self.assertFalse(value("door handle")["available"])
        self.assertFalse(value("door", "before")["available"])
        self.assertFalse(value("door", unit="m")["available"])
        self.assertFalse(value("door", profile="opening_distance_from_closed", semantic="opening_distance_from_closed",
                               unit="m")["available"])
        self.assertFalse(value("door", profile="closed_angle_residual", semantic="closed_angle_residual")["available"])

    def test_joint_checker_uses_axial_slide_distance_and_shortest_door_angle(self):
        import torch
        from robolab.tasks.combo_skill_tasks import evaluation
        from robolab.tasks.single_skill_tasks.joint_opening import joint_geometry

        q = torch.tensor([[1., 0., 0., 0.]], dtype=torch.float64).repeat(3, 1)
        base = torch.zeros(3, 3, dtype=q.dtype)
        pos = torch.tensor([[.18, .019999, 0.], [.18, .02, 0.], [.18, .020001, 0.]], dtype=q.dtype)
        poses = {"base": (base, q), "drawer": (pos, q)}
        world = SimpleNamespace(get_pose=poses.__getitem__)
        ref = dict(fixed="base", opening_axis=[1., 0., 0.], closed_quaternion=q[0].tolist(),
                   closed_anchor=[0.] * 3, moving_anchor=[0.] * 3, revolute=False)
        self.assertEqual(evaluation.joint_open(world, "drawer", ref).tolist(), [True, True, True])
        pos[:, 0] = torch.tensor([.019999, .02, .020001], dtype=q.dtype)
        self.assertEqual(evaluation.joint_closed(world, "drawer", ref).tolist(), [True, True, False])
        half = torch.deg2rad(torch.tensor([9., 10., 11.], dtype=q.dtype)) / 2
        poses["door"] = (base, torch.stack((half.cos(), half*0, half.sin(), half*0), -1))
        ref["revolute"] = True
        geometry = joint_geometry(world, "door", ref)
        self.assertEqual(geometry.opening.tolist(), [0.] * 3)
        self.assertEqual(geometry.residual.tolist(), [9., 10., 11.])
        self.assertEqual(evaluation.joint_closed(world, "door", ref).tolist(), [True, True, False])

    def test_joint_reference_selects_one_registered_attachment_and_exact_phase(self):
        from policies.ours.tool_pool.facts import PROFILES

        root = work()
        index = root / "index.json"
        catalog = {"entities": {"panel": "/P", "other": "/Q"}, "joints": {"hinge": "/H", "slide": "/S"}}
        publish(index, {"calls": {identity("c"): {phase: {"catalog": catalog, "phase": phase}
                                                   for phase in ("before", "after")}}})
        source = {"private_fact_index": str(index), "files": {str(index): sha_file(index)}}
        name = "joint_anchor"
        _, _, semantic, frame, unit = PROFILES[name]
        spec = dict(profile=name, semantic=semantic, frame=frame, unit=unit, entity_binding="context.target")

        def read(sample, method, args, kwargs=None):
            if method != "get_joint_axis" or args[0] not in catalog["joints"]:
                return None
            base = 1 if args[0] == "hinge" else 2
            return dict(prim_path=catalog["joints"][args[0]], body0=["/P"], body1=["/fixed"],
                        point_world=[base, int(sample["phase"] == "after"), 0])

        with patch("policies.ours.tool_pool.facts.SealedEvidence.read", side_effect=read):
            def value(subject, **fields):
                return resolve(dict(spec, **fields), {"target": subject}, source, "c", "after")
            self.assertFalse(value("panel")["available"])
            self.assertFalse(value("other", joint_id="hinge")["available"])
            self.assertFalse(value("panel", joint_id="missing")["available"])
            self.assertFalse(value("panel", joint_id="slide", unit="rad")["available"])
            self.assertEqual(value("panel", joint_id="hinge")["value"], [1, 1, 0])
            self.assertEqual(value("panel", joint_id="slide", sample_phase="before")["value"], [2, 0, 0])
            self.assertEqual(value("hinge")["value"], [1, 1, 0])

    def test_rotation_requires_same_entity_and_step_zero_and_preserves_part_identity(self):
        root = work()
        capture = {"stamp": {"env_id": 0, "episode_step": 4}}
        start = {"stamp": {"env_id": 0, "episode_step": 0}}
        index = dict(calls={identity("capture_1"): {"after": start}, identity("end"): {"after": capture}},
                     entity_aliases={"cabinet door": "door"})
        spec = dict(profile="rotation_since_reset", semantic="rotation_since_reset", frame="world", unit="deg",
                    entity_binding="context.target_entity")

        def evaluate(q, first):
            path = root / (q.replace(" ", "_") + str(first) + ".json")
            start["stamp"]["episode_step"] = first
            publish(path, index)
            source = {"private_fact_index": str(path), "files": {str(path): sha_file(path)}}
            return resolve(spec, {"target_entity": q}, source, "end", "after")

        def pose(sample, method, args, kwargs=None):
            if args != ["door"]:
                return None
            angle = np.deg2rad(70 if sample["stamp"]["episode_step"] else 0)
            return dict(frame="world", prim_path="/scene/door",
                        quaternion_xyzw=[0, 0, np.sin(angle/2), np.cos(angle/2)])

        with patch("policies.ours.tool_pool.facts.SealedEvidence.read", side_effect=pose):
            self.assertAlmostEqual(evaluate("cabinet door", 0)["value"], 70)
            self.assertFalse(evaluate("door handle", 0)["available"])
            self.assertFalse(evaluate("door", 1)["available"])


def measure(name, values):
    from policies.ours.runtime import encode
    publish(work()/(name+'.json'),encode(values))


class TrustedDataAndLocalWork(unittest.TestCase):
    def test_expanded_a12_prompt_uses_current_prepared_fields_and_path_bases(self):
        from policies.ours.tool_pool.agent import Stages
        from policies.ours.tool_pool.reference_bindings import reference_catalog
        root=work();stages=Stages(root,{},3000,None);prompts=[];guides=[]
        def backend(job,**kwargs):
            prompts.append(kwargs['system_prompt']+'\n'+kwargs['prompt'])
            guides.append('\n'.join(p.read_text() for p in sorted((kwargs['workspace']/'inputs/stage/a12_guides').glob('*.md'))))
            (kwargs['workspace']/'outputs/submission/target.json').write_text('{"defer":true}')
            packet=read_json(kwargs['workspace']/'inputs/stage_context.json')
            self.assertTrue((kwargs['workspace']/'inputs'/packet['reference_profiles_file']).is_file())
            return dict(process_stop_cause='returned',process_tree_stopped=True)
        with patch.object(stages.backend,'run',side_effect=backend):
            stages.run('outer_01/analysis','A12',dict(primary_Q='perception',reference_profiles=reference_catalog()))
        prompt=prompts[0]
        self.assertEqual(prompt.count('# A12 —'),1)
        for stale in ('target_file','contract_file','prepare_source_ref','Format only (unchanged)'):
            self.assertNotIn(stale,prompt)
        for current in ('preparation_contract','input_schemas','prepare_sha256','reference_profiles_file','not_tested'):
            self.assertIn(current,prompt+'\n'+guides[0])

    def wave(self):
        root=work();monitor=root/'monitor.json';trace=root/'trace.json'
        publish(monitor,dict(contexts=[dict(capture_id='c',operation='observe',args=[],kwargs={},observation=dict(value=1))]))
        publish(trace,dict(monitor_ref=str(monitor)))
        return root,monitor,trace,trace_row(trace,monitor)

    def test_original_trace_projection_checked_before_new_and_cached_indexes(self):
        from policies.ours.tool_pool.context_index import merge_contexts
        from policies.ours.tool_pool.interpretation import validate_wave
        for damage in ('trace','monitor','index','missing-proof'):
            root,monitor,trace,row=self.wave();wave=dict(rows=[row,dict(row,program_id='legal-view')])
            original=trace.read_bytes();index=merge_contexts([wave],root/'merged')
            self.assertEqual(len(index),1);validate_wave(wave)
            if damage=='trace':trace.unlink();trace.write_text('{}')
            elif damage=='monitor':monitor.unlink();monitor.write_text('{}')
            elif damage=='index':
                value=read_json(index.path);value['entries'][0]['seed']=99;index.path.unlink();index.path.write_text(json.dumps(value))
            else:wave['rows']=[{k:v for k,v in row.items() if k!='execution_record'}]
            with self.assertRaises((RuntimeError,KeyError)):merge_contexts([wave],root/'merged')
            if damage!='trace':self.assertEqual(trace.read_bytes(),original)

    def test_bootstrap_one_pass_retains_distinct_example_and_summary_selection(self):
        from policies.ours.tool_pool.views import bootstrap_summary
        class Index(list):
            loads=0
            def load(self,row,**kwargs):self.loads+=1;return row
        contexts=Index([dict(execution_id='e',seed=1,capture_id=str(n),operation=op,
            context=dict(operation=op,args=[],kwargs={},**value)) for n,(op,value) in enumerate([
                ('first',{}),('second',dict(observation=2)),('first',dict(observation=1))])])
        wave=dict(rows=[dict(seed=1,execution_id='e',task_outcome='failure',progress=0,calls=[])])
        baseline,examples=bootstrap_summary(wave,contexts)
        self.assertEqual(list(examples),['first','second']);self.assertNotIn('observation',json.loads(examples['first']))
        self.assertEqual(baseline['public_operations']['first']['capture_id'],'2');self.assertEqual(contexts.loads,3)
        measure('bootstrap_counts',dict(new_loads=contexts.loads,old_five_direction_loads=25,summary=baseline))


    def test_demand_preparation_loads_each_success_once_and_restores_without_preparer(self):
        from test_a12_demand_protocol import setup_stage
        from policies.ours.tool_pool.preparation import prepare
        from policies.ours.tool_pool.context_index import ContextIndex
        from policies.ours.tool_pool.sandbox import IsolatedCalls
        root,cfg,workspace,index=setup_stage(count=12);original=ContextIndex.load;loads=[]
        def load(instance,row,**kwargs):loads.append(row['entry_id']);return original(instance,row,**kwargs)
        with patch.object(ContextIndex,'load',load),patch.object(IsolatedCalls,'execute',return_value=dict(status='ok',output=dict(value=1))) as execute:
            result=prepare(cfg,workspace,None)
            self.assertEqual(result['case_count'],4);self.assertEqual(len(loads),4);self.assertEqual(execute.call_count,4)
            prepare(cfg,workspace,None);self.assertEqual(len(loads),4);self.assertEqual(execute.call_count,4)
        measure('preparation_counts',dict(candidates=12,accepted=4,old_success_loads=8,new_success_loads=4,preparer_calls=4))

    def test_reference_payloads_reload_with_independent_values_and_light_index_reuse(self):
        from test_a12_critic_self_test import fixture
        from policies.ours.tool_pool.facts import SealedEvidence
        from policies.ours.privileged import output
        root=work();source,sample=fixture(root)
        evidence=SealedEvidence(source);actual=output.np.load;count=[]
        self.assertIs(evidence.index,evidence.index)
        def decode(*args,**kwargs):count.append(1);return actual(*args,**kwargs)
        with patch.object(output.np,'load',side_effect=decode):
            first=evidence.read(sample,'get_body_velocity',['item'])
            first['linear_world_m_s']=np.array([99,99,99])
            second=evidence.read(sample,'get_body_velocity',['item'])
        self.assertEqual(second['linear_world_m_s'][0],1);self.assertEqual(len(count),2)
        self.assertTrue(np.array_equal(SealedEvidence(source).read(sample,'get_body_velocity',['item'])['linear_world_m_s'],second['linear_world_m_s']))
        query=next(q for q in sample['queries'] if q['method']=='get_body_velocity')
        path=Path(source['private_fact_index']).parent/query['manifest'];npz=path.parent/'arrays.npz'
        npz.unlink();npz.write_bytes(b'changed')
        with self.assertRaises(RuntimeError):evidence.read(sample,'get_body_velocity',['item'])
        with self.assertRaises(RuntimeError):SealedEvidence(source).read(sample,'get_body_velocity',['item'])
        measure('reference_counts',dict(repeated_queries=2,npz_loads=len(count),scope='no payload/array memo'))

    def test_trajectory_loads_colliders_once_and_matches_point_checks(self):
        from policies.ours.inner.measurements import candidate_trajectory_check,candidate_pose_check
        scene=SimpleNamespace(get_collision_geometry=MagicMock(return_value=SimpleNamespace(data=dict(shapes=[dict(prim_path='box',bounds_world=[[0,0,0],[1,1,1]])]))))
        points=np.array([[2,2,2],[.5,.5,.5],[3,3,3.]])
        result=candidate_trajectory_check(scene,points);self.assertEqual(result['first_violation_index'],1)
        scene.get_collision_geometry.assert_called_once()
        self.assertFalse(candidate_pose_check(scene,dict(position=points[1]))['collision_free_at_point'])
        measure('collider_counts',dict(points=3,old_loads=3,new_loads=1,result=result))

    def test_shared_npz_hashed_once_per_finalize_without_cross_batch_digest_cache(self):
        from test_capture_budget_resume import CaptureBudgetResume
        from policies.ours.tool_pool import checksums
        actual=hashlib.file_digest;hashed=[]
        def count(stream,*args,**kwargs):
            hashed.append(Path(stream.name));return actual(stream,*args,**kwargs)
        with patch.object(checksums.hashlib,'file_digest',side_effect=count):
            recorder,entries,arrays=CaptureBudgetResume().record(True)
        npz=[p for p in hashed if p.suffix=='.npz']
        self.assertEqual(len(npz),1);self.assertEqual([e['status'] for e in entries],['ok','ok'])
        path=npz[0];path.write_bytes(b'changed')
        self.assertNotEqual(checksums.FileDigests()(path),entries[0]['files_sha256']['arrays.npz'])
        measure('digest_counts',dict(readings=len(entries),old_npz_hashes=2,new_npz_hashes=1,hash_bytes=sum(p.stat().st_size for p in hashed)))

    def test_a12_infrastructure_and_critic_errors_stop_before_acceptance(self):
        from test_a12_critic_self_test import A12CriticSelfTest
        for status,domain in [('infrastructure_error','infrastructure'),('error','critic')]:
            workspace,*_=A12CriticSelfTest().package()
            diagnostic_runtime(workspace)
            script='''import sys,json
sys.path.insert(0,'inputs')
import self_test as t
calls=[]
def invoke(mode,*args,**kwargs):
 calls.append(mode)
 if mode=='import':return {'status':'ok'}
 if mode=='classify':return {'status':'ok','assessment':{'evaluation_status':'quality','reason':'public input usable'}}
 return {'status':sys.argv[1],'error':'injected worker boundary'}
t.isolated_call=invoke
rc=t.run_critic_self_test('outputs/submission',problem_id="p01",out='outputs/self_test/fault')
open('outputs/calls.json','w').write(json.dumps(calls))
raise SystemExit(rc)
'''
            result=subprocess.run([PYTHON,'-B','-c',script,status],cwd=workspace,capture_output=True,text=True)
            summary=read_json(workspace/'outputs/self_test/fault/summary.json')
            self.assertNotEqual(result.returncode,0);self.assertFalse(summary['passed'])
            self.assertEqual(summary['state'],'incomplete')
            self.assertEqual(read_json(workspace/'outputs/calls.json').count('critic'),1)
            from policies.ours.runtime import restore_public
            details=[restore_public(read_json(p)) for p in sorted((workspace/'outputs/self_test/fault').glob('check_*.json'))]
            self.assertEqual(details[-1]['error_domain'],domain)

    def test_declared_helper_paths_do_not_walk_snapshots_and_all_roots_are_checked(self):
        from test_offline_scoring import batch_workspace
        workspace=batch_workspace(dict(one='def run(inputs):return {"score":2}'))
        diagnostic_runtime(workspace)
        script='''import sys,json
from pathlib import Path
sys.path.insert(0,'inputs')
import self_test as t
original=Path.rglob
def scan(path,*args):
 if path.resolve().is_relative_to(Path('inputs').resolve()):raise AssertionError('unexpected input recursive scan')
 return original(path,*args)
Path.rglob=scan
raise SystemExit(t.run_batch('A3','outputs/submission',out='outputs/self_test/no_scan'))
'''
        result=subprocess.run([PYTHON,'-B','-c',script],cwd=workspace,capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr+result.stdout)
        summary=json.loads(result.stdout);self.assertEqual(summary['candidates'][0]['passed'],True)
        timing=list((workspace/'outputs/self_test/no_scan/calls').glob('*/parent_timing.json'))
        self.assertEqual(len(timing),3)
        self.assertTrue(all(read_json(p)['wall_seconds']>0 for p in timing))
        measure('cpu_worker_timing',dict(wall_seconds=sum(read_json(p)['wall_seconds'] for p in timing),
            overlapping_parent_timings=[read_json(p) for p in timing],scope='three hard smoke tool calls; no critic; real CPU isolation'))

    def test_worker_diagnostics_do_not_change_formal_result_or_call_identity(self):
        from policies.ours.tool_pool.sandbox import IsolatedCalls
        calls=IsolatedCalls(work(),python=PYTHON)
        values=[dict(status='error',error='submitted error',timing=dict(function_seconds=t)) for t in (1.,2.)]
        with patch.object(calls,'call',side_effect=values) as dispatch:
            first=calls.execute('tool','def run(inputs): raise ValueError()',dict(inputs={}))
            second=calls.execute('tool','def run(inputs): raise ValueError()',dict(inputs={}))
        self.assertEqual(first,second);self.assertNotIn('timing',first)
        self.assertEqual(dispatch.call_args_list[0].kwargs['call_id'],dispatch.call_args_list[1].kwargs['call_id'])

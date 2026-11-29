"""Stage-local identity and native start/resume branches; provider transport mocked."""
import io
import threading
import time
import unittest
from unittest.mock import MagicMock, patch
from pathlib import Path

from test_tool_pool import work
from policies.ours.tool_pool.agent import Stages
from policies.ours.tool_pool.storage import identity, publish, read_json
from robolab.benchmark.codex_cli_agent import _CodexAppServerSession


class StageSessions(unittest.TestCase):
    def test_runtime_does_not_resume_first_stage_placeholder_but_does_resume_recovery(self):
        from robolab.benchmark.codex_runtime import run_codex_task
        root = work()
        for turn, session_id, expected in ((1, "logical-placeholder", None), (2, "real-native", "real-native")):
            with self.subTest(turn=turn), \
                 patch("robolab.benchmark.codex_runtime.run_codex_cli_agent",
                       return_value=(0, {"session_id": "real-native", "usage_unknown": False})) as native, \
                 patch("robolab.benchmark.codex_runtime.finish_workspace_jobs"), \
                 patch("robolab.benchmark.codex_runtime.close_codex_cli_session"):
                run_codex_task(model_config={"max_tokens": 100, "executable": "unused"}, prompt="fixture",
                    model="fixture", reasoning_effort="low", workspace=root, role_root=root/"conversation",
                    turn=turn, session_id=session_id, response_path=root/f"response_{turn}.json",
                    log_path=root/f"runtime_{turn}.log", environment={},
                    request_policy={"time_budget": {"stage_seconds": 30}, "deadline_at": time.time()+30,
                                    "required_files": []})
                self.assertEqual(native.call_count, 1)
                self.assertEqual(native.call_args.kwargs["session_id"], expected)

    def test_native_constructor_uses_start_and_resume_branches(self):
        # Execute the actual constructor branches; no Codex/model process starts.
        root = work()
        for thread in (None, "native-thread"):
            with self.subTest(thread=thread):
                process = MagicMock(stderr=io.BytesIO())
                with patch("robolab.benchmark.codex_cli_agent.subprocess.Popen", return_value=process), \
                     patch("robolab.benchmark.codex_cli_agent.shutil.which", return_value="/usr/bin/true"), \
                     patch.object(_CodexAppServerSession, "_drain_stderr"), \
                     patch.object(_CodexAppServerSession, "_notify"), \
                     patch.object(_CodexAppServerSession, "_request",
                                  return_value={"thread": {"id": "native-thread"}}) as request:
                    session = _CodexAppServerSession(
                        workspace=root, private_home=root, temp_dir=root, model="fixture",
                        reasoning_effort="low", executable="/usr/bin/true", environment={},
                        thread_id=thread, disable_builtin_tools=True,
                    )
                    session._stderr_thread.join()
                methods = [call.args[0] for call in request.call_args_list]
                self.assertEqual(methods, ["initialize", "thread/resume" if thread else "thread/start"])
                self.assertEqual(session.thread_id, "native-thread")

    def test_stage_reconnect_preserves_thread_files_scratch_and_remaining_budget(self):
        stages = Stages(work()/"ours/tasks/fixture", {}, 3000, threading.Event())
        calls, now = [], [100.]
        def backend(job, *, workspace, budget, conversation, purpose, **kwargs):
            budget.clock = lambda: now[0]
            turn = stages.backend.conversation_turn(conversation, job)
            calls.append((turn, budget.snapshot(), workspace))
            budget.reserve(job, input_hash=job, purpose=purpose)
            budget.start(job)
            if purpose == "business":
                (workspace/"outputs/submission/file.py").write_text("# unfinished")
                scratch = stages.root/"stages"/conversation/"scratch"
                (scratch/"marker").write_text("same stage")
                publish(Path(turn["conversation_root"])/"native_thread.json",
                        {"session_id": "real-native"})
                publish(stages.backend.root/"calls"/identity(job)/"response.json",
                        {"payload": {"session_id": "real-native"}})
                now[0] += 5
                budget.finish(job, stopped_at=now[0], process_tree_stopped=True)
                return dict(process_stop_cause="worker_error", process_tree_stopped=True,
                    model_response={"payload": {"session_id": "real-native", "terminal_reason": "api_error"}})
            self.assertEqual(turn["session_id"], "real-native")
            self.assertEqual(budget.snapshot()["remaining_seconds"], 2995)
            self.assertEqual((workspace/"outputs/submission/file.py").read_text(), "# unfinished")
            self.assertEqual((stages.root/"stages"/conversation/"scratch/marker").read_text(), "same stage")
            (workspace/"outputs/submission/file.py").write_text("pass")
            now[0] += 2
            budget.finish(job, stopped_at=now[0], process_tree_stopped=True)
            return dict(process_stop_cause="returned", process_tree_stopped=True)
        with patch.object(stages.backend, "run", side_effect=backend):
            for _ in range(2):
                stages.run("outer_01/motion/critic", "A2", {})
        self.assertEqual(len(calls), 2)
        self.assertEqual([x[0]["turn"] for x in calls], [1,2])
        self.assertEqual(calls[0][2], calls[1][2])

    def test_legacy_frozen_input_is_not_migrated_to_new_conversation(self):
        stages = Stages(work()/"ours/tasks/fixture", {}, 30, None)
        stage = "outer_01/motion/critic"
        base = stages.root/"stages"/stage
        workspace = base/"workspace/inputs";workspace.mkdir(parents=True)
        publish(workspace/"stage_context.json", {})
        (base/"prompt.txt").write_text("original")
        publish(base/"capability.json", dict(stage=stage, role="A2", files={}))
        with patch.object(stages.backend, "run") as run:
            with self.assertRaisesRegex(RuntimeError, "previous conversation layout"):
                stages.run(stage, "A2", {})
            run.assert_not_called()
        self.assertNotIn("conversation", read_json(base/"capability.json"))
        self.assertFalse((base/"budget.json").exists())

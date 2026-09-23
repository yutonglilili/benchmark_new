from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from robolab.benchmark import openai_workspace_agent as agent


class FakeItem:
    def __init__(self, **values):
        self.__dict__.update(values)

    def model_dump(self, *, exclude_none=True):
        values = dict(self.__dict__)
        if exclude_none:
            values = {key: value for key, value in values.items() if value is not None}
        return values


class FakeResponse:
    def __init__(
        self,
        response_id: str,
        *,
        output: list[FakeItem],
        output_text: str = "",
        output_tokens: int = 1,
        input_tokens: int = 2,
        reasoning_tokens: int = 0,
        cached_tokens: int = 0,
        status: str = "completed",
    ):
        self.id = response_id
        self.model = "gpt-5.5"
        self.status = status
        self.output = output
        self.output_text = output_text
        self.usage = {
            "input_tokens": input_tokens,
            "input_tokens_details": {"cached_tokens": cached_tokens},
            "output_tokens": output_tokens,
            "output_tokens_details": {"reasoning_tokens": reasoning_tokens},
        }


class FakeResponses:
    def __init__(self, responses: list[FakeResponse]):
        self.pending = list(responses)
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        return self.pending.pop(0)


def _client_factory(responses: list[FakeResponse]):
    api = FakeResponses(responses)
    client_kwargs = {}

    def factory(**kwargs):
        client_kwargs.update(kwargs)
        return SimpleNamespace(responses=api)

    return factory, api, client_kwargs


def _run(
    tmp_path: Path,
    responses: list[FakeResponse],
    *,
    model: str = "gpt-5.5",
    turn: int = 1,
    session_id: str = "session-1",
    max_output_tokens: int = 100,
):
    role_root = tmp_path / "agent-invocations" / "actor"
    response_path = role_root / f"turn_{turn:03d}" / "response.json"
    factory, api, client_kwargs = _client_factory(responses)
    result = agent.run_openai_workspace_agent(
        prompt=f"turn {turn}",
        model=model,
        reasoning_effort="medium",
        workspace=tmp_path / "workspace",
        role_root=role_root,
        turn=turn,
        session_id=session_id,
        timeout_seconds=30,
        max_output_tokens=max_output_tokens,
        response_path=response_path,
        log_path=tmp_path / "agent.log",
        environment={
            "OPENAI_API_KEY": "test-key",
            "OPENAI_BASE_URL": "https://openai.invalid/v1",
        },
        client_factory=factory,
    )
    return result, api, client_kwargs, response_path


def test_workspace_tools_reject_traversal_writes_and_symlink_reads(tmp_path):
    workspace = tmp_path / "workspace"
    (workspace / "inputs").mkdir(parents=True)
    (workspace / "inputs" / "task.md").write_text("public\n", encoding="utf-8")
    outside = tmp_path / "held-out.txt"
    outside.write_text("held-out-secret\n", encoding="utf-8")
    (workspace / "leak.txt").symlink_to(outside)

    traversal = json.loads(
        agent.execute_workspace_tool(workspace, "read_file", '{"path":"../held-out.txt","start_line":null,"end_line":null}')
    )
    forbidden_write = json.loads(
        agent.execute_workspace_tool(workspace, "write_file", '{"path":"inputs/task.md","content":"changed"}')
    )
    symlink_read = json.loads(
        agent.execute_workspace_tool(workspace, "read_file", '{"path":"leak.txt","start_line":null,"end_line":null}')
    )
    grep_result = json.loads(
        agent.execute_workspace_tool(
            workspace,
            "grep_files",
            '{"pattern":"held-out-secret","path":".","file_glob":null}',
        )
    )
    allowed_write = json.loads(
        agent.execute_workspace_tool(
            workspace,
            "write_file",
            '{"path":"outputs/policy.py","content":"RESULT = True\\n"}',
        )
    )

    assert traversal["ok"] is False
    assert forbidden_write["ok"] is False
    assert symlink_read["ok"] is False
    assert grep_result == {"matches": [], "ok": True, "truncated": False}
    assert allowed_write["ok"] is True
    assert (workspace / "outputs" / "policy.py").read_text() == "RESULT = True\n"
    assert (workspace / "inputs" / "task.md").read_text() == "public\n"


def test_read_array_is_bounded_and_restricted_to_agent_evidence(tmp_path):
    workspace = tmp_path / "workspace"
    evidence = workspace / "evidence" / "run" / "agent_evidence" / "operations"
    evidence.mkdir(parents=True)
    array_path = evidence / "depth.npy"
    np.save(array_path, np.arange(24, dtype=np.float32).reshape(4, 6))
    outside = workspace / "inputs"
    outside.mkdir()
    np.save(outside / "forbidden.npy", np.ones(2))

    result = json.loads(
        agent.execute_workspace_tool(
            workspace,
            "read_array",
            json.dumps(
                {
                    "path": str(array_path.relative_to(workspace)),
                    "array_name": None,
                    "selection": [[1, 3], [2, 5]],
                    "max_values": 10,
                }
            ),
        )
    )
    assert result["ok"] is True
    assert result["shape"] == [2, 3]
    assert result["values"] == [[8.0, 9.0, 10.0], [14.0, 15.0, 16.0]]

    forbidden = json.loads(
        agent.execute_workspace_tool(
            workspace,
            "read_array",
            json.dumps(
                {
                    "path": "inputs/forbidden.npy",
                    "array_name": None,
                    "selection": None,
                    "max_values": 10,
                }
            ),
        )
    )
    assert forbidden["ok"] is False


def test_responses_function_call_loop_writes_output_and_records_usage(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    responses = [
        FakeResponse(
            "resp-1",
            output=[
                FakeItem(
                    type="function_call",
                    name="write_file",
                    arguments=json.dumps(
                        {"path": "outputs/policy.py", "content": "RESULT = True\n"}
                    ),
                    call_id="call-1",
                    encrypted_content="opaque-reasoning",
                )
            ],
            output_tokens=4,
            input_tokens=10,
            reasoning_tokens=2,
            cached_tokens=3,
        ),
        FakeResponse(
            "resp-2",
            output=[
                FakeItem(
                    type="message",
                    role="assistant",
                    content=[{"type": "output_text", "text": "done"}],
                )
            ],
            output_text="done",
            output_tokens=3,
            input_tokens=15,
            reasoning_tokens=1,
            cached_tokens=5,
        ),
    ]

    (returncode, payload), api, client_kwargs, response_path = _run(
        tmp_path, responses, max_output_tokens=20
    )

    assert returncode == 0
    assert payload["provider"] == "openai_responses"
    assert payload["provider_response_ids"] == ["resp-1", "resp-2"]
    assert [call["response_id"] for call in payload["api_calls"]] == [
        "resp-1",
        "resp-2",
    ]
    assert payload["api_calls"][0]["usage"]["output_tokens"] == 4
    assert payload["api_calls"][0]["function_calls"] == [
        {
            "name": "write_file",
            "call_id": "call-1",
            "arguments_bytes": len(responses[0].output[0].arguments.encode("utf-8")),
        }
    ]
    assert payload["api_calls"][1]["usage"]["output_tokens"] == 3
    assert payload["api_calls"][0]["duration_ms"] >= 0
    assert payload["usage"] == {
        "input_tokens": 25,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 8,
        "output_tokens": 7,
        "output_tokens_details": {"thinking_tokens": 3},
    }
    assert payload["total_cost_usd"] is None
    assert json.loads(response_path.read_text()) == payload
    assert (workspace / "outputs" / "policy.py").read_text() == "RESULT = True\n"
    assert api.calls[0]["model"] == "gpt-5.5"
    assert api.calls[0]["store"] is False
    assert api.calls[0]["parallel_tool_calls"] is False
    assert "extra_body" not in api.calls[0]
    assert api.calls[1]["max_output_tokens"] == 16
    function_output = api.calls[1]["input"][-1]
    assert function_output["type"] == "function_call_output"
    assert json.loads(function_output["output"])["ok"] is True
    assert client_kwargs["api_key"] == "test-key"
    assert client_kwargs["base_url"] == "https://openai.invalid/v1"


def test_qwen_textual_function_call_loop_is_normalized_and_thinking_is_hidden(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    textual_call = """private reasoning
</think>

<tool_call>
<function=write_file>
<parameter=content>
RESULT = True
</parameter>
<parameter=path>
outputs/policy.py
</parameter>
</function>
</tool_call>"""
    responses = [
        FakeResponse("qwen-1", output=[], output_text=textual_call, output_tokens=12),
        FakeResponse(
            "qwen-2",
            output=[],
            output_text="verified the artifact\n</think>\n\nDone.",
            output_tokens=5,
        ),
    ]

    (returncode, payload), api, _, _ = _run(
        tmp_path, responses, model="Qwen3.8-27B-FP8-gpu6-mm"
    )

    assert returncode == 0
    assert payload["result"] == "Done."
    assert (workspace / "outputs" / "policy.py").read_text() == "RESULT = True"
    assert payload["api_calls"][0]["function_calls"] == [
        {
            "name": "write_file",
            "call_id": "call_text_qwen-1_1",
            "arguments_bytes": len(
                json.dumps(
                    {"content": "RESULT = True", "path": "outputs/policy.py"},
                    ensure_ascii=False,
                ).encode("utf-8")
            ),
        }
    ]
    second_history = api.calls[1]["input"]
    assert second_history[1]["type"] == "function_call"
    assert second_history[2]["type"] == "function_call_output"
    assert all("<tool_call>" not in json.dumps(item) for item in second_history)
    assert api.calls[0]["extra_body"] == {
        "chat_template_kwargs": {"enable_thinking": True}
    }


def test_qwen_request_cap_does_not_replace_total_agent_budget(tmp_path):
    responses = [FakeResponse('q1', output=[], output_text='Done.', output_tokens=10)]
    (_, payload), api, _, _ = _run(tmp_path, responses, model='Qwen-test', max_output_tokens=65536)
    assert api.calls[0]['max_output_tokens'] == 20480
    assert api.calls[0]['extra_body']['chat_template_kwargs']['enable_thinking'] is True
    assert payload['terminal_reason'] == 'completed'
    assert payload['api_calls'][0]['max_output_tokens'] == 20480


def test_responses_session_continues_from_prior_atomic_history(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    first_message = FakeItem(
        type="message",
        role="assistant",
        content=[{"type": "output_text", "text": "first done"}],
    )
    (first_rc, _), _, _, first_path = _run(
        tmp_path,
        [FakeResponse("resp-1", output=[first_message], output_text="first done")],
    )
    assert first_rc == 0
    assert first_path.is_file()

    (second_rc, second_payload), second_api, _, _ = _run(
        tmp_path,
        [FakeResponse("resp-2", output=[], output_text="second done")],
        turn=2,
    )

    assert second_rc == 0
    second_input = second_api.calls[0]["input"]
    assert second_input[0] == {"role": "user", "content": "turn 1"}
    assert second_input[1]["type"] == "message"
    assert second_input[2] == {"role": "user", "content": "turn 2"}
    assert second_payload["session_id"] == "session-1"


def test_responses_session_continues_from_incomplete_response_history(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    prior_dir = tmp_path / "agent-invocations" / "actor" / "turn_001"
    prior_dir.mkdir(parents=True)
    prior_history = [
        {"role": "user", "content": "turn 1"},
        {
            "type": "message",
            "role": "assistant",
            "content": [{"type": "output_text", "text": "partial"}],
        },
    ]
    (prior_dir / "response.json").write_text(
        json.dumps(
            {
                "session_id": "session-1",
                "is_error": True,
                "terminal_reason": "incomplete_response",
                "session_history": prior_history,
            }
        ),
        encoding="utf-8",
    )

    (second_rc, _), second_api, _, _ = _run(
        tmp_path,
        [FakeResponse("resp-2", output=[], output_text="second done")],
        turn=2,
    )

    assert second_rc == 0
    assert second_api.calls[0]["input"][:2] == prior_history
    assert second_api.calls[0]["input"][2] == {"role": "user", "content": "turn 2"}


def test_responses_agent_fails_closed_on_budget_and_configuration(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (returncode, payload), _, _, _ = _run(
        tmp_path,
        [FakeResponse("resp-1", output=[], output_tokens=4)],
        max_output_tokens=3,
    )
    assert returncode == 1
    assert payload["terminal_reason"] == "budget_exceeded"

    missing_config = agent.run_openai_workspace_agent(
        prompt="test",
        model="gpt-5.5",
        reasoning_effort="medium",
        workspace=workspace,
        role_root=tmp_path / "missing-config",
        turn=1,
        session_id="session-2",
        timeout_seconds=30,
        max_output_tokens=10,
        response_path=tmp_path / "missing-config" / "turn_001" / "response.json",
        log_path=tmp_path / "missing-config.log",
        environment={},
    )
    assert missing_config[0] == 1
    assert missing_config[1]["terminal_reason"] == "configuration_error"


def test_openai_model_probe_reports_resolved_model(monkeypatch):
    fake = FakeResponse("probe-1", output=[], output_text="READY")
    factory, api, client_kwargs = _client_factory([fake])
    monkeypatch.setenv("OPENAI_API_KEY", "probe-key")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://openai.invalid/v1")
    monkeypatch.setattr(agent, "OpenAI", factory)

    result = agent.probe_openai_responses(
        model="gpt-5.5", reasoning_effort="medium", timeout_seconds=10
    )

    assert result["status"] == "passed"
    assert result["requested_model"] == "gpt-5.5"
    assert result["resolved_model"] == "gpt-5.5"
    assert api.calls[0]["input"] == "Reply with exactly READY."
    assert client_kwargs["api_key"] == "probe-key"


def test_openai_model_probe_rejects_incomplete_response(monkeypatch):
    fake = FakeResponse("probe-1", output=[], status="incomplete")
    factory, _, _ = _client_factory([fake])
    monkeypatch.setenv("OPENAI_API_KEY", "probe-key")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://openai.invalid/v1")
    monkeypatch.setattr(agent, "OpenAI", factory)

    result = agent.probe_openai_responses(
        model="gpt-5.5", reasoning_effort="medium", timeout_seconds=10
    )

    assert result["status"] == "failed"
    assert result["response_status"] == "incomplete"


def test_bash_uses_controller_python_with_numpy_despite_foreign_path(tmp_path, monkeypatch):
    import sys
    import shlex
    monkeypatch.setenv('PATH', '/usr/bin:/bin')
    command = 'python3 -c ' + shlex.quote(
        'import sys,json,numpy as np; '
        'np.save("outputs/check.npy", np.array([2,3])); '
        'print(json.dumps({"executable":sys.executable,"sum":int(np.load("outputs/check.npy",allow_pickle=False).sum())}))'
    )
    (tmp_path / 'outputs').mkdir()
    result = json.loads(agent.execute_workspace_tool(tmp_path, 'bash', json.dumps(
        {'command':command,'timeout_seconds':10})))
    assert result['ok'], result
    value = json.loads(result['stdout'])
    assert Path(value['executable']).resolve() == Path(sys.executable).resolve()
    assert value['sum'] == 5

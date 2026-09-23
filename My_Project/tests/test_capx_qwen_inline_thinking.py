from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace


CAPX_ROOT = Path(__file__).resolve().parents[1] / "policies" / "cap-x"
if str(CAPX_ROOT) not in sys.path:
    sys.path.insert(0, str(CAPX_ROOT))

from capx.llm.client import (
    _split_qwen_inline_thinking,
)
import capx.llm.client as client


def test_split_qwen_inline_thinking_keeps_only_visible_code():
    visible, reasoning = _split_qwen_inline_thinking(
        "plan the robot motion\n</think>\n\n```python\nprint('ok')\n```"
    )

    assert visible == "```python\nprint('ok')\n```"
    assert reasoning == "plan the robot motion"


def test_split_qwen_inline_thinking_leaves_normal_content_unchanged():
    visible, reasoning = _split_qwen_inline_thinking("print('ok')")

    assert visible == "print('ok')"
    assert reasoning is None


def test_single_model_ensemble_preserves_nine_candidates_and_synthesis(monkeypatch):
    monkeypatch.setenv("CAPX_MODEL_PROVIDER", "qwen")
    monkeypatch.setenv("CAPX_SINGLE_ENSEMBLE_TEMPERATURES", "0.1,0.5,0.9")
    monkeypatch.setenv("CAPX_SINGLE_ENSEMBLE_PARALLELISM", "1")
    state = {"active": 0, "max_active": 0, "calls": 0}
    lock = threading.Lock()

    def fake_query_model(args, prompt):
        with lock:
            state["active"] += 1
            state["max_active"] = max(state["max_active"], state["active"])
            state["calls"] += 1
        time.sleep(0.01)
        with lock:
            state["active"] -= 1
        return {"content": "```python\nprint('candidate')\n```"}

    monkeypatch.setattr(client, "query_model", fake_query_model)
    args = SimpleNamespace(
        server_url="http://127.0.0.1:8000/v1",
        api_key="unused",
        max_tokens=1024,
        reasoning_effort="low",
    )

    result = client.query_single_model_ensemble(
        args,
        [{"role": "user", "content": "solve"}],
        "Qwen-test",
    )

    assert state["active"] == 0
    assert state["calls"] == 10
    assert len(result["all_responses"]) == 9
    assert result["content"].startswith("```python")


def test_medium_preserves_explicit_thinking_budget(monkeypatch):
    monkeypatch.setenv('CAPX_QWEN_REASONING_EFFORT', 'medium')
    monkeypatch.setenv('CAPX_QWEN_THINKING_BUDGET', '6144')
    payload = {}
    client._set_qwen_thinking(payload, 'http://127.0.0.1:18000/v1')
    assert payload['reasoning_effort'] == 'medium'
    assert payload['thinking_token_budget'] == 6144
    assert payload['chat_template_kwargs']['enable_thinking'] is True


def test_default_qwen_serving_uses_medium_8192(monkeypatch):
    for key in ['CAPX_QWEN_REASONING_EFFORT', 'CAPX_QWEN_THINKING_BUDGET',
                'CAPX_QWEN_ENABLE_THINKING', 'DSH_QWEN_THINKING_BUDGET']:
        monkeypatch.delenv(key, raising=False)
    payload = {}
    client._set_qwen_thinking(payload, 'http://127.0.0.1:18000/v1')
    assert payload['reasoning_effort'] == 'medium'
    assert payload['thinking_token_budget'] == 8192


def test_explicit_disable_thinking_is_respected(monkeypatch):
    monkeypatch.setenv('CAPX_QWEN_ENABLE_THINKING', 'false')
    monkeypatch.delenv('CAPX_QWEN_REASONING_EFFORT', raising=False)
    payload = {}
    client._set_qwen_thinking(payload, 'http://127.0.0.1:18000/v1')
    assert payload['chat_template_kwargs']['enable_thinking'] is False
    assert 'reasoning_effort' not in payload
    assert 'thinking_token_budget' not in payload


def test_qwen_request_timeout_matches_harness_default(monkeypatch):
    monkeypatch.delenv('CAPX_QWEN_REQUEST_TIMEOUT_SECONDS', raising=False)
    args = SimpleNamespace(model='Qwen3.8-27B-FP8')
    assert client._request_timeout_seconds(args, 'http://localhost/v1') == 400
    monkeypatch.setenv('CAPX_QWEN_REQUEST_TIMEOUT_SECONDS', '200')
    assert client._request_timeout_seconds(args, 'http://localhost/v1') == 200


def test_final_ten_percent_stops_pending_candidates_and_runs_synthesis(monkeypatch,tmp_path):
    from robolab.benchmark.active_budget import ActiveBudget
    clock=ActiveBudget(tmp_path/'phase.json');clock.initialize(.6)
    monkeypatch.setenv('CAPX_ACTIVE_BUDGET_FILE',str(clock.path))
    calls=[]
    def query(args,prompt):
        calls.append(args.query_phase)
        if args.query_phase=='synthesis':
            assert 0<clock.snapshot()['remaining_seconds']<=.06
            return {'content':'```python\nRESULT = True\n```'}
        clock.update(str(args.temperature),'running')
        try:
            if args.temperature==.1:return {'content':'```python\nRESULT = True\n```'}
            assert args.cancel_event.wait(2)
            raise TimeoutError('candidate collection closed')
        finally:clock.update(str(args.temperature),'finished')
    monkeypatch.setattr(client,'query_model',query)
    args=client.ModelQueryArgs(model='qwen',server_url='http://localhost/v1',api_key=None)
    result=client.query_single_model_ensemble(args,[{'role':'user','content':'test'}],'qwen')
    assert calls.count('candidate')==9 and calls.count('synthesis')==1
    assert result['collection_cutoff'] and result['completed_candidates']==1
    assert result['content']=='```python\nRESULT = True\n```'

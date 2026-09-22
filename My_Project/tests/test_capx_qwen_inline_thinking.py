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

"""One stage turn in a task conversation, owned by the process-job supervisor."""

import json
import os
from pathlib import Path
import sys

from .budget_handle import BudgetHandle
from .model_policy import _json
from .model_runtime import run_model_agent


def main():
    request_path = Path(sys.argv[1])
    request = json.loads(request_path.read_text())
    root = request_path.parent
    budget = BudgetHandle(request["budget_path"], budget_id=request["budget_id"], seconds=request["seconds"])
    policy = budget.request_policy(request["job_id"])
    # Runtime state and framework paths based on Path.home() stay in this run.
    env = dict(os.environ)
    home, temporary = root / "home", root / "tmp"
    home.mkdir(exist_ok=True)
    temporary.mkdir(exist_ok=True)
    env.update(
        HOME=str(home),
        TMPDIR=str(temporary),
        XDG_CACHE_HOME=str(root / "cache"),
        XDG_CONFIG_HOME=str(root / "config"),
        XDG_STATE_HOME=str(root / "state"),
    )
    os.environ.update(env)
    import tempfile

    tempfile.tempdir = str(temporary)
    conversation_root = Path(request["conversation_root"])
    env["BENCHMARK_CONVERSATION_ROOT"] = str(conversation_root)
    turn = request["turn"]
    turn_output = root / f"turn_{turn:03d}"
    turn_output.mkdir(exist_ok=True)
    response = turn_output / "response.json"
    code, payload = run_model_agent(
        model_config=request["model"],
        prompt=request["prompt"],
        model=request["model"]["name"],
        reasoning_effort=request["model"]["reasoning_effort"],
        workspace=Path(request["workspace"]),
        role_root=conversation_root,
        turn=turn,
        session_id=request["session_id"],
        timeout_seconds=None,
        request_timeout_seconds=None,
        response_path=response,
        log_path=turn_output / "runtime.log",
        environment=env,
        request_policy=policy,
        workspace_instructions=request.get("instructions"),
        system_prompt=request.get("system_prompt"),
        host_tools=request.get("host_tools"),
    )
    _json(root / "response.json", {"returncode": code, "payload": payload})
    return code


if __name__ == "__main__":
    raise SystemExit(main())

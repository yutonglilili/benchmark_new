"""Fresh model-session worker owned by the public process-job supervisor."""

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
    policy = budget.request_policy(request["job_id"], request["scope"])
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
    root.joinpath("turn_001").mkdir(exist_ok=True)
    response = root / "turn_001/response.json"
    receipts = None
    if request.get("required_reads"):
        from .read_receipts import ReadReceipts

        receipts = ReadReceipts(
            Path(request["workspace"]),
            request["required_reads"],
            checkpoint=lambda value: _json(root / "read_receipts.json", value),
        )
    try:
        code, payload = run_model_agent(
            model_config=request["model"],
            prompt=request["prompt"],
            model=request["model"]["name"],
            reasoning_effort=request["model"]["reasoning_effort"],
            workspace=Path(request["workspace"]),
            role_root=root,
            turn=1,
            session_id=request["session_id"],
            timeout_seconds=None,
            request_timeout_seconds=None,
            response_path=response,
            log_path=root / "turn_001/runtime.log",
            environment=env,
            request_policy=policy,
            workspace_instructions=request.get("instructions"),
        )
    finally:
        if receipts:
            _json(root / "read_receipts.json", receipts.finish())
    _json(root / "response.json", {"returncode": code, "payload": payload})
    return code


if __name__ == "__main__":
    raise SystemExit(main())

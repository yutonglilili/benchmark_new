"""Controller-issued stage tools, separate from ordinary filesystem permissions."""
import json
from pathlib import Path
import shlex


class StageTools:
    def __init__(self, workspace, capability):
        self.workspace = Path(workspace).resolve()
        self.capability = capability or {}
        if self.capability and self.capability["workspace"] != str(self.workspace):
            raise RuntimeError("stage tool workspace mismatch")
        self.schemas = []
        if self.capability.get("role") == "A12":
            self.schemas.append(dict(name="prepare_cases", description=
                "Prepare real cases from the frozen host index using current target.json and prepare_inputs.py. "
                "Select problem_id from problems.json. First successful preview freezes that problem's target/preparer/input contract and cases. "
                "Returns version, coverage, read-only bundle index and exclusion details. Shares this stage budget.",
                parameters=dict(type="object", properties={"problem_id":dict(type="string",enum=["p01","p02","p03"])},
                                required=["problem_id"], additionalProperties=False)))
        if self.capability.get("role") in ("A12", "A3"):
            self.schemas.append(dict(name="self_test", description=
                "Run and await the stage's isolated batch self-test. Returns a short summary and details path. "
                "Uses current submission and fixed published cases; no formal scores or pool writes.",
                parameters=dict(type="object", properties={"problem_id":dict(type="string",enum=["p01","p02","p03"]),
                    "cases":dict(type="array", items=dict(type="string")),
                    "fixtures":dict(type="string")}, additionalProperties=False)))

    def handles(self, name):
        return any(s["name"] == name for s in self.schemas)

    def execute(self, name, arguments, *, cancel_event=None, before_publish=None):
        if isinstance(arguments, str):
            arguments = json.loads(arguments)
        if not self.handles(name) or not isinstance(arguments, dict):
            raise ValueError("stage tool is not authorized")
        from .workspace_tools import finish_workspace_jobs, execute_workspace_tool
        # Publication never leaves a process in an old mount namespace.
        if before_publish:
            before_publish()
        finish_workspace_jobs(self.workspace, cancel=True)
        if name == "prepare_cases":
            if set(arguments) != {"problem_id"} or not isinstance(arguments["problem_id"], str):
                raise ValueError("prepare_cases requires only a declared problem_id; no paths or commands")
            from policies.ours.tool_pool.preparation import prepare, problem_capability
            try:
                cfg = problem_capability(self.capability, self.workspace, arguments["problem_id"])
                return json.dumps(prepare(cfg, self.workspace, cancel_event))
            except ValueError as exc:
                return json.dumps(dict(ok=False, error=str(exc)))
        if set(arguments) - {"cases", "fixtures", "problem_id"}:
            raise ValueError("unsupported self_test arguments")
        cases = arguments.get("cases", ["all"])
        if not isinstance(cases, list) or not all(isinstance(c, str) for c in cases):
            raise ValueError("cases must be a list of case refs or all")
        role = self.capability["role"]
        command = [self.capability["python"], "inputs/self_test.py", role, "outputs/submission", "--cases", *cases]
        if role == "A12":
            from policies.ours.tool_pool.preparation import problem_capability
            cfg = problem_capability(self.capability, self.workspace, arguments.get("problem_id"))
            frozen = Path(cfg["root"]) / "prepared.json"
            if not frozen.is_file():
                raise ValueError("prepare this problem before self_test")
            command += ["--problem-id", cfg["problem"]["id"]]
        elif "problem_id" in arguments:
            raise ValueError("A3 is already bound to one frozen problem")
        if arguments.get("fixtures"):
            path = Path(arguments["fixtures"])
            if path.is_absolute() or ".." in path.parts or not path.is_relative_to("outputs"):
                raise ValueError("fixtures must be a stage outputs path")
            command += ["--fixtures", str(path)]
        result = execute_workspace_tool(self.workspace, "bash", json.dumps(dict(command=shlex.join(command), timeout_seconds=600)),
                                        cancel_event=cancel_event)
        value = json.loads(result)
        if value.get("running") or value.get("result_file"):
            finish_workspace_jobs(self.workspace, cancel_event=cancel_event)
            if value.get("result_file"):
                value = json.loads(Path(value["result_file"]).read_text())
        return json.dumps(value)

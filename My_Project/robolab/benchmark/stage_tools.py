"""Controller-issued stage tools, separate from ordinary filesystem permissions."""
import json
from pathlib import Path


class StageTools:
    def __init__(self, workspace, capability):
        self.workspace = Path(workspace).resolve()
        self.capability = capability or {}
        if self.capability and self.capability["workspace"] != str(self.workspace):
            raise RuntimeError("stage tool workspace mismatch")
        self.schemas = []
        self.record_exports = {}
        if self.capability.get("role") == "A12":
            self.schemas.append(dict(name="prepare_cases", description=
                "Prepare real cases from the frozen host index using current target.json and prepare_inputs.py. "
                "Select problem_id from problems.json. First successful preview freezes that problem's target/preparer/input contract and cases. "
                "Returns version, coverage, read-only bundle index and exclusion details. Shares this stage budget.",
                parameters=dict(type="object", properties={"problem_id":dict(type="string",enum=["p01","p02","p03"])},
                                required=["problem_id"], additionalProperties=False)))
        if self.capability.get("role") in ("A12", "A3", "A4", "A5"):
            analysis = self.capability["role"] == "A12"
            properties={k:dict(type="array",items=dict(type="string"),minItems=1) for k in ("record_assets","record_fields","records","sections","fields","tools","functions","cases","case_fields")}
            properties.update(source=dict(type="string"),
                view=dict(type="string",enum=["summary","full"]),full=dict(type="boolean"),
                offset=dict(type="integer",minimum=0,description="Use the exact returned next_query; do not guess page offsets."),
                version=dict(type="string",description="The unchanged query's export_version, never source_version. Prefer the returned next_query."))
            properties["records"]["description"] = "L2 IDs: global:T01, global:T01:F01, global:tool:EXACT_VERSION, global:statistics, or direction:EXACT_Q equivalents. full retains L3 references."
            properties["record_fields"]["description"] = "Exact JSON Pointers relative to each selected record value; requires records. No expressions."
            properties["record_assets"]["description"] = "Explicit registered L3 asset IDs; summary describes, full reads only these assets as text or verified files."
            properties["sections"]["description"] = "Names in this role's available_sections, including issued stage guides. A12 guides, prepared and stage_status belong to A12 only."
            issued = self.workspace / "inputs/task_packet.json"
            if issued.is_file():
                packet = json.loads(issued.read_text())
                sections = set(packet["available_sections"])
                if analysis:
                    sections.add("prepared")
                properties["sections"]["items"]["enum"] = sorted(sections)
            if self.capability["role"] not in ("A12", "A3"):
                for key in ("cases", "case_fields"):
                    properties.pop(key)
            if analysis:
                properties["problem_id"]=dict(type="string",enum=["p01","p02","p03"])
                properties["material_fields"]=dict(type="array",items=dict(type="string"),minItems=1,
                    description="Decoded context keys only: the tool return is observation; args/kwargs are arguments. Exact available_fields are in a summary material read. entry_id/seed/outcome/program are separate metadata, not context fields.")
                properties.update(materials=dict(type="object",properties={k:dict(type="array",items=dict(type="string"),minItems=1) for k in ("operations","entry_ids")},
                    oneOf=[dict(required=["operations"]),dict(required=["entry_ids"])],additionalProperties=False),include_reference_diagnostics=dict(type="boolean"))
            self.schemas.append(dict(name="packet_read",description="Read issued stage guides, bound execution traces/fragments, authorized stage facts, exact tool contracts, registered full sources or cases. A12 can read public history before preparation. Does not run candidates, prepare/freeze cases, publish inputs or change grants. Follow continuation: exported_complete is distinct from displayed_complete.",
                parameters=dict(type="object",properties=properties,additionalProperties=False)))
            self.schemas.append(dict(name="self_test", description=
                "Run and await the stage's isolated batch self-test. Returns a short summary and details path. "
                "A3: no arguments, frozen five-case hard contract only. A12: problem_id, full critic validation for actual problems; zero-problem manifests submit directly without self_test. A4/A5: no arguments. Host receipts bind current code/dependencies; no formal quality scores or pool writes.",
                parameters=dict(type="object", properties={"problem_id":dict(type="string",enum=["p01","p02","p03"])} if analysis else {},
                                required=["problem_id"] if analysis else [], additionalProperties=False)))

    def handles(self, name):
        return any(s["name"] == name for s in self.schemas)

    @staticmethod
    def workflow_hint(step, message):
        from policies.ours.tool_pool.views import a12_guide_entry
        return dict(message=message, query=a12_guide_entry(step)["query"],
                    reading="Reuse the guide if already available; reread only when needed.")

    def error_response(self, name, error):
        """Render a failed request without repairing, rerunning or granting data."""
        result = dict(ok=False, error_type=type(error).__name__, error=getattr(error, "details", str(error)))
        schema = next((s for s in self.schemas if s["name"] == name), None)
        if schema is not None:
            result["allowed_arguments"] = list(schema["parameters"]["properties"])
        if name == "packet_read":
            result["query_hint"] = ("Use this role's available_sections. For pagination call next_query unchanged; "
                "version means export_version, not source_version. A changed query starts without offset/version. "
                "For material_fields, use the exact context available_fields; catalog metadata is already returned separately.")
        elif name == "self_test":
            result.update(passed=False, state="incomplete", returncode=None,
                          expected_arguments={"problem_id":"p01"} if self.capability["role"]=="A12" else {})
            if self.capability["role"] == "A3":
                from policies.ours.tool_pool.delivery import candidate_delivery_reference
                result["submission_contract"] = candidate_delivery_reference()
        if self.capability.get("role")=="A12" and name in ("prepare_cases","self_test"):
            result["workflow_hint"]=self.workflow_hint("prepare" if name=="prepare_cases" else "critic",
                "Repair the reported preparation or check error; respect any existing frozen contract.")
        return json.dumps(result, ensure_ascii=False)

    def execute(self, name, arguments, *, cancel_event=None, before_publish=None):
        if isinstance(arguments, str):
            arguments = json.loads(arguments)
        if not self.handles(name) or not isinstance(arguments, dict):
            raise ValueError("stage tool is not authorized")
        from policies.ours.tool_pool.agent import stage_runtime_revision
        if ("validator_revision" in self.capability
                and self.capability["validator_revision"] != stage_runtime_revision()):
            raise RuntimeError("issued validator changed; use the original stage runtime")
        if name == "packet_read":
            issued=self.workspace.parent/"capability.json"
            if issued.is_file():
                import hashlib
                record=json.loads(issued.read_text())
                for key,filename in (("packet_sha256","task_packet.json"),("stage_context_sha256","stage_context.json")):
                    if key in record and hashlib.sha256((self.workspace/"inputs"/filename).read_bytes()).hexdigest()!=record[key]:
                        raise RuntimeError("issued task packet changed: "+filename)
            from policies.ours.tool_pool.packet_reader import Reader, ProjectionError
            reader=Reader(self.workspace/"inputs",capability=self.capability,cancel_event=cancel_event,export_cache=self.record_exports)
            if reader.packet()["role"]!=self.capability["role"]:raise RuntimeError("stage tool role mismatch")
            if cancel_event is not None and cancel_event.is_set():raise InterruptedError("packet_read cancelled")
            try:
                return json.dumps(reader.query(arguments),ensure_ascii=False,allow_nan=False)
            except ProjectionError as exc:
                return self.error_response(name, exc)
        from .workspace_tools import finish_workspace_jobs
        # Publication never leaves a process in an old mount namespace.
        if before_publish:
            before_publish()
        finish_workspace_jobs(self.workspace, cancel=True)
        if name == "prepare_cases":
            if set(arguments) != {"problem_id"} or not isinstance(arguments["problem_id"], str):
                raise ValueError("prepare_cases requires only a declared problem_id; no paths or commands")
            from policies.ours.tool_pool.preparation import prepare, problem_capability, verify_prepared_request
            try:
                cfg = problem_capability(self.capability, self.workspace, arguments["problem_id"])
                result = dict(prepare(cfg, self.workspace, cancel_event))
                frozen = Path(cfg["root"])/"prepared.json"
                result["input_contract_frozen"] = False
                if frozen.is_file():
                    _, state = verify_prepared_request(cfg,self.workspace/"outputs/submission"/cfg["submission_relative"])
                    result.update(input_contract_frozen=True,preparation_version=state["version"])
                    result["workflow_hint"]=self.workflow_hint("critic",
                        "This problem's input contract and real cases are frozen. Inspect its prepared case preview, then complete critic and fixtures.")
                else:
                    result["workflow_hint"]=self.workflow_hint("prepare",
                        "No input contract was frozen. Resolve unavailable inputs or the reported extraction defect before querying frozen cases or writing the final critic.")
                return json.dumps(result)
            except ValueError as exc:
                return self.error_response(name,exc)
        from policies.ours.tool_pool.trusted_checks import run
        if set(arguments) - ({"problem_id"} if self.capability["role"] == "A12" else set()):
            raise ValueError("unsupported self_test arguments")
        result = dict(run(self.capability, self.workspace, arguments, cancel_event))
        if self.capability["role"]=="A12":
            result["workflow_hint"]=self.workflow_hint("critic",
                "This problem's current bytes passed; complete and check every other listed problem before submitting." if result.get("passed") else
                "Repair this problem's reported check defects and recheck final bytes; keep the frozen input contract unchanged.")
        return json.dumps(result)

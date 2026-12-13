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
        self.scripted = self.capability.get('stage_workflow') == 'scripted_v1'
        if self.scripted:
            from policies.ours.tool_pool.scripted_workflow import tool_schemas
            self.schemas = tool_schemas(self.workspace, self.capability)
            return
        if self.capability.get("role") == "A2":
            self.schemas.append(dict(name="prepare_cases", description=
                "Prepare real cases from the frozen host index using current target.json and prepare_inputs.py. "
                "Uses only inputs/problem.json. Target/preparer changes create a new version; critic-only changes reuse cases. "
                "Returns version, coverage, read-only bundle index and exclusion details. Shares this stage budget.",
                parameters=dict(type="object", properties={},
                                required=[], additionalProperties=False)))
        if self.capability.get("role") in ("A1", "A2", "A3", "A4", "A5"):
            analysis = self.capability["role"] == "A2"
            properties={k:dict(type="array",items=dict(type="string"),minItems=1) for k in ("record_assets","record_fields","records","sections","fields","tools","functions","cases","case_fields")}
            properties.update(source=dict(type="string"),
                view=dict(type="string",enum=["summary","full"]),full=dict(type="boolean"),
                offset=dict(type="integer",minimum=0,description="Use the exact returned next_query; do not guess page offsets."),
                version=dict(type="string",description="The unchanged query's export_version, never source_version. Prefer the returned next_query."))
            properties['tools']['description'] = 'Exact aliases from the issued tool catalog, not arbitrary version hashes; batch aliases for full contracts.'
            properties['fields']['description'] = 'First-level keys of selected sections only, not JSON Pointers; requires sections.'
            properties['source']['description'] = 'Exact registered source_id; functions optionally selects defined symbols.'
            properties['case_fields']['description'] = 'First-level fields of role-authorized decoded cases; requires cases.'
            properties["records"]["description"] = "L2 IDs: global:T01, global:T01:F01, global:tool:EXACT_VERSION, global:statistics, or direction:EXACT_Q equivalents. full retains L3 references."
            properties["record_fields"]["description"] = "Exact JSON Pointers relative to each selected record value; requires records. No expressions."
            properties["record_assets"]["description"] = "Explicit registered L3 asset IDs; summary describes, full reads only these assets as text or verified files."
            properties["sections"]["description"] = "Names in this role's available_sections, including issued stage guides. A2 guides, prepared and stage_status belong to A2 only."
            issued = self.workspace / "inputs/task_packet.json"
            if issued.is_file():
                packet = json.loads(issued.read_text())
                sections = set(packet["available_sections"])
                if analysis:
                    sections.add("prepared")
                properties["sections"]["items"]["enum"] = sorted(sections)
            if self.capability["role"] not in ("A2", "A3"):
                for key in ("cases", "case_fields"):
                    properties.pop(key)
            if self.capability["role"] in ("A1", "A2"):
                properties["material_fields"]=dict(type="array",items=dict(type="string"),minItems=1,
                    description="Decoded context keys only: the tool return is observation; args/kwargs are arguments. Exact available_fields are in a summary material read. entry_id/seed/outcome/program are separate metadata, not context fields.")
                properties.update(materials=dict(type="object",properties={k:dict(type="array",items=dict(type="string"),minItems=1) for k in ("operations","entry_ids")},
                    oneOf=[dict(required=["operations"]),dict(required=["entry_ids"])],additionalProperties=False))
            if analysis:
                properties.update(include_reference_diagnostics=dict(type="boolean"), reference_inventory=dict(type="boolean"))
            self.schemas.append(dict(name="packet_read",description="Read issued stage guides, bound execution traces/fragments, authorized stage facts, exact tool contracts, registered full sources or cases. A2 can read public history before preparation. Does not run candidates, prepare/freeze cases, publish inputs or change grants. Follow continuation: exported_complete is distinct from displayed_complete.",
                parameters=dict(type="object",properties=properties,additionalProperties=False)))
            if self.capability["role"] == "A2":
                self.schemas.append(dict(name="self_test", description=
                    "Check critic implementation on the 1–5 examples in self_test_cases.json. No arguments. "
                    "Uses current prepared inputs; never evaluates candidate tools or the full formal case set. "
                    "Correct a reported implementation error and retest; a pass is not READY.",
                    parameters=dict(type="object", properties={}, additionalProperties=False)))

    def handles(self, name):
        return any(s["name"] == name for s in self.schemas)

    @staticmethod
    def workflow_hint(step, message):
        from policies.ours.tool_pool.views import a2_guide_entry
        return dict(message=message, query=a2_guide_entry(step)["query"],
                    reading="Reuse the guide if already available; reread only when needed.")

    def failure_hint(self, failure):
        """Choose only from explicit Host/checker categories, never message text."""
        code, domain = failure.get("reason_code"), failure.get("error_domain")
        if code == "stage_finalized" or domain in ("lifecycle", "infrastructure", "integrity", "runtime", "isolation", "dependency"):
            return None
        if code in ("preparation_required", "preparation_stale", "publication_incomplete", "preparer_filtered_declared_case", "input_binding_invalid") or domain in ("preparer", "input_binding"):
            return self.workflow_hint("prepare", "Repair the reported extraction or binding defect, explicitly prepare the current inputs, then self_test.")
        if domain in ("critic", "self_test"):
            return self.workflow_hint("critic", "Correct the reported implementation or sample expectation, then self_test the current files.")
        if domain in ("target", "goal", "semantic_contract"):
            return self.workflow_hint("design", "Clarify this problem's reported goal or semantic contract; preserve the issued goal.")
        return None

    def error_response(self, name, error):
        """Render a failed request without repairing, rerunning or granting data."""
        result = dict(ok=False, error_type=type(error).__name__, error=getattr(error, "details", str(error)))
        result.update({key:getattr(error,key) for key in ("reason_code", "error_domain") if hasattr(error,key)})
        result.update(getattr(error, "location", {}))
        schema = next((s for s in self.schemas if s["name"] == name), None)
        if schema is not None:
            result["allowed_arguments"] = list(schema["parameters"]["properties"])
        if self.scripted and result.get('reason_code') == 'preparation_required':
            result['error'] = 'No prepared inputs exist yet. Submit stage_deliver with phase=design and target/prepare_inputs; Host prepares them automatically.'
        if name == "packet_read":
            result["query_hint"] = ("Use this role's available_sections. For pagination call next_query unchanged; "
                "version means export_version, not source_version. A changed query starts without offset/version. "
                "tools takes catalog aliases, not version hashes. sections+fields selects first-level keys. "
                "records+record_fields selects registered records and relative JSON Pointers. "
                "materials+material_fields selects actual decoded available_fields. cases+case_fields retains role permissions. "
                "source+functions uses registered source IDs. Do not mix projection selectors.")
        elif name == "self_test":
            result.update(passed=False, state="incomplete", returncode=None,
                          expected_arguments={})
        if self.capability.get("role")=="A2" and name in ("prepare_cases","self_test"):
            hint = self.failure_hint(result)
            if hint is not None:
                result["workflow_hint"] = hint
        return json.dumps(result, ensure_ascii=False)

    def execute(self, name, arguments, *, cancel_event=None, before_publish=None):
        if isinstance(arguments, str):
            arguments = json.loads(arguments)
        if self.scripted and isinstance(arguments, dict) and set(arguments) == {'arguments'}:
            # Some providers wrap an otherwise valid tool object once. This is
            # a lossless transport normalization, not permission to infer fields.
            from policies.ours.tool_pool.storage import load_json
            wrapped = arguments['arguments']
            arguments = load_json('tool_arguments.json', data=wrapped) if isinstance(wrapped, str) else wrapped
        if not self.handles(name) or not isinstance(arguments, dict):
            raise ValueError("stage tool is not authorized")
        schema = next(s for s in self.schemas if s["name"] == name)
        if set(arguments) - set(schema["parameters"]["properties"]):
            raise ValueError("unsupported stage tool arguments")
        from policies.ours.tool_pool.agent import stage_runtime_compatible
        if ("validator_revision" in self.capability
                and not stage_runtime_compatible(self.capability["validator_revision"])):
            raise RuntimeError("issued validator changed; use the original stage runtime")
        if self.scripted:
            from policies.ours.tool_pool.scripted_workflow import execute
            try:
                return json.dumps(execute(self.workspace, self.capability, name, arguments,
                                         cancel_event=cancel_event), ensure_ascii=False, allow_nan=False)
            except (ValueError, TypeError, KeyError, SyntaxError, FileNotFoundError) as exc:
                return self.error_response(name, exc)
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
        if self.capability.get("role") == "A2":
            from policies.ours.tool_pool.agent import require_active_stage
            try:
                require_active_stage(self.workspace.parent)
            except ValueError as exc:
                return self.error_response(name, exc)
        from .workspace_tools import finish_workspace_jobs
        # Publication never leaves a process in an old mount namespace.
        if before_publish:
            before_publish()
        finish_workspace_jobs(self.workspace, cancel=True)
        if name == "prepare_cases":
            if arguments:
                raise ValueError("prepare_cases takes no arguments")
            from policies.ours.tool_pool.preparation import prepare, problem_capability, verify_prepared_request
            try:
                cfg = problem_capability(self.capability, self.workspace)
                result = dict(prepare(cfg, self.workspace, cancel_event))
                frozen = Path(cfg["root"])/"prepared.json"
                result["input_contract_frozen"] = False
                if result["case_count"] > 0:
                    _, state = verify_prepared_request(cfg,self.workspace/"outputs/submission")
                    result.update(preparation_version=state["version"])
                    result["workflow_hint"]=self.workflow_hint("critic",
                        "Current preparation is published. Inspect the needed examples and references, implement offline scoring and real-call effects, then self_test on at most five examples.")
                else:
                    result["workflow_hint"]=self.workflow_hint("prepare",
                        "No input contract was frozen. Resolve unavailable inputs or the reported extraction defect before querying frozen cases or writing the final critic.")
                return json.dumps(result)
            except ValueError as exc:
                return self.error_response(name,exc)
        from policies.ours.tool_pool.trusted_checks import run
        if arguments:
            raise ValueError("unsupported self_test arguments")
        try:
            result = dict(run(self.capability, self.workspace, arguments, cancel_event))
        except ValueError as exc:
            return self.error_response(name, exc)
        if self.capability["role"]=="A2":
            hint = (self.workflow_hint("critic", "This problem's current bytes passed; submit the current prepared delivery.")
                if result.get("passed") else self.failure_hint(next(iter(result.get("failures", [])), {})))
            if hint is not None:
                result["workflow_hint"] = hint
        return json.dumps(result)

"""Offline replay of scripted reads/delivery. Never invokes a model or simulator.

Inputs: the completed S5 experiment's public stage workspace and archived outputs.
Outputs: auditable prompt assembly, new deliveries, equivalence and CPU checks.
"""
import argparse
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys

PROJECT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT))
from policies.ours.tool_pool.scripted_stage import (
    handle_action, materialize_delivery, render_request, resource_catalog,
)


def read(path):
    return json.loads(Path(path).read_text())


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def payload_from_delivery(role, root):
    if role == "A2":
        payload = dict(target=read(root / "target.json"), prepare_inputs=(root / "prepare_inputs.py").read_text(),
                       critic=read(root / "critic.json"), critic_code=(root / "critic.py").read_text(),
                       self_test_cases=read(root / "self_test_cases.json"))
        if (root / "direction_notes.json").is_file():
            payload["direction_notes"] = read(root / "direction_notes.json")
        return payload
    return dict(candidates=[dict(code=(root / name / "tool.py").read_text(), card=read(root / name / "card.json"))
                            for name in read(root / "submit.json")["candidates"]])


def equivalence(original, generated):
    old = {str(p.relative_to(original)) for p in original.rglob("*") if p.is_file()}
    new = {str(p.relative_to(generated)) for p in generated.rglob("*") if p.is_file()}
    if old != new:
        raise ValueError("delivery file set changed: " + str(old ^ new))
    rows = []
    for name in sorted(old):
        a, b = original / name, generated / name
        same = a.read_bytes() == b.read_bytes() if name.endswith(".py") else read(a) == read(b)
        rows.append(dict(file=name, same=same, comparison="bytes" if name.endswith(".py") else "JSON value",
                         original_sha256=sha(a), generated_sha256=sha(b)))
    if not all(r["same"] for r in rows):
        raise ValueError("delivery content changed")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", type=Path, default=PROJECT / "Ours_Stage_Independent_Experiment_20261212")
    parser.add_argument("--workspace", type=Path, default=Path("/data-training/lyt/outputs/ours_stage_independent_20261212/S5/task12_o02_p01/repeat_2/chain/ours/tasks/task_12/stages/outer_02/problems/p01/target_critic/workspace"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--calls-root", type=Path, default=Path("/data-training/lyt/outputs/ours_scripted_stage_cpu_20261212"))
    args = parser.parse_args()
    out = args.output.resolve()
    if out.exists():
        raise FileExistsError("use a new output directory: " + str(out))
    packet_path = args.workspace / "inputs/task_packet.json"
    packet = read(packet_path)
    catalog = resource_catalog(packet)
    # Explicit task-specific selector for this replay, NOT automatic inference or
    # a template learned from the accepted answer. All named functions are public
    # consumers from the already issued incumbent program.
    catalog["consumer_functions"] = dict(source="incumbent", functions=[
        "p03_grade", "grade_grip", "win_start", "win_cmd", "reach_and_grasp", "pull_door"])
    selected = ["fact:objective", "fact:evidence_mapping", "fact:coordinate_definitions",
                "fact:reference_capabilities", "fact:a2_guide_design", "tool:pool_tool_01", "consumer_functions"]
    action = {"read": selected}
    bundle = handle_action(action, role="A2", inputs_root=args.workspace / "inputs", catalog=catalog,
                           destination=out / "unused", max_read_bytes=250_000)
    write(out / "input/example_read_action.json", action)
    write(out / "input/read_plan.json", {k: catalog[k] for k in selected})
    write(out / "input/bundle.json", bundle["resources"])
    write(out / "input/read_audit.json", bundle["audit"])
    instruction = (
        "A2 design step: define the issued capability without shrinking its consumer requirements. "
        "Return deliver with target (business I/O, units, availability and public context bindings) "
        "and prepare_inputs (Python source defining prepare_inputs(context)). "
        "Host materializes target.json/prepare_inputs.py, prepares cases and supplies the next critic step. "
        "Request missing published resources in one read action. This offline sample demonstrates "
        "input assembly only; a production runner must supply the complete short business schema."
    )
    prompt = render_request("A2", instruction, bundle, catalog)
    (out / "input/model_request.json").write_text(prompt + "\n")
    write(out / "input/provenance.json", dict(workspace=str(args.workspace), packet_sha256=sha(packet_path),
        old_brief_sha256=sha(args.workspace / "inputs/brief.md"), task_specific_selectors=True,
        accepted_answers_used_for_prompt=False, original_workspace_modified=False,
        source_file_access="Reader registration, role checks and source hash verification"))
    reports = []
    for repeat, role, stage in [(1, "A2", "target_critic"), (2, "A2", "target_critic"), (1, "A3", "inner_01")]:
        source = args.history / f"deliveries/S5/task12_o02_p01/repeat_{repeat}/chain/outer_02/problems/p01/{stage}/submission"
        payload = payload_from_delivery(role, source)
        name = f"S5_repeat_{repeat}_{role}"
        write(out / "payloads" / (name + ".json"), {"deliver": payload})
        # Bind the preview from this exact historical A2 attempt. case_ref and
        # case_id are distinct; the normal validator accepts both registered IDs.
        state = read(args.history / f"results/S5/task12_o02_p01/repeat_{repeat}/chain/accepted_problem_state.json")
        prepared = Path(state["source_submission"]).parent / "workspace/inputs/prepared/p01/bundle.json"
        preview = read(prepared)["preview"]
        case_refs = [v[k] for v in preview for k in ("case_id", "case_ref")]
        generated = out / "deliveries" / name
        receipt = materialize_delivery(role, payload, generated, case_refs=case_refs)
        rows = equivalence(source, generated)
        if role == "A2":
            # Reproduce the missing-fixed-fields error mechanically, without a
            # model repair. Scientific scoring fields remain exactly identical.
            reduced = copy.deepcopy(payload)
            reduced["critic"]["scoring"].pop("direction")
            reduced["critic"]["scoring"].pop("aggregation")
            fallback = out / "fixed_field_recovery" / name
            materialize_delivery(role, reduced, fallback, case_refs=case_refs)
            fixed_rows = equivalence(source, fallback)
        else:
            fixed_rows = None
        reports.append(dict(name=name, source=str(source), prepared_bundle=str(prepared),
                            prepared_bundle_sha256=sha(prepared), receipt=receipt, equivalence=rows,
                            missing_fixed_fields_recovery=fixed_rows))
    write(out / "validation/delivery_equivalence.json", reports)
    # Exercise the delivered critic through the same isolated production worker
    # on existing independent probes. No scientific contract or expectation edit.
    spec = importlib.util.spec_from_file_location("scripted_check_a2", args.history / "independent_checks/check_a2.py")
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    state = read(args.history / "results/S5/task12_o02_p01/repeat_1/chain/accepted_problem_state.json")
    generated = out / "deliveries/S5_repeat_1_A2"
    # Acceptance adds these three Host-owned identity/direction fields. The
    # submitted scientific target must stay identical, including all other keys.
    original_target = {k: v for k, v in state["target"].items() if k not in ("Q", "primary_Q", "target_id")}
    if original_target != read(generated / "target.json"):
        raise ValueError("accepted target differs from replayed target")
    state["critic_code"] = (generated / "critic.py").read_text()
    probes_path = args.history / "independent_checks/S5_r1_A2_probes.json"
    result = checker.examine(state, read(probes_path), out / "validation/independent_a2.json",
                             calls_root=args.calls_root / hashlib.sha256(str(out).encode()).hexdigest()[:16])
    # Production isolation requires runtime work under /data-training. Copy its
    # reviewable CPU receipts back to the user-requested project record folder.
    calls_root = args.calls_root / hashlib.sha256(str(out).encode()).hexdigest()[:16]
    for path in calls_root.rglob("*"):
        if path.is_file():
            if path.is_symlink() or path.stat().st_size >= 100_000_000:
                raise ValueError("invalid CPU archive file: " + str(path))
            destination = out / "validation/isolated_calls" / path.relative_to(calls_root)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, destination)
    summary = dict(model_calls=0, simulator_calls=0, provider_token_usage=None,
        deliveries_replayed=len(reports), all_deliveries_equivalent=True,
        independent_a2=dict(passed=result["passed"], total=len(result["rows"]), passed_count=sum(r["passed"] for r in result["rows"]), probes_sha256=sha(probes_path)),
        input_assembly=dict(old_brief_bytes=(args.workspace / "inputs/brief.md").stat().st_size,
                            selected_bundle_bytes=bundle["audit"]["model_bytes"],
                            example_prompt_bytes=len(prompt.encode()),
                            selected_resources=len(selected),
                            token_reduction_measured=False, full_stage_quality_tested=False),
        limitations=["Historical answers are replay inputs for transport validation, not new model generations.",
                     "Equivalent output preserves known historical scientific defects too; no new quality claim.",
                     "The example prompt selects relevant material; it is not evidence that omitted materials are unnecessary.",
                     "A2 preparation, receipt binding, repair scheduling and model transport are not yet connected to this adapter.",
                     "A3 files are checked and compared; no new A3 candidate evaluation is run."])
    write(out / "validation/summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False))
    if not result["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

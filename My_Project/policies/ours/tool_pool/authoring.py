"""A12-only deterministic authoring conveniences. Never import submitted code.

Scientific inputs, independent answers, thresholds and event evidence are supplied
by the caller. The emitted records use the existing fixture protocol unchanged.
"""
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path

if __package__:
    from .ours_critic_api import normalize_effect_checkpoint
    from .delivery import problem_manifest_reference, effect_checkpoint
    from .validation import (A12_SIGNATURES, IO_FIELDS, FIXTURE_EXPECTATIONS,
        FIXTURE_ROLES, ANSWER_SOURCES, CLASSIFICATIONS, EFFECT_STATUSES, GATE_PROBES, fixture_expectation,
        TARGET_REQUIRED_FIELDS, METRIC_REQUIRED_FIELDS, METRIC_ROLES, METRIC_SCOPES, METRIC_MISSING, MAX_FIXTURES, GATE_OPERATORS, context_binding_reference)
else:
    from ours_critic_api import normalize_effect_checkpoint
    from ours_delivery import problem_manifest_reference, effect_checkpoint
    from validation import (A12_SIGNATURES, IO_FIELDS, FIXTURE_EXPECTATIONS,
        FIXTURE_ROLES, ANSWER_SOURCES, CLASSIFICATIONS, EFFECT_STATUSES, GATE_PROBES, fixture_expectation,
        TARGET_REQUIRED_FIELDS, METRIC_REQUIRED_FIELDS, METRIC_ROLES, METRIC_SCOPES, METRIC_MISSING, MAX_FIXTURES, GATE_OPERATORS, context_binding_reference)


def _codec(value):
    if __package__:
        from ..runtime import encode
    else:
        from public_codec import encode
    return encode(deepcopy(value))


def _record(kind, *, expected, answer_source, fixture_id=None, **fields):
    if not isinstance(expected, dict) or not expected or set(expected)-set(FIXTURE_EXPECTATIONS[kind]):
        raise ValueError("/expected requires " + kind + " fields " + str(FIXTURE_EXPECTATIONS[kind]))
    if not isinstance(answer_source, dict) or answer_source.get("kind") not in ANSWER_SOURCES or not str(answer_source.get("explanation", "")).strip():
        raise ValueError("/answer_source requires an independent kind and explanation")
    fixture_expectation(dict(expected=expected,answer_source=answer_source,**fields),kind)
    row=deepcopy(dict(expected=expected, answer_source=answer_source, **fields))
    for key in ("case", "output", "event", "references"):
        if key in row:row[key]=_codec(row[key])
    digest=hashlib.sha256(json.dumps(row, sort_keys=True, allow_nan=False).encode()).hexdigest()
    row["id"]=fixture_id if fixture_id is not None else "fixture_"+digest[:24]
    if not isinstance(row["id"], str) or not row["id"]:
        raise ValueError("/id must be nonempty text")
    return row


def _case_source(case_ref, case):
    if (case_ref is None)==(case is None):
        raise ValueError("provide exactly one explicit case_ref or case={inputs,context}")
    if case_ref is not None:
        if not isinstance(case_ref, str) or not case_ref:raise ValueError("invalid case_ref")
        return dict(case_ref=case_ref)
    if not isinstance(case, dict) or set(case)!={"inputs","context"}:
        raise ValueError("synthetic case requires inputs and context")
    return dict(case=case)


def output_fixture(*, output, role, expected, answer_source, case_ref=None, case=None,
                   references=None, pair_id=None, fixture_id=None, gate_cases=None, atol=None):
    if role not in FIXTURE_ROLES:raise ValueError("/role must be " + str(FIXTURE_ROLES))
    fields=dict(_case_source(case_ref,case), output=output,role=role)
    if role in ("better","worse") and (not isinstance(pair_id,str) or not pair_id):
        raise ValueError("/pair_id is explicit and required for better/worse")
    if pair_id is not None:fields["pair_id"]=pair_id
    if references is not None:fields["references"]=references
    if gate_cases is not None:fields["gate_cases"]=gate_cases
    if atol is not None:fields["atol"]=atol
    return _record("output",expected=expected,answer_source=answer_source,fixture_id=fixture_id,**fields)


def classification_fixture(*, expected, answer_source, case_ref=None, case=None,
                           references=None, fixture_id=None):
    if not isinstance(expected,dict) or expected.get("evaluation_status") not in CLASSIFICATIONS:
        raise ValueError("/expected/evaluation_status must be " + str(CLASSIFICATIONS))
    fields=_case_source(case_ref,case)
    if references is not None:fields["references"]=references
    return _record("classification",expected=expected,answer_source=answer_source,fixture_id=fixture_id,**fields)


def event_fixture(*, checker, public_context, subjects, reached, expected, answer_source,
                  references, fixture_id=None, case_ref=None, gate_cases=None, atol=None, checkpoint_details=None):
    checkpoint=effect_checkpoint(checker["goal_kind"],checker["checkpoint"])
    if type(reached) is not bool:raise ValueError("/event/checkpoint/reached requires explicit bool")
    if not isinstance(expected,dict) or expected.get("status") not in EFFECT_STATUSES:raise ValueError("/expected/status is required")
    if not isinstance(references,dict) or not isinstance(public_context,dict) or not isinstance(subjects,list):
        raise ValueError("event public_context/subjects/references must be explicit")
    if any(not isinstance(s,dict) or not {"inputs","output","subject_role"}<=s.keys() for s in subjects):
        raise ValueError("/event/subjects requires explicit inputs/output/subject_role")
    details={} if checkpoint_details is None else checkpoint_details
    if not isinstance(details,dict) or details.keys() - normalize_effect_checkpoint({}).keys():
        raise ValueError("checkpoint_details permits only ref, seq, operation_invocation_id and operations")
    event=dict(checker_id=checker["checker_id"],goal_kind=checker["goal_kind"],
               checkpoint=normalize_effect_checkpoint(dict(details,reached=reached,event=checkpoint)),
               public_context=public_context,subjects=subjects)
    fields=dict(event=event,references=references)
    if case_ref is not None:fields["case_ref"]=case_ref
    if gate_cases is not None:fields["gate_cases"]=gate_cases
    if atol is not None:fields["atol"]=atol
    return _record("event",expected=expected,answer_source=answer_source,fixture_id=fixture_id,**fields)


def prepared_case(problem_id, case_ref, *, inputs_root=None):
    if __package__:
        from .case_data import load_prepared_case
    else:
        from case_data import load_prepared_case
    loaded=load_prepared_case(problem_id,case_ref,inputs_root=inputs_root,
                              include_reference_diagnostics=False,make_critic_api=False)
    return deepcopy(dict(inputs=loaded.case.inputs,context=loaded.case.context))


def bind_parameter(critic, *, parameter, metric, value):
    """One explicit value generates parameters[name] and a literal gate threshold."""
    if not isinstance(parameter,str) or not parameter or type(value) not in (int,float) or not math.isfinite(value):
        raise ValueError("binding requires an explicit parameter name and finite numeric value")
    result=deepcopy(critic);matches=[m for m in result["metrics"] if m["name"]==metric]
    if len(matches)!=1 or matches[0]["role"]!="gate":raise ValueError("binding must select one declared gate metric")
    parameters=result.setdefault("parameters",{})
    if parameter in parameters and (type(parameters[parameter]) is not type(value) or parameters[parameter]!=value):
        raise ValueError("conflicting explicit parameter binding: "+parameter)
    if "threshold" in matches[0] and (type(matches[0]["threshold"]) not in (int,float) or matches[0]["threshold"]!=value):
        raise ValueError("conflicting literal threshold binding: "+metric)
    parameters[parameter]=value;matches[0]["threshold"]=value
    return result


def coverage_summary(fixtures):
    return dict(records=len(fixtures),ids=[f["id"] for f in fixtures],
                gate_probes={name:sorted({f.get("gate_cases",{}).get(name) for f in fixtures if name in f.get("gate_cases",{})})
                             for name in sorted({k for f in fixtures for k in f.get("gate_cases",{})})})


def write_fixtures(path, fixtures):
    ids=[f["id"] for f in fixtures]
    if not 1<=len(ids)<=MAX_FIXTURES or len(ids)!=len(set(ids)):raise ValueError("fixtures require 1–"+str(MAX_FIXTURES)+" distinct IDs")
    Path(path).write_text("".join(json.dumps(f,ensure_ascii=False,allow_nan=False)+"\n" for f in fixtures))
    return coverage_summary(fixtures)


def reference():
    """Format reference generated from the same mechanical metadata as validation."""
    import inspect
    if __package__:
        from .critic_math import rotate_vector_xyzw
    else:
        from critic_math import rotate_vector_xyzw
    return dict(files=dict(problems=problem_manifest_reference(),per_problem="Only for actual listed problems",
        target=list(TARGET_REQUIRED_FIELDS),preparer="prepare_inputs.py",critic="critic.json + critic.py",fixtures="critic_fixtures.jsonl"),
        signatures={name: name+"("+",".join(args)+")" for name,args in A12_SIGNATURES.items()},
        returns=dict(prepare_inputs="decoded anchor context, with optional Host-selected public_bindings -> directly return the input_schema dictionary; no inputs/context wrapper; Host binds public context",
            classify_case=dict(evaluation_status=list(CLASSIFICATIONS),reason="text"),
            evaluate=dict(score="finite nonnegative number, never bool",ready="strict bool",measurements="dict"),
            check_effect=dict(status=list(EFFECT_STATUSES),measurements="dict",reason="text")),
        io_fields=list(IO_FIELDS),
        context_bindings=context_binding_reference(),
        numerical_helpers=dict(rotate_vector_xyzw=dict(signature="rotate_vector_xyzw"+str(inspect.signature(rotate_vector_xyzw)),
            semantic=inspect.getdoc(rotate_vector_xyzw))),
        schemas="JSON Schema 2020-12; ndarray={__ours_array__:true,dtype,shape,items}, tuple={__ours_tuple__:[...]}; normal/rejection disjoint; undeclared rejection and handling are null",
        loading="authoring.prepared_case(problem_id,case_ref) reuses load_prepared_case and returns independent decoded inputs/context. Classifier sees public inputs/context and required references, no output/seed/old result.",
        published_inputs=dict(bundle_fields=["version","preview","preparation_contract","prepare_sha256","input_schemas","summary"],
            summary="Deterministic preparation counts, seed coverage and exclusions; not critic score, READY or task success. Durations remain native/Host diagnostics only.",
            helper_query=dict(source="helper:authoring.py",functions=["event_fixture"]),
            input_schemas="sample structure previews, not the input contract",
            reference_profiles_file="stage_context.json field relative to inputs/; references section offers exact profiles",
            not_tested="explicit uncovered branches/checkers, never acceptance",
            normalize="from ours_delivery import normalize_critic; normalize_critic(config,profiles,primary_Q)['effect_checkers'] supplies declared checker metadata. Without a catalog this validates format/kind pairing only; public_operations=complete_names checks authorized public function names. Formal self_test and freezing always check that complete catalog."),
        fixtures=dict(max_records=MAX_FIXTURES,expected_fields={k:list(v) for k,v in FIXTURE_EXPECTATIONS.items()},output_roles=list(FIXTURE_ROLES),answer_source_kinds=list(ANSWER_SOURCES),
            gate_probes=list(GATE_PROBES),case="exactly one case_ref or synthetic case:{inputs,context}; event needs no dummy case",
            independent="expected and answer_source:{kind,explanation} supplied explicitly; never compute answers through the tested critic/candidate",
            pair="better/worse: explicit same pair_id, identical case/context/references, different outputs; boundary requires expected.ready",
            atol="optional finite nonnegative TOP-LEVEL atol, assertion only; never a relaxation of gate/READY thresholds",
            references="synthetic references explicitly give available, semantic, frame, unit, value/reason, matching declared IDs; no invented availability",
            event="event_fixture(checker=declared effect_checkers entry, public_context,subjects=[{inputs,output,subject_role}],reached=explicit bool,references,expected,answer_source)",
            coverage="original better/worse+boundary and every necessary gate satisfied/boundary/failed/missing remain required; not_tested is not passed"),
        critic=dict(metrics=dict(required_fields=list(METRIC_REQUIRED_FIELDS),roles=list(METRIC_ROLES),scopes=list(METRIC_SCOPES),
                                 missing=list(METRIC_MISSING),gate_operators=list(GATE_OPERATORS),gate="add finite literal threshold; optional output_pointer"),
            parameters="bind_parameter(critic,parameter=...,metric=...,value=explicit_value) generates parameters and literal threshold; critic uses api.parameters, no Python defaults",
            references="profile, required:bool, optional name; subject entity_id/entity_binding or robot_id for robot references. visible_mask/visible_geometry require camera_binding+time_binding; camera_state requires camera subject+time_binding. Dynamic units explicit; sample_phase before/after/terminal",
            effects="optional list: name,kind,checkpoint,subject_role/subject_roles,references (reference NAMES). A default effect is output_quality/subject_output_available. Output quality permits only that checkpoint. execution_effect requires explicit consumer_completed or after_<public function name> from the complete authorized public catalog, not a version/alias/path or observed trace subset. Explicit null, unknown names and mixed kind/checkpoint pairs are rejected; no automatic correction. Normalize via the shared effect_checkpoint/normalize_critic. No execution_effect is invented.",
            objects="case is an object: case.inputs/case.context are dictionaries. api.resolve(name): available/value/semantic/frame/unit; event.public_context dict, subjects objects .inputs/.output/.subject_role, checkpoint .reached/.event/.ref/.seq/.operation_invocation_id/.operations. Operations remain dictionaries and contain only the downstream window visible at this checkpoint. Unmet event roles/checkpoint/required references produce Host unknown without calling checker.",
            checkpoint_details=dict(defaults=normalize_effect_checkpoint({}),
                format="event_fixture checkpoint_details optionally supplies ref/operation_invocation_id (null or nonempty text), seq (null or positive integer, not bool), operations (list of dictionaries). Supplied operation started_seq/finished_seq must be positive integers with start < finish; finish cannot exceed a supplied checkpoint seq. Cannot override reached/event/checker_id/goal_kind. Synthetic metadata is not Host evidence.")),
        lifecycle="Zero problems: submit the manifest and short integration_note for Host acceptance; no critic self_test. Actual problems: first successful prepare freezes problem/use_plan,target,preparer and full real cases; then critic/independent fixtures; native self_test must pass current bytes, original accept_critic freezes epoch. stage_status.manifest_valid reports current format only; checked_current_bytes is per problem, not final A12 acceptance. Unfinished other declarations do not invalidate this problem's receipt. No automatic unfreezing or deletion of already-prepared problems.",
        example=dict(case=dict(inputs=dict(value=7),context=dict(operation="recorded_numeric_read")),output=dict(value=7),role="example",
            expected=dict(measurements=dict(value=7)),answer_source=dict(kind="analytic_literal",explanation="The explicitly supplied integer 7 is unchanged; an interface example, not a task threshold.")))


def reference_for_step(step):
    """Fixed projections of the same authoritative reference, never new schemas."""
    full = reference()
    if step == "diagnose":
        return dict(manifest=full["files"]["problems"], lifecycle=full["lifecycle"])
    if step == "design":
        return dict(target=full["files"]["target"], io_fields=full["io_fields"], schemas=full["schemas"],
                    context_bindings=full["context_bindings"],
                    critic={key:full["critic"][key] for key in ("metrics", "parameters", "references", "effects")})
    if step == "prepare":
        return dict(signature=full["signatures"]["prepare_inputs"], returns=full["returns"]["prepare_inputs"],
                    io_fields=full["io_fields"], schemas=full["schemas"], loading=full["loading"], lifecycle=full["lifecycle"],
                    context_bindings=full["context_bindings"],
                    published_inputs={key:full["published_inputs"][key] for key in ("bundle_fields", "summary", "input_schemas")})
    if step == "critic":
        return dict(signatures={key:value for key,value in full["signatures"].items() if key!="prepare_inputs"},
                    returns={key:value for key,value in full["returns"].items() if key!="prepare_inputs"},
                    fixtures=full["fixtures"], critic=full["critic"], published_inputs=full["published_inputs"],
                    numerical_helpers=full["numerical_helpers"],
                    lifecycle=full["lifecycle"], example=full["example"])
    raise ValueError("unknown A12 authoring step: " + str(step))

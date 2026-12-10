"""A2-only deterministic authoring conveniences. Never import submitted code.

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
    from .delivery import a2_submission_reference, effect_checkpoint
    from .validation import (CRITIC_SIGNATURES, IO_FIELDS, FIXTURE_EXPECTATIONS,
        FIXTURE_ROLES, ANSWER_SOURCES, CLASSIFICATIONS, EFFECT_STATUSES, GATE_PROBES, fixture_expectation,
        TARGET_REQUIRED_FIELDS, METRIC_REQUIRED_FIELDS, METRIC_ROLES, METRIC_SCOPES, METRIC_MISSING, MAX_FIXTURES, GATE_OPERATORS, context_binding_reference)
else:
    from ours_critic_api import normalize_effect_checkpoint
    from ours_delivery import a2_submission_reference, effect_checkpoint
    from validation import (CRITIC_SIGNATURES, IO_FIELDS, FIXTURE_EXPECTATIONS,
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
                   references=None, pair_id=None, fixture_id=None, atol=None):
    if role not in FIXTURE_ROLES:raise ValueError("/role must be " + str(FIXTURE_ROLES))
    fields=dict(_case_source(case_ref,case), output=output,role=role)
    if role in ("better","worse") and (not isinstance(pair_id,str) or not pair_id):
        raise ValueError("/pair_id is explicit and required for better/worse")
    if pair_id is not None:fields["pair_id"]=pair_id
    if references is not None:fields["references"]=references
    if atol is not None:fields["atol"]=atol
    return _record("output",expected=expected,answer_source=answer_source,fixture_id=fixture_id,**fields)


def classification_fixture(*, expected, answer_source, case_ref=None, case=None,
                           references=None, fixture_id=None, prepare_from_context=False):
    if type(prepare_from_context) is not bool:
        raise ValueError("/prepare_from_context must be a boolean")
    if not isinstance(expected,dict) or expected.get("evaluation_status") not in CLASSIFICATIONS:
        raise ValueError("/expected/evaluation_status must be " + str(CLASSIFICATIONS))
    fields=_case_source(case_ref,case)
    if prepare_from_context:
        fields["prepare_from_context"] = True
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


def paired_output_quality_fixtures(*, case, output, checker, references,
                                   output_expected, event_expected, answer_source,
                                   role="example", pair_id=None, gate_cases=None):
    """Construct independent offline/online records from caller-supplied answers.

    Full references belong to evaluate; only declared reference_ids go online.
    Multi-subject and action checkpoints use event_fixture directly.
    """
    if effect_checkpoint(checker["goal_kind"], checker["checkpoint"]) != "subject_output_available":
        raise ValueError("paired output quality requires subject_output_available")
    roles = checker.get("subject_roles") or [checker.get("subject_role")]
    if checker["goal_kind"] != "output_quality" or len(roles) != 1 or not isinstance(roles[0], str):
        raise ValueError("paired output quality requires one declared subject role")
    offline = output_fixture(case=case, output=output, role=role, pair_id=pair_id,
        expected=output_expected, answer_source=answer_source, references=references)
    online = event_fixture(checker=checker, public_context=case["context"],
        subjects=[dict(inputs=case["inputs"], output=output, subject_role=roles[0])], reached=True,
        references={key: references[key] for key in checker["reference_ids"]},
        expected=event_expected, answer_source=answer_source, gate_cases=gate_cases)
    return offline, online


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
                independent_preparation_branches=sorted({f["expected"]["evaluation_status"] for f in fixtures
                    if f.get("prepare_from_context") is True and "case" in f}),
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
        from . import critic_math
    else:
        import critic_math
    helpers = {name: dict(signature=name+str(inspect.signature(getattr(critic_math,name))),
        semantic=inspect.getdoc(getattr(critic_math,name))) for name in
        ("finite_array","distance3","rotate_vector_xyzw","direction_error","orientation_error_xyzw",
         "axial_transverse","boundary_distance","score_result","effect_result")}
    return dict(files=dict(submit=a2_submission_reference(),problem="Immutable inputs/problem.json",
        target=list(TARGET_REQUIRED_FIELDS),preparer="prepare_inputs.py",critic="critic.json + critic.py",fixtures="critic_fixtures.jsonl"),
        signatures={name: name+"("+",".join(args)+")" for name,args in CRITIC_SIGNATURES.items()},
        returns=dict(prepare_inputs="public_context(decoded anchor), optionally public_bindings; directly return input_schema dictionary. Host capture_stamp/input_frame/_reference_entity are not business inputs. InputUnavailable only for missing/undecodable required evidence or declared out-of-domain inputs, not valid difficult/rejection cases",
            classify_case=dict(evaluation_status=list(CLASSIFICATIONS),reason="text"),
            evaluate=dict(score="finite nonnegative number, never bool",measurements="dict"),
            check_effect=dict(status=list(EFFECT_STATUSES),measurements="dict",reason="text")),
        io_fields=list(IO_FIELDS),
        context_bindings=context_binding_reference(),
        numerical_helpers=helpers,
        schemas="JSON Schema 2020-12; ndarray={__ours_array__:true,dtype,shape,items}, tuple={__ours_tuple__:[...]}; normal/rejection disjoint; undeclared rejection and handling are null",
        loading="authoring.prepared_case(problem_id,case_ref) reuses load_prepared_case and returns a deep-copy of already prepared inputs/context; replay is not an independent expected answer. Classifier sees public inputs/context and required references, no output/seed/old result.",
        published_inputs=dict(bundle_fields=["version","preview","preparation_contract","prepare_sha256","input_schemas","summary"],
            summary="Deterministic preparation counts, seed coverage and exclusions; not critic score, READY or task success. Durations remain native/Host diagnostics only.",
            helper_query=dict(source="helper:authoring.py",functions=["event_fixture", "classification_fixture", "paired_output_quality_fixtures"]),
            input_schemas="sample structure previews, not the input contract",
            reference_profiles_file="stage_context.json field relative to inputs/; references section offers exact profiles",
            not_tested="explicit uncovered branches/checkers, never acceptance",
            normalize="from ours_delivery import normalize_critic; normalize_critic(config,profiles,primary_Q)['effect_checkers'] supplies declared checker metadata. Without a catalog this validates format/kind pairing only; public_operations=complete_names checks authorized public function names. Formal self_test and freezing always check that complete catalog."),
        fixtures=dict(max_records=MAX_FIXTURES,expected_fields={k:list(v) for k,v in FIXTURE_EXPECTATIONS.items()},output_roles=list(FIXTURE_ROLES),answer_source_kinds=list(ANSWER_SOURCES),
            gate_probes=list(GATE_PROBES),gate_cases="gate_cases applies only to event fixtures; paired helper forwards it only to the event.",case="exactly one case_ref or synthetic case:{inputs,context}; event needs no dummy case",
            preparation_chain="classification_fixture(..., prepare_from_context=True, case={inputs: independent_expected_extraction, context: independent_public_source}); actual isolated preparer output is checked before classify. New deliveries require an independent synthetic quality chain and, when rejection is declared, an expected_rejection chain. case_ref replay does not replace these answers.",
            paired_output_quality="paired_output_quality_fixtures(case,output,checker,references,output_expected,event_expected,answer_source) is keyword-only and emits two existing independent fixtures. evaluate gets full references; event gets only checker.reference_ids. Caller supplies both answers; one subject and subject_output_available only. gate_cases is forwarded only to the event.",
            independent="expected and answer_source:{kind,explanation} supplied explicitly; never compute answers through the tested critic/candidate",
            pair="better/worse: explicit same pair_id, identical case/context/references, exactly one normal better and one normal worse, different outputs with independent numeric answers",
            atol="optional finite nonnegative TOP-LEVEL atol, assertion only; never a relaxation of gate/READY thresholds",
            references="synthetic references explicitly give available, semantic, frame, unit, value/reason, matching declared IDs; no invented availability",
            event="event_fixture(checker=declared effect_checkers entry, public_context,subjects=[{inputs,output,subject_role}],reached=explicit bool,references,expected,answer_source,gate_cases=optional_event_probes)",
            coverage="At least one same-input functional better/worse pair. Boundary optional. Effect gates require satisfied/boundary/failed/missing probes; not_tested is not passed"),
        critic=dict(scoring=dict(required_fields=["direction","aggregation","ready_threshold","description"],
            direction="higher_is_better",aggregation="seed_balanced_mean",ready_threshold="finite positive number; no default or normalization",
            description="nonempty bounded formula, scale, functional meaning and threshold justification"), metrics=dict(required_fields=list(METRIC_REQUIRED_FIELDS),roles=list(METRIC_ROLES),scopes=list(METRIC_SCOPES),
                                 missing=list(METRIC_MISSING),gate_operators=list(GATE_OPERATORS),gate="add finite literal threshold; optional output_pointer. Gate only for effect scopes, never quality. Functional defects belong in score. Use evidence-based units, never private task thresholds"),
            parameters="bind_parameter(critic,parameter=...,metric=...,value=explicit_value) generates parameters and literal threshold; critic uses api.parameters, no Python defaults",
            references="profile, required:bool, optional name; subject entity_id/entity_binding or robot_id for robot references. visible_mask/visible_geometry require camera_binding+time_binding; reserved context.input_frame is Host anchor binding metadata, not required public tool input. camera_state requires camera subject+time_binding. Dynamic units explicit; sample_phase before/after/terminal",
            effects="optional list: name,kind,checkpoint,subject_role/subject_roles,references (reference NAMES). A default effect is output_quality/subject_output_available. Output quality permits only that checkpoint. execution_effect requires explicit consumer_completed or after_<public function name> from the complete authorized public catalog, not a version/alias/path or observed trace subset. Explicit null, unknown names and mixed kind/checkpoint pairs are rejected; no automatic correction. Normalize via the shared effect_checkpoint/normalize_critic. No execution_effect is invented.",
            objects="case is an object: case.inputs/case.context are dictionaries. api.resolve(name): available/value/semantic/frame/unit; event.public_context dict, subjects objects .inputs/.output/.subject_role, checkpoint .reached/.event/.ref/.seq/.operation_invocation_id/.operations. Operations remain dictionaries and contain only the downstream window visible at this checkpoint. Unmet event roles/checkpoint/required references produce Host unknown without calling checker.",
            checkpoint_details=dict(defaults=normalize_effect_checkpoint({}),
                format="event_fixture checkpoint_details optionally supplies ref/operation_invocation_id (null or nonempty text), seq (null or positive integer, not bool), operations (list of dictionaries). Supplied operation started_seq/finished_seq must be positive integers with start < finish; finish cannot exceed a supplied checkpoint seq. Cannot override reached/event/checker_id/goal_kind. Synthetic metadata is not Host evidence.")),
        lifecycle="Single issued A1 goal. prepare_cases publishes a current immutable version, without freezing drafts. Changing target/preparer requires a new preparation; critic-only repairs reuse cases. Write submit.json prepared before self_test. A passing current-byte receipt permits final acceptance, which freezes A2 evaluation for A3. Final defects may receive at most two Host-authorized same-session repairs within the original budget.",
        example=dict(case=dict(inputs=dict(value=7),context=dict(operation="recorded_numeric_read")),output=dict(value=7),role="example",
            expected=dict(measurements=dict(value=7)),answer_source=dict(kind="analytic_literal",explanation="The explicitly supplied integer 7 is unchanged; an interface example, not a task threshold.")))


def reference_for_step(step):
    """Fixed projections of the same authoritative reference, never new schemas."""
    full = reference()
    if step == "design":
        return dict(numerical_helpers=full["numerical_helpers"], scoring=full["critic"]["scoring"],
            api=dict(resolve="api.resolve(name): available, value, semantic, frame, unit",
                parameters="api.parameters: frozen parameter dict",
                evaluate_ik="api.evaluate_ik(name, pose, arm, include_lift); pose uses position_world and quaternion_wxyz_world. Historical read-only solve: FOUND / NOT_FOUND / UNAVAILABLE, collision_checked=False. NOT_FOUND is not proof of impossibility. Public dependency replay matches recorded op/args/kwargs only; no arbitrary new pose/scene queries."))
    if step == "prepare":
        return dict(target=full["files"]["target"],signature=full["signatures"]["prepare_inputs"],
                    returns=full["returns"]["prepare_inputs"],io_fields=full["io_fields"],schemas=full["schemas"],
                    loading=full["loading"], context_bindings=full["context_bindings"],
                    published_inputs={key:full["published_inputs"][key] for key in ("bundle_fields","summary","input_schemas")})
    if step == "critic":
        return dict(signatures={key:value for key,value in full["signatures"].items() if key!="prepare_inputs"},
                    returns={key:value for key,value in full["returns"].items() if key!="prepare_inputs"},
                    fixtures=full["fixtures"], critic=full["critic"],example=full["example"])
    raise ValueError("unknown A2 authoring step: " + str(step))

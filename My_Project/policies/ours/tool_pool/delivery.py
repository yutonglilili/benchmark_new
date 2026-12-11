"""Small, shared checks for fields the execution path actually consumes.

This module is also published for local self-tests. It does not evaluate tool
quality, require provenance, or request a second Agent turn.
"""
import ast
import re

DIRECTIONS = ("perception", "navigation", "manipulation", "motion", "recovery")
MIN_PROBLEMS, MAX_PROBLEMS = 0, 3
MAX_PROBLEM_TEXT = 4000
MAX_EVIDENCE_REFS = 36
A2_CHECK_FILES = ("target.json", "prepare_inputs.py", "critic.json", "critic.py", "self_test_cases.json")
A2_PREPARED_FILES = ("submit.json", *A2_CHECK_FILES)
MAX_INNER_ROUNDS, NEW_CANDIDATES, MAX_PROGRAMS = 3, 3, 5
CANDIDATE_NAME_PATTERN = r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}"
CANDIDATE_FILES = ("tool.py", "card.json")


def program_folders(directory):
    """Number the original sorted submission before rejecting individual programs."""
    folders = sorted(p for p in directory.iterdir() if p.is_dir())
    if not 1 <= len(folders) <= MAX_PROGRAMS:
        raise ValueError("A4 requires one to five program folders")
    return list(enumerate(folders, 1))


def program_order(manifest):
    rows = manifest["program_order"]
    for field in ("index", "name", "program_id"):
        if len({r[field] for r in rows}) != len(rows):
            raise ValueError("duplicate candidate " + field)
    indices = [r["index"] for r in rows]
    if (not rows or any(type(i) is not int or not 1 <= i <= MAX_PROGRAMS for i in indices)
            or indices != sorted(indices) or {r["program_id"] for r in rows} != set(manifest["programs"])):
        raise ValueError("invalid deployment program_order")
    return rows


def tool_requirements(value, aliases):
    """Resolve explicit possible tool uses; never infer use from Python source."""
    if not isinstance(value, dict) or set(value) != {"aliases"}:
        raise ValueError('tool_requirements.json must contain only {"aliases": [...]}')
    names = value["aliases"]
    if (not isinstance(names, list) or any(not isinstance(n,str) or not n for n in names)
            or len(set(names)) != len(names)):
        raise ValueError("tool_requirements.json aliases must be distinct nonempty strings")
    unknown = set(names) - aliases.keys()
    if unknown:
        raise ValueError("tool_requirements.json unknown aliases: " + ", ".join(sorted(unknown)))
    return sorted({aliases[n] for n in names})


def candidate_names(value):
    names = text_list(value, "candidates")
    if (len(names) != NEW_CANDIDATES or len(set(names)) != len(names)
            or any(not re.fullmatch(CANDIDATE_NAME_PATTERN, n) or n in (".", "..") for n in names)):
        raise ValueError("candidates must name exactly three distinct local folders")
    return names


def candidate_delivery_reference():
    """Mechanical A3 format from the same definitions as acceptance."""
    names = candidate_names([f"candidate_{i:02d}" for i in range(1, NEW_CANDIDATES+1)])
    return dict(file="outputs/submission/submit.json", example=dict(candidates=names),
                candidate_count=NEW_CANDIDATES, candidate_name_pattern=CANDIDATE_NAME_PATTERN,
                candidate_files=list(CANDIDATE_FILES), entrypoint="tool.py: run(inputs)",
                card="card.json is an object describing the submitted implementation, dependencies and limitations.",
                evaluation="Host runs the complete formal evaluation after submission; no Agent self_test.")


def candidate_layout(directory, names):
    from pathlib import Path
    directory = Path(directory)
    allowed = {"submit.json"} | {name+"/"+file for name in names for file in CANDIDATE_FILES}
    actual = set()
    for path in directory.rglob("*"):
        if path.is_symlink():
            raise ValueError("candidate submission cannot contain indirect files")
        if path.is_file():
            actual.add(str(path.relative_to(directory)))
    if actual != allowed:
        raise ValueError("candidate layout requires only submit.json and each tool.py/card.json; unexpected or missing: " + str(sorted(actual ^ allowed)))


def integration_note(value):
    """One short Agent judgment; mandatory only on the program-only route."""
    note = value.get("integration_note")
    if "integration_note" not in value and value.get("problems"):
        return None
    if (not isinstance(note, str) or len(note) > MAX_PROBLEM_TEXT
            or not value.get("problems") and not note.strip()):
        raise ValueError("integration_note requires text (max 4000 characters), nonempty for zero problems")
    return note


def problem_manifest_reference():
    example = dict(problems=[dict(id="p01", Q="motion",
        problem="Describe the observed capability gap and its evidence.",
        use_plan="Name the consumer and the decision this capability changes.",
        tool_goal=dict(function="State the useful reusable capability.",
            inputs="Suggest public inputs, timing, units and frames.",
            outputs="Suggest useful results and explicit unavailable meanings.",
            functional_requirements=["State the necessary consumer function."],
            search_space="Leave implementation choices to A3."),
        evidence_refs=["global:T01:F01"])])
    return dict(file="problems.json", root_type="object",
                example=example,
                empty_example=dict(problems=[], integration_note="Explain the concrete integration fix or evidence limit."),
                example_note="Format examples only; replace claims and evidence IDs with this packet's actual facts. The top level is an object containing problems, never a bare array.",
                min_problems=MIN_PROBLEMS, max_problems=MAX_PROBLEMS,
                fields=["id", "Q", "problem", "use_plan", "tool_goal", "evidence_refs"], ids="consecutive p01..p03 when nonempty",
                Q=dict(type="string", enum=list(DIRECTIONS), meaning="One direction label, not a question, explanation or list."),
                tool_goal=dict(function="required reusable capability",inputs="suggested public inputs, timing and units; A2 finalizes",outputs="suggested normal/rejection meanings; A2 finalizes",functional_requirements=["consumer's functional need"],search_space="open implementation choices"),
                io_authority="A1 inputs/outputs are suggestions. A2 final target and contract govern A3; preserve the capability and consumer.",
                evidence_refs=f"1–{MAX_EVIDENCE_REFS} distinct exact trace/fragment IDs in the issued global package",
                directions=list(DIRECTIONS), text_max_characters=MAX_PROBLEM_TEXT,
                integration_note=dict(type="string", required_when="problems is empty",
                                      nonempty_when="problems is empty", max_characters=MAX_PROBLEM_TEXT),
                zero_problem_route="Submit the manifest and short integration_note directly for Host acceptance; no per-problem files or scientific self_test.")


def problem_manifest(value):
    if not isinstance(value, dict) or set(value)-{"problems","integration_note"}:
        raise ValueError("problems.json accepts only problems and integration_note")
    rows = value.get("problems")
    if not isinstance(rows, list) or not MIN_PROBLEMS <= len(rows) <= MAX_PROBLEMS:
        raise ValueError("problems.json must select 0–3 problems")
    integration_note(value)
    result = []
    for i, row in enumerate(rows, 1):
        if not isinstance(row,dict) or set(row)!={"id","Q","problem","use_plan","tool_goal","evidence_refs"}:
            raise ValueError("problem requires id/Q/problem/use_plan/tool_goal/evidence_refs only")
        if not isinstance(row, dict) or row.get("id") != f"p{i:02d}" or row.get("Q") not in DIRECTIONS:
            raise ValueError("problem IDs must be consecutive p01..p03 with a valid Q")
        if any(not isinstance(row.get(k), str) or not row[k].strip() or len(row[k]) > MAX_PROBLEM_TEXT
               for k in ("problem", "use_plan")):
            raise ValueError("problem and use_plan require concrete nonempty text (max 4000 characters)")
        goal=row['tool_goal']
        if not isinstance(goal,dict) or set(goal)!={'function','inputs','outputs','functional_requirements','search_space'}:
            raise ValueError("invalid tool_goal fields")
        for name in ('function','inputs','outputs','search_space'):
            if not isinstance(goal[name],str) or not goal[name].strip() or len(goal[name])>MAX_PROBLEM_TEXT:
                raise ValueError('tool_goal/'+name+' requires nonempty bounded text')
        requirements=goal['functional_requirements']
        if not isinstance(requirements,list) or not requirements or any(not isinstance(x,str) or not x.strip() for x in requirements) or sum(map(len,requirements))>MAX_PROBLEM_TEXT:
            raise ValueError('invalid functional_requirements')
        evidence_references(row['evidence_refs'])
        result.append(dict(row,tool_goal=dict(goal,functional_requirements=list(requirements)),evidence_refs=list(row['evidence_refs'])))
    return result


def evidence_references(refs):
    if not isinstance(refs,list) or not 1<=len(refs)<=MAX_EVIDENCE_REFS or any(not isinstance(x,str) or not re.fullmatch(r'(?:global|direction:[a-z]+):T[0-9]+(?::F[0-9]+)?',x) for x in refs) or len(set(refs))!=len(refs):
        raise ValueError(f'evidence_refs requires 1–{MAX_EVIDENCE_REFS} distinct exact trace/fragment IDs')
    return refs


def a2_submission_reference():
    return dict(file="outputs/submission/submit.json",
        authoring="Host supplies fixed submit.json on new issuance; author the five scientific files. Preserve the template; final archive still has six files.",
        prepared=dict(example=dict(status="prepared"), required_files=list(A2_PREPARED_FILES), receipt_required=True),
        optional_files=["direction_notes.json"],
        direction_notes=dict(fields=["rationale", "verified_conventions", "known_issues", "hypotheses"],
            values="str (first 1600 characters) or list (first 8 items); unknown fields ignored"))


def normalize_direction_notes(value):
    """Normalize optional judgments; the caller decides whether a file was delivered."""
    def fail(message, pointer):
        error = ValueError(message)
        error.location = dict(json_pointer=pointer)
        raise error
    if not isinstance(value, dict):
        fail("direction_notes.json must contain an object", "")
    result = {}
    for key in ("rationale", "verified_conventions", "known_issues", "hypotheses"):
        if key not in value:
            continue
        item = value[key]
        if not isinstance(item, (str, list)):
            fail(key + " must be text or a list", "/" + key)
        result[key] = item[:1600] if isinstance(item, str) else item[:8]
    return result


def a2_submission(value):
    if value != {"status": "prepared"}:
        raise ValueError("submit.json requires exactly {status: prepared}")
    return dict(value)


def scoring_config(value):
    import math
    if not isinstance(value, dict) or set(value) != {"direction", "aggregation", "ready_threshold", "description"}:
        raise ValueError("scoring requires direction, aggregation, ready_threshold and description")
    threshold = value["ready_threshold"]
    if (value["direction"] != "higher_is_better" or value["aggregation"] != "seed_balanced_mean"
            or type(threshold) not in (int, float) or not math.isfinite(threshold) or threshold <= 0):
        raise ValueError("scoring requires higher_is_better, seed_balanced_mean and a finite positive threshold")
    if not isinstance(value["description"], str) or not value["description"].strip() or len(value["description"]) > MAX_PROBLEM_TEXT:
        raise ValueError("scoring.description requires bounded nonempty text")
    return dict(value)


def problem_entry(value, problem_id):
    """Validate one declaration independently of other problems in progress."""
    if problem_id not in ("p01", "p02", "p03"):
        raise ValueError("invalid problem_id")
    entries = [r for r in value.get("problems", []) if isinstance(r, dict) and r.get("id") == problem_id]
    if len(entries) != 1:
        raise ValueError("problem_id must identify one declared problem")
    row = dict(entries[0], id="p01")
    return dict(problem_manifest({"problems":[row]})[0], id=problem_id)


def text_list(value, field):
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(x, str) for x in value):
        raise ValueError(field + " must be a list of strings")
    return value


def python_entries(source, names):
    entries = {n.name for n in ast.parse(source).body if isinstance(n, ast.FunctionDef)}
    missing = set(names) - entries
    if missing:
        raise ValueError("missing Python entry points: " + ", ".join(sorted(missing)))


_MISSING_CHECKPOINT = object()


def effect_checkpoint(kind, checkpoint=_MISSING_CHECKPOINT, *, public_operations=None):
    """Validate a declared checkpoint; None catalog differs from a known empty one."""
    if kind not in ("output_quality", "execution_effect"):
        raise ValueError(f"effect kind {kind!r} must be output_quality or execution_effect")
    if checkpoint is _MISSING_CHECKPOINT and kind == "output_quality":
        return "subject_output_available"
    if (not isinstance(checkpoint,str) or checkpoint not in ("subject_output_available","consumer_completed")
            and re.fullmatch(r"after_[A-Za-z_][A-Za-z0-9_]*",checkpoint) is None):
        value = "<missing>" if checkpoint is _MISSING_CHECKPOINT else repr(checkpoint)
        raise ValueError(f"effect checkpoint {value} requires subject_output_available, consumer_completed or after_<public name>")
    if kind == "output_quality" and checkpoint != "subject_output_available":
        raise ValueError(f"output_quality checkpoint {checkpoint!r} must be subject_output_available")
    if kind == "execution_effect" and checkpoint == "subject_output_available":
        raise ValueError("execution_effect checkpoint 'subject_output_available' requires an explicit downstream checkpoint")
    if checkpoint.startswith("after_") and public_operations is not None and checkpoint[6:] not in public_operations:
        raise ValueError(f"effect checkpoint {checkpoint!r} is not an authorized public operation name")
    return checkpoint


def critic_config(value, *, public_operations=None):
    try:
        from validation import metric_contract
    except ImportError:
        from .validation import metric_contract
    scoring = scoring_config(value.get("scoring"))
    metrics = metric_contract(value.get("metrics"))
    parameters = value.get("parameters") or {}
    if not isinstance(parameters, dict):
        raise ValueError("parameters must be an object")
    refs = value.get("references") or []
    effects = value.get("effects")
    if not isinstance(effects, list) or not effects:
        raise ValueError("effects must explicitly declare at least one tool-function check")
    for field, items in (("references", refs), ("effects", effects)):
        if not isinstance(items, list) or any(not isinstance(x, dict) for x in items):
            raise ValueError(field + " must be a list of objects")
    for ref in refs:
        if not isinstance(ref.get("profile"), str):
            raise ValueError("each reference needs a string profile")
        targets = ("entity_id", "entity_binding")
        if ref["profile"] in ("robot_state", "historical_ik"):
            targets += ("robot_id",)
        if not any(key in ref for key in targets):
            hint = "context.input_camera" if ref["profile"] == "camera_state" else "context.target_entity"
            raise ValueError(ref["profile"] + " requires entity_id or entity_binding; e.g. " + hint)
        camera_profiles = ("visible_geometry", "visible_mask")
        required = (("camera_binding", "time_binding") if ref["profile"] in camera_profiles else
                    ("time_binding",) if ref["profile"] == "camera_state" else ())
        for key in required:
            if key not in ref:
                example = "context.input_camera" if key == "camera_binding" else "context.input_frame (Host anchor reference binding, not a required business input)"
                raise ValueError(ref["profile"] + " requires " + key + "; for the recorded public context use " + example)
        for key, item in ref.items():
            if key == "required":
                if type(item) is not bool:
                    raise ValueError("reference required must be bool")
            elif key != "unit" and not isinstance(item, str):
                raise ValueError("reference " + key + " must be a string")
        if ref.get("sample_phase", "after") not in ("before", "after", "terminal"):
            raise ValueError("sample_phase must be before, after or terminal")
    for index, effect in enumerate(effects):
        try:
            effect_checkpoint(effect.get("kind","output_quality"),effect.get("checkpoint",_MISSING_CHECKPOINT),
                              public_operations=public_operations)
        except ValueError as exc:
            raise ValueError(f"effects[{index}] name={effect.get('name')!r} kind/checkpoint: {exc}") from exc
        for key in ("name", "subject_role", "target_binding"):
            if key in effect and not isinstance(effect[key], str):
                raise ValueError("effect " + key + " must be a string")
        for key in ("subject_roles", "references"):
            if key in effect:
                effect[key] = text_list(effect[key], "effect " + key)
    return dict(value, scoring=scoring, parameters=parameters, references=refs, effects=effects, metrics=metrics)



def normalize_critic(value, catalog, direction, scene_entity_binding=None, *, public_operations=None):
    """Formal defaults and selectors, shared with the A2 critic self-test."""
    critic = critic_config(value,public_operations=public_operations)
    refs = []
    for spec in critic.get("references", []):
        profile = catalog[spec["profile"]]
        refs.append(dict(spec, id=spec.get("name", spec["profile"]),
                         semantic=profile["semantic"], frame=profile["frame"],
                         unit=profile["unit"] or spec.get("unit")))
    ref_ids = [r["id"] for r in refs]
    if len(ref_ids) != len(set(ref_ids)):
        raise ValueError("duplicate reference ID")
    checkers = []
    for index, entry in enumerate(critic["effects"], 1):
        spec = dict(entry)
        goal_id = spec.get("name", f"goal_{index}")
        unknown = set(spec.get("references",ref_ids)) - set(ref_ids)
        if unknown:
            raise ValueError("effect references undeclared IDs: " + ", ".join(sorted(unknown)))
        if any(c["checker_id"] == goal_id for c in checkers):
            raise ValueError("duplicate checker ID: " + goal_id)
        checkers.append(dict(spec, goal_id=goal_id, checker_id=goal_id, Q=direction,
            goal_kind=spec.get("kind", "output_quality"),
            checkpoint=effect_checkpoint(spec.get("kind","output_quality"),spec.get("checkpoint",_MISSING_CHECKPOINT),
                                         public_operations=public_operations),
            subject_role=spec.get("subject_role", "output"),
            target_binding=spec.get("target_binding", "context.target_entity"),
            reference_ids=spec.get("references", [r["id"] for r in refs])))
    if scene_entity_binding is not None:
        for spec in refs:
            spec["scene_entity_binding"] = scene_entity_binding
    return dict(critic, references=refs, effect_checkers=checkers, parameters=critic.get("parameters", {}))

def pool_proposal(value):
    """Check atomic operations; optional annotations never invalidate operations."""
    result = {key: text_list(value.get(key), key) for key in ("add", "remove")}
    replacements = value.get("replace") or []
    if not isinstance(replacements, list) or any(not isinstance(x, dict) for x in replacements):
        raise ValueError("replace must be a list of objects with old/new lists")
    if any("old" not in row or "new" not in row for row in replacements):
        raise ValueError("replace needs both old and new lists")
    result["replace"] = [{key: text_list(row.get(key), "replace." + key) for key in ("old", "new")}
                         for row in replacements]
    warnings = []
    for field in ("notes", "groups"):
        entries = value.get(field) or {}
        if not isinstance(entries, dict):
            warnings.append("ignored " + field + ": expected an object keyed by tool aliases")
            entries = {}
        result[field] = {}
        for name, text in entries.items():
            if isinstance(text, str):
                result[field][name] = text
            else:
                warnings.append("ignored " + field + "." + name + ": expected text")
    return result, warnings

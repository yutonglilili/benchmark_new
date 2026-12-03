"""Small, shared checks for fields the execution path actually consumes.

This module is also published for local self-tests. It does not evaluate tool
quality, require provenance, or request a second Agent turn.
"""
import ast
import re

DIRECTIONS = ("perception", "navigation", "manipulation", "motion", "recovery")
MIN_PROBLEMS, MAX_PROBLEMS = 1, 3
MAX_INNER_ROUNDS, NEW_CANDIDATES, MAX_PROGRAMS = 3, 3, 5


def candidate_names(value):
    names = text_list(value, "candidates")
    if (len(names) != NEW_CANDIDATES or len(set(names)) != len(names)
            or any(not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", n) or n in (".", "..") for n in names)):
        raise ValueError("candidates must name exactly three distinct local folders")
    return names


def problem_manifest(value, tools, selections):
    rows = value.get("problems")
    if not isinstance(rows, list) or not MIN_PROBLEMS <= len(rows) <= MAX_PROBLEMS:
        raise ValueError("problems.json must select 1–3 problems")
    result = []
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict) or row.get("id") != f"p{i:02d}" or row.get("Q") not in DIRECTIONS:
            raise ValueError("problem IDs must be consecutive p01..p03 with a valid Q")
        if any(not isinstance(row.get(k), str) or not row[k].strip() or len(row[k]) > 4000
               for k in ("problem", "use_plan")):
            raise ValueError("problem and use_plan require concrete nonempty text (max 4000 characters)")
        source = row.get("source_tool")
        if source is not None and not isinstance(source, str):
            raise ValueError("source_tool must be a catalog alias/version or null")
        source = selections.get(source, source)
        if row.get("kind") == "improve_existing":
            if source not in tools or tools[source].get("locked", True):
                raise ValueError("source_tool must resolve to an active unlocked generated version")
        elif row.get("kind") != "new_tool" or source is not None:
            raise ValueError("new_tool requires null source_tool; kind must be new_tool or improve_existing")
        result.append({k: row[k] for k in ("id", "Q", "kind", "problem", "use_plan")} | {"source_tool": source})
    return result


def program_plan(value, folders, problems):
    variants = value.get("variants")
    if not isinstance(variants, list) or not 1 <= len(variants) <= MAX_PROGRAMS:
        raise ValueError("program_plan requires 1–5 variants")
    names = [r.get("folder") for r in variants if isinstance(r, dict)]
    if len(names) != len(variants) or len(set(names)) != len(names) or set(names) != set(folders):
        raise ValueError("program_plan variants must match submitted folders exactly")
    baseline = value.get("baseline")
    if baseline not in names:
        raise ValueError("baseline must name a submitted program")
    tested = set()
    for row in variants:
        ids = text_list(row.get("candidates"), "variant candidates")
        if len(ids) != len(set(ids)) or not set(ids) <= set(problems):
            raise ValueError("variant must select current problem IDs")
        relation = row.get("relation")
        if relation not in ("shared_control", "tool_ablation", "joint_test", "program_comparison"):
            raise ValueError("invalid program relation")
        if row["folder"] == baseline and (ids or relation != "shared_control"):
            raise ValueError("B must be shared_control with no current candidates")
        if relation == "tool_ablation" and len(ids) != 1 or relation == "joint_test" and len(ids) < 2:
            raise ValueError("ablation selects one candidate; joint_test selects at least two")
        tested.update(ids)
    omitted = value.get("not_tested", {})
    if (not isinstance(omitted, dict) or set(omitted) != set(problems) - tested
            or any(not isinstance(v, str) or not v.strip() for v in omitted.values())):
        raise ValueError("not_tested must explain every untried candidate")
    return value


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


def critic_config(value):
    parameters = value.get("parameters") or {}
    if not isinstance(parameters, dict):
        raise ValueError("parameters must be an object")
    refs = value.get("references") or []
    effects = value.get("effects") or [{}]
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
                example = "context.input_camera" if key == "camera_binding" else "context.input_frame"
                raise ValueError(ref["profile"] + " requires " + key + "; for the recorded public context use " + example)
        for key, item in ref.items():
            if key != "unit" and not isinstance(item, str):
                raise ValueError("reference " + key + " must be a string")
        if ref.get("sample_phase", "after") not in ("before", "after", "terminal"):
            raise ValueError("sample_phase must be before, after or terminal")
    for effect in effects:
        for key in ("name", "kind", "checkpoint", "subject_role", "target_binding"):
            if key in effect and not isinstance(effect[key], str):
                raise ValueError("effect " + key + " must be a string")
        if effect.get("kind", "output_quality") not in ("output_quality", "execution_effect"):
            raise ValueError("effect kind must be output_quality or execution_effect")
        for key in ("subject_roles", "references"):
            if key in effect:
                effect[key] = text_list(effect[key], "effect " + key)
    return dict(value, parameters=parameters, references=refs, effects=effects)



def normalize_critic(value, catalog, direction, scene_entity_binding=None):
    """Formal defaults and selectors, shared with the optional A2 tester."""
    critic = critic_config(value)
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
    for index, entry in enumerate(critic.get("effects") or [{}], 1):
        spec = dict(entry)
        goal_id = spec.get("name", f"goal_{index}")
        unknown = set(spec.get("references",ref_ids)) - set(ref_ids)
        if unknown:
            raise ValueError("effect references undeclared IDs: " + ", ".join(sorted(unknown)))
        if any(c["checker_id"] == goal_id for c in checkers):
            raise ValueError("duplicate checker ID: " + goal_id)
        checkers.append(dict(spec, goal_id=goal_id, checker_id=goal_id, Q=direction,
            goal_kind=spec.get("kind", "output_quality"),
            checkpoint=spec.get("checkpoint", "subject_output_available"),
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

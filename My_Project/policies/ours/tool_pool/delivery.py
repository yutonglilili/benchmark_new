"""Small, shared checks for fields the execution path actually consumes.

This module is also published for local self-tests. It does not evaluate tool
quality, require provenance, or request a second Agent turn.
"""
import ast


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

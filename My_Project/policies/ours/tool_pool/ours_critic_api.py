"""Critic call objects shared by the offline worker and local self-tests."""
from types import SimpleNamespace


if __package__:
    from .ours_public_api import public_context
else:
    from ours_public_api import public_context


def public_case(case):
    """The critic sees public case data, never transport files or host readers."""
    hidden = {"source", "refs", "inputs_ref", "context_ref", "references_ref", "snapshot_file", "case_ref", "source_ref", "binding_manifest", "source_context_refs"}
    return {key: public_context(value) if key == "context" else value
            for key, value in case.items() if key not in hidden}


def applicability_case(case):
    """No candidate, output, case ID, seed, outcome or host transport metadata."""
    return dict(inputs=case["inputs"], context=public_context(case["context"]))


def assessment(result):
    value = result.get("assessment")
    if not isinstance(value, dict) or result["status"] != "ok":
        return None
    if "ready" in value:
        raise ValueError("legacy critic ready is unsupported; return score/measurements only")
    if set(value) != {"score", "measurements"} or not isinstance(value.get("measurements"), dict):
        return None
    try:
        from critic_math import score_result
    except ImportError:
        from .critic_math import score_result
    try:
        score_result(value.get("score"), value["measurements"])
    except (ValueError,TypeError,OverflowError):
        return None
    return value


def valid_verdict(value):
    return (isinstance(value, dict) and value.get("status") in ("pass", "fail", "unknown")
            and isinstance(value.get("measurements", {}), dict) and isinstance(value.get("reason", ""), str))


class ReferenceUnavailable(ValueError):
    pass


def make_api(references, parameters):
    def resolve(name):
        if name not in references:
            raise ReferenceUnavailable(name)
        return SimpleNamespace(**references[name])

    def evaluate_ik(name, pose, arm, include_lift):
        ref = resolve(name)
        if not ref.available or ref.semantic != "historical_ik_state":
            return dict(status="UNAVAILABLE", reason="missing historical robot binding")
        from historical_ik import evaluate_ik as solve
        return solve(ref.value, pose, arm, include_lift)

    return SimpleNamespace(resolve=resolve, evaluate_ik=evaluate_ik, parameters=parameters)


def normalize_effect_checkpoint(value):
    operations=value.get("operations", [])
    if not isinstance(operations,list) or any(not isinstance(operation,dict) for operation in operations):
        raise ValueError("checkpoint operations must be a list of dictionaries")
    return {"ref":None,"seq":None,"operation_invocation_id":None,**value,
            "operations":list(operations)}


def effect_event(value):
    return SimpleNamespace(**dict(value,
        subjects=[SimpleNamespace(**subject) for subject in value["subjects"]],
        checkpoint=SimpleNamespace(**normalize_effect_checkpoint(value["checkpoint"]))))

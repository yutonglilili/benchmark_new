"""Critic call objects shared by the offline worker and local self-tests."""
from types import SimpleNamespace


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


def effect_event(value):
    return SimpleNamespace(**dict(value,
        subjects=[SimpleNamespace(**subject) for subject in value["subjects"]],
        checkpoint=SimpleNamespace(**value["checkpoint"])))

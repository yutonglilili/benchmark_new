import pytest
from policies.ours.routing import validate_handoff


@pytest.mark.parametrize("refs", [None, [], ["private-calibration-id"], ["invented"], [3]])
def test_critic_repair_rejects_unbound_evidence(refs):
    request={"action":"critic_repair","reason":"metric direction","evidence":"observed training conflict"}
    if refs is not None:
        request["evidence_refs"]=refs
    with pytest.raises(ValueError, match="exact actual evidence_refs"):
        validate_handoff(request,evidence_ids={"train-call"})


def test_critic_repair_preserves_training_request():
    request={"action":"critic_repair","reason":"metric direction","evidence":"observed training conflict","evidence_refs":["train-call"]}
    assert validate_handoff(request,evidence_ids={"train-call"}) == request

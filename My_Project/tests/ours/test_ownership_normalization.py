import copy
import pytest
from policies.ours.ownership import validate_optimization_plan
from tests.ours.test_cold_closure import brief


def plan(value):
    return {'tool_candidates':[{'candidate_id':'c','source_ref':'tool:t001',
        'disposition':'select','optimization':brief()|{'preserved_semantics':value}}]}


def test_text_clauses_are_preserved_and_normalization_is_idempotent():
    clauses=['world frame and metres','keep quaternion convention','retain failure behavior']
    p=plan(clauses);assert validate_optimization_plan(p) is p
    assert p['tool_candidates'][0]['optimization']['preserved_semantics']=='\n'.join(clauses)
    snapshot=copy.deepcopy(p);validate_optimization_plan(p);assert p==snapshot


@pytest.mark.parametrize('value',[None,[],[''],['good',' '],['good',3],False,{},[['nested']]])
def test_missing_or_malformed_semantics_are_still_rejected(value):
    with pytest.raises(ValueError,match='nonempty text'):
        validate_optimization_plan(plan(value))

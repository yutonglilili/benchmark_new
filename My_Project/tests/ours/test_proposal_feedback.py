"""All metadata defects should be reported without weakening evidence gates."""
import copy
import pytest
from policies.ours.routing import validate_tool_proposal


def test_combined_errors_preserve_draft_and_report_both_defects():
    draft = {'failure_hypothesis': 'repair numerical geometry',
             'evidence_refs': ['train_typo']}
    before = copy.deepcopy(draft)
    with pytest.raises(ValueError) as caught:
        validate_tool_proposal(draft, {'train'})
    assert 'nonempty string hypothesis' in str(caught.value)
    assert 'unknown evidence_refs' in str(caught.value)
    assert 'train_typo' in str(caught.value)
    assert draft == before


@pytest.mark.parametrize('refs', [None, [], 'train', [None], ['train_typo', {}]])
def test_malformed_evidence_does_not_hide_hypothesis_failure(refs):
    with pytest.raises(ValueError) as caught:
        validate_tool_proposal({'evidence_refs': refs}, {'train'})
    message = str(caught.value)
    assert 'nonempty string hypothesis' in message
    assert 'nonempty list of exact evidence ID strings' in message
    if refs == ['train_typo', {}]:
        assert 'unknown evidence_refs' in message


def test_valid_proposal_retains_exact_identity_and_fields():
    draft = {'hypothesis': 'repair numerical geometry', 'evidence_refs': ['train'],
             'changed_scope': 'target tool only'}
    before = copy.deepcopy(draft)
    assert validate_tool_proposal(draft, {'train'}) is draft
    assert draft == before

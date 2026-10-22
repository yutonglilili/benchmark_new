"""An unrecordable return stays unknown and requires real policy trials."""
from policies.ours.artifacts import read_json
from policies.ours.campaign import OursCampaign
from policies.ours.inner.package import PackageEvaluator, eligible_tools
from policies.ours.inner.selection import select
from policies.ours.registry import fingerprint, tool_view
from tests.ours.test_branch_invariants import bundles, dataset


class NoNumericalLabel:
    def tool(self, *args, **kwargs):
        raise AssertionError('missing recorded output must not become a numerical mismatch')


def unavailable_dataset(base):
    data=dataset(tool_view(base,'t','t001'))
    for case in data['cases']:
        case.pop('output')
        case.update(output_replayable=False, recording_error='TypeError: unsupported replay type: function',
                    privileged_status='captured')
    return data


def test_recorded_function_return_is_unknown_in_reference_preflight(tmp_path):
    _,base,_=bundles(tmp_path)
    owner=object.__new__(OursCampaign)
    owner.settings={'max_cases':64}
    source=base['files']['tools/t001.py']
    from pathlib import Path
    reference={'source':source,'source_hash':fingerprint(Path(source).read_text())}
    ctx={'archive':unavailable_dataset(base),'task':{'task_id':'t'},'root':tmp_path,
         'runner':NoNumericalLabel()}
    findings=owner._verify_reference_calls(ctx,base,{'t001':reference},1,None)
    assert findings['t001']['status']=='non_replayable_output'
    assert all(row['matched'] is None for row in findings['t001']['cases'])
    assert eligible_tools(base,ctx['archive'],findings,{1,2,3,4}) >= {'t001'}


def test_unknown_output_does_not_certify_an_untested_candidate(tmp_path):
    _,base,candidate=bundles(tmp_path)
    report=PackageEvaluator(NoNumericalLabel(),base,'t','t001').evaluate(
        candidate,unavailable_dataset(base),[],tmp_path/'replay.json')
    assert report['unreplayed_changed_tools']==['t001']
    assert report['structurally_valid'] and not report['hard_errors'] and not report['tool_errors']
    assert not report['rows'] and report['candidate_valid_count']==0
    detail=read_json(report['per_tool_reports']['t001'])
    assert len(detail['unavailable_cases'])==4
    assert select({'candidate':report})['selected'] is None

"""A reproduced real exception is a baseline, not an irreproducible output."""
import numpy as np

from policies.ours.inner.evaluate import FactualEvaluator
from policies.ours.inner.selection import select
from policies.ours.runtime import encode
from policies.ours.offline import OfflineRunner
from policies.ours.config import resolve_method


def setup(tmp_path):
    baseline, candidate = tmp_path/'baseline.py', tmp_path/'candidate.py'
    baseline.write_text('import numpy as np\ndef run(inputs):\n    return float(np.min(np.linalg.norm(np.asarray(inputs["pts"])[:, :2] - np.asarray(inputs["base"]), axis=1)))\n')
    candidate.write_text('import numpy as np\ndef run(inputs):\n    return float(np.min(np.linalg.norm(np.asarray(inputs["pts"])[:, :2] - np.asarray(inputs["base"])[:2], axis=1)))\n')
    spec = {'output_schema':{'type':'number','finite':True},'replay_comparison':{'mode':'numeric'}}
    base = {'tool_id':'t001','contexts':{'main':'context'},'source':baseline,'spec':spec}
    updated = base | {'source':candidate}
    case = {'id':'case','execution_id':'execution','seed':1,'context_id':'context',
            'inputs':encode({'pts':np.zeros((776,3)),'base':np.zeros(3)}),
            'input_replayable':True,'output_replayable':False,
            'tool_error':'ValueError: operands could not be broadcast together with shapes (776,2) (3,) '}
    runner = OfflineRunner(resolve_method({}))
    # Match actual runtime exception formatting instead of relying on a guessed message.
    original = runner.tool(baseline, case)
    assert original['status'] == 'error'
    case['tool_error'] = original['error']
    return runner,base,updated,case


def test_exact_recorded_exception_can_be_repaired_and_selected(tmp_path):
    runner,base,updated,case = setup(tmp_path)
    report = FactualEvaluator(runner).evaluate(base,updated,{'cases':[case]},[],tmp_path/'report.json')
    row = report['rows'][0]
    assert row['baseline_reproducible'] and row['baseline_reproduction_kind'] == 'error'
    assert row['baseline_error_repaired'] and row['output_changed']
    assert report['candidate_valid_count'] == 1 and not report['hard_errors']
    choice = select({'candidate':report})
    assert choice['selected'] == 'candidate' and choice['status'] == 'exploration'
    assert choice['evaluation_status'] == 'local_diagnostics_only'


def test_a_different_or_unrecorded_exception_is_not_reproducible(tmp_path):
    runner,base,updated,case = setup(tmp_path)
    case['tool_error'] = 'ValueError: another failure'
    report = FactualEvaluator(runner).evaluate(base,updated,{'cases':[case]},[],tmp_path/'different.json')
    assert not report['rows'][0]['baseline_reproducible']
    assert select({'candidate':report})['selected'] is None
    del case['tool_error']
    report = FactualEvaluator(runner).evaluate(base,updated,{'cases':[case]},[],tmp_path/'missing.json')
    assert not report['rows'][0]['baseline_reproducible']


def test_a_still_failing_candidate_is_not_eligible(tmp_path):
    runner,base,_,case = setup(tmp_path)
    report = FactualEvaluator(runner).evaluate(base,base,{'cases':[case]},[],tmp_path/'unchanged.json')
    assert report['rows'][0]['baseline_reproducible']
    assert report['candidate_valid_count'] == 0 and report['tool_errors'] == ['case']
    assert select({'unchanged':report})['selected'] is None

import hashlib
import json

from scripts.manual.run_formal_single_skill_suite import freeze_manual_source


def test_new_candidate_copies_declared_policy_sources_without_inheriting_results(tmp_path):
    baseline=tmp_path/'baseline'
    baseline.mkdir()
    program=b'RESULT = True\n'
    (baseline/'task_27.py').write_bytes(program)
    (baseline/'MANIFEST.json').write_text(json.dumps({
        'format':'fixed-public-combo-skill-v1','tasks':{'combo_27':{
            'file':'task_27.py','sha256':hashlib.sha256(program).hexdigest()}}}))
    for name in ('outcome_review.json','policy_checks.json','candidate_provenance.json'):
        (baseline/name).write_text('{"success":true}')
    (baseline/'README.md').write_text('An old success claim')
    target=tmp_path/'candidate'
    freeze_manual_source(baseline,target)
    assert {f.name for f in target.iterdir()}=={
        'MANIFEST.json','task_27.py','public_source_manifest.json'}
    assert (target/'task_27.py').read_bytes()==program
    assert (baseline/'outcome_review.json').read_text()=='{"success":true}'
    index=json.loads((target/'public_source_manifest.json').read_text())
    assert index['files']['task_27.py']==hashlib.sha256(program).hexdigest()

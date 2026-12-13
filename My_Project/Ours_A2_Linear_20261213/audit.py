"""Read-only replay of the public A2 delivery interface, no model or simulator."""
import json
from pathlib import Path
import sys
from jsonschema import Draft202012Validator

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from policies.ours.tool_pool.scripted_stage import delivery_files, CompleteReader
from policies.ours.tool_pool.scripted_workflow import design_response, tool_schemas
from policies.ours.tool_pool.storage import encode, read_json, identity

SOURCE = Path('/data-training/lyt/outputs/ours_quality_1213_early/quality')
def audit(path):
    cfg = read_json(path)['preparation_capability']
    workspace = Path(cfg['workspace'])
    bundle = read_json(workspace/'inputs'/cfg['bundle_path'])
    attempts = list((workspace.parent/'scripted/attempts').glob('*/model_payload.json'))
    misplaced = repaired = 0
    for file in attempts:
        item = read_json(file)
        if item['phase'] != 'design':
            continue
        draft = item['payload']
        if 'prepare_inputs' in draft.get('target', {}):
            misplaced += 1
            files = delivery_files('A2', draft, phase='design', public_operations=cfg['public_operations'])
            assert files['prepare_inputs.py'] == draft['target']['prepare_inputs'].encode()
            repaired += 1
        if (file.parent/'result.json').exists():
            response = read_json(file.parent/'result.json')['response']
            if response.get('prepared',{}).get('version') == bundle['version']:
                before = response
    reader = CompleteReader(workspace/'inputs', capability=cfg)
    after = design_response(bundle, reader)
    schema = tool_schemas(workspace,cfg)[0]['parameters']
    Draft202012Validator(schema).validate(dict(requests=[after['read_examples'],after['full_index']]))
    example = after['evidence']['real_example']
    selected = reader.query(after['read_examples'])['cases']
    assert any(entry['id'] == example['case_ref'] and entry['case']['inputs'] == example['inputs'] for entry in selected)
    assert reader.query(after['full_index'])['sections']['prepared']['value']['preview'] == bundle['preview']
    assert before['prepared']['preview'] == bundle['preview']
    assert before['preparation']['case_count'] == after['preparation']['case_count']
    summary = {k:v for k,v in after['evidence'].items() if k != 'real_example'}
    return dict(bundle_sha256=identity(bundle), prepared_version=bundle['version'],
                before_bytes=len(encode(before)), after_bytes=len(encode(after)),
                example_ref=example['case_ref'], example_verified=True, full_index_verified=True,
                misplaced_preparer=misplaced, valid_after_layout_normalization=repaired,
                evidence=summary)

if __name__ == '__main__':
    data = {p.parts[-10]:audit(p) for p in sorted(SOURCE.glob('*/repeat_1/chain/ours/tasks/*/outer*/problems/*/problem_state.json'))}
    assert set(data) == {'task11_o01','task12_o03','task15_o05'}
    old, new = [sum(row[key] for row in data.values()) for key in ('before_bytes','after_bytes')]
    report = dict(scope='Canonical UTF-8 bytes per final successful A2 design response. No provider usage estimate.',
                  before_bytes=old, after_bytes=new, reduction_pct=round(100*(1-new/old),2), tasks=data)
    (HERE/'audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(old, new, report['reduction_pct'])

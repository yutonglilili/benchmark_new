"""Export only selected public prepare/self_test receipts; no conversation or reasoning text."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def main():
    summary=json.loads((ROOT/'usage_summary.json').read_text());rows=[]
    keys=('ok','passed','state','status','error_type','error','reason_code','error_domain','json_pointer','case_count','attempted','seed_coverage','exclusion_counts','diagnostics')
    for row in summary['rows']:
        d=json.loads((ROOT/row['details']).read_text());calls={};seen=set();receipts=[]
        for src in d['raw_usage_sources']:
            with Path(src).open() as f:
                for line in f:
                    try:e=json.loads(line)
                    except ValueError:continue
                    p=e.get('payload',{})
                    if e.get('type')!='response_item':continue
                    if p.get('type')=='function_call' and p.get('name') in ('prepare_cases','self_test'):
                        calls[p['call_id']]=p['name']
                    if p.get('type')!='function_call_output' or p.get('call_id') not in calls or p['call_id'] in seen:continue
                    seen.add(p['call_id'])
                    try:out=json.loads(p.get('output','{}'))
                    except (ValueError,TypeError):continue
                    if not isinstance(out,dict):continue
                    v={k:out[k] for k in keys if k in out}
                    if isinstance(out.get('summary'),dict):
                        v['summary']={k:out['summary'][k] for k in ('passed','state','counts','sample_count','checked_input_count','failures') if k in out['summary']}
                    receipts.append(dict(name=calls[p['call_id']],timestamp=e.get('timestamp'),receipt=v))
        if receipts:rows.append(dict(arm=row['arm'],repeat=row['repeat'],role=row['role'],stage=row['stage'],total_tokens=row['total_tokens'],usage_complete=row['usage_complete'],calls=receipts))
    (ROOT/'public_protocol_calls.json').write_text(json.dumps(dict(rows=rows,scope='Selected public Host-tool receipt fields only. Failures, repeats and successful preparation remain visible. No model reasoning or complete conversation is exported.'),ensure_ascii=False,indent=2)+'\n')
    print('Exported',sum(len(r['calls']) for r in rows),'public receipts across',len(rows),'stages')
if __name__=='__main__':main()

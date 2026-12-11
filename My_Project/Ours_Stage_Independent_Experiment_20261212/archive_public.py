"""Refresh public deliveries and numeric usage; never copy native model transcripts."""
from pathlib import Path
import hashlib
import json
import shutil
import sys
import time

ARCHIVE=Path(__file__).resolve().parent
PROJECT=ARCHIVE.parent
sys.path.insert(0,str(PROJECT))
from scripts.ours.experiments.stagewise_replay import read,write
from scripts.ours.experiments.workload import report
from policies.ours.tool_pool.agent import final_stage_delivery


def copy(source,destination):
    source,destination=Path(source),Path(destination)
    if source.stat().st_size>=100_000_000:
        raise ValueError('archive file exceeds 100 MB: '+str(source))
    destination.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(source,destination)


def main():
    m=read(ARCHIVE/'manifest.json');root=Path(m['output_root'])
    report(m)
    summary=read(root/'analysis/summary.json')
    copy(root/'runs.csv',ARCHIVE/'runs.csv')
    # Keep reviewable CSV files in repository LF format.
    csv_path=ARCHIVE/'runs.csv'
    csv_path.write_text(csv_path.read_text())
    copy(root/'analysis/summary.json',ARCHIVE/'usage_summary.json')
    for row in summary['rows']:
        copy(root/row['details'],ARCHIVE/row['details'])
        details=read(root/row['details']);stage=Path(details['stage'])
        for receipt in (stage/'host_checks/runs').glob('*/receipt.json'):
            value=read(receipt)
            record={k:value.get(k) for k in ('passed','state','summary','terminal','returncode')}
            record.update(source=str(receipt),source_sha256=hashlib.sha256(receipt.read_bytes()).hexdigest())
            dest=ARCHIVE/'self_test_receipts'/row['arm']/row['sample']/row['repeat']/row['scope']/row['stage']
            write(dest/(receipt.parent.name+'.json'),record)
        if row['delivery']!='accepted':
            continue
        delivery=final_stage_delivery(stage,accepted_only=True)
        sub=Path(delivery['submission'])
        dest=ARCHIVE/'deliveries'/row['arm']/row['sample']/row['repeat']/row['scope']/row['stage']
        allowed={'A1':{'problems.json'},'A2':{'submit.json','target.json','prepare_inputs.py','critic.json','critic.py','self_test_cases.json'},'A5':{'pool_update.json'}}.get(row['role'])
        for p in sub.rglob('*'):
            relative=p.relative_to(sub)
            if p.is_file() and p.suffix in ('.py','.json') and (allowed is None or str(relative) in allowed):
                copy(p,dest/'submission'/relative)
        for name in ('acceptance.json','terminal.json','delivery.json','budget.json'):
            if (stage/name).is_file():copy(stage/name,dest/name)
    results=[]
    for arm in m['arms']:
        for p in (root/arm).glob('*/repeat_*/*/result_*.json'):
            value=read(p);relative=p.relative_to(root)
            copy(p,ARCHIVE/'results'/relative)
            results.append({k:value.get(k) for k in ('arm','sample','repeat','role','mode','status','wall_seconds','error_type','error')})
            if value.get('role')=='A2' and value.get('details',{}).get('state_file'):
                copy(value['details']['state_file'],ARCHIVE/'results'/relative.parent/'accepted_problem_state.json')
            for formal in (p.parent/'ours/tasks').glob('task_*/outer_*/problems/*/inner_*/*.json'):
                if formal.name in ('candidate_bindings.json','receipt.json','feedback.json'):
                    copy(formal,ARCHIVE/'formal_evaluation'/relative.parent/formal.relative_to(p.parent/'ours/tasks'))
        check=root/'checks'/(arm+'.json')
        if check.exists():copy(check,ARCHIVE/'checks'/check.name)
    state=dict(updated_at=time.time(),stage_results=results,usage_rows=len(summary['rows']),
        complete_usage_stages=sum(r['usage_complete'] for r in summary['rows']),
        accepted_stages=sum(r['delivery']=='accepted' for r in summary['rows']),
        model_calls_started=bool(summary['rows']),robot_trials=0,
        scope='Independent stage replays and A2->A3 production continuation; no robot execution.')
    write(ARCHIVE/'status.json',state)
    files=[]
    for p in sorted(ARCHIVE.rglob('*')):
        if p.is_symlink():raise ValueError('archive symlink: '+str(p))
        if p.is_file() and p.name!='file_audit.json':
            size=p.stat().st_size
            if size>=100_000_000:raise ValueError('archive file too large: '+str(p))
            files.append(dict(path=str(p.relative_to(ARCHIVE)),bytes=size,sha256=hashlib.sha256(p.read_bytes()).hexdigest()))
    write(ARCHIVE/'file_audit.json',dict(strict_max_bytes=100_000_000,files=files,
        note='Current snapshot; running logs may grow. This audit file excludes its own hash.'))
    print(json.dumps(state,ensure_ascii=False))


if __name__=='__main__':main()

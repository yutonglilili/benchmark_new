"""Bound exploratory context runs through the existing graceful job cancellation."""
import json
from pathlib import Path
import sys
import time

ARCHIVE=Path(__file__).resolve().parent
sys.path.insert(0,str(ARCHIVE.parent))
from scripts.ours.experiments.workload import report
from robolab.benchmark.process_job import ProcessJobs

BASELINE_TOTAL=10_124_770
MAX_EXPLORATORY_TOTAL=BASELINE_TOTAL*1.5
ARMS=['C48','L64','C24','L32']


def read(p):
    return json.loads(Path(p).read_text())


def main():
    decisions={}
    while True:
        m=read(ARCHIVE/'manifest.json');root=Path(m['output_root'])
        report(m)
        summary=read(root/'analysis/summary.json')
        for row in summary['rows']:
            arm=row['arm']
            if arm not in ARMS or row['role']!='A2' or arm in decisions:
                continue
            result=root/arm/'task12_o02_p01/repeat_1/chain/result_A2.json'
            if result.exists() and read(result)['status'] in ('complete','failed'):
                continue
            data=read(root/row['details']);stage=Path(data['stage'])
            submission=stage/'workspace/outputs/submission'
            begun=any((submission/name).exists() for name in ('target.json','prepare_inputs.py','critic.json','critic.py'))
            windows=[w for w in data['compaction_windows'] if w['next_business_input'] is not None]
            threshold=m['arms'][arm]['model_overrides']['auto_compact_token_limit']
            reason=None
            if (row['total_tokens'] or 0)>=MAX_EXPLORATORY_TOTAL:
                reason='No accepted delivery after spending at least 1.5 times the full S0 A2 baseline tokens; context-only screening cannot meet its cost-reduction purpose.'
            elif begun:
                continue
            elif (row['total_tokens'] or 0)>=BASELINE_TOTAL:
                reason='No official implementation started after spending at least the full S0 A2 baseline tokens.'
            elif len(windows)>=10 and all(w['next_business_input']>threshold for w in windows[-10:]):
                reason='Ten consecutive compactions leave the next business input above the compaction threshold, with no official implementation started.'
            if reason is None:
                continue
            decision=dict(arm=arm,time=time.time(),reason=reason,observed_tokens_lower_bound=row['total_tokens'],
                complete_stage_cost=False,comparison='Unsuccessful exploratory run; never count incomplete output as token savings.',
                final_inflight_usage='May remain unknown after cancellation; retain receipts and report separately.')
            (ARCHIVE/'results'/arm).mkdir(parents=True,exist_ok=True)
            (ARCHIVE/'results'/arm/'exploratory_stop.json').write_text(json.dumps(decision,indent=2)+'\n')
            for job in data['jobs']:
                req=read(job['request']);modelroot=Path(job['request']).parents[2]
                jobs=ProcessJobs(modelroot/'jobs')
                if not (jobs.directory(req['job_id'])/'result.json').exists():
                    jobs.cancel(req['job_id'])
            decisions[arm]=decision
            print(json.dumps(decision),flush=True)
        terminal=[]
        for arm in ARMS:
            p=root/arm/'task12_o02_p01/repeat_1/chain/result_A2.json'
            terminal.append(p.exists() and read(p)['status'] in ('complete','failed'))
        if all(terminal):
            break
        time.sleep(15)


if __name__=='__main__':
    main()

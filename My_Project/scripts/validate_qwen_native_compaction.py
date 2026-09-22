"""Replay real archived history through native typed-history compaction."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from openai import OpenAI
from robolab.benchmark.context_compaction import ResponsesContextManager
from robolab.benchmark.openai_workspace_agent import SYSTEM_INSTRUCTIONS, WORKSPACE_TOOLS


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--endpoint',default='http://127.0.0.1:8000/v1')
    p.add_argument('--model',default='Qwen3.8-27B-FP8-gpu3')
    args=p.parse_args()
    source=args.source.read_bytes(); payload=json.loads(source)
    history=payload['session_history']; args.output.mkdir(parents=True,exist_ok=True)
    client=OpenAI(api_key='local',base_url=args.endpoint,max_retries=0)
    manager=ResponsesContextManager(counter_url='http://127.0.0.1:8804',
        base_url=args.endpoint,model=args.model,
        instructions=SYSTEM_INSTRUCTIONS,tools=WORKSPACE_TOOLS,client=client,
        archive_root=args.output/'archives',session_id=payload.get('session_id','replay'),
        deadline=time.monotonic()+1800,effort='medium')
    report={'source':str(args.source),'source_sha256':hashlib.sha256(source).hexdigest()}
    try:
        reduced=manager.admit(history,20480)
        (args.output/'compacted_history.json').write_text(json.dumps(reduced,indent=2))
        report.update(status='completed',before=manager.count(history),after=manager.count(reduced))
    except Exception as exc:
        report.update(status='failed',error=f'{type(exc).__name__}: {exc}')
    finally:
        report.update(events=manager.events,summary_calls=manager.summary_calls)
        (args.output/'report.json').write_text(json.dumps(report,indent=2))
    print(json.dumps({k:v for k,v in report.items() if k not in ('summary_calls','events')}),flush=True)
    return 0 if report['status']=='completed' else 1


if __name__=='__main__': raise SystemExit(main())

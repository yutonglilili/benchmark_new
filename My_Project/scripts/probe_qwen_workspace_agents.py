"""Concurrent real workspace-tool sessions; diagnostic, not ASPIRE task eval."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import uuid

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from robolab.benchmark.openai_workspace_agent import run_openai_workspace_agent


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--endpoint',required=True);p.add_argument('--model',required=True)
    p.add_argument('--workers',type=int,default=8);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    def run(i):
        root=a.output/f'worker_{i:02d}';workspace=root/'workspace'
        (workspace/'inputs').mkdir(parents=True,exist_ok=True)
        (workspace/'outputs').mkdir(exist_ok=True)
        marker=uuid.uuid4().hex
        (workspace/'inputs/task.txt').write_text(f'Your private marker is {marker}.')
        session_id=uuid.uuid4().hex
        turns=[]
        for turn,prompt in enumerate([
            'Read inputs/task.txt, then write outputs/memory.json with a JSON object containing the exact marker under key marker. Do not guess it. Reply DONE after writing.',
            'Continue this same session. Read outputs/memory.json and write outputs/verified.json containing the same marker and verified=true. Reply DONE after writing.'
        ],start=1):
            rc,payload=run_openai_workspace_agent(prompt=prompt,model=a.model,
                reasoning_effort='medium',workspace=workspace,role_root=root/'history',
                turn=turn,session_id=session_id,timeout_seconds=600,max_output_tokens=65536,
                response_path=root/'history'/f'turn_{turn:03d}'/'response.json',log_path=root/'agent.log',
                environment={'ASPIRE_OPENAI_API_KEY':'local','ASPIRE_OPENAI_BASE_URL':a.endpoint,
                             'QWEN_MAX_TOKENS':'20480','QWEN_CONTEXT_COUNTER_URL':'http://127.0.0.1:8804'})
            turns.append({'rc':rc,'reason':payload['terminal_reason'],'duration_ms':payload['duration_ms'],
                          'usage':payload['usage'],'calls':len(payload['api_calls'])})
            if rc: break
        try:
            result=json.loads((workspace/'outputs/verified.json').read_text())
            valid=result.get('marker')==marker and result.get('verified') is True
        except Exception:valid=False
        report={'worker':i,'ok':valid and len(turns)==2 and all(t['rc']==0 for t in turns),'turns':turns}
        print(json.dumps(report),flush=True);return report
    with ThreadPoolExecutor(max_workers=a.workers) as pool:results=list(pool.map(run,range(a.workers)))
    result={'scope':'Two-turn workspace-tool session probe only','workers':a.workers,
            'passed':sum(r['ok'] for r in results),'results':results}
    (a.output/'summary.json').write_text(json.dumps(result,indent=2))
    return 0 if result['passed']==a.workers else 1


if __name__=='__main__':raise SystemExit(main())

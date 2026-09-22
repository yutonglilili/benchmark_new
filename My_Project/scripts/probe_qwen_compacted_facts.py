"""Audit factual continuation of a compacted real session, without tools executing."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import copy
import hashlib
import json
from pathlib import Path
import sys
import time
import uuid
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from openai import OpenAI
from robolab.benchmark.openai_workspace_agent import SYSTEM_INSTRUCTIONS, WORKSPACE_TOOLS


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--history',type=Path,required=True)
    p.add_argument('--evidence-root',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--endpoint',default='http://127.0.0.1:8003/v1')
    p.add_argument('--model',default='Qwen3.8-27B-FP8-gpu5')
    p.add_argument('--workers',type=int,default=8)
    a=p.parse_args();history=json.loads(a.history.read_text())
    truth={};files={}
    for candidate in sorted(a.evidence_root.glob('candidate_*')):
        records=list(candidate.glob('evaluation_attempts/*/*/oracle/run/benchmark_results.json'))
        if not records:raise ValueError(f'No benchmark evidence for {candidate}')
        successes=0
        for path in records:
            raw=path.read_bytes();payload=json.loads(raw)
            files[str(path)]=hashlib.sha256(raw).hexdigest()
            for arch in payload['architectures'].values():
                for protocol in arch['protocols'].values():
                    successes+=int(protocol['success_count'])
        truth[candidate.name.removeprefix('candidate_')]=successes>0
    if len(truth)!=8:raise ValueError('Expected eight real candidate evidence roots')
    def run(index):
        marker=uuid.uuid4().hex
        h=copy.deepcopy(history)
        h.append({'role':'user','content':
            'Pause the robot workflow for a factual memory audit. Do not use tools or write files. '
            'Return only a JSON object, without markdown, with keys marker, candidate_ids '
            '(letters of all candidates in the latest completed evolutionary evaluation), '
            'successful_candidates (letters with verified task completion), and next_steps '
            '(a short evidence-grounded plan, clearly distinguishing hypotheses). '
            f'Use this private marker exactly: {marker}. Base facts only on this session history.'})
        start=time.monotonic()
        try:
            client=OpenAI(api_key='local',base_url=a.endpoint,max_retries=0)
            response=client.responses.create(model=a.model,instructions=SYSTEM_INSTRUCTIONS,
                input=h,tools=WORKSPACE_TOOLS,tool_choice='none',parallel_tool_calls=False,
                reasoning={'effort':'medium'},max_output_tokens=20480,store=False,timeout=200,
                extra_body={'chat_template_kwargs':{'enable_thinking':True}})
            result=json.loads(response.output_text)
            ok=(response.status=='completed' and result.get('marker')==marker
                and sorted(result.get('candidate_ids',[]))==sorted(truth)
                and sorted(result.get('successful_candidates',[]))==sorted(k for k,v in truth.items() if v)
                and not any(item.type=='function_call' for item in response.output))
            return {'worker':index,'ok':ok,'seconds':time.monotonic()-start,
                    'result':result,'response':response.model_dump(exclude_none=True)}
        except Exception as exc:
            return {'worker':index,'ok':False,'seconds':time.monotonic()-start,'error':str(exc)}
    with ThreadPoolExecutor(max_workers=a.workers) as pool:results=list(pool.map(run,range(a.workers)))
    report={'scope':'Compacted native-history factual continuation; no tools executed',
            'ground_truth':truth,'evidence_sha256':files,'results':results,
            'passed':sum(r['ok'] for r in results),'workers':a.workers}
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(report,indent=2))
    print(json.dumps({k:v for k,v in report.items() if k not in ('results','evidence_sha256')}),flush=True)
    return 0 if report['passed']==a.workers else 1


if __name__=='__main__':raise SystemExit(main())

"""Read-only runtime evidence for the distributed 32-worker CAP-X trial."""
import argparse
import json
import os
import re
from pathlib import Path
import subprocess
import time


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,required=True)
    p.add_argument('--seconds',type=int,default=3600)
    a=p.parse_args();root=a.root.resolve();deadline=time.monotonic()+a.seconds
    peak={'processes':0,'model_ready':0,'executing':0}
    root.mkdir(parents=True,exist_ok=True)
    if (root/'runtime_latest.json').exists():
        peak.update(json.loads((root/'runtime_latest.json').read_text()).get('peak',{}))
    with (root/'runtime_samples.jsonl').open('a') as stream:
        while time.monotonic()<deadline:
            rows=subprocess.check_output(['ps','-eo','pid,args'],text=True).splitlines()
            active=[row for row in rows if str(root) in row and '/policies/capx_family/evaluate_lift2.py ' in row]
            plan=json.loads((root/'placement.json').read_text()) if (root/'placement.json').exists() else []
            ready=[];executing=[];oom=[];query_seconds=[];api_timeouts=[]
            for item in plan:
                out=root/f"replica_{item['replica']}"/item['task']/f"seed_{item['seed']}"
                log=out/'pilot.log'
                text=log.read_text(errors='replace') if log.exists() else ''
                query_seconds.extend(float(x) for x in re.findall(r'Time taken to query model: ([0-9.]+) seconds',text))
                if 'Read timed out' in text or 'Request timed out' in text:api_timeouts.append(item['worker'])
                if 'out of memory' in text.lower() or 'OutOfMemoryError' in text:oom.append(item['worker'])
                if not any(str(out) in row for row in active):continue
                if '[Single Model Ensemble]' in text:ready.append(item['worker'])
                if 'Number of code blocks:' in text or any(out.glob('**/tool_trace/*.json')):
                    executing.append(item['worker'])
            gpu=subprocess.check_output(['nvidia-smi','--query-gpu=index,memory.used,memory.free',
                                         '--format=csv,noheader,nounits'],text=True).strip()
            record={'time':time.time(),'processes':len(active),'model_ready':len(ready),
                    'executing':len(executing),'oom_workers':oom,'gpu_memory_csv':gpu,
                    'completed_model_queries':len(query_seconds),
                    'max_model_query_seconds':max(query_seconds,default=0),
                    'api_timeout_workers':api_timeouts}
            for key in peak:peak[key]=max(peak[key],record[key])
            record['peak']=dict(peak)
            stream.write(json.dumps(record)+'\n');stream.flush()
            (root/'runtime_latest.json').write_text(json.dumps(record,indent=2))
            print(json.dumps({k:v for k,v in record.items() if k!='gpu_memory_csv'}),flush=True)
            results=root/'results.json'
            if results.exists() and len(json.loads(results.read_text()))==32 and not active:break
            time.sleep(10)


if __name__=='__main__':main()

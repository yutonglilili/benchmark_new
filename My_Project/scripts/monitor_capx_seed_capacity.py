"""Persist pool, GPU and full vLLM timing histograms for the 8-seed capacity test."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.monitor_capx_matched_ab import snapshot
from scripts.run_capx_seed_capacity import get,atomic


def main():
 p=argparse.ArgumentParser();p.add_argument('root',type=Path);a=p.parse_args();root=a.root.resolve()
 plan=json.loads((root/'plan.json').read_text())
 endpoints=[e for g in plan['groups'] for e in g['endpoints']]
 def full(e):
  try:return e,get(e.removesuffix('/v1')+'/metrics',raw=True)
  except Exception as ex:return e,{'error':str(ex)}
 while True:
  state=snapshot(root)
  for g in plan['groups']:
   state['groups'][g['name']]['harness_requests']=len(list((root/g['name']/'harness').glob('seed_*/capx-*')))
  with ThreadPoolExecutor(max_workers=3) as pool:state['full_vllm_metrics']=dict(pool.map(full,endpoints))
  atomic(root/'status.json',state)
  with (root/'monitor.jsonl').open('a') as f:f.write(json.dumps(state)+'\n')
  if not any(p['alive'] for p in state['processes'] if p['name']!='pool'):
   atomic(root/'vllm_final.json',dict(time=time.time(),endpoints=state['full_vllm_metrics']))
   return
  time.sleep(15)
if __name__=='__main__':main()

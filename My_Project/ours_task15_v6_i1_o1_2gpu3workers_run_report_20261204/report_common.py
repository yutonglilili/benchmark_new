"""Read-only source accounting and export helpers; never execute experiment code."""
from collections import Counter,defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean,median,pstdev
from zoneinfo import ZoneInfo
import csv,hashlib,json,math
HERE=Path(__file__).resolve().parent
BASE=Path('/data-training/lyt/outputs/ours_codex_optimization_20261204_184707')
RUN=BASE/'real-task15-acceptance/execution'
TASK=RUN/'ours/tasks/task_15'
REPO=Path('/home/lyt/benchmark_new/My_Project')
SOURCES={};TABLES={}
def sha(path):
 h=hashlib.sha256()
 with Path(path).open('rb') as f:
  for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
 return h.hexdigest()
def read(path):
 p=Path(path);raw=p.read_bytes()
 if not p.resolve().is_relative_to(HERE):SOURCES[str(p)]=hashlib.sha256(raw).hexdigest()
 return json.loads(raw)
def csv_read(path):
 if not Path(path).resolve().is_relative_to(HERE):SOURCES[str(path)]=sha(path)
 with Path(path).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def save(name,value):
 (HERE/name).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')
def csv_out(name,rows,fields=None):
 TABLES[name]=len(rows);keys=fields or list(dict.fromkeys(k for row in rows for k in row))
 with (HERE/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=keys);w.writeheader();w.writerows({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(list,dict)) else v for k,v in r.items()} for r in rows)
def distribution(values):
 v=sorted(values)
 if not v:return {'n':0}
 def q(x):
  p=(len(v)-1)*x;a=math.floor(p);b=math.ceil(p);return v[a]+(v[b]-v[a])*(p-a)
 return dict(n=len(v),sum=sum(v),mean=mean(v),median=median(v),min=v[0],p05=q(.05),p25=q(.25),p75=q(.75),p95=q(.95),max=v[-1],population_std=pstdev(v))
def wilson(s,n):
 z=1.959963984540054;r=s/n;c=(r+z*z/(2*n))/(1+z*z/n);d=z*math.sqrt(r*(1-r)/n+z*z/(4*n*n))/(1+z*z/n);return [c-d,c+d]
def span_union(spans):
 result=[]
 for a,b in sorted(spans):
  assert b>=a
  if result and a<=result[-1][1]:result[-1][1]=max(result[-1][1],b)
  else:result.append([a,b])
 return result
def union_seconds(spans):return sum(b-a for a,b in span_union(spans))
def local_time(v):return datetime.fromtimestamp(v,ZoneInfo('Asia/Shanghai')).isoformat(timespec='milliseconds')
def decode(v):
 if isinstance(v,dict):
  if v.get('__ours_type__') in ('dict','list','tuple'):return decode(v['items'])
  return {k:decode(x) for k,x in v.items()}
 if isinstance(v,list):return [decode(x) for x in v]
 return v

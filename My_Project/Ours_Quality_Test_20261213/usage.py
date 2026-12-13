import json,sys,shutil
from pathlib import Path
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent))
from scripts.ours.experiments.workload import report
for n in ['manifest','early']:
 m=json.load(open(n+'.json'));root=Path(m['output_root'])
 if not (root/'quality').exists():continue
 report(m)
 data=json.load(open(root/'analysis/summary.json'))
 for r in data['rows']: print(r['sample'],r['stage'],r['responses'],r['total_tokens'],r['delivery'],r['usage_complete'])
 (D/(n+'_usage.json')).write_text(json.dumps(data,indent=2))

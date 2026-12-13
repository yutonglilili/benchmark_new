"""Bounded model stage replay scheduler; successful runs are resumable."""
import concurrent.futures,json,subprocess,time,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
MANIFEST=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else HERE/'manifest.json'
M=json.loads(MANIFEST.read_text())
PYTHON=M['execution']['python']
LOGS=HERE/'run_logs';LOGS.mkdir(exist_ok=True)
def run(row):
 arm,sample=row['arm'],row['sample'];project=Path(M['arms'][arm]['project_root'])
 cmd=[PYTHON,'-B',str(project/'scripts/ours/experiments/stagewise_replay.py'),'run','--manifest',str(MANIFEST),'--arm',arm,'--sample',sample,'--repeat',str(row['repeat']),'--roles',row.get('roles','A4,A5')]
 with (LOGS/f'{arm}_{sample}.log').open('a') as log:
  started=time.time();rc=subprocess.run(cmd,cwd=project,stdout=log,stderr=subprocess.STDOUT).returncode
 return dict(**row,returncode=rc,started=started,finished=time.time())
if __name__=='__main__':
 rows=[]
 with concurrent.futures.ThreadPoolExecutor(max_workers=M.get('scheduler_concurrency',M['execution']['concurrency'])) as pool:
  futures=[pool.submit(run,row) for row in M.get('execution_schedule',M['schedule'])]
  for future in concurrent.futures.as_completed(futures):
   rows.append(future.result());(HERE/'scheduler_status.json').write_text(json.dumps(rows,indent=2))
 print(json.dumps(rows),flush=True)

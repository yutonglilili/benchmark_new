"""Run the catalog's complete fixed manual program for each requested task.

Tasks run sequentially; each uses the normal suite with up to4 workers/GPU.
This does not merge successful cases or alter any task/native/physics source.
"""
from __future__ import annotations
import argparse,hashlib,json,subprocess,sys
from pathlib import Path

PROJECT=Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog',type=Path,default=PROJECT/'manual_codes/combo_skill/FIXED_PROGRAM_CATALOG.json')
    parser.add_argument('--tasks',nargs='+',help='Canonical task names or numbers25..34; default all10.')
    parser.add_argument('--output-dir',type=Path)
    parser.add_argument('--gpus',nargs='+',type=int,default=[5,1,4,3])
    parser.add_argument('--workers-per-gpu',type=int,default=4)
    parser.add_argument('--shared-gpu-admission-dir',type=Path,help='Defaults to the campaign admission directory, sharing its4/GPU cap.')
    # The fixed source/validation records retain the historical 16-seed
    # cohort, but every new formal replay uses the current 48-seed manifest
    # (development 1-12, validation 13-24, evaluation 25-48).
    parser.add_argument('--seeds',nargs='+',type=int,default=list(range(1,49)))
    parser.add_argument('--verify-only',action='store_true',help='Read and verify source/validation; start no simulation.')
    parser.add_argument('--dry-run',action='store_true',help='Print normal suite commands; create no files or processes.')
    args=parser.parse_args();catalog=json.loads(args.catalog.read_text());available=catalog['tasks'];selected=[]
    for value in args.tasks or available:
        name=next((name for name in available if value==name or value==name[5:7]),None)
        if name is None:parser.error(f'Unknown task {value}; use25..34 or a catalog name.')
        if name not in selected:selected.append(name)
    if not 1<=args.workers_per_gpu<=4:parser.error('workers-per-gpu must be1..4.')
    if len(set(args.gpus))!=len(args.gpus)or not args.gpus:parser.error('GPU IDs must be unique.')
    if any(seed not in range(1,49)for seed in args.seeds)or len(set(args.seeds))!=len(args.seeds):parser.error('Seeds must be unique formal IDs1..48.')
    if not args.verify_only and args.output_dir is None:parser.error('--output-dir is required for running or --dry-run.')
    if args.output_dir is not None:
        from robolab.benchmark.storage import output_path
        args.output_dir = output_path(args.output_dir)
    if args.output_dir is not None and args.output_dir.exists()and not args.verify_only:parser.error('Use a new output directory; existing results are never overwritten/reused.')
    admission=args.shared_gpu_admission_dir or Path(catalog['authoritative_current_fixed_status']).parent/'gpu_admission'
    commands=[];verified=[]
    for name in selected:
        entry=available[name];source=Path(entry['source_dir']);validation=json.loads(Path(entry['validation']).read_text());hashes={f.name:hashlib.sha256(f.read_bytes()).hexdigest()for f in sorted(source.glob('*.py'))};version=hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()[:16]
        if hashes!=validation['source_hashes']or version!=entry['manual_version']:raise RuntimeError(f'Entire frozen source changed: {name}')
        rows=validation['rows']
        if sorted(x['seed']for x in rows)!=list(range(1,17))or sum(x['native_whole_success']for x in rows)!=entry['native_successes']:raise RuntimeError(f'Catalog validation disagrees: {name}')
        verified.append(dict(task=name,version=version,complete_modules=len(hashes),archived_native_successes=entry['native_successes'],archived_original_trials=16,qualified=entry['qualified_for_native_90_percent_goal']))
        if args.verify_only:continue
        wall=max(float(x['code_wall_budget_s'])for x in rows)
        commands.append([sys.executable,str(PROJECT/'scripts/manual/run_manual_single_skill_suite.py'),'--task-family','combo','--tasks',name,'--manual-source-dir',str(source),'--output-dir',str(args.output_dir.resolve()/name),'--gpus',*map(str,args.gpus),'--workers-per-gpu',str(args.workers_per_gpu),'--shared-gpu-admission-dir',str(admission),'--shared-gpu-worker-cap','4','--shared-admission-poll-seconds','.1','--seeds',*map(str,args.seeds),'--code-budget',str(wall),'--startup-allowance','900','--video-fps','5','--oracle','--owned-mps'])
    print(json.dumps(dict(verified=verified,commands=commands,starts_simulation=not(args.verify_only or args.dry_run),scope='Exact full frozen source per task. Historical 16-seed validation rates are retained as provenance; new formal replays use the current 48-seed cohort. A selected subset does not establish a 48-seed rate. Native tasks/seeds/assets/predicates/600s physics and original tools remain unchanged.'),indent=2),flush=True)
    if args.verify_only or args.dry_run:return
    args.output_dir.mkdir(parents=True,exist_ok=False)
    for cmd in commands:subprocess.run(cmd,cwd=PROJECT,check=True)

if __name__=='__main__':main()

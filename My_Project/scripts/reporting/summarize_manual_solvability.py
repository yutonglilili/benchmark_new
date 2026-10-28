#!/usr/bin/env python3
"""Historical 16-seed manual reports; not the current 48-seed Benchmark reporter."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]

# Historical task identities must not be replaced by the renumbered current catalog.
HISTORICAL_SINGLE_TASKS = ('task_41_nav2_microwave', 'task_42_nav2_apple', 'task_01_banana_plate', 'task_16_bowl_basket', 'task_21_open_drawerA1', 'task_31_open_doorA1', 'task_43_nav2_dining_table_with_drawer', 'task_05_coke_opened_basket', 'task_15_fender_opened_basket', 'task_26_close_drawerA1', 'task_23_open_drawerB1', 'task_33_open_doorB1', 'task_44_nav2_apple_in_drawer', 'task_48_nav2_pink_bowl_livingroom', 'task_07_cup_opened_cabinet', 'task_19_cup_opened_drawer', 'task_25_open_airfryerA', 'task_35_open_microwaveA', 'task_47_nav2_apple_dining_table', 'task_28_close_drawerB1', 'task_30_close_airfryerA', 'task_36_close_doorA1', 'task_38_close_doorB1', 'task_40_close_microwaveA')


def summarize(runs, output, task_family='single'):
    output.mkdir(parents=True, exist_ok=True)
    tasks = list(HISTORICAL_SINGLE_TASKS)
    if task_family == 'combo':
        catalog = yaml.safe_load((ROOT/'configs/benchmark/combo_tasks.yaml').read_text())
        tasks = [Path(t['task_file']).stem for t in catalog['tasks']]
    rows, candidates, infrastructure = [], [], []
    for run in runs:
        invocation_path = run/'invocation.json'
        if not invocation_path.exists():
            continue
        invocation = json.loads(invocation_path.read_text())
        interrupted_keys=set()
        cancellation=run/'superseded_by_code_fix.json'
        if cancellation.exists():
            for name in json.loads(cancellation.read_text()).get('interrupted_cases',[]):
                task,text=name.rsplit('_seed',1)
                interrupted_keys.add((task,int(text)))
        planned_keys = {(r['task'], int(r['seed'])) for r in invocation['trial_plan']} if invocation.get('trial_plan') else None
        source = run/'manual_source'
        hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(source.glob('*.py'))}
        version = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()[:16]
        frozen = bool(hashes) and 'oracle.py' in hashes and 'runner.py' in hashes
        candidate = dict(run=str(run), manual_version=version, source_hashes=hashes,
                         source_frozen_at_run_start=frozen, tasks=[])
        for result_path in run.glob('gpu*_worker*_results.json'):
            for result in json.loads(result_path.read_text()):
                report_path=Path(result.get('report') or run/'missing_report.json')
                report=json.loads(report_path.read_text()) if report_path.exists() else {}
                if 'execution_seconds' not in report:
                    interrupted = bool(report.get('tool_calls')) or (
                        'startup_seconds' in report and report.get('failure_phase')!='startup_or_fixture')
                    infrastructure.append(dict(run=str(run),task=result['task'],seed=result['seed'],
                        returncode=result.get('returncode'),error=result.get('error') or report.get('error'),
                        log=result.get('log'),report=str(report_path),
                        category='interrupted_execution_without_verdict' if interrupted else 'before_task_execution'))
                for attempt in result.get('startup_attempts',[]):
                    infrastructure.append(dict(run=str(run),task=result['task'],seed=result['seed'],
                        returncode=attempt.get('returncode'),error=attempt.get('error'),
                        log=attempt['log'],report=attempt['report'],category='archived_startup_retry'))
        for task in invocation.get('tasks') or tasks:
            verdicts = []
            for seed in invocation['seeds']:
                if (task,seed) in interrupted_keys:
                    continue
                if planned_keys is not None and (task,seed) not in planned_keys:
                    continue
                path = run/f'{task}_seed{seed:02d}'/'report.json'
                if not path.exists():
                    continue
                report = json.loads(path.read_text())
                if 'execution_seconds' not in report or report.get('failure_phase') == 'startup_or_fixture':
                    continue
                success = bool(report.get('task_success'))
                trial_version = version
                if not frozen:
                    trial_hashes = {p.name:hashlib.sha256(p.read_bytes()).hexdigest()
                                    for p in sorted((path.parent/'manual_source').glob('*.py'))}
                    trial_version = hashlib.sha256(json.dumps(trial_hashes, sort_keys=True).encode()).hexdigest()[:16]
                row = dict(run=str(run), manual_version=trial_version, task=task, seed=seed,
                           partition='development' if seed<=4 else 'validation' if seed<=8 else 'evaluation',
                           success=success, seconds=report['execution_seconds'],
                           error=report.get('error'), report=str(path),
                           video=str(path.parent/'videos/video_combined.mp4'),
                           tool_trace=str(path.parent/'tool_trace'))
                rows.append(row)
                verdicts.append(row)
            full = len(verdicts)==16 and {r['seed'] for r in verdicts}==set(range(1,17))
            planned_count=sum(t==task for t,_ in planned_keys) if planned_keys is not None else len(invocation['seeds'])
            candidate['tasks'].append(dict(task=task, planned=planned_count,
                verdicts=len(verdicts), successes=sum(r['success'] for r in verdicts),
                all_16_evaluated=full,
                proves_90_percent=frozen and full and sum(r['success'] for r in verdicts)>=15,
                failed_seeds=[r['seed'] for r in verdicts if not r['success']]))
        candidates.append(candidate)
    witnesses = {}
    for row in rows:
        if row['success']:
            witnesses[f"{row['task']}/seed{row['seed']:02d}"] = row
    task_results = []
    executed = {(r['task'], r['seed']) for r in rows}
    for task in tasks:
        proven = [dict(run=c['run'], manual_version=c['manual_version'], **t)
                  for c in candidates for t in c['tasks'] if t['task']==task and t['proves_90_percent']]
        seeds = sorted(r['seed'] for r in witnesses.values() if r['task']==task)
        evaluated = sorted(s for t,s in executed if t==task)
        task_results.append(dict(task=task, witnessed_success_seeds=seeds,
                                 evaluated_seeds=evaluated,
                                 unevaluated_seeds=[s for s in range(1,17) if s not in evaluated],
                                 evaluated_seeds_without_success=[s for s in evaluated if s not in seeds],
                                 seeds_without_success_witness=[s for s in range(1,17) if s not in seeds],
                                 fixed_candidates_proving_90_percent=proven))
    payload = dict(task_family=task_family, planned_unique_seeds=16*len(tasks), executed_unique_seeds=len(executed),
                   witnessed_success_seeds=len(witnesses),
                   tasks_proven_at_90_percent=sum(bool(t['fixed_candidates_proving_90_percent']) for t in task_results),
                   tasks=task_results, candidates=candidates, witnesses=witnesses,
                   interpretation='A success is a constructive witness. Failure of a candidate does not prove an impossible task. Rates from different code versions are never pooled.')
    (output/'solvability_summary.json').write_text(json.dumps(payload, indent=2, ensure_ascii=False)+'\n')
    with (output/'infrastructure_records.csv').open('w', newline='') as stream:
        writer=csv.DictWriter(stream, fieldnames=['run','task','seed','returncode','error','log','report','category'])
        writer.writeheader();writer.writerows(infrastructure)
    with (output/'execution_records.csv').open('w', newline='') as stream:
        writer=csv.DictWriter(stream, fieldnames=list(rows[0]) if rows else ['task'])
        writer.writeheader();writer.writerows(rows)
    lines=[('# 组合 skill 任务有解性验证' if task_family=='combo' else '# 单 skill 任务有解性验证'), '',
        f"已执行：{len(executed)}/{16*len(tasks)} 个 task/seed；已有成功见证：{len(witnesses)}/{16*len(tasks)}；固定程序完成全部 16 seed 且成功率至少 90%：{payload['tasks_proven_at_90_percent']}/{len(tasks)} 个任务。", '',
        '成功见证证明该 seed 可完成。程序失败、超时和启动失败都不能单独证明任务无解。',
        '每个任务须由同一冻结程序验证全部 16 seed，至少成功 15 次，才列为达到 90%。不同版本的成功率不合并。',
        '使用 oracle 仿真几何构造目标；动作经正常工具执行，物理接触抓取，无强制物体附着或资产/成功阈值修改。', '',
        '| 任务 | 已执行 | 有成功见证 | 固定程序达到 90% | 执行过但尚无成功的 seed | 尚未执行的 seed |',
        '|---|---:|---:|---|---|---|']
    for t in task_results:
        proof=t['fixed_candidates_proving_90_percent']
        detail='；'.join(f"{p['successes']}/16 [{p['manual_version']}]({p['run']}/SEED_AUDIT.md)" for p in proof) or '待验证'
        lines.append(f"| {t['task']} | {len(t['evaluated_seeds'])}/16 | {len(t['witnessed_success_seeds'])}/16 | {detail} | {t['evaluated_seeds_without_success']} | {t['unevaluated_seeds']} |")
    lines += ['', '逐次报告、视频、工具轨迹及代码版本见 [execution_records.csv](execution_records.csv) 和 [solvability_summary.json](solvability_summary.json)。']
    (output/'SOLVABILITY_STATUS.md').write_text('\n'.join(lines)+'\n')
    return payload


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runs', nargs='+', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--task-family', choices=('single','combo'), default='single')
    args=parser.parse_args()
    result=summarize([p.resolve() for p in args.runs], args.output_dir.resolve(), args.task_family)
    print(json.dumps({k:result[k] for k in ('witnessed_success_seeds','tasks_proven_at_90_percent')}))

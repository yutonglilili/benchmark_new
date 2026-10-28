#!/usr/bin/env python3
"""Summarize all planned manual seeds, keeping startup failures separate."""
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def read_json(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def failure_details(report, record):
    calls = report.get('tool_calls', [])
    codes = sorted({c['result']['failure_code'] for c in calls
                    if isinstance(c.get('result'), dict) and c['result'].get('failure_code')})
    events = report.get('oracle_events', [])
    room_routes = [e['value']['route'] for e in events if e.get('label') == 'oracle_room_route']
    room_contexts = [c.get('result', {}).get('current_room') for c in calls
                     if c['tool'] == 'get_room_context' and isinstance(c.get('result'), dict)]
    successful_grasps = [i for i, c in enumerate(calls) if c['tool'] == 'grasp_object'
                         and isinstance(c.get('result'), dict) and c['result'].get('success')]
    reason = report.get('error') or record.get('error')
    if report.get('failure_phase') == 'startup_or_fixture' or 'execution_seconds' not in report:
        category = 'infrastructure_or_fixture'
    elif reason and ('Timeout' in reason or 'budget' in reason.lower()):
        category = 'code_budget'
    elif room_routes and any(not route.get('success') for route in room_routes):
        category = 'room_route'
        failed_route = next(route for route in reversed(room_routes) if not route.get('success'))
        reason = reason or str(failed_route.get('failure_code'))
    elif not report.get('diagnostic_accept_transfer_staging') and room_routes and len(room_contexts) > 1 and room_contexts[-1] != room_routes[-1].get('destination_room'):
        category = 'manual_room_gate'
        reason = reason or f"Reached transfer point; current_room={room_contexts[-1]}, expected={room_routes[-1].get('destination_room')}"
    elif any(e.get('label') == 'oracle_navigation_failure' for e in events):
        category = 'navigation'
        reason = reason or next(e['value']['reason'] for e in reversed(events)
                                if e.get('label') == 'oracle_navigation_failure')
    elif successful_grasps and any(c.get('result') is False for c in calls[successful_grasps[-1] + 1:]
                                   if c['tool'] in ('move_hand', 'move_to_joint_positions')):
        category = 'post_grasp_motion'
    elif any('GRASP' in str(code).upper() or 'RETENTION' in str(code).upper() for code in codes):
        category = 'grasp_or_retention'
    elif any('IK' in str(code).upper() or 'COLLISION' in str(code).upper() for code in codes):
        category = 'motion_or_collision'
    else:
        category = 'predicate_false'
    failed = [c for c in calls if c.get('error') or c.get('result') is False
              or isinstance(c.get('result'), dict) and c['result'].get('success') is False]
    if not reason and failed:
        c = failed[-1]
        reason = c['tool'] + ': ' + str(c.get('error') or c.get('result'))
    return category, reason or 'Actions ended with task predicate false', codes


def summarize(root):
    invocation = read_json(root / 'invocation.json')
    if invocation is None:
        raise ValueError(f'No invocation.json in {root}')
    task_family = invocation.get('task_family', 'single')
    catalog_path = (
        ROOT / 'configs/benchmark/combo_tasks.yaml'
        if task_family == 'combo'
        else ROOT / 'configs/benchmark/single_skill_tasks.yaml'
    )
    catalog = yaml.safe_load(catalog_path.read_text())
    if task_family == 'combo':
        catalog_tasks = {
            Path(item['task_file']).stem: item for item in catalog['tasks']
        }
    else:
        catalog_tasks = {item['task_id']: item for item in catalog['tasks']}
    tasks = invocation['tasks'] or list(catalog_tasks)
    unknown_tasks = set(tasks) - set(catalog_tasks)
    if unknown_tasks:
        raise ValueError(f'Unknown {task_family} task IDs in invocation: {sorted(unknown_tasks)}')
    formal_seed_count = 48
    planned_keys = {(r['task'], int(r['seed'])) for r in invocation['trial_plan']} if invocation.get('trial_plan') else None
    records = {(r['task'], r['seed']): r for p in root.glob('gpu*_worker*_results.json')
               for r in (read_json(p) or [])}
    rows = []
    for task in tasks:
        manifest = read_json(ROOT / catalog_tasks[task]['seed_file'])
        if not isinstance(manifest, dict) or not isinstance(manifest.get('seeds'), list):
            raise ValueError(f'Invalid seed manifest for {task}: {catalog_tasks[task]["seed_file"]}')
        partitions = {s['seed_id']: s['partition'] for s in manifest['seeds']}
        for seed in invocation['seeds']:
            if planned_keys is not None and (task, seed) not in planned_keys:
                continue
            target = root / f'{task}_seed{seed:02d}'
            report = read_json(target / 'report.json') or {}
            record = records.get((task, seed), {})
            done = bool(record)
            # Final trial verdict is useful while video encoding/shutdown runs.
            verdict = 'execution_seconds' in report
            success = bool(report.get('task_success')) if verdict else False
            state = 'success' if success else 'failed' if verdict or done else 'running' if report else 'pending'
            category, reason, codes = failure_details(report, record) if state == 'failed' else (None, None, [])
            rows.append(dict(task=task, seed=seed, partition=partitions[seed], state=state,
                             success=success, verdict_available=verdict, process_finished=done,
                             category=category, reason=reason, failure_codes=codes,
                             seconds=report.get('execution_seconds'), returncode=record.get('returncode'),
                             report=str((target / 'report.json').relative_to(root)) if report else None,
                             video=str((target / 'videos/video_combined.mp4').relative_to(root))
                             if (target / 'videos/video_combined.mp4').is_file() else None,
                             log=f'{task}_seed{seed:02d}.log'))
    successes = sum(r['success'] for r in rows)
    verdicts = sum(r['verdict_available'] for r in rows)
    finished = sum(r['process_finished'] for r in rows)
    complete = finished == len(rows)
    known_failures = sum(r['state'] == 'failed' and r['verdict_available'] for r in rows)
    partition_results = {}
    for partition in ('development', 'validation', 'evaluation'):
        trials = [r for r in rows if r['partition'] == partition]
        if trials:
            partition_results[partition] = dict(planned=len(trials), successes=sum(r['success'] for r in trials),
                                                verdicts=sum(r['verdict_available'] for r in trials))
    task_results = []
    for task in tasks:
        trials = [r for r in rows if r['task'] == task]
        passed = sum(r['success'] for r in trials)
        task_done = all(r['process_finished'] for r in trials)
        task_results.append(dict(task=task, planned=len(trials), successes=passed,
                                 verdicts=sum(r['verdict_available'] for r in trials),
                                 complete=task_done, rate=passed / len(trials),
                                 reaches_90_percent=passed / len(trials) >= .9 if task_done else None,
                                 maximum_possible_rate=(len(trials) - sum(r['state'] == 'failed' and r['verdict_available'] for r in trials)) / len(trials),
                                 failed_seeds=[r['seed'] for r in trials if r['state'] == 'failed'],
                                 failure_categories=dict(Counter(r['category'] for r in trials if r['category']))))
    payload = dict(planned=len(rows), process_finished=finished, verdicts=verdicts, successes=successes,
                   complete=complete, minimum_successes_for_90_percent=math.ceil(.9 * len(rows)),
                   overall_rate=successes / len(rows),
                   known_task_failures=known_failures,
                   maximum_possible_rate=(len(rows) - known_failures) / len(rows),
                   can_still_reach_90_percent=(len(rows) - known_failures) / len(rows) >= .9,
                   completed_verdict_rate=successes / verdicts if verdicts else None,
                   reaches_90_percent=successes / len(rows) >= .9 if complete else None,
                   infrastructure_failures=sum(r['category'] == 'infrastructure_or_fixture' for r in rows),
                   startup_retry_count=sum(len(r.get('startup_attempts',[])) for r in records.values()),
                   partitions=partition_results, tasks=task_results, trials=rows)
    destination = root / 'seed_audit_summary.json'
    temporary = destination.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + '\n')
    temporary.replace(destination)
    lines = ['# 单 skill manual code 冻结 seed 验证', '',
             f"配置：GPU {invocation['gpus']}，每卡 {invocation['workers_per_gpu']} worker，动作预算 {invocation['code_budget']} 秒。",
             f"诊断变体：真实 mesh 导航投影={invocation.get('diagnostic_exact_navigation_mesh', False)}；接受 transfer staging={invocation.get('diagnostic_accept_transfer_staging', False)}。",
             f"进程完成 {finished}/{len(rows)}；真实任务判据已返回 {verdicts} 次；成功 {successes} 次。",
             f"整体 90% 门槛：至少 {math.ceil(.9 * len(rows))}/{len(rows)} 成功。每任务 {formal_seed_count} seed 时需至少 {math.ceil(.9 * formal_seed_count)} 次成功。", '',
             'Oracle 使用仿真几何生成目标，物理动作走正常工具接口。此结果不代表视觉策略或 LLM 成功率。',
             '失败分类描述观测到的阶段，不能单凭 manual 失败断言资产有问题。启动失败另列，不能视为任务不可解。', '',
             '| 任务 | 成功/计划 | 判据已返回 | 达到90% | 失败seed | 失败阶段 |',
             '|---|---:|---:|---|---|---|']
    for t in task_results:
        state = '是' if t['reaches_90_percent'] else '否' if t['complete'] else '待完成'
        lines.append(f"| {t['task']} | {t['successes']}/{t['planned']} | {t['verdicts']} | {state} | {t['failed_seeds']} | {t['failure_categories']} |")
    lines += ['', '失败证据：', '', '| 任务/seed | 阶段 | 记录 | 视频/日志 |', '|---|---|---|---|']
    for r in rows:
        if r['state'] == 'failed':
            report = f"[report]({r['report']})" if r['report'] else '无报告'
            video = f"[video]({r['video']}) · " if r['video'] else ''
            lines.append(f"| {r['task']}/{r['seed']} | {r['category']} | {report} | {video}[log]({r['log']}) |")
    (root / 'SEED_AUDIT.md').write_text('\n'.join(lines) + '\n')
    return {k: v for k, v in payload.items() if k not in ('tasks', 'trials')}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(args.root.resolve()), ensure_ascii=False))

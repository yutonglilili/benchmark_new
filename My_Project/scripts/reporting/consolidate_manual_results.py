#!/usr/bin/env python3
"""Keep one complete, independently checked manual cohort per task.

Only outputs from the 20261013 manual campaign are eligible for deletion.
All selected trials are relocated and verified before obsolete outputs are removed.
"""
from __future__ import annotations

import csv
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil

from scripts.reporting.export_manual_failure_evidence import export as export_failures
from scripts.reporting.export_manual_physics_integrity import export as export_physics
from scripts.reporting.export_manual_review import export as export_review
from scripts.reporting.summarize_manual_solvability import summarize

ROOT = Path(__file__).resolve().parents[2]
OUTPUT_ROOT = Path("/data-training/lyt/outputs")
OUT = OUTPUT_ROOT/'manual_solvability_20261013'


def read_json(path):
    return json.loads(path.read_text())


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False)+'\n')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_hashes(path):
    return {p.name: sha(p) for p in sorted(path.glob('*.py'))}


def version(hashes):
    return hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()[:16]


def obsolete_outputs():
    patterns = ('manual_solvability_v*20261013*',
                'manual_single_skill_seed_audit_20261013*',
                'manual_single_skill_mps_pilot*20261013*')
    paths = {p for pattern in patterns for p in (OUTPUT_ROOT).glob(pattern)}
    minimal = OUTPUT_ROOT/'manual_kit_minimal.log'
    if minimal.exists():
        paths.add(minimal)
    return sorted(paths)


def check_case(case, task, expected_hashes):
    expected = ('runner.py', 'tools_common.py', 'oracle.py', task+'.py')
    actual = {name: sha(case/'manual_source'/name) for name in expected}
    if any(actual[name] != expected_hashes[name] for name in expected):
        raise RuntimeError(f'Executed source mismatch: {case}')
    report = read_json(case/'report.json')
    if 'execution_seconds' not in report or report.get('failure_phase') == 'startup_or_fixture':
        raise RuntimeError(f'Missing completed physical verdict: {case}')
    cameras = report.get('videos', {}).get('cameras', {})
    if len(cameras) != 5:
        raise RuntimeError(f'Expected five recorded cameras: {case}')
    videos = {}
    for name, info in cameras.items():
        path = case/'videos'/Path(info['combined_path']).name
        if not path.is_file() or path.stat().st_size <= 64:
            raise RuntimeError(f'Missing or empty video: {path}')
        with path.open('rb') as stream:
            if b'ftyp' not in stream.read(64):
                raise RuntimeError(f'Invalid MP4 container header: {path}')
        videos[name] = dict(path=str(path), bytes=path.stat().st_size,
                            inode=path.stat().st_ino, frames=info.get('frame_count'))
    return dict(success=bool(report['task_success']),
                executed_source_sha256=version(actual), videos=videos)


def replace_paths(value, pairs):
    if isinstance(value, dict):
        return {key: replace_paths(item, pairs) for key, item in value.items()}
    if isinstance(value, list):
        return [replace_paths(item, pairs) for item in value]
    if isinstance(value, str):
        for old, new in pairs:
            value = value.replace(old, new)
        return value
    return value


def relocate_case_metadata(case):
    # Some completed records were reused from an identical-source earlier run;
    # their embedded recording paths still point at that original directory.
    old_path = re.compile(re.escape(str(OUTPUT_ROOT))+
                          r'/manual_[^/]+/'+re.escape(case.name)+r'(?=/|["\s]|$)')
    for path in case.rglob('*'):
        if path.is_file() and path.suffix in ('.json', '.jsonl', '.md', '.csv'):
            text = path.read_text()
            updated = old_path.sub(str(case), text)
            if updated != text:
                path.write_text(updated)


def export_indexes(tasks):
    audit = []
    videos = []
    lines = ['# 保留的固定 manual code 与视频', '',
             '每个任务仅保留一个冻结版本和全部16个seed的真实执行。没有拼接不同版本。', '',
             '|任务|成功/16|固定代码|执行目录|成功视频示例|失败视频示例|',
             '|---|---:|---|---|---|---|']
    for task in tasks:
        run = Path(task['run'])
        hashes = source_hashes(run/'manual_source')
        records = []
        first_success = first_failure = None
        for seed in range(1, 17):
            case = run/f"{task['task']}_seed{seed:02d}"
            checked = check_case(case, task['task'], hashes)
            records.append(dict(seed=seed, report=str(case/'report.json'), **checked))
            for camera, info in checked['videos'].items():
                videos.append(dict(task=task['task'], seed=seed, success=checked['success'],
                    manual_version=task['manual_version'], camera=camera, video=info['path'],
                    bytes=info['bytes'], recorded_frames=info['frames'], report=str(case/'report.json')))
            primary = checked['videos']['rgb']['path']
            if checked['success'] and first_success is None:
                first_success = (seed, primary)
            if not checked['success'] and first_failure is None:
                first_failure = (seed, primary)
        successes = sum(r['success'] for r in records)
        identical = len({r['executed_source_sha256'] for r in records}) == 1
        if not identical or successes != task['best_fixed_successes']:
            raise RuntimeError(f'Retained rate/source mismatch: {task["task"]}')
        audit.append(dict(task=task['task'], manual_version=task['manual_version'],
            source_dir=task['source_dir'], successes=successes, seeds=16,
            identical_executed_sources=identical, source_matches_frozen_and_rate_matches=True,
            records=records))
        def link(sample):
            return f'[seed {sample[0]:02d}]({sample[1]})' if sample else '—'
        lines.append(f"|{task['task']}|{successes}/16|[manual_source]({task['source_dir']})|"
                     f"[结果]({run})|{link(first_success)}|{link(first_failure)}|")
    write_json(OUT/'fixed_source_and_video_audit.json', dict(
        checked_at=datetime.now().astimezone().isoformat(), tasks_checked=len(audit),
        seeds_checked=16*len(audit), all_tasks_one_fixed_source=True,
        combined_videos_checked=len(videos), issues=[], tasks=audit,
        video_check_scope='File existence, size, MP4 header and unchanged inode/size after relocation; not full decoding.'))
    with (OUT/'video_index.csv').open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(videos[0]))
        writer.writeheader()
        writer.writerows(videos)
    lines += ['', '[所有seed、所有相机视频路径](video_index.csv) · '
              '[固定源码核对记录](fixed_source_and_video_audit.json)', '']
    (OUT/'VIDEO_INDEX.md').write_text('\n'.join(lines))


def main():
    if (OUT/'cleanup_manifest.json').exists():
        raise RuntimeError('Cleanup already started; inspect cleanup_manifest.json before repeating.')
    best = read_json(OUT/'best_fixed_programs.json')
    history = read_json(OUT/'solvability_summary.json')
    selected = sorted(best['tasks'], key=lambda row: row['task'])
    if len(selected) != 24:
        raise RuntimeError('Expected 24 selected complete cohorts.')
    plan = []
    for task in selected:
        old = Path(task['run'])
        new = OUT/'results'/task['task']
        hashes = source_hashes(old/'manual_source')
        if version(hashes) != task['manual_version'] or new.exists():
            raise RuntimeError(f'Invalid version or occupied target: {old}')
        checks = [check_case(old/f"{task['task']}_seed{seed:02d}", task['task'], hashes)
                  for seed in range(1, 17)]
        if sum(c['success'] for c in checks) != task['best_fixed_successes']:
            raise RuntimeError(f'Actual success count differs: {old}')
        plan.append(dict(task=task['task'], source_run=str(old), retained_run=str(new),
                         manual_version=task['manual_version'], before=checks))
    obsolete = obsolete_outputs()
    manifest = dict(status='validated_before_relocation',
        created_at=datetime.now().astimezone().isoformat(),
        selection='Exactly one full16seed fixed cohort per task, matching the preceding reported table.',
        retained_tasks=24, retained_trials=384, retained_successes=360,
        historical_cross_version_success_witnesses_before_cleanup=history['witnessed_success_seeds'],
        history_scope='Historical cross-version executions are removed; retained execution statistics cover only the selected cohorts.',
        tasks=plan, obsolete_outputs=[str(p) for p in obsolete], deleted_outputs=[])
    write_json(OUT/'cleanup_manifest.json', manifest)
    mappings = []
    runs = []
    for task, entry in zip(selected, plan):
        old, new = Path(entry['source_run']), Path(entry['retained_run'])
        new.mkdir(parents=True)
        shutil.copytree(old/'manual_source', new/'manual_source',
                        ignore=shutil.ignore_patterns('__pycache__'))
        invocation = read_json(old/'invocation.json')
        invocation.update(output_dir=str(new), manual_source_dir=str(new/'manual_source'),
                          tasks=[task['task']], seeds=list(range(1, 17)),
                          trial_plan=[dict(task=task['task'], seed=s) for s in range(1, 17)],
                          reuse_results_from=None)
        write_json(new/'invocation.json', invocation)
        original_workers = {}
        for path in old.glob('gpu*_worker*_results.json'):
            for record in read_json(path):
                if record.get('task') == task['task']:
                    original_workers[int(record['seed'])] = record
        worker_records = []
        for seed in range(1, 17):
            name = f"{task['task']}_seed{seed:02d}"
            source_case, target_case = old/name, new/name
            source_case.rename(target_case)
            mappings.append((str(source_case), str(target_case)))
            old_log = old/(name+'.log')
            log = target_case/'process.log'
            if old_log.exists():
                shutil.copy2(old_log, log)
            relocate_case_metadata(target_case)
            after = check_case(target_case, task['task'], source_hashes(new/'manual_source'))
            before = entry['before'][seed-1]
            if after['success'] != before['success'] or after['executed_source_sha256'] != before['executed_source_sha256']:
                raise RuntimeError(f'Relocation changed result/source: {target_case}')
            for camera, info in after['videos'].items():
                previous = before['videos'][camera]
                if (info['inode'], info['bytes']) != (previous['inode'], previous['bytes']):
                    raise RuntimeError(f'Video changed during relocation: {target_case}')
            original_worker = original_workers.get(seed, {})
            retained_worker = {key: value for key, value in original_worker.items()
                if key not in ('startup_attempts', 'videos', 'reused_from', 'report', 'log')}
            retained_worker.update(task=task['task'], seed=seed, report=str(target_case/'report.json'),
                log=str(log) if log.exists() else str(target_case/'kit.log'),
                task_success=after['success'])
            worker_records.append(retained_worker)
        write_json(new/'gpu_retained_worker0_results.json', worker_records)
        seed_lines = [f"# {task['task']} 固定版本执行", '',
                      f"版本：{task['manual_version']}；成功：{task['best_fixed_successes']}/16。", '',
                      '|seed|实际成功|记录|视频|', '|---|---|---|---|']
        for seed, record in enumerate(worker_records, 1):
            case = new/f"{task['task']}_seed{seed:02d}"
            seed_lines.append(f"|{seed:02d}|{record['task_success']}|[report.json]({case/'report.json'})|"
                              f"[video]({case/'videos/video_combined.mp4'})|")
        (new/'SEED_AUDIT.md').write_text('\n'.join(seed_lines)+'\n')
        write_json(new/'retention_provenance.json', dict(
            historical_source_run=str(old), retained_manual_version=task['manual_version'],
            physical_trials_rerun=False, note='Existing completed trials relocated without changing verdicts, code or video content.'))
        runs.append(new)
        print(f"Retained {task['task']}: {task['best_fixed_successes']}/16", flush=True)
    summary = summarize(runs, OUT)
    review = export_review(OUT/'solvability_summary.json')
    if summary['executed_unique_seeds'] != 384 or review['aggregate_fixed_cohorts']['successes'] != 360:
        raise RuntimeError('Retained aggregate differs from the selected table.')
    export_failures(OUT/'solvability_summary.json')
    # Keep the diagnostic observations; update references only when their exact
    # source trial was retained. Other paths are explicitly historical evidence.
    analyses = [p for p in OUT.glob('*.json') if p.name not in {
        'solvability_summary.json', 'best_fixed_programs.json', 'failure_evidence.json',
        'seeds_without_success_witness.json', 'cleanup_manifest.json', 'findings.json',
        'fixed_source_and_video_audit.json', 'verified_program_physics_integrity.json'}]
    for path in analyses:
        data = replace_paths(read_json(path), mappings)
        if isinstance(data, dict):
            data['cleanup_reference_scope'] = ('Exact retained-trial paths are updated. Other former-run '
                'paths document historical observations; those executions were removed at user request.')
        write_json(path, data)
    frame_path = OUT/'initial_revolute_frame_audit.json'
    if frame_path.exists():
        frames = read_json(frame_path)
        for record in frames['records']:
            record['historical_success_witness_before_cleanup'] = record['actual_success_witness_exists']
            record['actual_success_witness_exists'] = f"{record['task']}/seed{record['seed']:02d}" in summary['witnesses']
        frames['reliable_nominal_travel_conflicts'] = [r for r in frames['records']
            if r['geometric_frame_reconstruction_reliable'] and r['nominal_travel_below_required']]
        write_json(frame_path, frames)
        with (OUT/'initial_revolute_frame_audit.csv').open('w', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(frames['records'][0]))
            writer.writeheader()
            writer.writerows(frames['records'])
    programs = []
    for candidate in summary['candidates']:
        for task in candidate['tasks']:
            if task['proves_90_percent']:
                invocation = read_json(Path(candidate['run'])/'invocation.json')
                programs.append(dict(**task, run=candidate['run'], manual_version=candidate['manual_version'],
                    source_dir=str(Path(candidate['run'])/'manual_source'), source_hashes=candidate['source_hashes'],
                    code_budget_s=invocation['code_budget'], grasp_mode=invocation.get('grasp_mode', 'atomic')))
    bundle = OUT/'verified_programs'
    bundle.mkdir(exist_ok=True)
    write_json(bundle/'manifest.json', dict(proven_task_count=len(programs), programs=programs,
        successes_in_selected_fixed_cohorts=sum(p['successes'] for p in programs),
        trials_in_selected_fixed_cohorts=16*len(programs),
        tasks_without_a_90_percent_fixed_program=[t['task'] for t in review['tasks'] if not t['fixed_program_90_percent_proven']],
        interpretation='Sources reference the sole retained cohort per task; no duplicate source bundles.'))
    (bundle/'README.md').write_text('# 固定程序清单\n\n[manifest.json](manifest.json)引用results目录中的原始冻结源码；不另存重复副本。\n')
    export_physics(bundle/'manifest.json')
    export_indexes(sorted(review['tasks'], key=lambda r: r['task']))
    manifest['status'] = 'retained_results_and_indexes_verified_before_deletion'
    write_json(OUT/'cleanup_manifest.json', manifest)
    # Deletion is limited to enumerated manual-campaign outputs, after all384
    # retained trials and all1920 videos pass the checks above.
    deleted_logical_bytes = 0
    for path in obsolete:
        if path.parent != OUTPUT_ROOT or path == OUT or path.is_symlink():
            raise RuntimeError(f'Unexpected cleanup target: {path}')
        if path.is_dir():
            for base, _, files in os.walk(path):
                for name in files:
                    file = Path(base)/name
                    if not file.is_symlink():
                        deleted_logical_bytes += file.stat().st_size
            shutil.rmtree(path)
        else:
            deleted_logical_bytes += path.stat().st_size
            path.unlink()
        manifest['deleted_outputs'].append(str(path))
        write_json(OUT/'cleanup_manifest.json', manifest)
        print(f'Removed obsolete output: {path.name}', flush=True)
    # Old duplicate program packages and stopped campaign-control files.
    for path in list(bundle.iterdir()):
        if path.is_dir():
            shutil.rmtree(path)
    for name in ('monitor_pid.json', 'monitor_progress.py', 'monitor_progress.log', 'STOP_MONITOR',
                 'gpu_selection_1942.json', 'driver_contention_observation.json', 'infrastructure_warnings.json'):
        path = OUT/name
        if path.exists():
            path.unlink()
    findings = dict(coverage={k: summary[k] for k in ('executed_unique_seeds', 'witnessed_success_seeds',
                                                     'tasks_proven_at_90_percent')},
        aggregate_fixed_cohorts=review['aggregate_fixed_cohorts'],
        retained_trial_scope='Only the selected fixed program per task; historical trials removed.',
        asset_suspicions_file='asset_suspicions.json', failure_evidence='failure_evidence.json',
        initial_joint_frame_audit='initial_revolute_frame_audit.json',
        fixed_source_and_video_audit='fixed_source_and_video_audit.json',
        best_fixed_programs='best_fixed_programs.json', cleanup_manifest='cleanup_manifest.json')
    write_json(OUT/'findings.json', findings)
    (OUT/'FINDINGS.md').write_text(
        '# 保留结果与问题记录\n\n'
        '每个任务只保留一个固定程序的16次执行，共24个任务、384次执行，成功360次（93.75%）；20个任务达到至少15/16。'
        '旧版本试跑已清理，统计只覆盖当前保留的版本。\n\n'
        '[各任务固定版本和失败seed](best_fixed_programs.csv) · [失败动作及证据](failure_records.csv) · '
        '[视频索引](VIDEO_INDEX.md)\n\n'
        '任务33的seed 2、9、10、12、13、14、16，按实际初始刚体姿态重建的剩余名义关节行程不足80°。'
        '其中2、9、10、14、16只剩77.51–78.63°，与执行停滞一致；12、13实际成功，仍作为有解证据。'
        '有限刚度限位允许少量越界，名义行程不足不能证明绝对无解。疑似来源是构造器及优化器对含非均匀缩放的矩阵直接提取旋转。'
        '构造器、资产、seed、成功条件及物理设置未修改。\n\n'
        '[48个开门seed的关节重建](initial_revolute_frame_audit.csv) · [完整计算及原始报告](initial_revolute_frame_audit.json) · '
        '[OpenUSD矩阵提取旋转文档](https://openusd.org/24.08/api/class_gf_matrix4d.html)\n\n'
        '[其他资产与几何疑点](asset_suspicions.json)保存已有诊断数值。未保留执行的历史路径明确标为历史来源。\n')
    (OUT/'README.md').write_text(
        '# 单skill manual验证：唯一保留结果集\n\n'
        '24个任务，每个任务一个冻结manual code版本、seed01–16全部保留。共384次执行，360次成功，20/24任务达到90%。'
        '不同任务可以使用不同固定版本。没有统一合并源码完整复跑的声明。\n\n'
        '结果及代码位于 `results/<任务名>/`，其 `manual_source/` 是完整冻结源码；'
        '`<任务名>_seedXX/` 内保存report.json、实际执行源码、日志、视频及工具轨迹。\n\n'
        '- [各任务成功率与代码位置](best_fixed_programs.csv)\n'
        '- [视频目录与成功/失败示例](VIDEO_INDEX.md)\n'
        '- [全部384次执行](execution_records.csv)\n'
        '- [24次失败及证据](failure_records.csv)\n'
        '- [任务/资产问题](FINDINGS.md)\n'
        '- [源码及1920个视频核对](fixed_source_and_video_audit.json)\n'
        '- [清理清单](cleanup_manifest.json)\n')
    manifest.update(status='complete', completed_at=datetime.now().astimezone().isoformat(),
                    removed_logical_bytes=deleted_logical_bytes,
                    removed_logical_gib=round(deleted_logical_bytes/1024**3, 3),
                    retained_combined_videos=1920)
    write_json(OUT/'cleanup_manifest.json', manifest)
    print(json.dumps({key: manifest[key] for key in ('status', 'retained_tasks', 'retained_trials',
        'retained_successes', 'retained_combined_videos', 'removed_logical_gib')}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()

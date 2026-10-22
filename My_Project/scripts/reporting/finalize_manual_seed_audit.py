#!/usr/bin/env python3
"""Finalize primary seed validation and independent navigation diagnostics."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.reporting.summarize_manual_seed_audit import summarize


def finalize(primary: Path, diagnostic: Path, metadata: Path):
    summarize(primary)
    summarize(diagnostic)
    main = json.loads((primary / 'seed_audit_summary.json').read_text())
    followup = json.loads((diagnostic / 'seed_audit_summary.json').read_text())
    if not main['complete'] or not followup['complete']:
        raise ValueError('Both suites must be complete before finalization')
    original_hashes = json.loads((metadata / 'source_hashes_start.json').read_text())
    final_hashes = {path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest() for path in original_hashes}
    changed = [path for path in original_hashes if original_hashes[path] != final_hashes[path]]
    (metadata / 'source_hashes_end.json').write_text(json.dumps(final_hashes, indent=2) + '\n')
    static = json.loads((metadata / 'static_validation.json').read_text())
    ranges = json.loads((metadata / 'joint_range_feasibility.json').read_text())
    comparisons = []
    for fixed in followup['tasks']:
        original = next(t for t in main['tasks'] if t['task'] == fixed['task'])
        comparisons.append({'task': fixed['task'], 'original_successes': original['successes'],
                            'diagnostic_successes': fixed['successes'], 'seeds': fixed['planned']})
    result = {
        'primary_trials': main['planned'], 'primary_successes': main['successes'],
        'primary_rate': main['overall_rate'], 'primary_reaches_90_percent': main['reaches_90_percent'],
        'tasks_reaching_90_percent': sum(bool(t['reaches_90_percent']) for t in main['tasks']),
        'total_tasks': len(main['tasks']), 'infrastructure_failures': main['infrastructure_failures'],
        'static_validated_seeds': static['seeds_statically_validated'], 'static_failed_tasks': static['static_failed'],
        'articulated_seed_ranges_checked': ranges['count'], 'infeasible_joint_ranges': len(ranges['infeasible']),
        'runtime_or_manual_source_changes': changed, 'navigation_comparisons': comparisons,
        'diagnostic_variants_are_not_pooled_with_original': True,
        'primary_report': str(primary / 'SEED_AUDIT.md'), 'diagnostic_report': str(diagnostic / 'SEED_AUDIT.md'),
    }
    (primary / 'final_audit_summary.json').write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n')
    with (primary / 'per_task_success_rates.csv').open('w', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['task', 'successes', 'seeds', 'rate', 'reaches_90_percent', 'failed_seeds'])
        for task in main['tasks']:
            writer.writerow([task['task'], task['successes'], task['planned'], task['rate'],
                             task['reaches_90_percent'], ' '.join(map(str, task['failed_seeds']))])
    lines = [
        '# 单 skill 冻结 seed 验证结果', '',
        f"原 manual oracle：{main['successes']}/{main['planned']} 成功（{100 * main['overall_rate']:.2f}%），"
        + ('达到' if main['reaches_90_percent'] else '未达到') + '90%。',
        f"{result['tasks_reaching_90_percent']}/{len(main['tasks'])} 个任务达到每任务至少 15/16 的门槛。",
        f"启动/基础设施失败：{main['infrastructure_failures']}。", '',
        '使用 GPU 5、0、3，每卡 8 worker。保留 300 秒阶段已正常结束的结果；超时项及后续 seed 使用 900 秒动作预算。',
        '目标由仿真几何生成；物理动作使用正常工具接口，以实际任务成功判据计分。', '',
        f"静态检查覆盖 {static['seeds_statically_validated']} 个 seed，失败任务 {static['static_failed']} 个。",
        f"{ranges['count']} 个关节 seed 的行程覆盖实际任务阈值，不可行范围 {len(ranges['infeasible'])} 个。", '',
        '已定位两处诊断缺陷：', '',
        '- task43：餐厅 transfer 是位于客厅的 staging 点；旧 manual 到达后因房间标签不同提前退出，未尝试目标 docking。',
        '- task47：面积判定将长而薄的分段墙整体填为 AABB，封住真实门洞。门洞墙使用启用的静态 triangle mesh 碰撞，真实网格投影恢复至少 25 cm 半径的连通路径。', '',
        '独立导航诊断只改变上述地图近似和 transfer 到达判断，保持资产、物理碰撞和成功阈值。结果不与原 manual 合并：', '',
        '| 任务 | 原 manual | 独立诊断 |', '|---|---:|---:|',
    ]
    for comparison in comparisons:
        lines.append(f"| {comparison['task']} | {comparison['original_successes']}/{comparison['seeds']} | {comparison['diagnostic_successes']}/{comparison['seeds']} |")
    lines += ['', '其他失败的抓取、搬运、IK、碰撞及预算证据见逐 seed 报告。手写策略失败本身不能证明资产或任务不可解。', '',
              f"[原 manual 全量报告](SEED_AUDIT.md) · [独立导航诊断]({diagnostic.name}/SEED_AUDIT.md)",
              f"[诊断发现]({metadata.name}/diagnostic_findings.json) · [逐任务 CSV](per_task_success_rates.csv)"]
    # These roots are siblings, so relative navigation goes up one level.
    lines[-2] = f"[原 manual 全量报告](SEED_AUDIT.md) · [独立导航诊断](../{diagnostic.name}/SEED_AUDIT.md)"
    lines[-1] = f"[诊断发现](../{metadata.name}/diagnostic_findings.json) · [逐任务 CSV](per_task_success_rates.csv)"
    if changed:
        lines += ['', '运行期间检测到源码变化，需按各次 source snapshot 审核：' + ', '.join(changed)]
    (primary / 'FINAL_AUDIT.md').write_text('\n'.join(lines) + '\n')
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        tasks = sorted(main['tasks'], key=lambda t: (t['rate'], t['task']))
        fig, ax = plt.subplots(figsize=(11, 9))
        ax.barh([t['task'] for t in tasks], [100 * t['rate'] for t in tasks],
                color=['#2b8c5e' if t['reaches_90_percent'] else '#c65b4b' for t in tasks])
        for i, task in enumerate(tasks):
            ax.text(min(100 * task['rate'] + 1, 102), i, f"{task['successes']}/{task['planned']}", va='center', fontsize=8)
        ax.axvline(90, color='#444444', linestyle='--', label='90% threshold')
        ax.set_xlim(0, 110)
        ax.set_xlabel('Actual task success rate (%)')
        ax.set_title(f"Original oracle manual: {main['successes']}/{main['planned']} ({100 * main['overall_rate']:.2f}%)")
        ax.tick_params(axis='y', labelsize=8)
        ax.legend(loc='lower right')
        fig.tight_layout()
        fig.savefig(primary / 'per_task_success_rates.png', dpi=180)
        plt.close(fig)
    except Exception as error:
        (primary / 'plot_error.json').write_text(json.dumps({'error': str(error)}))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--primary', type=Path, required=True)
    parser.add_argument('--diagnostic', type=Path, required=True)
    parser.add_argument('--metadata', type=Path, required=True)
    args = parser.parse_args()
    finalize(args.primary.resolve(), args.diagnostic.resolve(), args.metadata.resolve())

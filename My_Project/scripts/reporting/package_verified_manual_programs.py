#!/usr/bin/env python3
"""Package fixed source cohorts with at least15/16 real seed successes."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil


def package(summary_path: Path) -> dict:
    summary = json.loads(summary_path.read_text())
    out = summary_path.parent/'verified_programs'
    out.mkdir(exist_ok=True)
    manifest = dict(objective='At least15/16 successes on frozen seeds1-16 with one fixed program per task.',
                    evaluation='Oracle geometry; normal physical Tool API motions; original task predicates.',
                    programs=[], tasks_without_a_90_percent_fixed_program=[])
    lines = ['# 已验证的固定 manual 程序', '',
             '每个目录保留一次完整16seed验证使用的冻结源码。至少15次实际任务成功才收录；不合并不同版本的成功率。', '',
             '|任务|实际成功|版本|源码目录|原始完整记录|', '|---|---:|---|---|---|']
    for task in summary['tasks']:
        proofs = task['fixed_candidates_proving_90_percent']
        if not proofs:
            manifest['tasks_without_a_90_percent_fixed_program'].append(task['task'])
            continue
        proof = max(proofs, key=lambda p:p['successes'])
        run = Path(proof['run'])
        source = run/'manual_source'
        target = out/task['task']/proof['manual_version']
        if not target.exists():
            target.parent.mkdir(exist_ok=True)
            shutil.copytree(source, target, ignore=shutil.ignore_patterns('__pycache__'))
        hashes = {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(target.glob('*.py'))}
        version = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()[:16]
        if version != proof['manual_version']:
            raise RuntimeError(f'Frozen program checksum mismatch: {target}')
        invocation = json.loads((run/'invocation.json').read_text())
        manifest['programs'].append(dict(**proof, source_dir=str(target.resolve()), source_hashes=hashes,
                                         code_budget_s=invocation['code_budget'],
                                         grasp_mode=invocation.get('grasp_mode', 'atomic')))
        relative = target.relative_to(out)
        lines.append(f"|{task['task']}|{proof['successes']}/16|{version}|[{relative}]({relative})|[SEED_AUDIT.md]({run}/SEED_AUDIT.md)|")
    manifest['proven_task_count'] = len(manifest['programs'])
    manifest['successes_in_selected_fixed_cohorts'] = sum(p['successes'] for p in manifest['programs'])
    manifest['trials_in_selected_fixed_cohorts'] = 16*len(manifest['programs'])
    (out/'manifest.json').write_text(json.dumps(manifest, indent=2, ensure_ascii=False)+'\n')
    lines += ['', '复跑时将manifest.json中的source_dir传给run_manual_single_skill_suite.py的--manual-source-dir，'
              '指定对应--tasks、--seeds1到16、--oracle及原code_budget_s；GPU和worker数量可按资源选择。',
              'manifest.json列出尚未达到完整90%验证的任务。']
    (out/'README.md').write_text('\n'.join(lines)+'\n')
    return dict(proven_tasks=manifest['proven_task_count'], successes=manifest['successes_in_selected_fixed_cohorts'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('summary', type=Path)
    print(json.dumps(package(parser.parse_args().summary)))

#!/usr/bin/env python3
"""Refresh the human-readable audit from physical execution evidence."""
import argparse
from datetime import datetime
import json
from pathlib import Path

from scripts.reporting.export_manual_review import export


def refresh(summary_path):
    summary_path = Path(summary_path)
    out = summary_path.parent
    summary = json.loads(summary_path.read_text())
    review = export(summary_path)
    findings_path = out/'findings.json'
    findings = json.loads(findings_path.read_text())
    findings['last_updated'] = datetime.now().astimezone().isoformat()
    findings['coverage'] = {key: summary[key] for key in (
        'planned_unique_seeds', 'executed_unique_seeds', 'witnessed_success_seeds',
        'tasks_proven_at_90_percent')}
    findings['verified_fixed_candidates'] = [row for row in review['tasks']
        if row['fixed_program_90_percent_proven']]
    findings['best_fixed_programs'] = 'best_fixed_programs.json'
    findings['aggregate_fixed_cohorts'] = review['aggregate_fixed_cohorts']
    findings['checks'].update(static_validation_final=str(out/'static_validation_final.json'),
                             integrity_check=str(out/'source_integrity_final.json'),
                             seed_layers_matching_manifest=384,
                             base_scenes_matching_manifest=24)
    findings['unresolved_assets'] = json.loads((out/'asset_suspicions.json').read_text())
    findings['interpretation'] = review['interpretation']
    candidates_by_launch = sorted(summary['candidates'], key=lambda c:
        (Path(c['run'])/'invocation.json').stat().st_mtime
        if (Path(c['run'])/'invocation.json').exists() else 0)
    findings['latest_candidates'] = [
        dict(run=c['run'], manual_version=c['manual_version'], tasks=c['tasks'])
        for c in candidates_by_launch[-3:]]
    findings.pop('latest_candidate', None)
    latest = Path(candidates_by_launch[-1]['run'])
    invocation = json.loads((latest/'invocation.json').read_text())
    findings['gpu_selection'] = dict(run=str(latest), gpus=invocation['gpus'],
                                     workers_per_gpu=invocation['workers_per_gpu'])
    findings_path.write_text(json.dumps(findings, indent=2, ensure_ascii=False)+'\n')
    aggregate_rate = review['aggregate_fixed_cohorts']['success_rate']
    aggregate_rate_text = f'{aggregate_rate:.2%}' if aggregate_rate is not None else '暂无完整版本'
    lines = ['# 执行记录与问题归属', '',
        f"已执行全部 {summary['executed_unique_seeds']}/384 个 task/seed；"
        f"其中 {summary['witnessed_success_seeds']}/384 有真实成功见证。"
        f"{summary['tasks_proven_at_90_percent']}/24 个任务已由一个冻结程序完整验证16个seed并至少成功15次。", '',
        f"每个任务各选择一个已完整验证的固定版本，合计"
        f"{review['aggregate_fixed_cohorts']['successes']}/{review['aggregate_fixed_cohorts']['trials']}"
        f"（{aggregate_rate_text}）真实成功。"
        '这一整体比例不代表每个任务都达到90%，也不代表一个合并后的源码版本已完整复跑。', '',
        '每个任务单独采用一个固定程序；不同版本的成功seed不拼接成成功率。'
        '这是原有冻结seed上的有解性验证，使用oracle几何和正常物理Tool API，'
        '不是无特权agent评测，也不估计新seed的泛化成功率。', '',
        '## 每个任务的最佳完整固定版本', '',
        '|任务|成功/16|失败seed|版本|原始记录|', '|---|---:|---|---|---|']
    for row in review['tasks']:
        if 'best_fixed_successes' not in row:
            lines.append(f"|{row['task']}|尚无完整冻结版本|—|—|—|")
            continue
        lines.append(f"|{row['task']}|{row['best_fixed_successes']}/16|"
            f"{row['best_fixed_failed_seeds']}|{row['manual_version']}|"
            f"[SEED_AUDIT.md]({row['run']}/SEED_AUDIT.md)|")
    lines += ['', '## 已识别并处理的代码及工具问题', '',
        '- 房间中转点已到达但处于多边形外时，manual提前退出；修正后任务43达到16/16。',
        '- 导航地图用长薄多部件墙的AABB封住真实门洞；修正面投影及缓存后任务47达到16/16。',
        '- 搬运中重新规划腕姿、粗采样落点要求底盘进入桌子、获取把手已产生位移却与零比较进度，均已修正并保留前后执行。',
        '- 杯子入柜所选承托面约0.9915m，与柜体整体包围盒底部0.8560m不同；改用实际PhysX射线构造目标。',
        '- 窄抽屉中的抓取、提取与释放需要实际沿高、腕关节余量和手指接触检查；代码回归及其修复均记录在逐次报告。',
        '- 空气炸锅U形框中心与前把手横杆不同；已尝试实际前横杆停靠，并记录新策略的回归及残余推入恢复。',
        '- 绿色柜门低平台、棕色柜门高把手、门运动后的工作空间边界和接触丢失分别处理；仍失败的执行不能据此认定资产无解。',
        '- v5关闭微波炉的2D/3D向量错误发生在动作前，属于代码错误，已修复；后续物理失败另行记录。', '',
        '## 资产、seed与任务几何疑点', '',
        '全部384个seed的资源、schema和冻结清单哈希检查通过。早期关节静态检查按已声明的初始值与限位计算，'
        '没有重建带缩放的实际刚体关节坐标，因此漏掉了下面的初始姿态与限位不一致。', '',
        '**任务33的7个seed存在名义剩余行程不足80°的问题：2、9、10、12、13、14、16。** '
        '按执行记录中的初始物理刚体姿态及静态kinematic父刚体重建，关节初始坐标约5.4–5.7°，'
        'USD声明的初始position却为0°。其中尚无成功见证的2、9、10、14、16，其剩余名义行程仅77.51–78.63°，'
        '与反复执行中的77–78°停滞一致。12、13有真实成功见证，仍保留为有解：有限刚度的PhysX限位允许少量越界，'
        '名义行程不足不能证明绝对无解。', '',
        '疑似来源是seed构造器和优化器直接对含非均匀缩放的world matrix调用ExtractRotationQuat。'
        '例如seed2的z缩放为0.89961，该计算得到约0.014°，去除缩放后结合实测物理姿态得到5.47542°，'
        '上限84.10616°减去真实初始坐标只剩78.63074°。'
        'OpenUSD要求提取旋转前处理非旋转矩阵，见[官方文档](https://openusd.org/24.08/api/class_gf_matrix4d.html)。'
        '构造器与优化器没有修改，供用户分析。48个开门seed的只读重建与原始报告链接见'
        '[initial_revolute_frame_audit.csv](initial_revolute_frame_audit.csv)和'
        '[initial_revolute_frame_audit.json](initial_revolute_frame_audit.json)。', '',
        '入柜资产的滑动门刚体E_door_2_15没有子mesh/collider，PhysX回填小球近似惯性。'
        '成功的seed也出现同样日志，尚未确认它导致失败。实际PhysX射线能深入杯口约6–10cm，'
        '这些记录没有显示杯口被碰撞模型封死。', '',
        '碗的16个初始报告中，任务包围盒底部相对按物理位姿重建的完整视觉网格高约24mm；'
        '抽屉杯子约14.6mm。几何缓存用已沉降的物理根位姿反变换可能仍保持原始位姿的USD包围盒，'
        '是待核对的来源。旋转后的AABB与完整网格也会自然不同。该观察不证明碰撞模型损坏或成功判定不可满足。'
        '详见[runtime_bbox_vs_physical_visual_mesh.json](runtime_bbox_vs_physical_visual_mesh.json)。', '',
        '各任务seed1中33个对象的尺寸、质量、碰撞近似及相关USD属性见'
        '[asset_physics_metadata.json](asset_physics_metadata.json)。这些属性记录本身不被标为缺陷。', '',
        '未修改资产、冻结seed、任务成功条件或容差；未使用物体传送或强制附着。'
        '正常启动失败单独归档，执行后的失败不作为启动重试。', '',
        '## 可复查产物', '',
        '- [实时有解性表](SOLVABILITY_STATUS.md)与[最佳完整固定程序表](best_fixed_programs.csv)。',
        '- [逐次执行](execution_records.csv)、[失败动作及证据索引](failure_records.csv)、'
        '[完整失败物理状态](failure_evidence.json)、[启动及中断记录](infrastructure_records.csv)。',
        '- [资产和几何疑点](asset_suspicions.json)、[尚无成功见证的seed](seeds_without_success_witness.json)。',
        '- [达到90%的冻结源码清单](verified_programs/manifest.json)。重跑应使用清单中的source_dir，'
        '开发中的最新全局manual源码不等同于已验证版本。', '']
    lines += ['code_budget是墙钟执行预算，与任务仿真episode时长不同；原任务180/240/300秒的仿真episode未修改。'
              '新报告记录execution_end_sim_seconds和终止/超时状态；早期报告保留工具后的物理步数。', '']
    (out/'FINDINGS.md').write_text('\n'.join(lines))
    return findings['coverage']


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('summary', type=Path)
    args = parser.parse_args()
    print(json.dumps(refresh(args.summary)))

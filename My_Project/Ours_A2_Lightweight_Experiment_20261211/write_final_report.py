"""Build final review documents only after the pre-registered batch has finished."""
from pathlib import Path
from collections import Counter
from fractions import Fraction
import csv,json
ROOT=Path(__file__).resolve().parent
def read(name):return json.loads((ROOT/name).read_text())
def dump(name,value):(ROOT/name).write_text(json.dumps(value,indent=2,ensure_ascii=False)+'\n')
def number(value):return 'unknown' if value is None else f'{value:,}'

s=read('summary.json');a2=[r for r in s['rows'] if r['role']=='A2']
assert len(a2)==5 and all(r['delivery']=='accepted' and r['usage_complete'] for r in a2)
assert read('confirmation_status.json')['state']=='complete'
assert read('chain_status.json')['state']=='complete'
chains=read('chain_index.json');assert len(chains)==2 and all(c['status']=='complete' for c in chains)
quality=read('quality_review.json');coverage=read('independent_checks/formal_coverage.json')
by={(r['arm'],r['repeat']):r for r in a2}
baseline=sum(by['E0',rep]['total_tokens'] for rep in ('repeat_1','repeat_2'))
candidate=sum(by['E2',rep]['total_tokens'] for rep in ('repeat_1','repeat_2'))
delta=(candidate/baseline-1)*100
lines=['# A2 轻量化实验结果（2026-12-11）','',
    '结论：保留所有臂共同的 S 内容校验、配置/运行绑定、完整计量和 accepted/attempted 统计修复；P2/W2 暂不采用为生产默认。生产恢复原 F 作者流程。候选实现、冻结提交和测试证据全部保留。','',
    f'五次独立 A2 均正式接收。E0 两次总量 {baseline:,} token，E2 两次 {candidate:,} token，候选相对变化 {delta:+.2f}%。这是两个独立会话编号的描述性结果，不是显著性结论，也不能代表同等科学质量。','',
    '| 臂 | 执行编号 | 全部 token | 响应 | 压缩 | prepare/self_test | 零case准备 | 首自测通过 | 阶段秒 | Host续接 |',
    '|---|---|---:|---:|---:|---:|---:|---|---:|---:|']
for r in sorted(a2,key=lambda r:(r['repeat'],r['arm'])):
    lines.append(f"| {r['arm']} | {r['repeat']} | {r['total_tokens']:,} | {r['responses']} | {r['compactions']} | {r['prepare_calls']}/{r['self_test_calls']} | {r['zero_case_preparations']} | {r['first_self_test_passed']} | {r['wall_seconds']:.1f} | {r['repair_index']} |")
lines+=['','逐次对照：','']
for rep in ('repeat_1','repeat_2'):
    b,c=by['E0',rep],by['E2',rep]
    lines.append(f"- {rep}：E2 相对 E0 {(c['total_tokens']/b['total_tokens']-1)*100:+.2f}%。")
lines+=['','| A2 | 首写前token | 首次有效准备前token | 首自测前响应/token | 首自测成功后token |',
    '|---|---:|---:|---:|---:|']
for row in sorted(a2,key=lambda r:(r['repeat'],r['arm'])):
    phases=read(row['details'])['supplemental_phases']
    def phase_total(name,side):
        value=phases.get(name,{}).get(side,{})
        return value['input_tokens']+value['output_tokens'] if value.get('input_tokens') is not None and value.get('output_tokens') is not None else None
    before=phases.get('first_self_test',{}).get('before',{})
    lines.append(f"| {row['arm']} {row['repeat']} | {number(phase_total('first_scientific_write','before'))} | {number(phase_total('first_prepare_success','before'))} | {before.get('responses','unknown')}/{number(phase_total('first_self_test','before'))} | {number(phase_total('first_self_test_success','after'))} |")
lines+=['','全部 provider input+output、cache hit/miss（cache 为 input 子项）、压缩与业务分段、工具类型和返回字节、首写文件/首prepare/首self_test前后量、失败及续接成本见 runs.csv、summary.json 和 analysis/。reasoning 若包含于 output 不重复加；无可靠费率，不虚构货币费用。首次写入是公开动作，不解释为思考完成时间。','',
    '原生响应按身份去重；所有运行保留缺失计量标记。报表阶段额外修正了多个初始/repair文件按非时间顺序读取时的首次里程碑，修正只影响分析器，不改冻结实验代码或模型输入。原失败/修复日志见 validation/。','',
    '| 独立 A2 检查 | 符合预期/总数 | 状态 |',
    '|---|---:|---|']
for key,q in quality.items():lines.append(f"| {key} | {q['passed']}/{q['probes']} | {q['status']} |")
lines+=['','各合同使用不同的独立 fixture，上表比例不能当跨臂质量排名。具体数学输入、错误输出、score 与同义 effect 均在 independent_checks/；所用期望来自公开关系，未改冻结 critic、参数、阈值或分母。','',
    'E0 首轮的指令距离、实际位移/比例、旋转错误及无第二TCP却伪造位移仍过线，属于新共同基线本身的科学缺陷。E0 复测也有必要项漏评：错误指令距离得0.88、错误实际位移或比例得0.94，均高于其0.85阈值；错误旋转/铰链半径甚至得1。部分score与同义effect不一致，不能笼统称所有科学测试通过。E1 首轮漏评指令/实际位移/比例，且无命令分支与 target 文字不一致。E2 首轮能拦截错误数值，但可测指令距离被改成有名字的空值仍满分，并取消第二TCP输入，缩减了可表达能力。E2 复测恢复双TCP并通过本轮12项独立几何检查；不能用这次较好结果抹去首轮缺陷。','',
    'E2 首轮第二次prepare为0 case，1217次全部排除；第三次恢复48例。E2复测首self_test失败，修改critic.py而未改样例期望后通过。E0首轮两次self_test之间样例确实变化，不能称为无变化重测；E0复测第二次是同字节缓存自测，相关模型/工具调用成本仍计入。实际错误类别、各次checked_sources与准备版本见 analysis/；成功及被替代准备均见 preparations/*/history.json。','',
    '| 正式覆盖 | case | 分类 | 有序输入位姿对 | 同采集角色 |',
    '|---|---:|---|---|---|']
for c in coverage:
    key='_'.join((c['arm'],c['sample'],c['repeat']))
    lines.append(f"| {key} | {c['total']} | {json.dumps(c['classification'])} | {json.dumps(c['strictly_ordered_input_pose_pairs'])} | {json.dumps(c['available_roles_sharing_capture'])} |")
lines+=['','null 表示该合同没有相应字段，0表示合同有字段但本批没有严格有序输入对。字段非空、selector存在和合成例均不建立真实功能覆盖；同采集值不能冒充双时刻。完整 accepted/attempted 统计及原始输入已归档。','',
    '跨臂或跨repeat的完整I/O不同，固定输出/固定候选直接复用标为 incompatible；没有强行适配科学语义、没有将不兼容记作零分。独立旧合同A3未冒充本次新A2的候选测试。','',
    '| 新A2→A3链 | A3阶段数 | A3全部token | 正式候选 | 内轮 | 原停止原因 | 正式逐case行 |',
    '|---|---:|---:|---:|---:|---|---:|']
for c in chains:
    arm=c['run'].split('/')[0];stages=[r for r in s['rows'] if r['arm']==arm and r['role']=='A3']
    exit=c['search_exit'];total=sum(r['total_tokens'] for r in stages) if all(r['total_tokens'] is not None for r in stages) else None
    lines.append(f"| {arm} repeat_1 | {len(stages)} | {number(total)} | {len(c['new_candidates'])} | {exit['inner_used']} | {exit['stop_reason']} | {c['formal_case_results']} |")
lines+=['','| 链 | 内轮 | 新候选 | Q（展示小数） | eligible | 正式READY | quality/unscorable |',
    '|---|---|---|---:|---|---|---:|']
formal=[]
for c in chains:
    arm=c['run'].split('/')[0];folder=ROOT/'chains'/('_'.join(c['run'].split('/')[:3]))/'formal/evaluations'/c['search_exit']['epoch_id']
    for path in sorted(folder.glob('inner_*/feedback.json')):
        inner=int(path.parent.name.removeprefix('inner_'))
        for row in json.loads(path.read_text())['candidate_summaries']:
            if row['inner']!=inner:continue
            value=float(Fraction(row['score_exact'])) if row['score_exact'] is not None else None
            q='unknown' if value is None else f'{value:.6f}'
            lines.append(f"| {arm} | {inner} | {row['selection_name']} | {q} | {row['eligible']} | {row['ready']} | {row['quality_count']}/{row['unscorable_count']} |")
            formal.append(dict(arm=arm,inner=inner,version=row['version'],selection_name=row['selection_name'],score_exact=row['score_exact'],score_q=row['score_q'],ready=row['ready'],eligible=row['eligible'],ready_threshold=row['ready_threshold'],quality_count=row['quality_count'],unscorable_count=row['unscorable_count'],source=str(path.relative_to(ROOT))))
with (ROOT/'formal_scores.csv').open('w') as stream:
    writer=csv.DictWriter(stream,fieldnames=list(formal[0]) if formal else ['arm','inner','version','score_exact'],lineterminator='\n');writer.writeheader();writer.writerows(formal)
lines+=['','| 链 | 候选 | 独立正例/边界符合预期 |', '|---|---|---:|']
candidate_review={}
for arm in ('E0','E2'):
    result=read('independent_checks/'+arm+'_chain_repeat1_candidates.json')
    groups={}
    for row in result['rows']:groups.setdefault((row['inner'],row['order']),[]).append(row)
    candidate_review[arm]=[]
    for (inner,order),rows in sorted(groups.items()):
        passed=sum(r['passed'] for r in rows)
        lines.append(f'| {arm} | inner{inner} tool{order+1} | {passed}/{len(rows)} |')
        candidate_review[arm].append(dict(inner=inner,order=order,checks=len(rows),passed=passed,failed=[r['name'] for r in rows if not r['passed']]))
dump('candidate_quality_review.json',candidate_review)
lines+=['','E0 的tool1在正式执行与独立检查均发生真实执行错误（ValueError: too many values to unpack），资格不满足，Q保持unknown，不能记成零分；tool2/3可评分，但6个unscorable使原规则停在INSUFFICIENT_EVIDENCE。E2三个候选均满足本臂正式READY，冠军Q=1；本臂输入没有第二TCP，正式旋转输入也都为同capture，因此不表示实际位移、比例或真实旋转能力已在正式case验证。','',
    '两条链直接恢复本臂已接受A2，走原 prepare_evaluation→load_state→ProblemSearch；未重新生成A2，未强制三内轮、未降低READY/证据规则。本批五次A2和两次A3的Host技术续接均为0，没有新增A2修复成本。E2为探索性确认候选，初筛没有可宣布的生产胜者；仍用这对链检验完整续接及正式评分的含义。每内轮receipt、全部候选/源码、原始分数及逐case结果见 chains/、formal_scores.csv 和 chain_index.json。不同critic的原始总分不跨臂比较。','',
    '联调候选的独立功能检查与正式READY分开，见 independent_checks/*_chain_repeat1_candidates.json；正例/边界由同一公开数学 fixture 提供，实际输出由隔离生产tool入口执行。合成边界通过不代表机器人任务成功，声明的噪声/分辨率控制也不验证传感器标定。','',
    'CPU：初始基线64项、冻结E0 67项、E1 70项、E2 77项；扩展候选80项、最终默认70项均通过。三臂共45次实际Stages.run零模型装配，三臂内容SHA/配置绑定check通过；检查器由正确双结果与故意漏掉必要测量夹具自验证。验证日志及开发夹具修正见 validation/；80项附加测试补丁单独保留。','',
    '未扩展其他任务：首批未满足第11.2节跨任务扩展条件。材料V、压缩C和容量L也未运行，但不能用上述条件解释其缺测；第13节要求另用固定代码、提示和材料做对照，并未要求P2/W2先取得收益。执行时误把跨任务门槛套用到第13节，提前结束了工作。因此本目录只完成A2重构首批与联调，尚未完成上下文实验；不能依据本批判断降低上下文容量是否有效。后续应固定当前F+S，先做R128/C64；探索L64前补齐同版本C48，C32/L48则按实际价值决定。没有运行完整三任务五外轮或真实机器人任务。不引用历史token作为新基线，不声称机器人成功率提升。','',
    '源resolved SHA、实际输入内容清单、冻结提交、CLI/model/context/compaction/预算与先后顺序见 manifest.json 和 manifests/。131072容量、104857压缩、3000秒阶段、最多3内轮、并发1及评分协议保持不变。所有冻结worktree保持原样；本目录每文件≤100 MB。']
(ROOT/'comparison.md').write_text('\n'.join(lines)+'\n')
dump('production_decision.json',dict(adopted=['S content SHA/configuration/runtime binding','complete all-job response accounting','accepted vs attempted binding statistics','chronological phase analysis'],not_adopted=['P2','W2'],default='original F + S',reason='No repeated same-quality net token reduction; first-screen necessary-function defects/scope loss remain known.',paired_a2_tokens=dict(E0=baseline,E2=candidate,relative_change_percent=delta),conditional_expansion='Other-task pair under section 11.2 not run; entry criteria not met.',context_experiments=dict(status='not_run_incomplete',reason='Execution incorrectly applied the section 11.2 cross-task gate to section 13; P2/W2 benefits are not a prerequisite for context experiments.',next_comparisons=['R128 vs C64 on fixed F+S code/prompts/materials','C48 before L64 exploration','C32 vs L48 only if warranted']),scientific_scope='offline stage and public synthetic math only; no physical task-success claim'))
readme=f'''# A2 轻量化实验（2026-12-11）

已完成：S/P2/W2 实现与冻结，五次独立A2、两条新A2→A3生产联调、独立科学检查和最终默认CPU回归。五次A2均正式接收；接收不等于必要功能充分。

范围更正：本目录完成的是A2重构首批与联调，第13节上下文压缩/容量实验尚未完成。此前误把跨任务扩展门槛用作不运行上下文实验的理由；P2/W2未取得收益不阻止在固定F+S上做上下文对照。

采用结论：保留S共同正确性修复，P2/W2不进入生产默认，恢复原F作者流程。E0两次总计{baseline:,} token，E2两次{candidate:,} token，变化{delta:+.2f}%；仍有首轮必要功能缺陷/输入能力缩减，未满足同质量、持续净下降的采用条件。E2复测的12项独立几何检查通过；全部结果与限制见comparison.md。

最终默认70项CPU回归通过。两条联调各生成3候选、评估48例，共288条正式逐case结果；E0因证据不足停止（其中1候选执行错误），E2首内轮正式READY。候选独立合成边界检查为E0 8/12、E2 12/12；不代表真实机器人任务成功。

记录实际位置：

```text
/home/lyt/benchmark_new/My_Project/Ours_A2_Lightweight_Experiment_20261211/
```

先看INDEX.md和comparison.md；逐次数据在runs.csv、summary.json；源码在accepted/和chains/；独立反例在independent_checks/；CPU与启动日志在validation/。manifest.json保存实际源、模型、CLI、工作区及调度，manifests/保存不可变版本。source_inputs.json.gz保存708928项内容SHA，单个归档文件不超过100 MB。

冻结E0：4218ecbf243fde7f14acc463408bf7b083bdc44c；E1：b5141175112c7ef1848ea6acdc63770a9b4f07b8；E2：62870842d262e2f8a6c9a199f0a450f0b5b4f27d。code_changes/保留三臂补丁、扩展测试和最终默认差异，未推送远端。

完整执行目录另在/data-training/lyt/outputs/ours_a2_lightweight_20261211。本归档保存公开动作及数值计量，不复制模型私有思维正文。跨任务、材料、压缩、容量和完整机器人实验均未运行；上下文实验缺测原因和下一步对照见comparison.md。
'''
(ROOT/'README.md').write_text(readme)
print(json.dumps(dict(a2_runs=len(a2),chains=len(chains),E0_tokens=baseline,E2_tokens=candidate,relative_change_percent=delta)))

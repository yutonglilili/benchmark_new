"""Render the verified analysis tables as a printable Chinese HTML report and plots."""
from collections import Counter, defaultdict
from html import escape
from pathlib import Path
import base64
import csv
import json
import os

HERE = Path(__file__).resolve().parent
os.environ['MPLCONFIGDIR'] = str(HERE / '.plot_cache')
os.environ['XDG_CACHE_HOME'] = str(HERE / '.plot_cache')
os.environ['TMPDIR'] = str(HERE / '.scratch')
Path(os.environ['TMPDIR']).mkdir(exist_ok=True)
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

data = json.loads((HERE / 'summary.json').read_bytes())
distributions = json.loads((HERE / 'execution_distributions.json').read_bytes())
problems, candidates = data['problems'], data['candidates']
stages, results = data['stages'], data['program_results']
tokens = data['token_totals']


def rows(name):
    with (HERE / (name + '.csv')).open(encoding='utf-8-sig') as stream:
        return list(csv.DictReader(stream))


def fmt(value):
    if value is None:
        return '—'
    if isinstance(value, bool):
        return '是' if value else '否'
    if isinstance(value, int):
        return f'{value:,}'
    if isinstance(value, float):
        return f'{value:,.3f}'
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def table(headers, body):
    return '<div class="table"><table><thead><tr>'+''.join('<th>'+escape(str(x))+'</th>' for x in headers)+\
        '</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+escape(fmt(x))+'</td>' for x in row)+'</tr>' for row in body)+\
        '</tbody></table></div>'


def paragraph(text, kind=''):
    return '<p class="'+kind+'">'+escape(text)+'</p>'


def link(name, label=None):
    return '<a href="'+escape(name, quote=True)+'">'+escape(label or name)+'</a>'


def stage_label(row):
    suffix = (' ' + row['stage'].split('/problems/')[1].split('/')[0]) if row['role'] == 'A3' else ''
    return f"R{row['outer']} {row['role']}{suffix}"


plt.rcParams.update({'font.size': 10, 'axes.spines.top': False, 'axes.spines.right': False,
                     'savefig.facecolor': 'white', 'figure.facecolor': 'white'})
fig, axes = plt.subplots(1, 2, figsize=(13, 5.5), constrained_layout=True)
labels = [stage_label(row) for row in stages]
y = list(range(len(stages)))
axes[0].barh(y, [row['budget_used_seconds']/60 for row in stages], color='#376b9b')
axes[0].set(yticks=y, yticklabels=labels, xlabel='Stage budget used (minutes)', title='Agent stage time (parallel A3 shown separately)')
axes[0].invert_yaxis()
left = [0.0]*len(stages)
for field, label, colour in [('cache_hit_input_tokens','Cached input','#3f7c9c'),
                            ('cache_miss_input_tokens','Uncached input','#f1b55d'),
                            ('output_tokens','Output (includes reasoning)','#b65e65')]:
    values = [row[field]/1e6 for row in stages]
    axes[1].barh(y, values, left=left, label=label, color=colour)
    left = [a+b for a,b in zip(left, values)]
axes[1].set(yticks=y, yticklabels=labels, xlabel='Native metered tokens (million)', title='Per-stage token composition')
axes[1].invert_yaxis()
axes[1].legend(fontsize=8, loc='lower right')
for ax in axes:
    ax.grid(axis='x', alpha=.18)
fig.savefig(HERE / 'agent_time_and_tokens.png', dpi=170)
fig.savefig(HERE / 'agent_time_and_tokens.svg')
plt.close(fig)

trial_rows = rows('trials')
cohorts = ['W0','outer_01','outer_02','validation','heldout']
fig, ax = plt.subplots(figsize=(10, 4.7), constrained_layout=True)
values = [[float(row['execution_seconds']) for row in trial_rows if row['cohort'] == cohort] for cohort in cohorts]
ax.boxplot(values, tick_labels=[f'{cohort}\nn={len(v)}' for cohort,v in zip(cohorts,values)],
           showmeans=True, meanprops={'marker':'D','markerfacecolor':'#b65e65','markeredgecolor':'#b65e65'})
ax.set(ylabel='record.execution_seconds', title='Physical execution duration distribution (fresh trials only)')
ax.grid(axis='y', alpha=.2)
fig.savefig(HERE / 'execution_durations.png', dpi=170)
fig.savefig(HERE / 'execution_durations.svg')
plt.close(fig)


def image(name, caption):
    encoded = base64.b64encode((HERE / name).read_bytes()).decode()
    return '<figure><img alt="'+escape(caption, quote=True)+'" src="data:image/png;base64,'+encoded+'"><figcaption>'+escape(caption)+'</figcaption></figure>'


content = []
sections = []


def section(number, title):
    anchor = 's'+str(number)
    sections.append((anchor, title))
    content.append('<section id="'+anchor+'"><h2>'+escape(title)+'</h2>')


def end():
    content.append('</section>')


section(1, '1. 结论、范围与复现身份')
content.append(paragraph('本次完成了指定的真实全流程架构验收：GPU 3、6，各三 worker；一个内轮、两个外轮；九个 Agent 阶段全部正式接收，完成冻结、validation、held-out 和原 owner/MPS 清理。任务效果仍差，不能据此声称方法优越。', 'lead'))
content.append(table(['指标','实际值'], [
    ['控制器', 'complete / returncode=0'], ['开始（北京时间）',data['controller']['started_local']],
    ['结束（北京时间）',data['controller']['finished_local']],['总墙钟（秒）',data['controller']['wall_seconds']],
    ['资源','GPU 3/6；slots=[3,3,3,6,6,6]；每卡三 worker；MPS 开启'],
    ['模型','deepseek-flash / Codex CLI 0.170.0 / low / context=131072'],
    ['方法','ours-tool-pool-v5-explicit-requirements；max_inner_rounds=1；max_outer_rounds=2'],
    ['预算','Agent 每阶段 3000 秒；single-skill policy 300 秒'],
    ['完整程序','八个唯一冻结程序：初始一个、外轮一四个、外轮二三个'],
    ['物理执行','144：开发 96、validation 24、held-out 24'],
    ['离线正式搜索','三问题 × 三新候选 × 48 冻结 case = 432 条正式评分'],
    ['模型计量','744 条原生响应；39,825,585 token'],
    ['真实生成工具调用','794 次，全部 returned'],
    ['启动 HEAD',data['head']],['config_sha256',data['config_sha256']],
    ['source_manifest_sha256',data['source_manifest_sha256']],['运行目录',data['run']]]))
content.append(paragraph('报告只读复算最终成功运行。旧 EACCES 启动失败和第二轮 metadata 拒收尝试仍保留，未混入上述成绩、耗时及 token。报告生成没有新增模型或 GPU 评测试次，也没有修改评分、冻结产物或历史收据。'))
content.append(paragraph('initial='+data['freeze']['initial']+'；final='+data['freeze']['final']+'；pool='+data['freeze']['pool']))
end()

section(2, '2. 开发、validation 与 held-out 结果')
content.append(table(['批次','程序','成功/试次','成功率','成功 seed','原始平均 progress','执行均值/中位数/ P95（秒）'], [
    [row['cohort'],row['program'],f"{row['successes']}/{row['trials']}",f"{row['success_rate']:.2%}",row['success_seeds'],
     row['mean_raw_progress'],f"{row['execution_mean_seconds']:.3f} / {row['execution_median_seconds']:.3f} / {row['execution_p95_seconds']:.3f}"]
    for row in results]))
content.append(paragraph('W0 的成功 seed 为 5、6；最终冠军在开发集保留这两个成功，并新增 seed 4。开发配对为 F→F 9、F→S 1、S→S 2、S→F 0；这是同开发集选优后的观察，不是独立集收益。第二轮三个新程序均 0/12，原成功优先机制保留第一轮 surface_arc（3/12）。'))
content.append(paragraph('validation 使用 seed 13–24：初始与最终程序均 0/12，原始平均 progress 均 0；按原完全同分优先 final 规则选中 surface_arc。held-out 仅评该程序，seed 25–48 得 3/24（12.5%），成功 seed 为 30、45、47。官方 mean_progress_score=0.12 是展示舍入，逐 trial 原始均值为 0.125。没有本次 initial 的 held-out 对照，不能证明相对初始程序的独立集提升。'))
held = next(row for row in results if row['cohort'] == 'heldout')
content.append(paragraph(f"held-out 成功率的描述性 Wilson 95% 区间：{held['wilson95_low']:.2%}–{held['wilson95_high']:.2%}；样本量只有 24，不作显著性或因果结论。"))
development = [row for row in trial_rows if row['phase'] == 'development']
matrix = []
for key, program in data['programs'].items():
    by_seed = {int(row['seed']):row['outcome'] for row in development if row['program_hash'] == key}
    matrix.append([program['name'],*[by_seed.get(seed,'—') for seed in range(1,13)]])
content.append(table(['开发程序',*range(1,13)],matrix))
content.append(paragraph('S/F 分别为完整任务成功/失败；execution_success=True 表示执行器正常完成，并不等于任务成功。逐 seed 原始结果、进度、身份、路径见 trials.csv；程序 hash 对照见 summary.json。'))
end()

section(3, '3. Agent、物理执行与阶段间时间')
time = data['time_accounting']
content.append(table(['时间范围','秒','分钟','控制器总墙钟占比'],[
    ['Agent 阶段区间并集',time['union_agent_intervals_seconds'],time['union_agent_intervals_seconds']/60,time['union_agent_intervals_seconds']/data['controller']['wall_seconds']],
    ['五个物理批次区间并集',time['union_physical_cohort_spans_seconds'],time['union_physical_cohort_spans_seconds']/60,time['union_physical_cohort_spans_seconds']/data['controller']['wall_seconds']],
    ['上述区间外时间',time['uncovered_controller_seconds'],time['uncovered_controller_seconds']/60,time['uncovered_controller_seconds']/data['controller']['wall_seconds']]]))
content.append(paragraph('占比列为 0–1 比例。Agent 原预算耗时合计 4166.240 秒，但第一轮两 A3 并行，时间区间并集仅 3992.552 秒。五个物理批次并集为 6278.553 秒，两类区间交集为 0；剩余 532.400 秒只表示未覆盖区间，包含宿主评分、装配和清理等可能开销，未作细分归因。不能把并行阶段和 trial 累计耗时直接相加当墙钟。'))
content.append(table(['外轮','阶段','Budget 秒','Provider 秒','使用预算比例','开始','停止'],[
    [row['outer'],row['stage'],row['budget_used_seconds'],row['provider_duration_seconds'],f"{row['budget_used_fraction']:.1%}",row['started_local'],row['stopped_local']]
    for row in stages]))
content.append(table(['物理批次','新 trial','墙钟秒','执行均值','执行中位数','执行 P95','GPU 分配','平均执行并发代理'],[
    [row['cohort'],row['fresh_trials'],row['wall_seconds'],row['execution_mean_seconds'],row['execution_median_seconds'],row['execution_p95_seconds'],row['gpu_trials'],row['mean_active_execution_concurrency']]
    for row in data['phases']]))
content.append(paragraph('物理批次墙钟取首次 native started_at 到最后 finished_at，包含区间内启动/reset/采证；record.execution_seconds 是单次执行范围，另外导出 native_wall_seconds、resident_request_seconds。平均并发和六槽覆盖仅为按记录耗时计算的代理量，未采集完整 GPU 利用率曲线，不称 GPU 利用率。'))
content.append(image('execution_durations.png','144 条 fresh 物理执行的耗时分布；均值用菱形表示。'))
end()

section(4, '4. 原生 token、缓存与 ASPIRE 对照')
content.append(paragraph('计量严格引用仓库唯一规范 §1.4：按原生 token_usage_record.response_id 去重，输入含缓存命中，输出含 reasoning；封装和累计 usage 仅交叉核对，不重复相加。统计不含共享 Fix 生成、旧失败运行、本助手会话和本地视觉服务推理；费用因缺少账户适用费率未估算。'))
content.append(table(['总计指标','数值（responses 为响应数，其余为 token）'],[[key,value] for key,value in tokens.items()]))
content.append(paragraph(f"输入缓存命中率为 {data['input_cache_hit_fraction']:.2%}；reasoning 占输出 {data['output_reasoning_fraction']:.2%}。总 token 不是独立新文本长度，也不是费用金额。"))
content.append(table(['阶段','响应','输入','命中输入','未命中输入','输出','reasoning（已含在输出）','总 token'],[
    [row['stage'],row['responses'],row['input_tokens'],row['cache_hit_input_tokens'],row['cache_miss_input_tokens'],row['output_tokens'],row['reasoning_output_tokens'],row['total_tokens']]
    for row in stages]))
content.append(table(['角色','阶段数','预算累计秒','总 token','token 占比'],[
    [row['role'],row['stages'],row['summed_stage_seconds'],row['total_tokens'],f"{row['total_token_fraction']:.2%}"] for row in data['roles']]))
content.append(image('agent_time_and_tokens.png','九个模型阶段的原预算耗时与逐响应 token 构成；第一轮两 A3 并行。'))
comparison = data['aspire_token_comparison']
content.append(table(['外轮','本次 Ours 总 token','历史 ASPIRE 总 token','Ours/ASPIRE'],[
    [row['outer'],row['ours']['total_tokens'] if row['ours'] else None,row['aspire']['total_tokens'],row['ours_over_aspire']]
    for row in comparison['outer_rounds']]))
content.append(paragraph('前两轮合计 Ours=39,825,585，ASPIRE=6,970,693，为 5.713 倍。Ours 每外轮包含 A12/A3/A4/A5；ASPIRE 每代调用另外有独立收尾：final_diagnosis 2,232,847、findings 2,852,085、知识维护 5,412,891，合计 10,497,823。ASPIRE 五轮及收尾总计 29,462,859；Ours 本次两轮共 39,825,585，两个总流程的轮数不同，不能据此作同预算结论。'))
content.append(paragraph('ASPIRE 使用本次导入 Fix 的同一 task_12 历史实验。两者配置模型别名均为 deepseek-flash，Codex 分别为 0.163.0 与 0.170.0，运行源码、提示和每轮工作不同，模型别名也不是固定快照证明。这是历史观测对照；缓存费率不同，token 倍数不能直接视为费用倍数。'))
end()

section(5, '5. A12 问题、完整 context 来源与 prepare')
content.append(table(['外轮/问题','Q','context 总数/对应 operation','来源执行','case / seed覆盖','prepare 秒','隔离调用数/累计秒','退出'],[
    [f"{row['outer']}/{row['problem']}",row['Q'],f"{row['full_index_contexts']} / {row['operation_filtered_contexts']}",row['source_executions'],
     f"{row['case_count']} / {row['seed_coverage']:.0%}",row['prepare_seconds'],f"{row['isolated_calls']} / {row['isolated_wall_seconds']:.3f}",row['stop_reason']]
    for row in problems]))
content.append(paragraph('三个问题均覆盖 seed 1–12、每 seed 四 case、无排除。第一轮 p01 为点云主平面估计，p02 为关节遥测夹爪状态估计；第二轮 p01 为带 OBB 先验的小部件可见面估计。完整定义、目标和 critic/reference 声明保存在 problem_definitions.json，不以本报告改写固定语义。'))
proof = data['full_context_case_proof']
content.append(paragraph(f"第二轮 index 覆盖 {proof['source_execution_count']} 次原执行、{proof['context_count']} 条 context，目标 get_object_pose 为 {proof['target_context_count']} 条；48 个 case 来自 {proof['case_source_executions']} 次执行。其中 {proof['cases_from_executions_outside_global_view']} 个 case 的执行不在全局包展示的 {proof['global_trace_count']} 条 trace 中，证明采样没有被展示子集截断。"))
content.append(paragraph('prepare isolated_call_count 是当前成功调用实际发出的隔离调用数；case_count 可包含既有进度复用，不能用两者差额推断排除或失败。prepare 总耗时和隔离累计 wall 有不同范围，不能把累计值当端到端延迟。'))
content.append(table(['批次','prepare_program 中位毫秒','P95 毫秒','最大毫秒','总秒'],[
    [name,distributions[name]['prepare_program_seconds']['median']*1000,
     distributions[name]['prepare_program_seconds']['p95']*1000,
     distributions[name]['prepare_program_seconds']['max']*1000,
     distributions[name]['prepare_program_seconds']['sum']] for name in cohorts]))
content.append(paragraph('prepare_program 是 resident 请求内的程序准备计时，与 A12 prepare_cases 不是同一操作；还导出了 tool worker prepare/preload 计时。没有把这些本次绝对时间宣称为优化加速。'))
end()

section(6, '6. A3 三候选评分、Top1 与 READY')
content.append(table(['外轮/问题','候选','排名','score_q','均值','ready 真/假','Top1'],[
    [f"{row['outer']}/{row['problem']}",row['candidate'],row['rank'],row['score_q'],row['mean_score'],
     f"{row['ready_true']}/{row['ready_false']}",row['top1']] for row in candidates]))
content.append(paragraph('正式评分共 432 条，全部有合法 score、无正式评分错误。score_q 使用原 seed-balanced aggregate 的百万倍量化，不能用 READY 比例替代排名分数。第一轮两个问题的三个候选均为 1,000,000，Top1 按既有同分排序确定；感知候选各有 26/48 READY，最终 MAX_ROUNDS，操作候选各 48/48 READY，正式 READY 退出。第二轮三个候选 score_q 为 343078、341754、342747，Top1 为 343078，但只有 10/48 READY，最终 MAX_ROUNDS。'))
content.append(paragraph('这些是固定离线 case 与 critic 的局部评分；同一问题的三候选使用同一批配对 case。第一轮离线同分满分与完整任务仅 1–3/12 同时存在，提示后续应分析局部评价的区分度和下游消费，而不能直接从满分推断任务成功。此处只记录观察，不修改 critic 或待定方法选择。'))
end()

section(7, '7. A4 真实工具调用、输出质量与 A5 池发布')
calls = rows('generated_tool_calls')
version_counts = Counter((row['cohort'],row['version']) for row in calls)
versions = list(dict.fromkeys(row['top1'] for row in problems))
content.append(table(['物理批次',*[v[:12] for v in versions],'合计'],[
    [cohort,*[version_counts[cohort,v] for v in versions],sum(version_counts[cohort,v] for v in versions)] for cohort in cohorts]))
content.append(paragraph('三个缩写版本依次对应第一轮感知 Top1、第一轮操作 Top1、第二轮感知 Top1；完整 hash 与别名在 problems.csv、summary.json。开发 624、validation 62、held-out 108 次调用合计 794，均 returned。声明工具数 0/1/2/3 的开发 trial 分别为 12/36/36/12；非零声明的每 trial 均只创建一个 Tool Worker。'))
effects = rows('effect_observations')
quality = []
for outer in ('1','2'):
    selected = [row for row in effects if row['outer'] == outer and row['fresh'] == 'True']
    counts = Counter(row['status'] for row in selected)
    quality.append([outer,len(selected),counts['pass'],counts['fail'],counts['unknown']])
content.append(table(['外轮','仅 fresh 输出质量判定','pass','fail','unknown'],quality))
content.append(paragraph('去除旧冠军复用后，开发输出质量判定共 624 条：pass=465、fail=71、unknown=88。若按两个完整 wave 相加则是 678 条，差出的 54 条为第二轮旧冠军重用，不是新物理证据。所有目标都是 output_quality；794 次真实生成工具调用记录的 consumer operations 总数为 0，说明生成程序记录的 scope 没有覆盖下游操作，不能据此声称物理 execution_effect 或因果收益通过。'))
content.append(table(['外轮','池条目 before→after','新增版本','删除数','既有卡修改数','执行→wave→A5顺序'],[
    [row['outer'],f"{row['before_count']}→{row['after_count']}",[v[:12] for v in row['added_versions']],len(row['removed_versions']),len(row['changed_existing_versions']),row['trials_before_wave_before_A5']]
    for row in data['pool_changes']]))
content.append(paragraph('池 30→32→33，原 30 个锁定条目不变，冻结冠军的别名及实现保持绑定。第二轮 A5 在真实验证完成后仍自主加入该 Top1，尽管集成的三个新程序均 0/12；报告保留这一决策，没有增加脚本 quality eligibility 门槛。'))
end()

section(8, '8. 自测、CPU 回归、源码与生命周期证明')
content.append(paragraph('14 次可选自测最终均 complete；累计 completed=1424、not_run=836，error/timeout/interrupted 均 0。重复自测和结构检查不等于新增 case，not_run 也不算通过。逐调用状态见 self_tests.csv。'))
content.append(table(['检查','实际结果'],[
    ['CPU 全量','270 项通过，151.467 秒'],['CPU 定向','52 项通过，51.857 秒；与全量范围重合，不合计为 322 项'],
    ['源码','464 项当前及归档源码校验；13 个受测运行/测试修改文件未变'],
    ['保留核心语义','17 个核心源文件与 HEAD 相同：scorer、Rebuffer/history、context index、Builder、Pool、执行及恢复等'],
    ['冻结程序','八个程序核对通过'],['物理证据','144 条记录、526609 个封存证据文件核验通过'],
    ['受监督作业','1443 个原停止/回收证明'],['原进程身份','2904 个核对、无原身份存活'],
    ['trial launcher','264 个已退出'],['resident','18 个服务及实际模拟器已退出'],['MPS','两组实验 MPS 均 stopped'],
    ['存储','实验会话、视频、缓存和 scratch 在输出盘；项目 outputs 未创建；无兼容符号链接']]))
content.append(paragraph('生命周期结论引用运行结束时的原 owner/stop/reap 与身份核查，不以当前整卡显存是否归零判断。共享 GPU 上其他作业未被清理。此报告未重新执行 CPU/GPU 测试；引用的是已封存的真实回归和验收日志。'))
content.append(paragraph('最终交付 worktree.diff 包含 14 个修改文件、176 行新增、16 行删除，删除文件清单为空。本报告只新增外部统计产物并同步唯一规范文档，不追加运行时代码修改。'))
end()

section(9, '9. 性能观测、历史失败和未覆盖项')
perf = data['performance_comparison']
content.append(table(['同一 W0 程序观测','成功','12 seed 墙钟秒','执行均值秒','执行中位秒'],[
    ['修复前相邻运行',f"{perf['runs'][0]['success']}/12",perf['runs'][0]['first_start_to_last_finish_seconds'],perf['runs'][0]['execution_seconds_mean'],perf['runs'][0]['execution_seconds_median']],
    ['本次成功运行',f"{perf['runs'][1]['success']}/12",perf['runs'][1]['first_start_to_last_finish_seconds'],perf['runs'][1]['execution_seconds_mean'],perf['runs'][1]['execution_seconds_median']]]))
content.append(paragraph('W0 墙钟从 882.654 秒到 882.501 秒，变化约 -0.017%；完整源码指纹不同且未控制共享 GPU、缓存和环境噪声，不构成优化加速证据。CPU 269 项/148.831 秒与 270 项/151.467 秒的测试数量也不同。'))
content.append(paragraph('旧失败尝试一：隔离安装的 npm shim 在 Landlock 精确授权之外再执行原生二进制，initialize 前 EACCES，未提交模型 turn；改为配置直接选择同包原生 0.170.0 入口。旧完整尝试二：第二轮 A12 在 prepare 后改写 problem/use_plan，宿主按原冻结合同正确拒收；根因修复让发布 bundle 携带冻结 problem，并让原自测提前检查元数据。另已澄清 A4 使用规范 latest_observation context，避免手写 OBB 转换丢失；A5 提示澄清活动池删除不破坏已冻结绑定。原 48 次失败运行物理执行、源码和清理证据均保留，未热改复用。'))
content.append('<ul>'+''.join('<li>'+escape(text)+'</li>' for text in [
    '本次仅验证 task_12 和单内轮；多内轮真实节省、取消/中断恢复、嵌套生成工具调用、其他任务与 Q 的能力提升尚未 GPU 验收。',
    '任务效果弱：validation 两程序均 0/12，held-out 3/24；没有当前初始程序的 held-out 对照。',
    '只观察到输出质量检查；物理 execution_effect、工具级因果收益和 RL 奖励没有得到本次验证。',
    '验收时全局 Codex 为 0.173.0，后续需显式选择本次验收的原生 0.170.0，否则原版本预检会拒绝。',
    '未来 Agent 仍可能生成业务错误或违反合同而被拒绝；此次正常交付不保证任意后续产物零错误。',
    '唯一规范 §3.3 的两项待定方法继续待定；不以本次统计替代用户决议。'])+'</ul>')
content.append(paragraph('可直接利用本报告的数据继续分析：比较第一轮同分候选的逐 case measurements；定位第二轮输出质量与真实任务失败的对应关系；检查消费者 scope 与后续操作的断开位置；按 seed 对照首次感知、夹持和重试序列。这些是已有证据的分析入口，不是新增方法决议或已证明的根因。'))
end()

section(10, '10. 数据文件、口径与校验')
names = json.loads((HERE / 'table_row_counts.json').read_bytes())
descriptions = {
    'trials':'去重物理执行、逐 seed 结果、耗时、GPU、原始证据路径',
    'program_results':'程序/分区聚合、成功 seed、描述区间、耗时分布',
    'execution_phases':'五批 fresh 执行墙钟、并发代理、工具声明分布',
    'agent_stages':'九阶段精确耗时、预算、token 与缓存',
    'agent_roles':'角色聚合', 'model_responses':'744 条原生逐响应 token',
    'problems':'三问题、case 来源与 prepare 诊断','cases':'144 个冻结 case 的来源及引用',
    'candidates':'九候选排名、score_q、READY','candidate_case_scores':'432 条正式候选/case 评分及输出引用',
    'generated_tool_calls':'794 次实际生成工具调用及消费者记录',
    'api_call_counts':'公开 API 与生成工具计数（勿与调用表重复相加）',
    'effect_observations':'678 条含复用的解释记录，fresh 字段用于去重分析',
    'pool_changes':'两次池发布与真实验证先后关系','waves':'wave 行数及复用/冠军',
    'self_tests':'14 次可选自测终态','initial_final_paired_seeds':'开发/validation 各 12 seed 配对',
    'supervised_jobs':'1443 作业原 owner/停止证明；reservation_to_stop 是预约至停止的区间，不是纯执行耗时',
    'resident_services':'18 个 resident 的 GPU/slot/原停止证明',
    'aspire_outer_token_comparison':'历史 ASPIRE 的五轮 token 对照'}
content.append('<div class="table"><table><thead><tr><th>文件</th><th>行数</th><th>用途</th></tr></thead><tbody>'+''.join(
    '<tr><td>'+link(name+'.csv')+'</td><td>'+str(count)+'</td><td>'+escape(descriptions[name])+'</td></tr>' for name,count in names.items())+'</tbody></table></div>')
content.append('<p>'+link('summary.json','完整结构化报告')+' · '+link('problem_definitions.json','完整问题/target/critic 定义')+' · '+
    link('execution_distributions.json','执行各项分布')+' · '+link('model_response_distributions.json','逐阶段响应 token 分布')+' · '+
    link('source_checksums.json','本次读取源文件 SHA256')+' · '+link('checksums.json','报告产物 SHA256')+' · '+link('report_bundle.zip','报告与数据完整压缩包')+'</p>')
content.append(paragraph('CSV 为 UTF-8 BOM，嵌套字段为 JSON 字符串；JSON/CSV 保留原始精度。分位数线性插值 q×(n−1)，std 为总体标准差。主键、去重范围、计时边界和费用说明见 summary.json.data_dictionary。'))
content.append(paragraph('原 monitoring/final/ 交付与收据完全保留。其规范文档 SHA256 对应本报告目录 canonical_before_report_update.md（4e39a6a1f01f9204d9bb2f36ce0556e2320c16719b00c1f559a52f8525d3a20a）；这份完整旧版只作为输出盘历史归档，不成为工作区第二份规范。新增报告后的唯一规范摘要及本次数据核对另列，避免覆盖旧验收校验清单。'))
end()

css = '''
:root{--ink:#183149;--muted:#536573;--line:#d9e1e7;--accent:#2d6085}*{box-sizing:border-box}
body{margin:0;background:#edf1f4;color:var(--ink);font:15px/1.7 system-ui,-apple-system,"Noto Sans CJK SC","Microsoft YaHei",sans-serif}
main{max-width:1360px;margin:24px auto;background:white;padding:38px 46px;border:1px solid var(--line);border-radius:8px}
h1{font-size:30px;line-height:1.35;margin:0 0 10px}h2{font-size:22px;margin:34px 0 14px;border-bottom:2px solid var(--line);padding-bottom:8px}
p{margin:12px 0}.lead{font-size:17px;background:#eef5fa;border-left:4px solid var(--accent);padding:14px 18px}
.meta,figcaption{color:var(--muted);font-size:13px}nav{display:flex;flex-wrap:wrap;gap:7px 18px;margin:22px 0 30px}
a{color:var(--accent)}.table{overflow:auto;margin:16px 0}table{border-collapse:collapse;width:100%;font-size:13px;font-variant-numeric:tabular-nums}
th,td{border:1px solid var(--line);padding:8px 10px;text-align:left;vertical-align:top;overflow-wrap:anywhere}th{background:#eef3f6;white-space:nowrap}
tr:nth-child(even) td{background:#fafcfd}figure{margin:24px 0}img{display:block;max-width:100%;height:auto}figcaption{margin-top:8px}
li{margin:7px 0}footer{margin-top:30px;padding-top:15px;border-top:1px solid var(--line);font-size:12px;color:var(--muted)}
@media print{body{background:white}main{margin:0;border:0;padding:10mm;max-width:none}nav{display:none}h2{break-after:avoid}tr,figure{break-inside:avoid}.table{overflow:visible}table{font-size:9px}a{color:inherit}}
'''
nav = '<nav>'+''.join('<a href="#'+anchor+'">'+escape(title.split('. ',1)[1])+'</a>' for anchor,title in sections)+'</nav>'
html = '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'+\
    '<title>'+escape(data['title'])+'</title><style>'+css+'</style></head><body><main><header><h1>'+escape(data['title'])+'</h1>'+\
    '<div class="meta">实验：2026-12-04 · 生成：'+escape(data['report_generated_local'])+' · 最终成功运行的只读统计</div></header>'+nav+''.join(content)+\
    '<footer>方法与 token 口径唯一来源：'+escape(data['method_reference'])+'。本 HTML 图片内嵌，可独立阅读；关联原始表可从同目录或 ZIP 获取。</footer></main></body></html>'
(HERE / 'report.html').write_text(html)
print(json.dumps(dict(report=str(HERE/'report.html'), html_bytes=len(html.encode()), sections=len(sections), figures=4), ensure_ascii=False))

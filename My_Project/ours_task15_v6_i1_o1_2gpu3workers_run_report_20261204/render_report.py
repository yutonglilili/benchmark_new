"""Standalone Chinese report and exportable plots; no model or simulator calls."""
from pathlib import Path
import os,json,csv,base64,html
HERE=Path(__file__).resolve().parent
for name in ['.plot_cache','.scratch','.home']:(HERE/name).mkdir(exist_ok=True)
os.environ.update(MPLCONFIGDIR=str(HERE/'.plot_cache'),XDG_CACHE_HOME=str(HERE/'.plot_cache'),TMPDIR=str(HERE/'.scratch'),HOME=str(HERE/'.home'))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
read=lambda name:json.loads((HERE/name).read_text())
def rows(name):
 with (HERE/(name+'.csv')).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def fmt(x):
 if x is None or x=='':return '—'
 if isinstance(x,bool):return '是' if x else '否'
 if isinstance(x,int):return f'{x:,}'
 if isinstance(x,float):return f'{x:,.3f}'
 if isinstance(x,(dict,list)):return json.dumps(x,ensure_ascii=False)
 return str(x)
e=lambda x:html.escape(fmt(x))
def table(headers,data,search=False):
 return ('<label>筛选 <input oninput="filterTable(this)" placeholder="阶段、程序、seed、ID…"></label>' if search else '')+'<div class="table"><table><thead><tr>'+''.join('<th>'+e(v)+'</th>' for v in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+e(v)+'</td>' for v in row)+'</tr>' for row in data)+'</tbody></table></div>'
def p(x):return '<p>'+e(x)+'</p>'
def link(name,label=None):return '<a href="'+html.escape(name,quote=True)+'">'+e(label or name)+'</a>'
def image(name,caption):return '<figure><img src="data:image/png;base64,'+base64.b64encode((HERE/name).read_bytes()).decode()+'" alt="'+html.escape(caption,quote=True)+'"><figcaption>'+e(caption)+'</figcaption></figure>'
s=read('summary.json');stages=s['stages'];programs=s['program_results'];trials=rows('trials');roles=s['roles']
fig,axes=plt.subplots(1,2,figsize=(12,4.3),constrained_layout=True)
labels=[r['role'] for r in stages];axes[0].barh(labels,[r['budget_used_seconds']/60 for r in stages],color='#336d92');axes[0].set_xlabel('Stage budget used (minutes)');axes[0].invert_yaxis()
left=[0]*len(stages)
for key,label,color in [('cache_hit_input_tokens','Cached input','#5e9cbb'),('cache_miss_input_tokens','Uncached input','#e7ac56'),('output_tokens','Output (incl. reasoning)','#c66057')]:
 vals=[r[key]/1e6 for r in stages];axes[1].barh(labels,vals,left=left,label=label,color=color);left=[a+b for a,b in zip(left,vals)]
axes[1].set_xlabel('Millions of tokens');axes[1].invert_yaxis();axes[1].legend(fontsize=8);fig.suptitle('Task 15 / Ours v6 / 1 inner, 1 outer / measured native receipts')
for ext in ['png','svg']:fig.savefig(HERE/('agent_time_and_tokens.'+ext),dpi=160)
plt.close(fig)
fig,ax=plt.subplots(figsize=(10,4.7),constrained_layout=True);cohorts=['W0','outer_01','validation','heldout'];data=[[float(r['execution_seconds']) for r in trials if r['cohort']==c] for c in cohorts]
ax.boxplot(data,tick_labels=[c+' (n='+str(len(v))+')' for c,v in zip(cohorts,data)],showmeans=True);ax.set_ylabel('Native policy execution seconds');ax.set_title('Execution distributions; simulator cold start and retirement excluded');ax.grid(axis='y',alpha=.2)
for ext in ['png','svg']:fig.savefig(HERE/('execution_durations.'+ext),dpi=160)
plt.close(fig)
parts=[];nav=[]
def section(i,title):
 nav.append((f's{i}',title));parts.append('<section id="s'+str(i)+'"><h2>'+e(title)+'</h2>')
def end():parts.append('</section>')
section(1,'1. 结论与范围')
parts.append(p('Ours v6 task_15（杯子放入已打开柜子）完整短跑：1 内轮、1 外轮、GPU 3/6 每卡 3 worker。84 条实际执行全部可信、零 UNKNOWN，四个 Agent 阶段正常交付，控制器 complete/returncode=0。CPU 验收沿用已封存 297 项通过证据；本次只整理和离线勾稽，没有重跑 CPU/GPU/模型。'))
parts.append(table(['结论','实测证据'],[['架构流程','A12 → A3 → A4 → 真实开发 → A5 → 冻结 → validation → held-out，四阶段均零重连。'],['任务效果','W0 1/12；新程序 1/12、0/12、1/12。按原规则保留初始程序；validation 2/12，held-out 2/24。没有完整任务提升。'],['局部工具','3 个候选各 48 case 正式评分，Top1 READY；3 新程序共真实调用 Top1 410 次，均正常返回；410 output_quality pass。只校验几何紧凑性，不证明身份识别、抓取/插入或因果收益。'],['预算与费用','274 响应、14,138,076 token，四次自动压缩。命中输入与 reasoning 是子集，不重复相加。无账户费率不估算金额，口径见唯一规范 §1.4。'],['清理','1471 个完整 owner 身份无匹配存活；735 份 supervisor 终态确认停止，两份私有 MPS stopped=true。'],['本次未覆盖','execution_effect before/after、真实 expected_rejection/unscorable、多内轮早停、生成工具在最终独立集的冻结依赖路径；相关 CPU 用例通过，不能称本次 GPU 覆盖。']]))
parts.append(p('只把 real-task15-acceptance 计入主表；早前中断/拒绝尝试另列，不把它们的成本或成功混入当前结果。原始日志、视频、模型会话和缓存留在输出盘原路径。'))
parts.append('<p>统一 token/费用规范：<a href="archives/canonical_before_report_update.md#token-cost">Ours 文档 §1.4（生成前完整规范归档）</a>。</p>')
parts.append(link('codex_tool_forensics/report.html','单独打开：Codex 内部工具与多轮调用取证报告'));end()
section(2,'2. 配置、版本和完整执行链')
parts.append(table(['字段','值'],[['运行目录',s['run']],['控制器墙钟/秒',s['controller']['wall_seconds']],['开始/结束',s['controller']['started_local']+' → '+s['controller']['finished_local']],['协议',s['configuration']['ours']['protocol_id']],['运行源码清单 SHA256',s['source_manifest_sha256']],['整理时 HEAD',s['analysis_origin']['analysis_head']],['模型配置',s['configuration']['model']],['种子',s['configuration']['seeds']],['GPU/slot',s['configuration']['actual_gpu_slots']],['完整源文件字节',read('runtime_source_comparison.json')['current_files_match_frozen']]]))
parts.append(p('运行时源快照与整理时 Git HEAD 分别记录；源文件按 467 文件 SHA 核对，不用当前 HEAD 标签替代冻结字节。原判定、采样与执行协议不变。'))
parts.append(table(['外轮','矩阵行','fresh','复用','赢家'],[[r['outer'],r['rows'],r['fresh'],r['reused'],r['winner_name']] for r in rows('waves')]))
parts.append(p('波次矩阵合计 60 行，其中 W0 的 12 条被外轮再次引用；去重物理执行是 48 条开发，再加 12 validation、24 held-out，共 84 条。最终 initial=final，同一 bundle 不重复运行第二份相同程序，全部原 seed 保留。'));end()
section(3,'3. 程序、种子与真实任务成绩')
parts.append(table(['cohort','程序','完成','成功','成功率','Wilson95%','成功 seed','原始平均 progress','执行中位秒','p95秒','真实工具调用'],[[r['cohort'],r['program'],r['trials'],r['successes'],f"{r['success_rate']:.2%}",f"[{r['wilson95_low']:.3f}, {r['wilson95_high']:.3f}]",r['success_seeds'],r['mean_raw_progress'],r['execution_median_seconds'],r['execution_p95_seconds'],r['generated_calls']] for r in programs]))
parts.append(p('Wilson 区间只描述该小样本；同 seed 的程序版本共享场景，不能当独立场景重复样本，也不能从任务关联推断某工具的独立因果贡献。initial/final 配对表复用了同一 execution，不能当独立 A/B。'))
parts.append(table(['cohort','程序','seed','结果','progress','GPU','执行秒','真实工具调用','execution_id'],[[r['cohort'],r['program'],r['seed'],r['outcome'],r['progress'],r['gpu'],r['execution_seconds'],r['generated_calls'],r['execution_id']] for r in trials],True));end()
section(4,'4. Agent 阶段、模型响应和时间')
parts.append(image('agent_time_and_tokens.png','原阶段预算用时与原生响应 token；总输入含缓存输入。'))
parts.append(table(['角色','阶段秒','响应','压缩','输入','命中输入','未命中输入','输出','推理输出*','总 token'],[[r['role'],r['budget_used_seconds'],r['responses'],r['compactions'],r['input_tokens'],r['cache_hit_input_tokens'],r['cache_miss_input_tokens'],r['output_tokens'],r['reasoning_output_tokens'],r['total_tokens']] for r in stages]))
parts.append(p('* reasoning 已包含在 output 中；cached input 已包含在 input 中。计量只含本次阶段原生 response_id，排除视觉服务、共享 Fix、本助手会话和此前失败运行。阶段用时累计 '+fmt(s['time_accounting']['summed_agent_budget_seconds'])+' 秒；其中工具时间另在取证报告按区间并集给出，余量含网络/编排，不是纯模型算力。'))
parts.append(image('execution_durations.png','原生 policy 执行分布，不含 simulator 冷启动与退役；并行总秒数不是控制器墙钟。'))
parts.append(table(['物理批次','fresh数','跨度秒','执行合计秒','均值秒','中位秒','p95秒','平均活动并发代理','GPU trial数'],[[r['cohort'],r['fresh_trials'],r['wall_seconds'],r['summed_execution_seconds'],r['execution_mean_seconds'],r['execution_median_seconds'],r['execution_p95_seconds'],r['mean_active_execution_concurrency'],r['gpu_trials']] for r in s['phases']]))
parts.append(p(s['time_accounting']['note']));parts.append(table(['时间分账','秒'],[[k,v] for k,v in s['time_accounting'].items() if k!='note']));end()
section(5,'5. 问题定义、固定 case 与候选评分')
parts.append(table(['问题','Q','完整索引执行/contexts','过滤 contexts','尝试/有效','preparer秒','smoke','Top1','退出'],[[r['problem'],r['Q'],str(r['full_index_executions'])+'/'+str(r['full_index_contexts']),r['operation_filtered_contexts'],str(r['attempted'])+'/'+str(r['case_count']),r['prepare_seconds'],len(r['smoke_case_ids']),r['top1'],r['stop_reason']] for r in s['problems']]))
parts.append(table(['候选','排名','Top1','score_q','有效 case','READY true','错误','版本'],[[r['candidate'],r['rank'],r['top1'],r['score_q'],r['valid_cases'],r['ready_true'],r['errors'],r['version']] for r in s['candidates']]))
parts.append(p('三候选真实同分保留同分，按原稳定规则选一个 Top1，不人为加奖励区分。A3 Host smoke 仅 15 次 tool、零 critic；正式路径另执行 144 tool + 144 critic。48 个 quality case 共用分母；本次没有 rejection/unscorable 样例，不能称已实际覆盖这些分支。'))
proof=read('full_context_case_proof.json');parts.append(table(['完整来源证明','值'],[[k,v] for k,v in proof.items()]))
for d in read('problem_definitions.json'):parts.append('<details><summary>原始目标、合同、critic 声明及冻结计划</summary><pre>'+e(json.dumps(d,ensure_ascii=False,indent=2))+'</pre></details>')
parts.append(table(['阶段','类型','state','passed','worker调用','源码版本','失败'],[[r['role'],r['kind'],r['state'],r['passed'],r['executed_worker_calls'],r['source_version'],r['failures']] for r in rows('self_tests')]))
parts.append(p('此表是 6 次 Host 权威检查：A12 三次（两次 fixture 声明失败后修改），A3/A4/A5 各一次。原生 Bash 另有 6 次 CLI 诊断尝试，见取证子报告；CLI passed 不授权最终交付。'));end()
section(6,'6. 真实工具调用、分层证据和入池')
parts.append(table(['证据层','实际结论'],[['runtime','410 次工具调用均正常返回；公开 API 另计，不能与包含它们的总调用数再相加。'],['output_quality','410/410 pass，criterion_observed；只是几何 compactness gate 的局部判据，不保证目标身份。'],['execution_effect','未声明，not_requested；不制造物理动作或假成功/失败。'],['task_outcomes','三个新程序 2 success/34 failure，W0 1 success/11 failure。联合程序结果不是工具因果收益；完整任务没有提升。']]))
parts.append(table(['维护轮','活动条目 before→after','新增','删除','原条目修改','trial→wave→A5顺序'],[[r['outer'],str(r['before_count'])+' → '+str(r['after_count']),r['added_versions'],r['removed_versions'],r['changed_existing_versions'],r['trials_before_wave_before_A5']] for r in s['pool_changes']]))
parts.append(p('A5 在完整真实执行后自主 add，未新增脚本调用数/成功率门槛。事实表与 Agent notes 分开；notes 中 3/36 的分子笔误保留，实际数据为 2/36。卡片已说明只测几何紧凑性，较小墙面碎片也可能通过。'))
parts.append(link('maintenance_evidence.json','A5 实际 Host 事实表')+' · '+link('pool_decision.json','封存的自主维护决定')+' · '+link('effect_observations.csv')+' · '+link('generated_tool_calls.csv'));end()
section(7,'7. 与历史 ASPIRE 的同任务描述性 token 对照')
a=read('aspire_comparison.json');parts.append(table(['外轮','本次 Ours token','历史 task15 ASPIRE token','描述性比值','本次响应','ASPIRE响应'],[[r['outer'],r['ours_total'],r['aspire_total'],r['ours_over_aspire'],r['ours_responses'],r['aspire_responses']] for r in a['outer_rounds']]))
parts.append(p(a['limits']));parts.append('<details><summary>ASPIRE 独立收尾（不摊入外轮）</summary><pre>'+e(json.dumps(a['aspire_independent_closeout'],ensure_ascii=False,indent=2))+'</pre></details>');end()
section(8,'8. 源码、CPU 对照、清理及未解决边界')
parts.append(table(['范围','已封存证据'],[['CPU','297 passed；unittest 299.999 秒、含发现装载 300.603 秒。基线 270 passed/146.868 秒；覆盖不同，不能作架构速度比。'],['固定 CPU CLI','48 case/3候选旧自测49.604秒、289隔离调用；v6固定5 smoke 3.456秒、15 tool。正式全量评分保留，不换算模型 token。'],['六包/prepare','装配17.341→17.734ms；六组prepare4.842→4.891s。源/seed/输入/排除/score/score_q一致，没有明显 I/O 提速证据。'],['源与进程','冻结467源码匹配；1471 owner身份无存活，735原supervisor证明停止，18 resident服务正常退役，2私有MPS停止。'],['版本变化','整理时HEAD与运行前基线分开记录，运行源快照SHA为准；不覆盖历史协议或回填回执。']]))
for item in s['unresolved_and_unverified']:parts.append(p(item))
parts.append(p('原生工具取证还发现 A4 的 bytecode 布局拒绝与 CLI 输出目录 FileExistsError，及 echo/tail 掩盖 shell 失败的情况；保留原命令和返回，不当作 Host 放行或基础设施崩溃。'))
parts.append(table(['此前尝试','终态','可信执行','未可信attempt记录','模型响应','token','计入主表'],[[r['attempt'],r['status'],r['trusted_trials'],r['untrusted_attempt_records'],r['model_responses'],r['total_tokens'],r['included_in_main_tables']] for r in s['prior_attempts']]));end()
section(9,'9. 数据字典、文件索引和可复核来源')
parts.append(table(['表/口径','解释'],list(s['data_dictionary'].items())))
parts.append(p('analysis_inputs/ 保存小型冻结源码、目标/critic/fixtures、程序 bundle、真实阶段 packet 和 Host 源版本快照。96个case输入/context载荷（约6.6MB）也按原字节收录；case_payload_index.csv同时给出包内文件与原路径。media_index.csv索引原始视频，视频仍留原实验路径；压缩包是分析包，不是整个仿真环境镜像。'))
counts=read('table_row_counts.json');parts.append(table(['CSV','行数'],[[k+'.csv',v] for k,v in counts.items()]))
parts.append('<ul>'+''.join('<li>'+link(k+'.csv')+'</li>' for k in counts)+'</ul>')
parts.append('<ul>'+''.join('<li>'+link(name,label)+'</li>' for name,label in [('summary.json','完整汇总 JSON'),('analysis_inputs_manifest.json','小型原始分析文件及校验和'),('source_checksums.json','已读取原始来源 SHA256'),('evidence/implementation.diff','本轮实际代码差异'),('evidence/real_owner_proof.json','完整 owner 证明'),('codex_tool_forensics/report.html','内部工具取证'),('verification.json','报告勾稽验证'),('checksums.json','报告文件校验和'),('report_bundle.zip','完整分析压缩包')])+'</ul>');end()
style='body{background:#edf2f6;color:#203448;font:15px/1.7 system-ui,"Microsoft YaHei",sans-serif;margin:0}main{max-width:1450px;margin:22px auto;padding:34px;background:white}h1{font-size:28px}h2{font-size:21px;margin-top:34px;border-bottom:2px solid #dde5ee}nav{display:flex;flex-wrap:wrap;gap:14px}a{color:#17658c}table{border-collapse:collapse;width:100%;font-size:12px;font-variant-numeric:tabular-nums}td,th{border:1px solid #d8e1ea;padding:8px;vertical-align:top;overflow-wrap:anywhere}th{background:#edf3f7;position:sticky;top:0}tr:nth-child(even){background:#f8fafc}.table{overflow:auto;max-height:750px;margin:15px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f6f8fa;padding:15px;font-size:12px}img{width:100%}figcaption{color:#556777}input{padding:8px;width:340px;max-width:80%}@media print{main{margin:0;padding:5mm}.table{max-height:none}nav,label{display:none}}'
navtext='<nav>'+''.join('<a href="#'+k+'">'+e(v)+'</a>' for k,v in nav)+'</nav>'
script='function filterTable(el){const q=el.value.toLowerCase();let node=el.parentElement.nextElementSibling;for(const row of node.querySelectorAll("tbody tr"))row.hidden=!row.textContent.toLowerCase().includes(q)}'
(HERE/'report.html').write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+e(s['title'])+'</title><style>'+style+'</style><main><h1>'+e(s['title'])+'</h1>'+p(s['report_generated_local'])+navtext+''.join(parts)+'<script>'+script+'</script></main></html>')
print('rendered main report')

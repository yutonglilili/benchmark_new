"""Render evidence-only native tool analysis; no model/simulator execution."""
from pathlib import Path
import os,json,csv,html,base64
HERE=Path(__file__).resolve().parent
for name in ['.plot_cache','.scratch','.home']:(HERE/name).mkdir(exist_ok=True)
os.environ.update(MPLCONFIGDIR=str(HERE/'.plot_cache'),XDG_CACHE_HOME=str(HERE/'.plot_cache'),TMPDIR=str(HERE/'.scratch'),HOME=str(HERE/'.home'))
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
read=lambda name:json.loads((HERE/name).read_text())
def rows(name):
 with (HERE/(name+'.csv')).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def fmt(v):
 if v is None or v=='':return '—'
 if isinstance(v,int):return f'{v:,}'
 if isinstance(v,float):return f'{v:,.3f}'
 return json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else str(v)
e=lambda v:html.escape(fmt(v))
def table(headers,values,search=False):return ('<label>筛选 <input oninput="filterTable(this)" placeholder="角色、响应、文件、工具…"></label>' if search else '')+'<div class="table"><table><thead><tr>'+''.join('<th>'+e(v)+'</th>' for v in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+e(v)+'</td>' for v in row)+'</tr>' for row in values)+'</tbody></table></div>'
def p(text):return '<p>'+e(text)+'</p>'
def link(name):return '<a href="'+html.escape(name,quote=True)+'">'+e(name)+'</a>'
s=read('summary.json');supp=read('supplemental_summary.json');tools=rows('tool_calls');responses=rows('response_operations');repeats=rows('repeated_files');tests=rows('self_test_invocations');times=rows('stage_tool_time_partition')
fig,axes=plt.subplots(2,2,figsize=(12,7),constrained_layout=True)
for ax,stage in zip(axes.flat,sorted(s['stages'],key=lambda r:['A12','A3','A4','A5'].index(r['role']))):
 rr=[r for r in responses if r['stage']==stage['stage']];ax.plot([int(r['response_sequence']) for r in rr],[int(r['input_tokens'])/1000 for r in rr],color='#32749b');cc=[r for r in rr if r['response_kind']=='compaction'];ax.scatter([int(r['response_sequence']) for r in cc],[int(r['input_tokens'])/1000 for r in cc],color='#c95e54',marker='x',s=50);ax.set_title(stage['role']);ax.set_xlabel('Response sequence');ax.set_ylabel('Input tokens (thousands)');ax.set_ylim(0,112);ax.grid(alpha=.2)
fig.suptitle('Task 15 / Ours v6 / native context history; red = automatic compaction')
for ext in ['png','svg']:fig.savefig(HERE/('context_input_history.'+ext),dpi=160)
plt.close(fig)
body=[];nav=[]
def section(n,title):nav.append((f's{n}',title));body.append('<section id="s'+str(n)+'"><h2>'+e(title)+'</h2>')
def end():body.append('</section>')
section(1,'1. 可观察机制与证据边界')
body.append(p(f"已解析本次4份原生JSONL，{s['model_responses']}条计量响应全部归属：{s['response_kinds']}；共{s['tool_calls']}个工具动作。工具结果返回后模型继续决策，以及Codex原生自动压缩，都是可直接观察到的多轮机制。没有增加业务Agent阶段，四阶段均零重连。"))
body.append('<p>统一计量规范：<a href="../archives/canonical_before_report_update.md#token-cost">Ours 文档 §1.4</a>，命中与推理子集不重复相加。</p>')
body.append(p('这份报告回答具体工具做了什么；不从响应多就推断无效探索，不输出模型推理正文或压缩摘要正文。文件读取是字面静态引用/尝试，不是完整OS open审计；逐工具精确token缺失，保留UTF-8字节与后续输入变化，不伪造分词归因。'))
body.append(table(['角色','模型响应','显式读引用*','Bash','重复路径组*','额外完整返回','Host self_test','CLI尝试','最大输入','工具输出字节'],[[r['role'],r['model_responses'],r['explicit_file_read_references'],r['bash_calls'],r['repeated_file_paths'],r['verified_full_file_extra_reads'],sum(t['role']==r['role'] and t.get('invocation_kind')=='Host_authoritative' for t in tests),sum(t['role']==r['role'] and not t.get('invocation_kind') for t in tests),r['max_context_input_tokens'],r['tool_output_utf8_bytes']] for r in s['roles']]))
body.append(p('* 多次路径引用包含分页、字段抽取、改后复查；不全是无效完整重读。动态路径、循环、外部脚本不能静态穷举。'))
body.append(p(f"工具种类：{s['tool_names']}。Host self_test {supp['host_tool_invocations']}次，CLI诊断尝试{supp['cli_attempts']}次，分别计量；CLI结果不授权交付。"));end()
section(2,'2. 自动压缩与完整重读')
body.append('<figure><img src="data:image/png;base64,'+base64.b64encode((HERE/'context_input_history.png').read_bytes()).decode()+'" alt="Context input history"><figcaption>各角色响应级输入；红叉为自动压缩，不改变原阈值。</figcaption></figure>')
body.append(p(f"四次压缩独立用量为 {s['compaction_token_totals']}。已严格核实的完整重复返回：{s['verified_repeated_full_file_groups']}个文件组、{s['verified_full_file_extra_reads']}次额外返回；其中{s['verified_repeated_full_reads_crossing_compaction']}次跨压缩窗口。可证明时序关联，不能证明压缩是唯一成因或后续读取无价值。"))
body.append(table(['stage','文件','调用次数','严格完整返回次数','额外完整返回','响应序号','输入是否冻结'],[[r['stage'],r['path'],r['distinct_tool_calls'],r['verified_full_output_calls'],r['verified_full_output_excess'],r['response_sequences'],r['unchanged_input']] for r in repeats[:35]],True))
body.append(p('严格完整判据：read_file从首行到末行且无next_line，或不可写inputs文件完整文本确实出现在未截断返回中。Bash cat请求整文件与整文件真正进入模型分开记录。'));end()
section(3,'3. 查询重复、输出体积与上下文')
body.append(p(f"整条规范化 Bash 命令重复 {s['repeated_command_groups']} 组、额外 {s['repeated_command_extra_calls']} 次；读子命令 argv 重复 {s['repeated_read_subcommand_groups']} 组、额外 {s['repeated_read_subcommand_extra_occurrences']} 次。外围管道、源码版本和决策目的仍可能不同。"))
body.append(p(f"全部工具输出 {s['total_tool_output_utf8_bytes']:,} UTF-8字节；参数 {s['total_tool_arguments_utf8_bytes']:,}字节。tool_calls.csv保留history序号、下一响应、输入增量和输出hash；输入增量不是该条工具输出的精确token分账。"))
body.append(table(['角色','响应','工具','输出字节','截断','命令/路径摘要'],[[r['role'],r['response_sequence'],r['tool'],r['output_utf8_bytes'],r['output_truncated'],(r['command'] or r['arguments_summary'])[:260]] for r in rows('largest_tool_outputs')[:20]]))
body.append(table(['stage','次数','响应','同输出','命令'],[[r['stage'],r['calls'],r['response_sequences'],r['same_output'],r['command']] for r in rows('repeated_commands')]));end()
section(4,'4. 自测调用：Host与CLI分别核对')
body.append(p(f"{supp['host_snapshot_rows']}份Host快照均按source_version对应到原生调用；相同完整Host绑定再次执行的组数为{supp['identical_host_binding_groups']}。绑定包括fixtures、全部相关源码、依赖和固定输入，不能只凭相同submitted.py或相同分数判重复。"))
body.append(table(['角色','Host/CLI','响应','状态片段','pass字段','耗时秒','参数'],[[t['role'],t.get('invocation_kind') or 'CLI_diagnostic',t['response_sequence'],t['observed_states'],t.get('passed'),t['tool_wall_seconds'],t['arguments']] for t in tests]))
body.append(p('CLI6次均有执行证据：A4五次、A5一次。A4首轮输出 complete但passed=false，因__pycache__/policy.cpython-311.pyc不合法；再次使用默认输出目录导致FileExistsError。随后显式新--out目录执行。多条命令尾部echo把总shell rc变成0，必须看原始JSON和打印exit，不能把rc=0称全部检查通过。'))
body.append(p('本次A3只调用一次Host smoke，三个候选同五case共15次tool、零critic；完整正式评分144 tool+144 critic另在Host完成。A4额外CLI诊断仍产生探索和复查成本，新工作包与提示词没有保证完全消除模型探索。'))
body.append(table(['角色','序号','Host源版本','state','passed','隔离worker数'],[[r['role'],r['matched_response_sequence'],r['source_version'],r['state'],r['passed'],r['worker_call_count']] for r in rows('self_test_snapshot_comparison')]));end()
section(5,'5. 非零返回、异常与尾部行为')
body.append(p(f"Bash最终非零 {s['nonzero_shell_calls']} 次；可识别stderr异常 {supp['stderr_exception_calls']} 次，其中 {supp['stderr_exception_with_zero_shell_rc']} 条shell最终为0。包含临时脚本KeyError、文本替换assert、无匹配探测等；不全部归为基础设施错误。"))
body.append(table(['角色','响应','工具','rc','异常','stderr片段','命令'],[[r['role'],r['response_sequence'],r['tool'],r['returncode'],r['diagnostic_exception_types'],r['stderr_excerpt'],r['command'][:350]] for r in rows('shell_nonzero_calls')],True))
body.append(p('最后可能源码修改后的工具尾部只作静态候选：外部脚本和动态写可能漏判。表中不据此断言“早已信息充分”或“后续工具均无用”。'));body.append(table(['阶段','末次可能修改ordinal','尾部工具','尾部响应','尾部自测','说明'],[[r['stage'],r['last_possible_mutation_ordinal'],r['tail_tool_calls'],r['tail_responses_with_tools'],r['tail_self_tests'],r['caveat']] for r in rows('post_mutation_tails')]));end()
section(6,'6. 工具时间与非工具区间')
body.append(table(['角色','原阶段预算秒','工具区间并集秒','工具累计秒','工具区间外秒'],[[r['role'],r['stage_budget_used_seconds'],r['tool_interval_union_seconds'],r['tool_interval_sum_seconds'],r['outside_tool_intervals_seconds']] for r in times]))
body.append(p('原生DynamicToolCall实际起止时间；同阶段重叠工具先取并集。区间外含模型生成、网络、排队和编排，不全部叫模型计算。此处分账不是模拟器/GPU时间，不能和并行trial累计秒直接加成墙钟。'));end()
section(7,'7. 逐响应/逐工具可检索数据')
body.append(table(['角色','响应序号','响应种类','输入','命中','输出','工具数','读引用','self_test','输出字节','response_id'],[[r['role'],r['response_sequence'],r['response_kind'],r['input_tokens'],r['cached_input_tokens'],r['output_tokens'],r['tool_call_count'],r['explicit_read_references'],r['self_test_invocations'],r['tool_output_utf8_bytes_generated'],r['response_id']] for r in responses],True))
body.append(p('response_operations.csv → tool_calls.csv 以response_id连接；tool_outputs.jsonl以call_id连接，native_file+ordinal定位原文。压缩摘要与推理正文未导出。'));end()
section(8,'8. 文件与校验')
files=['role_summary.csv','stage_summary.csv','response_operations.csv','tool_calls.csv','tool_outputs.jsonl','file_read_references.csv','repeated_files.csv','repeated_commands.csv','repeated_read_subcommands.csv','repeated_full_read_events.csv','largest_tool_outputs.csv','case_work_commands.csv','explicit_48_case_loops.csv','self_test_invocations.csv','cli_self_test_attempts.csv','self_test_snapshot_comparison.csv','identical_self_test_groups.csv','context_windows.csv','compaction_transitions.csv','compactions.csv','stage_tool_time_partition.csv','stderr_diagnostics.csv','shell_nonzero_calls.csv','post_mutation_tails.csv','summary.json','source_checksums.json','supplemental_source_checksums.json','verification.json','codex_tool_forensics_bundle.zip']
body.append('<ul>'+''.join('<li>'+link(name)+'</li>' for name in files)+'</ul>');body.append(link('../report.html'));end()
css='body{background:#edf2f6;color:#213649;font:15px/1.7 system-ui,"Microsoft YaHei",sans-serif;margin:0}main{max-width:1440px;margin:22px auto;padding:32px;background:white}h2{border-bottom:2px solid #dce5ec;margin-top:32px}nav{display:flex;flex-wrap:wrap;gap:14px}a{color:#17678c}.table{overflow:auto;max-height:750px;margin:14px 0}table{border-collapse:collapse;width:100%;font-size:12px}td,th{border:1px solid #dce5ec;padding:7px;vertical-align:top;overflow-wrap:anywhere}th{position:sticky;top:0;background:#edf3f8}tr:nth-child(even){background:#f8fafb}img{width:100%}input{padding:7px;width:330px;max-width:80%}pre{white-space:pre-wrap}figcaption{color:#526779}@media print{main{margin:0;padding:6mm}.table{max-height:none}label,nav{display:none}}'
script='function filterTable(el){const q=el.value.toLowerCase();for(const row of el.parentElement.nextElementSibling.querySelectorAll("tbody tr"))row.hidden=!row.textContent.toLowerCase().includes(q)}'
(HERE/'report.html').write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Task15 v6 Codex内部工具取证</title><style>'+css+'</style><main><h1>Task15 v6：Codex内部工具与多轮调用取证</h1><nav>'+''.join('<a href="#'+k+'">'+e(v)+'</a>' for k,v in nav)+'</nav>'+''.join(body)+'<script>'+script+'</script></main></html>');print('rendered forensics')

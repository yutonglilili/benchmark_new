"""Build a standalone Chinese evidence report. No model/simulator calls."""
from collections import Counter
from html import escape
from pathlib import Path
import base64
import csv
import json
import os

HERE=Path(__file__).resolve().parent
os.environ['MPLCONFIGDIR']=str(HERE/'.plot_cache')
os.environ['XDG_CACHE_HOME']=str(HERE/'.plot_cache')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt


def read(name):
    return json.loads((HERE/name).read_bytes())


def rows(name):
    with (HERE/(name+'.csv')).open(encoding='utf-8-sig') as stream:
        return list(csv.DictReader(stream))


def fmt(value):
    if value is None:
        return '—'
    if isinstance(value,bool):
        return '是' if value else '否'
    if isinstance(value,int):
        return f'{value:,}'
    if isinstance(value,float):
        return f'{value:,.3f}'
    if isinstance(value,(list,dict)):
        return json.dumps(value,ensure_ascii=False)
    return str(value)


def table(headers,values):
    return '<div class="table"><table><thead><tr>'+''.join('<th>'+escape(str(v))+'</th>' for v in headers)+\
        '</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+escape(fmt(v))+'</td>' for v in row)+'</tr>' for row in values)+'</tbody></table></div>'


def p(text,kind=''):
    return '<p class="'+kind+'">'+escape(text)+'</p>'


def link(name,label=None):
    return '<a href="'+escape(name,quote=True)+'">'+escape(label or name)+'</a>'


def image(name,caption):
    data=base64.b64encode((HERE/name).read_bytes()).decode()
    return '<figure><img src="data:image/png;base64,'+data+'" alt="'+escape(caption,quote=True)+'"><figcaption>'+escape(caption)+'</figcaption></figure>'


s=read('summary.json');supp=read('supplemental_summary.json')
tools=rows('tool_calls');responses=rows('response_operations')
accesses=rows('file_read_references');full=rows('repeated_files')
subqueries=rows('repeated_read_subcommands');snapshots=rows('self_test_snapshot_comparison')
tests=rows('self_test_invocations');times=rows('stage_tool_time_partition')
fig,axes=plt.subplots(3,3,figsize=(14,10),constrained_layout=True)
for ax,stage in zip(axes.flat,sorted(s['stages'],key=lambda row:row['stage'])):
    chosen=[r for r in responses if r['stage']==stage['stage']]
    ax.plot([int(r['response_sequence']) for r in chosen],[int(r['input_tokens'])/1000 for r in chosen],color='#2e658c',lw=1.3)
    compressed=[r for r in chosen if r['response_kind']=='compaction']
    ax.scatter([int(r['response_sequence']) for r in compressed],[int(r['input_tokens'])/1000 for r in compressed],color='#c85454',marker='x',s=45,zorder=3)
    title=stage['stage'].replace('outer_01/','R1 ').replace('outer_02/','R2 ').replace('problems/','').replace('/inner_01','')
    ax.set_title(title,fontsize=10);ax.set_xlabel('Response sequence');ax.set_ylabel('Input tokens (thousands)')
    ax.set_ylim(0,112);ax.grid(alpha=.18)
fig.suptitle('Native input-token history; red crosses = automatic compaction responses',fontsize=14)
fig.savefig(HERE/'context_input_history.png',dpi=160)
fig.savefig(HERE/'context_input_history.svg')
plt.close(fig)

sections=[];body=[]


def section(index,title):
    anchor='s'+str(index);sections.append((anchor,title))
    body.append('<section id="'+anchor+'"><h2>'+escape(title)+'</h2>')


def end():
    body.append('</section>')


section(1,'1. 结论：是什么触发了后续模型调用')
body.append(p('已解析九份原生 JSONL，并将全部 744 条计量响应与内部工具事件一一归属。直接循环是：模型选择工具 → 宿主执行 → 工具结果回到会话 → 模型继续决定下一步。744 条响应中，723 条发起工具，12 条用于自动上下文压缩，9 条为最终无工具响应；723 条工具响应共发出 834 个工具动作。','lead'))
body.append(p('具体活动主要是 Bash 中的小步文件/接口查询、JSON 聚合、局部数值实验、写代码与测试。766 次 Bash 占内部工具动作 91.85%；这些动作需要后续模型解读。原正式验收仍只有九个逻辑 Agent 阶段、零连接续接；自动压缩窗口不是新业务 Agent 阶段。'))
body.append(table(['问题','本次证据','结论边界'],[
    ['是否反复读同一文件','27 个阶段内文件组可验证完整内容再次返回，共 38 次额外完整返回；38 次都跨越压缩窗口','可证明与压缩后的上下文重建相关；动态 Bash 读取不是全量系统调用审计'],
    ['是否重复 Bash 查询','完全相同整条命令 0 组；相同读取子命令 argv 为 30 组、额外出现 33 次','子命令外围和管道可不同，不等于整次 Bash 执行完全重复'],
    ['是否反复处理完整 case 集','有 10 条显式 range(1,49) 扫描命令；A3 CLI 全量自测 6 次，并有临时 harness 数值实验','说明重复覆盖/计算；没有证明完整 48 case 原文被反复全部送入模型'],
    ['是否重复读取已生成报告','静态可识别 outputs/self_test 路径读取 6 条、6 个不同路径，未确认同路径重复','变量路径/循环和脚本内部读取未全展开，不能据此断言从未重复'],
    ['是否存在结果未变的重复验证','3 组源码快照集合与逐检查结果一致的自测，2/3/3 次执行，合计 5 次再次执行','证明结果重复；仍不能把全部检查或全部尾段认定为无价值'],
    ['每次输出占多少上下文','834 条输出共 3,293,874 UTF-8 字节；每条输出有字节/字符、history 序号及下一响应实际输入','原生用量没有逐工具 tokenizer 分账；精确 per-tool token 留空，不估造']]))
end()

section(2,'2. 按角色与九个实际阶段汇总')
body.append(table(['阶段','模型响应','显式读引用*','read_file 调用','Bash','重复文件组*','完整重读组/额外次数','self_test CLI','最大输入 token','自动压缩'],[
    [r['role'],r['model_responses'],r['explicit_file_read_references'],r['direct_read_file_calls'],r['bash_calls'],r['repeated_file_paths'],
     f"{r['verified_repeated_full_file_paths']} / {r['verified_full_file_extra_reads']}",r['self_test_invocations'],r['max_context_input_tokens'],r['compaction_responses']]
    for r in s['roles']]))
body.append(p('* 显式读引用：直接 read_file 加 Bash 可解析的字面路径读表达式，同一工具调用内按路径/读取方式去重，共 687 条；不是 OS 层实际 open 次数。Bash 分支是否执行、动态文件名和循环次数无法仅从命令字符串完全恢复。重复文件组以（逻辑阶段，路径）计，共 151 组，包含分段读、字段提取和改后复查；完整重读组要求完整内容确实出现在返回文本中。四角色含 2/3/2/2 个逻辑阶段。'))
body.append(table(['阶段','模型响应','工具动作','Bash','显式读引用','CLI 自测','完整额外重读','非零 Bash','最大输入'],[
    [r['stage'],r['model_responses'],r['internal_tool_calls'],r['bash_calls'],r['explicit_file_read_references'],r['self_test_invocations'],
     r['verified_full_file_extra_reads'],r['nonzero_shell_calls'],r['max_context_input_tokens']] for r in s['stages']]))
body.append(p('read_file 21、write_file 41、edit_file 3、prepare_cases 3、Bash 766，总计 834；event_msg.item_completed 是同一动作的元数据，不再加一遍。self_test 是 Bash 内运行的 CLI 次数，已包含在 Bash 数中。'))
end()

section(3,'3. 完整重复读取与压缩窗口的对应证据')
body.append(p('“完整”采用严格可复核条件：read_file 的 start_line=1、end_line=total_lines、next_line=null；或某个不可写 inputs 文件的完整字节解码文本出现在未截断的实际工具输出中。文件只在多个工具调用中被引用，并不自动算完整重读。27 组、38 次重复完整返回全部出现在新的压缩窗口，当前可验证子集内没有同一窗口的完整重复返回。'))
body.append(table(['阶段','文件','引用工具次数','验证完整返回次数','模型响应序号','原生调用 ordinal'],[
    [r['stage'],r['path'],int(r['distinct_tool_calls']),int(r['verified_full_output_calls']),json.loads(r['response_sequences']),json.loads(r['ordinals'])]
    for r in full if int(r['verified_full_output_calls'])>1]))
body.append(p('例：第一轮 A12 的 inputs/stage_context.json 在响应 1、33、79 完整返回；inputs/critic_math.py 在响应 5、47、81 完整返回。该阶段第 27、77 响应是压缩。第一轮 A4 的 overview/stage_context 在响应 1/2、40/41、70 被再次读取，邻近第 39、68 响应压缩。压缩与重新读入口材料的时间顺序可以直接回查，尚未做“禁用压缩或换摘要”的受控实验。'))
body.append(table(['阶段','相同读取子命令 argv','次数','响应序号'],[
    [r['stage'],json.loads(r['query_argv']),int(r['distinct_tool_calls']),json.loads(r['response_sequences'])] for r in subqueries[:15]]))
body.append(p('该表比较子命令 argv，保留 sed 的范围和 grep 的模式，消除相同工作区的绝对/相对拼写。外围 Bash 和后续 head/tail 可变；完整列表在 repeated_read_subcommands.csv。整条 Bash 命令仅规范工作区拼写后比较，未找到相同组。'))
end()

section(4,'4. 长输出、输入增长与 12 次自动压缩')
body.append(image('context_input_history.png','九个原生会话的输入用量曲线。横轴为本阶段响应序号，红叉为计量在账的压缩响应。'))
comp=s['compaction_token_totals'];miss=comp['input_tokens']-comp['cached_input_tokens']
body.append(table(['项目','实际值'],[
    ['工具返回 UTF-8 字节总量',s['total_tool_output_utf8_bytes']],['工具调用参数 UTF-8 字节总量',s['total_tool_arguments_utf8_bytes']],
    ['单个返回最大字节数',max(r['max_single_tool_output_utf8_bytes'] for r in s['stages'])],
    ['最大响应输入 token',s['max_context_input']],['自动压缩次数',s['compactions']],
    ['压缩输入 / 命中输入 / 未命中输入',f"{comp['input_tokens']:,} / {comp['cached_input_tokens']:,} / {miss:,}"],
    ['压缩输出 / 总 token',f"{comp['output_tokens']:,} / {comp['total_tokens']:,}"],
    ['压缩占全部总 token',f"{comp['total_tokens']/39825585:.2%}"],
    ['压缩未命中输入占本次全部未命中输入',f"{miss/2108302:.2%}"]]))
body.append(p('12 次压缩本身消耗 987,495 token，占总 token 2.48%；其中未命中输入 949,318，占本次全部未命中输入 45.03%。压缩输入缓存命中率仅 1.36%。这说明压缩在未命中输入中占比较高；没有账户费率，不换算金额，也不将比例直接解释为费用比例。'))
body.append(table(['阶段 / 响应','工具','返回字节','解包 content 字节','下一响应输入增量*','原生 ordinal'],[
    [r['stage']+' / '+r['response_sequence'],r['tool'],int(r['output_utf8_bytes']),int(r['body_content_bytes']),
     int(r['first_next_input_delta']) if r['first_next_input_delta'] else None,int(r['ordinal'])]
    for r in sorted(tools,key=lambda r:-int(r['output_utf8_bytes']))[:12]]))
body.append(p('* 下一响应输入增量是同一批结果、历史、模型前一输出及压缩共同变化的实测差值；多个工具共享下一响应时不能各加一遍，不能把它归为单条输出的 token 数。前三个大返回是程序代码页：content 约 65,500 字节，带 JSON 包装后约 68,400 字节；分页不等于整份程序都已读取。'))
body.append(p('Bash 大输出有 12 次被明确标记 truncated，返回的是预览和完整文件路径；完整磁盘输出不等于全部进入模型。read_file 分页也有 next_line。原生记录的 fallback_token_limit_override=12000 是回传元数据中的上限，不是实际分词数。每条工具输出在 tool_outputs.jsonl 保留原文；tool_calls.csv 列出 output_utf8_bytes/body_stdout_bytes/body_content_bytes、history_sequence、下一响应和原生序号。822/834 条输出可用同窗口 sampled_through_sequence 明确关联到后续采样；其余跨窗口边界保留未确认，不补造精确 token 归属。'))
body.append(table(['阶段','压缩响应','前一输入','压缩输入','后一输入'],[
    [r['stage'],int(r['response_sequence']),int(r['previous_response_input_tokens']),int(r['compaction_input_tokens']),int(r['next_response_input_tokens'])]
    for r in rows('compaction_transitions')]))
end()

section(5,'5. 自测重复、case 扫描与交付后的探索证据')
body.append(p('实际可见 CLI 自测为 A12 8、A3 6、A4 7、A5 3，共 24 次。旧报告的 14 条 self_tests.csv 对应 A12/A3 保存的完整自测摘要；A4/A5 另外十次为结构检查，原表没有记录。这是本报告对“摘要份数”和“CLI 执行次数”的补充区分。读 self_test.py、import self_test、提到 self_test 的字符串都不计为自测执行。'))
body.append(table(['阶段','自测响应序号','CLI 角色','原生工具用时秒','打印 state','shell rc / 管道可能掩盖退出'],[
    [r['stage'],int(r['response_sequence']),r['self_test_role'],float(r['tool_wall_seconds']),json.loads(r['observed_states']),
     str(r['shell_returncode'])+' / '+('是' if r['pipeline_may_mask_exit']=='True' else '否')] for r in tests]))
body.append(p('对 14 份 A12/A3 自测，读取当时保存的 calls/*/input/submitted.py 源码快照集合，以及 index.json 的逐检查结果（仅排除 detail_file 路径和 message）。三组同时满足源码快照集合 hash 一致、逐检查结果 hash 一致：'))
body.append(table(['阶段','相同执行次数','再次执行次数','模型响应序号','工具 ordinal','自测目录'],[
    [r['stage'],r['identical_runs'],r['extra_runs'],r['response_sequences'],r['tool_ordinals'],r['directories']]
    for r in supp['identical_self_test_groups']]))
body.append(p('合计五次再次执行。第二轮 A3 的第 54 次响应测试之后确实修改过代码；该次与后续测试的源码/结果不同，未列为重复。第 59、64、72 次的源码快照及逐项结果一致，后两次工具执行合计约 128.7 秒。这个区分避免把改后必要测试算成重复。源码集合比较覆盖保存的 submitted.py，不声称所有外部依赖都完全相同。'))
for stage,first in [('outer_02/analysis',141),('outer_02/problems/p01/inner_01',59)]:
    later=[r for r in responses if r['stage']==stage and int(r['response_sequence'])>first]
    later_tools=[r for r in tools if r['stage']==stage and int(r['response_sequence'])>first]
    body.append(p(f"{stage}：第 {first} 响应已有一份 complete 自测，之后仍有 {len(later)} 条模型响应、{len(later_tools)} 个工具动作；后续相同快照/检查结果的自测见上表。尾段包含契约确认、报告撰写和错误修正，不能把这些操作全部认定为无效。"))
body.append(p('另可直接定位十条显式 range(1,49) 的 case 扫描命令，以及 case_work_commands.csv 中的数值/参考实验。这些大多打印统计、形状或少数字段；“执行覆盖所有 case”与“完整 case 内容全部进入上下文”分别统计。变量路径循环、临时 harness.run 内部 I/O 不能从服务器命令记录恢复出精确实际读取次数。'))
body.append(table(['阶段','响应序号','工具 ordinal','shell rc','命令开头'],[
    [r['stage'],int(r['response_sequence']),int(r['ordinal']),r['returncode'],r['command'][:180]] for r in rows('explicit_48_case_loops')]))
end()

section(6,'6. 查询错误与实际工具时间')
body.append(p('27 次 Bash 返回非零，占 766 次 Bash 的 3.52%。其中包含 grep 无匹配等探测结果，也有 FileNotFoundError、TypeError、KeyError、导入/语法错误，不能全部当作基础设施故障。另有 25 个返回的 stderr 含可识别异常类型，5 个 shell 最终 rc=0；后接 tail/echo 等命令可能掩盖前面失败，因此“shell 0”不足以证明所有内部检查通过。'))
diagnostics=rows('stderr_diagnostics')
body.append(table(['阶段 / 响应','工具 ordinal','异常类型','shell rc','stderr 摘要'],[
    [r['stage']+' / '+r['response_sequence'],int(r['ordinal']),json.loads(r['diagnostic_exception_types']),r['returncode'],r['stderr_excerpt'][-500:]]
    for r in diagnostics[:12]]))
body.append(p('可见的额外轮次包括：猜测不存在的 trace 文件名后改为枚举真实文件；猜测 JSON 字段后查看结构；手写检查脚本误用 load_prepared_case 的返回值后重新查看帮助源码。它们是原生工具链中的 Agent 查询行为，原报告“阶段交付成功”不表示每条内部 Bash 都成功。具体命令和错误输出可按 stage/ordinal 回查。'))
body.append(table(['阶段','阶段预算使用秒','原生工具区间并集秒','工具区间外阶段秒*'],[
    [r['stage'],float(r['stage_budget_used_seconds']),float(r['tool_interval_union_seconds']),float(r['outside_tool_intervals_seconds'])] for r in times]))
body.append(p('九阶段预算耗时累计 4166.240 秒；分别对每阶段的 DynamicToolCall 时间去重后，工具区间并集合计约 907.318 秒，剩余约 3258.922 秒位于工具区间外。后者包括模型生成、网络和编排，不能全称模型计算时间；阶段之间还有并行，以上累计也不能当总任务墙钟。A4 的大量 Bash 本身执行很快，多轮“看结果再决定下一步”的交互值得优先分析。'))
end()

section(7,'7. 可以下的结论与下一步优化入口')
body.append(p('证据支持的主要链条是：许多小步 Bash/代码/数据检查产生后续模型决策；长代码页和结构化材料进入历史，阶段多次自动压缩；压缩后重新读取入口文件、契约和实现；部分查询因为路径/接口假设错误而增加修正轮次；部分自测在源码快照及结果相同的情况下再次执行。'))
body.append(p('目前还不能量化各因素各自造成多少额外模型调用、证明某一时刻信息已足够，或把完整尾段判断为无效。尤其未测“停止再次自测”“缩短入口材料”“压缩摘要保留接口”的受控对照。表里的相同结果、工具字节和时序是观测证据，不能直接换成可节省费用。'))
body.append('<ul>'+''.join('<li>'+escape(text)+'</li>' for text in [
    '优先核对压缩恢复摘要能否保留已确定的路径、接口返回形状、当前交付状态和测试结果，以减少进入新窗口后的再次发现。',
    '利用现有 overview、stage_context、prepared summary、candidates.json 提取需要的字段；把相邻的只读查询合并，减少每个小问题都再次请求模型。',
    '在交付源码稳定且现有测试结果已经可定位时明确收尾；改后复测与未变源码的再次验证分别记录，先以已验证的三组自测为小范围分析对象。',
    '修正提示中的真实接口与测试结果字段示例，优先处理已出现的路径、schema 和返回值误用；保留原方法、固定 case/critic 和自测契约。'])+'</ul>')
body.append(p('本次只产生离线报告和数据，没有修改运行时代码或启动模型/GPU 测试。上述优化入口未实施，也未替代唯一规范中的待定方法决议。'))
end()

section(8,'8. 逐响应离线表、数据字典与验证')
body.append(p('下表覆盖 744 条模型响应，可以按阶段、响应 UUID、序号或工具名筛选。response_operations.csv 与 tool_calls.csv 通过 response_id 连接；tool_outputs.jsonl 通过 stage+call_id 连接。native_file 和 ordinal 定位服务器原文；没有只凭响应总数推断具体行为。'))
body.append('<label>筛选逐响应表：<input id="filter" placeholder="例如 outer_02/analysis、compaction 或响应 UUID"></label>')
body.append('<div class="table"><table id="responses"><thead><tr>'+''.join('<th>'+escape(x)+'</th>' for x in ['阶段','响应序号 / UUID','类型','输入 / 输出 token','工具动作','Bash / read_file','静态读引用 / 自测','该批工具输出字节','本响应前回传输出字节'])+'</tr></thead><tbody>')
for r in responses:
    body.append('<tr>'+''.join('<td>'+escape(str(x))+'</td>' for x in [r['stage'],r['response_sequence']+' / '+r['response_id'],r['response_kind'],r['input_tokens']+' / '+r['output_tokens'],r['tool_names'],r['bash_count']+' / '+r['direct_read_file_count'],r['explicit_read_references']+' / '+r['self_test_invocations'],r['tool_output_utf8_bytes_generated'],r['preceding_tool_output_bytes_before_response']])+'</tr>')
body.append('</tbody></table></div>')
names=sorted(path.stem for path in HERE.glob('*.csv'))
body.append('<p>'+link('codex_tool_forensics_bundle.zip','报告与全部数据 ZIP')+' · '+link('summary.json','主统计与方法口径')+' · '+link('supplemental_summary.json','快照核对结果')+' · '+link('verification.json','独立核对结果')+' · '+link('checksums.json','文件 SHA256')+'</p>')
body.append('<div class="table"><table><thead><tr><th>数据文件</th><th>行数</th></tr></thead><tbody>'+''.join('<tr><td>'+link(name+'.csv')+'</td><td>'+str(len(rows(name)))+'</td></tr>' for name in names)+'</tbody></table></div>')
body.append(p('tool_outputs.jsonl 保存 834 条原生工具返回文本。source_checksums.json 绑定九份原生会话及原统计；supplemental_source_checksums.json 绑定自测索引和源码快照。只输出工具操作、工具返回及计量元数据，压缩摘要只保留长度/hash，不展开其正文。原报告和实验工件未覆盖。'))
body.append(p('计量按项目唯一规范 §1.4。输入 token 包含 cached_input_tokens；reasoning 已包含在输出。文件读取静态引用、确认完整返回、重复子命令、CLI 自测、逐工具输出字节分别有清晰口径；不得把它们混成真实文件系统读取次数或精确逐工具 token。'))
end()

css='''body{margin:0;background:#edf1f4;color:#193247;font:15px/1.7 system-ui,"Microsoft YaHei",sans-serif}main{max-width:1440px;margin:22px auto;background:white;padding:34px 40px;border:1px solid #dce4eb}h1{font-size:29px;line-height:1.3}h2{font-size:22px;margin-top:32px;border-bottom:2px solid #dce4eb;padding-bottom:6px}p{margin:13px 0}.lead{padding:15px 18px;background:#eef5f9;border-left:4px solid #326785}nav{display:flex;gap:12px;flex-wrap:wrap;margin:20px 0}a{color:#256286}.table{overflow:auto;max-height:900px;margin:16px 0}table{border-collapse:collapse;width:100%;font-size:12px;font-variant-numeric:tabular-nums}th,td{border:1px solid #dce4eb;padding:8px;text-align:left;vertical-align:top;overflow-wrap:anywhere}th{background:#eef3f6;position:sticky;top:0}tr:nth-child(even){background:#fafcfd}figure{margin:20px 0}img{width:100%;height:auto}figcaption,.meta{font-size:13px;color:#526978}input{padding:9px;width:min(650px,90%);font:inherit;border:1px solid #a4b7c5}li{margin:8px 0}@media print{body{background:white}main{border:0;margin:0;padding:8mm}nav,label{display:none}.table{max-height:none;overflow:visible}table{font-size:8px}tr,figure{break-inside:avoid}h2{break-after:avoid}}'''
nav='<nav>'+''.join('<a href="#'+anchor+'">'+escape(title)+'</a>' for anchor,title in sections)+'</nav>'
script='''document.getElementById('filter').addEventListener('input',function(){const value=this.value.toLowerCase();document.querySelectorAll('#responses tbody tr').forEach(row=>{row.hidden=!row.textContent.toLowerCase().includes(value);});});'''
html='<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Codex 内部工具与模型多轮调用取证报告</title><style>'+css+'</style></head><body><main><h1>Codex 内部工具与模型多轮调用取证报告</h1><div class="meta">task_12 开门 B1 · 最终成功 contractfix 运行 · 九份原生 JSONL 的只读离线分析</div>'+nav+''.join(body)+'<script>'+script+'</script></main></body></html>'
(HERE/'report.html').write_text(html)
print(json.dumps(dict(report=str(HERE/'report.html'),bytes=len(html.encode()),csv_tables=len(names),response_rows=len(responses)),ensure_ascii=False))

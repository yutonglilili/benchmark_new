"""Render a reviewable Chinese report from CAP-X raw run evidence."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from analyze_capx_matched_ab import analyze
from analyze_capx_timing import analyze as timing_analyze


def report(root):
    data=analyze(root);timing=timing_analyze(root)
    (root/'analysis.json').write_text(json.dumps(data,indent=2))
    (root/'task_timing.json').write_text(json.dumps(timing,indent=2))
    groups=data['groups'];complete=all(len(g['finished_jobs'])==8 and len(g['task_summary'])==8 and all(j['returncode']==0 for j in g['finished_jobs']) for g in groups.values())
    a,b=groups['medium_8192'],groups['medium_6144']
    def fmt(x):return f'{x:.1f}' if isinstance(x,(int,float)) else '未结束'
    rows=['# CAP-X medium8192 / medium6144 '+('最终分析' if complete else '阶段分析'),'',
          '本报告由原始请求、任务结果、模型池日志及监控快照生成。'+('16 个任务实例均已产生终态结果。' if complete else '实验仍在运行，未结束任务不计为失败。'),'',
          '## 实验设置','',
          '- node1：8192 使用 GPU 0/1，6144 使用 GPU 5/6，每卡 4 个固定任务 worker；两组相同 8 个任务、evaluation seed 9。',
          '- 两组各独占 3 个 Qwen3.8-27B-FP8/MTP3 副本；模型池每副本 8 个请求、每组 24 个请求上限。',
          '- medium reasoning；思考预算分别 8192/6144；响应上限均 20480、上下文 131072、候选和合成请求超时 400 秒。',
          '- CAP-X 保留 9 候选、合成、多轮反馈；单次任务尝试 1500 秒、最多 3 次尝试。采样温度统一为 1.0 以对齐 Aspire，区别于 CAP-X 原生候选温度梯度。',
          '- 日志 temp=0.1…0.9 仍是原生候选标签；实际温度由本次 CAPX_HARNESS_TEMPERATURE=1.0 覆盖，可在 Harness 会话 request/options 事件中核对。',
          '- 感知服务全部在 node1。Aspire 同时运行；评测卡显存指标包含其他进程。启动代码哈希保存于 code_hashes.json。','',
          '## 1. 配对结果','',
          '| 配置 | 结束任务 | 成功数 | 已有结果平均奖励 | 曾任务超时的任务数 | 超时后重试次数 |',
          '|---|---:|---:|---:|---:|---:|']
    for name,g in groups.items():
        ts=g['task_summary'];retry=g['task_logs']
        rows.append(f"| {name} | {len(g['finished_jobs'])}/8 | {sum(t['success'] for t in ts)} | {sum(t['reward'] for t in ts)/len(ts) if ts else 0:.3f} | {sum(bool(t['trial_retry_attempts']) or t['terminal_trial_timeout'] for t in retry)} | {sum(len(t['trial_retry_attempts']) for t in retry)} |")
    rows+=['','| 任务 | 8192 成功 | 6144 成功 | 8192 总进程秒 | 6144 总进程秒 | 8192/6144 尝试次数 |','|---|---:|---:|---:|---:|---:|']
    for pair in data['paired_tasks']:
        x,y=pair['medium8192'],pair['medium6144']
        rows.append(f"| {pair['task']} | {x['success']} | {y['success']} | {fmt(x['process_seconds'])} | {fmt(y['process_seconds'])} | {x['trials'][0]['attempts']}/{y['trials'][0]['attempts']} |")
    rows+=['','成功以 benchmark_results.json 的 task_completed/奖励为准，不以模型自称完成、进程返回码或请求 ok=True 为准。每任务仅一个 seed，未控制模型采样随机性，不能把单例差异解释为稳定的预算收益。','',
          '## 2. 三副本模型池压力','',
          '| 配置 | 完整请求审计数 | 完整审计中的错误 | 非正常请求流释放 | 调用 P50/P95/最大秒 | 排队 P95/最大秒 | 采样峰值并发/排队 |',
          '|---|---:|---:|---:|---|---|---|']
    for name,g in groups.items():
        lat=g['api_including_queue_seconds'];q=g['admitted_queue_seconds']
        rows.append(f"| {name} | {g['invocation_seconds']['n']} | {len(g['errors'])} | {len(g['noncompleted_pool_releases'])} | {lat['p50']:.1f}/{lat['p95']:.1f}/{lat['maximum']:.1f} | {q['p95']:.1f}/{q['maximum']:.1f} | {g['peak_sampled_active']}/{g['peak_sampled_pending']} |")
    rows+=['','调用时间包含模型池排队；表中时延主要基于完整请求审计，不能掩盖取消或尚未结束的请求。非正常释放另列于 analysis.json。任务级超时发生时可能中断合成请求，且候选线程等待和视频归档会延长实际退出时间。','']
    for name,g in groups.items():
        peak=g['model_sampled_peaks']
        rows.append(f"- {name}：vLLM 采样等待峰值 {peak.get('vllm:num_requests_waiting',0):.0f}，KV cache 采样峰值 {100*peak.get('vllm:kv_cache_usage_perc',0):.1f}%，抢占计数峰值 {peak.get('vllm:num_preemptions_total',0):.0f}；输出结束标记 {g['finish_kinds']}。")
    gpu_peak={};gpu_free={}
    for line in (root/'monitor.jsonl').read_text().splitlines():
        try:snapshot=json.loads(line)
        except ValueError:continue
        for line in snapshot.get('gpu','').splitlines():
            gpu,used,free,_=map(int,line.split(','))
            if gpu in [0,1,5,6]:
                gpu_peak[gpu]=max(gpu_peak.get(gpu,0),used)
                gpu_free[gpu]=min(gpu_free.get(gpu,free),free)
    rows.append(f"- node1 评测卡总显存占用采样峰值（MiB）：{gpu_peak}；剩余显存采样最低值（MiB）：{gpu_free}。这包含并行 Aspire 等进程，不是 CAP-X 独占占用。")
    rows+=['','观察到上限触发和排队，未观察到持续积压。模型池排队与模型服务自身排队是两层。此次固定 8 个任务完成后不补位，后半程负载下降；这些结果不等于持续 8 任务满负载验收。无低并发对照，不能证明或排除压力导致的质量变化。','',
          '## 3. 耗时拆分','',
          '| 配置/任务 | 总进程秒 | 评测累计秒 | Harness 等待墙钟秒 | 工具执行墙钟秒 | 启动及收尾差额秒 |',
          '|---|---:|---:|---:|---:|---:|']
    for name,g in groups.items():
        for t in sorted(g['task_summary'],key=lambda x:x['task']):
            tm=timing['groups'][name]['tasks'][t['task']]
            rows.append(f"| {name}/{t['task']} | {fmt(t['process_seconds'])} | {t['trial_seconds']:.1f} | {tm['harness_turn_wall_union_seconds']:.1f} | {tm['tool_wall_union_seconds']:.1f} | {t['startup_and_teardown_seconds']:.1f} |")
    rows+=['','Harness 时间按唯一任务指令归属会话，再合并 user/message 至 turn/end 时间区间，避免九路候选重复相加；中断会话使用实际模型池非正常释放时间作结束界。包含所有尝试。工具时间包括感知、规划和仿真；两者之外还有 SDK 启动、环境重置、摄像头预热、框架和媒体开销，不能把差额全视为仿真或推理。完整方法及未匹配清单见 task_timing.json。Token 统计不包含中断后未报告的 usage；服务未单独报告 thinking token 数。','',
          '## 4. 输出质量与失败类型','']
    for name,g in groups.items():
        ts=g['task_summary']
        false_finish=[t['task'] for t in ts if not t['success'] and any(v['num_finishes'] for v in t['trials'])]
        guard=[t['task'] for t in ts if t['success'] and t['termination_guard_seen']]
        syntax=sum(len(t['final_code_syntax_errors']) for t in ts)
        rows.append(f"- {name}：已落盘 code.py 的语法错误数 {syntax}；未成功却选择 FINISH 的任务 {false_finish}；成功后继续运动而触发终止保护的任务 {guard}。")
    rows+=['','语法检查只覆盖落盘执行代码，不代表每个候选代码都正确。运动规划失败、抓取后未保持物体、错误的完成判断与模型请求错误分别统计；最终成功不掩盖过程中出现的 API/执行异常。详细异常及工具失败码见 analysis.json。','',
          '## 5. 正式评测可行性','',
          '资源上，本次 2 GPU × 4 worker、3 Qwen 的配置可运行。正式启动前应保持每副本 8 请求限流并重新检查空闲显存。性能风险主要是多轮生成、合成及机器人操作累计导致的任务超时和重复尝试；单纯增加模型副本不一定消除这些问题。','']
    if complete:
        rows+=['以下仅将本次任务组合按比例复制到 24 任务 × 8 seed = 192 实例，每配置仍为 8 个 worker；不是对不同任务/seed 的可靠工期承诺。动态队列估算假设单任务耗时不因持续满载而变化，因而偏乐观。','',
               '| 配置 | 本轮最长进程分钟 | 总 worker 小时 | 理想动态队列 192 实例小时 | 按本批整批重复 24 次小时 |','|---|---:|---:|---:|---:|']
        for name,g in groups.items():
            times=[t['process_seconds'] for t in g['task_summary']]
            rows.append(f"| {name} | {max(times)/60:.1f} | {sum(times)/3600:.2f} | {sum(times)*3/3600:.2f} | {max(times)*24/3600:.2f} |")
        sa=sum(t['success'] for t in a['task_summary']);sb=sum(t['success'] for t in b['task_summary'])
        rows+=['',f'本轮成功数为 8192={sa}/8，6144={sb}/8。'+('优先将 8192 作为下一阶段候选，但需要更多配对 seed 验证。' if sa>sb else '两组选择需结合逐任务成功和耗时，不只看请求平均时延。')]
    else:
        rows+=['任务尚未全部结束，暂不输出最终配置选择或完整工期估算。']
    rows+=['','建议正式评测前保持当前协议不变，先验证带任务补位的持续满负载；按任务×seed 对齐，分别记录请求超时、任务尝试超时和策略失败。1500 秒 × 3 次只是尝试预算，视频收尾、线程排空和重置会使进程超过 75 分钟。不要把更短请求超时或减少候选数当成无协议影响的优化。','',
          '## 原始证据','',
          '- plan.json / launches.json / code_hashes.json：部署、参数、进程及代码快照。',
          '- status.json / monitor.jsonl：30 秒快照；模型侧指标在本轮运行中加入，峰值仅为已采样峰值。',
          '- pool.events.jsonl：模型路由、请求名额、排队、释放。',
          '- medium_*/harness/：逐请求事件、输出及 usage；缺少 response 的中断会话也保留。',
          '- medium_*/results/：逐任务日志、benchmark_results.json、代码、工具轨迹及视频。',
          '- analysis.json / task_timing.json：可复算汇总与时间归属。','']
    (root/'REPORT.md').write_text('\n'.join(rows))
    return complete


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root',type=Path);a=p.parse_args()
    print('complete' if report(a.root) else 'interim')

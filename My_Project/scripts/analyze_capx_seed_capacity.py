"""Analyze paired capacity runs, retaining individual code and model request timings."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import re
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.analyze_capx_matched_ab import stats
from scripts.analyze_capx_timing import union_seconds


def read(path, default=None):
    try:return json.loads(path.read_text())
    except (OSError,ValueError):return default


def lines(path):
    if not path.exists():return []
    out=[]
    for line in path.read_text(errors='replace').splitlines():
        try:out.append(json.loads(line))
        except ValueError:pass
    return out


def prometheus(text):
    result=Counter()
    if not isinstance(text,str):return result
    for line in text.splitlines():
        if line.startswith('#') or not line:continue
        match=re.match(r'([^\s{]+)(?:\{.*\})?\s+(\S+)',line)
        if match and '_bucket' not in match[1]:
            result[match[1]]+=float(match[2])
    return result


def csvfile(path, rows):
    if not rows:return
    keys=list(dict.fromkeys(k for row in rows for k in row))
    with path.open('w') as f:
        writer=csv.DictWriter(f,fieldnames=keys);writer.writeheader();writer.writerows(rows)


def analyze(root):
    plan=read(root/'plan.json'); baseline=read(root/'vllm_baseline.json')['endpoints']
    releases={e['lease_id']:e for e in lines(root/'pool.events.jsonl') if e['event']=='release'}
    admissions=[e for e in lines(root/'pool.events.jsonl') if e['event']=='acquire']
    snapshots=lines(root/'monitor.jsonl');latest=read(root/'status.json',{})
    groups={};all_codes=[];all_requests=[]
    for g in plan['groups']:
        name=g['name'];folder=root/name;seeds=[];requests=[];codes=[]
        jobs=[row for f in folder.glob('slot_*.json') for row in read(f,[])]
        for seed in plan['seeds']:
            events=lines(folder/'timing'/f'seed_{seed}'/'execution.jsonl')
            attempts=[e for e in events if e['event']=='attempt_start']
            byattempt={e['attempt']:i+1 for i,e in enumerate(attempts)}
            counts=[sum(e['event']=='regenerate' and e['attempt']==a['attempt'] for e in events) for a in attempts]
            starts={(e['attempt'],e['index']):e for e in events if e['event']=='code_start'}
            seedcodes=[]
            for e in events:
                if e['event']!='code_end':continue
                begin=starts[(e['attempt'],e['index'])]
                row=dict(group=name,seed=seed,attempt=byattempt[e['attempt']],block=e['index'],
                         generation=e['generation'],started=begin['time'],ended=e['time'],seconds=e['duration_s'],
                         reward=e.get('reward'),completed=e.get('task_completed'),sandbox_rc=e.get('sandbox_rc'),
                         exception=e.get('exception'),path=begin['path'])
                seedcodes.append(row);codes.append(row)
            qintervals=[];modelintervals=[];callintervals=[];seedrequests=[]
            for session in sorted((folder/'harness'/f'seed_{seed}').glob('capx-*')):
                ev=lines(session/'response.events.jsonl');response=read(session/'response.json')
                route=[e for e in ev if e.get('type')=='pool_route']
                start=[e['event']['time']/1000 for e in ev if e.get('type')=='event' and e['event']['type']=='user/message']
                end=[e['event']['time']/1000 for e in ev if e.get('type')=='event' and e['event']['type']=='turn/end']
                r=route[0] if route else {};release=releases.get(r.get('lease_id'),{})
                if not end and release:end=[release['time']]
                if start and end:callintervals.append((start[0],max(end)))
                acq=next((a for a in admissions if a['lease_id']==r.get('lease_id')),None)
                if acq:
                    qintervals.append((acq['time']-acq['queue_seconds'],acq['time']))
                    if release:modelintervals.append((acq['time'],release['time']))
                api=(response or {}).get('api_calls',[])
                row=dict(group=name,seed=seed,session=session.name,started=start[0] if start else None,
                         ended=max(end) if end else None,backend=r.get('base_url'),
                         pool_queue_s=r.get('queue_seconds'),
                         lease_held_s=release['time']-acq['time'] if acq and release else None,
                         api_s=sum(c['seconds'] for c in api) if api else None,
                         harness_duration_s=(response or {}).get('duration_ms', 0)/1000 if response else None,
                         finish_kinds=','.join(str(c.get('finish', {}).get('kind')) for c in api),
                         input_tokens=(response or {}).get('usage', {}).get('input_tokens'),
                         output_tokens=(response or {}).get('usage', {}).get('output_tokens'),
                         status=release.get('status'),is_error=(response or {}).get('is_error'),
                         terminal_reason=(response or {}).get('terminal_reason'),response_present=bool(response))
                row['attempt']=sum(a['time']<=row['started'] for a in attempts) if row['started'] else None
                row['api_excluding_pool_wait_s'] = (row['api_s'] - row['pool_queue_s']
                    if row['api_s'] is not None and row['pool_queue_s'] is not None else None)
                if response and response.get('is_error'):
                    row['error_detail'] = str(response.get('result', ''))[:1000]
                seedrequests.append(row);requests.append(row)
            resultpaths=list((folder/'results'/plan['tasks'][0]['task_id']).glob(f'*/seed_{seed}/benchmark_results.json'))
            final=None
            if resultpaths:
                data=read(resultpaths[0]);final=data['tasks'][plan['tasks'][0]['task_id']]['trials'][0]
            job=next((j for j in jobs if j['seed']==seed),None)
            seeds.append(dict(seed=seed,job=job,result=final,regenerations_by_attempt=counts,
                              infrastructure_error=bool(job and job.get('returncode')),
                              code_execution_seconds=[round(r['seconds'],3) for r in seedcodes],
                              code_execution_sum_s=sum(r['seconds'] for r in seedcodes),
                              harness_wall_union_s=union_seconds(callintervals),
                              pool_queue_wall_union_s=union_seconds(qintervals),
                              admitted_request_wall_union_s=union_seconds(modelintervals),
                              model_request_count=len(seedrequests),
                             pool_queue_stats=stats([r['pool_queue_s'] for r in seedrequests if r['pool_queue_s'] is not None]),
                              service_wall_stats=stats([r['api_excluding_pool_wait_s'] for r in seedrequests if r['api_excluding_pool_wait_s'] is not None]),
                              attempts=[dict(attempt=i+1,regenerations=counts[i],
                                  codes=[dict(block=r['block'],generation=r['generation'],seconds=r['seconds']) for r in seedcodes if r['attempt']==i+1]) for i in range(len(attempts))]))
        final_metrics=read(folder/'vllm_final.json',read(root/'vllm_final.json',{'endpoints':latest.get('full_vllm_metrics',{})}))['endpoints']
        deltas=Counter();endpoint_deltas={}
        for e in g['endpoints']:
            before=prometheus(baseline[e]);after=prometheus(final_metrics.get(e,''))
            delta={k:v-before.get(k,0) for k,v in after.items() if k.endswith(('_sum','_count','_total'))}
            endpoint_deltas[e]=delta;deltas.update(delta)
        stages={}
        for stage in ['queue','inference','prefill','decode']:
            key=f'vllm:request_{stage}_time_seconds';total=deltas[key+'_sum'];count=deltas[key+'_count']
            stages[stage]=dict(total_seconds=total,requests=count,mean_seconds=total/count if count else None)
        ps=[s.get('pool',{}).get('pools',{}).get(name) for s in snapshots];ps=[s for s in ps if s]
        release_counts=Counter(r['status'] for r in requests)
        completion=read(folder/'completion.json')
        complete=(len(jobs)==8 and completion is not None
                  and all(s['result'] is not None or s['infrastructure_error'] for s in seeds))
        groups[name]=dict(seeds=seeds,complete=complete,finished_jobs=len(jobs),
                         successes=sum(bool(s['result'] and s['result']['task_completed']) for s in seeds),
                         benchmark_results=sum(s['result'] is not None for s in seeds),
                         infrastructure_failures=sum(s['infrastructure_error'] for s in seeds),
                         completion=completion,requests=len(requests),release_counts=dict(release_counts),
                         pool_queue_stats=stats([r['pool_queue_s'] for r in requests if r['pool_queue_s'] is not None]),
                         api_stats=stats([r['api_s'] for r in requests if r['api_s'] is not None]),
                         service_wall_stats=stats([r['api_excluding_pool_wait_s'] for r in requests if r['api_excluding_pool_wait_s'] is not None]),
                         request_errors=[r for r in requests if r['is_error']],
                         failed_before_admission=[r for r in requests if r['is_error'] and r['backend'] is None],
                         lease_held_stats=stats([r['lease_held_s'] for r in requests if r['lease_held_s'] is not None]),
                         code_execution_stats=stats([r['seconds'] for r in codes]),
                         total_regenerations=sum(sum(s['regenerations_by_attempt']) for s in seeds),
                         peak_active=max([sum(b['active'] for b in s['backends']) for s in ps] or [0]),
                         peak_pending=max([s['pending'] for s in ps] or [0]),
                         server_stages=stages,vllm_deltas=dict(deltas),endpoint_deltas=endpoint_deltas)
        all_codes+=codes;all_requests+=requests
    result=dict(time=time.time(),groups=groups,complete=all(g['complete'] for g in groups.values()),notes=[
        'Code durations wrap env.step, including perception/planning/simulator and sandbox overhead; first generation is not a regeneration.',
        'Harness pool queue is per-request measured admission delay. Lease-held time includes remote queue, inference, transport and stream teardown, not pure GPU time.',
        'vLLM queue/inference/prefill/decode are server histogram counter deltas on dedicated endpoints. Request-phase elapsed times overlap across requests; sums are not batch wall time or GPU compute-only time.',
        'Per-seed wall intervals are unioned across concurrent candidates. Queue and admitted intervals can overlap and must not be summed as a partition.',
        'Interrupted requests and requests without response audits remain listed. vLLM histogram coverage must be checked against admitted/released requests.',
        'Each group runs eight workers on one simulator GPU; same task, seeds 9–16, medium8192; only replica count and placement differ.'])
    (root/'analysis.json').write_text(json.dumps(result,indent=2))
    csvfile(root/'code_execution_times.csv',all_codes);csvfile(root/'qwen_request_times.csv',all_requests)
    return result


def report(root,d):
    text=['# CAP-X 单卡 8 seed：1 Qwen / 2 Qwen 对照','',
          '状态：'+('全部结束' if d['complete'] else '进行中，以下仅为当前已落盘数据'),' ',
          '任务：打开抽屉 task_21_open_drawerA1；seed 9–16；medium8192。GPU 2 配 1 Qwen，GPU 0 配 2 Qwen，每卡 8 worker 同时启动。',
          '每个副本最多 8 个并发请求；9 候选 + 合成；400 秒请求超时；每次任务尝试 1500 秒，超时最多重试 2 次。','',
          '| 配置 | 完成实例 | 成功 | 整组分钟 | 实际重写总数 | 排队 P50/P95/最大秒 |',
          '|---|---:|---:|---:|---:|---|']
    for name,g in d['groups'].items():
        q=g['pool_queue_stats'];duration=g['completion']['seconds']/60 if g['completion'] else None
        duration_text=f'{duration:.2f}' if duration else '未结束'
        text.append(f"| {name} | {g['finished_jobs']}/8 | {g['successes']}/8 | {duration_text} | {g['total_regenerations']} | {q.get('p50',0):.1f}/{q.get('p95',0):.1f}/{q.get('maximum',0):.1f} |")
    if d['complete']:
        a,b=d['groups']['qwen_1'],d['groups']['qwen_2']
        complete_calls=[g['release_counts'].get('completed',0) for g in [a,b]]
        errors=[len(g['request_errors']) for g in [a,b]]
        missing=[g['requests']-complete_calls[i]-errors[i] for i,g in enumerate([a,b])]
        stream_errors=[g['release_counts'].get('stream_error',0) for g in [a,b]]
        bad_seeds=', '.join(str(s['seed']) for s in a['seeds'] if s['infrastructure_error'])
        text+=['','## 最终结论','',
               f"两组最终成功率分别为 {a['successes']}/8 与 {b['successes']}/8（允许任务超时后重试，最多 3 次尝试）。2 Qwen 的整组耗时少 {(a['completion']['seconds']-b['completion']['seconds'])/60:.2f} 分钟。",
               f"请求级错误为 {len(a['request_errors'])} 与 {len(b['request_errors'])} 次。1 Qwen 中 {len(a['failed_before_admission'])} 次在入池前约 300 秒超时，另 {len(a['request_errors'])-len(a['failed_before_admission'])} 次触发约 400 秒 Harness 上限。1 Qwen 异常退出、没有正常 benchmark 结果的 seed：{bad_seeds or '无'}。其余候选请求失败并不一定终止整个 seed。",
               '约 300 秒的超时与当前 Node/Undici 默认响应头等待上限吻合；这是依据本地实现与事件时序作出的诊断，底层 socket 错误栈未暴露，见 timeout_diagnosis.json。本轮没有修改运行参数或异常处理来绕过问题。',
               '2 Qwen 减少了模型池排队并避免本轮请求级超时，但本轮最终成功数相同，总耗时主要受长任务及多次尝试影响。8 个 seed 的模型采样未固定，不能据此认定两种部署的策略质量相同或扩容能稳定提升成功率。',
               '', '| 逐请求/执行统计 | 1 Qwen | 2 Qwen |','|---|---:|---:|']
        for label,fn in [
            ('模型池等待平均秒',lambda g:g['pool_queue_stats']['mean']),
            ('vLLM 内部排队平均秒',lambda g:g['server_stages']['queue']['mean_seconds']),
            ('vLLM 推理平均秒',lambda g:g['server_stages']['inference']['mean_seconds']),
            ('其中 prefill 平均秒',lambda g:g['server_stages']['prefill']['mean_seconds']),
            ('其中 decode 平均秒',lambda g:g['server_stages']['decode']['mean_seconds']),
            ('实际执行代码段数',lambda g:g['code_execution_stats']['n']),
            ('代码段执行平均秒',lambda g:g['code_execution_stats']['mean']),
            ('累计 worker 小时',lambda g:sum(s['job']['seconds'] for s in g['seeds'])/3600)]:
            text.append(f'| {label} | {fn(a):.2f} | {fn(b):.2f} |')
        text+=['',f"推理阶段指标覆盖完整请求（1 Qwen {complete_calls[0]} 条、2 Qwen {complete_calls[1]} 条），不含取消后缺失的服务端耗时；模型池分位数覆盖已入池请求，未入池超时另列。并发请求的阶段时间有重叠，不能直接相加作为整组总耗时。",
               f"完整响应 {complete_calls[0]}/{complete_calls[1]} 条，错误响应 {errors[0]}/{errors[1]} 条，任务超时相关缺失完整响应 {missing[0]}/{missing[1]} 条，共覆盖全部 {a['requests']}/{b['requests']} 个 Harness 会话。流中断 {stream_errors[0]}/{stream_errors[1]} 次，其中部分也属于上述 400 秒请求超时，不能重复计数。",
               '', '## 配对 seed 结果','',
               '| seed | 1 Qwen 结果 | 分钟 | 每次尝试重写数 | 2 Qwen 结果 | 分钟 | 每次尝试重写数 |',
               '|---|---|---:|---|---|---:|---|']
        for x,y in zip(a['seeds'],b['seeds']):
            def state(s):return '请求错误退出' if s['infrastructure_error'] else '成功' if s['result']['task_completed'] else '失败'
            text.append(f"| {x['seed']} | {state(x)} | {x['job']['seconds']/60:.2f} | {' / '.join(map(str,x['regenerations_by_attempt']))} | {state(y)} | {y['job']['seconds']/60:.2f} | {' / '.join(map(str,y['regenerations_by_attempt']))} |")
    for name,g in d['groups'].items():
        text+=['',f'## {name} 逐 seed 实际结果','',
               '| seed | 最终成功 | 总进程秒 | 每次尝试重写次数 | 代码执行累计秒 | Harness 等待墙钟秒 |',
               '|---|---:|---:|---|---:|---:|']
        for s in g['seeds']:
            state=s['result']['task_completed'] if s['result'] else '基础设施错误退出' if s['infrastructure_error'] else '未结束'
            text.append(f"| {s['seed']} | {state} | {round(s['job']['seconds'],1) if s['job'] and 'seconds' in s['job'] else '未结束'} | {' / '.join(map(str,s['regenerations_by_attempt']))} | {s['code_execution_sum_s']:.1f} | {s['harness_wall_union_s']:.1f} |")
        text+=['','### 逐次代码执行秒数','', '各行按执行顺序列出；首次代码为第 1 段，重写不含首次生成。','']
        for s in g['seeds']:
            for a in s['attempts']:
                text.append(f"- seed {s['seed']}，尝试 {a['attempt']}："+'，'.join(f"代码 {c['block']}：{c['seconds']:.2f}s" for c in a['codes']))
        text+=['','### 模型等待和推理','',f"模型池采样峰值：同时在途 {g['peak_active']}，排队 {g['peak_pending']}。请求释放：{g['release_counts']}。",'',
               '| 服务端阶段 | 记录请求数 | 请求阶段累计秒 | 每请求平均秒 |','|---|---:|---:|---:|']
        for stage,s in g['server_stages'].items():
            text.append(f"| {stage} | {s['requests']:.0f} | {s['total_seconds']:.2f} | {s['mean_seconds'] if s['mean_seconds'] is not None else '无数据'} |")
        text+=['',f"完整 benchmark 结果 {g['benchmark_results']}/8；基础设施错误退出 {g['infrastructure_failures']}/8。表中成功/8 是整次部署尝试的成功比例，不能将基础设施错误等同于模型策略失败。",
               f"已保存错误请求 {len(g['request_errors'])} 个，其中未取得模型池名额 {len(g['failed_before_admission'])} 个；排队分位数仅覆盖已取得名额的请求，未入池超时另列，不能忽略。"]
    text+=['','## 计时口径与原始证据','',
           '模型池排队与 vLLM 内部 queue 分开记录。inference 为服务端 RUNNING 阶段，prefill/decode 为其子阶段；均不是独占 GPU 算力耗时。多请求并行，累计阶段耗时不能当作整组墙钟耗时。',
           '逐 seed 的 Harness 时间对并行请求取区间并集，包含排队、推理和 Harness 开销。每段代码执行时间包含感知、规划、机器人执行及沙箱开销。',
           '服务端阶段只能按副本/组得到准确计数差值，当前接口无法把精确 prefill/decode 时间逐条映射到 seed。逐请求表单独提供排队、API 总时间和取得名额后的耗时。',
           '两组请求的输入、输出长度和执行轨迹不同，平均推理时间不是等长请求的吞吐基准。1500 秒为尝试预算，超时后的候选线程排空、环境重置和视频归档可能延长总进程耗时。',
           '- [逐次代码执行 CSV](code_execution_times.csv)', '- [逐请求等待与调用 CSV](qwen_request_times.csv)',
           '- [完整汇总 JSON](analysis.json)', '- plan.json、code_hashes.json、vllm_baseline.json、monitor.jsonl、pool.events.jsonl 记录参数和原始证据。']
    if (root/'completion_audit.json').exists():
        text+=['- [最终一致性核验](completion_audit.json)', '- [GPU 资源及 worker 退出核验](final_resource_audit.json)']
    (root/'REPORT.md').write_text('\n'.join(text)+'\n')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root',type=Path);a=p.parse_args()
    d=analyze(a.root);report(a.root,d)
    for name,g in d['groups'].items():print(name,{k:g[k] for k in ['finished_jobs','successes','requests','total_regenerations','release_counts','peak_active','peak_pending','complete']})

"""Generate the task_12 analysis dataset from immutable receipts; no evaluation runs."""
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean, median, pstdev
from zoneinfo import ZoneInfo
import csv
import hashlib
import json
import math
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
RUN = BASE / 'run'
TASK = RUN / 'ours/tasks/task_12'
MON = BASE / 'monitoring'
REPO = Path('/home/lyt/benchmark_new/My_Project')
sys.path.insert(0, str(REPO))
from policies.ours.tool_pool.scoring_core import aggregate

sources = {}
tables = {}


def read(path):
    path = Path(path)
    raw = path.read_bytes()
    sources[str(path)] = hashlib.sha256(raw).hexdigest()
    return json.loads(raw)


def save(name, value):
    (HERE / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def csv_out(name, rows):
    tables[name] = rows
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with (HERE / (name + '.csv')).open('w', newline='', encoding='utf-8-sig') as stream:
        writer = csv.DictWriter(stream, fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value
                             for key, value in row.items()})


def distribution(values):
    values = sorted(values)
    if not values:
        return dict(n=0)
    def percentile(q):
        position = (len(values)-1)*q
        left = math.floor(position)
        right = math.ceil(position)
        return values[left] + (values[right]-values[left])*(position-left)
    return dict(n=len(values), sum=sum(values), mean=mean(values), median=median(values),
                min=values[0], p05=percentile(.05), p25=percentile(.25), p75=percentile(.75),
                p95=percentile(.95), max=values[-1], population_std=pstdev(values))


def wilson(successes, count):
    z = 1.959963984540054
    rate = successes/count
    centre = (rate+z*z/(2*count))/(1+z*z/count)
    radius = z*math.sqrt(rate*(1-rate)/count+z*z/(4*count*count))/(1+z*z/count)
    return [centre-radius, centre+radius]


def span_union(spans):
    result = []
    for start, end in sorted(spans):
        assert end >= start
        if result and start <= result[-1][1]:
            result[-1][1] = max(result[-1][1], end)
        else:
            result.append([start, end])
    return result


def local_time(value):
    return datetime.fromtimestamp(value, ZoneInfo('Asia/Shanghai')).isoformat(timespec='milliseconds')


acceptance = read(MON / 'final/validation_report.json')
timing = read(MON / 'final_stage_and_execution_timings.json')
tokens = read(MON / 'token_report_20261204_055258/stage_tokens_verified.json')
comparison = read(MON / 'aspire_token_comparison_20261203_220249Z/comparison.json')
source_audit = read(MON / 'final_evidence_audit_1796333290214017898.json')
lifecycle = read(MON / 'terminal_lifecycle_audit_1796332881350567103.json')
w0_comparison = read(MON / 'w0_timing_comparison.json')
run = read(RUN / 'run.json')
config = read(RUN / 'resolved.json')
final = read(TASK / 'final/report.json')
freeze = read(TASK / 'freeze.json')
assert run['status'] == 'complete' and run['returncode'] == 0 and final['stage'] == 'S20'
assert acceptance['all_required_checks'] and source_audit['all_checks'] and lifecycle['cleanup_verified']

programs = {freeze['initial']: dict(name='imported_Fix_W0', outer=0)}
for number in (1, 2):
    evidence = read(MON / f'outer{number:02d}_A4_frozen_programs.json')
    for key, value in evidence['programs'].items():
        programs[key] = dict(name=value['submission_name'], outer=number,
                             declared_tools=len(value['required_sites']), aliases=value['aliases'],
                             frozen_files=value['files_verified'], builder_verified=value['builder_verified'])
for key, value in programs.items():
    bundle = read(TASK / 'programs' / key / 'bundle.json')
    value['frozen_files'] = len(bundle['files'])
    value['code_path'] = bundle['code']
    value['declared_tools'] = len(read(TASK / 'programs' / key / 'registry.json')['required_tool_sites'])

problem_rows, case_rows, measurement_rows, candidate_rows, problem_details = [], [], [], [], []
top_versions = set()
for number, pid in ((1, 'p01'), (1, 'p02'), (2, 'p01')):
    root = TASK / f'outer_{number:02d}/problems' / pid
    state = read(root / 'problem_state.json')
    prepared = read(root / 'target_critic/prepared.json')
    frozen = read(root / 'target_critic/frozen_cases.json')
    receipt = read(root / 'inner_01/receipt.json')
    exit_state = read(root / 'search_exit.json')
    handoff = read(root / 'handoff.json')
    index = read(TASK / f'outer_{number:02d}/context-index/index.json')
    lookup = {(entry['execution_id'], entry['capture_id']): entry for entry in index['entries']}
    summary = prepared['summary']
    all_measurements = [read(path) for path in sorted((root / 'measurements').glob('*/*.json'))]
    assert len(all_measurements) == 144
    assert len(frozen['cases']) == 48 and len(receipt['new_versions']) == 3
    top = exit_state['top1']
    top_versions.add(top)
    assert list(handoff) == [top] and exit_state['error'] is None and not receipt['errors']
    problem_rows.append(dict(outer=number, problem=pid, Q=state['problem']['Q'], epoch=state['epoch_id'],
        case_count=summary['case_count'], source_executions=len({row['execution_id'] for row in frozen['cases']}),
        full_index_executions=len(index['source_identities']), full_index_contexts=len(index['entries']),
        operation_filtered_contexts=summary['diagnostics']['filtered_context_count'],
        attempted=summary['attempted'], isolated_calls=summary['diagnostics']['isolated_call_count'],
        prepare_seconds=summary['diagnostics']['elapsed_seconds'],
        isolated_wall_seconds=summary['diagnostics']['isolated_wall_seconds'],
        case_source_operations=state['target']['context_operations'], seed_coverage=summary['seed_coverage'],
        exclusions=summary['exclusion_counts'], new_candidates=len(receipt['new_versions']),
        inner_used=exit_state['inner_used'], stop_reason=exit_state['stop_reason'], top1=top,
        top1_score_q=handoff[top]['ranking']['score_q']))
    for case in frozen['cases']:
        entry = lookup[case['execution_id'], case['capture_id']]
        case_rows.append(dict(outer=number, problem=pid, Q=state['problem']['Q'],
            **case, context_operation=entry['operation']))
    for value in all_measurements:
        measurement_rows.append(dict(outer=number, problem=pid, **value))
    submission = read(TASK / f'stages/outer_{number:02d}/problems/{pid}/inner_01/sealed_submission/submit.json')
    for position, version in enumerate(receipt['new_versions']):
        rows = [row for row in all_measurements if row['version'] == version]
        scores = [row['score'] for row in rows if 'score' in row]
        assert len(scores) == 48
        candidate_rows.append(dict(outer=number, problem=pid, Q=state['problem']['Q'],
            candidate=submission['candidates'][position], version=version,
            rank=receipt['top'].index(version)+1, top1=version == top,
            score_q=aggregate(rows), mean_score=mean(scores), min_score=min(scores), max_score=max(scores),
            ready_true=sum(row.get('ready') is True for row in rows), ready_false=sum(row.get('ready') is False for row in rows),
            valid_cases=len(scores), errors=len(rows)-len(scores)))
    assert next(row['score_q'] for row in candidate_rows if row['version'] == top) == handoff[top]['ranking']['score_q']
    problem_details.append(dict(outer=number, problem=pid, definition=state['problem'], target=state['target'],
        critic=state['critic'], preparation_summary=summary, search_exit=exit_state,
        source_submission=state['source_submission']))

csv_out('problems', problem_rows)
csv_out('cases', case_rows)
csv_out('candidate_case_scores', measurement_rows)
csv_out('candidates', candidate_rows)
save('problem_definitions.json', problem_details)

trial_rows, generated_calls, public_counter = [], [], Counter()
records_by_id = {}
for path in sorted(Path(row['path']) for row in source_audit['records']):
    record = read(path)
    rid = record['execution_id']
    assert rid not in records_by_id and record['trusted_terminal'] and record['process_tree_stopped']
    records_by_id[rid] = record
    native = record['native_trial']
    assert native['execution_success'] and native['returncode'] == 0
    trace = read(Path(record['trace_ref']))
    monitor = read(Path(trace['monitor_ref']))
    response = read(path.with_name('native-response.json'))
    metrics = response['resident_metrics']
    preflight = monitor['tool_preflight']
    key = record['source_program_hash']
    phase = record['phase']
    cohort = 'W0' if phase == 'development' and key == freeze['initial'] else (
        f"outer_{programs[key]['outer']:02d}" if phase == 'development' else phase)
    row = dict(cohort=cohort, phase=phase, program=programs[key]['name'], program_hash=key,
        seed=record['seed_id'], outcome=record['terminal_label'], success=native['task_completed'],
        progress=record['progress'], gpu=native['worker_gpu_id'], started_at=native['started_at'],
        finished_at=native['finished_at'], started_local=local_time(native['started_at']),
        finished_local=local_time(native['finished_at']), execution_seconds=record['execution_seconds'],
        native_wall_seconds=native['execution_wall_seconds'],
        resident_request_seconds=metrics['request_seconds'], prepare_program_seconds=metrics['prepare_program_seconds'],
        required_tool_count=preflight['required_tool_count'], tool_worker_needed=preflight['worker_needed'],
        tool_prepare_seconds=preflight['prepare_seconds'], tool_preload_seconds=preflight['preload_seconds'],
        generated_calls=sum(call['version'] in top_versions for call in record['tool_call_index']),
        public_calls=sum(call['version'].startswith('lift2.') for call in record['tool_call_index']),
        total_calls=len(record['tool_call_index']), trusted=record['trusted_terminal'],
        trial_tree_stopped=record['process_tree_stopped'], execution_id=rid, execution_key=record['execution_key'],
        record_path=str(path), trace_path=record['trace_ref'], native_result=native['native_result'])
    trial_rows.append(row)
    for call in record['tool_call_index']:
        public_counter[(cohort, call['version'], call['status'])] += 1
    for call in monitor['calls']:
        if call['version'] not in top_versions:
            continue
        generated_calls.append(dict(cohort=cohort, phase=phase, program=programs[key]['name'],
            execution_id=rid, seed=record['seed_id'], version=call['version'], invocation_id=call['invocation_id'],
            status=call['status'], parent_invocation=call['parent_invocation'],
            context_operation=call.get('context', {}).get('operation'),
            consumer_count=len(call.get('consumers', [])),
            consumer_operation_count=sum(len(consumer['operations']) for consumer in call.get('consumers', [])),
            context_capture=call.get('context', {}).get('capture_id')))
assert len(trial_rows) == 144 and len(generated_calls) == 794, (len(trial_rows), len(generated_calls), sum(row['generated_calls'] for row in trial_rows))
assert {row['status'] for row in generated_calls} == {'returned'}
csv_out('trials', trial_rows)
csv_out('generated_tool_calls', generated_calls)
csv_out('api_call_counts', [dict(cohort=key[0], version=key[1], status=key[2], calls=count)
                            for key, count in sorted(public_counter.items())])

groups = defaultdict(list)
for row in trial_rows:
    groups[row['cohort'], row['program_hash']].append(row)
program_rows = []
for (cohort, key), rows in sorted(groups.items()):
    successes = sum(row['success'] for row in rows)
    stats = distribution([row['execution_seconds'] for row in rows])
    program_rows.append(dict(cohort=cohort, program=programs[key]['name'], program_hash=key,
        trials=len(rows), successes=successes, success_rate=successes/len(rows),
        wilson95_low=wilson(successes, len(rows))[0], wilson95_high=wilson(successes, len(rows))[1],
        success_seeds=sorted(row['seed'] for row in rows if row['success']),
        failure_seeds=sorted(row['seed'] for row in rows if not row['success']),
        mean_raw_progress=mean(row['progress'] for row in rows),
        execution_mean_seconds=stats['mean'], execution_median_seconds=stats['median'],
        execution_p95_seconds=stats['p95'], execution_min_seconds=stats['min'], execution_max_seconds=stats['max'],
        native_cohort_span_seconds=max(row['finished_at'] for row in rows)-min(row['started_at'] for row in rows),
        sum_execution_seconds=stats['sum'], generated_calls=sum(row['generated_calls'] for row in rows),
        public_calls=sum(row['public_calls'] for row in rows), declared_tool_count=programs[key]['declared_tools'],
        frozen_file_count=programs[key]['frozen_files']))
csv_out('program_results', program_rows)

phase_rows, execution_distributions = [], {}
for cohort in ('W0', 'outer_01', 'outer_02', 'validation', 'heldout'):
    rows = [row for row in trial_rows if row['cohort'] == cohort]
    first, last = min(row['started_at'] for row in rows), max(row['finished_at'] for row in rows)
    seconds = sum(row['execution_seconds'] for row in rows)
    stats = {field: distribution([row[field] for row in rows]) for field in (
        'execution_seconds', 'native_wall_seconds', 'resident_request_seconds',
        'prepare_program_seconds', 'tool_prepare_seconds', 'tool_preload_seconds', 'generated_calls', 'public_calls')}
    execution_distributions[cohort] = stats
    phase_rows.append(dict(cohort=cohort, fresh_trials=len(rows), successes=sum(row['success'] for row in rows),
        first_start=first, last_finish=last, wall_seconds=last-first, summed_execution_seconds=seconds,
        execution_mean_seconds=stats['execution_seconds']['mean'], execution_median_seconds=stats['execution_seconds']['median'],
        execution_p95_seconds=stats['execution_seconds']['p95'],
        mean_active_execution_concurrency=seconds/(last-first),
        six_slot_execution_coverage_proxy=seconds/(6*(last-first)),
        trials_per_hour=len(rows)*3600/(last-first), gpu_trials=dict(Counter(str(row['gpu']) for row in rows)),
        generated_calls=sum(row['generated_calls'] for row in rows), public_calls=sum(row['public_calls'] for row in rows),
        required_tool_count_distribution=dict(Counter(str(row['required_tool_count']) for row in rows))))
    assert math.isclose(last-first, timing['execution_phases'][cohort]['wall_first_start_to_last_finish'], abs_tol=1e-6)
csv_out('execution_phases', phase_rows)
save('execution_distributions.json', execution_distributions)

stage_rows, agent_intervals = [], []
stage_token_map = {row['stage']: row for row in tokens['stages']}
for row in timing['agent_stages']:
    stage = row['stage']
    budget = read(Path(row['budget_path']))
    jobs = list(budget['jobs'].values())
    assert len(jobs) == 1
    start, stop = jobs[0]['started_at'], jobs[0]['stopped_at']
    agent_intervals.append((start, stop))
    counts = stage_token_map[stage]['counts']
    stage_rows.append(dict(outer=int(stage.split('/')[0].split('_')[1]), stage=stage, role=row['role'],
        started_at=start, stopped_at=stop, started_local=local_time(start), stopped_local=local_time(stop),
        budget_used_seconds=budget['used_seconds'], budget_limit_seconds=budget['limit_seconds'],
        budget_used_fraction=budget['used_seconds']/budget['limit_seconds'],
        provider_duration_seconds=row['provider_duration_seconds'], active_seconds=row['active_seconds'],
        cleanup_seconds=row['cleanup_seconds'], **counts,
        input_cache_hit_fraction=counts['cache_hit_input_tokens']/counts['input_tokens'],
        output_reasoning_fraction=counts['reasoning_output_tokens']/counts['output_tokens'],
        mean_input_tokens_per_response=counts['input_tokens']/counts['responses'],
        mean_output_tokens_per_response=counts['output_tokens']/counts['responses']))
stage_rows.sort(key=lambda row: row['started_at'])
csv_out('agent_stages', stage_rows)
role_rows = []
for role in ('A12', 'A3', 'A4', 'A5'):
    rows = [row for row in stage_rows if row['role'] == role]
    role_rows.append(dict(role=role, stages=len(rows), summed_stage_seconds=sum(row['budget_used_seconds'] for row in rows),
        **{key: sum(row[key] for row in rows) for key in tokens['totals']},
        total_token_fraction=sum(row['total_tokens'] for row in rows)/tokens['totals']['total_tokens']))
csv_out('agent_roles', role_rows)

receipt_rows = []
stage_by_workspace = {str(TASK / 'stages' / row['stage'] / 'workspace'): row['stage'] for row in stage_rows}
seen = set()
for path in sorted((RUN / 'runtime-storage/codex').glob('*/sessions/*/*/*/*.jsonl')):
    contexts = {}
    with path.open('rb') as stream:
        for line in stream:
            if b'"turn_context"' not in line and b'"token_usage_record"' not in line:
                continue
            event = json.loads(line)
            p = event['payload']
            if event['type'] == 'turn_context':
                contexts[p['turn_id']] = p['cwd']
            elif event['type'] == 'token_usage_record':
                assert p['response_id'] not in seen
                seen.add(p['response_id'])
                u = p['usage']
                assert u['input_tokens'] + u['output_tokens'] == u['total_tokens']
                receipt_rows.append(dict(stage=stage_by_workspace[contexts[p['turn_id']]],
                    timestamp=event['timestamp'], turn_id=p['turn_id'], response_id=p['response_id'],
                    **u, native_file=str(path)))
    sources[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
assert len(receipt_rows) == tokens['totals']['responses'] == 744
assert sum(row['total_tokens'] for row in receipt_rows) == tokens['totals']['total_tokens']
csv_out('model_responses', receipt_rows)
save('model_response_distributions.json', {stage: {field: distribution([row[field] for row in receipt_rows if row['stage'] == stage])
    for field in ('input_tokens', 'cached_input_tokens', 'output_tokens', 'reasoning_output_tokens', 'total_tokens')}
    for stage in stage_token_map})

effect_rows, wave_rows, pool_rows = [], [], []
for number in (1, 2):
    wave = read(TASK / f'outer_{number:02d}/wave.json')
    fresh_ids = {row['execution_id'] for row in wave['fresh']}
    assert len(fresh_ids) == (48 if number == 1 else 36)
    for row in wave['rows']:
        for effect in row['effects']:
            effect_rows.append(dict(outer=number, fresh=row['execution_id'] in fresh_ids,
                execution_id=row['execution_id'], program_hash=row['program_id'], seed=row['seed'],
                task_outcome=row['task_outcome'], **effect))
    wave_rows.append(dict(outer=number, rows=len(wave['rows']), fresh=len(wave['fresh']),
        reused=len(wave['rows'])-len(wave['fresh']), winner=wave['winner'],
        winner_name=programs[wave['winner']]['name'], wave_id=wave['wave_id']))
    name = 'outer01_pool_publication.json' if number == 1 else 'outer02_pool_publication_and_freeze.json'
    evidence = read(MON / name)
    before, after = evidence['before_snapshot']['tools'], evidence['after_snapshot']['tools']
    assert isinstance(before, dict) and isinstance(after, dict)
    pool_rows.append(dict(outer=number, before_count=len(before), after_count=len(after),
        added_versions=sorted(set(after)-set(before)), removed_versions=sorted(set(before)-set(after)),
        changed_existing_versions=sorted(key for key in before if key in after and before[key] != after[key]),
        pool_before=evidence['outer_receipt']['before'], pool_after=evidence['outer_receipt']['after'],
        latest_native_record_at=evidence['all_native_record_latest_at'], wave_published_at=evidence['wave_published_at'],
        A5_capability_published_at=evidence['A5_capability_published_at'],
        trials_before_wave_before_A5=evidence['all_native_record_latest_at'] < evidence['wave_published_at'] < evidence['A5_capability_published_at']))
csv_out('effect_observations', effect_rows)
csv_out('waves', wave_rows)
csv_out('pool_changes', pool_rows)

self_tests = []
for path in sorted((TASK / 'stages').glob('**/workspace/outputs/self_test/*/summary.json')):
    value = read(path)
    stage = str(path).split('/stages/')[1].split('/workspace/')[0]
    self_tests.append(dict(stage=stage, invocation=path.parent.name, state=value['state'],
        **value['counts'], selected=value.get('selected'), reference_unavailable=value.get('reference_unavailable'),
        path=str(path)))
csv_out('self_tests', self_tests)

paired_rows = []
for cohort in ('development', 'validation'):
    baseline = {row['seed']: row for row in trial_rows if row['phase'] == cohort and row['program_hash'] == freeze['initial']}
    evolved = {row['seed']: row for row in trial_rows if row['phase'] == cohort and row['program_hash'] == freeze['final']}
    assert set(baseline) == set(evolved)
    for seed in sorted(baseline):
        left, right = baseline[seed], evolved[seed]
        paired_rows.append(dict(phase=cohort, seed=seed, initial_success=left['success'], final_success=right['success'],
            transition=('S' if left['success'] else 'F')+'->'+('S' if right['success'] else 'F'),
            initial_progress=left['progress'], final_progress=right['progress'],
            initial_execution_seconds=left['execution_seconds'], final_execution_seconds=right['execution_seconds']))
csv_out('initial_final_paired_seeds', paired_rows)

agent_union = span_union(agent_intervals)
physical_union = span_union([(row['first_start'], row['last_finish']) for row in phase_rows])
both_union = span_union(agent_union + physical_union)
agent_seconds = sum(end-start for start, end in agent_union)
physical_seconds = sum(end-start for start, end in physical_union)
covered_seconds = sum(end-start for start, end in both_union)
context_evidence = read(MON / 'outer02_full_context_case_sources.json')
job_rows = []
for proof in lifecycle['jobs']:
    root = Path(proof['directory'])
    result = read(Path(proof['result']))
    reserved = read(root / 'dispatched.json')['reserved_at']
    owner = read(root / 'launch.json')['owner']
    job_rows.append(dict(directory=str(root), area=str(root.parent.relative_to(TASK)),
        job_id=result['job_id'], request_identity=result['request_identity'],
        owner_pid=owner['pid'], owner_start_ticks=owner['started'],
        reserved_at=reserved, stopped_at=result['stopped_at'],
        reservation_to_stop_seconds=result['stopped_at']-reserved,
        stop_cause=result['process_stop_cause'], returncode=result['returncode'],
        tree_stopped=result['process_tree_stopped'], stop_scope=result['stop_scope'],
        original_proof_all_checks=all(proof['checks'].values())))
csv_out('supervised_jobs', job_rows)
resident_rows = []
for proof in lifecycle['resident_services']:
    service = read(Path(proof['service']))
    stop = read(Path(proof['proof']))
    resident_rows.append(dict(phase=service['phase'], gpu=service['gpu'], job_id=service['job_id'],
        slot=Path(proof['service']).parents[1].name, stopped_at=stop['confirmed_at'],
        original_stop_bound=proof['bound_original_stop'], service=proof['service'], stop_proof=proof['proof']))
csv_out('resident_services', resident_rows)
summary = dict(
    title='新版 Ours 开门 B1 全流程实验与分析报告', report_generated_local=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(),
    run=str(RUN), task='task_12_open_doorB1', scope='仅最终成功 contractfix 运行；旧失败尝试另列，不合并计量。',
    method_reference=str(REPO / 'OURS_IMPLEMENTATION_PLAN_new.md')+'#token-cost',
    head=acceptance['head'], source_manifest_sha256=run['source_manifest_sha256'], config_sha256=run['config_sha256'],
    controller=dict(status=run['status'], returncode=run['returncode'], started_local=local_time(run['started_at']),
        finished_local=local_time(run['finished_at']), wall_seconds=timing['controller_wall_seconds']),
    configuration=dict(runtime=config['runtime'], ours=config['ours'],
        model={key:config['model'][key] for key in ('name','provider','profile','codex_version','context_window','reasoning_effort')},
        actual_gpu_slots=[3,3,3,6,6,6]),
    results=acceptance['results'], freeze=freeze, selection=read(TASK / 'final/selection.json'),
    programs=programs, program_results=program_rows, stages=stage_rows, roles=role_rows,
    phases=phase_rows, problems=problem_rows, candidates=candidate_rows, pool_changes=pool_rows,
    token_totals=tokens['totals'], input_cache_hit_fraction=tokens['totals']['cache_hit_input_tokens']/tokens['totals']['input_tokens'],
    output_reasoning_fraction=tokens['totals']['reasoning_output_tokens']/tokens['totals']['output_tokens'],
    time_accounting=dict(summed_agent_budget_seconds=sum(row['budget_used_seconds'] for row in stage_rows),
        union_agent_intervals_seconds=agent_seconds, union_physical_cohort_spans_seconds=physical_seconds,
        intersection_seconds=agent_seconds+physical_seconds-covered_seconds,
        uncovered_controller_seconds=timing['controller_wall_seconds']-covered_seconds,
        note='Agent 区间含 Bash/prepare/自测等待；物理批次区间含 reset/采证。区间并集不重复加并行 A3。未覆盖部分只称区间外时间，不能归因为单一 CPU 开销；六槽覆盖代理量不是 GPU 利用率。'),
    quality_observations=dict(all_wave_rows_including_reuse=len(effect_rows), fresh_only=sum(row['fresh'] for row in effect_rows),
        fresh_statuses=dict(Counter(row['status'] for row in effect_rows if row['fresh'])),
        all_statuses_including_reuse=dict(Counter(row['status'] for row in effect_rows)),
        goal_kinds=dict(Counter(row['goal_kind'] for row in effect_rows)),
        consumer_operations_in_real_generated_calls=sum(row['consumer_operation_count'] for row in generated_calls),
        note='output_quality 不是物理执行效果；wave 2 含旧冠军复用，不能当新增执行或独立观测。'),
    generated_calls_by_phase=dict(Counter(row['phase'] for row in generated_calls)),
    paired_seed_transitions={phase:dict(Counter(row['transition'] for row in paired_rows if row['phase'] == phase))
        for phase in ('development','validation')},
    full_context_case_proof={key:context_evidence[key] for key in ('source_execution_count','context_count','target_context_count',
        'global_trace_count','sampled_cases','case_source_executions','cases_from_executions_outside_global_view')},
    acceptance_checks=acceptance['checks'], CPU=acceptance['CPU'], lifecycle=acceptance['lifecycle'],
    evidence_counts=dict(trials=144, native_responses=744, generated_calls=794, formal_case_measurements=len(measurement_rows),
        frozen_cases=len(case_rows), frozen_programs=len(programs), source_files_verified=464,
        sealed_evidence_files_verified=source_audit['trace_files_hashed']),
    self_tests=dict(invocations=len(self_tests), states=dict(Counter(row['state'] for row in self_tests)),
        counts={key:sum(row.get(key,0) for row in self_tests) for key in ('completed','error','not_run','timeout','interrupted')},
        note='可选自测可重复执行并包含结构检查；不得把多次自测总检查数当作独立 case 数或通过率。not_run 不算通过。'),
    performance_comparison=w0_comparison, aspire_token_comparison=comparison,
    code_changes=acceptance['code_changes'], deleted_files=acceptance['deleted_files'],
    prior_failure_records_preserved=acceptance['prior_failure_records_preserved'],
    unresolved_and_unverified=acceptance['unresolved_and_unverified'],
    data_dictionary=dict(
        statistics='分位数采用线性插值 q*(n-1)，std 为总体标准差；成功率 Wilson 95% 区间仅作描述，不作独立集提升检验。',
        trials='仅去重物理执行；主键 execution_id；阶段/程序/seed 共同定位。',
        candidate_case_scores='正式 A3 critic 返回；主键 outer/problem/epoch_id/version/case_id。候选间配对同一冻结 case，不是 432 个独立场景。',
        cases='冻结 case 来源；case_id 必须连同 outer/problem/epoch 使用。保留 inputs/context 引用供回读。',
        model_responses='逐真实模型响应；主键 response_id；cached_input_tokens 包含在 input_tokens 内，reasoning_output_tokens 包含在 output_tokens 内。',
        effect_observations='带 fresh 标记的每个 wave 解释结果；重复的执行/效果不会变成新物理执行。',
        generated_tool_calls='仅三个实际入池 Top1 的真实调用；不含公开 API。',
        api_call_counts='包含公开 API 和生成工具的计数；version 区分两者，不能再与 generated_tool_calls 相加。',
        performance='W0 前后观测未控制缓存/GPU 共享/完整源码；不同测试数量的 CPU 时间不能隔离优化收益。',
        fees='没有账户适用费率，费用不估算；ASPIRE 来源/版本/收尾范围另列。',
        rounding='HTML 展示按小数位舍入；JSON/CSV 保留原始数值。官方 heldout mean_progress_score=0.12 已舍入，逐 trial 原始均值另列。'))
save('summary.json', summary)
csv_out('aspire_outer_token_comparison', [dict(outer=row['outer'], ours_total=row['ours']['total_tokens'] if row['ours'] else None,
    aspire_total=row['aspire']['total_tokens'], ours_over_aspire=row['ours_over_aspire']) for row in comparison['outer_rounds']])
save('source_checksums.json', sources)
save('table_row_counts.json', {name:len(rows) for name,rows in tables.items()})
print(json.dumps(dict(output=str(HERE), trials=len(trial_rows), candidates=len(candidate_rows),
    cases=len(case_rows), formal_measurements=len(measurement_rows), model_responses=len(receipt_rows),
    real_generated_calls=len(generated_calls), tables={name:len(rows) for name,rows in tables.items()}), ensure_ascii=False, indent=2))

"""Reconcile exported datasets, preserve original acceptance evidence, then package."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
import csv
import difflib
import hashlib
import json
import math
import zipfile

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
REPO = Path('/home/lyt/benchmark_new/My_Project')
checks = {}


def read(name):
    return json.loads((HERE / name).read_bytes())


def rows(name):
    with (HERE / (name+'.csv')).open(encoding='utf-8-sig') as stream:
        return list(csv.DictReader(stream))


def sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def check(name, condition):
    checks[name] = bool(condition)
    assert condition, name


data = read('summary.json')
counts = read('table_row_counts.json')
check('20_csv_tables',len(counts) == 20)
for name, count in counts.items():
    check('row_count_'+name,len(rows(name)) == count)
trials = rows('trials')
check('144_unique_physical_records',len({row['execution_id'] for row in trials}) == len(trials) == 144)
check('physical_cohort_counts',Counter(row['cohort'] for row in trials) == {'W0':12,'outer_01':48,'outer_02':36,'validation':24,'heldout':24})
check('all_trials_trusted_and_trial_tree_stopped',all(row['trusted'] == row['trial_tree_stopped'] == 'True' for row in trials))
check('both_gpus_used_each_protocol',all(set(row['gpu'] for row in trials if row['phase'] == phase) == {'3','6'}
    for phase in ('development','validation','heldout')))
check('heldout_success_seed_identity',sorted(int(row['seed']) for row in trials if row['phase'] == 'heldout' and row['success'] == 'True') == [30,45,47])
for row in data['program_results']:
    selected = [trial for trial in trials if trial['cohort'] == row['cohort'] and trial['program_hash'] == row['program_hash']]
    check('program_count_'+row['cohort']+'_'+row['program'],len(selected) == row['trials'])
    check('program_success_'+row['cohort']+'_'+row['program'],sum(trial['success'] == 'True' for trial in selected) == row['successes'])

responses = rows('model_responses')
check('744_unique_native_response_ids',len({row['response_id'] for row in responses}) == len(responses) == 744)
for key in ('input_tokens','output_tokens','total_tokens','reasoning_output_tokens'):
    check('response_sum_'+key,sum(int(row[key]) for row in responses) == data['token_totals'][key])
check('native_cache_sum',sum(int(row['cached_input_tokens']) for row in responses) == data['token_totals']['cache_hit_input_tokens'])
for stage in data['stages']:
    selected = [row for row in responses if row['stage'] == stage['stage']]
    check('response_stage_'+stage['stage'],len(selected) == stage['responses'] and sum(int(row['total_tokens']) for row in selected) == stage['total_tokens'])
check('input_output_additivity',all(int(row['input_tokens'])+int(row['output_tokens']) == int(row['total_tokens']) for row in responses))
check('cache_reasoning_are_subsets',all(int(row['cached_input_tokens'])<=int(row['input_tokens']) and int(row['reasoning_output_tokens'])<=int(row['output_tokens']) for row in responses))

cases, measurements = rows('cases'), rows('candidate_case_scores')
case_keys = {(row['outer'],row['problem'],row['case_id']) for row in cases}
check('144_distinct_scoped_cases',len(case_keys) == 144)
check('432_formal_scores_bound_to_cases',len(measurements) == 432 and all((row['outer'],row['problem'],row['case_id']) in case_keys for row in measurements))
check('nine_candidates_48_scores_each',set(Counter(row['version'] for row in measurements).values()) == {48} and len({row['version'] for row in measurements}) == 9)
check('balanced_seed_case_sampling',set(Counter((row['outer'],row['problem'],row['seed']) for row in cases).values()) == {4})
calls = rows('generated_tool_calls')
call_keys = {(row['execution_id'],row['invocation_id']) for row in calls}
check('794_unique_actual_calls_returned',len(call_keys) == len(calls) == 794 and {row['status'] for row in calls} == {'returned'})
check('call_phase_breakdown',Counter(row['phase'] for row in calls) == {'development':624,'validation':62,'heldout':108})
check('trial_call_sum',sum(int(row['generated_calls']) for row in trials) == len(calls))
effects = rows('effect_observations')
fresh = [row for row in effects if row['fresh'] == 'True']
check('effects_678_total_624_fresh',len(effects) == 678 and len(fresh) == 624)
check('fresh_quality_counts',Counter(row['status'] for row in fresh) == {'pass':465,'fail':71,'unknown':88})
check('no_physical_effect_claim',{row['goal_kind'] for row in effects} == {'output_quality'})
check('A5_after_trials_and_wave',all(row['trials_before_wave_before_A5'] for row in data['pool_changes']))
check('pool_30_32_33',[(row['before_count'],row['after_count']) for row in data['pool_changes']] == [(30,32),(32,33)])
check('1443_supervised_job_proofs',len(rows('supervised_jobs')) == 1443 and all(row['original_proof_all_checks'] == 'True' for row in rows('supervised_jobs')))
check('18_bound_resident_stop_proofs',len(rows('resident_services')) == 18 and all(row['original_stop_bound'] == 'True' for row in rows('resident_services')))
resident_groups = defaultdict(list)
for row in rows('resident_services'):
    resident_groups[row['phase']].append(row)
check('six_resident_slots_and_three_per_gpu_each_protocol',len(resident_groups) == 3 and
    all(len(group) == 6 and len({row['slot'] for row in group}) == 6 and
        Counter(row['gpu'] for row in group) == {'3':3,'6':3} for group in resident_groups.values()))
time = data['time_accounting']
check('controller_time_partition',math.isclose(time['union_agent_intervals_seconds']+time['union_physical_cohort_spans_seconds']-
      time['intersection_seconds']+time['uncovered_controller_seconds'],data['controller']['wall_seconds'],abs_tol=1e-6))

source_hashes = read('source_checksums.json')
check('all_read_source_files_unchanged',all(sha(Path(path)) == digest for path,digest in source_hashes.items()))
original_checks = json.loads((BASE/'monitoring/final/checksums.json').read_bytes())
canonical = REPO/'OURS_IMPLEMENTATION_PLAN_new.md'
old_canonical = HERE/'canonical_before_report_update.md'
for path, digest in original_checks.items():
    actual = old_canonical if Path(path) == canonical else Path(path)
    check('original_acceptance_'+Path(path).name,sha(actual) == digest)
check('old_canonical_complete_archive',sha(old_canonical) == '4e39a6a1f01f9204d9bb2f36ce0556e2320c16719b00c1f559a52f8525d3a20a')
acceptance = json.loads((BASE/'monitoring/final/validation_report.json').read_bytes())
check('13_runtime_test_edits_unchanged',all(sha(Path(row['path'])) == row['sha256'] for row in acceptance['code_changes'] if Path(row['path']) != canonical))
check('464_frozen_source_files_unchanged',all(sha(REPO/path) == digest for path,digest in json.loads((BASE/'run/run.json').read_bytes())['source_sha256'].items()))
check('project_outputs_not_created',not (REPO/'outputs').exists() and not (REPO/'outputs').is_symlink())

class Document(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.ids, self.tables, self.images = [], set(), 0, 0
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if 'id' in attrs:
            self.ids.add(attrs['id'])
        if tag == 'a':
            self.links.append(attrs['href'])
        if tag == 'table':
            self.tables += 1
        if tag == 'img':
            assert attrs['src'].startswith('data:image/png;base64,')
            self.images += 1

document = Document()
document.feed((HERE/'report.html').read_text())
check('ten_report_sections_and_embedded_plots',len(document.ids) == 10 and document.images == 2)
for target in document.links:
    if target.startswith('#'):
        check('anchor_'+target,target[1:] in document.ids)
    elif target not in ('checksums.json','report_bundle.zip'):
        check('local_link_'+target,(HERE/target).is_file())

diff = ''.join(difflib.unified_diff(old_canonical.read_text().splitlines(keepends=True),
    canonical.read_text().splitlines(keepends=True),fromfile='canonical_before_report_update.md',
    tofile='OURS_IMPLEMENTATION_PLAN_new.md'))
(HERE/'canonical_report_addendum.diff').write_text(diff)
(HERE/'runtime_acceptance.diff').write_bytes((BASE/'monitoring/final/worktree.diff').read_bytes())
(HERE/'deleted_files.json').write_bytes((BASE/'monitoring/final/deleted_files.json').read_bytes())
(HERE/'canonical_after_report_update.sha256.json').write_text(json.dumps(dict(
    path=str(canonical), sha256=sha(canonical), old_archive=str(old_canonical),
    reconstruction_diff='canonical_report_addendum.diff'),ensure_ascii=False,indent=2)+'\n')
verification = dict(all_checks_passed=all(checks.values()), checks=checks, checked_source_files=len(source_hashes),
    generated_at=datetime.now(timezone.utc).isoformat(), report_tables=document.tables,
    note='数据勾稽与链接/摘要检查；未新增 CPU/GPU 回归或模型请求。源码重新校验只读；原完整物理证据哈希验证引用已封存验收。',
    original_canonical_sha256=sha(old_canonical), current_canonical_sha256=sha(canonical),
    original_acceptance_artifacts_preserved=True)
(HERE/'verification.json').write_text(json.dumps(verification,ensure_ascii=False,indent=2)+'\n')
files = [path for path in sorted(HERE.iterdir()) if path.is_file() and path.name not in ('checksums.json','report_bundle.zip','package.sha256.json')]
(HERE/'checksums.json').write_text(json.dumps({path.name:sha(path) for path in files},indent=2)+'\n')
with zipfile.ZipFile(HERE/'report_bundle.zip','w',zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
    for path in files+[HERE/'checksums.json']:
        archive.write(path,arcname=path.name)
with zipfile.ZipFile(HERE/'report_bundle.zip') as archive:
    check('archive_crc',archive.testzip() is None)
    for name,digest in read('checksums.json').items():
        assert hashlib.sha256(archive.read(name)).hexdigest() == digest
(HERE/'package.sha256.json').write_text(json.dumps({'report_bundle.zip':sha(HERE/'report_bundle.zip')},indent=2)+'\n')
print(json.dumps(dict(report=str(HERE/'report.html'), zip=str(HERE/'report_bundle.zip'),
    zip_bytes=(HERE/'report_bundle.zip').stat().st_size, verified_checks=len(checks),
    checked_source_files=len(source_hashes), csv_tables=len(counts), all_checks_passed=all(checks.values())),ensure_ascii=False,indent=2))

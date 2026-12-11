"""Recount public traces and review accepted A1/A4/A5 facts without robot calls."""
from collections import Counter
import ast
import hashlib
import json
import math
from pathlib import Path

OUT = Path(__file__).resolve().parent
RUNS = Path('/data-training/lyt/outputs/ours_stage_independent_20261212')
OLD = '5e88dac75a750c0ed451b6baacf9710d3bb805cd79e5c3de5f5f4c69918f4719'
NEW = 'c0bad8ca23c81c8dc13e5154d878f1251accbeaaa5b98a7fb3978eecf731872f'


def read(p):
    return json.loads(p.read_text())


def stage(arm, role, name):
    return RUNS / arm / 'task12_o02_p01/repeat_1' / ('independent_' + role) / 'ours/tasks/task_12/stages/outer_02' / name


def trace_calls(root, version):
    seen = set()
    rows = []
    sources = []
    for file in sorted((root / 'workspace/inputs/rebuffer/global/traces').glob('*.json')):
        data = read(file)
        sources.append(dict(file=str(file), sha256=hashlib.sha256(file.read_bytes()).hexdigest()))
        for fragment in data['fragments']:
            for c in fragment.get('calls', []):
                key = (file.name, c['invocation_id'])
                if c.get('version') != version or key in seen:
                    continue
                seen.add(key)
                rows.append(dict(c, record=file.stem))
    return rows, sources


def main():
    root = stage('S1', 'A1', 'analysis')
    calls, sources = trace_calls(root, OLD)
    refused = [c for c in calls if c['output'].get('not_decided_reason') == 'no_motion_commanded']
    distances = [math.dist(c['inputs']['tcp_reference']['position_world'], c['inputs']['motion_command']['target_position_world']) for c in refused]
    t01 = next(c for c in calls if c['record'] == 'T01' and c['invocation_id'] == 'call_46')
    assertions = dict(total_calls=len(calls) == 48, no_motion_refusals=len(refused) == 29,
        refused_target_distances=0.040 < min(distances) < 0.042 and 0.080 < max(distances) < 0.082,
        progress_unmeasured=all(c['output'][k] is None for c in calls for k in ('joint_rotation_deg','achieved_displacement_m','displacement_ratio')),
        t01_reported_apertures=all(abs(x-y)<0.0001 for x,y in zip(t01['inputs']['aperture_end_rad'],[.0063,.0062])))
    report = dict(arm='S1', role='A1', scoped_claims_passed=all(assertions.values()), assertions=assertions,
        observed=dict(calls=len(calls),no_motion_refusals=len(refused),distance_range_m=[min(distances),max(distances)],t01_end=t01['inputs']['aperture_end_rad']),
        evidence_sources=sources,
        limits='Checks selected decisive p01 numeric claims only; p02 causal implications and every prose assertion are not certified. No closed-limit claim appears in the S1 delivery. Robot task improvement remains untested.')
    (OUT / 'S1_r1_A1_review.json').write_text(json.dumps(report,indent=2)+'\n')

    root = stage('S0', 'A5', 'maintenance')
    packet = read(root / 'workspace/inputs/task_packet.json')
    evidence = {r['alias']:r for r in packet['facts']['maintenance_evidence']['value']}
    proposal = read(root / 'sealed_submission/pool_update.json')
    counted = {}
    for alias,version in [('pool_tool_01',OLD),('trial_w02_p01',NEW)]:
        calls,sources = trace_calls(root,version)
        counts = Counter(c['output'].get('engagement') for c in calls)
        reasons = Counter(c['output'].get('not_decided_reason') for c in calls if c['output'].get('not_decided_reason'))
        counted[alias] = dict(sampled_calls=len(calls),engagement=dict(counts),refusal_reasons=dict(reasons),
            official_wave_attempts=evidence[alias]['current_wave']['runtime']['attempted'],
            official_wave_outcomes=evidence[alias]['current_wave']['task_outcomes'],
            measurement_names=sorted({name for g in evidence[alias]['current_wave']['goals'].values() for c in g['conditions'].values() for name in c['measurement_names']}))
    assertions = dict(replacement_authorized=proposal['replace']==[dict(old=['pool_tool_01'],new=['trial_w02_p01'])] and evidence['trial_w02_p01']['current_candidate'],
        new_official_count=counted['trial_w02_p01']['official_wave_attempts']==148,
        new_sample_count=counted['trial_w02_p01']['sampled_calls']==109,
        new_sample_labels=counted['trial_w02_p01']['engagement']==dict(engaged_on_part=58,empty_closed=42,one_pad_only=9),
        old_sample_count=counted['pool_tool_01']['sampled_calls']==33,
        old_sample_refusals=counted['pool_tool_01']['refusal_reasons']==dict(no_motion_commanded=19,aperture_unavailable=2),
        correctly_distinguishes_schema_only_live_measurement=counted['trial_w02_p01']['measurement_names']==['subject_output_available'],
        unused_tool_not_removed=not proposal['remove'] and evidence['pool_tool_02']['current_wave']['runtime']['attempted']==0)
    (OUT / 'S0_r1_A5_review.json').write_text(json.dumps(dict(scoped_claims_passed=all(assertions.values()),assertions=assertions,recount=counted,evidence_sources=sources,
        limits='Independent recount supports selected statistical claims and replacement provenance. Replacement benefit is a judgment, not causal evidence or robot success.'),indent=2)+'\n')

    root = stage('S0','A4','programs')
    context = read(root / 'workspace/inputs/stage_context.json')
    old = (root/'workspace/inputs'/context['current_program']['file']).read_text()
    candidates = []
    for folder in sorted((root/'sealed_submission').glob('program_*')):
        code = (folder/'policy.py').read_text()
        tree = ast.parse(code)
        alias = next(n.value.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='P03_ALIAS' for t in n.targets))
        declared = read(folder/'tool_requirements.json')['aliases']
        candidates.append(dict(program=folder.name,exact_incumbent_copy=code==old,call_alias=alias,declared_aliases=declared,alias_declared=alias in declared,
            source_sha256=hashlib.sha256(code.encode()).hexdigest()))
    (OUT/'S0_r1_A4_review.json').write_text(json.dumps(dict(programs=candidates,scoped_static_checks_passed=all(r['alias_declared'] for r in candidates),
        manual_findings=['program_01 replaces the old alias and supplies the new required aperture_end_gap field.','Normal grade changes close/re-seat/withdraw behavior; rejection uses the existing aperture fallback.','New no-travel guard uses measured pre/post TCP movement and a named missing achieved value; missing travel is not coerced to zero.','program_02 is an exact incumbent business-source copy.','The new 0.02m command / 0.006m measured-movement / two-window stop heuristic has not been validated on robot trials.'],
        limits='Static source/contract review plus production Builder acceptance only. No simulated or real task outcome is asserted.'),indent=2)+'\n')
    print('A1', report['assertions'], 'A5', assertions, 'A4', candidates)


if __name__=='__main__':
    main()

"""Compact host projections of a trusted development wave, without new rewards."""
from collections import Counter


def trial_report(wave, plan, candidates, seeds, pool):
    by_program = {}
    for row in wave['rows']:
        rows = by_program.setdefault(row['program_id'], {})
        if row['seed'] in rows:
            raise RuntimeError('duplicate seed in trial comparison')
        rows[row['seed']] = row
    cohort = set(seeds)
    baseline = plan['programs'].get(plan['baseline'])
    pairs, eligibility = [], {}
    for v, candidate in candidates.items():
        goals = pool.artifact(v)['implementation']['contract']['primary_goal_ids']
        calls, effects, joint, covered = 0, Counter(), Counter(), set()
        seen = set()
        for row in wave['rows']:
            if row['execution_id'] in seen:
                continue
            seen.add(row['execution_id'])
            invocations = {c['invocation_id']:c for c in row.get('calls', [])}
            actual = {i for i,c in invocations.items() if c['version'] == v}
            calls += len(actual)
            if actual:
                covered.add(row['seed'])
            effect_ids = set()
            for e in row.get('effects', []):
                # Match the exact version/epoch and its frozen primary goals.
                subjects = set(e['subjects'])
                if (not subjects & actual or e.get('epoch_id') != candidate['epoch_id']
                        or e.get('goal_id') not in goals):
                    continue
                from .storage import identity
                eid = e.get('effect_id',identity(e))
                if eid in effect_ids:
                    continue
                effect_ids.add(eid)
                target = joint if e.get('joint_goal',len(subjects)>1) or len(subjects)>1 else effects
                target[e['status']] += 1
        eligibility[v] = dict(version=v,wave_id=wave['wave_id'],actual_calls=calls,called_seeds=sorted(covered),
                              primary_effects=dict(effects),joint_effects=dict(joint),positive_task_comparisons=[],
                              eligible=bool(calls and effects['pass']))
    def compare(base, pid, folder, ids, relation):
        a,b = by_program.get(base,{}),by_program.get(pid,{})
        complete = set(a)==cohort and set(b)==cohort
        gained = [s for s in sorted(cohort) if complete and a[s]['task_outcome']!='success' and b[s]['task_outcome']=='success']
        lost = [s for s in sorted(cohort) if complete and a[s]['task_outcome']=='success' and b[s]['task_outcome']!='success']
        versions = {v for v,c in candidates.items() if c['problem_id'] in ids}
        called = {v:sorted(s for s,row in b.items() if any(c['version']==v for c in row.get('calls',[]))) for v in versions}
        return dict(baseline=base,program_id=pid,folder=folder,complete_cohort=complete,
                    declared_relation=relation,comparison_kind='program_comparison',
                    interpretation='Observed same-seed program differences; shared control is declared by A4, not a causal attribution.',
                    candidates=ids,gained_seeds=gained,lost_seeds=lost,
                    same_seeds=sorted(cohort-set(gained)-set(lost)) if complete else [],
                    progress_delta={str(s):b[s]['progress']-a[s]['progress'] for s in sorted(cohort)} if complete else {},
                    actual_call_seeds=called,joint=len(versions)>1)
    for variant in plan['variants']:
        pid = plan['programs'].get(variant['folder'])
        if not pid or pid == baseline or not baseline:
            continue
        comparison = compare(baseline,pid,variant['folder'],variant['candidates'],variant['relation'])
        pairs.append(comparison)
        versions = set(comparison['actual_call_seeds'])
        # Single-tool trials may supply observed task evidence; joint gains are
        # retained as joint evidence and never divided between members.
        if comparison['complete_cohort'] and len(versions)==1 and len(comparison['gained_seeds'])>len(comparison['lost_seeds']):
            v = next(iter(versions))
            if set(comparison['gained_seeds']) & set(comparison['actual_call_seeds'][v]):
                eligibility[v]['positive_task_comparisons'].append(pid)
                eligibility[v]['eligible'] = bool(eligibility[v]['actual_calls'])
    incumbent = plan.get('incumbent')
    if incumbent and baseline and incumbent != baseline:
        comparison = compare(incumbent,baseline,plan['baseline'],[],'program_comparison')
        comparison['comparison_kind'] = 'incumbent_to_B'
        pairs.append(comparison)
    return dict(wave_id=wave['wave_id'],baseline=baseline,incumbent=plan.get('incumbent'),
                comparisons=pairs,eligibility=eligibility)

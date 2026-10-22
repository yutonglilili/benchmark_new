"""Agent-defined tool-package optimization over a fixed public interface."""
from pathlib import Path
import time

from ..artifacts import read_json, verify_bundle, semantic_digest, write_json
from ..evidence import scoped_archive
from ..registry import fingerprint, tool_view
from .evaluate import FactualEvaluator
from .evidence import has_training_facts


def package_cases(archive, scaffold, task_id, limit):
    """Publish bounded, context-matched examples across the whole package."""
    tools = sorted(scaffold['registry']['tools'])
    quota = max(1, limit // max(1, len(tools)))
    cases, execution_ids = {}, set()
    for tid in tools:
        data = scoped_archive(archive, tool_view(scaffold, task_id, tid),
                              version=scaffold['version'], limit=quota)
        cases.update((c['id'], c) for c in data['cases'])
        execution_ids.update(e['id'] for e in data['executions'])
    return {'cases': list(cases.values()),
            'executions': [e for e in archive['executions'] if e['id'] in execution_ids]}


def package_signature(bundle):
    return fingerprint({tid: semantic_digest(bundle['files'][f'tools/{tid}.py'])
                        for tid in sorted(bundle['registry']['tools'])})


def eligible_tools(scaffold, data, references, training_seeds, *, require_target_calls=False):
    """Package evidence supports investigation, including unreached modules.

    Missing reference calls stay unknown; a reproduced reference mismatch is
    still a blocker. No historical call or teacher measurement is fabricated.
    """
    if not has_training_facts(data, training_seeds):
        return set()
    return {tid for tid in scaffold['registry']['tools']
            if scaffold['contracts'][tid]['replayable']
            and (not require_target_calls or
                 has_training_facts({'cases': [c for c in data['cases'] if c['tool_id'] == tid],
                                     'executions': data['executions']}, training_seeds))
            and references.get(tid, {}).get('status', 'verified') in {
                'verified', 'missing_inputs', 'non_replayable_output'}}


def candidate_catalog(owner, ctx, workspace, number, stage):
    """Small public code/history view; no eager copying of teacher arrays."""
    existing = workspace/'inputs'/(stage + '_context.json')
    if existing.exists():
        # A persisted turn must retain the history it originally received;
        # candidates created by later turns cannot alter its resume identity.
        return read_json(existing).get('related_candidates', [])
    catalog = []
    bundles = dict(ctx.get('source_bundles', {}))
    for path in sorted((ctx['root']/'bundles').glob(f'outer_{number:03d}_*/bundle.json')):
        bundle = read_json(path)
        if not bundle.get('target_tool'):
            continue
        bundles[bundle['version']] = bundle
    for bundle in bundles.values():
        verify_bundle(bundle)
        versions = [e for e in ctx['archive']['executions'] if e['version'] == bundle['version']]
        catalog.append({'version': bundle['version'], 'registry': bundle['registry'],
            'contracts': bundle['contracts'], 'tool_sources': {
            tid: owner.publish(workspace, 'related_candidates/' + bundle['version'] + '/' + tid + '.py',
                               Path(bundle['files'][f'tools/{tid}.py']).read_text(), text=True)
            for tid in sorted(bundle['registry']['tools'])},
            'executions': [{k: e.get(k) for k in ('id', 'seed', 'success', 'reward', 'execution_success')}
                           for e in versions]})
    return catalog


class PackageEvaluator:
    """Check every module; full-policy trials decide the joint task effect.

    Missing old calls do not prohibit investigating a downstream module. Such
    changes remain explicitly unreplayed and require real public-policy trials.
    """
    def __init__(self, runner, scaffold, task_id, anchor):
        self.evaluator = FactualEvaluator(runner)
        self.scaffold, self.task_id, self.anchor = scaffold, task_id, anchor

    def evaluate(self, candidate, data, checks, output):
        output = Path(output)
        contexts = {tid: tool_view(self.scaffold, self.task_id, tid)['contexts']
                    for tid in sorted(self.scaffold['registry']['tools'])}
        identity = {'tool': package_signature(candidate),
                    'baseline_tool': package_signature(self.scaffold),
                    'data': fingerprint(data), 'checks': fingerprint(checks),
                    'contexts': contexts}
        if output.exists():
            saved = read_json(output)
            if (saved.get('protocol') != 'privileged' or saved.get('tool_id') != self.anchor
                    or saved.get('identity') != identity):
                raise ValueError('package evaluation inputs changed: ' + str(output))
            # A completed measurement is part of the next model turn's causal
            # input. Even a transient timeout must not disappear on resume.
            return saved
        start = time.monotonic()
        rows, errors, tool_errors, reports, changed, unreplayed = [], [], [], {}, [], []
        for tid in sorted(self.scaffold['registry']['tools']):
            base = tool_view(self.scaffold, self.task_id, tid)
            current = tool_view(candidate, self.task_id, tid)
            is_changed = semantic_digest(base['source']) != semantic_digest(current['source'])
            if is_changed:
                changed.append(tid)
            else:
                continue
            cases = {'cases': [c for c in data['cases'] if c['tool_id'] == tid],
                     'executions': data['executions']}
            path = Path(output).parent / (Path(output).stem + '_tools') / (tid + '.json')
            report = self.evaluator.evaluate(base, current, cases,
                                            checks if tid == self.anchor else [], path)
            reports[tid] = str(path)
            rows.extend(r | {'tool_id': tid} for r in report['rows'])
            errors.extend(f'{tid}: {e}' for e in report['hard_errors'])
            tool_errors.extend(report['tool_errors'])
            if is_changed and not report['rows']:
                unreplayed.append(tid)
        result = {'protocol': 'privileged', 'tool_id': self.anchor,
                  'changed_tools': changed, 'unreplayed_changed_tools': unreplayed,
                  'per_tool_reports': reports,
                  'identity': identity,
                  'rows': rows, 'case_count': len(rows),
                  'candidate_valid_count': sum(r['status'] == 'replayed' and not r.get('contract_errors')
                                               for r in rows),
                  'baseline_hard_errors': sum(len(r.get('baseline_hard_errors', [])) for r in rows),
                  'baseline_contract_valid_count': sum(r.get('baseline_contract_valid') is True for r in rows),
                  'contract_repair_count': sum(bool(r.get('contract_repair')) for r in rows),
                  'contract_regression_count': sum(r.get('contract_regression') is True for r in rows),
                  'structurally_valid': bool(changed) and not errors and not tool_errors,
                  'tool_errors': tool_errors, 'hard_errors': errors,
                  'wall_seconds': time.monotonic() - start,
                  'scope': 'Joint public tool package. Replay covers recorded modules only; '
                           'unreplayed changes are unknown until exercised in native full-policy tests.'}
        write_json(output, result)
        return result

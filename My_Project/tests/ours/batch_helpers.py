"""Batch model fixture for the current offline multicandidate protocol."""
from policies.ours.artifacts import read_json, write_json
from tests.ours.helpers import FixtureAgent


class BatchAgent(FixtureAgent):
    calls = []
    def run(self, stage, template, facts):
        mode = facts.get('mode')
        if mode not in {'inner_batch', 'inner_selection', 'outer_batch', 'outer_selection'}:
            return super().run(stage, template, facts)
        self.calls.append((self.role, stage))
        output = self.workspace / facts['output']; output.mkdir(parents=True, exist_ok=True)
        context = read_json(self.workspace / facts['feedback'])
        if mode == 'inner_batch':
            tid = facts['tool_id']; parents = list(context['parents'])
            number = int(stage.split('_round_')[1][:3])
            rows = []
            for slot in range(1, context['max_candidates'] + 1):
                (output / f'c{slot:03d}/tools/{tid}.py').write_text(
                    f'def run(inputs): return inputs["x"] + {(number-1)*5+slot}\n')
                rows.append({'slot': slot, 'parent_version': parents[0],
                    'hypothesis': 'Compare a distinct numerical correction on recorded inputs.',
                    'evidence_refs': context['allowed_evidence_refs'][:1]})
            write_json(output / 'batch.json', {'candidates': rows})
        elif mode == 'inner_selection':
            pool = context['candidates']
            chosen = [v for v, c in pool.items() if c['eligible']][:3]
            write_json(output / 'selection.json', {'selected': [
                {'version': v, 'reason': 'Preserve the supported earlier numerical alternative.',
                 'limitations': 'Physical policy behavior is untested.',
                 'evidence_refs': context['allowed_evidence_refs'][:1]} for v in chosen],
                'action': 'continue', 'reason': 'A distinct testable correction remains.',
                'remaining_problem': 'Numerical goal still has uncertainty.',
                'next_change': 'Try a different correction coefficient.',
                'offline_test': 'Compare actual outputs on the same recorded inputs.'})
        elif mode == 'outer_batch':
            rows = []
            choices = [(tid, c) for tid, info in context['inner_directions'].items() for c in info['candidates']]
            if not choices:
                choices = [(None, None)]
            for slot, (tid, choice) in zip(context['available_slots'], choices):
                changes = {}
                if tid:
                    (output / f'c{slot:03d}/tools/{tid}.py').write_text((self.workspace / choice['source']).read_text())
                    changes[tid] = 'Use the retained offline variant in this complete program.'
                rows.append({'slot': slot, 'tool_variants': {tid: choice['version']} if tid else {},
                    'reason': 'Test a distinct recorded-input correction in its complete program.',
                    'integration': {'summary': 'Integrate one retained numerical variant.',
                        'runtime_and_stopping': 'Use the supplied task duration.',
                        'observations_and_state': 'Use actual captured public scalar inputs.',
                        'control_flow_and_recovery': 'Keep the fixture action sequence.',
                        'tool_wiring': 'Retain exact registered public input and output bindings.',
                        'tool_changes': changes, 'addressed_issue_ids': [],
                        'unresolved_issue_ids': [i['issue_id'] for i in context['issues']]}})
            write_json(output / 'batch.json', {'candidates': rows})
        elif mode == 'outer_selection':
            write_json(output / 'selection.json', {'version': next((v for v, item in context['programs'].items() if item['eligible']), 'no_eligible_program'),
                'reason': 'Retain this actually executed program based on the complete public traces.'})
        return {'result': 'submitted'}


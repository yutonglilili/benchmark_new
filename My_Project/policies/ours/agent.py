"""Ours stage prompts over the same durable model sessions used by ASPIRE."""
import json
from pathlib import Path

from robolab.benchmark.agent_session import AgentSession

PROMPTS = Path(__file__).with_name('prompts')


class OursAgent:
    def __init__(self, config, root, workspace, role, *, cancelled=None):
        self.session = AgentSession(config['model'], root, workspace, role='ours_' + role)
        self.cancelled = cancelled
        self.inner_mode = config.get('ours', {}).get('inner_mode', 'critic')
        self.rules = 'rules_privileged.md' if self.inner_mode == 'privileged' else 'rules.md'

    def run(self, stage, template, facts):
        facts = facts | {'inner_mode': getattr(self, 'inner_mode', 'critic')}
        prompt_file = ('policy_prepare_legacy.md' if template == 'policy_prepare.md'
                       and facts.get('outer_program_editing') is False else template)
        prompt = (PROMPTS / prompt_file).read_text() + '\n\nStage bindings:\n' + json.dumps(facts, ensure_ascii=False, indent=2)
        scope = {'read_paths': [], 'read_trees': ['inputs', 'evidence', 'outputs'],
                 'write_paths': [], 'write_trees': [facts['output']]}
        if facts.get('read_scope'):
            scope.update(read_paths=facts['read_scope'].get('paths', []),
                         read_trees=facts['read_scope'].get('trees', []))
        if facts.get('allowed_write_files'):
            scope['write_trees'] = []
            scope['write_paths'] = [facts['output'] + '/' + name for name in facts['allowed_write_files']]
        required = {'initial.md': ['policy.py', 'registry.json'], 'outer.md': ['plan.json'],
                    'outer_integrate.md': ['policy.py', 'registry.json', 'integration.json'],
                    'policy_prepare.md': ['policy.py', 'registry.json', 'plan.json'],
                    'critic.md': ['critic.py', 'evaluation_spec.json']}.get(template, [])
        if facts.get('mode') in ('inner_batch', 'outer_batch'):
            required = ['batch.json'] if facts['mode'] == 'outer_batch' else []
        elif facts.get('mode') in ('inner_selection', 'outer_selection'):
            required = ['selection.json']
        if required:
            # Reuse shared mechanical closeout checks. Inner proposal/decision
            # alternatives remain subject to the controller's exact validation.
            scope['required_files'] = [facts['output'] + '/' + name for name in required]
        if facts.get('mode') == 'inner_batch':
            feedback = json.loads((self.session.workspace / facts['feedback']).read_text())
            scope['inner_batch_check'] = {'directory': facts['output'],
                'parents': list(feedback['parents']), 'maximum': feedback['max_candidates'],
                'evidence_refs': feedback['allowed_evidence_refs'],
                'tool_id': facts['tool_id'], 'optimization': feedback['target']['optimization']}
        if facts.get('preparation_check'):
            requirements = json.loads((self.session.workspace /
                facts['preparation_check']['argv'][-1]).read_text())
            scope['preparation_check'] = {'directory': facts['output'],
                'required_tool_ids': requirements['required_tool_ids']}
            if 'required_source_refs' in requirements:
                scope['preparation_check']['required_source_refs'] = requirements['required_source_refs']
        if template == 'outer.md' and facts.get('source_inventory'):
            feedback = json.loads((self.session.workspace / facts['feedback']).read_text())
            inventories = {feedback['baseline']['version']: facts['source_inventory']}
            inventories.update({s['version']: s['source_inventory']
                                for s in feedback.get('skeleton_sources', [])})
            scope['preparation_check'] = {'directory': facts['output'], 'plan_only': True,
                'default_version': feedback['baseline']['version'],
                'source_refs_by_version': {version: [e['source_ref'] for e in
                    json.loads((self.session.workspace / path).read_text())['entries']]
                    for version, path in inventories.items()}}
        if facts.get('mode') == 'outer_batch':
            feedback = json.loads((self.session.workspace / facts['feedback']).read_text())
            scope['integration_check'] = {'directory': facts['output'],
                'parent': feedback['parent'], 'issues': feedback['issues'],
                'prepared_parent': feedback.get('preparation_baseline'),
                'prepared_issue_ids': feedback.get('issues_reviewed_in_preparation', []),
                'available_slots': feedback['available_slots'],
                'choices': {tid: [c['version'] for c in direction['candidates']]
                    for tid, direction in feedback['inner_directions'].items()}}
        policy = self.session.request_policy(scope)
        return self.session.run(stage, prompt, cancel_event=self.cancelled,
            workspace_instructions=(PROMPTS / getattr(self, 'rules', 'rules.md')).read_text(),
            request_policy=policy)

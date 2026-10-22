
from policies.ours import agent as a
import json
import pytest


@pytest.mark.parametrize('mode', ['privileged', 'critic'])
def test_current_mode_reaches_every_stage_without_mutating_caller_bindings(monkeypatch, mode):
    class Session:
        def __init__(self, *args, **kwargs): pass
        def request_policy(self, scope): return scope
        def run(self, stage, prompt, **kwargs): return prompt, kwargs
    monkeypatch.setattr(a, 'AgentSession', Session)
    agent = a.OursAgent({'model': {}, 'ours': {'inner_mode': mode}}, None, None, 'actor')
    facts = {'output': 'outputs/stage', 'inner_mode': 'stale_previous_mode'}
    for template in ('initial.md', 'outer.md', 'policy_prepare.md',
                     'tool_privileged.md' if mode == 'privileged' else 'tool_actor.md'):
        prompt, kwargs = agent.run('stage', template, facts)
        assert json.loads(prompt.split('\n\nStage bindings:\n')[1])['inner_mode'] == mode
        rules = 'rules_privileged.md' if mode == 'privileged' else 'rules.md'
        assert kwargs['workspace_instructions'] == (a.PROMPTS / rules).read_text()
    assert facts['inner_mode'] == 'stale_previous_mode'


def test_method_declares_existing_stage_files_without_changing_model_budgets():
    class Session:
        def request_policy(self,scope):
            from robolab.benchmark.deepseek_harness_agent import model_request_policy
            return model_request_policy(scope=scope)
        def run(self,stage,prompt,**kwargs):return kwargs['request_policy']
    agent=a.OursAgent.__new__(a.OursAgent);agent.session=Session();agent.cancelled=None
    cases={'initial.md':['policy.py','registry.json'],'outer.md':['plan.json'],
           'policy_prepare.md':['policy.py','registry.json','plan.json'],
           'critic.md':['critic.py','evaluation_spec.json']}
    for template,files in cases.items():
        result=agent.run('stage',template,{'output':'outputs/stage'})
        assert result['required_files']==['outputs/stage/'+f for f in files]
        assert result['time_budget']=={'analysis_seconds':1800,'closeout_seconds':1200}
        assert result['project_pending_context'] is True
    inner=agent.run('stage','tool_actor.md',{'output':'outputs/stage','tool_id':'t001',
           'allowed_write_files':['tools/t001.py','proposal.json','decision.json']})
    assert 'required_files' not in inner
    assert inner['write_paths']==['outputs/stage/'+f for f in ['tools/t001.py','proposal.json','decision.json']]

    assert inner['project_pending_context'] is True

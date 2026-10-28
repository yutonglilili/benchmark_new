import json
from tests.ours import test_integration as integration
from tests.ours.helpers import FixtureAgent, read_json, write_json

from policies.ours import campaign as c


def test_unchanged_first_submission_consumes_slot_but_does_not_stop(tmp_path, monkeypatch):
    monkeypatch.setattr(integration, 'OursCampaign', c.OursCampaign)
    class Agent(FixtureAgent):
        def run(self,stage,template,facts):
            if facts.get('mode')=='inner_tool' and stage.endswith('_001'):
                feedback=read_json(self.workspace/facts['feedback'])
                assert set(facts['allowed_evidence_refs'])==set(feedback['allowed_evidence_refs'])
                assert feedback['baseline']['version'] not in facts['allowed_evidence_refs']
                output=self.workspace/facts['output']
                code=output/f'tools/{facts["tool_id"]}.py'
                code.write_text(code.read_text()+'# cosmetic first attempt\n')
                write_json(output/'proposal.json',{'hypothesis':'cosmetic fixture','evidence_refs':[feedback['cases']['cases'][0]['id']]})
                return {}
            return super().run(stage,template,facts)
    _,root,report=integration.run_fixture(tmp_path,agent=Agent,settings={'outer_rounds':1,'max_tools_per_outer':1,'tool_candidates_per_outer':1})
    session=read_json(root/'tasks/task_03_banana_plate/sessions/001/t001_result.json')
    assert len(session['submissions'])==3
    assert session['closure_status']=='completed'
    assert len(session['offline_replay_reports'])==2
    assert any('rejected_candidate' in h for h in session['search_history'])
    assert report['mechanism_acceptance']['passed']


def test_documentation_only_submission_is_not_a_changed_candidate(tmp_path, monkeypatch):
    monkeypatch.setattr(integration,'OursCampaign',c.OursCampaign)
    class Agent(FixtureAgent):
        def run(self,stage,template,facts):
            if facts.get('mode')=='inner_tool' and stage.endswith('_001'):
                feedback=read_json(self.workspace/facts['feedback'])
                output=self.workspace/facts['output'];code=output/f'tools/{facts["tool_id"]}.py'
                code.write_text('"""More documentation, same algorithm."""\n'+code.read_text())
                write_json(output/'proposal.json',{'hypothesis':'documentation only',
                    'evidence_refs':[feedback['cases']['cases'][0]['id']]})
                return {}
            return super().run(stage,template,facts)
    _,root,_=integration.run_fixture(tmp_path,agent=Agent,settings={'outer_rounds':1,'max_tools_per_outer':1,'tool_candidates_per_outer':1})
    session=read_json(root/'tasks/task_03_banana_plate/sessions/001/t001_result.json')
    assert len(session['offline_replay_reports'])==2
    assert any(x.get('stage','').endswith('_001') and 'rejected_candidate' in x
               for x in session['search_history'])


def test_scope_catalog_contains_no_calibration_refs(tmp_path,monkeypatch):
    monkeypatch.setattr(integration,'OursCampaign',c.OursCampaign)
    class Agent(FixtureAgent):
        def run(self,stage,template,facts):
            if facts.get('mode')=='inner_tool':
                feedback=read_json(self.workspace/facts['feedback'])
                cases=read_json(self.workspace/feedback['case_data'])
                allowed=set(facts['allowed_evidence_refs'])
                assert {e['seed'] for e in cases['executions']}=={1,3}
                assert {x['id'] for x in cases['cases']}<=allowed
                assert {x['id'] for x in cases['executions']}<=allowed
            return super().run(stage,template,facts)
    _,root,_=integration.run_fixture(tmp_path,agent=Agent,settings={'outer_rounds':1,'max_tools_per_outer':1,'tool_candidates_per_outer':1})
    task=root/'tasks/task_03_banana_plate'
    archive=read_json(task/'archive.json')
    private={x['id'] for x in archive['cases'] if x['seed'] in (2,4)}|{x['id'] for x in archive['executions'] if x['seed'] in (2,4)}
    for p in (task/'actors/tool_t001/workspace/inputs').glob('*actor*context.json'):
        assert not private.intersection(read_json(p)['allowed_evidence_refs'])


def test_bad_metadata_reuses_quarantined_tool_without_free_retry(tmp_path,monkeypatch):
    monkeypatch.setattr(integration,'OursCampaign',c.OursCampaign)
    class Agent(FixtureAgent):
        def run(self,stage,template,facts):
            if facts.get('mode')=='inner_tool' and stage.endswith('_001'):
                output=self.workspace/facts['output'];feedback=read_json(self.workspace/facts['feedback'])
                (output/f'tools/{facts["tool_id"]}.py').write_text('OFFSET = 1\ndef run(inputs): return inputs["x"] + OFFSET\n')
                write_json(output/'proposal.json',{'hypothesis':'fix offset','evidence_refs':[feedback['baseline']['version']]})
                return {}
            if facts.get('mode')=='inner_tool' and stage.endswith('_002'):
                output=self.workspace/facts['output'];feedback=read_json(self.workspace/facts['feedback'])
                assert facts['reused_invalid_draft']['stage'].endswith('_001')
                assert 'OFFSET = 1' in (output/f'tools/{facts["tool_id"]}.py').read_text()
                assert feedback['previous_submissions'][0]['status']=='invalid'
                write_json(output/'proposal.json',{'hypothesis':'fix offset','evidence_refs':[facts['allowed_evidence_refs'][0]]})
                return {}
            return super().run(stage,template,facts)
    _,root,report=integration.run_fixture(tmp_path,agent=Agent,settings={'outer_rounds':1,'max_tools_per_outer':1,'tool_candidates_per_outer':1})
    task=root/'tasks/task_03_banana_plate';session=read_json(task/'sessions/001/t001_result.json')
    assert [s['status'] for s in session['submissions']]==['invalid','complete','complete']
    assert len(session['offline_replay_reports'])==2 and session['closure_status']=='completed'
    draft=session['submissions'][0]['repair_draft']
    assert draft['files']['tools/t001.py']['sha256']
    assert report['costs']['inner_learning']['actor_attempts']==3


def test_frozen_file_violation_is_not_carried_into_repair(tmp_path,monkeypatch):
    monkeypatch.setattr(integration,'OursCampaign',c.OursCampaign)
    class Agent(FixtureAgent):
        def run(self,stage,template,facts):
            if facts.get('mode')=='inner_tool' and stage.endswith('_001'):
                super().run(stage,template,facts)
                output=self.workspace/facts['output']
                (output/'policy.py').write_text('raise RuntimeError("invalid frozen caller")\n')
                return {}
            if facts.get('mode')=='inner_tool' and stage.endswith('_002'):
                assert facts['reused_invalid_draft'] is None
                assert 'invalid frozen caller' not in (self.workspace/facts['output']/'policy.py').read_text()
            return super().run(stage,template,facts)
    _,root,_=integration.run_fixture(tmp_path,agent=Agent,settings={'outer_rounds':1,'max_tools_per_outer':1,'tool_candidates_per_outer':1})
    session=read_json(root/'tasks/task_03_banana_plate/sessions/001/t001_result.json')
    first=session['submissions'][0]
    assert first['status']=='invalid' and 'repair_draft' not in first
    assert first['repair_draft_error']


def test_insensitive_critic_is_repaired_and_candidates_share_new_epoch(tmp_path,monkeypatch):
    monkeypatch.setattr(integration,'OursCampaign',c.OursCampaign)
    class Agent(FixtureAgent):
        revisions=0
        def run(self,stage,template,facts):
            if self.role=='critic':
                diagnostic=read_json(self.workspace/facts['diagnostic_feedback'])
                if diagnostic.get('revision_reason'):
                    assert 'no responsive' in diagnostic['revision_reason']
                    training=read_json(self.workspace/facts['training_archive'])
                    revisions=read_json(self.workspace/facts['revision_evidence'])
                    assert revisions and {x['seed'] for x in training['executions']}=={1,3}
                    assert {x['case_id'] for x in revisions}<={x['id'] for x in training['cases']}
                    output=self.workspace/facts['output']
                    (output/'critic.py').write_text('def assess(inputs, output, context):\n return {"status":"pass","probability_success":None,"metrics":{"residual":abs(float(output))}}\n')
                    goals=read_json(self.workspace/facts['optimization_goal'])['evaluation_targets']
                    write_json(output/'evaluation_spec.json',{'purpose':'Independent scalar range residual fixture','metrics':{'residual':{'meaning':'distance outside zero range','direction':'min','unit':'dimensionless','reference_kind':'mathematical'}},'checks':[{'property':'range','metric':'residual','path':[],'minimum':0.,'maximum':0.,'evidence_refs':[training['cases'][0]['id']]}], 'target_coverage':[{'target':goal,'metrics':['residual'],'reason':'scalar residual measures the declared fixture offset'} for goal in goals], 'probability_model':{'kind':'none'},'unknown_when':['no task predictor']})
                    Agent.revisions+=1
                    return {}
            return super().run(stage,template,facts)
    _,root,report=integration.run_fixture(tmp_path,agent=Agent,settings={'outer_rounds':1,'max_tools_per_outer':1,'tool_candidates_per_outer':1})
    session=read_json(root/'tasks/task_03_banana_plate/sessions/001/t001_result.json')
    assert Agent.revisions==1
    assert session['critic']['checks']['verified_metrics']==['residual']
    reports=[read_json(p) for p in session['offline_replay_reports'].values()]
    assert len(reports)==2 and len({r['identity']['critic'] for r in reports})==1
    assert len(session['duplicate_candidates'])==1
    assert all(r['ece_pred'] is None for r in reports)
    assert all(r['diagnostic_regression_count']>0 for r in reports)
    assert len([e for e in report['history'][0]['budget']['events'].values() if e['kind']=='critic'])==2

import json
from pathlib import Path

from policies.ours.artifacts import read_json
from policies.ours.critic import split_archive
from tests.ours import test_integration as integration
from tests.ours.helpers import FixtureAgent, FixtureExecutor, discovery_plan, write_json

from policies.ours import campaign as c


def test_calibration_only_tool_is_not_advertised_and_missing_calls_is_valid(tmp_path,monkeypatch):
    monkeypatch.setattr(integration,'OursCampaign',c.OursCampaign)
    class Executor(FixtureExecutor):
        def evaluate(self,codes,seeds,output,phase,**kwargs):
            result=super().evaluate(codes,seeds,output,phase,**kwargs)
            if phase=='ours_development':
                for row in result['candidates']:
                    for trial in row['trials']:
                        if trial['instance_id'] not in (1,3) or not trial.get('program_workspace'):
                            continue
                        trace=self.task_tmp/Path(trial['program_workspace']).relative_to('/tmp')/'outputs/ours_trace'
                        for f in (trace/'calls/t003').glob('*.json'): f.unlink()
                        summary=read_json(trace/'summary.json')
                        summary['total_calls']-=summary['tools']['t003']['total']
                        del summary['tools']['t003']
                        write_json(trace/'summary.json',summary)
            return result
    class Agent(FixtureAgent):
        seen=0
        def run(self,stage,template,facts):
            if template=='outer.md':
                feedback=read_json(self.workspace/facts['feedback'])
                catalog=read_json(self.workspace/feedback['source_inventory'])
                entry=next(e for e in catalog['entries'] if e.get('tool_id')=='t003')
                assert entry['compatible_calls']==0 and entry['controller_ready'] is False
                plan=discovery_plan(feedback|{'catalogue':catalog})
                plan['tool_targets']=[t for t in plan['tool_targets'] if t['tool_id']!='t003']
                candidate=next(v for v in plan['tool_candidates'] if v['source_ref']=='tool:t003')
                candidate.update(disposition='blocked',blocker={'kind':'missing_calls'},reason='No training-side call reached this tool')
                write_json(self.workspace/facts['output']/'plan.json',plan)
                Agent.seen+=1
                return {}
            return super().run(stage,template,facts)
    _,root,report=integration.run_fixture(tmp_path,agent=Agent,executor=Executor,settings={'outer_rounds':1})
    assert Agent.seen==1 and report['mechanism_acceptance']['passed']
    task=root/'tasks/task_03_banana_plate';archive=read_json(task/'archive.json')
    assert {x['seed'] for x in archive['cases'] if x['tool_id']=='t003'}=={2,4}
    assert set(report['history'][0]['sessions'])=={'t001','t002'}
    assert not list((task/'model_stages').glob('*policy*.json'))


def test_planning_ids_are_training_only_without_trimming_controller_archive():
    archive={'cases':[{'id':'training','seed':1},{'id':'calibration','seed':2}],
             'executions':[{'id':'train_exec','seed':1,'case_ids':['training']},
                           {'id':'cal_exec','seed':2,'case_ids':['calibration']}]}
    controller=c.OursCampaign.__new__(c.OursCampaign)
    controller.seeds={'development':[1,2,3,4]}
    visible=controller._planning_archive({'archive':archive})
    assert [v['id'] for v in visible['cases']]==['training']
    assert [v['id'] for v in visible['executions']]==['train_exec']
    assert len(archive['cases'])==2 and len(archive['executions'])==2


def test_privileged_planning_uses_all_development_seeds_and_excludes_evaluation():
    archive = {'cases':[{'id':f'case{s}', 'seed':s, 'privileged':{'secret':'PRIVATE'}} for s in range(1,10)],
               'executions':[{'id':f'exec{s}', 'seed':s, 'case_ids':[f'case{s}']} for s in range(1,10)]}
    controller = c.OursCampaign.__new__(c.OursCampaign)
    controller.settings = {'inner_mode':'privileged'}
    controller.seeds = {'development':[1,2,3,4]}
    visible = controller._planning_archive({'archive':archive})
    assert {e['seed'] for e in visible['executions']} == {1,2,3,4}
    assert {e['seed'] for e in visible['cases']} == {1,2,3,4}
    assert all('privileged' not in case for case in visible['cases'])
    assert len(archive['executions']) == 9

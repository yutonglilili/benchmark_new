import copy
import json
from pathlib import Path

import pytest

from scripts.run_aspire_rolling_campaign import drive
from scripts.run_aspire_wave_campaign import _rolling_curator_workspace


def state():
    return {'tasks':{t:{'status':'pending'} for t in ['a','b','c','d']},
            'updates':[],'current_snapshot':None,'status':'running'}


def test_merge_then_refill_without_waiting_for_slow_task():
    s=state(); events=[]; launches={}
    def launch(t,e):
        events.append(('launch',t,e['input_snapshot']));launches[t]=copy.deepcopy(e)
    def poll(t):
        if t=='a' and 'c' not in launches:return None
        return 0
    def merge(t,e):
        events.append(('merge',t,e['merge_base']))
        return 'snapshot-'+t
    assert drive(s,capacity=2,launch=launch,poll=poll,merge=merge,save=lambda:None,sleep=lambda _:None)==0
    assert events[:4]==[('launch','a',None),('launch','b',None),('merge','b',None),('launch','c','snapshot-b')]
    assert launches['a']['input_snapshot'] is None
    assert s['tasks']['a']['input_snapshot'] is None
    assert len(s['updates'])==4


def test_resume_merge_reuses_recorded_parent_and_does_not_rerun_completed_task():
    s=state();s['tasks']={k:s['tasks'][k] for k in ['a','b']}
    calls=[]
    def fail(t,e):
        calls.append((t,e['merge_index'],e['merge_base']))
        raise RuntimeError('crash after snapshot publication')
    with pytest.raises(RuntimeError):
        drive(s,capacity=1,launch=lambda *a:None,poll=lambda t:0,merge=fail,save=lambda:None)
    resumed=json.loads(json.dumps(s))
    def merge(t,e):calls.append((t,e['merge_index'],e['merge_base']));return 'snapshot-'+t
    launched=[]
    drive(resumed,capacity=1,launch=lambda t,e:launched.append(t),poll=lambda t:0,
          merge=merge,save=lambda:None,sleep=lambda _:None)
    assert calls[:2]==[('a',1,None),('a',1,None)]
    assert launched==['b']
    assert len(resumed['updates'])==2


def test_infrastructure_failure_does_not_promote_or_start_replacement():
    s=state();launched=[];merged=[]
    rc=drive(s,capacity=2,launch=lambda t,e:launched.append(t),poll=lambda t:2 if t=='a' else 0,
             merge=lambda t,e:merged.append(t) or 'new',save=lambda:None,sleep=lambda _:None)
    assert rc==2 and s['status']=='blocked'
    assert launched==['a','b'] and merged==['b']
    assert s['tasks']['c']['status']=='pending'


def test_budget_exhaustion_refills_slot_without_promoting_or_retrying_task():
    s=state(); launched=[]; merged=[]
    rc=drive(s,capacity=1,launch=lambda t,e:launched.append(t),
             poll=lambda t:2 if t=='a' else 0,
             budget_exhausted=lambda t:t=='a',
             merge=lambda t,e:merged.append(t) or 'snapshot-'+t,
             save=lambda:None,sleep=lambda _:None)
    assert rc==2 and s['status']=='blocked'
    assert launched==['a','b','c','d']
    assert merged==['b','c','d']
    assert s['tasks']['a']['status']=='budget_exhausted'
    assert s['tasks']['a']['returncode']==2
    # Loading the terminal journal again must not rerun or promote failed work.
    drive(s,capacity=1,launch=lambda *a:pytest.fail('unexpected launch'),
          poll=lambda *a:pytest.fail('unexpected poll'),
          merge=lambda *a:pytest.fail('unexpected merge'),save=lambda:None)


def test_running_tasks_keep_snapshot_after_restart():
    s=state();s['tasks']={'a':{'status':'running','slot':0,'input_snapshot':'old'},
                        'b':{'status':'pending'}};s['current_snapshot']='newer'
    seen=[]
    drive(s,capacity=2,launch=lambda t,e:seen.append((t,e['input_snapshot'])),
          poll=lambda t:0,merge=lambda t,e:'latest-'+t,save=lambda:None,sleep=lambda _:None)
    assert s['tasks']['a']['input_snapshot']=='old'
    assert seen==[('b','latest-a')]


def test_curator_binding_path_stable_but_evidence_and_outputs_are_per_update(tmp_path):
    def archived(n):
        p=tmp_path/f'review{n}'
        for folder in ['inputs','evidence','outputs']:(p/folder).mkdir(parents=True)
        (p/'inputs/skill.md').write_text(f'library{n}')
        (p/'evidence/result.json').write_text(f'result{n}')
        return p
    first=archived(1);second=archived(2)
    a=_rolling_curator_workspace(tmp_path,first)
    (a/'outputs/skill-update.json').write_text('draft1')
    assert _rolling_curator_workspace(tmp_path,first)==a
    assert (a/'outputs/skill-update.json').read_text()=='draft1'
    b=_rolling_curator_workspace(tmp_path,second)
    assert b==a and (b/'inputs/skill.md').read_text()=='library2'
    assert not (b/'outputs/skill-update.json').exists()
    assert (first/'inputs/skill.md').read_text()=='library1'


def test_rolling_runtime_materializes_isolated_children_and_latest_snapshot(monkeypatch,tmp_path):
    import yaml
    from scripts import run_aspire_rolling_campaign as rolling
    from robolab.benchmark.unified import ROOT,resolve,aspire_manifest
    from robolab.benchmark.aspire_wave_manifest import load_wave_manifest
    from robolab.benchmark.skill_snapshot import snapshot_content_sha256
    cfg=resolve(ROOT/'configs/benchmark/default.yaml','aspire')
    cfg['selected_tasks']=cfg['selected_tasks'][:3]
    cfg['runtime'].update(gpu_ids=[0],workers_per_gpu=8)
    cfg['aspire']['tasks_per_gpu']=2
    cfg['aspire']['evolution']['max_iterations']=4
    cfg['aspire']['skill_library']={
        'mode':'cumulative_on_task_completion','initial_snapshot':'repository_seed',
        'update_trigger':'task_complete','running_task_visibility':'frozen_at_start',
        'merge':'campaign_long_skill_curator','conflict_policy':'promotion_review_required',
        'snapshot_after_each_task':True,'final_snapshot_frozen':True}
    path=tmp_path/'manifest.yaml';path.write_text(yaml.safe_dump(aspire_manifest(cfg)))
    manifest=load_wave_manifest(path)
    launches=[];closed=[]
    class Pool:
        def __init__(self,gpus,root):assert gpus==[0]
        def environment(self,env):return {**env,'TEST_SHARED_MPS':'1'}
        def close(self):closed.append(True)
    class Process:
        def __init__(self,cmd,**kw):
            self.pid=1234+len(launches)
            assert kw['env']['TEST_SHARED_MPS']=='1'
            launches.append(yaml.safe_load(Path(cmd[2]).read_text()))
        def poll(self):return 0
    def curate(**kw):
        root=tmp_path/f"snapshot{kw['wave_index']}";root.mkdir()
        (root/'skill.md').write_text('new skill')
        (root/'snapshot-manifest.json').write_text(json.dumps({'schema_version':1,
            'snapshot_id':root.name,'content_tree_sha256':snapshot_content_sha256(root)}))
        return rolling.wave._snapshot_reference(root)
    monkeypatch.setattr(rolling.wave.base,'MpsPool',Pool)
    monkeypatch.setattr(rolling.subprocess,'Popen',Process)
    monkeypatch.setattr(rolling,'_stop_owned_tree',lambda p:None)
    monkeypatch.setattr(rolling.wave,'_completed_task_snapshots',lambda *a:[])
    monkeypatch.setattr(rolling.wave,'curate_wave_snapshot',curate)
    assert rolling.run(manifest,tmp_path/'run',ROOT/'configs/agent_tools/services_local_models.yaml')==0
    assert len(launches)==3 and closed==[True]
    assert all(x['execution']['isaac_processes']==4 for x in launches)
    assert all(x['execution']['gpu_ids']==[0] for x in launches)
    assert 'initial_skill_snapshot' not in launches[0] and 'initial_skill_snapshot' not in launches[1]
    assert launches[2]['initial_skill_snapshot']['path']==str(tmp_path/'snapshot1')
    state=json.loads((tmp_path/'run/controller-state.json').read_text())
    assert state['status']=='complete' and len(state['updates'])==3

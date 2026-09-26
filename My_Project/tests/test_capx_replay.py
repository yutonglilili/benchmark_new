import importlib
import json
from types import SimpleNamespace

import pytest

from robolab.benchmark.capx_replay import load_replay
from test_capx_bounded_rounds import bounded, Env, run


def source(tmp_path):
    root=tmp_path/'original';(root/'trial_01').mkdir(parents=True)
    (root/'benchmark_results.json').write_text('{}')
    (root/'bounded_rounds.json').write_text(json.dumps({'execution_seconds':600,'rounds':[
        {'round':1,'status':'executed'}, {'round':2,'status':'generation_timeout'},
        {'round':3,'status':'execution_timeout'}]}))
    (root/'trial_01/all_responses.json').write_text(json.dumps([
        {'round':1,'code_blocks':['x=1','y=2']}, {'round':3,'code_blocks':['x+=1']}]))
    return root


def test_exact_code_and_missing_round_rejected(tmp_path):
    p=source(tmp_path);d=load_replay(p)
    assert d['rounds'][0]['code']=='x=1\n\ny=2'
    assert d['rounds'][1]['code'] is None
    (p/'trial_01/all_responses.json').write_text('[]')
    with pytest.raises(ValueError,match='Missing original code'):load_replay(p)


def test_replay_has_no_generation_and_preserves_scene(bounded, monkeypatch, tmp_path):
    p=source(tmp_path);monkeypatch.setenv('CAPX_REPLAY_SOURCE',str(p))
    module=importlib.import_module('capx.envs.replay_trial')
    def forbidden(*args,**kwargs):raise AssertionError('No model query allowed')
    monkeypatch.setattr(module.native,'_query_initial_code',forbidden)
    monkeypatch.setattr(module.native,'_handle_multi_turn_step',forbidden)
    class Fixed(Env):
        def __init__(self):super().__init__();self.codes=[]
        def step(self,code):self.codes.append(code);return super().step(code)
    env=Fixed();run(module,env,tmp_path/'out')
    assert env.resets==1 and env.codes==['x=1\n\ny=2','x+=1']
    rows=json.loads((tmp_path/'out/replay_rounds.json').read_text())
    assert [x['round'] for x in rows]==[1,2,3]
    assert rows[1]['status']=='skipped_original_generation_timeout'


def test_replay_exports_short_episode_tail_once(bounded, monkeypatch, tmp_path):
    p=source(tmp_path);monkeypatch.setenv('CAPX_REPLAY_SOURCE',str(p))
    module=importlib.import_module('capx.envs.replay_trial')
    env=Env()
    exported=[]
    class Recorder:
        episode_index = None
        def set_episode_index(self, index):
            self.episode_index = index
        def export_episodes(self):
            # The final partial buffer must be exported after all code rounds.
            rows=json.loads((tmp_path/'out/replay_rounds.json').read_text())
            assert len(rows)==3 and rows[-1]['status']=='executed'
            assert self.episode_index == 0
            (tmp_path/'out/data.hdf5').touch()
            exported.append(True)
    env.low_level_env._backend=SimpleNamespace(env=SimpleNamespace(recorder_manager=Recorder()))
    run(module,env,tmp_path/'out')
    assert exported==[True]
    assert env.resets==1
    assert json.loads((tmp_path/'out/trajectory_finalization.json').read_text())['status']=='exported'

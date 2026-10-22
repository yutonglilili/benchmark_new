from pathlib import Path
import yaml
from scripts.aspire import run_aspire_experiment as experiment


def test_three_batches_transfer_only_the_previous_skill_library(tmp_path,monkeypatch):
    path=tmp_path/'experiment.yaml'
    path.write_text(yaml.safe_dump({'config':'configs/benchmark/default.yaml',
        'batches':{'single_skill':['task_a'],'multi_skill':['task_b'],'zero_shot':['task_c']}}))
    calls=[]
    monkeypatch.setattr(experiment,'benchmark',lambda argv:calls.append(argv) or 0)
    assert experiment.main([str(path),'--output',str(tmp_path/'run')])==0
    assert len(calls)==3 and '--skill-library' not in calls[0]
    assert calls[1][calls[1].index('--skill-library')+1].endswith('single_skill/aspire/skill-library/frozen')
    assert calls[2][calls[2].index('--skill-library')+1].endswith('multi_skill/aspire/skill-library/frozen')
    assert calls[2][calls[2].index('--architecture')+1]=='aspire-transfer'

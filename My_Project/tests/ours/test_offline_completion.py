"""Completion publication and process reaping are different events."""
import json
from pathlib import Path

import pytest

import policies.ours.offline as offline
from policies.ours.config import resolve_method
from policies.ours.offline_worker import publish_result


@pytest.mark.parametrize('response', [{'status':'ok','output':6.0},
                                    {'status':'error','error':'original candidate failure'}])
def test_completed_call_is_not_a_timeout_while_the_supervisor_is_exiting(tmp_path, monkeypatch, response):
    source=tmp_path/'tool.py';source.write_text('def run(inputs): return 6.0\n')
    # Simulate the real result being complete before the deadline, followed by
    # a delayed kernel reap. No new worker invocation or relaxed limit is used.
    class Process:
        pid=99999999
        returncode=0
        def __init__(self, command, **kwargs):
            job=Path(kwargs['stdout'].name).parent
            publish_result(job/'scratch/result.json',json.dumps(response))
        def poll(self):return None
        def wait(self, **kwargs):return 0
    monkeypatch.setattr(offline.subprocess,'Popen',Process)
    monkeypatch.setattr(offline.os,'killpg',lambda *args:None)
    ticks=iter([0.,60.])
    monkeypatch.setattr(offline.time,'monotonic',lambda:next(ticks))
    result=offline.OfflineRunner(resolve_method({})).tool(source,{'inputs':{}})
    assert result['status']==response['status']
    assert {k:v for k,v in result.items() if k!='seconds'}==response


def test_unfinished_computation_still_hits_the_original_deadline(tmp_path, monkeypatch):
    source=tmp_path/'tool.py';source.write_text('def run(inputs): return 6.0\n')
    class Process:
        pid=99999999
        returncode=0
        def __init__(self,*args,**kwargs):pass
        def poll(self):return None
        def wait(self,**kwargs):return 0
    monkeypatch.setattr(offline.subprocess,'Popen',Process)
    monkeypatch.setattr(offline.os,'killpg',lambda *args:None)
    ticks=iter([0.,60.,60.])
    monkeypatch.setattr(offline.time,'monotonic',lambda:next(ticks))
    result=offline.OfflineRunner(resolve_method({})).tool(source,{'inputs':{}})
    assert result['status']=='timeout'

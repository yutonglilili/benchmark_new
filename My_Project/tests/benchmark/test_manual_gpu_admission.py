"""Real process leases must enforce capacity even before Isaac exec is visible."""
from concurrent.futures import ThreadPoolExecutor
import os
import subprocess
import sys
import threading
import time

from scripts.manual import gpu_admission


def test_independent_suites_share_one_slot_before_child_exec_is_identifiable(tmp_path,monkeypatch):
    monkeypatch.setattr(gpu_admission,'isaac_workers_on_gpu',lambda _:set())
    stop=threading.Event();children=[]
    def launch():
        return gpu_admission.spawn_when_available(tmp_path,'5',1,
            [sys.executable,'-c','import time; time.sleep(30)'],
            env=dict(os.environ),cwd=tmp_path,stdout=subprocess.DEVNULL,stop_event=stop)
    try:
        first=launch();children.append(first)
        with ThreadPoolExecutor(max_workers=1) as executor:
            pending=executor.submit(launch)
            time.sleep(.2)
            assert not pending.done()
            first.terminate();first.wait(timeout=5)
            second=pending.result(timeout=5);children.append(second)
            assert second.pid!=first.pid
            assert second.poll() is None
    finally:
        stop.set()
        for child in children:
            if child.poll() is None:child.terminate()
            child.wait(timeout=5)


def test_existing_isaac_worker_blocks_admission_and_stop_does_not_kill_it(tmp_path,monkeypatch):
    legacy=subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)'])
    monkeypatch.setattr(gpu_admission,'isaac_workers_on_gpu',lambda _:{legacy.pid})
    stop=threading.Event()
    timer=threading.Timer(.2,stop.set);timer.start()
    try:
        child=gpu_admission.spawn_when_available(tmp_path,'5',1,
            [sys.executable,'-c','raise RuntimeError("must never launch")'],
            env=dict(os.environ),cwd=tmp_path,stdout=subprocess.DEVNULL,stop_event=stop)
        assert child is None
        assert legacy.poll() is None
    finally:
        timer.cancel();legacy.terminate();legacy.wait(timeout=5)

"""Share a physical GPU worker cap across independent manual suites.

File locking covers counting and spawning. PID/create-time leases also count
children during the short interval before exec exposes their Isaac command.
Existing Isaac children are counted and allowed to finish normally.
"""
import fcntl
import json
from pathlib import Path
import subprocess

import psutil


def live_identity(pid,created):
    try:
        process=psutil.Process(pid)
        return process.status()!=psutil.STATUS_ZOMBIE and abs(process.create_time()-created)<.01
    except psutil.NoSuchProcess:
        return False


def isaac_workers_on_gpu(aliases):
    found=set()
    for process in psutil.process_iter(['pid','cmdline','status']):
        try:
            command=process.info['cmdline'] or []
            if process.info['status']==psutil.STATUS_ZOMBIE:
                continue
            if any(arg.endswith('/run_manual_single_skill.py') for arg in command):
                if process.environ().get('CUDA_VISIBLE_DEVICES') in aliases:
                    found.add(process.pid)
        except (psutil.NoSuchProcess,psutil.AccessDenied):
            continue
    return found


def spawn_when_available(directory,gpu,limit,command,*,env,cwd,stdout,stop_event,poll_seconds=2.):
    directory=Path(directory)
    directory.mkdir(parents=True,exist_ok=True)
    lock=directory/f'gpu{gpu}.lock'
    path=directory/f'gpu{gpu}.json'
    aliases={str(gpu),env.get('CUDA_VISIBLE_DEVICES',str(gpu))}
    while not stop_event.is_set():
        with lock.open('a') as handle:
            fcntl.flock(handle,fcntl.LOCK_EX)
            state=json.loads(path.read_text()) if path.exists() else {'limit':limit,'leases':[]}
            if state['limit']!=limit:
                raise ValueError(f'GPU {gpu}: inconsistent shared worker limits')
            leases=[lease for lease in state['leases'] if live_identity(lease['pid'],lease['create_time'])]
            occupied=isaac_workers_on_gpu(aliases)|{lease['pid'] for lease in leases}
            if len(occupied)<limit and not stop_event.is_set():
                child=subprocess.Popen(command,cwd=cwd,env=env,stdout=stdout,
                                       stderr=subprocess.STDOUT,start_new_session=True)
                try:
                    process=psutil.Process(child.pid)
                    leases.append({'pid':child.pid,'create_time':process.create_time()})
                except psutil.NoSuchProcess:
                    pass
                state['leases']=leases
                temporary=path.with_suffix('.json.tmp')
                temporary.write_text(json.dumps(state,indent=2)+'\n')
                temporary.replace(path)
                return child
            state['leases']=leases
            temporary=path.with_suffix('.json.tmp')
            temporary.write_text(json.dumps(state,indent=2)+'\n')
            temporary.replace(path)
        stop_event.wait(poll_seconds)
    return None

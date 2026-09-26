"""Completion-driven ASPIRE scheduling with immutable per-task skill inputs."""
from __future__ import annotations

import copy
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from robolab.benchmark.aspire_wave_manifest import AspireWave, AspireWaveManifest
from robolab.benchmark.skill_snapshot import load_skill_snapshot_reference, skill_snapshot_reference_to_dict
from scripts import run_aspire_wave_campaign as wave


def drive(state, *, capacity, launch, poll, merge, save, sleep=time.sleep,
          budget_exhausted=lambda task_id: False):
    """Journal before effects; merge one completed task before filling its slot."""
    tasks = state['tasks']
    while True:
        for task_id, entry in tasks.items():
            if entry['status'] != 'running':
                continue
            result = poll(task_id)
            if result is None:
                continue
            state['completion_counter'] = state.get('completion_counter', 0) + 1
            entry.update(status='ready' if result == 0 else 'failed', returncode=result,
                         completion_order=state['completion_counter'])
            if result != 0 and budget_exhausted(task_id):
                # A frozen task budget is terminal for that task, not a shared
                # infrastructure outage. Keep it unpromoted and fill its slot.
                entry['status'] = 'budget_exhausted'
            elif result != 0:
                state['admission_blocked'] = True
            save()
        ready = sorted((k for k, v in tasks.items() if v['status'] in {'ready', 'merging'}),
                       key=lambda k: tasks[k]['completion_order'])
        if ready:
            task_id = ready[0]
            entry = tasks[task_id]
            if entry['status'] == 'ready':
                entry.update(status='merging', merge_index=len(state['updates']) + 1,
                             merge_base=state.get('current_snapshot'))
                save()
            snapshot = merge(task_id, entry)
            # Publishing a snapshot and committing the pointer are separate;
            # replaying merge after a crash must reuse the same sealed snapshot.
            entry.update(status='complete', output_snapshot=snapshot)
            state['current_snapshot'] = snapshot
            state['updates'].append({'task_id':task_id, 'index':entry['merge_index'],
                                     'input_snapshot':entry['merge_base'], 'output_snapshot':snapshot})
            save()
            # Refill below before reviewing another completion. Existing tasks
            # keep their recorded launch snapshot even when the pointer changes.
        occupied = {v['slot'] for v in tasks.values() if v['status'] in {'running','ready','merging'}}
        if not state.get('admission_blocked'):
            for slot in range(capacity):
                if slot in occupied:
                    continue
                task_id = next((k for k,v in tasks.items() if v['status']=='pending'), None)
                if task_id is None:
                    break
                entry = tasks[task_id]
                entry.update(status='running', slot=slot, input_snapshot=state.get('current_snapshot'))
                save()
                launch(task_id, entry)
        unfinished = [v['status'] for v in tasks.values() if v['status'] != 'complete']
        if not unfinished:
            state['status'] = 'complete'; save(); return 0
        if not any(s in {'running','ready','merging'} for s in unfinished):
            state['status'] = 'blocked'; save(); return 2
        if not ready:
            sleep(0.25)


def _stop_owned_tree(process):
    """Stop isolated descendants as well as their separately sessioned parents."""
    import psutil
    try:
        parent = psutil.Process(process.pid)
        owned = [parent, *parent.children(recursive=True)]
    except psutil.NoSuchProcess:
        return
    owned = [p for p in owned if p.uids().real == os.getuid()]
    for p in owned:
        try: p.terminate()
        except psutil.NoSuchProcess: pass
    _, alive = psutil.wait_procs(owned, timeout=10)
    for p in alive:
        try: p.kill()
        except psutil.NoSuchProcess: pass
    psutil.wait_procs(alive, timeout=5)


def run(manifest, root, service_config, *, resume=False):
    wave._prepare_root(manifest, root, service_config)
    lock = (root/'controller.lock').open('a+')
    fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    state_path = root/'controller-state.json'
    if resume and not state_path.is_file():
        raise RuntimeError('cannot resume rolling campaign without state')
    state = json.loads(state_path.read_text()) if state_path.is_file() else {
        'schema_version':1,'mode':'completion_driven','status':'running',
        'tasks':{t['task_id']:{'status':'pending'} for t in manifest.tasks},
        'updates':[], 'current_snapshot':None}
    if set(state['tasks']) != {t['task_id'] for t in manifest.tasks}:
        raise RuntimeError('rolling task inventory changed')
    # JSON writers sort keys; restore manifest queue order on every restart.
    state['tasks'] = {t['task_id']:state['tasks'][t['task_id']] for t in manifest.tasks}
    if resume:
        state.pop('admission_blocked', None)
        for entry in state['tasks'].values():
            if entry['status'] == 'failed':
                entry['status'] = 'running'  # Same frozen manifest and partial artifacts.
    tasks = {t['task_id']:t for t in manifest.tasks}
    capacity = manifest.payload['wave_size']
    gpus = manifest.payload['execution']['gpu_ids']
    processes, streams = {}, {}
    pool = None
    state['status'] = 'running'
    def save(): wave.base.write_json(state_path,state)
    def reference(record):
        if record is None: return None
        return load_skill_snapshot_reference({k:record[k] for k in
            ('path','snapshot_manifest_sha256','content_tree_sha256')},project_root=wave.PROJECT_ROOT)
    def task_wave(task_id):
        return AspireWave('task_'+task_id,'mixed_foundation','repository_seed',
                          task_id+'_final',(tasks[task_id],))
    def task_manifest(task_id, entry):
        payload = copy.deepcopy(manifest.payload)
        payload['execution'].update(gpu_ids=[gpus[entry['slot'] % len(gpus)]],
                                    tasks_parallel=1,tasks_per_gpu=1)
        payload['scheduler']['agent_workers_per_wave'] = 1
        adapted = AspireWaveManifest(manifest.path,payload,(task_wave(task_id),))
        task_root = root/'rolling'/task_id
        path = wave.materialize_wave_manifest(adapted,task_wave(task_id),root=root,
            output=task_root/'resolved-manifest.yaml',input_snapshot=reference(entry['input_snapshot']))
        return path, task_root/'campaign'
    def launch(task_id, entry):
        path,campaign = task_manifest(task_id,entry)
        entry.update(resolved_manifest=str(path), campaign_root=str(campaign), gpu=gpus[entry['slot'] % len(gpus)])
        command = [sys.executable,str(wave.PROJECT_ROOT/'scripts/run_aspire_parallel_campaign.py'),
                   str(path),'--campaign-root',str(campaign),'--service-config',str(service_config)]
        if campaign.exists() and any(campaign.iterdir()): command.append('--resume')
        log = path.parent/'controller.log'
        stream = log.open('a',buffering=1); streams[task_id]=stream
        processes[task_id] = subprocess.Popen(command,cwd=wave.PROJECT_ROOT,env=pool.environment(dict(os.environ)),
            stdout=stream,stderr=subprocess.STDOUT,start_new_session=True)
        entry['pid'] = processes[task_id].pid; save()
    def poll(task_id):
        if task_id not in processes: launch(task_id,state['tasks'][task_id])
        result = processes[task_id].poll()
        if result is not None: streams[task_id].close()
        return result
    def budget_exhausted(task_id):
        path = (root/'rolling'/task_id/'campaign'/'children'/task_id/'controller-state.json')
        try:
            task = json.loads(path.read_text())['tasks'][task_id]
        except (OSError, ValueError, KeyError, TypeError):
            return False
        return (task.get('status') == 'blocked'
                and str(task.get('reason', '')).startswith(
                    'EvoSearch generation stage deadline exhausted;'))
    def merge(task_id, entry):
        resolved,campaign = task_manifest(task_id,entry)
        task_snapshots = wave._completed_task_snapshots(resolved,campaign,reference(entry['input_snapshot']))
        parent = reference(entry['merge_base'])
        update_wave = AspireWave('completion_'+str(entry['merge_index']), 'mixed_foundation',
                                 'latest_committed', f"completion_{entry['merge_index']:03d}",(tasks[task_id],))
        snapshot = wave.curate_wave_snapshot(manifest=manifest,root=root,state=state,state_path=state_path,
            wave=update_wave,wave_index=entry['merge_index'],campaign_root=campaign,
            base_library=parent.path if parent else wave.REPOSITORY_SKILLS,
            input_snapshot=parent,task_snapshots=task_snapshots)
        return skill_snapshot_reference_to_dict(snapshot)
    try:
        # Validate all committed snapshot references before launching any task.
        reference(state.get('current_snapshot'))
        for entry in state['tasks'].values():
            reference(entry.get('input_snapshot'))
            reference(entry.get('output_snapshot'))
        pool = wave.base.MpsPool(gpus,root/'mps')
        save()
        result = drive(state,capacity=capacity,launch=launch,poll=poll,merge=merge,save=save,
                       budget_exhausted=budget_exhausted)
        wave.base.write_json(root/'final-report.json',{
            'schema_version':1,'mode':'completion_driven','status':state['status'],
            'tasks':state['tasks'],'skill_updates':state['updates'],
            'final_skill_snapshot':state.get('current_snapshot')})
        return result
    except BaseException as exc:
        state.update(status='interrupted' if isinstance(exc,KeyboardInterrupt) else 'blocked',reason=str(exc))
        save(); raise
    finally:
        # Cleanup runs on all roots while they still own their descendants.
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1,len(processes))) as executor:
            list(executor.map(_stop_owned_tree,processes.values()))
        for stream in streams.values(): stream.close()
        if pool is not None: pool.close()
        lock.close()

"""Explicit, audited native-tool migration for interrupted ASPIRE Evo sessions."""
import argparse
import fcntl
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from robolab.benchmark.model_policy import _json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--tasks', nargs='+', required=True)
    parser.add_argument('--reason', required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    root = args.output.resolve(strict=True)
    frozen = json.loads((root/'resolved.json').read_text())
    if frozen['architecture'] != 'aspire' or frozen['model']['provider'] != 'deepseek_harness':
        raise ValueError('Only ASPIRE Harness runs are supported')
    selected = {task['task_id'] for task in frozen['selected_tasks']}
    if not set(args.tasks) <= selected:
        raise ValueError('Migration tasks are outside the frozen cohort')
    journal = root/'tool-backend-migration.json'
    if journal.exists():
        raise ValueError('Migration journal already exists; inspect it rather than overwrite it')
    plan = []
    locks = []
    try:
        for task in args.tasks:
            actor = root/'aspire/tasks'/task/'actors/evo'
            home = actor/'harness'
            path = home/'binding.json'
            if not path.exists():
                continue  # Unstarted sessions will use native tools from turn one.
            lock = (home/'owner.lock').open('a')
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            locks.append(lock)
            state = json.loads((actor/'session.json').read_text())
            binding = json.loads(path.read_text())
            if binding.get('tool_backend') is not None:
                raise ValueError('Expected the legacy shared-tool binding: '+str(path))
            stages = {k:v for k,v in state['stages'].items() if v['status']=='interrupted'}
            if (not stages or any(v['status']=='running' for v in state['stages'].values())
                    or binding['session_id'] != state['session_id']
                    or binding['workspace'] != str(actor/'workspace')):
                raise ValueError('Session is not a checked interrupted actor: '+task)
            for stage in stages.values():
                if not 0 < stage.get('remaining_seconds',0) <= sum(stage['time_budget'].values()):
                    raise ValueError('Missing/invalid remaining stage budget: '+task)
            history = list((home/'sessions').rglob('session.v3.jsonl'))
            if len(history)!=1:
                raise ValueError('Expected one task-local native Harness history')
            with history[0].open() as stream:
                header = json.loads(next(stream))
            if header['id'] != state['session_id'] or header['cwd'] != binding['workspace']:
                raise ValueError('Harness history identity mismatch')
            plan.append({'task':task,'session_id':state['session_id'],'after_turn':state['turns'],
                         'from_backend':'shared-workspace-v1','to_backend':'harness-native-v1',
                         'previous_binding':binding,
                         'previous_binding_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                         'session_state_sha256':hashlib.sha256((actor/'session.json').read_bytes()).hexdigest(),
                         'history_sha256':hashlib.sha256(history[0].read_bytes()).hexdigest(),
                         'remaining_seconds':{k:v['remaining_seconds'] for k,v in stages.items()},
                         'actor':str(actor)})
        record = {'time':time.time(),'reason':args.reason,'from_backend':'shared-workspace-v1',
                  'to_backend':'harness-native-v1','frozen_config_sha256':frozen['config_sha256'],
                  'tasks':args.tasks,'actors':plan,'status':'prepared'}
        if args.apply:
            _json(journal,record)
            for item in plan:
                home = Path(item['actor'])/'harness'
                _json(home/'tool-migration.json',item)
                _json(home/'binding.json',item['previous_binding'] | {'tool_backend':'harness-native-v1'})
            record['status']='complete'
            _json(journal,record)
        print(json.dumps({'status':record['status'],'actors':[{k:v for k,v in x.items() if k in
            {'task','session_id','after_turn','remaining_seconds'}} for x in plan]},ensure_ascii=False,indent=2))
    finally:
        for lock in locks:
            lock.close()


if __name__ == '__main__':
    main()

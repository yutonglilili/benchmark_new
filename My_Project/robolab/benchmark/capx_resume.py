"""Resume CAP-X seeds while preserving completed results and failed evidence."""
import json
from pathlib import Path
import shutil
import time
import uuid


def prepare_resume(config, root, state, validate):
    root = Path(root)
    expected = {f"{task['task_id']}/seed_{seed}"
                for task in config['selected_tasks']
                for seed in config['seeds']['evaluation']}
    retry = []
    # Validate all existing results before moving any files.
    for key, record in state['tasks'].items():
        if key not in expected:
            raise RuntimeError(f'unexpected resume instance: {key}')
        task, seed_name = key.split('/')
        out = root/'capx'/task/seed_name
        if Path(record['output']).resolve() != out.resolve():
            raise RuntimeError(f'resume output path mismatch: {key}')
        valid, detail = validate(out, out/'pilot.log', int(seed_name.removeprefix('seed_')))
        if config.get('series'):
            from .frozen_trials import reconcile
            outcome=reconcile(config,root,record,task,int(seed_name[5:]),valid,detail)
            if outcome:
                record.update(status=outcome)
                continue
            if record['status'] not in ('running','infrastructure_failed'):
                raise RuntimeError(f'Missing terminal evidence: {key}')
        if record['status'] == 'complete':
            if not valid:
                raise RuntimeError(f'resume evidence invalid: {key}: {detail}')
        elif record['status'] in ('running', 'infrastructure_failed', 'trial_timeout'):
            # A controller can stop after results are written but before state
            # is committed. Preserve that valid completion as well.
            if valid:
                record.update(status='complete', recovered_on_resume=True)
            else:
                retry.append(key)
        else:
            raise RuntimeError(f'unknown resume status: {key}: {record["status"]}')
    if retry:
        archive = root/'history'/('resume_' + time.strftime('%Y%m%d-%H%M%S') + '_' + uuid.uuid4().hex[:8])
        archive.mkdir(parents=True)
        (archive/'capx-state-before.json').write_text(json.dumps(state, indent=2))
        manifest = {'time': time.time(), 'retry': retry, 'preserved':
                    [k for k, v in state['tasks'].items() if v['status'] == 'complete']}
        (archive/'manifest.json').write_text(json.dumps(manifest, indent=2))
        for key in retry:
            task, seed_name = key.split('/')
            # Launcher evidence and native evaluator artifacts use sibling trees.
            for source in (root/'capx'/task/seed_name,
                           root/'capx'/task/config['model']['name'].replace('/', '_')/seed_name):
                if source.exists():
                    target = archive/source.relative_to(root)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(source), str(target))
            del state['tasks'][key]
        state.setdefault('resume_history', []).append(str(archive))
    return state

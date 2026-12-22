#!/usr/bin/env python3
"""Run unchanged ASPIRE evolution from a checked, completed Fix snapshot."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from robolab.benchmark.aspire import AspireCampaign
from robolab.benchmark.aspire_execution import write_json
from robolab.benchmark.fix_import import prepare_fix, checked_copy, completed_fix_selection
from robolab.benchmark.readonly_evidence import bind_task_tmp


def bind_imported_task_workspaces(root, task_id):
    """Create binding metadata without generating a Fix actor/session."""
    task_root = Path(root) / 'tasks' / task_id
    for role in ('fix', 'evo'):
        workspace = task_root / 'actors' / role / 'workspace'
        workspace.mkdir(parents=True, exist_ok=True)
        bind_task_tmp(workspace, task_root / 'tmp')


class AspireFixContinuation(AspireCampaign):
    phases = ('evo',)

    def __init__(self, config, root, *, source, task_selection=None, **kwargs):
        root = Path(root)
        experiment = root.parent
        imports = prepare_fix(source, experiment, config)
        catalog = yaml.safe_load((ROOT / config['tasks']).read_text())['tasks']
        selection = task_selection or completed_fix_selection(source, catalog, [t['task_id'] for t in config['selected_tasks']])
        if selection['eligible_task_ids'] != [t['task_id'] for t in config['selected_tasks']]:
            raise ValueError('completed Fix selection differs from the evolution task cohort')
        write_json(experiment / 'fix-task-selection.json', selection)
        skills = root / 'skill-library/working'
        if not skills.exists():
            shutil.copytree(experiment / 'imported/skills', skills)
            for path in (skills, *skills.rglob('*')):
                path.chmod(path.stat().st_mode | (0o700 if path.is_dir() else 0o600))
        for task in config['selected_tasks']:
            tid = task['task_id']
            development = root / 'tasks' / tid / 'development'
            names = ['fix_code.py']
            if config.get('series'):
                names += ['fix_code.py.context.json','fix-development.json']
            if imports['tasks'][tid].get('findings'):
                names.append('findings.md')
            for name in names:
                checked_copy(experiment / 'imported/tasks' / tid / name, development / name)
            # Import code/findings only. New runs collect their own public scene
            # under the current renderer; an old Fix image is not a fresh one.
        self.imports = imports
        super().__init__(config, root, **kwargs)
        for task in config['selected_tasks']:
            bind_imported_task_workspaces(root, task['task_id'])
        state_path = root / 'state.json'
        if not state_path.exists():
            write_json(state_path, {'tasks': {t['task_id']: {'fix': 'complete',
                'fix_origin': 'imported_completed_snapshot'} for t in config['selected_tasks']}})

    def evo(self, task, executor):
        root = self.root / 'tasks' / task['task_id']
        fix = root / 'development/fix_code.py'
        self.capture_scene(root, executor)
        # Rerun the unchanged baseline under today's runtime. Historical scores
        # are never substituted for current development or comparison results.
        baseline = executor.evaluate({'fix': fix}, self.seeds['development'],
                                     root / 'development/fix-baseline', 'aspire_fix_loop')
        if not all(row['complete'] for row in baseline['candidates']):
            raise RuntimeError('Imported Fix baseline simulation is incomplete; see trial infrastructure errors')
        return super().evo(task, executor)

    def capture_scene(self, root, executor):
        """Use the native observation-only scene step, without regenerating Fix.

        An already started legacy run keeps its established inputs. Never swap
        its scene files while resuming an Agent's existing stage/deadline.
        """
        development = root / 'development'
        scene = development / 'scene'
        provenance = development / 'scene-provenance.json'
        if scene.exists() and not provenance.exists():
            write_json(provenance, {'mode': 'legacy_existing_scene',
                'scope': 'Preserved existing run inputs; not recaptured or relabeled as current'})
            return
        if provenance.exists() and json.loads(provenance.read_text())['mode'] == 'legacy_existing_scene':
            return
        program = development / 'scene.py'
        content = 'get_env_observation()\nRESULT = False\n'
        if program.exists() and program.read_text() != content:
            raise ValueError('Scene observation program changed; preserve its original evidence')
        if not program.exists():
            program.parent.mkdir(parents=True, exist_ok=True)
            program.write_text(content)
        record = {'mode': 'current_runtime_public_observation', 'status': 'pending',
            'requested_instance_ids': [self.seeds['development'][0]],
            'program_sha256': hashlib.sha256(program.read_bytes()).hexdigest(),
            'scope': 'Observation only; no Fix model call or additional evolutionary candidate'}
        if provenance.exists():
            previous = json.loads(provenance.read_text())
            if any(previous.get(key) != record[key] for key in ('mode', 'requested_instance_ids', 'program_sha256')):
                raise ValueError('Scene input identity changed')
        write_json(provenance, record)
        result = executor.evaluate({'scene': program}, record['requested_instance_ids'],
                                   scene, 'aspire_fix_loop', media=True)
        rows = result.get('candidates', [])
        if not rows or not all(row.get('complete') and row.get('execution_success_count') for row in rows):
            raise RuntimeError('Current public scene observation is incomplete; see trial infrastructure errors')
        write_json(provenance, record | {'status': 'complete'})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, add_help=False)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--config', type=Path, default=ROOT/'configs/benchmark/default.yaml')
    parser.add_argument('--tasks', nargs='+')
    args, remaining = parser.parse_known_args(argv)
    if '--architecture' in remaining:
        parser.error('architecture is fixed to aspire')
    import robolab.benchmark.aspire as aspire
    from functools import partial
    from scripts.benchmark import main as benchmark_main
    document = yaml.safe_load(args.config.read_text())
    catalog = yaml.safe_load((ROOT / document['tasks']).read_text())['tasks']
    selection = completed_fix_selection(args.source, catalog, args.tasks)
    if '--series-manifest' in remaining and (selection.get('skipped_tasks') or selection['eligible_task_ids'] != [t['task_id'] for t in catalog]):
        parser.error('Series continuation requires every completed Fix')
    original = aspire.AspireCampaign
    aspire.AspireCampaign = partial(AspireFixContinuation, source=args.source, task_selection=selection)
    try:
        return benchmark_main([*remaining, '--architecture', 'aspire', '--config', str(args.config),
                               '--tasks', *selection['eligible_task_ids']])
    finally:
        aspire.AspireCampaign = original


if __name__ == '__main__':
    raise SystemExit(main())

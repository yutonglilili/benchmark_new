"""Ours-owned trusted resident; shared trial engine/API remain unchanged."""
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

from robolab.benchmark.aspire_execution import (
    ROOT, TrialExecutor, ResidentReplayExecutor, _RESIDENT_LOCK, _RESIDENT_PROCESSES, gpu_environment)
from policies.ours_family.execution import OursTrialExecutor as PublicTrialExecutor


class FactResidentExecutor(ResidentReplayExecutor):
    def __init__(self, *args, source_snapshot=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.source_snapshot = Path(source_snapshot).resolve() if source_snapshot else None
        from robolab.benchmark.storage import method_snapshot_allowed
        if self.source_snapshot and (not method_snapshot_allowed(self.source_snapshot, ROOT)
                                     or not (self.source_snapshot / 'resident.py').is_file()):
            raise ValueError('test source snapshot must be an Ours package under experiment storage')

    def _start(self):
        if self.process is not None and self.process.poll() is None:
            return self.process
        if self.process is not None: self.close(force=True)
        with _RESIDENT_LOCK:
            if self.cancelled is not None and self.cancelled.is_set():
                raise InterruptedError('Campaign cancelled')
            from robolab.benchmark.workspace_tools import _sandbox_directory
            runtime = _sandbox_directory()
            from robolab.eval.runtime_setup import NUMERIC_ENVIRONMENT
            environment = dict(os.environ, ROBOLAB_POLICY_RUNTIME_DIR=runtime.name,
                               **NUMERIC_ENVIRONMENT)
            if self.gpu_id is not None: environment = gpu_environment(environment, self.gpu_id)
            command = [sys.executable, '-m', 'policies.ours.resident']
            if self.source_snapshot:
                command = [sys.executable, '-c',
                    'import sys, runpy, policies.ours; policies.ours.__path__ = [sys.argv.pop(1)]; '
                    'runpy.run_module("policies.ours.resident", run_name="__main__")', str(self.source_snapshot)]
            try:
                self.process = subprocess.Popen(
                    [*command, '--task-tmp', str(self.task_tmp)],
                    cwd=self.cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, text=True, bufsize=1, start_new_session=True, env=environment)
            except BaseException:
                runtime.cleanup(); raise
            _RESIDENT_PROCESSES[self.process] = runtime
        return self.process


class OursTrialExecutor(PublicTrialExecutor):
    def __init__(self, *args, source_snapshot=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.source_snapshot = source_snapshot

    def _evaluation_tmp(self, output):
        if self.config['ours'].get('inner_mode') != 'privileged':
            return super()._evaluation_tmp(output)
        from .artifacts import read_json, verify_bundle
        from robolab.benchmark.readonly_evidence import bind_task_tmp, register_public_files
        # Generative roles deliberately have separate scratch: neither teacher
        # files nor calibration scratch may be exposed to the outer Actor.
        # The shared evaluation copier needs a reference scope bound to native
        # /tmp, so give it a controller-only scope with sealed public packages.
        reference = self.task_tmp.parent / 'evaluation-references' / 'workspace'
        with self.evaluation_tmp_lock:
            for name in ('inputs', 'outputs', 'evidence'):
                (reference / name).mkdir(parents=True, exist_ok=True)
            bind_task_tmp(reference, self.task_tmp)
            snapshots = []
            for manifest in sorted((self.task_tmp.parent / 'bundles').glob('*/bundle.json')):
                bundle = verify_bundle(read_json(manifest))
                snapshot, code = manifest.parent / 'workspace', manifest.parent / 'code.py'
                if snapshot.is_symlink() or Path(bundle['code']) != code:
                    raise ValueError('Ours evaluation references must belong to the sealed bundle')
                context = read_json(code.with_name('code.py.context.json'))
                if Path(context['working_directory']).resolve() != snapshot.resolve():
                    raise ValueError('Ours bundle must use its own frozen workspace')
                snapshots.append(snapshot)
            register_public_files(reference, snapshots)
        scope = SimpleNamespace(task_tmp=self.task_tmp, workspace=reference,
                                evaluation_reference_workspaces=(),
                                evaluation_tmp_lock=self.evaluation_tmp_lock)
        output.mkdir(parents=True, exist_ok=True)
        return TrialExecutor._evaluation_tmp(scope, output)

    def _command(self, *args, **kwargs):
        command = super()._command(*args, **kwargs)
        if getattr(self, 'fact_queries', None):
            import json
            command += ['--ours-fact-queries-json', json.dumps(self.fact_queries, allow_nan=False)]
        return command

    def _worker_resident(self, task_tmp=None):
        if self.config['ours'].get('inner_mode') != 'privileged':
            return super()._worker_resident(task_tmp)
        task_tmp = task_tmp or self.task_tmp
        if hasattr(self.local, 'resident') and self.local.resident_tmp != task_tmp:
            if self.inspection_resident is self.local.resident: self.inspection_resident = None
            self.local.resident.close()
            self.residents.remove(self.local.resident)
            del self.local.resident
        if not hasattr(self.local, 'resident'):
            self.local.resident = FactResidentExecutor(cwd=ROOT, task_tmp=task_tmp,
                gpu_id=str(self.local.gpu), cancel_event=self.cancelled, source_snapshot=self.source_snapshot)
            self.local.resident_tmp = task_tmp
            self.residents.append(self.local.resident)
        return self.local.resident

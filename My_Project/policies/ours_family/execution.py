"""Reuse ASPIRE's execution engine, preserving separate method identities."""
from pathlib import Path

from robolab.benchmark.aspire_execution import TrialExecutor
from robolab.benchmark.readonly_evidence import register_public_files


class OursTrialExecutor(TrialExecutor):
    result_architecture = 'ours'
    evaluation_phases = frozenset({'ours_validation', 'ours_heldout'})

    def _evaluation_tmp(self, output):
        # Tool Actors publish their frozen bundles in their own workspaces.
        # Development replay uses the outer task's /tmp, so evaluation must
        # carry those exact public snapshots too, without sharing role scratch.
        if self.workspace.name == 'workspace' and self.workspace.parent.parent.name == 'actors':
            from policies.ours.artifacts import read_json, verify_bundle
            task_root = self.workspace.parents[2]
            # The public-reference manifest uses one atomic temporary filename.
            # Serialize its publication across candidate worker threads; release
            # before the shared copier takes this same lock.
            with self.evaluation_tmp_lock:
                snapshots = []
                for manifest in sorted((task_root / 'bundles').glob('*/bundle.json')):
                    bundle = verify_bundle(read_json(manifest))
                    snapshot = manifest.parent / 'workspace'
                    code = manifest.parent / 'code.py'
                    if snapshot.is_symlink() or Path(bundle['code']) != code:
                        raise ValueError('Ours evaluation references must belong to the sealed bundle')
                    context = read_json(code.with_name('code.py.context.json'))
                    if Path(context['working_directory']).resolve() != snapshot.resolve():
                        raise ValueError('Ours bundle must use its own frozen workspace')
                    snapshots.append(snapshot)
                register_public_files(self.workspace, snapshots)
        return super()._evaluation_tmp(output)

    def _command(self, code, seed, base, phase, media):
        command = super()._command(code, seed, base, phase, media)
        command += ['--result-architecture', 'ours']
        if phase == 'ours_heldout' and self.config['runtime']['record_video']:
            command = [arg for arg in command if arg != '--no-record-video']
            if '--record-video' not in command:
                command.append('--record-video')
        return command

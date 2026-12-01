"""Reuse ASPIRE's execution engine, preserving separate method identities."""

from robolab.benchmark.aspire_execution import TrialExecutor


class OursTrialExecutor(TrialExecutor):
    resident_module = 'policies.ours.resident'
    result_architecture = 'ours'
    evaluation_phases = frozenset({'ours_validation', 'ours_heldout'})

    def _command(self, code, seed, base, phase, media):
        command = super()._command(code, seed, base, phase, media)
        command += ['--result-architecture', 'ours']
        request = code.parent.parent / 'request.json'
        if request.exists():
            command += ['--ours-trial-request', str(request.resolve())]
        if phase == 'ours_heldout' and self.config['runtime']['record_video']:
            command = [arg for arg in command if arg != '--no-record-video']
            if '--record-video' not in command:
                command.append('--record-video')
        return command

    def _evaluation_tmp(self, output):
        return self.task_tmp

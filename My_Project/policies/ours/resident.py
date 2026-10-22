"""Process-local Ours adaptation of the shared resident lifecycle."""
import contextlib
import json
import sys

from policies.aspire_family import persistent_evaluate as shared
BOUNDARY = '__OURS_FACT_BOUNDARY__='


class FactStream:
    """Observe one-way runtime markers; never publish a privileged RPC method."""
    def __init__(self, stream, collect):
        self.stream, self.collect, self.pending = stream, collect, ''
        self.seen = set()

    def write(self, text):
        result = self.stream.write(text)
        self.pending += text
        while '\n' in self.pending:
            line, self.pending = self.pending.split('\n', 1)
            if line.startswith(BOUNDARY):
                try:
                    marker = json.loads(line[len(BOUNDARY):])
                    key = (marker['call_id'], marker['phase'], marker['tool_id'], marker['call_site_id'])
                except (ValueError, KeyError, TypeError):
                    continue
                # The evaluator prints captured stdout again in its summary.
                # Such log replay is not another live boundary measurement.
                if key not in self.seen:
                    self.seen.add(key)
                    self.collect(marker)
        if len(self.pending) > 65536: self.pending = ''
        return result

    def __getattr__(self, name):
        return getattr(self.stream, name)


class PrivilegedResident(shared.ResidentLift2Evaluator):
    def __init__(self, first_args, *args, **kwargs):
        # shared.main has entered its mount namespace before this constructor.
        # Numerical imports can start threads and must not precede unshare.
        import robolab.core.runtime as runtime
        self._capture_privileged = first_args.protocol == 'ours_development'
        runtime.configure_lift2_runtime = self._configure_runtime
        super().__init__(first_args, *args, **kwargs)

    def _configure_runtime(self, env_cfg_type, **kwargs):
        from robolab.core.runtime.isaac_lift2 import configure_lift2_runtime
        configure = configure_facts if self._capture_privileged else configure_lift2_runtime
        return configure(env_cfg_type, **kwargs)

    def run(self, frozen, passthrough, *, request_id):
        capture = frozen.protocol == 'ours_development'
        if capture != self._capture_privileged:
            self._capture_privileged = capture
            # Sensor topology belongs to scene construction. An evaluation
            # must not inherit inner-loop segmentation/contact annotators.
            self._rebuild_for_scene(frozen, passthrough)
        if frozen.protocol != 'ours_development':
            return super().run(frozen, passthrough, request_id=request_id)
        recorder, directory, errors = None, None, []
        def collect(marker):
            nonlocal recorder, directory
            try:
                if recorder is None:
                    from .inner.evidence import FactRecorder
                    args = shared.evaluator_args(frozen, passthrough)
                    _, run = shared.evaluation._resolve_output_dirs(args)
                    directory = run / 'ours_privileged'
                    recorder = FactRecorder(self.env.low_level_env._backend.env, directory,
                                            queries=getattr(frozen, 'ours_fact_queries', []))
                recorder.capture(marker)
            except Exception as exc:
                # Failed collection cannot change actions or fabricate facts.
                errors.append({'call_id': marker.get('call_id'), 'phase': marker.get('phase'),
                               'error': f'{type(exc).__name__}: {exc}'})
                if directory is not None:
                    directory.mkdir(parents=True, exist_ok=True)
                    (directory / 'errors.json').write_text(json.dumps(errors))
        try:
            with contextlib.redirect_stdout(FactStream(sys.stdout, collect)):
                return super().run(frozen, passthrough, request_id=request_id)
        finally:
            # The timed policy has ended. Only sampled values are materialized;
            # compression cannot consume the policy's own soft/hard budget.
            collect({'call_id': '__terminal__', 'tool_id': '__episode__',
                     'call_site_id': 'terminal', 'phase': 'after'})
            if recorder is not None:
                try:
                    recorder.finalize()
                except Exception as exc:
                    errors.append({'call_id': '__archive__', 'phase': 'finalize',
                                   'error': f'{type(exc).__name__}: {exc}'})
                    directory.mkdir(parents=True, exist_ok=True)
                    (directory / 'errors.json').write_text(json.dumps(errors))


def configure_facts(env_cfg_type, **kwargs):
    from robolab.core.runtime.isaac_lift2 import configure_lift2_runtime as original
    from .privileged import PrivilegedScene
    def cfg():
        base = env_cfg_type()
        cameras = tuple(name for name in ('head_camera', 'left_wrist_camera', 'right_wrist_camera')
                        if getattr(base.scene, name, None) is not None)
        entities = getattr(base, 'object_prim_paths', {})
        fingers = getattr(base, 'contact_gripper', {})
        return PrivilegedScene.configure(base, cameras=cameras,
            contact_pairs=tuple((finger, entity) for finger in fingers for entity in entities))
    return original(cfg, **kwargs)


def main():
    # Adaptations are confined to this dedicated child; no shared source edits.
    shared.ResidentLift2Evaluator = PrivilegedResident
    original = shared.parse_frozen_command
    def parse(command):
        command = list(command)
        queries = []
        if '--ours-fact-queries-json' in command:
            index = command.index('--ours-fact-queries-json')
            queries = json.loads(command[index + 1])
            del command[index:index + 2]
        frozen, passthrough = original(command)
        frozen.ours_fact_queries = queries
        return frozen, passthrough
    shared.parse_frozen_command = parse
    return shared.main()


if __name__ == '__main__':
    raise SystemExit(main())

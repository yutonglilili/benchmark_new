"""Process-local Ours adaptation of the shared resident lifecycle."""

from policies.aspire_family import persistent_evaluate as shared

class PrivilegedResident(shared.ResidentLift2Evaluator):
    def __init__(self, first_args, *args, **kwargs):
        # shared.main has entered its mount namespace before this constructor.
        # Numerical imports can start threads and must not precede unshare.
        import robolab.core.runtime as runtime

        self._capture_privileged = first_args.protocol == "ours_development"
        runtime.configure_lift2_runtime = self._configure_runtime
        super().__init__(first_args, *args, **kwargs)

    def _configure_runtime(self, env_cfg_type, **kwargs):
        from robolab.core.runtime.isaac_lift2 import configure_lift2_runtime

        configure = configure_facts if self._capture_privileged else configure_lift2_runtime
        return configure(env_cfg_type, **kwargs)

    def run(self, frozen, passthrough, *, request_id):
        capture = frozen.protocol == "ours_development"
        if capture != self._capture_privileged:
            self._capture_privileged = capture
            # Sensor topology belongs to scene construction. An evaluation
            # must not inherit inner-loop segmentation/contact annotators.
            self._rebuild_for_scene(frozen, passthrough)
        from pathlib import Path
        import os
        from robolab.benchmark.policy_execution import trial_monitor
        from .tool_pool.monitor import Monitor
        from .tool_pool.storage import read_json

        bundle_file = getattr(frozen, "ours_trial_request", None)
        if bundle_file is None:
            return super().run(frozen, passthrough, request_id=request_id)
        request = read_json(bundle_file)
        if request["seed"] != frozen.instance_ids[0] or request["phase"] != frozen.protocol:
            raise RuntimeError("resident trial seed/phase does not match current request")
        if Path(frozen.replay_code).read_bytes() != Path(request["bundle"]["code"]).read_bytes():
            raise RuntimeError("resident request program identity mismatch")
        root = Path(bundle_file).parent
        recorder = None
        ik_model = None

        def collect(ref, version, site, phase):
            nonlocal recorder, ik_model
            from .tool_pool.facts import capture_ik, seal_ik_model

            if frozen.protocol != "ours_development":
                return
            if recorder is None:
                from .inner.evidence import FactRecorder

                backend = self.env.low_level_env._backend
                ik_model = seal_ik_model(backend, root / "facts")
                recorder = FactRecorder(backend.env, root / "facts", camera_reader=backend._camera_observation)
            recorder.capture(dict(call_id=ref, tool_id=version, call_site_id=site, phase=phase))
            from .tool_pool.storage import identity

            sample = recorder.index["calls"].get(identity(ref), {}).get(phase)
            if sample is not None:
                backend = self.env.low_level_env._backend
                sample["historical_ik"] = capture_ik(backend, ik_model)
                held = {}
                for arm in (0, 1):
                    try:
                        held[str(arm)] = backend.observed_held_object(arm)
                    except (KeyError, ValueError, RuntimeError):
                        continue
                sample["native_held_object"] = held
                return dict(stamp=sample["stamp"], camera_frames=sample.get("camera_frames", {}))

        monitor = Monitor(root, request["bundle"], collect)
        token = trial_monitor.set(monitor)
        try:
            return super().run(frozen, passthrough, request_id=request_id)
        finally:
            trial_monitor.reset(token)
            try:
                monitor.finish()
            finally:
                if recorder is not None:
                    recorder.finalize()


def configure_facts(env_cfg_type, **kwargs):
    from robolab.core.runtime.isaac_lift2 import configure_lift2_runtime as original
    from .privileged import PrivilegedScene

    def cfg():
        base = env_cfg_type()
        cameras = tuple(
            name
            for name in ("head_camera", "left_wrist_camera", "right_wrist_camera")
            if getattr(base.scene, name, None) is not None
        )
        entities = getattr(base, "object_prim_paths", {})
        fingers = getattr(base, "contact_gripper", {})
        return PrivilegedScene.configure(
            base,
            cameras=cameras,
            contact_pairs=tuple((finger, entity) for finger in fingers for entity in entities),
        )

    return original(cfg, **kwargs)


def main():
    # Adaptations are confined to this dedicated child; no shared source edits.
    original_parser = shared.parse_frozen_command
    def parse(command):
        command = list(command)
        request = None
        if "--ours-trial-request" in command:
            index = command.index("--ours-trial-request")
            request = command[index + 1]
            del command[index:index + 2]
        frozen, passthrough = original_parser(command)
        frozen.ours_trial_request = request
        return frozen, passthrough
    shared.parse_frozen_command = parse
    shared.ResidentLift2Evaluator = PrivilegedResident
    return shared.main()


if __name__ == "__main__":
    raise SystemExit(main())

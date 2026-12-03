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
        from pathlib import Path
        from robolab.benchmark.policy_execution import trial_monitor
        from .tool_pool.monitor import Monitor
        from .tool_pool.storage import read_json, identity

        bundle_file = getattr(frozen, "ours_trial_request", None)
        if bundle_file is None:
            return super().run(frozen, passthrough, request_id=request_id)
        request = read_json(bundle_file)
        if request["seed"] != frozen.instance_ids[0] or request["phase"] != frozen.protocol:
            raise RuntimeError("resident trial seed/phase does not match current request")
        import hashlib
        if hashlib.sha256(Path(frozen.replay_code).read_bytes()).hexdigest() != request["bundle"]["hashes"]["code.py"]:
            raise RuntimeError("resident request program identity mismatch")
        root = Path(bundle_file).parent
        policy_tmp = Path(request["policy_tmp"])
        if policy_tmp != root / "policy-tmp":
            raise RuntimeError("policy directory must belong to this execution attempt")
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
        result, failure, cleanup_errors = None, None, []
        try:
            capture = frozen.protocol == "ours_development"
            if capture != self._capture_privileged:
                self._capture_privileged = capture
                self._rebuild_for_scene(frozen, passthrough)
            result = super().run(frozen, passthrough, request_id=request_id, policy_task_tmp=policy_tmp)
            # The shared evaluator may return a policy-error result after a
            # setup exception. A failed tool bootstrap is infrastructure,
            # regardless of that outer transport's normal return.
            if monitor.tool_preflight["status"] == "preparing":
                raise RuntimeError("tool worker preflight did not complete: " + str(monitor.tool_preflight))
        except BaseException as exc:
            failure = exc
        finally:
            stopped = monitor.close_processes()
            simulator_identity=None
            try:
                import os
                from robolab.benchmark.process_job import _process_identity
                simulator_identity=dict(process=_process_identity(os.getpid()),
                    application_instance=str(id(self.app)) if hasattr(self,"app") else None)
            except RuntimeError as exc:
                cleanup_errors.append("simulator identity unavailable: "+str(exc))
            if stopped["process_tree_stopped"]:
                try:
                    if recorder is not None:
                        recorder.finalize()  # Already frozen captures, never live re-reads.
                except BaseException as exc:
                    cleanup_errors.append(f"{type(exc).__name__}: {exc}")
            receipt = dict(revision="ours-trial-ownership-v1", request_id=identity([str(Path(bundle_file)),request]),
                execution_id=request["execution_id"], seed=request["seed"], phase=request["phase"],
                simulator_identity=simulator_identity,
                program_hash=request["bundle"]["program_hash"], policy_tmp=str(policy_tmp),
                process_tree_stopped=stopped["process_tree_stopped"], processes=stopped["processes"],
                errors=[*stopped["errors"], *cleanup_errors],
                execution_complete=failure is None,
                execution_error=f"{type(failure).__name__}: {failure}" if failure else None,
                evidence_complete=stopped["process_tree_stopped"] and not cleanup_errors)
            receipt["reusable"] = receipt["process_tree_stopped"] and receipt["evidence_complete"] and receipt["execution_complete"]
            try:
                # No trial record is sealed until every registered writer has stopped.
                if stopped["process_tree_stopped"]:
                    monitor.seal(receipt)
            except BaseException as exc:
                if failure is None:
                    failure = exc
                else:
                    failure.add_note("monitor sealing failed: " + repr(exc))
            finally:
                trial_monitor.reset(token)
        if failure is not None:
            if receipt["errors"]:
                failure.add_note("trial cleanup: " + str(receipt["errors"]))
            raise failure
        if not receipt["reusable"]:
            raise RuntimeError("trial ownership/evidence finalization failed: " + str(receipt))
        return result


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

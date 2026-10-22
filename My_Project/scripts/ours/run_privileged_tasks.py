#!/usr/bin/env python3
"""Ours-only task efficacy experiments; execute through benchmark public APIs."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def main():
    cpp = Path(sys.prefix) / "lib/libstdc++.so.6"
    if cpp.exists():
        ctypes.CDLL(str(cpp), mode=ctypes.RTLD_GLOBAL)
    from isaaclab.app import AppLauncher
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", required=True)
    parser.add_argument("--scene", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--code-source-dir", type=Path, default=ROOT,
                        help="Freeze Ours modules from an earlier run's source directory")
    parser.add_argument("--variant", choices=("full", "no_axis", "no_container_geometry"), default="full")
    parser.add_argument("--inspect-only", action="store_true")
    parser.add_argument("--wall-timeout", type=float, default=900)
    AppLauncher.add_app_launcher_args(parser)
    args = parser.parse_args()
    args.enable_cameras = True
    from robolab.benchmark.storage import output_path, storage_environment, prepare_storage
    output = output_path(args.output_dir)
    output.mkdir(parents=True, exist_ok=False)
    os.environ.update(prepare_storage(storage_environment(output)))
    os.environ["ROBOLAB_TASK_SCENE_USD"] = str(args.scene.resolve())
    os.environ["LYT_OUTPUT_DIR"] = str(output)
    os.environ["LYT_NAVIGATION_MAP_CACHE_DIR"] = str(output / "navigation_cache")
    code_source = args.code_source_dir.resolve()
    code_paths = [*sorted((code_source / "policies/ours/privileged").glob("*.py")),
                  *sorted((code_source / "policies/ours/privileged_validation").glob("*.py")), Path(__file__)]
    hashes = {}
    for path in code_paths:
        relative = Path("scripts/ours/run_privileged_tasks.py") if path == Path(__file__) else path.relative_to(code_source)
        target = output / "source" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        hashes[str(relative)] = hashlib.sha256(path.read_bytes()).hexdigest()
    report = {"task": args.task, "seed": args.seed, "scene": str(args.scene.resolve()), "variant": args.variant,
              "gpu": os.environ.get("CUDA_VISIBLE_DEVICES"), "status": "starting", "task_completed": False,
              "source_sha256": hashes, "scope": "handwritten privileged developer validation; all robot actions use bound public APIs",
              "manual_code_used": False, "module_source_directory": str(code_source)}
    # Import every Ours experiment module from this run's frozen copy. Editing
    # the next development revision cannot alter a process still starting up.
    import policies.ours as ours_package
    ours_package.__path__ = [str(output / "source/policies/ours")]
    report["ours_import_directory"] = ours_package.__path__[0]
    start = time.monotonic()
    def save():
        (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    save()
    if not args.scene.is_file():
        report["status"] = "setup_error"
        report["error"] = {"type":"FileNotFoundError","message":f"Scene file not found: {args.scene}"}
        save()
        return 1
    from robolab.eval.runtime_setup import evaluation_kit_args
    args.kit_args = evaluation_kit_args(getattr(args, 'kit_args', ''))
    launcher = AppLauncher(args)
    print("PHASE Isaac_application_started", flush=True)
    backend = session = controller = None
    exit_code = 1
    try:
        import copy
        import numpy as np
        from robolab.agent_tools import create_default_registry
        from robolab.core.runtime import IsaacLift2Runtime, configure_lift2_runtime
        from robolab.core.task.task_utils import load_task_from_file
        from robolab.eval.tool_session import Lift2ToolSession, LIFT2_TOOL_IMPLEMENTATION_FILES
        from robolab.registrations.full_scene import register_full_scene_envs
        from policies.ours.privileged import PrivilegedScene
        from policies.ours.privileged_validation.tools import PrivilegedTaskTools, plain

        shared = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in LIFT2_TOOL_IMPLEMENTATION_FILES}
        report["shared_source_sha256_before"] = shared
        task_file = ROOT / "robolab/tasks/single_skill_tasks" / (args.task + ".py")
        task = load_task_from_file(str(task_file))
        cfg_type = register_full_scene_envs(str(task_file), action_mode="joint_position", evaluation_mode="diagnostic")[args.task]
        cfg = PrivilegedScene.configure(cfg_type(), cameras=("head_camera", "left_wrist_camera"))
        configure_lift2_runtime(lambda: copy.deepcopy(cfg), device=args.device,
                                rendering_mode="performance", evaluation_mode="diagnostic")
        backend = IsaacLift2Runtime(enable_render=True)
        backend.reset(seed=args.seed)
        print("PHASE Environment_reset", flush=True)
        registry = create_default_registry()
        # No external perception models or services are started by this experiment.
        selected = tuple(tool for tool in task.agent_tools if not registry.definition(tool).spec.required_services)
        deadline = start + args.wall_timeout
        def check_execution():
            if time.monotonic() > deadline:
                raise TimeoutError("Ours privileged validation exceeded its own wall-time limit")
        session = Lift2ToolSession.create(backend, selected, output_dir=output / "public_tools", device=args.device,
                                          evaluation_mode="diagnostic", record_agent_evidence=True,
                                          execution_check=check_execution, registry=registry)
        session.begin_episode()
        backend.set_termination_callback(session.bound_tools.mark_terminated)
        truth = PrivilegedScene(backend.env)
        report["entity_catalog"] = truth.entities
        report["joint_catalog"] = truth.joints
        report["public_tool_ids"] = list(session.bound_tools.tool_ids)
        trace = output / "validation_trace.jsonl"
        def emit(kind, payload):
            check_execution()
            event = {"kind": kind, "elapsed_s": round(time.monotonic() - start, 3), "data": plain(payload)}
            with trace.open("a") as stream:
                stream.write(json.dumps(event, ensure_ascii=False) + "\n")
            if kind in {"derived_grasp", "derived_docking_pose", "derived_joint_trajectory", "grasp_established",
                        "joint_progress", "payload_progress", "derived_container", "articulation_final", "placement_final"}:
                print("EVENT", kind, json.dumps(plain(payload)), flush=True)
        done = lambda: backend.task_completed() or backend._last_truncated
        controller = PrivilegedTaskTools(truth, session.bound_tools.functions(), emit, done, args.variant)
        report["status"] = "running"
        save()
        controller.call("save_current_observation", "initial")
        stability = []
        for entity in task.object_prim_paths:
            samples = [controller.truth.get_pose(entity) for _ in range(3)]
            for sample in samples[1:]:
                np.testing.assert_array_equal(samples[0].data["position"], sample.data["position"])
                assert samples[0].stamp == sample.stamp
            surface = controller.truth.get_surface_geometry(entity)
            saved = surface.save(output / "initial_facts")
            for mesh in surface.data["meshes"]:
                assert np.isfinite(mesh["vertices_world"]).all()
                assert not mesh["vertices_world"].flags.writeable
            for camera in ("head_camera", "left_wrist_camera"):
                mask = controller.truth.get_visible_mask(entity, camera)
                mask_saved = mask.save(output / "initial_facts")
                stability.append({"entity": entity, "camera": camera,
                                  "visible_pixels": mask.data["visible_pixels"], "mask": mask_saved})
            stability.append({"entity": entity, "repeat_pose_consistent": True, "surface": saved})
        report["initial_stability"] = stability
        if args.inspect_only:
            for entity in task.contact_object_list:
                controller.grasp(entity, articulated=bool([j for j in truth.joints if j.startswith(entity + "/")]))
            report["status"] = "inspected"
            exit_code = 0
        else:
            if "drawer" in task.object_prim_paths:
                controller.open_articulation("drawer")
            elif "door" in task.object_prim_paths:
                controller.open_articulation("door")
            elif "can" in task.object_prim_paths and "cabinet" in task.object_prim_paths:
                controller.pick_place("can", "cabinet")
            else:
                raise ValueError("task is outside this representative pilot's scope")
            report["task_completed"] = bool(backend.task_completed())
            report["status"] = "success" if report["task_completed"] else "task_failed"
            exit_code = 0 if report["task_completed"] else 2
    except Exception as error:
        report["task_completed"] = bool(backend.task_completed()) if backend is not None else False
        report["status"] = "success" if report["task_completed"] else "error"
        report["error"] = {"type": type(error).__name__, "message": str(error), "traceback": traceback.format_exc()}
        traceback.print_exc()
        exit_code = 0 if report["task_completed"] else 1
    finally:
        if controller is not None:
            report["privileged_calls"] = controller.truth.calls
            report["privileged_errors"] = controller.truth.errors
            report["max_summary_chars"] = controller.truth.max_summary_chars
        if backend is not None:
            report["simulation_steps"] = backend._sim_step_count
            report["sim_terminated"] = backend._last_terminated
            report["sim_truncated"] = backend._last_truncated
            report["official_env_results"] = backend.env.get_env_results()
            try:
                if session is not None:
                    session.bound_tools.functions()["save_current_observation"]("final")
            except Exception:
                pass
        if "shared_source_sha256_before" in report:
            report["shared_source_changes"] = [p for p, h in report["shared_source_sha256_before"].items()
                                                if hashlib.sha256((ROOT / p).read_bytes()).hexdigest() != h]
        report["wall_seconds"] = time.monotonic() - start
        save()
        if session is not None:
            session.close()
        if backend is not None:
            backend.close()
        launcher.app.close()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())

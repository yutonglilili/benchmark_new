#!/usr/bin/env python3
"""Exercise room context, route planning, and route execution in real Isaac Sim."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import traceback


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TOOLS = (
    "lift2.get_room_context@1",
    "lift2.get_room_navigation_route@1",
    "lift2.navigate_to_pose@1",
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", default="kitchen.transfer")
    parser.add_argument(
        "--task-file",
        default="robolab/tasks/single_skill_tasks/task_41_nav2_microwave.py",
    )
    parser.add_argument("--output-dir", default=str(ROOT / "outputs/room_navigation_isaac"))
    parser.add_argument("--service-config", default=str(ROOT / "configs/agent_tools/services_remote_models.yaml"))
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--registration-decimation", type=int, default=8)
    parser.add_argument(
        "--probe-kitchen-grid",
        action="store_true",
        help="Probe nearby kitchen transfer poses in the live Isaac map before using the public tool.",
    )
    parser.add_argument(
        "--probe-pose",
        action="append",
        default=[],
        metavar="X,Y,YAW",
        help="Probe an explicit world-frame base pose against the live map; repeatable.",
    )
    parser.add_argument("--probe-only", action="store_true")
    parser.add_argument("--plan-only", action="store_true")
    parser.add_argument(
        "--check-all-destinations",
        action="store_true",
        help="Plan to every configured transfer/observation point in one live Isaac session.",
    )
    parser.add_argument("--renderer", default="realtime")
    parser.add_argument("--rendering-type", default="performance")
    parser.add_argument("--yes", action="store_true")
    from isaaclab.app import AppLauncher
    AppLauncher.add_app_launcher_args(parser)
    args = parser.parse_args()
    if not args.yes:
        parser.error("--yes is required because this check moves the robot")
    args.enable_cameras = True
    launcher = AppLauncher(args)
    app = launcher.app
    backend = None
    session = None
    output = Path(args.output_dir).resolve() / (
        datetime.now().strftime("run_%Y%m%d_%H%M%S_") + str(os.getpid())
    )
    try:
        import robolab.constants as constants
        from robolab.core.runtime import IsaacLift2Runtime, configure_lift2_runtime
        from robolab.core.task.task_utils import load_task_from_file
        from robolab.eval.tool_session import Lift2ToolSession
        from robolab.registrations.full_scene import register_full_scene_envs

        output.mkdir(parents=True, exist_ok=False)
        os.environ["LYT_OUTPUT_DIR"] = str(output)
        constants.set_output_dir(str(output))
        task_file = (ROOT / args.task_file).resolve()
        load_task_from_file(str(task_file))
        generated = register_full_scene_envs(
            task=str(task_file), action_mode="joint_position",
            decimation=args.registration_decimation,
        )
        configure_lift2_runtime(
            generated[task_file.stem], device=args.device,
            renderer=args.renderer, rendering_mode=args.rendering_type,
            evaluation_mode="diagnostic",
        )
        backend = IsaacLift2Runtime(enable_render=True, viser_debug=True)
        backend.reset(seed=args.seed)
        if args.probe_kitchen_grid:
            import math
            candidates = []
            for x in (3.2, 3.4, 3.6, 3.8, 4.0):
                for y in (-3.8, -4.0, -4.2, -4.4, -4.6):
                    for yaw in (0.0, math.pi / 2.0, -math.pi / 2.0, math.pi):
                        pose = [x, y, yaw]
                        if backend.navigation_pose_is_free(pose, footprint_scope="body"):
                            candidates.append(pose)
            print("ROOM_PROBE_FREE=" + json.dumps(candidates))
            for pose in candidates:
                if backend.navigation_pose_is_reachable(pose, footprint_scope="body"):
                    print("ROOM_PROBE_REACHABLE=" + json.dumps(pose))
                    break
            else:
                print("ROOM_PROBE_REACHABLE=null")
        if args.probe_pose:
            probe_results = []
            for raw_pose in args.probe_pose:
                pose = [float(item) for item in raw_pose.split(",")]
                if len(pose) != 3:
                    raise ValueError(f"--probe-pose expects X,Y,YAW, got {raw_pose!r}")
                is_free = backend.navigation_pose_is_free(pose, footprint_scope="body")
                is_reachable = bool(
                    is_free
                    and backend.navigation_pose_is_reachable(pose, footprint_scope="body")
                )
                probe_results.append({"pose": pose, "free": is_free, "reachable": is_reachable})
                if is_reachable:
                    break
            print("ROOM_POSE_PROBE=" + json.dumps(probe_results), flush=True)
            if args.probe_only:
                return 0 if any(item["reachable"] for item in probe_results) else 3
        session = Lift2ToolSession.create(
            backend, TOOLS, output_dir=output,
            service_config=Path(args.service_config), device=args.device,
            evaluation_mode="diagnostic",
        )
        session.begin_episode()
        tools = session.bound_tools.functions()
        before = tools["get_room_context"]()
        if args.check_all_destinations:
            routes = {}
            for room_name, points in before["destinations_world_xyyaw"].items():
                for point_name in points:
                    destination = f"{room_name}.{point_name}"
                    routes[destination] = tools["get_room_navigation_route"](destination)
            report = {"before": before, "routes": routes}
            (output / "result.json").write_text(
                json.dumps(report, indent=2) + "\n", encoding="utf-8"
            )
            for destination, checked_route in routes.items():
                print(
                    "ROOM_TEST_ROUTE="
                    f"{destination} success={checked_route.get('success')} "
                    f"length={checked_route.get('path_length_m')}",
                    flush=True,
                )
            print(f"ROOM_TEST_OUTPUT={output}")
            return 0 if all(route.get("success") for route in routes.values()) else 2
        route = tools["get_room_navigation_route"](args.destination)
        if not route.get("success"):
            raise RuntimeError(f"route planning failed: {route}")
        if args.plan_only:
            report = {"before": before, "route": route}
            (output / "result.json").write_text(
                json.dumps(report, indent=2) + "\n", encoding="utf-8"
            )
            print(f"ROOM_TEST_OUTPUT={output}")
            print(f"ROOM_TEST_ROUTE={route['destination']} length={route['path_length_m']:.3f}")
            return 0
        capture = session.runtime.start_head_camera_video_capture()
        movement = tools["navigate_to_pose"](route)
        video = session.runtime.finish_head_camera_video_capture(
            capture, output / "room_route_execution.mp4"
        )
        after = tools["get_room_context"]()
        report = {"before": before, "route": route, "movement": movement, "after": after, "video": video}
        (output / "result.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"ROOM_TEST_OUTPUT={output}")
        print(f"ROOM_TEST_ROUTE={route['destination']} length={route['path_length_m']:.3f}")
        print(f"ROOM_TEST_MOVEMENT success={movement.get('success')} reached={movement.get('requested_goal_reached')}")
        return 0 if movement.get("success") else 2
    except Exception:
        output.mkdir(parents=True, exist_ok=True)
        (output / "failure.txt").write_text(traceback.format_exc(), encoding="utf-8")
        traceback.print_exc()
        return 1
    finally:
        if session is not None:
            session.close()
        if backend is not None:
            backend.close()
        app.close()


if __name__ == "__main__":
    raise SystemExit(main())

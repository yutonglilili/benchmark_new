#!/usr/bin/env python3
"""Live Ours data acceptance, not a task-solving or manual-policy experiment."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import sys
import shutil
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
    parser.add_argument("--num-envs", type=int, default=1)
    parser.add_argument("--asset-free-response", action="store_true", help="Record force-off, zero-initial-velocity joint response; a diagnostic, not automatic asset blame")
    AppLauncher.add_app_launcher_args(parser)
    args = parser.parse_args()
    args.enable_cameras = True
    os.environ["ROBOLAB_TASK_SCENE_USD"] = str(args.scene.resolve())
    from robolab.benchmark.storage import output_path, storage_environment, prepare_storage
    args.output_dir = output_path(args.output_dir)
    os.environ["LYT_OUTPUT_DIR"] = str(args.output_dir)
    args.output_dir.mkdir(parents=True, exist_ok=False)
    os.environ.update(prepare_storage(storage_environment(args.output_dir)))
    from robolab.eval.runtime_setup import evaluation_kit_args
    args.kit_args = evaluation_kit_args(getattr(args, 'kit_args', ''))
    source = args.output_dir / "source"
    source.mkdir()
    paths = [*sorted((ROOT / "policies/ours/privileged").glob("*.py")),
             ROOT / "policies/ours/inner/measurements.py", Path(__file__)]
    hashes = {}
    for path in paths:
        shutil.copy2(path, source / path.name)
        hashes[str(path.relative_to(ROOT))] = hashlib.sha256(path.read_bytes()).hexdigest()
    report = {"task": args.task, "scene": str(args.scene.resolve()), "seed": args.seed,
              "scope": "live data correctness; controlled pose/force/camera fixtures, no task-performance claim",
              "checks": [], "status": "running", "source_sha256": hashes}
    started = time.time()
    def save():
        (args.output_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    save()
    launcher = AppLauncher(args)
    print("PHASE Isaac_application_started", flush=True)
    env = None
    try:
        import numpy as np
        import torch
        from pxr import Usd, UsdGeom
        from isaaclab.assets import RigidObjectCfg
        from isaaclab.sensors import TiledCameraCfg
        import isaaclab.sim as sim
        from robolab.registrations.full_scene import register_full_scene_envs
        from robolab.core.environments.runtime import create_env
        from robolab.core.task.task_utils import load_task_from_file
        from policies.ours.privileged import PrivilegedScene, PrivilegedDataError
        from policies.ours.privileged.types import Reading
        from policies.ours.inner.measurements import joint_coordinate

        task_file = ROOT / "robolab/tasks/single_skill_tasks" / (args.task + ".py")
        task = load_task_from_file(str(task_file))
        cfg = register_full_scene_envs(str(task_file), action_mode="joint_position", evaluation_mode="diagnostic")[args.task]()
        cfg.scene.num_envs = args.num_envs
        cfg.num_envs = args.num_envs
        cfg.observations.image_obs = None
        cfg.observations.viewport_cam = None
        # Contact positive/negative controls far from all task objects. They do
        # not change the task assets, reward, or robot behavior.
        cfg.scene.ours_probe_support = RigidObjectCfg(
            prim_path="{ENV_REGEX_NS}/ours_probe_support",
            spawn=sim.CuboidCfg(size=(.5, .5, .1),
                rigid_props=sim.RigidBodyPropertiesCfg(kinematic_enabled=True),
                collision_props=sim.CollisionPropertiesCfg(), activate_contact_sensors=True),
            init_state=RigidObjectCfg.InitialStateCfg(pos=(20., 20., .5)),
        )
        cfg.scene.ours_probe_cube = RigidObjectCfg(
            prim_path="{ENV_REGEX_NS}/ours_probe_cube",
            spawn=sim.CuboidCfg(size=(.1, .1, .1), mass_props=sim.MassPropertiesCfg(mass=.2),
                rigid_props=sim.RigidBodyPropertiesCfg(), collision_props=sim.CollisionPropertiesCfg(),
                activate_contact_sensors=True),
            init_state=RigidObjectCfg.InitialStateCfg(pos=(20., 20., .7)),
        )
        cfg.object_prim_paths.update(ours_probe_cube="{ENV_REGEX_NS}/ours_probe_cube",
                                     ours_probe_support="{ENV_REGEX_NS}/ours_probe_support")
        cfg.scene.ours_truth_camera = TiledCameraCfg(
            prim_path="{ENV_REGEX_NS}/ours_truth_camera", width=256, height=256,
            data_types=["rgb"], spawn=sim.PinholeCameraCfg(focal_length=18., horizontal_aperture=20.955),
            offset=TiledCameraCfg.OffsetCfg(pos=(0, 0, 2), rot=(1, 0, 0, 0)),
        )
        original_camera_types = list(cfg.scene.ours_truth_camera.data_types)
        isolated = PrivilegedScene.configure(cfg, cameras=("ours_truth_camera",),
            contact_pairs=(("ours_probe_cube", "ours_probe_support"),))
        assert cfg.scene.ours_truth_camera.data_types == original_camera_types
        env, _ = create_env(isolated, device=args.device, num_envs=args.num_envs,
                            rendering_mode="performance", policy="ours-privileged-acceptance")
        env.reset(seed=args.seed)
        truths = [PrivilegedScene(env, env_id=i, contact_details=True) for i in range(args.num_envs)]
        truth = truths[0]
        report["entity_catalog"] = truth.entities
        report["joint_catalog"] = truth.joints

        def check(name, function):
            t = time.time()
            result = function()
            report["checks"].append({"name": name, "status": "passed", "seconds": time.time() - t, "details": result})
            save()
            print("CHECK_PASS", name, flush=True)

        def tick(count=1):
            for _ in range(count):
                env.scene.write_data_to_sim()
                env.sim.step(render=False)
                env.scene.update(env.physics_dt)
            env.sim.render()
            for sensor in env.scene.sensors.values():
                sensor.update(0., force_recompute=True)

        def pose_check():
            rows = []
            for alias in task.object_prim_paths:
                got = truth.get_pose(alias)
                asset = env.scene.rigid_objects.get(alias, env.scene.extras.get(alias))
                if alias in env.scene.rigid_objects:
                    np.testing.assert_allclose(got.data["position"], np.asarray(asset.data.root_pos_w[0].cpu()), atol=1e-6)
                    q = np.asarray(asset.data.root_quat_w[0].cpu())
                    assert abs(float(q[[1, 2, 3, 0]] @ got.data["quaternion_xyzw"])) > 1 - 1e-6
                assert abs(np.linalg.norm(got.data["quaternion_xyzw"]) - 1) < 1e-6
                assert got.data['pose_format'] == 'ours.pose/v1'
                rows.append({"id": alias, "position": got.data["position"].tolist(), "source": got.source})
            tcp_ids = [n for n in truth.entities if "gripper_center" in n]
            for n in tcp_ids:
                truth.get_pose(n)
            return {"objects": rows, "tcp_ids": tcp_ids}
        check("live_pose", pose_check)

        def native_cache_independence_check():
            robot = env.scene.articulations["robot"]
            robot_joint = next(j for j in truth.joints if j.startswith("robot/") and truth._backend._joint(truth.joints[j]).GetName() in robot.joint_names)
            index = robot.joint_names.index(truth._backend._joint(robot_joint).GetName())
            got = truth.get_joint_position(robot_joint)
            assert got.source == "physics_articulation_joint"
            assert got.data["position"] == float(robot.root_physx_view.get_dof_positions()[0, index].cpu())
            env.step(torch.zeros((env.num_envs, env.action_manager.total_action_dim), device=env.device))
            cube = env.scene.rigid_objects["ours_probe_cube"]
            saved = cube.data.root_state_w.clone()
            pose = saved[:, :7].clone()
            pose[:, 2] = .61
            cube.write_root_pose_to_sim(pose)
            cube.write_root_velocity_to_sim(torch.zeros_like(saved[:, 7:]))
            # The configured sensor requires a post-reset environment step.
            # Deliberately avoid scene.update after the subsequent physics-only step. The privileged
            # readings must still match native PhysX, not stale sensor data.
            env.scene.write_data_to_sim()
            env.sim.step(render=False)
            reader = truth.get_contact("ours_probe_cube", "ours_probe_support")
            sensor = env.scene.sensors[reader.data["sensor"]]
            native = np.asarray(sensor.contact_physx_view.get_contact_force_matrix(dt=env.sim.get_physics_dt()).cpu())
            np.testing.assert_array_equal(reader.data["normal_forces_world"], native[0, 0].reshape(1, 3))
            link_id = next(n for n in truth.entities if n.startswith("robot/") and "gripper_center" in n)
            asset, body_index = truth._backend._robot_paths[truth.entities[link_id]]
            native_link = np.asarray(asset.root_physx_view.get_link_transforms()[0, body_index].cpu())
            np.testing.assert_allclose(truth.get_pose(link_id).data["position"], native_link[:3], atol=1e-7)
            env.scene.update(env.physics_dt)
            cube.write_root_state_to_sim(saved)
            tick(1)
            return {"native_joint": got.to_dict(), "scene_update_deliberately_skipped": True,
                    "normal_force_matches_native": True, "robot_link_pose_matches_native": True}
        check("native_states_do_not_depend_on_scene_sensor_caches", native_cache_independence_check)

        def geometry_check():
            rows = []
            for alias in task.object_prim_paths:
                data = truth.get_surface_geometry(alias).data
                points = np.concatenate([m["vertices_world"] for m in data["meshes"]])
                assert len(points) > 0 and np.isfinite(points).all()
                for m in data["meshes"]:
                    assert int(m["face_vertex_counts"].sum()) == len(m["face_vertex_indices"])
                    assert m["face_vertex_indices"].min() >= 0 and m["face_vertex_indices"].max() < len(m["vertices_world"])
                    assert m["triangles_are_authored"] == (m["triangles"] is not None)
                rows.append({"id": alias, "mesh_count": len(data["meshes"]), "vertices": len(points),
                             "bounds": [points.min(0).tolist(), points.max(0).tolist()]})
            return rows
        check("live_surface_geometry", geometry_check)

        def dynamic_check():
            # Move a real task rigid body, restore afterwards; this verifies
            # Fabric-owned pose changes are reflected in geometry queries.
            aliases = [n for n in task.object_prim_paths if n in env.scene.rigid_objects]
            alias = aliases[0]
            asset = env.scene.rigid_objects[alias]
            saved = asset.data.root_state_w.clone()
            p0 = truth.get_pose(alias).data["position"]
            other_pose = truths[1].get_pose(alias).data["position"] if args.num_envs > 1 else None
            mesh0 = truth.get_surface_geometry(alias).data["meshes"][0]["vertices_world"]
            translated = saved[:, :7].clone()
            delta = np.array([.031, -.019, .027])
            translated[0, :3] += torch.tensor(delta, device=env.device)
            asset.write_root_pose_to_sim(translated)
            np.testing.assert_allclose(truth.get_pose(alias).data["position"] - p0, delta, atol=2e-6)
            mesh1 = truth.get_surface_geometry(alias).data["meshes"][0]["vertices_world"]
            np.testing.assert_allclose(mesh1 - mesh0, np.broadcast_to(delta, mesh0.shape), atol=2e-6)
            from scipy.spatial.transform import Rotation
            q0 = np.asarray(saved[0, 3:7].cpu())
            turn = Rotation.from_rotvec([0, 0, .13])
            q1 = (turn * Rotation.from_quat(q0[[1, 2, 3, 0]])).as_quat()[[3, 0, 1, 2]]
            translated[0, 3:7] = torch.tensor(q1, dtype=torch.float32, device=env.device)
            asset.write_root_pose_to_sim(translated)
            np.testing.assert_allclose(truth.get_surface_geometry(alias).data["meshes"][0]["vertices_world"],
                                       (mesh0 - p0) @ turn.as_matrix().T + p0 + delta, atol=3e-6)
            assert abs(float(truth.get_pose(alias).data["quaternion_xyzw"] @ q1[[1, 2, 3, 0]])) > 1 - 1e-6
            if other_pose is not None:
                np.testing.assert_allclose(truths[1].get_pose(alias).data["position"], other_pose, atol=1e-7)
            asset.write_root_state_to_sim(saved)
            return {"id": alias, "translation_m": delta.tolist(), "rotation_rad": .13}
        check("live_dynamic_geometry", dynamic_check)

        def collision_check():
            geom = truth.get_surface_geometry(next(iter(task.object_prim_paths))).data["meshes"]
            pts = np.concatenate([m["vertices_world"] for m in geom])
            bounds = np.array([pts.min(0) - .3, pts.max(0) + .3])
            backend = truth._backend
            backend._mesh_cache.clear()
            original_mesh = backend._mesh
            expanded = []
            def tracked_mesh(prim, *args):
                expanded.append(str(prim.GetPath()))
                return original_mesh(prim, *args)
            backend._mesh = tracked_mesh
            try:
                coarse = truth.get_collision_geometry(detail="bounds")
                assert not expanded
                assert all(m["triangles"] is None for m in backend._mesh_cache.values())
                assert all("vertices_world" not in s for s in coarse.data["shapes"])
                local = truth.get_collision_geometry(bounds).data["shapes"]
                local_expansions = len(expanded)
                assert local_expansions < len(coarse.data["shapes"]) // 4
                full = truth.get_collision_geometry()
                objects = full.data["shapes"]
            finally:
                backend._mesh = original_mesh
            assert objects
            assert all(not x["prim_path"].startswith(backend.prefix + "/robot/") for x in objects)
            assert local and len(local) <= len(objects)
            expected = {s["prim_path"] for s in objects
                        if np.all(s["bounds_world"][1] >= bounds[0]) and np.all(s["bounds_world"][0] <= bounds[1])}
            assert {s["prim_path"] for s in local} == expected
            coarse_by_path = {s["prim_path"]: s for s in coarse.data["shapes"]}
            for shape in objects:
                box = coarse_by_path[shape["prim_path"]]["bounds_world"]
                assert np.all(shape["bounds_world"][0] >= box[0] - 1e-8)
                assert np.all(shape["bounds_world"][1] <= box[1] + 1e-8)
            assert len(full.to_json()) <= 8192 and len(repr(full)) <= 8192
            (args.output_dir / "collision_summary.json").write_text(full.to_json() + "\n")
            return {"total": len(objects), "local": len(local), "representations": sorted({x["representation"] for x in objects}),
                    "approximations": sorted({x.get("approximation", "primitive") for x in objects}),
                    "bounds_mode_mesh_expansions": 0, "local_mesh_expansions": local_expansions,
                    "full_summary_chars": len(full.to_json()), "coarse_summary_chars": len(coarse.to_json())}
        check("live_collision_geometry", collision_check)

        def joint_check():
            rows = []
            for jid, path in truth.joints.items():
                if jid.startswith("robot/"):
                    continue
                try:
                    axis = truth.get_joint_axis(jid)
                except PrivilegedDataError as e:
                    if e.code == "unsupported_joint":
                        continue
                    raise
                limits = truth.get_joint_limits(jid)
                try:
                    position = truth.get_joint_position(jid)
                    coordinate = position.data
                except PrivilegedDataError as error:
                    assert error.code == "joint_state_unavailable"
                    position = None
                    coordinate = joint_coordinate(axis.data, limits.data)
                assert abs(np.linalg.norm(axis.data["direction_world"]) - 1) < 1e-6
                assert limits.data["lower"] <= limits.data["upper"]
                q = coordinate["position"]
                assert np.isfinite(q)
                assert limits.data["lower"] - .03 <= q <= limits.data["upper"] + .03, (jid, q, limits.data)
                rows.append({"id": jid, "axis": axis.to_dict(), "limits": limits.to_dict(), "native_position": position.to_dict() if position is not None else None, "validation_analysis": coordinate})
            return rows
        check("live_joint_queries", joint_check)

        def joint_motion_check():
            joints = [j for j in truth.joints if not j.startswith("robot/")]
            for jid in joints:
                try:
                    axis = truth.get_joint_axis(jid).data
                except PrivilegedDataError:
                    continue
                prim = truth._backend._joint(jid)
                body1 = str(prim.GetRelationship("physics:body1").GetTargets()[0])
                aliases = [n for n in task.object_prim_paths if truth.entities[n] == body1]
                if not aliases:
                    continue
                asset = env.scene.rigid_objects[aliases[0]]
                limits = truth.get_joint_limits(jid).data
                q0 = joint_coordinate(axis, limits)["position"]
                sign = 1 if q0 < (limits["lower"] + limits["upper"]) / 2 else -1
                force = np.zeros(3) if axis["kind"] == "revolute" else axis["direction_world"] * sign * 30
                torque = axis["direction_world"] * sign * 10 if axis["kind"] == "revolute" else np.zeros(3)
                forces = torch.tensor(force, dtype=torch.float32, device=env.device).reshape(1, 1, 3).repeat(args.num_envs, 1, 1)
                torques = torch.tensor(torque, dtype=torch.float32, device=env.device).reshape(1, 1, 3).repeat(args.num_envs, 1, 1)
                asset.set_external_force_and_torque(forces, torques, is_global=True)
                tick(24)
                asset.set_external_force_and_torque(torch.zeros_like(forces), torch.zeros_like(torques))
                q1 = joint_coordinate(truth.get_joint_axis(jid).data, limits)["position"]
                assert abs(q1 - q0) > 1e-4, (jid, q0, q1)
                return {"id": jid, "before": q0, "after": q1, "unit": "rad" if axis["kind"] == "revolute" else "m"}
            return {"not_applicable": "no selected task body with a supported joint"}
        check("live_joint_motion", joint_motion_check)

        if args.asset_free_response:
            def free_response_check():
                rows = []
                for jid in truth.joints:
                    if jid.startswith("robot/"):
                        continue
                    try:
                        axis = truth.get_joint_axis(jid)
                    except PrivilegedDataError as error:
                        if error.code == "unsupported_joint":
                            continue
                        raise
                    body1 = axis.data["body1"]
                    if len(body1) != 1:
                        continue
                    aliases = [n for n in task.object_prim_paths if truth.entities[n] == body1[0]]
                    if not aliases or aliases[0] not in env.scene.rigid_objects:
                        continue
                    asset = env.scene.rigid_objects[aliases[0]]
                    zeros = torch.zeros((args.num_envs, 1, 3), device=env.device)
                    asset.set_external_force_and_torque(zeros, zeros, is_global=True)
                    asset.write_root_velocity_to_sim(torch.zeros((args.num_envs, 6), device=env.device))
                    limits = truth.get_joint_limits(jid).data
                    prim = truth._backend._joint(jid)
                    authored = {}
                    for attr in prim.GetAttributes():
                        if attr.GetName().startswith(("drive:", "physxJoint:", "physics:")):
                            value = attr.Get()
                            authored[attr.GetName()] = {"value_repr": repr(value), "has_authored_value": attr.HasAuthoredValueOpinion()}
                    samples = []
                    for i in range(7):
                        if i:
                            tick(20)
                        frame = truth.get_joint_axis(jid)
                        measured = joint_coordinate(frame.data, limits)
                        contacts = [truth.get_contact(gripper, aliases[0], detail="points") for gripper in ("left_gripper", "right_gripper")]
                        sample = {"stamp": frame.to_dict()["stamp"], "analysis": measured,
                                  "pose": truth.get_pose(aliases[0]).to_dict(),
                                  "finger_contact_counts": [sum(r["count"] for r in c.data["contacts"]) for c in contacts]}
                        samples.append(sample)
                    rows.append({"joint": jid, "authored_joint_attributes": authored, "samples": samples,
                                 "zero_initial_velocity_applied": True, "external_test_force_removed": True,
                                 "observed_coordinate_change": samples[-1]["analysis"]["position"] - samples[0]["analysis"]["position"],
                                 "all_robot_and_environment_contacts_excluded": False,
                                 "can_attribute_motion_to_asset_without_further_controls": False})
                (args.output_dir / "asset_free_response.json").write_text(json.dumps(rows, indent=2) + "\n")
                return rows
            check("asset_free_response_recorded_without_automatic_blame", free_response_check)

        def contact_check():
            cube = env.scene.rigid_objects["ours_probe_cube"]
            saved = cube.data.root_state_w.clone()
            raised = saved[:, :7].clone()
            raised[:, 2] = 1.1
            cube.write_root_pose_to_sim(raised)
            cube.write_root_velocity_to_sim(torch.zeros_like(saved[:, 7:]))
            tick(1)
            negative = truth.get_contact("ours_probe_cube", "ours_probe_support")
            assert not negative.data["force_threshold_exceeded"]
            positive = None
            for _ in range(12):
                tick(12)
                positive = truth.get_contact("ours_probe_cube", "ours_probe_support")
                if positive.data["force_threshold_exceeded"]:
                    break
            assert positive.data["force_threshold_exceeded"], positive.to_dict()
            reverse = truth.get_contact("ours_probe_support", "ours_probe_cube")
            np.testing.assert_allclose(reverse.data["normal_forces_world"], -positive.data["normal_forces_world"])
            alias = next(iter(task.object_prim_paths))
            existing = truth.get_contact("left_gripper", alias)
            fingers = [n for n in truth.entities if n in ("robot/left_link17", "robot/left_link18")]
            single = [truth.get_contact(n, alias).to_dict() for n in fingers]
            assert len(single) == 2
            np.testing.assert_allclose(np.concatenate([np.asarray(v["data"]["normal_forces_world"]) for v in single]), existing.data["normal_forces_world"])
            return {"negative": negative.to_dict(), "positive": positive.to_dict(),
                    "task_finger_contact": existing.to_dict(), "individual_finger_contacts": single}
        check("live_contact_positive_negative", contact_check)

        def contact_details_check():
            negative_cube = env.scene.rigid_objects["ours_probe_cube"]
            saved = negative_cube.data.root_state_w.clone()
            raised = saved[:, :7].clone()
            raised[:, 2] = 1.1
            negative_cube.write_root_pose_to_sim(raised)
            negative_cube.write_root_velocity_to_sim(torch.zeros_like(saved[:, 7:]))
            tick(1)
            negative = truth.get_contact("ours_probe_cube", "ours_probe_support", detail="points")
            assert sum(r["count"] for r in negative.data["contacts"]) == 0
            positive = None
            for _ in range(16):
                tick(12)
                positive = truth.get_contact("ours_probe_cube", "ours_probe_support", detail="points")
                if positive.data["force_threshold_exceeded"]:
                    break
            assert positive.data["force_threshold_exceeded"]
            rows = positive.data["contacts"]
            assert len(rows) == 1 and rows[0]["count"] > 0
            row = rows[0]
            # Independent primitive geometry: support top is z=.55, cube
            # bottom is near it. Native contacts must be on that interface.
            np.testing.assert_allclose(row["points_world"][:, 2], .55, atol=.012)
            np.testing.assert_allclose(np.linalg.norm(row["normals_world"], axis=1), 1, atol=1e-5)
            vectors = (row["normal_force_n"][:, None] * row["normals_world"]).sum(0)
            np.testing.assert_allclose(vectors, positive.data["normal_forces_world"][0], rtol=2e-3, atol=.005)
            reverse = truth.get_contact("ours_probe_support", "ours_probe_cube", detail="points")
            np.testing.assert_allclose(reverse.data["normal_forces_world"], -positive.data["normal_forces_world"])
            np.testing.assert_array_equal(reverse.data["contacts"][0]["points_world"], row["points_world"])
            assert not row["shape_identity_available"] and not row["friction_available"]
            assert len(positive.to_json()) <= 8192
            positive.save(args.output_dir / "contact_readings")
            clones = []
            for i, other in enumerate(truths):
                reading = other.get_contact("ours_probe_cube", "ours_probe_support", detail="points")
                record = reading.data["contacts"][0]
                assert record["count"] > 0 and record["sensor_body"].startswith(f"/World/envs/env_{i}/")
                offset = np.asarray(env.scene.env_origins[i].cpu())
                local_points = record["points_world"] - offset
                np.testing.assert_allclose(local_points[:, 2], .55, atol=.012)
                assert np.all(np.abs(local_points[:, :2] - 20) < .08)
                clones.append({"env_id": i, "points": record["count"], "sensor_body": record["sensor_body"]})
            return {"negative": negative.to_dict(), "positive": positive.to_dict(),
                    "native_points_verified_against_support_geometry": True,
                    "native_normal_force_sum_verified": True, "clone_contact_isolation": clones}
        check("native_contact_points_normals_separations", contact_details_check)

        def mask_check():
            alias = next(iter(task.object_prim_paths))
            geom = truth.get_surface_geometry(alias).data["meshes"]
            pts = np.concatenate([m["vertices_world"] for m in geom])
            center = (pts.min(0) + pts.max(0)) / 2
            camera = env.scene.sensors["ours_truth_camera"]
            mask = None
            for delta in ([1.2, 0, .4], [-1.2, 0, .4], [0, 1.2, .4], [0, -1.2, .4], [0, 0, 1.2]):
                eyes = torch.tensor(center + delta, dtype=torch.float32, device=env.device).reshape(1, 3)
                targets = torch.tensor(center, dtype=torch.float32, device=env.device).reshape(1, 3)
                offsets = env.scene.env_origins - env.scene.env_origins[0]
                camera.set_world_poses_from_view(eyes.repeat(args.num_envs, 1) + offsets,
                                                 targets.repeat(args.num_envs, 1) + offsets)
                for _ in range(3):
                    env.sim.render()
                camera.update(0., force_recompute=True)
                mask = truth.get_visible_mask(alias, "ours_truth_camera")
                if mask.data["mask"].any():
                    break
            assert mask.data["mask"].shape == (256, 256)
            assert mask.data["mask"].any(), mask.to_dict()
            masks = [t.get_visible_mask(alias, "ours_truth_camera") for t in truths]
            assert all(m.data["mask"].any() for m in masks)
            assert all(m.data["prim_path"].startswith(f"/World/envs/env_{i}/") for i, m in enumerate(masks))
            np.save(args.output_dir / "visible_mask.npy", mask.data["mask"])
            rgb = np.asarray(camera.data.output["rgb"][0].cpu())
            from PIL import Image
            Image.fromarray(rgb[:, :, :3]).save(args.output_dir / "camera_rgb.png")
            Image.fromarray(mask.data["mask"].astype(np.uint8) * 255).save(args.output_dir / "visible_mask.png")
            return {"id": alias, "pixels": int(mask.data["mask"].sum()), "camera_frame": mask.data["camera_frame"],
                    "instance_ids": list(mask.data["instance_ids"]),
                    "per_environment_pixels": [int(m.data["mask"].sum()) for m in masks]}
        check("live_rendered_mask", mask_check)

        def output_check():
            rows = []
            samples = [(alias, truth.get_surface_geometry(alias)) for alias in task.object_prim_paths]
            samples.append(("mask", truth.get_visible_mask(next(iter(task.object_prim_paths)), "ours_truth_camera")))
            def compare(a, b):
                if isinstance(a, np.ndarray):
                    np.testing.assert_array_equal(a, b)
                    assert a.dtype == b.dtype and not b.flags.writeable
                elif isinstance(a, dict):
                    assert a.keys() == b.keys()
                    for key in a:
                        compare(a[key], b[key])
                elif isinstance(a, (list, tuple)):
                    assert len(a) == len(b)
                    for x, y in zip(a, b):
                        compare(x, y)
                else:
                    assert a == b
            for name, reading in samples:
                saved = reading.save(args.output_dir / "readings")
                loaded = Reading.load(saved["output"]["artifact"]["manifest_path"])
                compare(reading.data, loaded.data)
                assert reading.stamp == loaded.stamp and reading.source == loaded.source
                size = len(json.dumps(saved, allow_nan=False))
                assert size <= 8192 and len(repr(reading)) <= 8192
                rows.append({"id": name, "summary_chars": size, "artifact": saved["output"]["artifact"],
                             "full_arrays_roundtrip": True})
            return rows
        check("bounded_output_and_lossless_snapshot", output_check)

        def errors_check():
            errors = {}
            for name, call in {
                "unknown_entity": lambda: truth.get_pose("missing"),
                "invalid_bounds": lambda: truth.get_collision_geometry([[1, 2, 3], [0, 0, 0]]),
                "invalid_detail": lambda: truth.get_collision_geometry(detail="bad"),
                "contact_unavailable": lambda: truth.get_contact(next(iter(task.object_prim_paths)), "ours_probe_support"),
                "mask_unavailable": lambda: truth.get_visible_mask(next(iter(task.object_prim_paths)), "head_camera"),
            }.items():
                try:
                    call()
                except PrivilegedDataError as e:
                    assert e.code == name, (name, e.code)
                    errors[name] = e.code
                else:
                    raise AssertionError(name)
            return errors
        check("explicit_unavailable_errors", errors_check)

        def isolation_check():
            before = (env.sim.current_time, env.common_step_counter, env.scene.rigid_objects["ours_probe_cube"].data.root_state_w.clone())
            for _ in range(3):
                truth.get_pose("ours_probe_cube")
                truth.get_contact("ours_probe_cube", "ours_probe_support")
                truth.get_visible_mask(next(iter(task.object_prim_paths)), "ours_truth_camera")
            assert env.sim.current_time == before[0] and env.common_step_counter == before[1]
            assert torch.equal(env.scene.rigid_objects["ours_probe_cube"].data.root_state_w, before[2])
            if args.num_envs > 1:
                poses = [t.get_pose("ours_probe_cube").data["position"] for t in truths]
                expected = np.asarray(env.scene.env_origins.cpu())
                np.testing.assert_allclose(poses[1] - poses[0], expected[1] - expected[0], atol=2e-5)
            return {"read_only": True, "env_count": args.num_envs, "configuration_copy": True}
        check("read_only_and_environment_isolation", isolation_check)

        def reset_check():
            # This environment disables automatic reset on completion. Explicit
            # reset must still refresh all reader outputs without a new reader.
            env._has_stepped = False
            env.reset(seed=args.seed)
            p = truth.get_pose("ours_probe_cube")
            np.testing.assert_allclose(p.data["position"], np.asarray(env.scene.rigid_objects["ours_probe_cube"].data.root_pos_w[0].cpu()), atol=1e-6)
            return {"pose": p.to_dict(), "joints": joint_check()}
        check("live_reset_refresh", reset_check)
        report["status"] = "passed"
        return 0
    except BaseException as e:
        report.update(status="failed", error=str(e), traceback=traceback.format_exc())
        traceback.print_exc()
        return 1
    finally:
        report["wall_seconds"] = time.time() - started
        save()
        if env is not None:
            env.close()
        launcher.app.close()


if __name__ == "__main__":
    raise SystemExit(main())

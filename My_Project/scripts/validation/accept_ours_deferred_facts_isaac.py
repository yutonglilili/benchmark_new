"""Native sampled-state ownership test; never a policy/task-success result."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def main():
    ctypes.CDLL(str(Path(sys.prefix)/'lib/libstdc++.so.6'), mode=ctypes.RTLD_GLOBAL)
    from isaaclab.app import AppLauncher
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    AppLauncher.add_app_launcher_args(parser)
    args = parser.parse_args();args.enable_cameras = True
    from robolab.benchmark.storage import output_path, storage_environment, prepare_storage
    args.output = output_path(args.output)
    args.output.mkdir(parents=True, exist_ok=False)
    os.environ.update(prepare_storage(storage_environment(args.output)))
    from robolab.eval.runtime_setup import evaluation_kit_args
    args.kit_args = evaluation_kit_args(getattr(args, 'kit_args', ''))
    os.environ['LYT_OUTPUT_DIR'] = str(args.output.resolve())
    report = {'status':'running', 'scope':__doc__, 'checks':[],
              'source_sha256':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
                for p in (ROOT/'policies/ours').rglob('*.py')}}
    def save():
        (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    save();began = time.monotonic();app = AppLauncher(args);runtime = None
    try:
        import numpy as np
        import torch
        import omni.usd
        from pxr import Gf, UsdGeom, Vt
        from robolab.core.runtime import IsaacLift2Runtime, configure_lift2_runtime
        from robolab.registrations.full_scene import register_full_scene_envs
        from policies.ours.privileged import PrivilegedScene
        from policies.ours.inner.evidence import FactRecorder
        from policies.ours.inner.snapshot import SnapshotScene
        from policies.ours.tool_pool.storage import identity as fingerprint

        import yaml
        catalog = yaml.safe_load((ROOT/'configs/benchmark/single_skill_tasks.yaml').read_text())
        task = next(t for t in catalog['tasks'] if t['task_id']=='task_04')
        protected = {name:hashlib.sha256((ROOT/task[name]).read_bytes()).hexdigest()
                     for name in ['task_file','seed_file','scene_usd']}
        os.environ['ROBOLAB_TASK_SCENE_USD'] = str((ROOT/task['scene_usd']).resolve(strict=True))
        original = register_full_scene_envs(str((ROOT/task['task_file']).resolve(strict=True)),action_mode='joint_position',
                    evaluation_mode='diagnostic')[Path(task['task_file']).stem]
        def config():
            cfg = original()
            return PrivilegedScene.configure(cfg,cameras=('head_camera','left_wrist_camera','right_wrist_camera'))
        configure_lift2_runtime(config,device=args.device,evaluation_mode='diagnostic',rendering_mode='performance')
        runtime = IsaacLift2Runtime(enable_render=True,camera_warmup_steps=5);runtime.reset(seed=1)
        env = runtime.env;truth = PrivilegedScene(env);body = env.scene.rigid_objects['bowl']
        robot = env.scene.articulations['robot']
        joint = next(j for j in truth.joints if j.startswith('robot/') and j.split('/')[-1] in robot.joint_names)
        joint_index = robot.joint_names.index(joint.split('/')[-1])
        recorder = FactRecorder(env,args.output/'facts',queries=[dict(method='get_joint_position', args=[joint])])
        entity = 'bowl'
        if entity not in truth.entities:
            raise AssertionError('expected native bowl entity missing from task configuration')
        expected = {}
        velocities = {}
        joint_positions = {}
        def sample(phase):
            expected[phase] = (truth.get_pose(entity),truth.get_surface_geometry(entity))
            joint_positions[phase] = float(robot.root_physx_view.get_dof_positions()[0, joint_index])
            velocities[phase] = body.data.root_com_vel_w[0].detach().cpu().numpy().copy()
            start = time.monotonic()
            recorder.capture({'call_id':'native/1','tool_id':'t001','call_site_id':'ownership','phase':phase})
            report.setdefault('capture_seconds',{})[phase] = time.monotonic()-start
        def move(offset):
            pose = body.data.root_state_w[:,:7].clone()
            pose[:,:3] += torch.tensor(offset,device=pose.device)
            body.write_root_pose_to_sim(pose)
            body.write_root_velocity_to_sim(torch.zeros((1,6),device=pose.device))
            runtime._hold_fixed_base();env.step(runtime._action.clone())

        sample('before');move([.17,0.,.21]);sample('after')
        move([-.33,.08,.19])
        # Change the live normal attribute after both captures. The earlier
        # Get() values must remain valid even after the prim's value changes.
        stage = omni.usd.get_context().get_stage()
        changed = 0
        for mesh in expected['after'][1].data['meshes']:
            attribute = UsdGeom.Mesh(stage.GetPrimAtPath(mesh['prim_path'])).GetNormalsAttr()
            old = attribute.Get()
            if old is not None and len(old):
                values = np.tile(np.array([1.,0.,0.],np.float32),(len(old),1))
                attribute.Set(Vt.Vec3fArray.FromNumpy(values));changed += 1
        # Also verify the SDK's actual COW value-copy semantics directly.
        a = Vt.Vec3fArray([Gf.Vec3f(0.,0.,1.)]);b = Vt.Vec3fArray(a)
        a[0] = Gf.Vec3f(1.,0.,0.)
        np.testing.assert_array_equal(np.asarray(b),[[0.,0.,1.]])
        report['normal_attributes_changed_after_capture'] = changed
        assert not (args.output/'facts/index.json').exists()
        start=time.monotonic();recorder.finalize();report['finalize_seconds']=time.monotonic()-start
        facts={'root':str(recorder.directory.resolve()),'execution_id':str(args.output.resolve()),**recorder.index['calls'][fingerprint('native/1')]}
        for phase,(pose,geometry) in expected.items():
            snapshot = SnapshotScene(facts,phase=phase)
            assert snapshot.get_joint_position(joint).data['position'] == joint_positions[phase]
            for camera in snapshot.scene_catalog()['cameras']:
                frame = snapshot.get_camera_state(camera).data['camera_frame']
                if frame is not None:
                    assert snapshot.sample['camera_frames'][camera] == frame
            velocity = snapshot.get_body_velocity(entity).data
            np.testing.assert_allclose(velocity['linear_world_m_s'], velocities[phase][:3], atol=1e-5)
            np.testing.assert_allclose(velocity['angular_world_rad_s'], velocities[phase][3:], atol=1e-5)
            saved_pose = snapshot.get_pose(entity)
            np.testing.assert_array_equal(saved_pose.data['position'],pose.data['position'])
            loaded = snapshot.get_surface_geometry(entity)
            assert loaded.stamp == geometry.to_dict()['stamp']
            for actual,reference in zip(loaded.data['meshes'],geometry.data['meshes'],strict=True):
                assert actual.keys() == reference.keys()
                for key,value in reference.items():
                    if isinstance(value,np.ndarray):np.testing.assert_array_equal(actual[key],value)
                    else:assert actual[key] == value,(phase,key)
        assert not np.array_equal(expected['before'][0].data['position'],expected['after'][0].data['position'])
        report['checks'] += ['native_body_moved_between_samples','COM_velocity_matches_native_state_before_and_after','requested_joint_position_matches_PhysX','frame_metadata_matches_camera_state','both_original_pose_and_surface_values_exact',
            'later_usd_normal_edits_do_not_change_samples','native_usd_cow_value_copy',
            'no_geometry_archive_write_during_capture','original_sample_clocks_preserved']
        assert protected == {name:hashlib.sha256((ROOT/task[name]).read_bytes()).hexdigest() for name in protected}
        report['checks'].append('original_task_seed_scene_files_unchanged')
        report['collection'] = recorder.index['collection'];report['status']='passed'
    except BaseException:
        report['status']='failed';report['error']=traceback.format_exc();traceback.print_exc()
    finally:
        report['wall_seconds']=time.monotonic()-began;save()
        print('OURS_DEFERRED_VALIDATION',json.dumps({'status':report['status'],'error':report.get('error','')[-1000:]}),flush=True)
        if runtime is not None:runtime.close()
        app.app.close()
    return 0 if report['status']=='passed' else 1


if __name__=='__main__':
    raise SystemExit(main())

"""Real robot-environment smoke and native convex reload checks for new assets.

Each invocation owns one Isaac process and one task/scene. Record baseline and
optimized results separately; this is asset acceptance, not policy success.
"""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import traceback

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))


def main():
    ctypes.CDLL(str(Path(sys.prefix)/'lib/libstdc++.so.6'),mode=ctypes.RTLD_GLOBAL)
    from isaaclab.app import AppLauncher
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task-file',required=True,type=Path)
    parser.add_argument('--scene',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--steps',type=int,default=120)
    parser.add_argument('--seed',type=int,default=1)
    parser.add_argument('--reference',type=Path)
    parser.add_argument('--expected-mass',type=Path,help='One original-source native mass-query task record; verify every body in live PhysX')
    parser.add_argument('--profile-geometry',action='store_true',
                        help='Profile exact privileged surface reads and lossless saves in this diagnostic environment')
    parser.add_argument('--collision-scan',action='store_true',help='Sample native ray surfaces; diagnostic only')
    parser.add_argument('--native-contact-properties',action='store_true',
                        help='Read live PhysX shape friction/restitution/contact and rest offsets; no parameter writes')
    parser.add_argument('--reference-collision-scan',type=Path,help='Original-asset rays to repeat exactly')
    AppLauncher.add_app_launcher_args(parser)
    args=parser.parse_args();args.enable_cameras=True
    if args.reference_collision_scan and not args.collision_scan:
        parser.error('--reference-collision-scan requires --collision-scan')
    args.output.mkdir(parents=True,exist_ok=False)
    os.environ['ROBOLAB_TASK_SCENE_USD']=str(args.scene.resolve())
    os.environ['LYT_OUTPUT_DIR']=str(args.output.resolve())
    report={'status':'running','scene':str(args.scene.resolve()),'task_file':str(args.task_file),
            'scope':'real Isaac robot task reset, RGB/depth, passive contact settling; not full policy execution',
            'seed':args.seed,'steps':args.steps,
            'validator_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    def save():
        (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    save();started=time.time();launcher=AppLauncher(args);backend=None
    try:
        import numpy as np
        import torch
        from PIL import Image
        from pxr import UsdGeom
        from robolab.core.runtime import IsaacLift2Runtime,configure_lift2_runtime
        from robolab.core.task.task_utils import load_task_from_file
        from robolab.registrations.full_scene import register_full_scene_envs
        cfg=register_full_scene_envs(str(args.task_file.resolve()),action_mode='joint_position',evaluation_mode='diagnostic')[args.task_file.stem]
        if args.collision_scan:
            original_cfg=cfg
            def query_cfg():
                value=original_cfg()
                value.sim.enable_scene_query_support=True
                return value
            cfg=query_cfg
        configure_lift2_runtime(cfg,device=args.device,evaluation_mode='diagnostic',rendering_mode='performance')
        t=time.time();backend=IsaacLift2Runtime(enable_render=True,camera_warmup_steps=5)
        backend.reset(seed=args.seed);report['load_reset_seconds']=time.time()-t
        env=backend.env
        # Authored mass attributes alone do not prove unchanged dynamics:
        # PhysX can compute mass/inertia from collision geometry at load time.
        report['physical_properties']={}
        for name,asset in env.scene.rigid_objects.items():
            view=asset.root_physx_view
            values={'mass':view.get_masses()[0], 'inertia':view.get_inertias()[0],
                    'center_of_mass_pose':view.get_coms()[0]}
            for key,value in values.items():
                if not torch.isfinite(value).all():
                    raise AssertionError('nonfinite native physical property: '+name+'/'+key)
            report['physical_properties'][name]={key:value.detach().cpu().tolist() for key,value in values.items()}
        if args.expected_mass:
            import omni.usd
            from pxr import UsdPhysics
            from scipy.spatial.transform import Rotation
            expected=json.loads(args.expected_mass.read_text())
            stage=omni.usd.get_context().get_stage()
            rigid_paths=[str(p.GetPath()) for p in stage.Traverse() if p.HasAPI(UsdPhysics.RigidBodyAPI)
                         and UsdPhysics.RigidBodyAPI(p).GetRigidBodyEnabledAttr().Get()]
            report['native_mass_roundtrip']={'source':str(args.expected_mass.resolve()),'bodies':[],'status':'checking'}
            for body in expected['bodies']:
                suffix=body['path'].removeprefix('/root')
                matches=[p for p in rigid_paths if p.endswith(suffix)]
                if len(matches)!=1:raise AssertionError('ambiguous/missing source body: '+body['path']+' '+repr(matches))
                view=env.sim.physics_sim_view.create_rigid_body_view(matches[0])
                if view.count!=1:raise AssertionError('missing live PhysX body: '+matches[0])
                mass=view.get_masses()[0].detach().cpu().numpy()
                inertia=view.get_inertias()[0].detach().cpu().numpy().reshape(3,3)
                com=view.get_coms()[0].detach().cpu().numpy()
                rotation=Rotation.from_quat(body['principal_axes_xyzw']).as_matrix()
                expected_inertia=rotation@np.diag(body['principal_inertia'])@rotation.T
                # A tensor's off-diagonal entries can be arbitrarily close
                # to zero after changing frames. Scale its rounding bound by
                # the full tensor, not each near-zero component independently.
                inertia_error=float(np.max(abs(inertia-expected_inertia)))
                inertia_scale=float(np.linalg.norm(expected_inertia,ord=2))
                inertia_tolerance=1e-10+2e-6*inertia_scale
                report['native_mass_roundtrip']['bodies'].append({'source_path':body['path'],'live_path':matches[0],
                    'mass_abs_error':float(np.max(abs(mass-body['mass']))),
                    'inertia_tensor_max_abs_error':inertia_error,
                    'inertia_tensor_scale':inertia_scale,'inertia_tensor_tolerance':inertia_tolerance,
                    'inertia_tensor_live':inertia.tolist(),'inertia_tensor_expected':expected_inertia.tolist(),
                    'com_position_max_abs_error_m':float(np.max(abs(com[:3]-body['center_of_mass'])))})
                np.testing.assert_allclose(mass,body['mass'],rtol=1e-6,atol=1e-7)
                if inertia_error>inertia_tolerance:
                    raise AssertionError(f'native inertia tensor changed: {inertia_error} > {inertia_tolerance}')
                np.testing.assert_allclose(com[:3],body['center_of_mass'],rtol=1e-6,atol=1e-7)
            report['native_mass_roundtrip']['status']='passed'
        def snapshot():
            result={}
            for name,asset in env.scene.rigid_objects.items():
                state=asset.data.root_state_w[0].detach().cpu().numpy()
                if not np.isfinite(state).all():raise AssertionError('nonfinite body state: '+name)
                result[name]={'position':state[:3].tolist(),'quaternion_wxyz':state[3:7].tolist(),'velocity':state[7:].tolist()}
            robot=env.scene.articulations['robot']
            if not torch.isfinite(robot.data.joint_pos).all():raise AssertionError('nonfinite robot joints')
            return result
        report['before']=snapshot();t=time.time()
        if args.native_contact_properties:
            import omni.usd
            from pxr import UsdPhysics
            contact = {}
            stage = omni.usd.get_context().get_stage()
            scene_root = env.scene.env_prim_paths[0] + '/scene'
            named = {str(asset.root_physx_view.prim_paths[0]): ('rigid/' + name, asset.root_physx_view)
                     for name, asset in env.scene.rigid_objects.items()}
            views = []
            # Navigation targets and other scene bodies need not be registered
            # as IsaacLab RigidObjects. Enumerate the actual source physics
            # bodies so an empty wrapper list cannot certify their contacts.
            for prim in stage.Traverse():
                path = str(prim.GetPath())
                if not path.startswith(scene_root + '/') or not prim.HasAPI(UsdPhysics.RigidBodyAPI):
                    continue
                if not UsdPhysics.RigidBodyAPI(prim).GetRigidBodyEnabledAttr().Get():
                    continue
                if path in named:
                    name, view = named[path]
                else:
                    name = 'rigid_path/' + path[len(scene_root) + 1:]
                    view = env.sim.physics_sim_view.create_rigid_body_view(path)
                if view.count != 1:
                    raise AssertionError('missing/ambiguous native contact body: ' + path)
                views.append((name, path, view))
            for name, asset in env.scene.articulations.items():
                views.append(('articulation/' + name, str(asset.root_physx_view.prim_paths[0]), asset.root_physx_view))
            for name, path, view in views:
                if view.max_shapes == 0:
                    contact[name] = {'prim_path': path, 'status': 'no_native_shapes', 'shape_count': 0,
                                     'material_properties': [], 'contact_offsets_m': [], 'rest_offsets_m': []}
                    continue
                try:
                    values = {'material_properties': view.get_material_properties()[0],
                              'contact_offsets_m': view.get_contact_offsets()[0],
                              'rest_offsets_m': view.get_rest_offsets()[0]}
                except Exception as error:
                    raise RuntimeError(f'native contact read failed: {name}, path={path}, shapes={view.max_shapes}') from error
                if not all(torch.isfinite(value).all() for value in values.values()):
                    raise AssertionError('nonfinite native contact property: ' + name)
                contact[name] = {'prim_path': path, 'status': 'captured', 'shape_count': view.max_shapes,
                                 **{key: value.detach().cpu().tolist() for key, value in values.items()}}
            (args.output / 'native_contact_properties.json').write_text(json.dumps(contact, indent=2) + '\n')
            report['native_contact_properties'] = str(args.output / 'native_contact_properties.json')
        # Physics stepping with public runtime's unchanged holding action.
        # No candidate/asset side forcing or teleported success fixtures.
        for _ in range(args.steps):
            backend._hold_fixed_base()
            env.step(backend._action.clone())
        report['stepping_seconds']=time.time()-t
        report['after']=snapshot()
        report['task_success']=bool(load_task_from_file(str(args.task_file.resolve())).terminations().success.func(env)[0])
        cameras={}
        for name in ['head_camera','left_wrist_camera','right_wrist_camera']:
            observation=backend.get_camera_observation(name)
            imgs=observation['images']
            rgb=np.asarray(imgs['rgb'])[...,:3].astype(np.uint8)
            Image.fromarray(rgb).save(args.output/(name+'.png'))
            info={'rgb_shape':list(rgb.shape),'rgb_std':float(rgb.std())}
            depth=imgs.get('depth')
            if depth is not None:
                depth=np.asarray(depth,dtype=np.float32)
                np.savez_compressed(args.output/(name+'_depth.npz'),depth=depth)
                info.update(depth_shape=list(depth.shape),finite_depth_fraction=float(np.isfinite(depth).mean()))
            cameras[name]=info
        report['cameras']=cameras
        if args.collision_scan:
            from scripts.assets.collision_alignment import scan
            result=scan(env,args.output,reference=args.reference_collision_scan)
            report['collision_scan']={k:result[k] for k in ('status','issues','tolerance_m')}
        if args.profile_geometry:
            import cProfile
            import io
            import pstats
            from policies.ours.privileged import PrivilegedScene
            truth=PrivilegedScene(env)
            report['privileged_geometry_profile']=[]
            for entity in env.cfg.object_prim_paths:
                for repeat in range(2):
                    profile=cProfile.Profile();t=time.monotonic();profile.enable()
                    reading=truth.get_surface_geometry(entity)
                    profile.disable();read_seconds=time.monotonic()-t
                    target=args.output/'geometry_profile'/entity/str(repeat)
                    t=time.monotonic();summary=reading.save(target,max_chars=2048,max_items=2)
                    save_seconds=time.monotonic()-t
                    stream=io.StringIO()
                    pstats.Stats(profile,stream=stream).sort_stats('cumulative').print_stats(25)
                    (target/'read_profile.txt').write_text(stream.getvalue())
                    row={'entity':entity,'repeat':repeat,'read_seconds':read_seconds,
                         'save_seconds':save_seconds,'meshes':len(reading.data['meshes']),
                         'vertices':sum(m['vertex_count'] for m in reading.data['meshes']),
                         'arrays_bytes':Path(summary['output']['artifact']['arrays_path']).stat().st_size}
                    report['privileged_geometry_profile'].append(row)
                    print('ASSET_GEOMETRY_PROFILE',json.dumps(row),flush=True);save()
        if args.reference:
            baseline=json.loads((args.reference/'report.json').read_text())
            comparison={'bodies':{},'cameras':{}}
            for name,state in report['after'].items():
                other=baseline['after'][name]
                position=float(np.linalg.norm(np.array(state['position'])-other['position']))
                q=np.array(state['quaternion_wxyz'],dtype=float)
                ref=np.array(other['quaternion_wxyz'],dtype=float)
                # PhysX float32 quaternions can have norms slightly off one;
                # compare rotations, not that numerical normalization error.
                dot=abs(float((q/np.linalg.norm(q))@(ref/np.linalg.norm(ref))))
                angle=float(2*np.arccos(np.clip(dot,-1,1)))
                comparison['bodies'][name]={'position_delta_m':position,'angle_delta_rad':angle}
            for name in cameras:
                x=np.asarray(Image.open(args.reference/(name+'.png')),dtype=float)
                y=np.asarray(Image.open(args.output/(name+'.png')),dtype=float)
                comparison['cameras'][name]={'mean_absolute_rgb_255':float(abs(x-y).mean()),'p99_absolute_rgb_255':float(np.quantile(abs(x-y),.99))}
                a=args.reference/(name+'_depth.npz');b=args.output/(name+'_depth.npz')
                if a.exists() and b.exists():
                    with np.load(a) as aa,np.load(b) as bb:
                        old,new=aa['depth'],bb['depth'];mask=np.isfinite(old)&np.isfinite(new)
                        comparison['cameras'][name].update(depth_mean_absolute_m=float(np.mean(abs(old[mask]-new[mask]))),depth_p99_absolute_m=float(np.quantile(abs(old[mask]-new[mask]),.99)))
            report['comparison']=comparison
            if 'physical_properties' in baseline:
                comparison['physical_properties']={}
                for name,properties in report['physical_properties'].items():
                    comparison['physical_properties'][name]={key:float(np.max(np.abs(
                        np.asarray(value)-np.asarray(baseline['physical_properties'][name][key]))))
                        for key,value in properties.items()}
        report['status']='passed_smoke_pending_behavior_comparison'
    except BaseException:
        report['status']='failed';report['error']=traceback.format_exc();traceback.print_exc()
    finally:
        report['wall_seconds']=time.time()-started
        save();print('ASSET_NATIVE_RESULT',json.dumps({'status':report['status'],'wall_seconds':report['wall_seconds'],'error':report.get('error','')[-1200:]}),flush=True)
        if backend is not None:backend.close()
        launcher.app.close()
    return 0 if report['status'].startswith('passed') else 1


if __name__=='__main__':
    raise SystemExit(main())

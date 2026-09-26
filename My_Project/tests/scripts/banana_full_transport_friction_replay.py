"""Four-parameter direct banana transport and placement diagnostic, no tools."""
import argparse
import ctypes
import json
import math
import os
from pathlib import Path
import sys
import traceback

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def main():
    ctypes.CDLL(str(Path(sys.prefix)/'lib/libstdc++.so.6'), mode=ctypes.RTLD_GLOBAL)
    from isaaclab.app import AppLauncher
    p = argparse.ArgumentParser()
    p.add_argument('--output-dir', required=True)
    p.add_argument('--cases', nargs='+', choices=['baseline','friction_x2','force_x2','both_x2'], default=['baseline','friction_x2','force_x2','both_x2'])
    AppLauncher.add_app_launcher_args(p)
    args = p.parse_args()
    args.enable_cameras = True
    out = Path(args.output_dir).resolve()
    out.mkdir(parents=True, exist_ok=False)
    os.environ['LYT_OUTPUT_DIR'] = str(out)
    os.environ['ROBOLAB_MOTION_CAMERA_PERIOD_S'] = str(1/15)
    os.environ['ROBOLAB_TASK_SCENE_USD'] = str(ROOT/'assets/optimized_sinle_skill_tasks_small/Task_01_banana_plate/seeds/evaluation/seed_0009.usda')
    app = AppLauncher(args).app
    report = {'method': 'Reconstructed fixed targets, not original per-step replay. Robot initialized at recorded open-finger grasp pose; object remains in seed scene. No tool session or planner.', 'cases': []}
    backend = None
    try:
        import numpy as np
        import torch
        from robolab.core.runtime import IsaacLift2Runtime, configure_lift2_runtime
        from robolab.core.motion.lift2_model import FULL_JOINT_NAMES, GRIPPER_JOINT_NAMES
        from robolab.core.task.task_utils import load_task_from_file
        from robolab.registrations.full_scene import register_full_scene_envs
        from robolab.tasks.single_skill_tasks.common import get_world
        taskfile = ROOT/'robolab/tasks/single_skill_tasks/task_01_banana_plate.py'
        task = load_task_from_file(str(taskfile))
        generated = register_full_scene_envs(task=str(taskfile), action_mode='joint_position', decimation=8, evaluation_mode='full')
        configure_lift2_runtime(generated[taskfile.stem], device=args.device, evaluation_mode='full', rendering_mode='performance', dynamic_object_names=tuple(task.object_prim_paths), dynamic_object_prim_paths=tuple(task.object_prim_paths.values()))
        backend = IsaacLift2Runtime(enable_render=True)
        backend.reset(seed=9)
        robot = backend.env.scene['robot']
        phys = robot.root_physx_view
        materials = phys.get_material_properties().clone()
        # Map articulation shape indices exactly as IsaacLab material randomization does.
        counts = []
        for path in phys.link_paths[0]:
            view = robot._physics_sim_view.create_rigid_body_view(path)
            counts.append(view.max_shapes)
        assert sum(counts) == materials.shape[1], (counts, materials.shape)
        shape_ids = []
        offset = 0
        for name, count in zip(robot.body_names, counts):
            if name in ('left_link17', 'left_link18'):
                shape_ids.extend(range(offset, offset+count))
            offset += count
        assert shape_ids, robot.body_names
        joint_ids = [robot.joint_names.index(n) for n in GRIPPER_JOINT_NAMES[0]]
        orig_k = robot.data.joint_stiffness[:, joint_ids].clone()
        orig_d = robot.data.joint_damping[:, joint_ids].clone()
        orig_e = robot.data.joint_effort_limits[:, joint_ids].clone()
        archive = ROOT/'outputs/manual_banana_left30_seed09_20260924_video/tool_trace'
        grasp = json.loads((archive/'grasp_object_000012.json').read_text())
        solutions = [e['solution_rad'] for e in grasp['capability_events'] if e['phase']=='solve_ik']
        q_grasp, q_lift = np.array(solutions[0]), np.array(solutions[-1])
        base = grasp['state_before']['base_world']
        report['original_materials'] = materials[:,shape_ids].tolist()
        report['finger_shape_ids'] = shape_ids
        report['original_drive'] = {'stiffness':orig_k.tolist(),'damping':orig_d.tolist(),'effort_limit':orig_e.tolist()}
        source_report=json.loads((archive.parent/'report.json').read_text())
        original_banana=np.array(source_report['initial_objects']['banana']['position'])
        original_plate=np.array(source_report['initial_objects']['plate']['position'])
        start_base=np.array([*base['xyz_m'][:2],base['yaw_rad']])
        forward=np.array([math.cos(start_base[2]),math.sin(start_base[2]),0.])
        right=np.array([math.sin(start_base[2]),-math.cos(start_base[2]),0.])
        back_goal=start_base-2*forward
        right_goal=back_goal+right
        dock_goal=start_base+np.array([*(original_plate-original_banana)[:2],0.])
        rear_dock=dock_goal-2*forward
        report['fixed_route']={'start':start_base.tolist(),'back2m':back_goal.tolist(),'right1m':right_goal.tolist(),'rear_dock':rear_dock.tolist(),'plate_dock':dock_goal.tolist(),'left_turn_radians':2*math.pi,'turn_speed_limit_rad_s':1.2,'placement_joint_fraction_between_grasp_and_lift':.5,'placement_note':'Same grasp orientation, dock shifted by original banana-to-plate XY offset, lower halfway from lift to grasp then release; no object tracking corrections.'}
        full_ids = [robot.joint_names.index(n) for n in FULL_JOINT_NAMES]
        old_update = backend._update_step_result
        for label, friction_mult, force_mult in [('baseline',1,1),('friction_x2',2,1),('force_x2',1,2),('both_x2',2,2)]:
            if label not in args.cases:
                continue
            print('DIRECT_CASE',label,flush=True)
            backend._update_step_result = old_update
            backend.reset(seed=9)
            mat = materials.clone()
            mat[:,shape_ids,:2] *= friction_mult
            phys.set_material_properties(mat, torch.tensor([0],dtype=torch.int32))
            robot.write_joint_stiffness_to_sim(orig_k*force_mult,joint_ids=joint_ids)
            robot.write_joint_damping_to_sim(orig_d,joint_ids=joint_ids)
            robot.write_joint_effort_limit_to_sim(orig_e*force_mult,joint_ids=joint_ids)
            root = robot.data.root_state_w.clone()
            root[0,:3] = torch.tensor(base['xyz_m'],device=args.device)
            xyzw = base['quaternion_xyzw']
            root[0,3:7] = torch.tensor([xyzw[3],*xyzw[:3]],device=args.device)
            root[:,7:] = 0
            robot.write_root_state_to_sim(root)
            joints = robot.data.joint_pos.clone()
            joints[:,full_ids] = torch.tensor(q_grasp,device=args.device,dtype=torch.float32)
            joints[:,joint_ids] = .044
            robot.write_joint_state_to_sim(joints,torch.zeros_like(joints))
            backend.env.action_manager.get_term(backend.schema.terms['base']).reset()
            backend.env.scene.update(backend.env.cfg.sim.dt)
            backend._lift_target = float(q_grasp[3])
            backend._action = backend._make_hold_action()
            case_dir = out/label
            case_dir.mkdir()
            case = {'case':label,'samples':[], 'events':[], 'actual_materials':phys.get_material_properties()[:,shape_ids].tolist(), 'actual_stiffness':robot.data.joint_stiffness[:,joint_ids].tolist(),'actual_effort_limits':robot.data.joint_effort_limits[:,joint_ids].tolist()}
            report['cases'].append(case)
            phase = 'settle_open'
            def sample():
                pos, quat = get_world(backend.env).get_pose('banana',env_id=0)
                tcp,_ = backend.get_tcp_pose_world(0)
                bp,_,yaw = backend.get_base_pose_world()
                return {'phase':phase,'step':backend._sim_step_count,'banana':pos.tolist(),'banana_quaternion_wxyz':quat.tolist(),'tcp':np.asarray(tcp).tolist(),'base':[*bp[:2].tolist(),yaw], 'contact':backend.get_gripper_diagnostic_snapshot(0), 'task_success':backend.task_completed()}
            def update(result):
                old_update(result)
                case['samples'].append(sample())
                backend._record_frame()
            backend._update_step_result = update
            backend.start_streaming_video_capture(case_dir/'spool',fps=15)
            backend.start_streaming_video_turn(0)
            def steps(n):
                for _ in range(n): backend._step_once()
            def mark():
                s=sample(); case['events'].append(s)
                print('DIRECT_EVENT',label,phase,'banana',s['banana'],'tcp',s['tcp'],'bilateral',s['contact'].get('bilateral_contact_objects'),flush=True)
                (case_dir/'progress.json').write_text(json.dumps(case,indent=2,default=lambda x:x.tolist() if hasattr(x,'tolist') else str(x)))
            steps(8);mark()
            phase='close'
            backend._gripper_closed_command[0]=True
            backend._gripper_opening_fraction_command[0]=0.0
            gs=backend._term_slice(backend.schema.gripper_term(backend._arm_name(0)),1)
            backend._action[:,gs]=.5;steps(1)
            backend._action[:,gs]=1.;steps(31);mark()
            phase='lift'
            for alpha in np.linspace(0,1,24):
                q=q_grasp*(1-alpha)+q_lift*alpha
                backend._action[:,backend._term_slice(backend.schema.arm_term(backend._arm_name(0)),6)]=torch.tensor(q[4:10],device=args.device,dtype=torch.float32)
                steps(1)
            steps(10);mark()
            def base_to(goal,max_steps=220):
                bp,_,yaw=backend.get_base_pose_world()
                return backend.execute_base_pose_trajectory(np.vstack([[*bp[:2],yaw],goal]),rotation_angular_speed=1.2,tracking_max_steps=max_steps,position_tolerance=.01,yaw_tolerance=.01)
            case['movement_results']={}
            phase='back2m';case['movement_results'][phase]=base_to(back_goal);mark()
            phase='left_turn360'
            turn_results=[]
            for angle in np.linspace(math.pi/4,2*math.pi,8):
                goal=back_goal.copy();goal[2]+=angle
                turn_results.append(base_to(goal,100))
            case['movement_results'][phase]=all(turn_results);case['turn_segments_reached']=turn_results;mark()
            phase='right1m';case['movement_results'][phase]=base_to(right_goal);mark()
            phase='return_rear_dock';case['movement_results'][phase]=base_to(rear_dock);mark()
            phase='approach_plate';case['movement_results'][phase]=base_to(dock_goal);mark()
            phase='lower_to_plate'
            q_place=q_grasp*.5+q_lift*.5
            for alpha in np.linspace(0,1,30):
                q=q_lift*(1-alpha)+q_place*alpha
                backend._action[:,backend._term_slice(backend.schema.arm_term(backend._arm_name(0)),6)]=torch.tensor(q[4:10],device=args.device,dtype=torch.float32)
                steps(1)
            steps(15);mark()
            phase='release'
            backend._gripper_closed_command[0]=False
            backend._gripper_opening_fraction_command[0]=1.
            backend._action[:,gs]=.5;steps(1)
            backend._action[:,gs]=0.;steps(31);mark()
            phase='withdraw'
            for alpha in np.linspace(0,1,24):
                q=q_place*(1-alpha)+q_lift*alpha
                backend._action[:,backend._term_slice(backend.schema.arm_term(backend._arm_name(0)),6)]=torch.tensor(q[4:10],device=args.device,dtype=torch.float32)
                steps(1)
            phase='settle_final';steps(45);mark()
            case['task_success']=backend.task_completed()
            case['final_terminated']=backend._last_terminated
            case['final_truncated']=backend._last_truncated
            backend.finish_streaming_video_turn()
            case['videos']=backend.finalize_streaming_video_capture(case_dir/'videos')
            (case_dir/'trace.json').write_text(json.dumps(case,indent=2,default=lambda x:x.tolist() if hasattr(x,'tolist') else str(x)))
            (out/'report.json').write_text(json.dumps(report,indent=2,default=lambda x:x.tolist() if hasattr(x,'tolist') else str(x)))
        backend._update_step_result=old_update
    except Exception:
        report['error']=traceback.format_exc()
        print(report['error'],flush=True)
    finally:
        (out/'report.json').write_text(json.dumps(report,indent=2,default=str))
        app.close()


if __name__=='__main__': main()

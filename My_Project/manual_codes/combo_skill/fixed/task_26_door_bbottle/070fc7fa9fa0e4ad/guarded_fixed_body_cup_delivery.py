"""Full guarded entry and short normal release for Task26, no state writes."""
import math
import numpy as np,trimesh
from scipy.spatial.transform import Rotation
from fast_planning_ik import FastPlanningKinematics
from held_path_weighted_continuity_ik import WeightedContinuityKinematics
from coupled_held_body_world import CoupledHeldWorld
from carrier_surface_clearance import CarrierSurfacesClearance
from held_outside_joint_path import build
from live_geometry import live_triangles
import tools_common as tc

class Scene:
    def __init__(self,policy,obj,target):
        self.aliases={obj:'payload',target:'cabinet',policy.receiver_door_hold['object']:'door'};self.local={}
        for alias,key in self.aliases.items():
            live=policy.geometry(alias);_,tri=live_triangles((policy.task.MOVABLE|policy.task.TARGETS)[alias],live);tri=np.asarray(tri).reshape(-1,3,3)
            if not len(tri):raise RuntimeError('Missing original surface '+alias)
            body=Rotation.from_quat(tc.to_xyzw(live['quaternion_wxyz']));v=body.inv().apply(tri.reshape(-1,3)-live['root']);self.local[key]=trimesh.Trimesh(vertices=v,faces=np.arange(len(v)).reshape(-1,3),process=False)
        from source_static_collision_surfaces import collect
        import omni.usd
        scene_root='/World/envs/env_0/scene'
        excluded=[scene_root+v.removeprefix('/root')for v in (policy.task.MOVABLE|policy.task.TARGETS).values()]
        self.static_surface,records=collect(omni.usd.get_context().get_stage(),scene_root,excluded,policy.geometry(target)['position'],radius=1.5)
        policy.event('guarded_cup_original_static_world_observation',original_static_meshes=records,total_triangles=len(self.static_surface.faces),scope='Original enabled staticCollisionAPI nonRigid ancestors within1.5m receiver; immutable world triangles. Included in entire payload/robot path and actual5mm guards plus carrier15mm. Namedtask bodies remain fresh; foreignrigid bodies not assumedstatic. No scene/physics/native writes.')
    def capture(self,policy,obj,target):
        full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float);base,q,_=policy.backend.get_base_pose_world();base=np.asarray(base);rotation=Rotation.from_quat(tc.to_xyzw(q));surfaces={'original_static_scene':self.static_surface}
        for alias,key in self.aliases.items():
            g=policy.geometry(alias);body=Rotation.from_quat(tc.to_xyzw(g['quaternion_wxyz']));surface=self.local[key];surfaces[key]=trimesh.Trimesh(vertices=g['root']+body.apply(surface.vertices),faces=surface.faces,process=False)
        return full,base,rotation,surfaces,policy.geometry(obj),policy.geometry(target)

def inside_margin(corners,receiver):
    rr=Rotation.from_quat(tc.to_xyzw(receiver['quaternion_wxyz'])).inv();local=rr.apply(np.asarray(corners)-receiver['position']);box=rr.apply(np.asarray(receiver['corners'])-receiver['position']);return float(min((local.min(0)-box.min(0)).min(),(box.max(0)-local.max(0)).min()))

def inside_xy_margin(corners,receiver):
    rr=Rotation.from_quat(tc.to_xyzw(receiver['quaternion_wxyz'])).inv();local=rr.apply(np.asarray(corners)-receiver['position']);box=rr.apply(np.asarray(receiver['corners'])-receiver['position']);return float(min((local.min(0)[:2]-box.min(0)[:2]).min(),(box.max(0)[:2]-local.max(0)[:2]).min()))

def world(kin,carrier,holder,surfaces,full,base,rotation,corners,margin):
    return CoupledHeldWorld(kin,carrier,holder,surfaces,full,base,rotation,np.vstack((corners,surfaces['payload'].vertices)),carrier_margin_m=margin)

def opening(world_model,command,base,rotation,arm):
    results=[]
    for fraction in np.linspace(0.,1.,9):
        q=np.asarray(command).copy();sl=slice(16+2*arm,18+2*arm);q[sl]=command[sl]+fraction*(.044-command[sl]);value=world_model.evaluate(q,base,rotation);results.append(value)
        if not value['clear']:return dict(clear=False,checks=results)
    return dict(clear=True,checks=results)

def subdivide_rows(kin,full,arm,base,rotation,rows,maximum_step=.025):
    """Traverse the SAME prechecked joint chords with smaller public targets."""
    previous=np.asarray(full)[4+6*arm:10+6*arm].copy();result=[]
    for index,row in enumerate(rows):
        goal=np.asarray(row['joints']);jump=float(abs(goal-previous).max());count=max(1,math.ceil(jump/maximum_step))
        for number in range(1,count+1):
            fraction=number/count;joints=previous+fraction*(goal-previous)
            if number==count:new=dict(row)
            else:
                fk=kin.forward(arm,joints,float(full[3]));new=dict(row,point=np.asarray(base)+rotation.apply(fk[:3,3]),quaternion=(rotation*Rotation.from_matrix(fk[:3,:3])).as_quat())
            new.update(joints=joints,maximum_joint_step_rad=jump/count,original_path_row=index,joint_chord_fraction=fraction);result.append(new)
        previous=goal.copy()
    return result

def _choose_one(kin,full,arm,holder,base,rotation,tcp,hand,live,receiver,desired,canonical,inward,surfaces,poll=None,support_check=None,xy_reserve=.020):
    environment={k:v for k,v in surfaces.items()if k!='payload'};carrier=CarrierSurfacesClearance(kin,full,arm,base,rotation,environment);model=world(kin,arm,holder,surfaces,full,base,rotation,live['corners'],.015);initial=kin.forward(arm,full[4+6*arm:10+6*arm],float(full[3]));old=np.eye(4);old[:3,3]=base+rotation.apply(initial[:3,3]);old[:3,:3]=rotation.as_matrix()@initial[:3,:3];failures=[]
    def complete(rows):
        value=carrier(rows)
        if not value['clear']:return value
        previous=np.asarray(full).copy();minimum={};samples=0
        for index,row in enumerate(rows):
            command=previous.copy();command[4+6*arm:10+6*arm]=row['joints'];jump=float(abs(command[4:16]-previous[4:16]).max())
            for fraction in np.linspace(0.,1.,max(1,math.ceil(jump/.025))+1):
                check=model.evaluate(previous+(command-previous)*fraction,base,rotation);samples+=1
                for key,gap in check['minimum'].items():minimum[key]=min(minimum.get(key,float('inf')),gap)
                if not check['clear']:return dict(clear=False,step=index,geometry=check)
            previous=command
        return dict(clear=True,full_geometry_samples=samples,minimum_proxy_gaps_m=minimum,original_carrier15mm=value)
    for extra in(.015,.030,0.):
        if poll is not None:poll()
        goal=np.asarray(desired).copy();goal[2]+=extra
        try:
            result=build(kin,full,arm,base,rotation,tcp,hand.as_quat(),live,receiver,goal,canonical,inward,complete,environment,poll=poll);result['original_rows_before_subdivision']=len(result['rows']);result['rows']=subdivide_rows(kin,full,arm,base,rotation,result['rows']);full_check=complete(result['rows']);exact=carrier.verify_full(result['rows'])
            if not full_check['clear']or not exact['clear']:raise RuntimeError('Complete original carrier/self/payload guard failed')
            end=np.asarray(full).copy();end[4+6*arm:10+6*arm]=result['rows'][-1]['joints'];fk=kin.forward(arm,end[4+6*arm:10+6*arm],float(end[3]));now=np.eye(4);now[:3,3]=base+rotation.apply(fk[:3,3]);now[:3,:3]=rotation.as_matrix()@fk[:3,:3];delta=now@np.linalg.inv(old);corners=np.asarray(live['corners'])@delta[:3,:3].T+delta[:3,3]
            if inside_margin(corners,receiver)<.005 or inside_xy_margin(corners,receiver)<xy_reserve:raise RuntimeError('Original native5mm plus selected preferred XY target reserve failed')
            opened=opening(world(kin,arm,holder,surfaces,full,base,rotation,live['corners'],.005),end,base,rotation,arm)
            if not opened['clear']:raise RuntimeError('Original measured/opening5mm envelope failed: '+str(opened))
            actual_support=None if support_check is None else support_check(corners,delta)
            if actual_support is not None and not actual_support['clear']:raise RuntimeError('Original9physicalsupportqueryrejects: '+str(actual_support))
            result.update(extra_height_m=extra,complete_original_world_check=full_check,original_unbounded_carrier15mm=exact,whole_opening5mm=opened,prior_rejections=failures,original_physical_floor9=actual_support);return result
        except RuntimeError as exc:failures.append(dict(extra_height_m=extra,error=str(exc)))
    raise RuntimeError('No whole independent-entry cup delivery '+str(failures))


def _choose_canonical(kin,full,arm,holder,base,rotation,tcp,hand,live,receiver,desired,canonical,inward,surfaces,poll=None,support_check=None,xy_reserve=.020):
    # Keep every old entry search, but do not bind placement to one unsafe XY.
    rr=Rotation.from_quat(tc.to_xyzw(receiver['quaternion_wxyz']));failures=[]
    sl=slice(4+6*arm,10+6*arm);ori=rotation*Rotation.from_quat(canonical);local=hand.inv().apply(live['position']-tcp)
    model=world(kin,arm,holder,surfaces,full,base,rotation,live['corners'],.015);environment={k:v for k,v in surfaces.items()if k!='payload'}
    original_hand=np.eye(4);original_hand[:3,3]=tcp;original_hand[:3,:3]=hand.as_matrix()
    for dx,dy in((0.,0.),(.04,0.),(-.04,0.),(.02,0.),(-.02,0.),(.04,-.02),(.04,.02),(-.04,-.02),(-.04,.02),(0.,.02),(0.,-.02)):
        if poll is not None:poll()
        desired_candidate=np.asarray(desired)+rr.apply([dx,dy,0.]);endpoint_ok=False
        for extra in(.015,.030,0.):
            goal=desired_candidate+np.array([0.,0.,extra]);mat=np.eye(4);mat[:3,3]=rotation.inv().apply(goal-ori.apply(local)-base);mat[:3,:3]=(rotation.inv()*ori).as_matrix()
            try:
                q=kin.solve(arm,mat,full[sl],float(full[3]),position_tolerance=.002,orientation_tolerance_degrees=3.)
                end=np.asarray(full).copy();end[sl]=q
                if not model.evaluate(end,base,rotation)['clear']:continue
                fk=kin.forward(arm,q,float(full[3]));pose=np.eye(4);pose[:3,3]=base+rotation.apply(fk[:3,3]);pose[:3,:3]=rotation.as_matrix()@fk[:3,:3];delta=pose@np.linalg.inv(original_hand);corners=np.asarray(live['corners'])@delta[:3,:3].T+delta[:3,3]
                if inside_margin(corners,receiver)<.005 or inside_xy_margin(corners,receiver)<xy_reserve:continue
                # Initialize this independent ENDPOINT check at the endpoint.
                # Complete path is still checked by _choose_one from actual q.
                if not CarrierSurfacesClearance(kin,end,arm,base,rotation,environment).verify_full([dict(joints=q)])['clear']:continue
                if not opening(world(kin,arm,holder,surfaces,full,base,rotation,live['corners'],.005),end,base,rotation,arm)['clear']:continue
                if support_check is not None and not support_check(corners,delta)['clear']:continue
                endpoint_ok=True;break
            except RuntimeError:continue
        if not endpoint_ok:
            failures.append(dict(receiver_local_shift_m=[dx,dy],reason='No original fullguard/native/open9/supported endpoint'));continue
        try:
            result=_choose_one(kin,full,arm,holder,base,rotation,tcp,hand,live,receiver,desired_candidate,canonical,inward,surfaces,poll=poll,support_check=support_check,xy_reserve=xy_reserve)
            result.update(receiver_local_target_shift_m=[dx,dy],nearby_target_prior_rejections=failures);return result
        except RuntimeError as error:failures.append(dict(receiver_local_shift_m=[dx,dy],reason=str(error)))
    raise RuntimeError('No original guarded nearby supported target '+str(failures))

def choose(kin,full,arm,holder,base,rotation,tcp,hand,live,receiver,desired,canonical,inward,surfaces,poll=None,support_check=None):
    # Extra XY reserve orders complete guarded plans; it cannot make an
    # original native5mm-valid, fully supported pose categorically unreachable.
    failures=[]
    for reserve in(.020,.010,.005):
        for spin in(0.,-10.,10.):
            if poll is not None:poll()
            relative=(Rotation.from_quat(canonical)*Rotation.from_euler('z',spin,degrees=True)).as_quat()
            try:
                result=_choose_canonical(kin,full,arm,holder,base,rotation,tcp,hand,live,receiver,desired,relative,inward,surfaces,poll=poll,support_check=support_check,xy_reserve=reserve)
                result.update(selected_original_grasp_localZ_spin_deg=spin,selected_preferred_XY_reserve_m=reserve,orientation_prior_rejections=failures);return result
            except RuntimeError as error:failures.append(dict(preferred_XY_reserve_m=reserve,localZ_spin_deg=spin,error=str(error)))
    raise RuntimeError('No original fullguard nearby target/orientation '+str(failures))

def physical_floor9(policy,target,corners,vertices):
    # Read already-enabled original queries, without changing the scene.
    from omni.physx import get_physx_scene_query_interface
    query=get_physx_scene_query_interface();path='/World/envs/env_0/scene'+(policy.task.MOVABLE|policy.task.TARGETS)[target].removeprefix('/root');corners=np.asarray(corners);vertices=np.asarray(vertices);bottom=float(vertices[:,2].min());lo=corners[:,:2].min(0);hi=corners[:,:2].max(0);centre=(lo+hi)/2.;radius=(hi-lo)*.30;rows=[]
    for dx in(-1.,0.,1.):
        for dy in(-1.,0.,1.):
            xy=centre+radius*np.array([dx,dy]);origin=np.r_[xy,bottom+.02];hits=[]
            def callback(hit):
                col=str(hit.collision);rb=str(hit.rigid_body)
                if any(x==path or x.startswith(path+'/')for x in(col,rb)):
                    hits.append(dict(support_z=float(origin[2]-hit.distance),normal_z=float(hit.normal[2]),collision=col,rigid_body=rb,xy=xy.tolist()))
                return True
            query.raycast_all(tuple(origin),(0.,0.,-1.),.12,callback,True);hits.sort(key=lambda x:x['support_z'],reverse=True)
            if hits:rows.append(hits[0])
    floors=[x['support_z']for x in rows];drops=[bottom-z for z in floors];clear=bool(len(rows)==9 and max(floors)-min(floors)<=.008 and min(drops)>=0. and max(drops)<=.080 and all(x['normal_z']>=.8 for x in rows))
    return dict(clear=clear,bottom_mesh_z=bottom,original_PhysX_hits=rows,actual_maximum_drop_m=max(drops)if drops else None,physics_steps_added=0,scope='Originalfixedcabinet9downrays,currentorprospectiveheldmeshbottom; noactivecupcook/hullsupportorpostreleaseproof. Nativeinside5/fullopening/actualtracking/nativevelocity/closurestillrequired.')

class FixtureContact:
    def __init__(self,policy,arm,target):
        from isaacsim.core.simulation_manager import SimulationManager
        hold=policy.receiver_door_hold;names=[hold['object'],target];self.dt=float(policy.backend.env.cfg.sim.dt);paths=[('/World/envs/env_0/scene'+(policy.task.MOVABLE|policy.task.TARGETS)[x].removeprefix('/root'))for x in names];self.view=SimulationManager.get_physics_sim_view().create_rigid_contact_view('/World/envs/env_0/robot/Geometry/*',filter_patterns=paths);self.paths=list(self.view.sensor_paths);prefix='left_'if arm==0 else'right_';self.indices=[i for i,path in enumerate(self.paths)if path.rsplit('/',1)[-1].startswith(prefix)];self.names=names
        if not self.indices:raise RuntimeError('Original carrier contact reporters unavailable')
        policy.event('guarded_cup_original_fixture_contact_view',sensor_paths=self.paths,filter_paths=list(self.view.filter_paths),requested_fixture_objects=names,physics_dt_s=self.dt,scope='Readonly originalreporters; no appliedAPI/property/extra physics. Last-substep measurement afterordinarycontrol, not continuousallsubstep coverage.')
    def read(self):
        value=self.view.get_contact_force_matrix(self.dt);value=value.detach().cpu().numpy()if hasattr(value,'detach')else np.asarray(value);values=np.linalg.norm(np.asarray(value)[self.indices],axis=-1);i,j=np.unravel_index(int(values.argmax()),values.shape);return dict(maximum_original_carrier_fixture_force_N=float(values[i,j]),link=self.paths[self.indices[i]].rsplit('/',1)[-1],fixture=self.names[j],force_threshold_N=5.)

def remember(policy,obj):
    _,q=policy.tools['get_current_eef_pose'](arm=policy.held[obj]['arm']);_,base_q,_=policy.backend.get_base_pose_world();policy.held[obj]['carrier_orientation_in_base_xyzw']=(Rotation.from_quat(tc.to_xyzw(base_q)).inv()*Rotation.from_quat(q)).as_quat()

def insert(policy,obj,target,desired):
    try:
        hold=policy.receiver_door_hold;arm=policy.held[obj]['arm'];holder=hold['arm'];opening_stage=next(n for n,s in policy.task.STAGES.items()if s['kind']=='open'and s['fixed']==target)
        def retained():return bool(policy.payload_contact(obj)and policy.contact_on(holder,hold['object'],require_closed=True)and policy.receiver_live_open(opening_stage))
        if not retained():return None
        scene=Scene(policy,obj,target);full,base,rotation,surfaces,live,receiver=scene.capture(policy,obj,target);tcp,q=policy.tools['get_current_eef_pose'](arm=arm);tcp=np.asarray(tcp);hand=Rotation.from_quat(q);anchor,hq=policy.tools['get_current_eef_pose'](arm=holder);anchor=np.asarray(anchor);holder_rotation=Rotation.from_quat(hq);kin=FastPlanningKinematics();canonical=np.asarray(policy.held[obj]['carrier_orientation_in_base_xyzw']);inward=np.asarray(policy.receiver_inward(target));planned=choose(kin,full,arm,holder,base,rotation,tcp,hand,live,receiver,np.asarray(desired),canonical,inward,surfaces,poll=policy.tools['get_current_joint_positions'],support_check=lambda corners,delta:physical_floor9(policy,target,corners,np.asarray(surfaces['payload'].vertices)@delta[:3,:3].T+delta[:3,3]));monitor=FixtureContact(policy,arm,target);sl=slice(4+6*arm,10+6*arm);lift=float(full[3]);initial_hand=np.eye(4);initial_hand[:3,:3]=hand.as_matrix();initial_hand[:3,3]=tcp;actor_root=np.asarray(live['root']);actor_rotation=Rotation.from_quat(tc.to_xyzw(live['quaternion_wxyz']));policy.event('guarded_cup_complete_entry_preflight',object=obj,rows=len(planned['rows']),extra_height_m=planned['extra_height_m'],receiver_local_target_shift_m=planned['receiver_local_target_shift_m'],selected_original_grasp_localZ_spin_deg=planned['selected_original_grasp_localZ_spin_deg'],selected_preferred_XY_reserve_m=planned['selected_preferred_XY_reserve_m'],original_path_rows_before_subdivision=planned['original_rows_before_subdivision'],maximum_nominal_joint_step_rad=max(row['maximum_joint_step_rad']for row in planned['rows']),original_physical_floor9=planned['original_physical_floor9'],nearby_target_prior_rejections=planned['nearby_target_prior_rejections'],outside_connector=planned['outside_rrt'],complete_original_world=planned['complete_original_world_check'],original_full_unbounded_carrier15mm=planned['original_unbounded_carrier15mm'],opening=planned['whole_opening5mm'],nominal_carrier_reserve_m=.015,actual_full_world_floor_m=.005,original_actual_TCP_gate_m=.005,normal_short_release_drop_unproven=True)
        for index,row in enumerate(planned['rows']):
            if not retained():return None
            now,bp,br,fresh,g,_=scene.capture(policy,obj,target);command=now.copy();command[3]=lift;command[sl]=row['joints'];command[4+6*holder:10+6*holder]=full[4+6*holder:10+6*holder];jump=float(abs(command[4:16]-now[4:16]).max())
            if jump>.20:return None
            current=world(kin,arm,holder,fresh,now,bp,br,g['corners'],.005)
            for fraction in np.linspace(0.,1.,max(1,math.ceil(jump/.025),math.ceil(abs(float(now[3]-lift))/.002))+1):
                check=current.evaluate(now+(command-now)*fraction,bp,br)
                if not check['clear']:policy.event('guarded_cup_actual_chord_rejected',step=index,geometry=check);return None
            public=policy.tools['move_to_joint_positions'](command,max_steps=12,settle_steps=4)
            def measured():
                after,ab,ar,actual_surfaces,actual_cup,_=scene.capture(policy,obj,target);point,aq=policy.tools['get_current_eef_pose'](arm=arm);hp,hqq=policy.tools['get_current_eef_pose'](arm=holder);pose=np.eye(4);pose[:3,:3]=Rotation.from_quat(row['quaternion']).as_matrix();pose[:3,3]=row['point'];delta=pose@np.linalg.inv(initial_hand);expected_root=delta[:3,:3]@actor_root+delta[:3,3];expected_rotation=Rotation.from_matrix(delta[:3,:3])*actor_rotation;geometry=world(kin,arm,holder,actual_surfaces,after,ab,ar,actual_cup['corners'],.005).evaluate(after,ab,ar);force=monitor.read();return dict(position_error_m=float(np.linalg.norm(np.asarray(point)-row['point'])),orientation_error_deg=math.degrees((Rotation.from_quat(row['quaternion']).inv()*Rotation.from_quat(aq)).magnitude()),full_arm_joint_error_rad=float(abs(after[4:16]-command[4:16]).max()),lift_error_m=abs(float(after[3]-lift)),body_drift_m=float(np.linalg.norm(ab-base)),body_angle_deg=math.degrees((rotation.inv()*ar).magnitude()),holder_error_m=float(np.linalg.norm(np.asarray(hp)-anchor)),holder_angle_deg=math.degrees((holder_rotation.inv()*Rotation.from_quat(hqq)).magnitude()),actor_root_error_m=float(np.linalg.norm(np.asarray(actual_cup['root'])-expected_root)),actor_rotation_error_deg=math.degrees((expected_rotation.inv()*Rotation.from_quat(tc.to_xyzw(actual_cup['quaternion_wxyz']))).magnitude()),retained=retained(),full_geometry=geometry,original_fixture_contact=force)
            def okay(a):return bool(a['retained']and a['full_geometry']['clear']and a['position_error_m']<=.005 and a['orientation_error_deg']<=5. and a['full_arm_joint_error_rad']<=.035 and a['lift_error_m']<=.005 and a['body_drift_m']<=.012 and a['body_angle_deg']<=1. and a['holder_error_m']<=.010 and a['holder_angle_deg']<=5. and a['actor_root_error_m']<=.005 and a['actor_rotation_error_deg']<=5. and a['original_fixture_contact']['maximum_original_carrier_fixture_force_N']<=5.)
            actual=measured();extra=0
            if actual['retained']and actual['full_geometry']['clear']and actual['original_fixture_contact']['maximum_original_carrier_fixture_force_N']<=5. and not okay(actual):policy.backend._settle_robot(12);extra=12;actual=measured()
            def safe_to_correct(a):return bool(a['retained']and a['full_geometry']['clear']and a['full_arm_joint_error_rad']<=.035 and a['lift_error_m']<=.005 and a['body_drift_m']<=.012 and a['body_angle_deg']<=1. and a['holder_error_m']<=.010 and a['holder_angle_deg']<=5. and a['original_fixture_contact']['maximum_original_carrier_fixture_force_N']<=5.)
            if not okay(actual)and safe_to_correct(actual):
                from bounded_measured_cup_pose_feedback import correct
                actual=correct(policy,obj,target,arm,holder,kin,scene,row,command,lift,retained,measured,okay,safe_to_correct,world)
            policy.event('guarded_cup_actual_entry_step',object=obj,step=index,phase=row['phase'],public_joint_reached=bool(public),additional_normal_hold_steps=extra,actual=actual)
            if not okay(actual):return None
        nominal_hand=np.eye(4);nominal_hand[:3,:3]=Rotation.from_quat(row['quaternion']).as_matrix();nominal_hand[:3,3]=row['point'];nominal_delta=nominal_hand@np.linalg.inv(initial_hand)
        policy.held[obj]['guarded_entry_anchor']=dict(base=base,base_quaternion_xyzw=rotation.as_quat(),holder_point=anchor,holder_quaternion_xyzw=holder_rotation.as_quat(),lift=lift,nominal_tcp_point=np.asarray(row['point']).copy(),nominal_tcp_quaternion_xyzw=np.asarray(row['quaternion']).copy(),nominal_actor_root=nominal_delta[:3,:3]@actor_root+nominal_delta[:3,3],nominal_actor_rotation_xyzw=(Rotation.from_matrix(nominal_delta[:3,:3])*actor_rotation).as_quat(),holder_joint_target=full[4+6*holder:10+6*holder].copy(),carrier_final_command=command[sl].copy());policy._guarded_cup_contact_monitor=monitor;remember(policy,obj);policy.event('guarded_cup_actual_entry_completed',object=obj,selected_native_centre=planned['desired_native_centre'],extra_height_m=planned['extra_height_m'],actual_native_inside_margin_m=inside_margin(policy.geometry(obj)['corners'],policy.geometry(target)),original_release_and_native_still_required=True);return np.asarray(planned['desired_native_centre'])
    except(RuntimeError,ValueError)as error:policy.event('guarded_cup_entry_rejected',object=obj,error=str(error));return None

def pre_release(policy,obj,target):
    try:
        held=policy.held[obj];anchor=held.get('guarded_entry_anchor');hold=policy.receiver_door_hold
        if anchor is None:return False
        opening_stage=next(n for n,s in policy.task.STAGES.items()if s['kind']=='open'and s['fixed']==target)
        if not policy.payload_contact(obj)or not policy.contact_on(hold['arm'],hold['object'],require_closed=True)or not policy.receiver_live_open(opening_stage):return False
        scene=Scene(policy,obj,target);full,base,rotation,surfaces,live,receiver=scene.capture(policy,obj,target);hp,hq=policy.tools['get_current_eef_pose'](arm=hold['arm']);kin=FastPlanningKinematics();envelope=opening(world(kin,held['arm'],hold['arm'],surfaces,full,base,rotation,live['corners'],.005),full,base,rotation,held['arm']);force=policy._guarded_cup_contact_monitor.read();margin=inside_margin(live['corners'],receiver);floor9=physical_floor9(policy,target,live['corners'],surfaces['payload'].vertices);good=bool(floor9['clear']and envelope['clear']and margin>=.005 and np.linalg.norm(base-anchor['base'])<=.012 and math.degrees((Rotation.from_quat(anchor['base_quaternion_xyzw']).inv()*rotation).magnitude())<=1. and abs(float(full[3])-anchor['lift'])<=.005 and np.linalg.norm(np.asarray(hp)-anchor['holder_point'])<=.010 and math.degrees((Rotation.from_quat(anchor['holder_quaternion_xyzw']).inv()*Rotation.from_quat(hq)).magnitude())<=5. and force['maximum_original_carrier_fixture_force_N']<=5.);policy.event('guarded_cup_original_opening_preflight',ready=good,original_physical_floor9=floor9,original_native_inside_margin_m=margin,opening9=envelope,original_fixture_contact=force,scope='Afteroriginal24normalsettles, freshactual5mmfullself/world/payload/opening andretaineddoor/inside5mm. Originalpublicopen/clearfingers/settle/nativevelocity<=.10/close unchanged.');return good
    except(RuntimeError,ValueError)as error:policy.event('guarded_cup_opening_rejected',error=str(error));return False

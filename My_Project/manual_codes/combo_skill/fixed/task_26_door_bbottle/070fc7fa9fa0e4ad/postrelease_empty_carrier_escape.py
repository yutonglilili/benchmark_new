"""Monotone normal empty-hand exit before the unsafe coarse-home macro."""
import math
import numpy as np
from scipy.spatial.transform import Rotation
from retained_door_close_world import CloseWorld
from bounded_triangle_distance_query import capped_closest_point
from robolab.core.motion.lift2_model import FULL_JOINT_NAMES

class EscapeWorld(CloseWorld):
    def __init__(self,kin,holder,carrier,surfaces,initial_full,base,rotation,initial_tcp,initial_gaps=None):
        super().__init__(kin,holder,np.zeros(3),np.array([0.,0.,1.]),surfaces);self.carrier=carrier;self.initial_tcp=np.asarray(initial_tcp);self.initial_gaps={}if initial_gaps is None else dict(initial_gaps)
        if initial_gaps is None:
            gaps=self.door_gaps(initial_full,base,rotation)
            for link,gap in gaps.items():
                if link in self.allowed_door_contacts:continue
                if gap<0.:raise RuntimeError('Actual noncontact robot proxy already overlaps door: '+str((link,gap)))
                if gap<.005:
                    if not link.startswith('left_'if carrier==0 else'right_'):raise RuntimeError('Noncarrier below5mm door reserve: '+str((link,gap)))
                    self.initial_gaps[link]=gap
        self.allowed_door_contacts.update(self.initial_gaps)
    def door_gaps(self,full,base,rotation):
        cfg=dict(zip(FULL_JOINT_NAMES,full,strict=True));points=[];radii=[];names=[]
        for link,items in self.spheres.items():
            t=self.kin.link_transform(link,cfg)
            for item in items:points.append(np.asarray(base)+rotation.apply(t[:3,:3]@np.asarray(item['center'])+t[:3,3]));radii.append(item['radius']+self.buffer);names.append(link)
        _,d,_=capped_closest_point(self.surfaces['door'],np.asarray(points),cap=self.cap);result={}
        for link,gap in zip(names,d-np.asarray(radii)):result[link]=min(result.get(link,float('inf')),float(gap))
        return result
    def evaluate(self,full,base,rotation,door_delta=0.):
        value=super().evaluate(full,base,rotation,door_delta)
        if not value['clear']:return value
        fk=self.kin.forward(self.carrier,np.asarray(full)[4+6*self.carrier:10+6*self.carrier],float(full[3]));tcp=np.asarray(base)+rotation.apply(fk[:3,3]);progress=float(np.linalg.norm(tcp-self.initial_tcp));gaps=self.door_gaps(full,base,rotation)
        for link,initial in self.initial_gaps.items():
            required=initial+min(1.,progress/.030)*(.005-initial);gap=gaps[link];value['minimum']['escaping_'+link+'_door_m']=gap
            if gap<required-1e-6:return dict(clear=False,reason='Original nonoverlap+monotone escape to5mm within30mmTCPtravel',link=link,gap_m=gap,required_m=required,minimum=value['minimum'])
        return value

def build(kin,full,arm,base,rotation,tcp,hand,cabinet_centre,surfaces,holder):
    full=np.asarray(full);base=np.asarray(base);tcp=np.asarray(tcp);world=EscapeWorld(kin,holder,arm,surfaces,full,base,rotation,tcp);initial=world.evaluate(full,base,rotation)
    if not initial['clear']:raise RuntimeError('Initial empty carrier full guard '+str(initial))
    away=tcp[:2]-np.asarray(cabinet_centre)[:2];away/=max(float(np.linalg.norm(away)),1e-8);attempts=[];sl=slice(4+6*arm,10+6*arm)
    for distance in(.06,.10,.14,.18):
        for degrees in(0.,-30.,30.,-60.,60.,-90.,90.):
            d=Rotation.from_euler('z',degrees,degrees=True).apply(np.r_[away*distance,0.]);previous=full.copy();rows=[];minimum={};error=None;count=max(1,math.ceil(distance/.005))
            for fraction in np.linspace(1/count,1.,count):
                point=tcp+fraction*d;goal=np.eye(4);goal[:3,3]=rotation.inv().apply(point-base);goal[:3,:3]=(rotation.inv()*hand).as_matrix()
                try:q=kin.solve(arm,goal,previous[sl],float(full[3]),position_tolerance=.002,orientation_tolerance_degrees=3.)
                except RuntimeError as exc:error=str(exc);break
                jump=float(abs(q-previous[sl]).max())
                if jump>.20:error='Original.20rad localbranch';break
                command=full.copy();command[sl]=q
                for t in np.linspace(0.,1.,max(1,math.ceil(jump/.025))+1):
                    value=world.evaluate(previous+(command-previous)*t,base,rotation)
                    for name,gap in value['minimum'].items():minimum[name]=min(minimum.get(name,float('inf')),gap)
                    if not value['clear']:error=str(value);break
                if error:break
                rows.append(dict(command=command,point=point,quaternion=hand.as_quat(),joint_step_rad=jump));previous=command
            if error:attempts.append(dict(distance_m=distance,direction_offset_deg=degrees,error=error));continue
            # Full ordinary5mm model applies again after the bounded escape.
            strict=CloseWorld(kin,holder,np.zeros(3),np.array([0.,0.,1.]),surfaces).evaluate(previous,base,rotation,0.)
            if not strict['clear']:attempts.append(dict(distance_m=distance,direction_offset_deg=degrees,error=strict));continue
            return dict(rows=rows,initial_escape_links=world.initial_gaps,distance_m=distance,direction_offset_deg=degrees,minimum=minimum,attempts=attempts)
    raise RuntimeError('No whole monotone empty-hand escape '+str(attempts))

def home(policy,arm):
    """Compatibility entry: clear the empty carrier, never claim it is home."""
    from held_path_weighted_continuity_ik import WeightedContinuityKinematics
    from fixed_carriage_empty_home import live_surfaces
    from planned_empty_cleanup import home as old_home
    from passive_door_drive_close import snapshot,build_retreat
    import tools_common as tc
    hold=getattr(policy,'receiver_door_hold',None)
    if not hold or not policy.contact_on(hold['arm'],hold['object'],require_closed=True):
        return old_home(policy,arm)
    if not policy.done('place_drink')or any(policy.contact_on(a,'drink')for a in(0,1)):return False
    holder=hold['arm'];full=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float);base,bq,_=policy.backend.get_base_pose_world();base=np.asarray(base);rotation=Rotation.from_quat(tc.to_xyzw(bq));tcp,q=policy.tools['get_current_eef_pose'](arm=arm);tcp=np.asarray(tcp);hand=Rotation.from_quat(q);anchor,hq=policy.tools['get_current_eef_pose'](arm=holder);anchor=np.asarray(anchor);anchor_rotation=Rotation.from_quat(hq);kin=WeightedContinuityKinematics();surfaces=live_surfaces(policy);sl=slice(4+6*arm,10+6*arm);holder_sl=slice(4+6*holder,10+6*holder);lift=float(full[3]);close_spec=next(s for s in policy.task.STAGES.values()if s['kind']=='close'and s['object']==hold['object'])
    try:
        planned=build(kin,full,arm,base,rotation,tcp,hand,policy.geometry('cabinet')['position'],surfaces,holder)
        hinge,axis,delta,live=snapshot(policy,close_spec);predicted=planned['rows'][-1]['command'].copy();opened=predicted.copy();opened[16+2*holder:18+2*holder]=.044
        for fraction in np.linspace(0.,1.,9):
            check=CloseWorld(kin,holder,hinge,axis,live).evaluate(predicted+(opened-predicted)*fraction,base,rotation,0.)
            if not check['clear']:raise RuntimeError('Following holderopening preflight '+str(check))
        continuation=build_retreat(kin,opened,holder,base,rotation,hinge,axis,delta,live,lambda pose:policy.backend.navigation_pose_is_free(pose,footprint_scope='body'))
    except RuntimeError as exc:policy.event('postrelease_empty_escape_preflight_rejected',arm=arm,error=str(exc),coarsehome_not_executed=True);return False
    policy.event('postrelease_empty_escape_complete_preflight',arm=arm,waypoints=len(planned['rows']),distance_m=planned['distance_m'],direction_offset_deg=planned['direction_offset_deg'],initial_positive_buffer_escape_links=planned['initial_escape_links'],minimum_original_proxy_gaps_m=planned['minimum'],next_original_drive_body_exit_distance_m=continuation['distance_m'],next_original_full_panel_sweep_minimum=continuation['minimum'],native_task_predicates_unchanged=True,scope='Postoriginalnativeplacement+actualnofingercontact only. Empty fixedlift normalarm exit avoids originalcoarsehomeq4freeze. Initialpositivecarrierdoorproxygap belowmanual5mm mayescape with linearly increasing floor reaching5mmby30mmTCPtravel; originalnonoverlap andself/cupcab5mm stay. Freshactualgeometry/chord/5mm5degcarrier/10mm5degholder/q45mm/nativecup/contactchecked; notcooked/allworld guarantee or actualfollowingclosureproof.')
    world=EscapeWorld(kin,holder,arm,surfaces,full,base,rotation,tcp,initial_gaps=planned['initial_escape_links'])
    for index,row in enumerate(planned['rows']):
        if not policy.done('place_drink')or not policy.contact_on(holder,hold['object'],require_closed=True)or any(policy.contact_on(a,'drink')for a in(0,1)):return False
        now=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float);bp,bquat,_=policy.backend.get_base_pose_world();bp=np.asarray(bp);br=Rotation.from_quat(tc.to_xyzw(bquat));goal=np.eye(4);goal[:3,3]=br.inv().apply(row['point']-bp);goal[:3,:3]=(br.inv()*hand).as_matrix()
        try:solution=kin.solve(arm,goal,now[sl],lift,position_tolerance=.002,orientation_tolerance_degrees=3.)
        except RuntimeError as exc:policy.event('postrelease_empty_escape_actual_ik_rejected',step=index,error=str(exc));return False
        command=now.copy();command[3]=lift;command[sl]=solution;command[holder_sl]=full[holder_sl];jump=float(abs(command[4:16]-now[4:16]).max())
        if jump>.20:return False
        fresh=live_surfaces(policy);current_world=EscapeWorld(kin,holder,arm,fresh,now,bp,br,tcp,initial_gaps=planned['initial_escape_links'])
        for fraction in np.linspace(0.,1.,max(1,math.ceil(jump/.025),math.ceil(abs(float(now[3]-lift))/.002))+1):
            check=current_world.evaluate(now+(command-now)*fraction,bp,br)
            if not check['clear']:policy.event('postrelease_empty_escape_actual_chord_rejected',step=index,check=check);return False
        public=policy.tools['move_to_joint_positions'](command,max_steps=12,settle_steps=4)
        def measured():
            a,aq=policy.tools['get_current_eef_pose'](arm=arm);h,hquat=policy.tools['get_current_eef_pose'](arm=holder);joint=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float)
            return dict(carrier_error_m=float(np.linalg.norm(np.asarray(a)-row['point'])),carrier_angle_deg=math.degrees((hand.inv()*Rotation.from_quat(aq)).magnitude()),holder_error_m=float(np.linalg.norm(np.asarray(h)-anchor)),holder_angle_deg=math.degrees((anchor_rotation.inv()*Rotation.from_quat(hquat)).magnitude()),lift_error_m=abs(float(joint[3]-lift)),original_native_placement=policy.done('place_drink'),actual_no_cup_finger_contact=not any(policy.contact_on(z,'drink')for z in(0,1)),actual_door_holder_contact=policy.contact_on(holder,hold['object'],require_closed=True)),joint
        measurement,after=measured();extra=0
        if(measurement['carrier_error_m']>.005 or measurement['carrier_angle_deg']>5.)and measurement['holder_error_m']<=.010 and measurement['holder_angle_deg']<=5. and measurement['lift_error_m']<=.005 and measurement['original_native_placement']and measurement['actual_no_cup_finger_contact']and measurement['actual_door_holder_contact']:
            policy.backend._settle_robot(12);measurement,after=measured();extra=12
        bp,bquat,_=policy.backend.get_base_pose_world();br=Rotation.from_quat(tc.to_xyzw(bquat));actual_world=EscapeWorld(kin,holder,arm,live_surfaces(policy),after,np.asarray(bp),br,tcp,initial_gaps=planned['initial_escape_links']);check=actual_world.evaluate(after,np.asarray(bp),br)
        policy.event('postrelease_empty_escape_actual_step',arm=arm,step=index,public_joint_reached=bool(public),additional_normal_hold_steps=extra,actual_original_world_check=check,**measurement)
        if measurement['carrier_error_m']>.005 or measurement['carrier_angle_deg']>5. or measurement['holder_error_m']>.010 or measurement['holder_angle_deg']>5. or measurement['lift_error_m']>.005 or not measurement['original_native_placement']or not measurement['actual_no_cup_finger_contact']or not measurement['actual_door_holder_contact']or not check['clear']:return False
    after=np.asarray(policy.tools['get_current_joint_positions'](),dtype=float);bp,bquat,_=policy.backend.get_base_pose_world();br=Rotation.from_quat(tc.to_xyzw(bquat));strict=CloseWorld(kin,holder,np.zeros(3),np.array([0.,0.,1.]),live_surfaces(policy)).evaluate(after,np.asarray(bp),br,0.);valid=bool(strict['clear']and policy.done('place_drink')and policy.contact_on(holder,hold['object'],require_closed=True)and not any(policy.contact_on(a,'drink')for a in(0,1)))
    policy.event('postrelease_empty_carrier_cleared_without_home',arm=arm,cleared=valid,original_complete5mm_world_check=strict,coarse_home_executed=False,normal_exit_distance_m=planned['distance_m']);return valid

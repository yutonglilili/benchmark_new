"""Normal locally bounded arm+lift IK for a precise held facet pose; original hardware limits unchanged."""
import math
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

def solve(kin,arm,target,initial_arm,initial_lift,guide=None):
    q0=np.r_[np.asarray(initial_arm),initial_lift];lo,hi=kin._limits[arm];liftlo,lifthi=kin.lift_limits;hardwarelo=np.r_[lo,liftlo];hardwarehi=np.r_[hi,lifthi]
    if np.any(q0<hardwarelo-1e-6)or np.any(q0>hardwarehi+1e-6):raise RuntimeError('Actual original joints outside hardware limits')
    lower=np.maximum(hardwarelo,q0-np.r_[np.full(6,.199),.0149]);upper=np.minimum(hardwarehi,q0+np.r_[np.full(6,.199),.0149]);desired=Rotation.from_matrix(target[:3,:3]);last=None
    for weight in(1.,2.,4.,8.,16.):
        def residual(q):
            fk=kin.forward(arm,q[:6],float(q[6]));return np.r_[(fk[:3,3]-target[:3,3])/.002,weight*(desired.inv()*Rotation.from_matrix(fk[:3,:3])).as_rotvec()/math.radians(.3),(.001*(q-q0)if guide is None else .01*(q-np.asarray(guide)))/(hardwarehi-hardwarelo)]
        fit=least_squares(residual,np.clip(q0,lower+1e-10,upper-1e-10),bounds=(lower,upper),max_nfev=200,ftol=1e-10,xtol=1e-10,gtol=1e-10);q=fit.x;fk=kin.forward(arm,q[:6],float(q[6]));pe=float(np.linalg.norm(fk[:3,3]-target[:3,3]));re=math.degrees((desired.inv()*Rotation.from_matrix(fk[:3,:3])).magnitude());last=dict(position_error_m=pe,rotation_error_deg=re,joint_step_rad=float(abs(q[:6]-q0[:6]).max()),lift_step_m=abs(float(q[6]-q0[6])))
        if pe<=.002 and re<=.3 and last['joint_step_rad']<=.20 and last['lift_step_m']<=.015:
            kin._verify_original(arm,target,q[:6],float(q[6]),dict(position_tolerance=.002,orientation_tolerance_degrees=.3));return q[:6],float(q[6]),last
    raise RuntimeError('Manual2mm0.3deg originalURDF local7DOF rejected '+str(last))

def plan(kin,full,arm,base,rotation,tcp,hand,root,body,radial_normal,shift,world=None,spin_degrees=0.,endpoint_guidance=False,roll_axis_body=None,roll_degrees=0.):
    full=np.asarray(full).copy();base=np.asarray(base);tcp=np.asarray(tcp);root=np.asarray(root);shift=np.asarray(shift);sl=slice(4+6*arm,10+6*arm);delta=Rotation.from_euler('z',spin_degrees,degrees=True)*Rotation.align_vectors([[0.,0.,-1.]],[body.apply(radial_normal)])[0]if roll_axis_body is None else Rotation.from_rotvec(body.apply(roll_axis_body)*math.radians(roll_degrees));endpoint=None
    if endpoint_guidance:
        end_point=root+shift+delta.apply(tcp-root);end_rotation=delta*hand;target=np.eye(4);target[:3,3]=rotation.inv().apply(end_point-base);target[:3,:3]=(rotation.inv()*end_rotation).as_matrix()
        q_end,lift_end=kin.solve_arm_and_lift(arm,target,full[sl],float(full[3]),position_tolerance=.002,orientation_tolerance_degrees=.3);endpoint=np.r_[q_end,lift_end]
    count=max(1,math.ceil(delta.magnitude()/math.radians(.5)),math.ceil(float(np.linalg.norm(shift))/.010));previous=full.copy();rows=[];minimum={}
    def check(q):
        if world is None:return
        value=world.evaluate(q,base,rotation)
        for key,gap in value['minimum'].items():minimum[key]=min(minimum.get(key,float('inf')),gap)
        if not value['clear']:raise RuntimeError('Original world/self/carried geometry '+str(value))
    check(full)
    for fraction in np.linspace(1/count,1.,count):
        turn=Rotation.from_rotvec(delta.as_rotvec()*fraction);point=root+fraction*shift+turn.apply(tcp-root);orientation=turn*hand;goal=np.eye(4);goal[:3,3]=rotation.inv().apply(point-base);goal[:3,:3]=(rotation.inv()*orientation).as_matrix();solution,height,model=solve(kin,arm,goal,previous[sl],float(previous[3]),guide=None if endpoint is None else np.r_[full[sl],full[3]]+fraction*(endpoint-np.r_[full[sl],full[3]]));command=previous.copy();command[3]=height;command[sl]=solution;jump=float(abs(solution-previous[sl]).max());liftstep=abs(float(height-previous[3]));samples=max(1,math.ceil(jump/.025),math.ceil(liftstep/.002))
        for t in np.linspace(0.,1.,samples+1):check(previous+(command-previous)*t)
        rows.append(dict(command=command,point=point,orientation=orientation,root=root+fraction*shift,body_orientation=turn*body,model=model));previous=command
    return dict(rows=rows,minimum_proxy_gaps_m=minimum,desired_body=delta*body,desired_root=root+shift,rotation_degrees=math.degrees(delta.magnitude()),final_lift=float(previous[3]),initial_lift=float(full[3]),shift=shift)

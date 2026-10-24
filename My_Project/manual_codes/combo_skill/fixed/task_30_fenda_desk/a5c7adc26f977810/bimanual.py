"""Opposing finger-tip support for a box wider than the individual grippers.

Only normal public arm/lift/gripper motions are used. Named force contacts on
both hands and measured object lift are required; there are no attachments.
"""
import math
import numpy as np
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation


def section(points,center,yaw):
    """Intersect the projected mesh hull with the centre's forward plane."""
    rotation=Rotation.from_euler('z',yaw)
    local=rotation.inv().apply(np.asarray(points)-np.asarray(center))
    polygon=local[ConvexHull(local[:,:2]).vertices,:2]
    ys=[]
    for a,b in zip(polygon,np.roll(polygon,-1,axis=0)):
        if a[0]*b[0]<=0 and abs(b[0]-a[0])>1e-9:
            fraction=-a[0]/(b[0]-a[0]);ys.append(float(a[1]+fraction*(b[1]-a[1])))
    if len(ys)<2:raise ValueError('No opposed mesh cross-section')
    return min(ys),max(ys),float((local[:,2].min()+local[:,2].max())*.5)


def paired_move(policy,targets,quaternions=None,step=.012):
    """Solve each fixed-lift arm, then execute both in the same joint command."""
    tools=policy.tools
    poses=[tools['get_current_eef_pose'](arm=a) for a in (0,1)]
    starts=[np.asarray(p[0]) for p in poses]
    qs=quaternions or [np.asarray(p[1]) for p in poses]
    count=max(1,int(math.ceil(max(np.linalg.norm(np.asarray(targets[a])-starts[a]) for a in (0,1))/step)))
    for fraction in np.linspace(1/count,1.,count):
        desired=[starts[a]+fraction*(np.asarray(targets[a])-starts[a]) for a in (0,1)]
        joint=np.asarray(tools['get_current_joint_positions']()).copy()
        try:
            for arm in (0,1):
                q=qs[arm];wxyz=np.array([q[3],*q[:3]])
                solved=np.asarray(tools['solve_ik'](desired[arm],wxyz,arm=arm,include_lift=False))
                span=slice(4+6*arm,10+6*arm);joint[span]=solved[span]
        except Exception as error:
            policy.event('bimanual_motion_failure',phase='ik',error=str(error));return False
        raw=tools['move_to_joint_positions'](joint,max_steps=60,settle_steps=4)
        errors=[]
        for arm in (0,1):
            point,q=tools['get_current_eef_pose'](arm=arm)
            errors.append((float(np.linalg.norm(np.asarray(point)-desired[arm])),
                           float(np.degrees((Rotation.from_quat(q)*Rotation.from_quat(qs[arm]).inv()).magnitude()))))
        if any(distance>.015 or angle>7. for distance,angle in errors):
            policy.event('bimanual_motion_failure',phase='measured_pose',raw_result=bool(raw),errors=errors);return False
    return True


def grasp_box(policy,obj,tc):
    policy.prepare()
    if not policy.tools['move_lift'](.35):return None
    if not policy.navigate(obj,dock_distances=(.56,.60,.52)):return None
    live=policy.geometry(obj);before=live['position'].copy()
    _,_,yaw=policy.tools['get_robot_position']()
    left=np.array([-math.sin(yaw),math.cos(yaw),0.])
    try:
        lower,upper,height=section(tc.geometry_of(obj)['points'],before,yaw)
    except Exception as error:
        policy.event('bimanual_mesh_failure',object=obj,error=str(error));return None
    qs=[Rotation.from_euler('z',yaw-math.pi/2).as_quat(),
        Rotation.from_euler('z',yaw+math.pi/2).as_quat()]
    def targets(gap):
        points=[before+(upper+.013+gap)*left,before+(lower-.013-gap)*left]
        for p in points:p[2]=before[2]+height
        return points
    policy.event('bimanual_box_section',object=obj,lower_y=lower,upper_y=upper,local_height=height,yaw=yaw)
    for arm,point in enumerate(targets(.045)):
        policy.tools['close_gripper'](arm=arm)
        if not policy.tools['move_hand']((point,qs[arm]),arm=arm,allow_lift=False):
            policy.event('bimanual_pregrasp_unreached',object=obj,arm=arm);return None
    touching=False
    for gap in (.035,.025,.015,.010,.005,0.,-.003,-.006):
        reached=paired_move(policy,targets(gap),qs,step=.010)
        contacts=[policy.contact_on(a,obj,require_closed=True) for a in (0,1)]
        live=policy.geometry(obj)
        drift=float(np.linalg.norm(live['position'][:2]-before[:2]))
        policy.event('bimanual_press',object=obj,gap_m=gap,motion_reached=reached,contacts=contacts,object_drift_m=drift,
                     snapshots=[policy.backend.get_gripper_diagnostic_snapshot(a) for a in (0,1)])
        if all(contacts):touching=True;break
        if not reached or drift>.025 or live['position'][2]<before[2]-.025:break
    if not touching:
        for arm in (0,1):policy.tools['open_gripper'](arm=arm)
        return None
    lift=float(np.asarray(policy.tools['get_current_joint_positions']())[3])
    reached=True
    for height in np.linspace(lift,min(.46,lift+.10),5)[1:]:
        reached=bool(policy.tools['move_lift'](float(height))) and reached
        if not all(policy.contact_on(a,obj,require_closed=True) for a in (0,1)):break
    rise=float(policy.geometry(obj)['position'][2]-before[2])
    contacts=[policy.contact_on(a,obj,require_closed=True) for a in (0,1)]
    verified=bool(reached and all(contacts) and rise>.04)
    policy.event('bimanual_lift_result',object=obj,actual_object_rise_m=rise,contacts=contacts,physical_hold_verified=verified)
    if verified:return dict(arm=0,arms=[0,1],bimanual=True,index='opposing_finger_tips',lift_done=True)
    for arm in (0,1):policy.tools['open_gripper'](arm=arm)
    return None


def translate(policy,delta):
    return paired_move(policy,[np.asarray(policy.tools['get_current_eef_pose'](arm=a)[0])+delta for a in (0,1)])


def release(policy,obj):
    _,_,yaw=policy.tools['get_robot_position']()
    left=np.array([-math.sin(yaw),math.cos(yaw),0.])
    targets=[np.asarray(policy.tools['get_current_eef_pose'](arm=a)[0])+(1 if a==0 else -1)*.035*left for a in (0,1)]
    reached=paired_move(policy,targets,step=.01)
    for arm in (0,1):policy.tools['open_gripper'](arm=arm)
    policy.event('bimanual_release',object=obj,motion_reached=reached,
                 contacts_after=[policy.contact_on(a,obj) for a in (0,1)])
    return reached

import numpy as np
DEF={'position_m':0.02,'orientation_rad':0.20944,'roll_rad':0.34907,'pitch_rad':0.55851,'yaw_rad':0.08727,'seat_depth_m':0.02}
KS=['status','refined_pose','position_residual_m','orientation_residual_rad','wrist_offset_rad','seat_depth_m','nominal_solved']
NUL=KS[:6]

def classify_case(case,api):
    return {'evaluation_status':'quality','reason':'independent public solve_ik request and measured TCP pose'}

def _a(v,n=None):
    try:
        a=np.asarray(v,dtype=float).reshape(-1)
    except Exception:
        return None
    if a.size==0 or not np.all(np.isfinite(a)):
        return None
    return a if n is None or a.size==n else None

def _p(p):
    if not isinstance(p,dict):
        return None,None,None
    x=_a(p.get('position_m'),3)
    q=_a(p.get('quaternion_wxyz'),4)
    try:
        arm=int(p.get('arm'))
    except Exception:
        return None,None,None
    if x is None or q is None:
        return None,None,None
    s=float(np.linalg.norm(q))
    if not np.isfinite(s) or s<1e-9:
        return None,None,None
    q=q/s
    return x,(-q if q[0]<0.0 else q),arm

def _rv(a,b):
    a=[float(t) for t in a]
    b=[float(t) for t in b]
    e=np.array([a[0]*b[0]+a[1]*b[1]+a[2]*b[2]+a[3]*b[3],
                a[0]*b[1]-a[1]*b[0]-a[2]*b[3]+a[3]*b[2],
                a[0]*b[2]+a[1]*b[3]-a[2]*b[0]-a[3]*b[1],
                a[0]*b[3]-a[1]*b[2]+a[2]*b[1]-a[3]*b[0]])
    s=float(np.linalg.norm(e))
    if s<1e-12:
        return np.zeros(3)
    e=e/s
    if e[0]<0.0:
        e=-e
    v=e[1:]
    t=float(np.linalg.norm(v))
    return np.zeros(3) if t<1e-12 else v/t*2.0*np.arctan2(t,float(e[0]))

def expected_output(case,api):
    ip=case['inputs'] if isinstance(case,dict) else case.inputs
    lim=ip.get('limits')
    L=dict(DEF)
    if isinstance(lim,dict):
        for k in DEF:
            try:
                v=float(lim[k])
            except Exception:
                continue
            if np.isfinite(v):
                L[k]=v
    out={k:None for k in KS}
    rs={k:None for k in KS}
    jt=ip.get('requested_joint_target')
    if jt is not None and _a(jt,20) is not None:
        out['nominal_solved']=True
    if out['nominal_solved'] is None:
        rs['nominal_solved']='target_unavailable'
    rp,rq,ra=_p(ip.get('requested_pose'))
    mp,mq,ma=_p(ip.get('measured_pose'))
    if rp is None or mp is None or ra is None or ma is None:
        for k in NUL:
            rs[k]='pose_unavailable'
    elif ra!=ma:
        for k in NUL:
            rs[k]='arm_mismatch'
    else:
        d=mp-rp
        r=_rv(rq,mq)
        w,x,y,z=[float(t) for t in rq]
        e1=np.array([1-2*(y*y+z*z),2*(x*y+w*z),2*(x*z-w*y)])
        dep=float(d@e1)
        pos=float(np.linalg.norm(d))
        out['position_residual_m']=pos
        out['orientation_residual_rad']=float(np.linalg.norm(r))
        out['wrist_offset_rad']={'roll_rad':float(r[0]),'pitch_rad':float(r[1]),'yaw_rad':float(r[2])}
        out['seat_depth_m']=dep
        if pos<=L['position_m'] and out['orientation_residual_rad']<=L['orientation_rad']:
            st='nominal_feasible'
        elif (pos<=L['position_m'] and abs(float(r[0]))<=L['roll_rad']
              and abs(float(r[1]))<=L['pitch_rad'] and abs(float(r[2]))<=L['yaw_rad']
              and abs(dep)<=L['seat_depth_m']):
            st='refined_feasible'
        else:
            st='infeasible_within_cone'
        out['status']=st
        if st=='infeasible_within_cone':
            rs['refined_pose']='no_admissible_pose'
        else:
            out['refined_pose']={'position_m':[float(t) for t in mp],'quaternion_wxyz':[float(t) for t in mq]}
    out['unavailable_reason']=rs
    return out


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'type': 'object', 'required': ['status', 'nominal_solved', 'refined_pose', 'position_residual_m', 'orientation_residual_rad', 'wrist_offset_rad', 'seat_depth_m', 'unavailable_reason'], 'properties': {'status': {'type': ['string', 'null']}, 'nominal_solved': {'type': ['boolean', 'null']}, 'refined_pose': {'type': ['object', 'null']}, 'position_residual_m': {'type': ['number', 'null']}, 'orientation_residual_rad': {'type': ['number', 'null']}, 'wrist_offset_rad': {'type': ['object', 'null']}, 'seat_depth_m': {'type': ['number', 'null']}, 'unavailable_reason': {'type': ['object', 'null'], 'required': ['status', 'refined_pose', 'position_residual_m', 'orientation_residual_rad', 'wrist_offset_rad', 'seat_depth_m', 'nominal_solved'], 'additionalProperties': {'type': ['string', 'null']}}}}, 'rejection': None}

def _host_measure(output, case, api):
    expected = expected_output(case, api)
    _host_validate_output(expected, _HOST_OUTPUT_SCHEMA)
    return _host_compare(output, expected, api.parameters['host_comparison'])

def evaluate(output, case, api):
    return _host_measure(output, case, api)

def check_effect(event, api):
    if not event.checkpoint.reached:
        return {'status':'unknown','measurements':{},'reason':'output checkpoint unavailable'}
    if len(event.subjects) != 1:
        raise ValueError('expected-output recipe requires one subject')
    subject = event.subjects[0]
    case = _HostCase(inputs=subject.inputs, context=event.public_context)
    measured = _host_measure(subject.output, case, api)
    return {'status':'pass' if measured['score'] >= api.parameters['host_comparison']['effect_min_quality'] else 'fail',
            'measurements':measured['measurements'],'reason':'all independent expected output fields'}

import math
LP=0.020;LOR=0.20944;LR=0.34907;LPIT=0.55851;LYAW=0.08727;LD=0.020;SLACK=0.020
RN=['status','nominal_solved','joint_target','joint_target_source','refined_pose','refined_target','position_residual_m','orientation_residual_rad','wrist_offset_rad','seat_depth_m','achievable_position_residual_m','achievable_orientation_residual_rad','target_shift_m','target_shift_rad','terms','limiting_term','limiting_margin','action','reposition_delta_world_m']
PN=['status','refined_pose','refined_target','position_residual_m','orientation_residual_rad','wrist_offset_rad','seat_depth_m','achievable_position_residual_m','achievable_orientation_residual_rad','target_shift_m','target_shift_rad','terms','limiting_term','limiting_margin','action','reposition_delta_world_m']
TN=['position','seat_depth','orientation','roll','pitch','yaw']
def classify_case(case,api):
    return {'evaluation_status':'quality','reason':'frozen public seat request, measured pose and joint-target evidence; explicit nulls are in-domain unavailable decisions'}
def _num(v):
    try: f=float(v)
    except Exception: return None
    return f if math.isfinite(f) else None
def _as_dict(v):
    if isinstance(v,dict): return v
    if v is not None and hasattr(v,'keys') and hasattr(v,'__getitem__'):
        try: return {k:v[k] for k in v.keys()}
        except Exception: return {}
    return {}
def _vec(v,n):
    if v is None or isinstance(v,(dict,str,bytes)): return None
    try: a=list(v)
    except Exception: return None
    if len(a)!=n: return None
    o=[]
    for x in a:
        f=_num(x)
        if f is None: return None
        o.append(f)
    return o
def _arm(v):
    if v is None or isinstance(v,bool): return None
    try: f=float(v)
    except Exception: return None
    if not math.isfinite(f) or f!=int(f): return None
    return int(f)
def _lim(v):
    d={'position_m':LP,'orientation_rad':LOR,'roll_rad':LR,'pitch_rad':LPIT,'yaw_rad':LYAW,'seat_depth_m':LD}
    v=_as_dict(v)
    for k in d:
        f=_num(v.get(k))
        if f is not None: d[k]=f
    return d
def _norm(v): return math.sqrt(sum(x*x for x in v))
def _dot(a,b): return sum(a[i]*b[i] for i in range(3))
def _qmul(a,b):
    aw,ax,ay,az=a;bw,bx,by,bz=b
    return [aw*bw-ax*bx-ay*by-az*bz,aw*bx+ax*bw+ay*bz-az*by,aw*by-ax*bz+ay*bw+az*bx,aw*bz+ax*by-ay*bx+az*bw]
def _qconj(q): return [q[0],-q[1],-q[2],-q[3]]
def _canon(q):
    n=_norm(q)
    if n<=0.0 or not math.isfinite(n): return [1.0,0.0,0.0,0.0]
    o=[x/n for x in q]
    if o[0]<0.0: o=[-x for x in o]
    return o
def _qlog(q):
    w,x,y,z=q
    nv=math.sqrt(x*x+y*y+z*z)
    if nv<1e-12:
        d=w if abs(w)>1e-12 else 1.0
        return [2.0*x/d,2.0*y/d,2.0*z/d]
    a=2.0*math.atan2(nv,w)
    s=a/nv
    return [x*s,y*s,z*s]
def _qexp(v):
    a=_norm(v)
    if a<1e-12: return [1.0,0.5*v[0],0.5*v[1],0.5*v[2]]
    s=math.sin(0.5*a)/a
    return [math.cos(0.5*a),v[0]*s,v[1]*s,v[2]*s]
def _cols(q):
    w,x,y,z=q
    xx=x*x;yy=y*y;zz=z*z;xy=x*y;xz=x*z;yz=y*z;wx=w*x;wy=w*y;wz=w*z
    return ([1.0-2.0*(yy+zz),2.0*(xy+wz),2.0*(xz-wy)],[2.0*(xy-wz),1.0-2.0*(xx+zz),2.0*(yz+wx)],[2.0*(xz+wy),2.0*(yz-wx),1.0-2.0*(xx+yy)])
def _pose(v):
    v=_as_dict(v)
    if not v: return None
    p=_vec(v.get('position_m'),3)
    q=_vec(v.get('quaternion_wxyz'),4)
    if p is None or q is None: return None
    n=_norm(q)
    if n<=0.0 or not math.isfinite(n): return None
    return (p,_canon(q),_arm(v.get('arm')))
def _inputs(case):
    if isinstance(case,dict):
        v=case.get('inputs')
        if v is not None: return _as_dict(v)
        if 'seat_request' in case: return case
    else:
        v=getattr(case,'inputs',None)
        if v is not None: return _as_dict(v)
    return {}
def expected_output(case,api):
    inp=_inputs(case)
    lim=_lim(inp.get('limits'))
    reasons={k:None for k in RN}
    out={'status':None,'nominal_solved':None,'joint_target':None,'joint_target_source':None,'refined_pose':None,'refined_target':None,'position_residual_m':None,'orientation_residual_rad':None,'wrist_offset_rad':None,'seat_depth_m':None,'achievable_position_residual_m':None,'achievable_orientation_residual_rad':None,'target_shift_m':None,'target_shift_rad':None,'terms':None,'limiting_term':None,'limiting_margin':None,'action':None,'reposition_delta_world_m':None,'unavailable_reason':reasons}
    rt=_vec(inp.get('requested_joint_target'),20)
    if rt is not None:
        out['nominal_solved']=True;out['joint_target']=rt;out['joint_target_source']='requested_ik'
    else:
        reasons['nominal_solved']='target_unavailable'
        mt=_vec(inp.get('measured_joint_positions'),20)
        if mt is not None:
            out['joint_target']=mt;out['joint_target_source']='measured_state'
        else:
            reasons['joint_target']='target_unavailable';reasons['joint_target_source']='target_unavailable'
    req=_pose(inp.get('seat_request'))
    mea=_pose(inp.get('measured_pose'))
    pr=None
    if req is None or mea is None: pr='pose_unavailable'
    elif req[2] is not None and mea[2] is not None and req[2]!=mea[2]: pr='arm_mismatch'
    if pr is not None:
        for k in PN:
            out[k]=None;reasons[k]=pr
        return out
    p_req,q_req,a_req=req
    p_mea,q_mea,a_mea=mea
    e=_cols(q_req)
    d=[p_mea[i]-p_req[i] for i in range(3)]
    D=_norm(d)
    rel=_canon(_qmul(_qconj(q_req),q_mea))
    r=_qlog(rel)
    rm=_norm(r)
    wr=[_dot(r,e[0]),_dot(r,e[1]),_dot(r,e[2])]
    dep=_dot(d,e[0])
    tl=[lim['position_m'],lim['seat_depth_m'],lim['orientation_rad'],lim['roll_rad'],lim['pitch_rad'],lim['yaw_rad']]
    un=[D,abs(dep),rm,abs(wr[0]),abs(wr[1]),abs(wr[2])]
    nom=all(un[i]<=tl[i] for i in range(6))
    if nom:
        dlt=[0.0,0.0,0.0];dp=list(d);dt=[0.0,0.0,0.0];qt=q_req;f=e;r2=r;sm=0.0
    else:
        if D>0.0:
            sc=min(SLACK,D)/D;dlt=[sc*x for x in d]
        else: dlt=[0.0,0.0,0.0]
        dp=[d[i]-dlt[i] for i in range(3)]
        sm=_norm(dlt)
        dt=[max(-tl[3],min(tl[3],wr[0])),max(-tl[4],min(tl[4],wr[1])),max(-tl[5],min(tl[5],wr[2]))]
        qt=_canon(_qmul(q_req,_qexp(dt)))
        f=_cols(qt)
        r2=_qlog(_canon(_qmul(_qconj(qt),q_mea)))
    rt2=[_norm(dp),abs(_dot(dp,f[0])),_norm(r2),abs(_dot(r2,f[0])),abs(_dot(r2,f[1])),abs(_dot(r2,f[2]))]
    mg=[tl[i]-rt2[i] for i in range(6)]
    ps=[rt2[i]<=tl[i] for i in range(6)]
    if nom: st='nominal_feasible'
    elif all(ps): st='refined_feasible'
    else: st='infeasible_within_cone'
    bi=0;br=-1.0
    for i in range(6):
        if tl[i]>0.0: ra=rt2[i]/tl[i]
        elif rt2[i]==0.0: ra=0.0
        else: ra=float('inf')
        if ra>br:
            br=ra;bi=i
    if st=='nominal_feasible': act='close_now'
    elif st=='refined_feasible': act='close_and_verify'
    elif bi<2: act='reposition'
    else: act='reaim'
    out['status']=st
    if st!='infeasible_within_cone':
        out['refined_pose']={'position_m':[float(x) for x in p_mea],'quaternion_wxyz':[float(x) for x in q_mea],'arm':a_mea}
        out['refined_target']={'position_m':[float(p_req[i]+dlt[i]) for i in range(3)],'quaternion_wxyz':[float(x) for x in qt],'arm':a_req}
    else:
        reasons['refined_pose']='no_admissible_pose';reasons['refined_target']='no_admissible_pose'
    out['position_residual_m']=float(D)
    out['orientation_residual_rad']=float(rm)
    out['wrist_offset_rad']={'roll_rad':float(wr[0]),'pitch_rad':float(wr[1]),'yaw_rad':float(wr[2])}
    out['seat_depth_m']=float(dep)
    out['achievable_position_residual_m']=float(rt2[0])
    out['achievable_orientation_residual_rad']=float(rt2[2])
    out['target_shift_m']=float(sm)
    out['target_shift_rad']={'roll_rad':float(dt[0]),'pitch_rad':float(dt[1]),'yaw_rad':float(dt[2])}
    out['terms']={TN[i]:{'margin':float(mg[i]),'pass':bool(ps[i])} for i in range(6)}
    out['limiting_term']=TN[bi]
    out['limiting_margin']=float(mg[bi])
    out['action']=act
    out['reposition_delta_world_m']=[float(p_req[i]-p_mea[i]) for i in range(3)]
    return out


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'type': 'object', 'additionalProperties': False, 'required': ['status', 'nominal_solved', 'joint_target', 'joint_target_source', 'refined_pose', 'refined_target', 'position_residual_m', 'orientation_residual_rad', 'wrist_offset_rad', 'seat_depth_m', 'achievable_position_residual_m', 'achievable_orientation_residual_rad', 'target_shift_m', 'target_shift_rad', 'terms', 'limiting_term', 'limiting_margin', 'action', 'reposition_delta_world_m', 'unavailable_reason'], 'properties': {'status': {'enum': ['nominal_feasible', 'refined_feasible', 'infeasible_within_cone', None]}, 'nominal_solved': {'type': ['boolean', 'null']}, 'joint_target': {'type': ['array', 'null'], 'items': {'type': 'number'}}, 'joint_target_source': {'enum': ['requested_ik', 'measured_state', None]}, 'refined_pose': {'type': ['object', 'null'], 'additionalProperties': False, 'required': ['position_m', 'quaternion_wxyz', 'arm'], 'properties': {'position_m': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3}, 'quaternion_wxyz': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 4, 'maxItems': 4}, 'arm': {'type': ['integer', 'null']}}}, 'refined_target': {'type': ['object', 'null'], 'additionalProperties': False, 'required': ['position_m', 'quaternion_wxyz', 'arm'], 'properties': {'position_m': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3}, 'quaternion_wxyz': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 4, 'maxItems': 4}, 'arm': {'type': ['integer', 'null']}}}, 'position_residual_m': {'type': ['number', 'null']}, 'orientation_residual_rad': {'type': ['number', 'null']}, 'wrist_offset_rad': {'type': ['object', 'null'], 'additionalProperties': False, 'required': ['roll_rad', 'pitch_rad', 'yaw_rad'], 'properties': {'roll_rad': {'type': 'number'}, 'pitch_rad': {'type': 'number'}, 'yaw_rad': {'type': 'number'}}}, 'seat_depth_m': {'type': ['number', 'null']}, 'achievable_position_residual_m': {'type': ['number', 'null']}, 'achievable_orientation_residual_rad': {'type': ['number', 'null']}, 'target_shift_m': {'type': ['number', 'null']}, 'target_shift_rad': {'type': ['object', 'null'], 'additionalProperties': False, 'required': ['roll_rad', 'pitch_rad', 'yaw_rad'], 'properties': {'roll_rad': {'type': 'number'}, 'pitch_rad': {'type': 'number'}, 'yaw_rad': {'type': 'number'}}}, 'terms': {'type': ['object', 'null'], 'additionalProperties': False, 'required': ['position', 'seat_depth', 'orientation', 'roll', 'pitch', 'yaw'], 'properties': {'position': {'type': 'object', 'additionalProperties': False, 'required': ['margin', 'pass'], 'properties': {'margin': {'type': 'number'}, 'pass': {'type': 'boolean'}}}, 'seat_depth': {'type': 'object', 'additionalProperties': False, 'required': ['margin', 'pass'], 'properties': {'margin': {'type': 'number'}, 'pass': {'type': 'boolean'}}}, 'orientation': {'type': 'object', 'additionalProperties': False, 'required': ['margin', 'pass'], 'properties': {'margin': {'type': 'number'}, 'pass': {'type': 'boolean'}}}, 'roll': {'type': 'object', 'additionalProperties': False, 'required': ['margin', 'pass'], 'properties': {'margin': {'type': 'number'}, 'pass': {'type': 'boolean'}}}, 'pitch': {'type': 'object', 'additionalProperties': False, 'required': ['margin', 'pass'], 'properties': {'margin': {'type': 'number'}, 'pass': {'type': 'boolean'}}}, 'yaw': {'type': 'object', 'additionalProperties': False, 'required': ['margin', 'pass'], 'properties': {'margin': {'type': 'number'}, 'pass': {'type': 'boolean'}}}}}, 'limiting_term': {'enum': ['position', 'seat_depth', 'orientation', 'roll', 'pitch', 'yaw', None]}, 'limiting_margin': {'type': ['number', 'null']}, 'action': {'enum': ['close_now', 'close_and_verify', 'reposition', 'reaim', None]}, 'reposition_delta_world_m': {'type': ['array', 'null'], 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3}, 'unavailable_reason': {'type': 'object', 'additionalProperties': {'enum': ['pose_unavailable', 'arm_mismatch', 'no_admissible_pose', 'target_unavailable', None]}, 'required': ['status', 'nominal_solved', 'joint_target', 'joint_target_source', 'refined_pose', 'refined_target', 'position_residual_m', 'orientation_residual_rad', 'wrist_offset_rad', 'seat_depth_m', 'achievable_position_residual_m', 'achievable_orientation_residual_rad', 'target_shift_m', 'target_shift_rad', 'terms', 'limiting_term', 'limiting_margin', 'action', 'reposition_delta_world_m']}}}, 'rejection': None}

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

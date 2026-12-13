import math
import numpy as np
from ours_public_api import InputUnavailable

def _vec(v,n):
    try:
        a=np.asarray(v,dtype=float)
    except Exception:
        return None
    if a.shape!=(n,) or not bool(np.all(np.isfinite(a))):
        return None
    return [float(x) for x in a]

def _obs(b):
    c=b.get('context') if isinstance(b,dict) else None
    return c.get('observation') if isinstance(c,dict) else None

def _quat(v):
    q=_vec(v,4)
    if q is None or max(abs(x) for x in q)<=1e-9:
        return None
    return q

def _pose(pose):
    try:
        pos,quat=pose[0],pose[1]
    except Exception:
        return None,None
    return _vec(pos,3),_quat(quat)

def prepare_inputs(context):
    if not isinstance(context,dict):
        raise InputUnavailable('public context unavailable')
    b=context.get('public_bindings')
    b=b if isinstance(b,dict) else {}
    lists=_obs(b.get('candidates'))
    if not isinstance(lists,(list,tuple)) or len(lists)<2:
        raise InputUnavailable('no aligned pregrasp/grasp candidate lists in the public context')
    pre,gra=lists[0],lists[1]
    if not isinstance(pre,(list,tuple)) or not isinstance(gra,(list,tuple)):
        raise InputUnavailable('no aligned pregrasp/grasp candidate lists in the public context')
    n=min(len(pre),len(gra))
    if n<=0:
        raise InputUnavailable('aligned candidate lists are empty')
    cands=[]
    for i in range(n):
        pp,pq=_pose(pre[i])
        gp,gq=_pose(gra[i])
        cands.append({'candidate_index':i,'pregrasp_position_m':pp,'pregrasp_quaternion_xyzw':pq,'grasp_position_m':gp,'grasp_quaternion_xyzw':gq})
    joints=None
    try:
        s=np.asarray(context.get('observation'),dtype=float).reshape(-1)
    except Exception:
        s=None
    if s is not None and s.size>=20 and bool(np.all(np.isfinite(s[:20]))):
        joints=[float(x) for x in s[:20]]
    tcp=None
    eef=_obs(b.get('tcp'))
    if isinstance(eef,(list,tuple)) and len(eef)>=1:
        tcp=_vec(eef[0],3)
    pts=None
    obj=_obs(b.get('object'))
    if isinstance(obj,(list,tuple)) and len(obj)>=4 and obj[3] is not None:
        try:
            c=np.asarray(obj[3],dtype=float)
        except Exception:
            c=None
        if c is not None and c.ndim==2 and c.shape[1]>=3:
            c=c[:,:3]
            c=c[np.all(np.isfinite(c),axis=1)]
            if c.shape[0]>=1:
                pts=[[float(x) for x in r] for r in c]
    return {'candidates':cands,'joints_20d':joints,'current_tcp_position_m':tcp,'object_points':pts,'joint4_index':3,'joint4_bounds_m':[0.0,0.46],'postgrasp_lift_m':0.10,'finger_span_max_m':None,'orientation_tolerance_rad':math.radians(1.0),'transverse_tolerance_m':0.001,'joint4_margin_tolerance_m':1e-6,'grasp_plane_slab_m':0.010,'step_budget_steps':None}

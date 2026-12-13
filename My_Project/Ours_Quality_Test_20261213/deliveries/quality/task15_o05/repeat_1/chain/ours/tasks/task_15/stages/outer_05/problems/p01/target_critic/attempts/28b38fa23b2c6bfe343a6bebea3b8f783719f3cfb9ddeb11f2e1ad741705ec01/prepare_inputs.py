import numpy as np

def _pair(it):
    p=q=None
    if isinstance(it,dict):
        p=it.get('position') or it.get('position_m') or it.get('pos')
        q=it.get('quaternion_xyzw') or it.get('quaternion') or it.get('quat') or it.get('orientation')
    elif isinstance(it,(list,tuple)) and len(it)==2:
        p,q=it[0],it[1]
    try:
        p=[float(v) for v in p]; q=[float(v) for v in q]
    except Exception:
        return None
    return (p,q) if len(p)==3 and len(q)==4 else None

def _lists(obs):
    if isinstance(obs,dict):
        return obs.get('pregrasp_candidates') or obs.get('pregrasp'), obs.get('grasp_candidates') or obs.get('grasp')
    if isinstance(obs,(list,tuple)) and len(obs)==2:
        return obs[0],obs[1]
    return None,None

def _bound(context,role,index=None):
    e=(context.get('public_bindings') or {}).get(role)
    if not isinstance(e,dict) or e.get('status')!='available':
        return None
    c=e.get('context')
    o=c.get('observation') if isinstance(c,dict) else None
    if index is not None and isinstance(o,(list,tuple)) and len(o)>index:
        o=o[index]
    return o

def _vec(v,n):
    try:
        a=np.asarray(v,dtype=float).ravel()
    except Exception:
        return None
    if a.size!=n or not np.all(np.isfinite(a)):
        return None
    return [float(x) for x in a]

def prepare_inputs(context):
    pre,gra=_lists(context.get('observation'))
    out=[]
    if isinstance(pre,(list,tuple)) and isinstance(gra,(list,tuple)):
        for a,b in zip(pre,gra):
            pa=_pair(a); pb=_pair(b)
            if pa and pb:
                out.append({'candidate_index':len(out),'pregrasp_position_m':pa[0],'pregrasp_quaternion_xyzw':pa[1],'grasp_position_m':pb[0],'grasp_quaternion_xyzw':pb[1]})
    j=_vec(_bound(context,'joints'),20)
    t=_bound(context,'tcp')
    tp=_vec(t[0],3) if isinstance(t,(list,tuple)) and len(t)==2 else None
    pp=None
    try:
        a=np.asarray(_bound(context,'cloud',3),dtype=float)
        if a.size>0 and a.size%3==0:
            a=a.reshape(-1,3)
            if np.all(np.isfinite(a)):
                pp=np.round(a,6).tolist()
    except Exception:
        pp=None
    return {'candidates':out,'joint_positions':j,'current_tcp_position_m':tp,'joint4_bounds_m':[0.0,0.46],'finger_aperture_full_m':0.1,'object_points':pp}

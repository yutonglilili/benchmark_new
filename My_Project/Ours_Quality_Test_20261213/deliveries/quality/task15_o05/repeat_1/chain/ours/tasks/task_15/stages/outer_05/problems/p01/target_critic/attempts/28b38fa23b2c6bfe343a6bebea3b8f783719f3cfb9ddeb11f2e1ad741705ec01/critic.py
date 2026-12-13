import math
import numpy as np

def _n(x):
    try: v=float(x)
    except Exception: return None
    return v if math.isfinite(v) else None

def _v(x,k):
    if x is None: return None
    try: a=np.asarray(x,float).reshape(-1)
    except Exception: return None
    return a if a.size>=k and np.all(np.isfinite(a)) else None

def _ang(a,b):
    q,w=_v(a,4),_v(b,4)
    if q is None or w is None: return None
    na,nb=float(np.linalg.norm(q)),float(np.linalg.norm(w))
    if na<=0 or nb<=0: return None
    return math.degrees(2.0*math.acos(min(1.0,abs(float(np.dot(q,w))/(na*nb)))))

def _inputs(o):
    v=getattr(o,'inputs',None)
    if v is None and isinstance(o,dict): v=o.get('inputs')
    return v if hasattr(v,'get') else {}

def _lst(x):
    return list(x) if hasattr(x,'__iter__') and not isinstance(x,(str,dict)) else []

def _exp(c,inp,p):
    pp,gp=_v(c.get('pregrasp_position_m'),3),_v(c.get('grasp_position_m'),3)
    o=_ang(c.get('pregrasp_quaternion_xyzw'),c.get('grasp_quaternion_xyzw'))
    if o is None or pp is None or gp is None: return None
    e={'orient_deg':('num',o,p['atol_deg'])}
    tcp,jp,bd=_v(inp.get('current_tcp_position_m'),3),_v(inp.get('joint_positions'),4),_v(inp.get('joint4_bounds_m'),2)
    if float(np.linalg.norm(pp-gp))<=p['degenerate_m']:
        e['status']=('enum',('unrealizable',)); e['limitation']=('enum',('degenerate',))
    elif tcp is None:
        e['status']=('enum',('unknown',)); e['limitation']=('enum',('no_tcp',))
        e['rise_m']=('null','no_tcp'); e['shortfall_m']=('null','no_tcp')
    elif jp is None:
        e['status']=('enum',('unknown',)); e['limitation']=('enum',('no_joints',))
        e['rise_m']=('null','no_joints'); e['remaining_m']=('null','no_joints'); e['shortfall_m']=('null','no_joints')
    elif bd is None or bd[0]>bd[1]:
        e['status']=('enum',('unknown',)); e['limitation']=('enum',('no_bounds',))
        e['remaining_m']=('null','no_bounds'); e['shortfall_m']=('null','no_bounds')
    else:
        rise=float(pp[2]-tcp[2]); j4=float(jp[3])
        rem=max(0.0,float(bd[1])-j4) if rise>=0 else max(0.0,j4-float(bd[0]))
        sf=max(0.0,rise-rem)
        e['rise_m']=('num',rise,p['atol_m']); e['remaining_m']=('num',rem,p['atol_m']); e['shortfall_m']=('num',sf,p['atol_m'])
        e['cspace_plan']=('bool',bool(sf>0.0))
        if sf>0.0:
            e['status']=('enum',('realizable','unknown')); e['limitation']=('enum',('lift_budget','none'))
        else:
            e['status']=('enum',('realizable',)); e['limitation']=('enum',('none',))
    if inp.get('object_points') is None:
        e['closing']=('enum',('unknown',)); e['width_m']=('null','no_points'); e['margin_m']=('null','no_points')
    else:
        e['width_m']=('pos',0); e['margin_m']=('ident',_n(inp.get('finger_aperture_full_m'))); e['closing']=('band',0)
    return e

def _cmp(e,out,p):
    bad=[]
    ur=out.get('unavailable_reason')
    if not isinstance(ur,dict): ur,bad={},['unavailable_reason']
    for k,s in e.items():
        g=out.get(k)
        if s[0]=='num':
            x=_n(g)
            if x is None or abs(x-s[1])>s[2] or ur.get(k) is not None: bad.append(k)
        elif s[0]=='enum':
            if g not in s[1]: bad.append(k)
        elif s[0]=='bool':
            if not isinstance(g,bool) or g!=s[1]: bad.append(k)
        elif s[0]=='null':
            if g is not None or ur.get(k)!=s[1]: bad.append(k)
        elif s[0]=='pos':
            x=_n(g)
            if x is None or x<0.0 or ur.get(k) is not None: bad.append(k)
        elif s[0]=='ident':
            w,m=_n(out.get('width_m')),_n(g)
            if s[1] is None or w is None or m is None or abs(m-(s[1]-w))>p['atol_m']: bad.append(k)
        else:
            m=_n(out.get('margin_m'))
            if m is None: bad.append(k); continue
            b=max(abs(_n(out.get('width_sigma_m')) or 0.0),p['atol_m'])
            want='indeterminate' if abs(m)<b else ('enclosed' if m>0.0 else 'exceeds_aperture')
            if out.get('closing')!=want: bad.append(k)
    return sorted(set(bad))

def _score(inputs,output,p):
    outs=list(output.get('candidates') or []) if hasattr(output,'get') else []
    by={}
    for o in outs:
        if isinstance(o,dict) and o.get('candidate_index') not in by: by[o.get('candidate_index')]=o
    n=agree=0
    for c in _lst(inputs.get('candidates') if hasattr(inputs,'get') else None):
        if not isinstance(c,dict): continue
        e=_exp(c,inputs,p)
        if e is None: continue
        n+=1
        o=by.get(c.get('candidate_index'))
        if isinstance(o,dict) and not _cmp(e,o,p): agree+=1
    return (1.0 if n and agree==n else 0.0),n,agree

def classify_case(case,api):
    inp=_inputs(case)
    if not _lst(inp.get('candidates') if hasattr(inp,'get') else None):
        return {'evaluation_status':'unscorable','reason':'frozen inputs carry no pregrasp/grasp pose pair, so no approach realisability can be judged'}
    return {'evaluation_status':'quality','reason':'exact public pose pairs plus the declared joint4/cloud binding states give an independent per-candidate realisation check'}

def evaluate(output,case,api):
    s,n,a=_score(_inputs(case),output,api.parameters)
    return {'score':s,'measurements':{'agreement':s,'n_candidates':float(n),'n_agree':float(a),'n_mismatch':float(n-a)}}

def check_effect(event,api):
    s0=event.subjects[0]
    s,n,a=_score(_inputs(s0),getattr(s0,'output',None),api.parameters)
    if n==0: return {'status':'unknown','measurements':{'n_candidates':0.0},'reason':'no candidate pair to judge in the submitted output or inputs'}
    ok=s>=api.parameters['effect_min_quality']
    return {'status':'pass' if ok else 'fail','measurements':{'agreement':s,'n_candidates':float(n),'n_agree':float(a)},'reason':'per-candidate status, limitation, closing, measured joint4 quantities and declared unavailable reasons agree with an independent recomputation'}
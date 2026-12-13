from ours_public_api import InputUnavailable
import numpy as np
K=['position_m','orientation_rad','roll_rad','pitch_rad','yaw_rad','seat_depth_m']
L=[0.02,0.20944,0.34907,0.55851,0.08727,0.02]
def _g(v,n,f):
 try:a=np.asarray(v,dtype=float).reshape(-1)
 except Exception:return None
 if a.size!=n or not np.all(np.isfinite(a)):return None
 if f:a=a[[3,0,1,2]]
 if n==4:
  s=float(np.linalg.norm(a))
  if s<=1e-9:return None
  a=a/s
  if a[0]<0:a=-a
 return a
def prepare_inputs(cx):
 b=(cx or {}).get('public_bindings') or {};r=b.get('seat_request') or {}
 c=r.get('context') if r.get('status')=='available' else None
 if not isinstance(c,dict):raise InputUnavailable('seat_request solve_ik unavailable')
 a=c.get('args');a=list(a) if isinstance(a,(list,tuple)) else [];k=c.get('kwargs') or {}
 p=_g(a[0] if a else k.get('position'),3,0);q=_g(a[1] if len(a)>1 else k.get('quaternion_wxyz'),4,0)
 if p is None or q is None:raise InputUnavailable('solve_ik request undecodable')
 t=_g(c.get('observation'),20,0);m=None;ob=cx.get('observation');aa=list(cx.get('args') or [0])
 if isinstance(ob,(list,tuple)) and len(ob)==2:
  mp=_g(ob[0],3,0);mq=_g(ob[1],4,1)
  if mp is not None and mq is not None:m={'position_m':mp.tolist(),'quaternion_wxyz':mq.tolist(),'arm':int(aa[0])}
 arm=a[2] if len(a)>2 and a[2] is not None else k.get('arm',0)
 return {'requested_pose':{'position_m':p.tolist(),'quaternion_wxyz':q.tolist(),'arm':int(arm)},'requested_joint_target':None if t is None else t.tolist(),'measured_pose':m,'limits':dict(zip(K,L))}

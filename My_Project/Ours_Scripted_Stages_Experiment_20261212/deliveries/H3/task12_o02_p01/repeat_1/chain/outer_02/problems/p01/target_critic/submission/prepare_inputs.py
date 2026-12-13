def _plain(v):
 try:
  import numpy as np
 except Exception:
  np=None
 if np is not None and isinstance(v,np.ndarray): return v.tolist()
 if isinstance(v,dict):
  if '__ours_array__' in v or '__ours_type__' in v:
   try:
    from public_codec import restore_public
    return _plain(restore_public(v))
   except Exception:
    if '__ours_array__' in v: return [_plain(x) for x in (v.get('items') or [])]
  return {k:_plain(x) for k,x in v.items()}
 if isinstance(v,(list,tuple)): return [_plain(x) for x in v]
 return v
def _vec(v,n):
 v=_plain(v)
 if not isinstance(v,(list,tuple)) or len(v)!=n: return None
 out=[]
 for x in v:
  if isinstance(x,bool) or not isinstance(x,(int,float)): return None
  out.append(float(x))
 return out
def _obs(b):
 if not isinstance(b,dict) or b.get('status')!='available': return None
 c=b.get('context')
 if not isinstance(c,dict): return None
 return c.get('observation')
def _args(b):
 if not isinstance(b,dict) or b.get('status')!='available': return None
 c=b.get('context')
 if not isinstance(c,dict): return None
 a=_plain(c.get('args')) or []
 k=_plain(c.get('kwargs')) or {}
 return (a if isinstance(a,list) else []),(k if isinstance(k,dict) else {})
def _gap(b):
 if not isinstance(b,dict): return None
 g=b.get('public_call_gap')
 if isinstance(g,bool) or not isinstance(g,int) or g<0: return None
 return g
def _seq(b):
 if not isinstance(b,dict): return None
 s=b.get('order_seq')
 if isinstance(s,bool) or not isinstance(s,int): return None
 return s
def _ap(b):
 o=_plain(_obs(b))
 if isinstance(o,(list,tuple)) and len(o)>=18: return _vec(list(o[16:18]),2)
 return None
def prepare_inputs(context):
 from ours_public_api import InputUnavailable
 if not isinstance(context,dict): raise InputUnavailable('missing public context')
 if context.get('operation')!='get_current_joint_positions': raise InputUnavailable('anchor is not a joint-state reading')
 b=context.get('public_bindings')
 if not isinstance(b,dict): raise InputUnavailable('missing public bindings')
 end=_ap({'status':'available','context':context})
 if end is None: raise InputUnavailable('anchor without finger apertures')
 sb=b.get('joints_start')
 start=_ap(sb)
 if start is None: raise InputUnavailable('no earlier joint-state reading in window')
 tcp=None
 tb=b.get('tcp_reference')
 r=_plain(_obs(tb))
 if isinstance(r,(list,tuple)) and len(r)>=2:
  p=_vec(r[0],3); q=_vec(r[1],4)
  if p is not None and q is not None:
   tcp={'gap_public_calls':_gap(tb),'position_world':p,'quaternion_xyzw':q}
 cmd=None
 a=_args(b.get('motion_command'))
 if a is not None:
  ar,kw=a
  p=_vec(ar[0],3) if len(ar)>=1 else None
  q=_vec(ar[1],4) if len(ar)>=2 else None
  if p is None or q is None:
   p=_vec(kw.get('position'),3); q=_vec(kw.get('quaternion_wxyz'),4)
  if p is not None and q is not None:
   cmd={'gap_public_calls':_gap(b.get('motion_command')),'target_position_world':p,'target_quaternion_wxyz':q}
 parts=[]
 for role in ('part_panel','part_later'):
  bd=b.get(role); r=_plain(_obs(bd))
  if not isinstance(r,(list,tuple)) or len(r)<2: continue
  c=_vec(r[0],3); q=_vec(r[1],4)
  if c is None or q is None: continue
  m=(_seq(bd),tuple(c))
  if m in [x[0] for x in parts]: continue
  parts.append((m,{'gap_public_calls':_gap(bd),'center_world':c,'quaternion_wxyz':q}))
 ps=pe=None
 if len(parts)>=2:
  (m1,a1),(m2,a2)=parts[0],parts[1]
  g1=a1['gap_public_calls']; g2=a2['gap_public_calls']
  if g1 is not None and g2 is not None and g1<g2: ps,pe=a2,a1
  else: ps,pe=a1,a2
 elif len(parts)==1: ps=parts[0][1]
 return {'arm':0,'aperture_start_rad':start,'aperture_start_gap':_gap(sb),'aperture_end_rad':end,'tcp_start':tcp,'tcp_end':None,'motion_command':cmd,'part_start':ps,'part_end':pe}

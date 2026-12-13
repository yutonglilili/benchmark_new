import math
CLOSED=0.0015
PARKED=0.040
LO=-1e-6
HI=0.05
SIG=0.002
SIG_ACH=0.002*math.sqrt(2.0)
SIG_PART=0.015
SIG_DEG=1.5

def _num(v):
 if isinstance(v,bool): return None
 if isinstance(v,(int,float)):
  f=float(v)
  return f if math.isfinite(f) else None
 if isinstance(v,(str,bytes,dict,list,tuple)): return None
 try:
  f=float(v)
 except Exception:
  return None
 return f if math.isfinite(f) else None

def _vec(v,n):
 try:
  vals=list(v)
 except Exception:
  return None
 if len(vals)!=n: return None
 out=[_num(x) for x in vals]
 if any(x is None for x in out): return None
 return out

def _inputs(case):
 inp=getattr(case,'inputs',None)
 if inp is None and isinstance(case,dict): inp=case.get('inputs')
 return inp if isinstance(inp,dict) else {}

def _gap(d):
 if not isinstance(d,dict): return None
 n=_num(d.get('gap_public_calls'))
 if n is None or n<0 or n!=int(n): return None
 return int(n)

def _dist(a,b):
 return math.sqrt((a[0]-b[0])**2+(a[1]-b[1])**2+(a[2]-b[2])**2)

def _yaw(q):
 w,x,y,z=q
 return math.atan2(2.0*(w*z+x*y),1.0-2.0*(y*y+z*z))

def _pad(s,e):
 if s is None or e is None: return 'unavailable'
 if s<LO or s>HI or e<LO or e>HI: return 'unavailable'
 if e<=CLOSED: return 'closed_limit'
 if e>=PARKED:
  if s>=PARKED: return 'parked_open'
  if s<=CLOSED: return 'reopened'
  return 'released'
 return 'loaded'

def classify_case(case,api):
 return {'evaluation_status':'quality','reason':'public aperture window, command attribution and part observations decide a complete output'}

def expected_output(case,api):
 inp=_inputs(case)
 aps=_vec(inp.get('aperture_start_rad'),2)
 ape=_vec(inp.get('aperture_end_rad'),2)
 sgn=_num(inp.get('aperture_start_gap'))
 sg=None if sgn is None else int(sgn)
 missing=(aps is None or ape is None)
 out_range=False
 if not missing:
  out_range=any((x<LO or x>HI) for x in list(aps)+list(ape))
 if missing or out_range:
  left='unavailable'; right='unavailable'
 else:
  left=_pad(aps[0],ape[0]); right=_pad(aps[1],ape[1])
 ch_l=None if left=='unavailable' else ape[0]-aps[0]
 ch_r=None if right=='unavailable' else ape[1]-aps[1]
 cmd=inp.get('motion_command')
 cpos=None; cgap=None
 if isinstance(cmd,dict):
  cpos=_vec(cmd.get('target_position_world'),3); cgap=_gap(cmd)
 attributed=cpos is not None and (cgap is None or (sg is not None and sg>0 and 0<=cgap<=sg))
 eng=None; reason=None
 if missing:
  eng='insufficient_evidence'; reason='aperture_unavailable'
 elif out_range:
  eng='insufficient_evidence'; reason='contradictory_evidence'
 elif sg is None or sg==0:
  eng='insufficient_evidence'; reason='contradictory_evidence'
 elif not attributed:
  eng='insufficient_evidence'; reason='no_motion_commanded'
 elif left=='reopened' or right=='reopened':
  eng='insufficient_evidence'; reason='contradictory_evidence'
 elif left=='released' or right=='released':
  eng='slipping'
 elif left=='closed_limit' and right=='closed_limit':
  eng='empty_closed'
 elif set((left,right))==set(('closed_limit','parked_open')):
  eng='empty_closed'
 elif left=='parked_open' and right=='parked_open':
  eng='insufficient_evidence'; reason='no_pad_closure'
 elif (left=='closed_limit')!=(right=='closed_limit') and (left=='loaded' or right=='loaded'):
  bilateral=aps[0]>CLOSED and aps[1]>CLOSED and min(aps[0],aps[1])<PARKED
  eng='slipping' if bilateral else 'one_pad_only'
 elif (left=='parked_open' or right=='parked_open') and (left=='loaded' or right=='loaded'):
  eng='one_pad_only'
 elif left=='loaded' and right=='loaded':
  eng='engaged_on_part'
 else:
  eng='insufficient_evidence'; reason='contradictory_evidence'
 tcp=inp.get('tcp_start')
 tpos=None; tgap=None
 if isinstance(tcp,dict):
  tpos=_vec(tcp.get('position_world'),3); tgap=_gap(tcp)
 comm=None; comm_r=None
 if cpos is None:
  comm_r='no_motion_command'
 elif tpos is None:
  comm_r='no_tcp_reference'
 elif cgap is not None and (sg is None or sg==0 or cgap>sg):
  comm_r='command_outside_window'
 elif tgap is not None and cgap is not None and tgap<cgap:
  comm_r='reference_pose_after_command'
 else:
  comm=_dist(tpos,cpos)
 comm_u=None if comm is None else SIG
 tacp=inp.get('tcp_end')
 epos=None; egap=None
 if isinstance(tacp,dict):
  epos=_vec(tacp.get('position_world'),3); egap=_gap(tacp)
 ach=None; ach_r=None
 if tpos is None and epos is None:
  ach_r='tcp_samples_missing'
 elif tpos is None or epos is None:
  ach_r='single_tcp_sample'
 elif tgap is None or egap is None:
  ach_r='order_unavailable'
 elif tgap<=egap:
  ach_r='tcp_observations_unordered'
 else:
  ach=_dist(tpos,epos)
 ach_u=None if ach is None else SIG_ACH
 ratio=None; ratio_u=None; ratio_r=None
 if comm is None:
  ratio_r='commanded_displacement_unmeasurable'
 elif ach is None:
  ratio_r='achieved_displacement_unmeasurable'
 elif comm<=0.0:
  ratio_r='zero_commanded_displacement'
 else:
  ratio=ach/comm
  ratio_u=math.sqrt(SIG_ACH**2+(ratio*SIG)**2)/comm
 ps=inp.get('part_start'); pe=inp.get('part_end')
 psq=_vec(ps.get('quaternion_wxyz'),4) if isinstance(ps,dict) else None
 peq=_vec(pe.get('quaternion_wxyz'),4) if isinstance(pe,dict) else None
 psc=_vec(ps.get('center_world'),3) if isinstance(ps,dict) else None
 pec=_vec(pe.get('center_world'),3) if isinstance(pe,dict) else None
 psg=_gap(ps); peg=_gap(pe)
 rot=None; rot_u=None; rot_r=None
 if psq is None and peq is None:
  rot_r='part_not_observed'
 elif psq is None or peq is None:
  rot_r='single_part_observation'
 elif psg is None or peg is None:
  rot_r='order_unavailable'
 elif psg<=peg:
  rot_r='part_observations_unordered'
 else:
  d=math.degrees(_yaw(peq)-_yaw(psq))
  d=(d+180.0)%360.0-180.0
  dot=abs(psq[0]*peq[0]+psq[1]*peq[1]+psq[2]*peq[2]+psq[3]*peq[3])
  full=math.degrees(2.0*math.acos(min(1.0,dot)))
  tilt=max(0.0,full-abs(d))
  rot=d
  rot_u=math.sqrt(2.0*SIG_DEG*SIG_DEG+(0.25*tilt)**2)
 hr=None; hr_u=None; hr_r=None
 if rot is None:
  hr_r='rotation_unmeasurable'
 elif abs(rot)<15.0 or psc is None or pec is None:
  hr_r='rotation_below_resolution'
 else:
  half=math.sin(math.radians(abs(rot))/2.0)
  hr=_dist(psc,pec)/(2.0*half)
  hr_u=SIG_PART/(2.0*half)
 unm={'aperture_change':None if (ch_l is not None and ch_r is not None) else 'aperture_unavailable','commanded_displacement':comm_r,'achieved_displacement':ach_r,'displacement_ratio':ratio_r,'joint_rotation':rot_r,'hinge_radius':hr_r}
 return {'engagement':eng,'not_decided_reason':reason,'pad_response':{'left':left,'right':right},'aperture_change_rad':{'left':ch_l,'right':ch_r},'commanded_displacement_m':comm,'commanded_displacement_uncertainty_m':comm_u,'achieved_displacement_m':ach,'achieved_displacement_uncertainty_m':ach_u,'displacement_ratio':ratio,'displacement_ratio_uncertainty':ratio_u,'joint_rotation_deg':rot,'joint_rotation_uncertainty_deg':rot_u,'hinge_radius_m':hr,'hinge_radius_uncertainty_m':hr_u,'unmeasurable':unm}


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'type': 'object', 'additionalProperties': False, 'required': ['engagement', 'not_decided_reason', 'pad_response', 'aperture_change_rad', 'commanded_displacement_m', 'commanded_displacement_uncertainty_m', 'achieved_displacement_m', 'achieved_displacement_uncertainty_m', 'displacement_ratio', 'displacement_ratio_uncertainty', 'joint_rotation_deg', 'joint_rotation_uncertainty_deg', 'hinge_radius_m', 'hinge_radius_uncertainty_m', 'unmeasurable'], 'properties': {'engagement': {'enum': ['engaged_on_part', 'one_pad_only', 'empty_closed', 'slipping', 'insufficient_evidence']}, 'not_decided_reason': {'enum': [None, 'no_motion_commanded', 'aperture_unavailable', 'contradictory_evidence', 'no_pad_closure']}, 'pad_response': {'type': 'object', 'required': ['left', 'right'], 'properties': {'left': {'enum': ['closed_limit', 'loaded', 'parked_open', 'released', 'reopened', 'unavailable']}, 'right': {'enum': ['closed_limit', 'loaded', 'parked_open', 'released', 'reopened', 'unavailable']}}}, 'aperture_change_rad': {'type': 'object', 'required': ['left', 'right'], 'properties': {'left': {'type': ['number', 'null']}, 'right': {'type': ['number', 'null']}}}, 'commanded_displacement_m': {'type': ['number', 'null']}, 'commanded_displacement_uncertainty_m': {'type': ['number', 'null']}, 'achieved_displacement_m': {'type': ['number', 'null']}, 'achieved_displacement_uncertainty_m': {'type': ['number', 'null']}, 'displacement_ratio': {'type': ['number', 'null']}, 'displacement_ratio_uncertainty': {'type': ['number', 'null']}, 'joint_rotation_deg': {'type': ['number', 'null']}, 'joint_rotation_uncertainty_deg': {'type': ['number', 'null']}, 'hinge_radius_m': {'type': ['number', 'null']}, 'hinge_radius_uncertainty_m': {'type': ['number', 'null']}, 'unmeasurable': {'type': 'object', 'required': ['aperture_change', 'commanded_displacement', 'achieved_displacement', 'displacement_ratio', 'joint_rotation', 'hinge_radius'], 'properties': {'aperture_change': {'enum': [None, 'aperture_unavailable']}, 'commanded_displacement': {'enum': [None, 'no_motion_command', 'command_outside_window', 'no_tcp_reference', 'reference_pose_after_command']}, 'achieved_displacement': {'enum': [None, 'single_tcp_sample', 'tcp_samples_missing', 'tcp_observations_unordered', 'order_unavailable']}, 'displacement_ratio': {'enum': [None, 'commanded_displacement_unmeasurable', 'achieved_displacement_unmeasurable', 'zero_commanded_displacement']}, 'joint_rotation': {'enum': [None, 'part_not_observed', 'single_part_observation', 'part_observations_unordered', 'order_unavailable']}, 'hinge_radius': {'enum': [None, 'rotation_unmeasurable', 'rotation_below_resolution']}}}}}, 'rejection': None}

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

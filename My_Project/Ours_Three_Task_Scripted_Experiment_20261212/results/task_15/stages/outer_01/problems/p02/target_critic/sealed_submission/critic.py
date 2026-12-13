import numpy as np
A=0.100;HT=0.005;SH=0.010;MS=6;DB=0.002;CR=0.050;PT=0.010;PMIN=0.030;PMAX=0.180;HZ=0.20;AC=0.98;J4=0.460
ORD=[('malformed_candidate','not_executable'),('approach_length_mismatch','not_executable'),('pregrasp_not_behind_grasp','not_executable'),('short_approach_ik_infeasible','not_executable'),('grasp_height_outside_extent','not_executable'),('grasp_width_exceeds_aperture','not_executable'),('no_contact_geometry','not_executable'),('object_points_unavailable','not_evaluated'),('insufficient_points_at_grasp_height','not_evaluated'),('closing_axis_not_horizontal','not_evaluated'),('ik_probe_unavailable','not_evaluated')]
def _g(o,k):
    if isinstance(o,dict):
        return o.get(k)
    return getattr(o,k,None)
def _v(x,n):
    try:
        a=np.asarray(x,dtype=float).ravel()
    except Exception:
        return None
    if a.size!=n or not np.all(np.isfinite(a)):
        return None
    return a
def _R(q):
    n=float(np.linalg.norm(q))
    if not np.isfinite(n) or n<1e-6:
        return None
    x,y,z,w=[float(t)/n for t in q]
    return np.array([[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],[2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],[2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]])
def _cloud(p):
    try:
        P=np.asarray(p,dtype=float)
    except Exception:
        return None
    if P.ndim!=2 or P.shape[1]!=3:
        return None
    P=P[np.all(np.isfinite(P),axis=1)]
    return P if P.shape[0]>=3 else None
def _cand(i,c,off,P):
    pre=_v(_g(c,'pregrasp_position'),3);g=_v(_g(c,'grasp_position'),3)
    pq=_v(_g(c,'pregrasp_quaternion_xyzw'),4);gq=_v(_g(c,'grasp_quaternion_xyzw'),4)
    mal=pre is None or g is None or pq is None or gq is None
    R=None
    if not mal:
        R=_R(gq)
        if R is None or _R(pq) is None:
            mal=True
    height=None;width=None;contact='not_evaluated';hr=None;wr=None;top=None;bottom=None
    if mal:
        hr='malformed_candidate';wr='malformed_candidate'
    elif P is None:
        hr='object_points_unavailable';wr=hr
    else:
        z=P[:,2];top=float(np.percentile(z,98));bottom=float(np.percentile(z,5))
        height=float(g[2]-top);cl=R[:,1];sl=P[np.abs(P[:,2]-g[2])<=SH]
        if sl.shape[0]<MS:
            wr='insufficient_points_at_grasp_height'
        elif abs(float(cl[2]))>HZ:
            wr='closing_axis_not_horizontal'
        else:
            s=(sl-g)@cl;width=float(s.max()-s.min())
            lft=[abs(float(v)) for v in s if v<=-DB];rgt=[float(v) for v in s if v>=DB]
            dl=min(lft) if lft else None;dr=min(rgt) if rgt else None
            a=dl is not None and dl<=CR;b=dr is not None and dr<=CR
            contact='bilateral' if (a and b) else ('unilateral' if (a or b) else 'none')
    probe=_g(c,'ik_probe')
    if mal:
        ss='infeasible';sr='malformed_candidate'
    else:
        d=pre-g;L=float(np.linalg.norm(d));cc=float(d@R[:,0])
        good=isinstance(off,float) and bool(np.isfinite(off))
        if L<PMIN or L>PMAX or (not good) or abs(L-off)>PT:
            ss='infeasible';sr='approach_length_mismatch'
        elif cc>-AC*L:
            ss='infeasible';sr='pregrasp_not_behind_grasp'
        elif probe=='not_found':
            ss='infeasible';sr='short_approach_ik_infeasible'
        elif probe=='found':
            ss='feasible';sr=None
        else:
            ss='not_evaluated';sr='ik_probe_unavailable'
    if mal:
        gs='not_executable';gr='malformed_candidate'
    elif P is None:
        gs='not_evaluated';gr='object_points_unavailable'
    elif top is not None and (g[2]>top+HT or g[2]<bottom-HT):
        gs='not_executable';gr='grasp_height_outside_extent'
    elif wr in ('insufficient_points_at_grasp_height','closing_axis_not_horizontal'):
        gs='not_evaluated';gr=wr
    elif width is not None and width>A:
        gs='not_executable';gr='grasp_width_exceeds_aperture'
    elif contact=='none':
        gs='not_executable';gr='no_contact_geometry'
    else:
        gs='executable';gr=None
    act={sr,gr,wr,hr};st='executable';rs=None
    for x,y in ORD:
        if x in act:
            st=y;rs=x;break
    return {'index':i,'status':st,'reason':rs,'short_approach':{'status':ss,'reason':sr},'goal':{'status':gs,'reason':gr},'grasp_height_relative_m':height,'width_at_grasp_height_m':width,'predicted_contact':contact,'unavailable_reason':{'grasp_height_relative_m':hr,'width_at_grasp_height_m':wr,'predicted_contact':wr}}
def classify_case(case,api):
    return {'evaluation_status':'quality','reason':'public candidate poses, segmented cloud and joint state determine every reported field'}
def expected_output(case,api):
    ins=_g(case,'inputs') or {}
    P=_cloud(_g(ins,'object_points'))
    try:
        off=float(_g(ins,'approach_offset_m'))
    except Exception:
        off=None
    cs=[_cand(i,c,off,P) for i,c in enumerate(_g(ins,'candidates') or [])]
    j=_v(_g(ins,'joint_positions'),20)
    if j is None:
        return {'candidates':cs,'joint4_position_m':None,'lift_headroom_m':None,'unavailable_reason':{'joint4_position_m':'joint_state_unavailable','lift_headroom_m':'joint_state_unavailable'}}
    j4=float(j[3])
    return {'candidates':cs,'joint4_position_m':j4,'lift_headroom_m':float(J4-j4),'unavailable_reason':{'joint4_position_m':None,'lift_headroom_m':None}}


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'additionalProperties': False, 'properties': {'candidates': {'items': {'additionalProperties': False, 'properties': {'goal': {'additionalProperties': False, 'properties': {'reason': {'enum': ['malformed_candidate', 'grasp_height_outside_extent', 'grasp_width_exceeds_aperture', 'no_contact_geometry', 'object_points_unavailable', 'insufficient_points_at_grasp_height', 'closing_axis_not_horizontal', None], 'type': ['string', 'null']}, 'status': {'enum': ['executable', 'not_executable', 'not_evaluated'], 'type': 'string'}}, 'required': ['status', 'reason'], 'type': 'object'}, 'grasp_height_relative_m': {'type': ['number', 'null']}, 'index': {'type': 'integer'}, 'predicted_contact': {'enum': ['bilateral', 'unilateral', 'none', 'not_evaluated'], 'type': 'string'}, 'reason': {'enum': ['malformed_candidate', 'approach_length_mismatch', 'pregrasp_not_behind_grasp', 'short_approach_ik_infeasible', 'grasp_height_outside_extent', 'grasp_width_exceeds_aperture', 'no_contact_geometry', 'object_points_unavailable', 'insufficient_points_at_grasp_height', 'closing_axis_not_horizontal', 'ik_probe_unavailable', None], 'type': ['string', 'null']}, 'short_approach': {'additionalProperties': False, 'properties': {'reason': {'enum': ['malformed_candidate', 'approach_length_mismatch', 'pregrasp_not_behind_grasp', 'short_approach_ik_infeasible', 'ik_probe_unavailable', None], 'type': ['string', 'null']}, 'status': {'enum': ['feasible', 'infeasible', 'not_evaluated'], 'type': 'string'}}, 'required': ['status', 'reason'], 'type': 'object'}, 'status': {'enum': ['executable', 'not_executable', 'not_evaluated'], 'type': 'string'}, 'unavailable_reason': {'additionalProperties': False, 'properties': {'grasp_height_relative_m': {'enum': ['malformed_candidate', 'object_points_unavailable', None], 'type': ['string', 'null']}, 'predicted_contact': {'enum': ['malformed_candidate', 'object_points_unavailable', 'insufficient_points_at_grasp_height', 'closing_axis_not_horizontal', None], 'type': ['string', 'null']}, 'width_at_grasp_height_m': {'enum': ['malformed_candidate', 'object_points_unavailable', 'insufficient_points_at_grasp_height', 'closing_axis_not_horizontal', None], 'type': ['string', 'null']}}, 'required': ['grasp_height_relative_m', 'width_at_grasp_height_m', 'predicted_contact'], 'type': 'object'}, 'width_at_grasp_height_m': {'type': ['number', 'null']}}, 'required': ['index', 'status', 'reason', 'short_approach', 'goal', 'grasp_height_relative_m', 'width_at_grasp_height_m', 'predicted_contact', 'unavailable_reason'], 'type': 'object'}, 'type': 'array'}, 'joint4_position_m': {'type': ['number', 'null']}, 'lift_headroom_m': {'type': ['number', 'null']}, 'unavailable_reason': {'additionalProperties': False, 'properties': {'joint4_position_m': {'enum': ['joint_state_unavailable', None], 'type': ['string', 'null']}, 'lift_headroom_m': {'enum': ['joint_state_unavailable', None], 'type': ['string', 'null']}}, 'required': ['joint4_position_m', 'lift_headroom_m'], 'type': 'object'}}, 'required': ['candidates', 'joint4_position_m', 'lift_headroom_m', 'unavailable_reason'], 'type': 'object'}, 'rejection': None}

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

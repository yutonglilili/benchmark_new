import math
import numpy as np

def classify_case(case,api):
    return {"evaluation_status":"quality","reason":"world-frame handle affordance from public points; an explicit measured rejection is a valid outcome"}

def _c(v):
    if v is None:return None
    a=np.asarray(v,dtype=float)
    if a.size==0:return np.zeros((0,3))
    a=a.reshape(-1,3)
    return a[np.all(np.isfinite(a),axis=1)]

def _nn(P):
    n=len(P)
    if n<2:return 0.0
    try:
        from scipy.spatial import cKDTree
        return float(np.median(cKDTree(P).query(P,k=2)[0][:,1]))
    except Exception:pass
    o=np.empty(n)
    for i in range(0,n,256):
        b=P[i:i+256];d=b[:,None,:]-P[None,:,:]
        e=np.sqrt(np.einsum("ijk,ijk->ij",d,d))
        e[np.arange(len(b)),np.arange(i,i+len(b))]=np.inf
        o[i:i+len(b)]=e.min(axis=1)
    return float(np.median(o))

def _eig(X):
    return np.linalg.eigh((X.T@X)/max(len(X)-1,1))

def expected_output(case,api):
    I=case.inputs
    P=_c(I.get("handle_points_m"));D=_c(I.get("door_points_m"))
    o={"decision":"reject","reject_reason":None,"handle_center_m":None,"handle_center_sigma_m":None,"bar_axis_unit":None,"bar_radius_m":None,"bar_radius_sigma_m":None,"required_pad_gap_m":None,"protrusion_m":None,"protrusion_sigma_m":None,"pinch_aperture_rad":None,"point_count":0,"unavailable_reason":{}}
    K=("handle_center_m","bar_axis_unit","bar_radius_m","required_pad_gap_m","protrusion_m","pinch_aperture_rad")
    def bad(r):
        o["reject_reason"]=r
        o["unavailable_reason"]=dict({k:r for k in K},pinch_aperture_rad="gripper_calibration_not_public")
        return o
    if P is None or len(P)==0:return bad("no_detection")
    n=len(P);o["point_count"]=int(n)
    if n<10:return bad("too_few_points")
    c=P.mean(axis=0);w,V=_eig(P-c)
    l0,l1,l2=[float(v) for v in w]
    if l1<=0 or l2/l1<2.0 or l0/l1<0.05:return bad("not_bar_like")
    a=np.array(V[:,2],float)
    if a[int(np.argmax(np.abs(a)))]<0:a=-a
    d=P-c;u=d-np.outer(d@a,a)
    r=float(np.max(np.sqrt(np.einsum("ij,ij->i",u,u))))
    pl=None;q=None
    if D is not None and len(D)>=50:
        m=D.mean(axis=0);wd,Vd=_eig(D-m)
        g0=max(float(wd[0]),0.0);g1=float(wd[1])
        if g1>0 and g0/g1<=0.05:
            v=np.array(Vd[:,0],float)
            if float(v@(c-m))<0:v=-v
            pl=(m,v,math.sqrt(g0))
    if pl is not None:
        q=float(np.max((P-pl[0])@pl[1]))
        if q<0.002:return bad("handle_not_protruding")
    s=_nn(P)
    o["decision"]="measure";o["handle_center_m"]=[float(x) for x in c]
    o["handle_center_sigma_m"]=[s/2.0]*3;o["bar_axis_unit"]=[float(x) for x in a]
    o["bar_radius_m"]=r;o["bar_radius_sigma_m"]=s/2.0;o["required_pad_gap_m"]=2.0*r
    if D is None:y="door_plane_missing"
    elif pl is None:y="door_plane_unresolved"
    elif abs(float(pl[1]@(c-pl[0])))<0.001:y="door_normal_ambiguous"
    elif q>0.08:y="door_plane_inconsistent"
    else:y=None
    if y is None:
        o["protrusion_m"]=q;o["protrusion_sigma_m"]=math.hypot(s/2.0,pl[2])
    o["unavailable_reason"]={"handle_center_m":None,"bar_axis_unit":None,"bar_radius_m":None,"required_pad_gap_m":None,"protrusion_m":y,"pinch_aperture_rad":"gripper_calibration_not_public"}
    return o


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'additionalProperties': False, 'properties': {'bar_axis_unit': {'items': {'type': 'number'}, 'maxItems': 3, 'minItems': 3, 'type': ['array', 'null']}, 'bar_radius_m': {'type': ['number', 'null']}, 'bar_radius_sigma_m': {'type': ['number', 'null']}, 'decision': {'enum': ['measure', 'reject']}, 'handle_center_m': {'items': {'type': 'number'}, 'maxItems': 3, 'minItems': 3, 'type': ['array', 'null']}, 'handle_center_sigma_m': {'items': {'type': 'number'}, 'maxItems': 3, 'minItems': 3, 'type': ['array', 'null']}, 'pinch_aperture_rad': {'type': ['number', 'null']}, 'point_count': {'type': 'integer'}, 'protrusion_m': {'type': ['number', 'null']}, 'protrusion_sigma_m': {'type': ['number', 'null']}, 'reject_reason': {'enum': ['no_detection', 'too_few_points', 'not_bar_like', 'handle_not_protruding', None]}, 'required_pad_gap_m': {'type': ['number', 'null']}, 'unavailable_reason': {'additionalProperties': False, 'properties': {'bar_axis_unit': {'enum': ['no_detection', 'too_few_points', 'not_bar_like', 'handle_not_protruding', None]}, 'bar_radius_m': {'enum': ['no_detection', 'too_few_points', 'not_bar_like', 'handle_not_protruding', None]}, 'handle_center_m': {'enum': ['no_detection', 'too_few_points', 'not_bar_like', 'handle_not_protruding', None]}, 'pinch_aperture_rad': {'enum': ['gripper_calibration_not_public', None]}, 'protrusion_m': {'enum': ['no_detection', 'too_few_points', 'not_bar_like', 'handle_not_protruding', 'door_plane_missing', 'door_plane_unresolved', 'door_normal_ambiguous', 'door_plane_inconsistent', None]}, 'required_pad_gap_m': {'enum': ['no_detection', 'too_few_points', 'not_bar_like', 'handle_not_protruding', None]}}, 'required': ['handle_center_m', 'bar_axis_unit', 'bar_radius_m', 'required_pad_gap_m', 'protrusion_m', 'pinch_aperture_rad'], 'type': 'object'}}, 'required': ['decision', 'reject_reason', 'handle_center_m', 'handle_center_sigma_m', 'bar_axis_unit', 'bar_radius_m', 'bar_radius_sigma_m', 'required_pad_gap_m', 'protrusion_m', 'protrusion_sigma_m', 'pinch_aperture_rad', 'point_count', 'unavailable_reason'], 'type': 'object'}, 'rejection': None}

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

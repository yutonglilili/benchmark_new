import math

OPEN_LIMIT=0.0435
CLOSED_TOL=0.0015
OPEN_DEADBAND=0.0015
AP_MIN=-1e-6
AP_MAX=0.05
AP_SIG=math.sqrt(2.0)*1e-4
TCP_SIG=math.hypot(0.002,0.002)
CHORD_SIG=math.hypot(0.005,0.005)
YAW_SIG=1.5
TILT_W=0.25
HINGE_MIN_ROT=5.0
HINGE_MIN_CHORD=0.001
EFFECT_MIN=1.0

NUM_FIELDS=[('aperture_change_rad/left',1e-06,1e-09),
            ('aperture_change_rad/right',1e-06,1e-09),
            ('aperture_change_uncertainty_rad/left',1e-06,1e-09),
            ('aperture_change_uncertainty_rad/right',1e-06,1e-09),
            ('commanded_displacement_m',1e-06,1e-09),
            ('commanded_displacement_uncertainty_m',1e-06,1e-09),
            ('achieved_displacement_m',1e-06,1e-09),
            ('achieved_displacement_uncertainty_m',1e-06,1e-09),
            ('displacement_ratio',1e-06,1e-09),
            ('displacement_ratio_uncertainty',0.0,0.001),
            ('joint_rotation_deg',1e-06,1e-09),
            ('joint_rotation_uncertainty_deg',1e-06,1e-09),
            ('hinge_radius_m',1e-06,1e-09),
            ('hinge_radius_uncertainty_m',0.0,0.005)]

STR_FIELDS=['engagement','not_decided_reason',
            'unavailable_reason/aperture_change_rad',
            'unavailable_reason/commanded_displacement_m',
            'unavailable_reason/achieved_displacement_m',
            'unavailable_reason/displacement_ratio',
            'unavailable_reason/joint_rotation_deg',
            'unavailable_reason/hinge_radius_m']


def _num(v):
    try:
        x=float(v)
    except (TypeError,ValueError):
        return None
    return x if math.isfinite(x) else None


def _vec(v,n):
    if v is None or isinstance(v,str):
        return None
    try:
        if len(v)!=n:
            return None
    except TypeError:
        return None
    out=[]
    for i in range(n):
        x=_num(v[i])
        if x is None:
            return None
        out.append(x)
    return out


def _dist(a,b):
    return math.sqrt((b[0]-a[0])**2+(b[1]-a[1])**2+(b[2]-a[2])**2)


def _cmd(obj):
    if not isinstance(obj,dict):
        return None
    pos=_vec(obj.get('target_position_world'),3)
    if pos is None:
        return None
    return {'gap':_num(obj.get('gap_public_calls')),'pos':pos}


def _pose(obj):
    if not isinstance(obj,dict):
        return None
    pos=_vec(obj.get('position_world'),3)
    quat=_vec(obj.get('quaternion_xyzw'),4)
    if pos is None or quat is None:
        return None
    return {'gap':_num(obj.get('gap_public_calls')),'pos':pos}


def _part(obj):
    if not isinstance(obj,dict):
        return None
    return {'gap':_num(obj.get('gap_public_calls')),
            'quat':_vec(obj.get('quaternion_wxyz'),4),
            'handle':_vec(obj.get('handle_point_world'),3)}


def _state(a):
    if a<=CLOSED_TOL:
        return 'CLOSED'
    if a>=OPEN_LIMIT-OPEN_DEADBAND:
        return 'OPEN'
    return 'LOADED'


def _yaw(q):
    n=math.sqrt(q[0]*q[0]+q[1]*q[1]+q[2]*q[2]+q[3]*q[3])
    if not math.isfinite(n) or n<=0.0:
        return None
    w,x,y,z=q[0]/n,q[1]/n,q[2]/n,q[3]/n
    return math.atan2(2.0*(w*z+x*y),1.0-2.0*(y*y+z*z))


def _quat_angle_deg(qa,qb):
    na=math.sqrt(sum(c*c for c in qa))
    nb=math.sqrt(sum(c*c for c in qb))
    if na<=0.0 or nb<=0.0:
        return None
    dot=sum(qa[i]*qb[i] for i in range(4))/(na*nb)
    return math.degrees(2.0*math.acos(min(1.0,abs(dot))))


def _wrap_deg(a):
    r=(a+180.0)%360.0-180.0
    if r<=-180.0:
        r=180.0
    return r


def _grade(start,end,sgap,cmd):
    if start is None or end is None:
        return 'insufficient_evidence','aperture_unavailable'
    if any(v<AP_MIN or v>AP_MAX for v in start+end):
        return 'insufficient_evidence','contradictory_evidence'
    if sgap is None:
        return 'insufficient_evidence','window_order_unavailable'
    if sgap<=0.0:
        return 'insufficient_evidence','contradictory_evidence'
    if cmd is None:
        return 'insufficient_evidence','no_motion_commanded'
    if cmd['gap'] is None:
        return 'insufficient_evidence','window_order_unavailable'
    if cmd['gap']>sgap:
        return 'insufficient_evidence','no_motion_commanded'
    se=[_state(v) for v in start]
    ee=[_state(v) for v in end]
    if ee[0]=='OPEN' and ee[1]=='OPEN':
        if se[0]=='LOADED' or se[1]=='LOADED':
            return 'slipping',None
        return 'insufficient_evidence','no_closure_commanded'
    if (se[0]=='LOADED' and ee[0]!='LOADED') or (se[1]=='LOADED' and ee[1]!='LOADED'):
        return 'slipping',None
    if ee[0]=='CLOSED' and ee[1]=='CLOSED':
        return 'empty_closed',None
    if ee[0]=='LOADED' and ee[1]=='LOADED':
        return 'engaged_on_part',None
    if (ee[0]=='LOADED')!=(ee[1]=='LOADED'):
        return 'one_pad_only',None
    return 'insufficient_evidence','contradictory_evidence'


def _change(start,end):
    ch={'left':None,'right':None}
    un={'left':None,'right':None}
    if start is None or end is None:
        return ch,un,'aperture_unavailable'
    if any(v<AP_MIN or v>AP_MAX for v in start+end):
        return ch,un,'aperture_out_of_range'
    for i,k in enumerate(('left','right')):
        ch[k]=end[i]-start[i]
        un[k]=AP_SIG
    return ch,un,None


def _commanded(cmd,ref,sgap):
    if cmd is None:
        return None,None,'no_motion_command'
    if ref is None:
        return None,None,'no_measured_tcp_pose'
    if cmd['gap'] is None or ref['gap'] is None or sgap is None:
        return None,None,'pose_order_unavailable'
    if cmd['gap']<0.0 or cmd['gap']>sgap or ref['gap']<0.0 or ref['gap']>sgap:
        return None,None,'sample_outside_window'
    if ref['gap']<cmd['gap']:
        return None,None,'tcp_pose_after_command'
    return _dist(ref['pos'],cmd['pos']),TCP_SIG,None


def _achieved(cmd,ref,end):
    if ref is None:
        return None,None,'no_measured_tcp_pose'
    if end is None:
        return None,None,'no_end_tcp_pose'
    if ref['gap'] is None or end['gap'] is None or cmd is None or cmd['gap'] is None:
        return None,None,'pose_order_unavailable'
    if not (end['gap']<ref['gap']):
        return None,None,'tcp_samples_not_ordered'
    if not (end['gap']<=cmd['gap']<=ref['gap']):
        return None,None,'command_outside_tcp_interval'
    return _dist(ref['pos'],end['pos']),TCP_SIG,None


def _ratio(ach,cval):
    if cval is None:
        return None,None,'commanded_displacement_unavailable'
    if ach is None:
        return None,None,'achieved_displacement_unavailable'
    if cval<=0.0:
        return None,None,'zero_commanded_displacement'
    sig=math.sqrt((TCP_SIG/cval)**2+(ach*TCP_SIG/(cval*cval))**2)
    return ach/cval,sig,None


def _rotation(pa,pb):
    if pa is None and pb is None:
        return None,None,'part_not_observable'
    if pa is None or pb is None:
        return None,None,'single_part_observation'
    if pa['gap'] is None or pb['gap'] is None or not (pa['gap']>pb['gap']):
        return None,None,'part_observations_not_ordered'
    y0=_yaw(pa['quat']) if pa['quat'] is not None else None
    y1=_yaw(pb['quat']) if pb['quat'] is not None else None
    if y0 is None or y1 is None:
        return None,None,'part_orientation_unavailable'
    rot=_wrap_deg(math.degrees(y1-y0))
    tilt=_quat_angle_deg(pb['quat'],pa['quat'])
    leak=max(0.0,(0.0 if tilt is None else tilt)-abs(rot))
    sig=math.sqrt((math.sqrt(2.0)*YAW_SIG)**2+(TILT_W*leak)**2)
    return rot,sig,None


def _hinge(pa,pb,rot,rots,rotr):
    if rot is None:
        return None,None,rotr
    if pa['handle'] is None or pb['handle'] is None:
        return None,None,'no_tracked_material_point'
    if abs(rot)<HINGE_MIN_ROT:
        return None,None,'rotation_below_resolution'
    chord=_dist(pa['handle'],pb['handle'])
    if chord<HINGE_MIN_CHORD:
        return None,None,'tracked_point_inconsistent'
    th=math.radians(abs(rot))
    st=math.radians(rots)
    sh=math.sin(th/2.0)
    cth=math.cos(th/2.0)
    r=chord/(2.0*sh)
    dc=1.0/(2.0*sh)
    dt=-chord*cth/(4.0*sh*sh)
    sig=math.sqrt((dc*CHORD_SIG)**2+(dt*st)**2)
    return r,sig,None


def _reference(inp):
    if not isinstance(inp,dict):
        inp={}
    start=_vec(inp.get('aperture_start_rad'),2)
    end=_vec(inp.get('aperture_end_rad'),2)
    sgap=_num(inp.get('aperture_start_gap'))
    cmd=_cmd(inp.get('motion_command'))
    ref=_pose(inp.get('tcp_reference'))
    tend=_pose(inp.get('tcp_end'))
    pa=_part(inp.get('part_start'))
    pb=_part(inp.get('part_end'))
    eng,nd=_grade(start,end,sgap,cmd)
    ch,chu,chr_e=_change(start,end)
    cm,cms,cmr_e=_commanded(cmd,ref,sgap)
    ac,acs,acr_e=_achieved(cmd,ref,tend)
    ra,ras,rar_e=_ratio(ac,cm)
    rot,rots,rotr_e=_rotation(pa,pb)
    hr,hrs,hrr_e=_hinge(pa,pb,rot,rots,rotr_e)
    return {'engagement':eng,
            'not_decided_reason':nd,
            'aperture_change_rad':ch,
            'aperture_change_uncertainty_rad':chu,
            'commanded_displacement_m':cm,
            'commanded_displacement_uncertainty_m':cms,
            'achieved_displacement_m':ac,
            'achieved_displacement_uncertainty_m':acs,
            'displacement_ratio':ra,
            'displacement_ratio_uncertainty':ras,
            'joint_rotation_deg':rot,
            'joint_rotation_uncertainty_deg':rots,
            'hinge_radius_m':hr,
            'hinge_radius_uncertainty_m':hrs,
            'unavailable_reason':{'aperture_change_rad':chr_e,
                                  'commanded_displacement_m':cmr_e,
                                  'achieved_displacement_m':acr_e,
                                  'displacement_ratio':rar_e,
                                  'joint_rotation_deg':rotr_e,
                                  'hinge_radius_m':hrr_e}}


def _get(obj,path):
    cur=obj
    for key in path.split('/'):
        if not isinstance(cur,dict) or key not in cur:
            return None
        cur=cur[key]
    return cur


def _matches(a,b,atol,rtol):
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    x=_num(a)
    y=_num(b)
    if x is None or y is None:
        return False
    return abs(x-y)<=atol+rtol*abs(y)


def _mismatches(output,ref):
    if not isinstance(output,dict):
        return ['output']
    bad=[]
    for path,atol,rtol in NUM_FIELDS:
        if not _matches(_get(output,path),_get(ref,path),atol,rtol):
            bad.append(path)
    for path in STR_FIELDS:
        if _get(output,path)!=_get(ref,path):
            bad.append(path)
    return bad


def classify_case(case, api):
    return {'evaluation_status':'quality',
            'reason':'one short public window: decided per-pad grade plus per-quantity measured-or-named-unavailable evidence'}


def evaluate(output, case, api):
    ref=_reference(case.inputs)
    bad=_mismatches(output,ref)
    score=0.0 if bad else 1.0
    return {'score':score,'measurements':{'agreement':score}}


def check_effect(event, api):
    subject=event.subjects[0]
    ref=_reference(subject.inputs)
    bad=_mismatches(subject.output,ref)
    score=0.0 if bad else 1.0
    try:
        floor=float(api.parameters['effect_min_quality'])
    except Exception:
        floor=EFFECT_MIN
    status='pass' if (not bad and score>=floor) else 'fail'
    if bad:
        reason='independent mismatch: '+','.join(bad[:8])
    else:
        reason='every grade, measurement, uncertainty and unavailability reason agrees with the independent window rule'
    return {'status':status,'measurements':{'agreement':score},'reason':reason}

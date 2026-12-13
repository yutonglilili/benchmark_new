import math
_A=0.3490658503988659
def _n(v):
    if isinstance(v,bool) or not isinstance(v,(int,float)): return False
    try: return math.isfinite(float(v))
    except Exception: return False
def _v(v,k):
    if not isinstance(v,(list,tuple)) or len(v)!=k or not all(_n(x) for x in v): return None
    return [float(x) for x in v]
def _d(a,b): return a[0]*b[0]+a[1]*b[1]+a[2]*b[2]
def _c(a,b): return [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]]
def _m(a): return math.sqrt(_d(a,a))
def _s(a,b): return [a[0]-b[0],a[1]-b[1],a[2]-b[2]]
def _q(v):
    q=_v(v,4)
    if q is None: return None
    x,y,z,w=q
    n=math.hypot(math.hypot(x,y),math.hypot(z,w))
    if not math.isfinite(n) or n==0.0: return None
    x,y,z,w=x/n,y/n,z/n,w/n
    R=[[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],[2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],[2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]]
    return [R[0][1],R[1][1],R[2][1]]
def _p(s):
    if not isinstance(s,dict): return None
    p=_v(s.get('tcp_position_m'),3)
    g=_q(s.get('tcp_quaternion_xyzw'))
    return None if p is None or g is None else (p,g)
def _b(s):
    if not isinstance(s,dict): return None
    b=s.get('bar_observation')
    if not isinstance(b,dict): return None
    c=_v(b.get('center_m'),3)
    a=_v(b.get('axis_unit'),3)
    r=b.get('radius_m')
    if c is None or a is None or not _n(r): return None
    r=float(r)
    if r<0.001 or r>0.06: return None
    an=_m(a)
    if not math.isfinite(an) or an==0.0: return None
    return {'c':c,'a':[a[0]/an,a[1]/an,a[2]/an],'r':r,'t':b.get('track_id'),'raw':b}
def _g(s):
    p=_p(s)
    if p is None: return None,None,None,'tcp_pose_missing'
    b=_b(s)
    if b is None: return None,p,None,'bar_geometry_missing'
    o=_s(b['c'],p[0])
    lat=abs(_d(o,p[1]))
    idx=lat/b['r']
    along=_d(o,b['a'])
    rad=_m(_s(o,[b['a'][0]*along,b['a'][1]*along,b['a'][2]*along]))
    ang=math.atan2(_m(_c(b['a'],p[1])),abs(_d(b['a'],p[1])))
    return {'lat':lat,'idx':idx,'rad':rad,'ax':abs(along),'ang':ang},p,b,None
def _cl(pl):
    return float(pl.get('closed_rad')) if isinstance(pl,dict) and _n(pl.get('closed_rad')) else 0.0
def _tol(pl):
    r=pl.get('aperture_resolution_rad') if isinstance(pl,dict) else None
    return max(0.001,float(r)) if _n(r) else 0.001
def _ap(s,k,c):
    v=s.get(k) if isinstance(s,dict) else None
    return float(v)-c if _n(v) else None
def _cal(i):
    c=i.get('pad_gap_calibration_m_per_rad')
    if not isinstance(c,dict) or not _n(c.get('pad_a')) or not _n(c.get('pad_b')): return None
    return (float(c.get('pad_a')),float(c.get('pad_b')))
def _esc(i,c):
    s=i.get('sampled') if isinstance(i.get('sampled'),dict) else {}
    aa=_ap(s,'pad_a_angle_rad',c); bb=_ap(s,'pad_b_angle_rad',c)
    if aa is None or bb is None: return None,'finger_telemetry_missing'
    p=_p(s)
    if p is None: return None,'tcp_pose_missing'
    b=_b(s)
    if b is None: return None,'bar_geometry_missing'
    cal=_cal(i)
    if cal is None: return None,'pad_gap_calibration_missing'
    o=_s(b['c'],p[0])
    return 0.5*min(aa*cal[0],bb*cal[1])-abs(_d(o,p[1]))-b['r'],None
def _pc(i,k,c):
    s=i.get('sampled') if isinstance(i.get('sampled'),dict) else {}
    cur=s.get(k)
    if not _n(cur): return None,'finger_telemetry_missing'
    p=i.get('previous')
    if not isinstance(p,dict) or k not in p: return None,'previous_sample_missing'
    pv=p.get(k)
    if not _n(pv): return None,'previous_finger_telemetry_missing'
    return (float(cur)-c)-(float(pv)-c),None
def _slip(i):
    s=i.get('sampled') if isinstance(i.get('sampled'),dict) else {}
    p=_p(s)
    if p is None: return None,'tcp_pose_missing'
    b=_b(s)
    if b is None: return None,'bar_geometry_missing'
    pr=i.get('previous')
    if not isinstance(pr,dict) or 'bar_observation' not in pr or 'tcp_position_m' not in pr: return None,'previous_sample_missing'
    pb=pr.get('bar_observation')
    if not isinstance(pb,dict): return None,'previous_bar_observation_missing'
    pc=_v(pb.get('center_m'),3); rr=pb.get('radius_m')
    if pc is None or not _n(rr): return None,'previous_bar_observation_missing'
    pp=_v(pr.get('tcp_position_m'),3)
    if pp is None: return None,'previous_tcp_pose_missing'
    if b['t'] is None or pb.get('track_id') is None or b['t']!=pb.get('track_id'): return None,'bar_correspondence_unavailable'
    rr=float(rr)
    if rr<=0.0 or b['r']<=0.0: return None,'bar_correspondence_unavailable'
    if max(b['r'],rr)/min(b['r'],rr)>1.5: return None,'bar_correspondence_unavailable'
    return _m(_s(_s(b['c'],p[0]),_s(pc,pp))),None
def _age(s):
    if not isinstance(s,dict): s={}
    b=s.get('bar_observation')
    if not isinstance(b,dict): return None,'bar_geometry_missing'
    ts=s.get('timestamp_s')
    if not _n(ts): return None,'timestamp_missing'
    ot=b.get('observed_at_s')
    if not _n(ot): return None,'bar_observation_time_missing'
    return float(ts)-float(ot),None
def _pa(pr,c):
    if not isinstance(pr,dict) or 'pad_a_angle_rad' not in pr or 'pad_b_angle_rad' not in pr: return None
    a=pr.get('pad_a_angle_rad'); b=pr.get('pad_b_angle_rad')
    return (float(a)-c,float(b)-c) if _n(a) and _n(b) else None
def _class(i,g,p,b,ea,eb,tol,esc,ca,cb,c):
    s=i.get('sampled') if isinstance(i.get('sampled'),dict) else {}
    rows=[]
    if not _n(s.get('pad_a_angle_rad')) or not _n(s.get('pad_b_angle_rad')): rows.append((1,'unknown','finger_telemetry_missing','none'))
    if p is None: rows.append((2,'unknown','tcp_pose_missing','none'))
    if b is None or g is None: rows.append((3,'unknown','bar_geometry_missing','none'))
    if g is not None:
        if g['ang']<_A: rows.append((4,'unknown','bar_axis_along_gap_axis','none'))
        if esc is not None and esc<0.0: rows.append((5,'escaped','calibrated_margin_negative','geometry_inferred'))
        if g['idx']>=1.0: rows.append((6,'escaped','closing_axis_misses_bar','geometry_inferred'))
    if ea is not None and eb is not None and ea<=tol and eb<=tol:
        pv=_pa(i.get('previous'),c)
        if pv is not None and pv[0]>tol and pv[1]>tol: rows.append((7,'escaped','pads_bottomed_after_open','aperture_inferred'))
        else: rows.append((8,'unknown','closed_without_prior_straddle_evidence','none'))
    if g is not None and g['idx']>=0.5: rows.append((9,'sliding','warn_off_centre_between_pads','geometry_inferred'))
    pa=s.get('pad_a_contact'); pb=s.get('pad_b_contact')
    if pa is True and pb is True: rows.append((10,'engaged','bilateral_contact_measured','measured_contact'))
    if (pa is True and pb is False) or (pa is False and pb is True): rows.append((11,'sliding','one_pad_contact_measured','measured_contact'))
    if g is not None and ((ca is not None and ca<=-0.0005) or (cb is not None and cb<=-0.0005)) and g['idx']>=0.25: rows.append((12,'sliding','warn_closing_on_bar_edge','geometry_inferred'))
    rows.append((13,'engaged','closing_axis_inside_bar_material','geometry_inferred'))
    rows.sort(key=lambda r:r[0])
    _,st,cr,ba=rows[0]
    return st,cr,ba
def run(inputs):
    if not isinstance(inputs,dict): inputs={}
    if not isinstance(inputs.get('sampled'),dict):
        inputs=dict(inputs); inputs['sampled']={}
    s=inputs['sampled']; pl=inputs.get('pad_limits_rad')
    c=_cl(pl); tol=_tol(pl)
    g,p,b,gr=_g(s)
    if g is None:
        lat=idx=rad=ax=ang=None; lr=ir=rr=ar=grr=gr
    else:
        lat=g['lat']; idx=g['idx']; rad=g['rad']; ax=g['ax']; ang=g['ang']; lr=ir=rr=ar=grr=None
    ea=_ap(s,'pad_a_angle_rad',c); eb=_ap(s,'pad_b_angle_rad',c)
    esc,er=_esc(inputs,c)
    sl,sr=_slip(inputs)
    age,agr=_age(s)
    ca,car=_pc(inputs,'pad_a_angle_rad',c)
    cb,cbr=_pc(inputs,'pad_b_angle_rad',c)
    cmd=inputs.get('commanded_aperture_rad')
    if _n(cmd): cv=float(cmd); cmr=None
    else: cv=None; cmr='commanded_aperture_missing'
    st,cr,ba=_class(inputs,g,p,b,ea,eb,tol,esc,ca,cb,c)
    return {'retention_state':st,'classification_reason':cr,'basis':ba,'lateral_offset_m':lat,'lateral_offset_index':idx,'lateral_offset_index_sigma':None,'radial_offset_m':rad,'axial_offset_m':ax,'bar_axis_gap_angle_rad':ang,'escape_margin_m':esc,'bar_slip_m':sl,'bar_sample_age_s':age,'pad_a_aperture_change_rad':ca,'pad_b_aperture_change_rad':cb,'commanded_aperture_rad':cv,'unavailable_reason':{'lateral_offset_m':lr,'lateral_offset_index':ir,'lateral_offset_index_sigma':'bar_observation_uncertainty_unavailable','radial_offset_m':rr,'axial_offset_m':ar,'bar_axis_gap_angle_rad':grr,'escape_margin_m':er,'bar_slip_m':sr,'bar_sample_age_s':agr,'pad_a_aperture_change_rad':car,'pad_b_aperture_change_rad':cbr,'commanded_aperture_rad':cmr}}

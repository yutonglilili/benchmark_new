import math

def _g(o,k,d=None):
    if isinstance(o,dict):
        return o.get(k,d)
    try:
        return o[k]
    except Exception:
        return getattr(o,k,d)

def _num(v):
    if isinstance(v,bool) or v is None:
        return None
    if isinstance(v,(int,float)):
        f=float(v)
        if math.isfinite(f):
            return f
    return None

def _wrap(a):
    return (a+math.pi)%(2.0*math.pi)-math.pi

def _qn(q):
    n=0.0
    for c in q:
        n+=float(c)*float(c)
    n=math.sqrt(n)
    if not math.isfinite(n) or n<=1e-12:
        return None
    return tuple(float(c)/n for c in q)

def _qm(a,b):
    aw,ax,ay,az=a
    bw,bx,by,bz=b
    return (aw*bw-ax*bx-ay*by-az*bz,aw*bx+ax*bw+ay*bz-az*by,aw*by-ax*bz+ay*bw+az*bx,aw*bz+ax*by-ay*bx+az*bw)

def _qa(a,b):
    s=0.0
    for x,y in zip(a,b):
        s+=x*y
    return 2.0*math.acos(min(1.0,abs(s)))

def _rot(q,v):
    w,x,y,z=q
    tx=y*v[2]-z*v[1]
    ty=z*v[0]-x*v[2]
    tz=x*v[1]-y*v[0]
    ux=y*tz-z*ty
    uy=z*tx-x*tz
    uz=x*ty-y*tx
    return (v[0]+2.0*w*tx+2.0*ux,v[1]+2.0*w*ty+2.0*uy,v[2]+2.0*w*tz+2.0*uz)

def _rs(d,*names):
    for n in names:
        if n in d:
            return d[n]
    return None

def _geom(inputs,f,l,d):
    bp=_g(inputs,'base_pose') or {}
    bx=float(_g(bp,'x_m',0.0))
    by=float(_g(bp,'y_m',0.0))
    bz=float(_g(bp,'z_m',0.0))
    byaw=float(_g(bp,'yaw_rad',0.0))
    c=math.cos(byaw)
    s=math.sin(byaw)
    x=bx+c*f-s*l
    y=by+s*f+c*l
    yaw=_wrap(byaw+d)
    st=_g(inputs,'seat_target') or {}
    p=[float(v) for v in (_g(st,'position_m') or [0.0,0.0,0.0])]
    q=_qn(_g(st,'quaternion_wxyz') or [1.0,0.0,0.0,0.0])
    if q is None:
        q=(1.0,0.0,0.0,0.0)
    dx=p[0]-x
    dy=p[1]-y
    dz=p[2]-bz
    ca=math.cos(yaw)
    sa=math.sin(yaw)
    px=ca*dx+sa*dy
    py=-sa*dx+ca*dy
    dist=math.sqrt(px*px+py*py+dz*dz)
    aw=_rot(q,(1.0,0.0,0.0))
    ax=ca*aw[0]+sa*aw[1]
    ay=-sa*aw[0]+ca*aw[1]
    hd=0.0 if math.hypot(ax,ay)<1e-9 else _wrap(math.atan2(ay,ax))
    qy=(math.cos(0.5*yaw),0.0,0.0,math.sin(0.5*yaw))
    qr=_qm((qy[0],-qy[1],-qy[2],-qy[3]),q)
    return (x,y,bz,yaw),(px,py,dz),dist,hd,(qr[1],qr[2],qr[3],qr[0])

def _measure(output,inputs,params):
    meas={}
    for k in ('missing_offsets','geometry_error_m','geometry_error_rad','evidence_defects','unavailable_defects','ranking_defects','count_defects','verdict_defects'):
        meas[k]=0.0
    meas['defect_total']=1.0
    tm=float(_g(params,'geo_tol_m',1e-3))
    tr=float(_g(params,'geo_tol_rad',1e-3))
    to=float(_g(params,'offset_tol',1e-6))
    tj=float(_g(params,'joint4_tol',1e-6))
    pls=_g(output,'placements')
    if not isinstance(pls,list) or len(pls)==0:
        return 0.0,meas
    bnd=_g(inputs,'permitted_offsets') or {}
    F=max(abs(float(v)) for v in (_g(bnd,'forward_m') or [0.0]))
    L=max(abs(float(v)) for v in (_g(bnd,'lateral_m') or [0.0]))
    Y=max(abs(float(v)) for v in (_g(bnd,'delta_yaw_rad') or [0.0]))
    req=[(0.0,0.0,0.0),(F,0.0,0.0),(-F,0.0,0.0),(0.0,L,0.0),(0.0,-L,0.0),(0.0,0.0,Y),(0.0,0.0,-Y)]
    rec=_g(inputs,'recorded_seat_attempt')
    rout=None
    rj4=None
    if isinstance(rec,dict):
        rout=_g(rec,'outcome')
        rj4=_num(_g(rec,'joint4_m'))
        if rout not in ('solution_found','request_raised'):
            rec=None
            rout=None
    items=[]
    for pl in pls:
        off=_g(pl,'offset')
        f=_num(_g(off,'forward_m'))
        l=_num(_g(off,'lateral_m'))
        d=_num(_g(off,'delta_yaw_rad'))
        if f is None or l is None or d is None:
            meas['missing_offsets']+=1.0
            continue
        items.append((f,l,d,pl))
    matched=[]
    for rf,rl,rd in req:
        hits=[]
        for i in range(len(items)):
            it=items[i]
            if abs(it[0]-rf)<=to and abs(it[1]-rl)<=to and abs(it[2]-rd)<=to:
                hits.append(i)
        if len(hits)!=1:
            meas['missing_offsets']+=1.0
        if hits:
            matched.append((hits[0],rf,rl,rd))
    for i,rf,rl,rd in matched:
        pl=items[i][3]
        bp=_g(pl,'base_pose') or {}
        tb=_g(pl,'target_in_base_frame') or {}
        reasons=_g(pl,'unavailable_reason')
        if not isinstance(reasons,dict):
            reasons={}
        eb,ep,ed,eh,eq=_geom(inputs,rf,rl,rd)
        em=0.0
        er=0.0
        for key,ev in (('x_m',eb[0]),('y_m',eb[1]),('z_m',eb[2])):
            v=_num(_g(bp,key))
            em=max(em,1e9 if v is None else abs(v-ev))
        v=_num(_g(bp,'yaw_rad'))
        er=max(er,1e9 if v is None else abs(_wrap(v-eb[3])))
        tp=_g(tb,'position_m')
        if isinstance(tp,list) and len(tp)==3:
            for j in range(3):
                v=_num(tp[j])
                em=max(em,1e9 if v is None else abs(v-ep[j]))
        else:
            em=max(em,1e9)
        v=_num(_g(tb,'distance_m'))
        em=max(em,1e9 if v is None else abs(v-ed))
        v=_num(_g(tb,'heading_error_rad'))
        er=max(er,1e9 if v is None else abs(_wrap(v-eh)))
        vq=_g(tb,'quaternion_xyzw')
        if isinstance(vq,list) and len(vq)==4:
            q=_qn(vq)
            er=max(er,1e9 if q is None else _qa(q,eq))
        else:
            er=max(er,1e9)
        meas['geometry_error_m']=max(meas['geometry_error_m'],em)
        meas['geometry_error_rad']=max(meas['geometry_error_rad'],er)
        isrec=rec is not None and abs(rf)<=to and abs(rl)<=to and abs(rd)<=to
        if rec is None:
            exp='unverified'
        elif isrec:
            exp='verified' if rout=='solution_found' else 'refuted'
        else:
            exp='unverified'
        if _g(pl,'reach_state')!=exp:
            meas['evidence_defects']+=1.0
        if rec is None:
            base='no_recorded_seat_attempt'
        elif isrec:
            base=None
        else:
            base='no_base_to_tcp_coupling'
        pres=base if base is not None else 'no_recorded_residual'
        if base is not None:
            jres=base
        elif rout=='solution_found':
            jres=None
        else:
            jres='no_recorded_solution'
        sr=_g(pl,'seat_residual')
        if not isinstance(sr,dict):
            sr={}
        v=_num(_g(sr,'position_m'))
        if v is not None or _rs(reasons,'seat_residual_position_m','seat_residual_position')!=pres:
            meas['unavailable_defects']+=1.0
        v=_num(_g(sr,'orientation_rad'))
        if v is not None or _rs(reasons,'seat_residual_orientation_rad','seat_residual_orientation')!=pres:
            meas['unavailable_defects']+=1.0
        v=_num(_g(pl,'predicted_joint4_m'))
        if jres is None:
            if v is None or rj4 is None or abs(v-rj4)>tj or _rs(reasons,'predicted_joint4_m','predicted_joint4','joint4_m','predicted_joint4_m_reason') is not None:
                meas['unavailable_defects']+=1.0
        elif v is not None or _rs(reasons,'predicted_joint4_m','predicted_joint4','joint4_m','predicted_joint4_m_reason')!=jres:
            meas['unavailable_defects']+=1.0
        cl=_g(pl,'clearance')
        if not isinstance(cl,dict):
            cl={}
        if _num(_g(cl,'predicted_m')) is not None or _g(cl,'state')!='unmeasured' or _rs(reasons,'predicted_clearance_m','predicted_clearance','clearance_m')!='no_chassis_footprint_model':
            meas['unavailable_defects']+=1.0
    keys=[]
    for it in items:
        f=it[0]
        l=it[1]
        d=it[2]
        g=_geom(inputs,f,l,d)
        if rec is not None and abs(f)<=to and abs(l)<=to and abs(d)<=to:
            rank=0 if rout=='solution_found' else 2
        else:
            rank=1
        keys.append((float(rank),g[2],abs(f)+abs(l),abs(d),f,l,d))
    for a,b in zip(keys,keys[1:]):
        bad=False
        for j in range(len(a)):
            if b[j]<a[j]-1e-9:
                bad=True
                break
            if b[j]>a[j]+1e-9:
                break
        if bad:
            meas['ranking_defects']+=1.0
    if rec is None:
        ev='no_verified_placement_within_bounds_unmeasured'
    elif rout=='solution_found':
        ev='verified_at_current_placement'
    else:
        ev='no_verified_placement_within_bounds_current_refuted'
    if _g(output,'verdict')!=ev:
        meas['verdict_defects']+=1.0
    nv=0
    for it in items:
        if _g(it[3],'reach_state')=='verified':
            nv+=1
    vc=_g(output,'verified_placement_count')
    if isinstance(vc,bool) or not isinstance(vc,int) or vc!=nv:
        meas['count_defects']+=1.0
    total=0.0
    for k in ('missing_offsets','evidence_defects','unavailable_defects','ranking_defects','count_defects','verdict_defects'):
        total+=meas[k]
    if meas['geometry_error_m']>tm:
        total+=1.0
    if meas['geometry_error_rad']>tr:
        total+=1.0
    meas['defect_total']=float(total)
    if total==0.0:
        return 1.0,meas
    return 0.0,meas

def classify_case(case,api):
    inputs=_g(case,'inputs') or {}
    if not isinstance(_g(inputs,'base_pose'),dict) or not isinstance(_g(inputs,'seat_target'),dict):
        return {'evaluation_status':'unscorable','reason':'public base pose or TCP pinch pose not published'}
    return {'evaluation_status':'quality','reason':'public base pose, TCP pinch pose and permitted offsets allow exact independent recomputation of every base-frame quantity'}

def evaluate(output,case,api):
    inputs=_g(case,'inputs') or {}
    params=_g(api,'parameters') or {}
    score,meas=_measure(output,inputs,params)
    return {'score':score,'measurements':meas}

def check_effect(event,api):
    subs=getattr(event,'subjects',None)
    if not subs:
        return {'status':'unknown','measurements':{},'reason':'no subject output available'}
    s=subs[0]
    params=_g(api,'parameters') or {}
    score,meas=_measure(_g(s,'output'),_g(s,'inputs') or {},params)
    thr=float(_g(params,'effect_min_quality',0.9))
    return {'status':'pass' if score>=thr else 'fail','measurements':meas,'reason':'required placements present once with exact base-frame geometry, evidence-consistent reach_state and per-quantity null-with-reason for unmeasured residual, joint4 and clearance'}

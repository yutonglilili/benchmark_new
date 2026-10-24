"""Plan a carton yaw using original authored tray surfaces, never native edits."""
import numpy as np
from scipy.spatial import ConvexHull


def fit(live,receiver,delta):
    if 'mesh_points'not in live or'support_triangles'not in receiver:
        raise RuntimeError('Explicit original payload/tray meshes required for support planning')
    points=delta.apply(np.asarray(live['mesh_points'])-live['position'])+receiver['position']
    xy=np.unique(np.round(points[:,:2],6),axis=0)
    if len(xy)<3:return dict(supported=False,reason='Degenerate projected payload')
    hull=xy[ConvexHull(xy).vertices]
    indices=np.linspace(0,len(hull)-1,min(8,len(hull)),dtype=int)
    samples=np.vstack((hull[indices],points[:,:2].mean(0)))
    triangles=np.asarray(receiver['support_triangles']);a,b,c=triangles[:,0],triangles[:,1],triangles[:,2]
    direction=np.array([0.,0.,-1.]);e1=b-a;e2=c-a;h=np.cross(np.broadcast_to(direction,e2.shape),e2)
    det=(e1*h).sum(1);base_mask=abs(det)>1e-10;inv=np.divide(1.,det,out=np.zeros_like(det),where=base_mask)
    lo,hi=np.asarray(receiver['corners']).min(0),np.asarray(receiver['corners']).max(0)
    origin_z=float(hi[2])+.050;rows=[]
    for point in samples:
        origin=np.r_[point,origin_z];s=origin-a;u=inv*(s*h).sum(1);q=np.cross(s,e1);v=inv*(q*direction).sum(1);distance=inv*(e2*q).sum(1)
        mask=base_mask&(u>=-1e-8)&(v>=-1e-8)&(u+v<=1+1e-8)&(distance>=0)&(distance<=origin_z-float(lo[2])+.06)
        if not mask.any():return dict(supported=False,reason='Projected footprint misses original tray',samples=rows)
        ids=np.flatnonzero(mask);i=ids[np.argmin(distance[mask])];normal=np.cross(e1[i],e2[i]);normal/=np.linalg.norm(normal)
        height=float(origin_z-distance[i]);nz=abs(float(normal[2]))
        rows.append(dict(xy=point.tolist(),authored_support_z=height,absolute_authored_normal_z=nz))
        if nz<.9 or not float(lo[2])-.020<=height<=float(hi[2])+.015:
            return dict(supported=False,reason='Footprint rests on curved rim or outside target height',samples=rows)
    heights=[x['authored_support_z']for x in rows];spread=max(heights)-min(heights)
    return dict(supported=spread<=.004,reason='Original authored flat-support footprint'if spread<=.004 else'Authored support spread>4mm',
        authored_support_height_spread_m=spread,samples=rows,
        scope='Planning at centred hypothetical yaw using original authored triangles, not cooked collision or native predicate. Original runtime support ray/normal/release gates still required.')

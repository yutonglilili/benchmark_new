"""Read-only live triangle geometry for dynamic-door planning queries.

PhysX CPU rays in the recorded GPU run hit the door's closed authored pose
after its real rigid pose opened. Replace only that planning observation with
the original mesh at its actual pose; physical collisions remain untouched.
"""
import numpy as np
from scipy.spatial.transform import Rotation


def live_triangles(path,state):
    from pxr import Usd,UsdGeom
    import omni.usd
    runtime='/World/envs/env_0/scene'+path.removeprefix('/root')
    stage=omni.usd.get_context().get_stage();body=stage.GetPrimAtPath(runtime)
    cache=UsdGeom.XformCache();auth=np.asarray(cache.GetLocalToWorldTransform(body)).T
    rigid=auth.copy();rigid[:3,:3]/=np.linalg.norm(rigid[:3,:3],axis=0)
    now=np.eye(4);q=state['quaternion_wxyz'];now[:3,:3]=Rotation.from_quat([*q[1:],q[0]]).as_matrix()
    now[:3,3]=state['root'];correction=now@np.linalg.inv(rigid);triangles=[]
    for prim in Usd.PrimRange(body):
        if not prim.IsA(UsdGeom.Mesh):continue
        mesh=UsdGeom.Mesh(prim);points=np.asarray(mesh.GetPointsAttr().Get())
        if not len(points):continue
        transform=correction@np.asarray(cache.GetLocalToWorldTransform(prim)).T
        vertices=points@transform[:3,:3].T+transform[:3,3]
        indices=list(mesh.GetFaceVertexIndicesAttr().Get());cursor=0
        for count in mesh.GetFaceVertexCountsAttr().Get():
            face=indices[cursor:cursor+count];cursor+=count
            for index in range(1,count-1):triangles.append(vertices[[face[0],face[index],face[index+1]]])
    return runtime,np.asarray(triangles)


class LiveDoorQuery:
    def __init__(self,query,body_path,triangles):
        self.query=query;self.body_path=body_path;self.triangles=np.asarray(triangles)
        self.ignored_authored_door_hits=0;self.live_door_hits=0

    def raycast_closest(self,origin,direction,length):
        origin=np.asarray(origin,dtype=float);direction=np.asarray(direction,dtype=float)
        hits=[]
        def callback(value):
            collider=str(value.collision);rigid=str(value.rigid_body)
            if any(path==self.body_path or path.startswith(self.body_path+'/') for path in (collider,rigid)):
                self.ignored_authored_door_hits+=1
            else:
                distance=float(value.distance)
                hits.append(dict(hit=True,distance=distance,position=(origin+distance*direction).tolist(),
                    normal=list(getattr(value,'normal',(0.,0.,0.))),collision=collider,rigidBody=rigid))
            return True
        self.query.raycast_all(tuple(origin),tuple(direction),float(length),callback,True)
        if len(self.triangles):
            a,b,c=self.triangles[:,0],self.triangles[:,1],self.triangles[:,2]
            e1=b-a;e2=c-a;h=np.cross(np.broadcast_to(direction,e2.shape),e2);det=(e1*h).sum(1)
            ok=abs(det)>1e-10;inv=np.divide(1.,det,out=np.zeros_like(det),where=ok)
            s=origin-a;u=inv*(s*h).sum(1);cross=np.cross(s,e1);v=inv*(cross*direction).sum(1)
            distance=inv*(e2*cross).sum(1)
            ok&=(u>=-1e-7)&(v>=-1e-7)&(u+v<=1+1e-7)&(distance>=0)&(distance<=length)
            if ok.any():
                indices=np.flatnonzero(ok);i=indices[np.argmin(distance[ok])];d=float(distance[i])
                normal=np.cross(e1[i],e2[i]);normal/=max(float(np.linalg.norm(normal)),1e-12)
                self.live_door_hits+=1
                hits.append(dict(hit=True,distance=d,position=(origin+d*direction).tolist(),normal=normal.tolist(),
                    collision=self.body_path+'/live_original_triangles',rigidBody=self.body_path))
        return min(hits,key=lambda hit:hit['distance']) if hits else dict(hit=False)

"""Read-only live triangle geometry for dynamic-door planning queries.

PhysX CPU rays in the recorded GPU run hit the door's closed authored pose
after its real rigid pose opened. Replace only that planning observation with
the original mesh at its actual pose; physical collisions remain untouched.
"""
import numpy as np
from scipy.spatial.transform import Rotation


def live_triangles(path,state,collision_only=False):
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
        if collision_only and prim.GetAttribute('physics:collisionEnabled').Get()is not True:continue
        mesh=UsdGeom.Mesh(prim);points=np.asarray(mesh.GetPointsAttr().Get())
        if not len(points):continue
        transform=correction@np.asarray(cache.GetLocalToWorldTransform(prim)).T
        vertices=points@transform[:3,:3].T+transform[:3,3]
        indices=list(mesh.GetFaceVertexIndicesAttr().Get());cursor=0
        for count in mesh.GetFaceVertexCountsAttr().Get():
            face=indices[cursor:cursor+count];cursor+=count
            for index in range(1,count-1):triangles.append(vertices[[face[0],face[index],face[index+1]]])
    return runtime,np.asarray(triangles)


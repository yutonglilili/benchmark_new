"""Read-only scene queries at recorded reset poses; no task geometry cache."""
import numpy as np


def foreign_surface_hits(query,points,body_path):
    counts={};nearest={};examples=[]
    directions=np.concatenate((np.eye(3),-np.eye(3)))
    for point in points:
        for direction in directions:
            def hit(value):
                collider=str(value.collision);rigid=str(value.rigid_body)
                if any(path==body_path or path.startswith(body_path+'/') for path in (collider,rigid)):
                    return True
                distance=float(value.distance)
                nearest[collider]=min(nearest.get(collider,float('inf')),distance)
                if distance<=.001:
                    counts[collider]=counts.get(collider,0)+1
                    if len(examples)<50:examples.append(dict(origin=point.tolist(),direction=direction.tolist(),
                        distance_m=distance,collider=collider,rigid_body=rigid))
                return True
            query.raycast_all(tuple(point),tuple(direction),.06,hit,True)
    return dict(sampled_mesh_vertices=len(points),rays=6*len(points),foreign_near_zero_hits=counts,
                nearest_foreign_surfaces_m=nearest,examples=examples,
                scope='Native rays from sampled actual mesh vertices; own body excluded. Near-zero scene-query hits are overlap evidence, not direct contact-solver penetration depths.')


def inspect_reset_object(path,state,origin):
    from pxr import Usd,UsdGeom
    from scipy.spatial.transform import Rotation
    import omni.usd
    from omni.physx import get_physx_scene_query_interface
    body_path='/World/envs/env_0/scene'+path.removeprefix('/root')
    stage=omni.usd.get_context().get_stage();body=stage.GetPrimAtPath(body_path)
    cache=UsdGeom.XformCache();authored=np.asarray(cache.GetLocalToWorldTransform(body)).T
    rigid=authored.copy();rigid[:3,:3]/=np.linalg.norm(rigid[:3,:3],axis=0)
    current=np.eye(4);q=state['quaternion_wxyz']
    current[:3,:3]=Rotation.from_quat([*q[1:],q[0]]).as_matrix()
    current[:3,3]=np.asarray(state['position'])+origin
    correction=current@np.linalg.inv(rigid);samples=[]
    for prim in Usd.PrimRange(body):
        if not prim.IsA(UsdGeom.Mesh):continue
        points=np.asarray(UsdGeom.Mesh(prim).GetPointsAttr().Get())
        if not len(points):continue
        transform=correction@np.asarray(cache.GetLocalToWorldTransform(prim)).T
        samples.append(points@transform[:3,:3].T+transform[:3,3])
    vertices=np.concatenate(samples);vertices=vertices[np.linspace(0,len(vertices)-1,min(64,len(vertices)),dtype=int)]
    return foreign_surface_hits(get_physx_scene_query_interface(),vertices,body_path)

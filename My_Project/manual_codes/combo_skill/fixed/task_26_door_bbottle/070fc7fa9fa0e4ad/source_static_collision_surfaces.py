"""Read original enabled static CollisionAPI triangles near a source pickup."""
import numpy as np
import trimesh
from pxr import Usd,UsdGeom,UsdPhysics


def collect(stage,scene_root,excluded_paths,centre,radius=1.2):
    """Planning observation only: preserve scene, cooking and all physical tools.

    Dynamic/kinematic rigid ancestors are excluded because the caller already
    tracks named task bodies at actual poses. No foreign movable pose is assumed.
    """
    centre=np.asarray(centre);cache=UsdGeom.XformCache()
    bbox=UsdGeom.BBoxCache(Usd.TimeCode.Default(),[UsdGeom.Tokens.default_])
    vertices=[];faces=[];offset=0;records=[]
    root=stage.GetPrimAtPath(scene_root)
    if not root or not root.IsValid():raise RuntimeError('Original scene root unavailable')
    for prim in Usd.PrimRange(root):
        if not prim.IsA(UsdGeom.Mesh)or not prim.HasAPI(UsdPhysics.CollisionAPI):continue
        if UsdPhysics.CollisionAPI(prim).GetCollisionEnabledAttr().Get()is False:continue
        path=str(prim.GetPath())
        if any(path==x or path.startswith(x+'/')for x in excluded_paths):continue
        ancestor=prim;dynamic=False
        while ancestor and ancestor.IsValid():
            if ancestor.HasAPI(UsdPhysics.RigidBodyAPI):dynamic=True;break
            ancestor=ancestor.GetParent()
        if dynamic:continue
        bound=bbox.ComputeWorldBound(prim).ComputeAlignedBox()
        lo=np.asarray(bound.GetMin());hi=np.asarray(bound.GetMax())
        distance=float(np.linalg.norm(np.maximum(np.maximum(lo-centre,centre-hi),0.)))
        if distance>radius:continue
        m=UsdGeom.Mesh(prim);points=np.asarray(m.GetPointsAttr().Get())
        if not len(points):continue
        matrix=np.asarray(cache.GetLocalToWorldTransform(prim)).T
        points=points@matrix[:3,:3].T+matrix[:3,3]
        indices=list(m.GetFaceVertexIndicesAttr().Get());cursor=0;triangles=[]
        for count in m.GetFaceVertexCountsAttr().Get():
            face=indices[cursor:cursor+count];cursor+=count
            for i in range(1,count-1):triangles.append([face[0],face[i],face[i+1]])
        if not triangles:continue
        vertices.append(points);faces.append(np.asarray(triangles)+offset);offset+=len(points)
        records.append(dict(path=path,triangles=len(triangles),source_bbox_distance_m=distance))
    if not faces:raise RuntimeError('No original static source collision surfaces observed')
    return trimesh.Trimesh(vertices=np.concatenate(vertices),faces=np.concatenate(faces),process=False),records

"""Build an independent, texture-preserving geometry version of task scenes.

Original USDs are read only. Physical input triangles are preserved exactly in
separate proxy meshes; native convex baking is an optional subsequent pass.
Use Isaac's Python with pxr available and --deps for isolated PyMeshLab wheels.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import glob
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time

import numpy as np

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))


def bootstrap(deps):
    if deps:
        sys.path.insert(0, str(Path(deps).resolve()))
    if paths := glob.glob(sys.prefix+'/lib/python3.11/site-packages/isaacsim/extscache/omni.usd.libs-*'):
        sys.path.insert(0, paths[0])


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, value):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False)+'\n')


def topology(points, faces):
    """Coordinate topology, ignoring UV and normal seams."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    _, inverse = np.unique(points, axis=0, return_inverse=True)
    triangles = inverse[faces]
    edges = np.sort(np.concatenate([triangles[:,[0,1]], triangles[:,[1,2]], triangles[:,[2,0]]]),axis=1)
    edges, counts = np.unique(edges, axis=0, return_counts=True)
    boundary = edges[counts == 1]
    if len(boundary):
        ids, inv = np.unique(boundary, return_inverse=True)
        b = inv.reshape(-1,2)
        matrix=coo_matrix((np.ones(len(b)),(b[:,0],b[:,1])),shape=(len(ids),len(ids)))
        loops=int(connected_components(matrix,directed=False,return_labels=False))
    else:
        loops=0
    return {'euler':int(len(np.unique(triangles))-len(edges)+len(triangles)),
            'boundary_components':loops,'nonmanifold_edges':int(np.count_nonzero(counts>2))}


def surface_error(points, faces, candidate_points, candidate_faces):
    """Bidirectional reproducible surface sampling, not a Hausdorff proof."""
    import open3d as o3d
    def scene(v,f):
        s=o3d.t.geometry.RaycastingScene(nthreads=2)
        s.add_triangles(o3d.t.geometry.TriangleMesh(o3d.core.Tensor(v,dtype=o3d.core.Dtype.Float32),o3d.core.Tensor(f,dtype=o3d.core.Dtype.UInt32)))
        return s
    def samples(v,f):
        rng=np.random.default_rng(314159)
        ids=rng.integers(len(f),size=min(40000,len(f)*2))
        weights=rng.dirichlet([1,1,1],size=len(ids))
        ii=np.linspace(0,len(v)-1,min(len(v),15000),dtype=int)
        return np.concatenate([v[ii],(v[f[ids]]*weights[:,:,None]).sum(1)])
    dist=[]
    for s,v,f in [(scene(candidate_points,candidate_faces),points,faces),(scene(points,faces),candidate_points,candidate_faces)]:
        dist.append(s.compute_distance(o3d.core.Tensor(samples(v,f),dtype=o3d.core.Dtype.Float32)).numpy())
    return {'sample_max_local':float(max(x.max() for x in dist)),
            'sample_p99_local':float(max(np.quantile(x,.99) for x in dist)),
            'samples_per_direction':[len(x) for x in dist]}


def decimate(points, faces, uv, *, target, directory, preserve_hull=False):
    import pymeshlab as ml
    from PIL import Image
    ms=ml.MeshSet()
    kwargs={'vertex_matrix':points.astype(float),'face_matrix':faces.astype(np.int32)}
    if uv is not None:
        kwargs['w_tex_coords_matrix']=uv.astype(float)
    ms.add_mesh(ml.Mesh(**kwargs))
    if uv is not None:
        # The Python array constructor leaves wedge texture IDs unassigned.
        # OBJ+MTL initializes these IDs while preserving supplied wedge UVs.
        texture=directory/'uv-placeholder.png'
        Image.new('RGB',(1,1),(255,255,255)).save(texture)
        ms.set_texture_per_mesh(textname=str(texture))
    ms.meshing_remove_duplicate_vertices()
    if uv is not None:
        obj=directory/'input.obj';ms.save_current_mesh(str(obj))
        mtl=directory/'input.obj.mtl';mtl.write_text(mtl.read_text()+'\nmap_Kd uv-placeholder.png\n')
        ms.clear();ms.load_new_mesh(str(obj))
    parameters=dict(targetfacenum=target,preserveboundary=True,preservenormal=True)
    if preserve_hull:
        from scipy.spatial import ConvexHull,cKDTree
        hull_points=points[ConvexHull(points).vertices]
        initialized=ms.current_mesh().vertex_matrix().astype(np.float32)
        if np.any(cKDTree(initialized).query(hull_points)[0]!=0):
            raise ValueError('texture initialization moved protected hull vertices')
        locked=cKDTree(hull_points).query(initialized)[0]==0
        ms.current_mesh().add_vertex_custom_scalar_attribute(locked.astype(float),'hull_lock')
        ms.compute_selection_by_condition_per_vertex(condselect='hull_lock < 0.5')
        ms.compute_selection_transfer_vertex_to_face(inclusive=True)
        if ms.current_mesh().selected_face_number()==0:
            raise ValueError('protected hull leaves no interior faces to simplify')
        parameters.update(selected=True,optimalplacement=False)
    if uv is not None:
        ms.meshing_decimation_quadric_edge_collapse_with_texture(**parameters)
    else:
        ms.meshing_decimation_quadric_edge_collapse(preservetopology=True,**parameters)
    mesh=ms.current_mesh()
    v,f,n=mesh.vertex_matrix().copy(),mesh.face_matrix().copy(),mesh.vertex_normal_matrix().copy()
    n/=np.maximum(np.linalg.norm(n,axis=1,keepdims=True),1e-20)
    u=mesh.wedge_tex_coord_matrix().copy() if uv is not None else None
    if preserve_hull:
        v=v.astype(np.float32)
        result_hull=v[ConvexHull(v).vertices]
        if (len(result_hull)!=len(hull_points) or np.any(cKDTree(result_hull).query(hull_points)[0]!=0)
                or np.any(cKDTree(hull_points).query(result_hull)[0]!=0)):
            raise ValueError('selected-face decimation changed protected hull coordinates')
        unique,first=np.unique(points,axis=0,return_index=True)
        distance,indices=cKDTree(unique).query(v)
        if np.any(distance!=0):raise ValueError('vertex-subset decimation introduced new coordinates')
        order=np.argsort(first[indices],kind='stable')
        inverse=np.empty_like(order);inverse[order]=np.arange(len(order))
        v,f,n=v[order],inverse[f],n[order]
    return v,f,n,u


def geometry_key(prim):
    from pxr import UsdGeom
    mesh=UsdGeom.Mesh(prim)
    attrs=[mesh.GetPointsAttr(),mesh.GetFaceVertexCountsAttr(),mesh.GetFaceVertexIndicesAttr(),mesh.GetNormalsAttr()]
    attrs += [v.GetAttr() for v in UsdGeom.PrimvarsAPI(prim).GetPrimvars() if v.GetPrimvarName()=='st']
    stacks=[[(str(p.layer.realPath or p.layer.identifier),str(p.path)) for p in a.GetPropertyStack()] for a in attrs]
    return hashlib.sha256(json.dumps(stacks,sort_keys=True).encode()).hexdigest()[:20]


def mesh_arrays(prim):
    from pxr import UsdGeom
    mesh=UsdGeom.Mesh(prim)
    points=np.asarray(mesh.GetPointsAttr().Get(),dtype=np.float32)
    counts=np.asarray(mesh.GetFaceVertexCountsAttr().Get(),dtype=np.int32)
    if not len(counts) or np.any(counts != 3):
        raise ValueError('non-triangle source retained')
    faces=np.asarray(mesh.GetFaceVertexIndicesAttr().Get(),dtype=np.int32).reshape(-1,3)
    if list(prim.GetChildren()):
        raise ValueError('mesh children/subsets retained pending material-aware processing')
    uv=None
    for var in UsdGeom.PrimvarsAPI(prim).GetPrimvars():
        value=var.Get()
        if value is None or var.GetInterpolation()=='constant':
            continue
        if var.GetPrimvarName()!='st':
            raise ValueError('additional nonconstant primvar retained: '+var.GetPrimvarName())
        value=np.asarray(var.ComputeFlattened())
        if var.GetInterpolation() in ('vertex','varying'):
            uv=value[faces.reshape(-1)]
        elif var.GetInterpolation()=='faceVarying':
            uv=value
        else:
            raise ValueError('unsupported UV interpolation retained')
        if uv.shape!=(faces.size,2) or not np.isfinite(uv).all():
            raise ValueError('invalid UV array')
    return points,faces,uv


def write_mesh(stage,path,points,faces,normals=None,uv=None):
    from pxr import UsdGeom, Vt
    mesh=UsdGeom.Mesh.Define(stage,path)
    mesh.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(points.astype(np.float32)))
    mesh.CreateFaceVertexCountsAttr(Vt.IntArray.FromNumpy(np.full(len(faces),3,dtype=np.int32)))
    mesh.CreateFaceVertexIndicesAttr(Vt.IntArray.FromNumpy(faces.astype(np.int32).reshape(-1)))
    mesh.CreateSubdivisionSchemeAttr('none')
    mesh.CreateExtentAttr(Vt.Vec3fArray.FromNumpy(np.array([points.min(0),points.max(0)],dtype=np.float32)))
    if normals is not None:
        mesh.CreateNormalsAttr(Vt.Vec3fArray.FromNumpy(normals.astype(np.float32)))
        mesh.SetNormalsInterpolation('vertex')
    if uv is not None:
        from pxr import Sdf
        var=UsdGeom.PrimvarsAPI(mesh).CreatePrimvar('st',Sdf.ValueTypeNames.TexCoord2fArray,'faceVarying')
        var.Set(Vt.Vec2fArray.FromNumpy(uv.astype(np.float32)))
        mesh.GetPrim().CreateAttribute('primvars:st:indices',Sdf.ValueTypeNames.IntArray).Block()
    return mesh


def build_geometry(prim, output, key, scale, *, preserve_hull=False):
    from pxr import Usd, UsdGeom
    path=output/'geometry'/f'{key}.usd'
    report_path=path.with_suffix('.json')
    if path.exists() and report_path.exists():
        row=json.loads(report_path.read_text())
        if preserve_hull and not row.get('convex_hull_vertices_preserved'):
            raise ValueError('cached visual geometry lacks hull preservation; use a new output directory')
        if not row.get('collision_input_buffers_unchanged'):
            # Even coordinate-equivalent reindexing can change an approximate
            # cooking algorithm's result. Unbaked colliders keep original
            # point/index buffers, not just the same mathematical surface.
            mesh=UsdGeom.Mesh(prim)
            points=np.asarray(mesh.GetPointsAttr().Get(),dtype=np.float32)
            faces=np.asarray(mesh.GetFaceVertexIndicesAttr().Get(),dtype=np.int32).reshape(-1,3)
            stage=Usd.Stage.Open(str(path))
            write_mesh(stage,'/Collision',points,faces)
            stage.GetRootLayer().Save()
            row.update(collision_points=len(points),collision_input_buffers_unchanged=True,geometry_sha256=digest(path))
            write_json(report_path,row)
        return row
    if path.exists():
        path.unlink()  # Incomplete file from an interrupted build in our output.
    points,faces,uv=mesh_arrays(prim)
    topo=topology(points,faces)
    tolerance=min(float(np.linalg.norm(np.ptp(points,axis=0)))*.001,.0005/max(scale,1e-12))
    target=min(20000,max(2000,len(faces)//10))
    result=None;attempts=[]
    while target<len(faces)*.8:
        try:
            with tempfile.TemporaryDirectory(prefix='geometry-qem-',dir=output/'scratch') as td:
                v,f,n,u=decimate(points,faces,uv,target=target,directory=Path(td),preserve_hull=preserve_hull)
        except ValueError as exc:
            if not preserve_hull:raise
            attempts.append({'target_faces':target,'accepted':False,'reason':str(exc)})
            break
        candidate_topology=topology(v.astype(np.float32),f)
        error=surface_error(points,faces,v,f)
        accepted=candidate_topology==topo and error['sample_max_local']<=tolerance
        attempts.append({'target_faces':target,'faces':len(f),'topology':candidate_topology,**error,'accepted':accepted})
        if accepted:
            result=(v,f,n,u)
            break
        target*=2
    optimization_kind='texture_preserving_hull_locked_qem' if preserve_hull else 'texture_preserving_qem'
    if result is None:
        # Imported assets can contain nonmanifold/repeated triangles. Keep all
        # faces in order when a topology-preserving decimation is unavailable.
        # Index position+normal together so hard normal seams remain exact;
        # UVs are already stored independently per corner.
        from pxr import UsdGeom
        mesh=UsdGeom.Mesh(prim)
        normals=np.asarray(mesh.GetNormalsAttr().Get(),dtype=np.float32)
        if mesh.GetNormalsInterpolation()!='vertex' or normals.shape!=points.shape:
            raise ValueError('decimation rejected and exact normal-aware indexing unavailable')
        attributes,inverse=np.unique(np.concatenate([points,normals],axis=1),axis=0,return_inverse=True)
        v,n=attributes[:,:3],attributes[:,3:]
        f=inverse[faces]
        if len(v)>=len(points):
            raise ValueError('decimation rejected and point/normal indices already compact')
        np.testing.assert_array_equal(v[f],points[faces])
        np.testing.assert_array_equal(n[f],normals[faces])
        result=(v,f,n,uv)
        optimization_kind='exact_position_normal_index_rebuild'
    path.parent.mkdir(exist_ok=True)
    stage=Usd.Stage.CreateNew(str(path))
    v,f,n,u=result
    visual=write_mesh(stage,'/Visual',v,f,n,u)
    # Preserve the exact input buffers for any collider not replaced by an
    # independently verified native convex representation.
    cp,cf=points,faces
    collision=write_mesh(stage,'/Collision',cp,cf)
    original=UsdGeom.Mesh(prim)
    for name in ['orientation','doubleSided','holeIndices']:
        attr=prim.GetAttribute(name)
        if attr and attr.HasAuthoredValueOpinion():
            for target_mesh in [visual,collision]:
                target_mesh.GetPrim().CreateAttribute(name,attr.GetTypeName()).Set(attr.Get())
    stage.GetRootLayer().Save()
    row={'key':key,'geometry_usd':str(path.resolve()),'source_prim':str(prim.GetPath()),
         'optimization_kind':optimization_kind,
         'convex_hull_vertices_preserved':bool(preserve_hull or optimization_kind=='exact_position_normal_index_rebuild'),
         'original_points':len(points),'original_faces':len(faces),'visual_points':len(v),'visual_faces':len(f),
         'collision_points':len(cp),'collision_faces':len(cf),'collision_triangle_positions_unchanged':True,
         'collision_input_buffers_unchanged':True,
         'uv_preserved':uv is not None,'tolerance_local':tolerance,'max_composed_scale':scale,
         'topology':topo,'attempts':attempts,'geometry_sha256':digest(path)}
    write_json(report_path,row)
    return row


def preserve_native_mass(stage, bodies):
    """Freeze original PhysX mass distribution; do not fit new inertias.

    Native query values include composed scale. Explicit inertia is not scaled
    again by MassAPI; its COM position is. Reject shear/reflection or a changed
    seed scale rather than inventing a conversion for unsupported transforms.
    """
    from pxr import Gf, Usd, UsdGeom, UsdPhysics
    if UsdGeom.GetStageMetersPerUnit(stage)!=1 or UsdPhysics.GetStageKilogramsPerUnit(stage)!=1:
        raise ValueError('native mass preservation currently requires metre/kg stages')
    for body in bodies:
        prim=stage.GetPrimAtPath(body['path'])
        if not prim or not prim.HasAPI(UsdPhysics.RigidBodyAPI):
            raise ValueError('source rigid body missing: '+body['path'])
        linear=np.asarray(UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default()))[:3,:3]
        scale=np.linalg.norm(linear,axis=1)
        if np.linalg.det(linear)<=0 or not np.allclose(linear@linear.T,np.diag(scale**2),rtol=1e-6,atol=1e-10):
            raise ValueError('unsupported rigid-body shear/reflection: '+body['path'])
        original=np.asarray(body['world_linear'])
        if not np.allclose(linear@linear.T,original@original.T,rtol=1e-6,atol=1e-9):
            raise ValueError('seed scale differs from native mass source: '+body['path'])
        mass=float(body['mass']);inertia=np.asarray(body['principal_inertia'],dtype=float)
        com=np.asarray(body['center_of_mass'],dtype=float);q=np.asarray(body['principal_axes_xyzw'],dtype=float)
        if not np.isfinite(np.r_[mass,inertia,com,q]).all() or mass<=0 or np.any(inertia<=0) or abs(np.linalg.norm(q)-1)>1e-5:
            raise ValueError('invalid native mass properties: '+body['path'])
        api=UsdPhysics.MassAPI.Apply(prim)
        api.CreateMassAttr(mass)
        api.CreateDiagonalInertiaAttr(Gf.Vec3f(*map(float,inertia)))
        api.CreateCenterOfMassAttr(Gf.Vec3f(*map(float,com/scale)))
        api.CreatePrincipalAxesAttr(Gf.Quatf(float(q[3]),Gf.Vec3f(*map(float,q[:3]))))


def author_scene(source, destination, replacements, baked=None, native_mass=None):
    from pxr import Usd, UsdGeom, UsdPhysics, Sdf
    destination.parent.mkdir(parents=True,exist_ok=True)
    if destination.exists():
        destination.unlink()  # Only the new, explicitly selected output tree.
    original=Usd.Stage.Open(str(source))
    stage=Usd.Stage.CreateNew(str(destination))
    stage.GetRootLayer().subLayerPaths=[os.path.relpath(source.resolve(),destination.parent)]
    stage.SetDefaultPrim(stage.GetPrimAtPath(original.GetDefaultPrim().GetPath()))
    UsdGeom.SetStageUpAxis(stage,UsdGeom.GetStageUpAxis(original))
    UsdGeom.SetStageMetersPerUnit(stage,UsdGeom.GetStageMetersPerUnit(original))
    UsdPhysics.SetStageKilogramsPerUnit(stage,UsdPhysics.GetStageKilogramsPerUnit(original))
    for path,row in replacements.items():
        old=original.GetPrimAtPath(path)
        prim=stage.OverridePrim(path)
        reference=os.path.relpath(row['geometry_usd'],destination.parent)
        collides=bool(UsdPhysics.CollisionAPI(old) and UsdPhysics.CollisionAPI(old).GetCollisionEnabledAttr().Get())
        native=None
        if collides:
            from scripts.assets.bake_collision_geometry import collision_key
            key,_=collision_key(old,row['key'])
            native=(baked or {}).get(key)
            if native and not native.get('native_contact_properties'):
                raise ValueError('baked collider requires verified original native contact/rest offsets: '+path)
        if collides and not native:
            # Keeping input arrays alone did not preserve native cooking when
            # moved to a new prim. Leave the original collider path, geometry,
            # material and settings intact; separate only the rendered mesh.
            purpose=str(UsdGeom.Imageable(old).ComputePurpose())
            if purpose not in ('default','render'):
                continue
            UsdGeom.Imageable(prim).CreatePurposeAttr('proxy')
            visual=stage.DefinePrim(path+'/GeometryVisual','Mesh')
            visual.GetReferences().AddReference(reference,'/Visual')
            # Current task predicates accept default-purpose geometry. An
            # explicit default also overrides the proxy-purpose parent.
            UsdGeom.Imageable(visual).CreatePurposeAttr(purpose)
            if len(UsdGeom.Mesh(visual).GetFaceVertexCountsAttr().Get())!=row['visual_faces']:
                raise RuntimeError('visual child topology did not compose: '+path)
            continue
        prim.GetReferences().AddReference(reference,'/Visual')
        got=UsdGeom.Mesh(prim).GetFaceVertexCountsAttr().Get()
        if len(got)!=row['visual_faces']:
            raise RuntimeError('geometry reference did not override composed topology: '+path)
        if collides:
            # A disabled collider still allocates native shapes. This prim is
            # exclusively visual; only the independently verified hull children
            # should carry CollisionAPI and allocate collision shapes.
            prim.RemoveAPI(UsdPhysics.CollisionAPI)
            if native:
                proxy=stage.DefinePrim(path+'/GeometryCollision','Xform')
                proxy.GetReferences().AddReference(os.path.relpath(native['geometry_usd'],destination.parent),'/Collision')
                UsdGeom.Imageable(proxy).CreatePurposeAttr('proxy')
                UsdGeom.Imageable(proxy).CreateVisibilityAttr('invisible')
                for child in proxy.GetChildren():
                    override=stage.OverridePrim(child.GetPath())
                    for attr in old.GetAttributes():
                        name=str(attr.GetName())
                        if name.startswith('physxCollision:') and attr.Get() is not None:
                            override.CreateAttribute(name,attr.GetTypeName()).Set(attr.Get())
                    UsdPhysics.MeshCollisionAPI(override).CreateApproximationAttr('convexHull')
                    # Native defaults depend on geometry extent. Copying the
                    # source USD attributes alone does not preserve auto values
                    # when one decomposition becomes separate hull prims.
                    properties=native['native_contact_properties']
                    contact=float(properties['contact_offset_m'])
                    rest=float(properties['rest_offset_m'])
                    if not np.isfinite([contact,rest]).all() or contact<max(0.,rest):
                        raise ValueError('invalid original native collision offsets: '+path)
                    override.AddAppliedSchema('PhysxCollisionAPI')
                    override.CreateAttribute('physxCollision:contactOffset',Sdf.ValueTypeNames.Float).Set(contact)
                    override.CreateAttribute('physxCollision:restOffset',Sdf.ValueTypeNames.Float).Set(rest)
                continue
    if native_mass is not None:
        preserve_native_mass(stage,native_mass)
    stage.GetRootLayer().Save()


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--catalog',type=Path,required=True)
    ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--deps',type=Path)
    ap.add_argument('--minimum-faces',type=int,default=10000)
    ap.add_argument('--baked-report',type=Path,help='Optional original native convex exports, to replace high-density collision inputs')
    ap.add_argument('--mass-report',type=Path,help='Original native PhysX mass/COM/principal inertia per task, preserved explicitly')
    ap.add_argument('--preserve-hull',action='store_true',help='Keep original convex-hull vertices while simplifying selected interior faces')
    ap.add_argument('--geometry-cache',type=Path,help='Reuse SHA-verified geometry from an earlier independent build report')
    ap.add_argument('--face-reduction-only',action='store_true',help='Keep original meshes when a candidate does not reduce triangle count')
    args=ap.parse_args();bootstrap(args.deps)
    from pxr import Usd, UsdGeom
    output=args.output.resolve();output.mkdir(parents=True,exist_ok=True)
    if not output.is_relative_to(Path.cwd()/'assets') or output in [Path.cwd()/'assets']:
        raise ValueError('output must be a new independent directory below assets')
    marker=output/'geometry_pipeline_version.json'
    if any(output.iterdir()) and not marker.exists():
        raise ValueError('refusing to modify an unrelated existing asset directory')
    write_json(marker,{'schema_version':1,'status':'building_not_validated','source_catalog':str(args.catalog.resolve()),'source_catalog_sha256':digest(args.catalog),'source_code_sha256':digest(__file__)})
    (output/'scratch').mkdir(exist_ok=True)
    tasks=json.loads(args.catalog.read_text())['selected_tasks']
    cache=json.loads(args.geometry_cache.read_text()) if args.geometry_cache else None
    if cache and not all(digest(p)==h for p,h in cache['original_source_sha256'].items()):
        raise ValueError('geometry cache original sources changed')
    baked=json.loads(args.baked_report.read_text())['representations'] if args.baked_report else {}
    native_mass={t['task_id']:t for t in json.loads(args.mass_report.read_text())['tasks']} if args.mass_report else None
    # Copy compact native geometry into the independent asset version, so no
    # released scene depends on disposable experiment outputs.
    for key,row in baked.items():
        dest=output/'collision'/(key+'.usd');dest.parent.mkdir(exist_ok=True)
        import shutil
        shutil.copyfile(row['geometry_usd'],dest)
        row['geometry_usd']=str(dest)
    selected=[];scales=defaultdict(float);sources={}
    for task in tasks:
        stage=Usd.Stage.Open(str(Path(task['scene_usd']).resolve()))
        rows=[]
        for prim in Usd.PrimRange.Stage(stage,Usd.TraverseInstanceProxies()):
            if not prim.IsA(UsdGeom.Mesh):continue
            mesh=UsdGeom.Mesh(prim);counts=mesh.GetFaceVertexCountsAttr().Get()
            if counts is None or len(counts)<args.minimum_faces:continue
            key=geometry_key(prim)
            matrix=np.asarray(UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default()))
            scales[key]=max(scales[key],float(np.linalg.svd(matrix[:3,:3],compute_uv=False).max()))
            rows.append((str(prim.GetPath()),key))
            for spec in mesh.GetPointsAttr().GetPropertyStack():
                filename=spec.layer.realPath
                if filename and filename not in sources:sources[filename]=digest(filename)
        selected.append((task,rows))
    report={'status':'building_not_validated','original_source_sha256':sources,'geometry':{},'tasks':[],'deferred':[]}
    rejected={}
    for task,rows in selected:
        started=time.time();stage=Usd.Stage.Open(str(Path(task['scene_usd']).resolve()));replacements={}
        for path,key in rows:
            try:
                if key in rejected:
                    raise ValueError(rejected[key])
                row=report['geometry'].get(key)
                if row is None and cache and key in cache['geometry']:
                    cached=cache['geometry'][key]
                    if args.face_reduction_only and cached['visual_faces']>=cached['original_faces']:
                        raise ValueError('no triangle reduction; preserve original point/index order')
                    if args.preserve_hull and not cached.get('convex_hull_vertices_preserved'):
                        raise ValueError('cached geometry does not preserve hull vertices')
                    if digest(cached['geometry_usd'])!=cached['geometry_sha256']:
                        raise ValueError('cached geometry SHA changed')
                    target=output/'geometry'/(key+'.usd');target.parent.mkdir(exist_ok=True)
                    if not target.exists():
                        try:os.link(cached['geometry_usd'],target)
                        except OSError:
                            import shutil
                            shutil.copyfile(cached['geometry_usd'],target)
                    if digest(target)!=cached['geometry_sha256']:raise ValueError('local geometry cache SHA mismatch')
                    row=cached|{'geometry_usd':str(target),'reused_geometry_report':str(args.geometry_cache.resolve())}
                    write_json(target.with_suffix('.json'),row)
                row=row or build_geometry(stage.GetPrimAtPath(path),output,key,scales[key],preserve_hull=args.preserve_hull)
                if args.face_reduction_only and row['visual_faces']>=row['original_faces']:
                    raise ValueError('no triangle reduction; preserve original point/index order')
                report['geometry'][key]=row;replacements[path]=row
            except ValueError as exc:
                rejected[key]=str(exc)
                report['deferred'].append({'task':task['task_id'],'path':path,'reason':str(exc)})
        dest=output/task['task_id']/'scene.usda'
        mass_row=native_mass[task['task_id']] if native_mass is not None else None
        if mass_row is not None and mass_row['source_scene']!=task['scene_usd']:
            raise ValueError('mass source scene does not match source task')
        masses=mass_row['bodies'] if mass_row is not None else None
        author_scene(Path(task['scene_usd']).resolve(),dest,replacements,baked,masses)
        manifest=json.loads(Path(task['seed_file']).read_text())
        manifest['geometry_source_manifest']=task['seed_file']
        manifest['base_scene_usd']=str(dest.relative_to(Path.cwd()));manifest['base_scene_sha256']=digest(dest)
        for seed in manifest['seeds']:
            original_seed=Path(seed['scene_usd']).resolve()
            sd=dest.parent/'seeds'/original_seed.parent.name/original_seed.name
            author_scene(original_seed,sd,replacements,baked,masses)
            seed['geometry_source_scene_usd']=seed['scene_usd']
            seed['scene_usd']=str(sd.relative_to(Path.cwd()));seed['scene_sha256']=digest(sd)
        write_json(dest.parent/'seeds/manifest.json',manifest)
        row=task|{'scene_usd':str(dest.relative_to(Path.cwd())), 'seed_file':str((dest.parent/'seeds/manifest.json').relative_to(Path.cwd())), 'source_scene_usd':task['scene_usd'],'modified_mesh_count':len(replacements)}
        report['tasks'].append(row)
        write_json(output/'build_report.json',report)
        print(json.dumps({'task':task['task_id'],'meshes':len(replacements),'shared_geometry_count':len(report['geometry']),'deferred':len(report['deferred']),'seconds':round(time.time()-started,2)}),flush=True)
    changed=[f for f,h in sources.items() if digest(f)!=h]
    if changed:raise RuntimeError('source files changed: '+str(changed))
    report['status']='built_pending_native_validation';report['source_files_unchanged']=True
    report['native_convex_representations']=baked
    report['native_mass_source_report']=str(args.mass_report.resolve()) if args.mass_report else None
    report['native_mass_source_sha256']=digest(args.mass_report) if args.mass_report else None
    write_json(output/'build_report.json',report)
    write_json(output/'task_catalog.json',{'selected_tasks':report['tasks']})
    for tier,name in [('single_skill','single_skill_tasks.json'),('composed_skill','combo_tasks.json')]:
        public=[{k:t[k] for k in ['task_id','task_file','scene_usd','seed_file','tier']} for t in report['tasks'] if t['tier']==tier]
        write_json(output/name,{'schema_version':1,'seeds':{'development':[1,2,3,4],'validation':[5,6,7,8],'evaluation':list(range(9,17))},'tasks':public})
    write_json(marker,{'schema_version':1,'status':report['status'],'source_catalog_sha256':digest(args.catalog),'source_code_sha256':digest(__file__)})


if __name__=='__main__':
    main()

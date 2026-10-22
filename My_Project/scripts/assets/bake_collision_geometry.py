"""Export original PhysX convex representations as explicit collision USDs.

Runs inside an independent IsaacSim process. Never writes source stages.
The output retains original decomposition shapes; it is not a new CoACD fit.
"""
import argparse
import ctypes
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))


def collision_key(prim, geometry_id):
    import numpy as np
    from pxr import Usd, UsdGeom
    params={}
    # Standalone USD has not loaded PhysxSchema fallback definitions. Key only
    # authored parameters; record effective native defaults separately.
    for attr in prim.GetAuthoredAttributes():
        name=str(attr.GetName())
        if name=='physics:approximation' or name.startswith(('physxConvexHullCollision:', 'physxConvexDecompositionCollision:')):
            value=attr.Get()
            if isinstance(value,(str,int,float,bool)):
                params[name]=value
    matrix=np.asarray(UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default()))[:3,:3]
    metric=np.round(matrix@matrix.T,12).tolist()
    payload={'geometry_id':geometry_id,'params':params,'scale_metric':metric}
    return hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()[:24],payload


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--catalog',type=Path,required=True)
    ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--minimum-faces',type=int,default=10000)
    ap.add_argument('--verify-only',action='store_true')
    ap.add_argument('--optimized-catalog',type=Path)
    ap.add_argument('--baked-report',type=Path)
    ap.add_argument('--mass-properties-only',action='store_true',help='Export original native mass distribution before replacing collision meshes')
    args=ap.parse_args()
    ctypes.CDLL(str(Path(sys.prefix)/'lib/libstdc++.so.6'),mode=ctypes.RTLD_GLOBAL)
    from isaacsim import SimulationApp
    app=SimulationApp({'headless':True,'active_gpu':0,'physics_gpu':0,'width':640,'height':480})
    try:
        import numpy as np
        import omni.usd
        from pxr import Usd, UsdGeom, UsdPhysics, PhysicsSchemaTools
        from omni.physx import get_physx_cooking_interface
        from omni.physx.bindings._physx import PhysxCollisionRepresentationResult
        from scripts.assets.geometry_pipeline import geometry_key, write_mesh, write_json
        args.output.mkdir(parents=True,exist_ok=True)
        ctx=omni.usd.get_context();cooking=get_physx_cooking_interface()
        tasks=json.loads(args.catalog.read_text())['selected_tasks']
        if args.mass_properties_only:
            from omni.physx import get_physx_property_query_interface
            from omni.physx.bindings._physx import PhysxPropertyQueryMode, PhysxPropertyQueryResult
            query=get_physx_property_query_interface()
            report={'status':'exporting_original_native_mass_properties','tasks':[],
                    'scope':'original source USD PhysX property query; tensor-runtime roundtrip still required'}
            for task in tasks:
                ctx.open_stage(str((ROOT/task['scene_usd']).resolve()));stage=ctx.get_stage()
                row={'task_id':task['task_id'],'source_scene':task['scene_usd'],'bodies':[],
                     'meters_per_unit':UsdGeom.GetStageMetersPerUnit(stage),
                     'kilograms_per_unit':UsdPhysics.GetStageKilogramsPerUnit(stage)}
                for prim in stage.Traverse():
                    if not prim.HasAPI(UsdPhysics.RigidBodyAPI) or not UsdPhysics.RigidBodyAPI(prim).GetRigidBodyEnabledAttr().Get():continue
                    if UsdPhysics.RigidBodyAPI(prim).GetKinematicEnabledAttr().Get():continue
                    response={}
                    def ready(info):
                        response['valid']=info.result==PhysxPropertyQueryResult.VALID
                        response['status']=str(info.result)
                        if response['valid']:
                            response.update(mass=float(info.mass),principal_inertia=list(info.inertia),
                                principal_axes_xyzw=list(info.principal_axes),center_of_mass=list(info.center_of_mass))
                    query.query_prim(stage_id=ctx.get_stage_id(),prim_id=PhysicsSchemaTools.sdfPathToInt(str(prim.GetPath())),
                        query_mode=PhysxPropertyQueryMode.QUERY_RIGID_BODY_WITH_COLLIDERS,rigid_body_fn=ready)
                    deadline=time.monotonic()+120
                    while 'valid' not in response and time.monotonic()<deadline:app.update()
                    if not response.get('valid'):raise RuntimeError('native mass query failed: '+str(prim.GetPath())+' '+str(response))
                    linear=np.asarray(UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default()))[:3,:3]
                    row['bodies'].append({'path':str(prim.GetPath()),'world_linear':linear.tolist(),**response})
                report['tasks'].append(row)
                write_json(args.output/'mass_properties_report.json',report)
                print('NATIVE_MASS',task['task_id'],len(row['bodies']),flush=True)
            report['status']='exported_pending_tensor_roundtrip'
            write_json(args.output/'mass_properties_report.json',report)
            return 0
        if args.verify_only:
            from scipy.spatial import ConvexHull
            expected=json.loads(args.baked_report.read_text())
            optimized={t['task_id']:t for t in json.loads(args.optimized_catalog.read_text())['selected_tasks']}
            verification={'status':'running','scope':'native PhysX recooking of every exported convex shape in composed optimized scenes; ignores hull report order','representations':[]}
            seen=set()
            for task in expected['tasks']:
                pending=[r for r in task['colliders'] if r['key'] not in seen]
                if not pending:continue
                ctx.open_stage(str((ROOT/optimized[task['task_id']]['scene_usd']).resolve()))
                stage=ctx.get_stage()
                for row in pending:
                    if row['key'] in seen:continue
                    root=stage.GetPrimAtPath(row['path']+'/GeometryCollision')
                    errors=[];valid=True;hull_count=0
                    if not root or root.IsA(UsdGeom.Mesh):
                        valid=False;errors.append({'error':'native baked collision was not installed'})
                    else:
                        for child in root.GetChildren():
                            hull_count+=1;response={}
                            def ready(status,hulls):
                                response['status']=status
                                response['hulls']=[np.array([[v.x,v.y,v.z] for v in h.vertices]) for h in hulls]
                            cooking.request_convex_collision_representation(stage_id=ctx.get_stage_id(),collision_prim_id=PhysicsSchemaTools.sdfPathToInt(str(child.GetPath())),run_asynchronously=False,on_result=ready)
                            if response.get('status')!=PhysxCollisionRepresentationResult.RESULT_VALID or len(response.get('hulls',[]))!=1:
                                valid=False;errors.append({'hull':child.GetName(),'error':str(response.get('status'))});continue
                            before=np.asarray(UsdGeom.Mesh(child).GetPointsAttr().Get(),dtype=float)
                            after=response['hulls'][0]
                            old_planes,new_planes=ConvexHull(before).equations,ConvexHull(after).equations
                            violation=max(0.,float(np.max(after@old_planes[:,:3].T+old_planes[:,3])),float(np.max(before@new_planes[:,:3].T+new_planes[:,3])))
                            matrix=np.asarray(UsdGeom.Xformable(child).ComputeLocalToWorldTransform(Usd.TimeCode.Default()))[:3,:3]
                            scale=float(np.linalg.svd(matrix,compute_uv=False).max())
                            world_error=violation*scale
                            if world_error>1e-6:valid=False
                            errors.append({'hull':child.GetName(),'source_vertices':len(before),'reloaded_vertices':len(after),'max_convex_plane_violation_world_m':world_error})
                    verification['representations'].append({'key':row['key'],'task':task['task_id'],'path':row['path'],'passed':valid,'hull_count':hull_count,'hulls':errors})
                    seen.add(row['key'])
                    write_json(args.output/'reload_report.json',verification)
                    print('NATIVE_RELOAD',row['key'],valid,hull_count,flush=True)
            verification['status']='passed' if len(seen)==len(expected['representations']) and all(r['passed'] for r in verification['representations']) else 'failed'
            write_json(args.output/'reload_report.json',verification)
            return 0 if verification['status']=='passed' else 1
        report={'status':'running','method':'export_original_native_PhysX_convex_shapes','tasks':[],'representations':{},'failures':[]}
        for task in tasks:
            started=time.time();ctx.open_stage(str((ROOT/task['scene_usd']).resolve()))
            stage=ctx.get_stage();rows=[]
            for prim in stage.Traverse():
                if not prim.IsA(UsdGeom.Mesh) or not prim.HasAPI(UsdPhysics.CollisionAPI):continue
                if not UsdPhysics.CollisionAPI(prim).GetCollisionEnabledAttr().Get():continue
                approximation=str(UsdPhysics.MeshCollisionAPI(prim).GetApproximationAttr().Get())
                if approximation not in ('convexHull','convexDecomposition'):continue
                mesh=UsdGeom.Mesh(prim);counts=mesh.GetFaceVertexCountsAttr().Get()
                if counts is None or len(counts)<args.minimum_faces:continue
                gid=geometry_key(prim);key,settings=collision_key(prim,gid)
                row={'path':str(prim.GetPath()),'key':key,'geometry_id':gid}
                rows.append(row)
                if key in report['representations']:continue
                destination=args.output/(key+'.usd');meta=destination.with_suffix('.json')
                if destination.exists() and meta.exists():
                    report['representations'][key]=json.loads(meta.read_text());continue
                response={}
                def ready(status,hulls):
                    response['status']=status
                    response['hulls']=[]
                    for hull in hulls:
                        vertices=np.array([[v.x,v.y,v.z] for v in hull.vertices],dtype=np.float32)
                        indices=list(hull.indices);faces=[]
                        for polygon in hull.polygons:
                            ids=indices[polygon.index_base:polygon.index_base+polygon.num_vertices]
                            faces.extend((ids[0],ids[i],ids[i+1]) for i in range(1,len(ids)-1))
                        response['hulls'].append((vertices,np.asarray(faces,dtype=np.int32)))
                cooking.request_convex_collision_representation(stage_id=ctx.get_stage_id(),
                    collision_prim_id=PhysicsSchemaTools.sdfPathToInt(str(prim.GetPath())),
                    run_asynchronously=False,on_result=ready)
                if response.get('status')!=PhysxCollisionRepresentationResult.RESULT_VALID or not response.get('hulls'):
                    report['failures'].append(row|{'reason':str(response.get('status'))});continue
                baked=Usd.Stage.CreateNew(str(destination))
                UsdGeom.Xform.Define(baked,'/Collision')
                bounds=[]
                for i,(v,f) in enumerate(response['hulls']):
                    h=write_mesh(baked,f'/Collision/Hull_{i:03d}',v,f)
                    UsdPhysics.CollisionAPI.Apply(h.GetPrim())
                    UsdPhysics.MeshCollisionAPI.Apply(h.GetPrim()).CreateApproximationAttr('convexHull')
                    UsdGeom.Imageable(h).CreatePurposeAttr('proxy')
                    UsdGeom.Imageable(h).CreateVisibilityAttr('invisible')
                    bounds.append(v)
                baked.GetRootLayer().Save()
                original=np.asarray(mesh.GetPointsAttr().Get())
                combined=np.concatenate(bounds)
                record=settings|{'key':key,'source_scene':task['scene_usd'],'source_path':str(prim.GetPath()),
                    'approximation':approximation,'hull_count':len(bounds),'points':len(combined),
                    'triangles':sum(len(f) for v,f in response['hulls']),
                    'original_points':len(original),'original_faces':len(counts),
                    'original_bounds_local':[original.min(0).tolist(),original.max(0).tolist()],
                    'baked_bounds_local':[combined.min(0).tolist(),combined.max(0).tolist()],
                    'geometry_usd':str(destination.resolve()),'basis':'original_native_cooking_result_not_refit',
                    'sha256':hashlib.sha256(destination.read_bytes()).hexdigest()}
                write_json(meta,record);report['representations'][key]=record
                print('BAKED',json.dumps({k:record[k] for k in ['key','hull_count','points','triangles','original_faces']}),flush=True)
            report['tasks'].append({'task_id':task['task_id'],'source_scene':task['scene_usd'],'colliders':rows})
            write_json(args.output/'bake_report.json',report)
            print('TASK_COOKED',task['task_id'],round(time.time()-started,2),flush=True)
        report['status']='exported_pending_reload_comparison'
        write_json(args.output/'bake_report.json',report)
    finally:
        app.close()


if __name__=='__main__':
    main()

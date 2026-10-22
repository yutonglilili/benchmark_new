"""Sample native PhysX ray surfaces and authored visible triangle surfaces.

This detects sampled changes, not a complete contact/air-wall certificate.
SDF scene-query surfaces need not equal the contact solver's implicit surface.
"""
import hashlib
import itertools
import json
from pathlib import Path

import numpy as np


def _rays(bounds):
    lo,hi=np.asarray(bounds,dtype=float)
    margin=max(.02,float(np.linalg.norm(hi-lo))*.05)
    result=[]
    for axis,side in itertools.product(range(3),[0,1]):
        remaining=[j for j in range(3) if j!=axis]
        for u,v in itertools.product(np.linspace(.02,.98,11),repeat=2):
            origin=lo.copy();direction=np.zeros(3)
            origin[remaining]=lo[remaining]+np.array([u,v])*(hi-lo)[remaining]
            origin[axis]=lo[axis]-margin if side==0 else hi[axis]+margin
            direction[axis]=1. if side==0 else -1.
            result.append([*origin,*direction,float(hi[axis]-lo[axis]+2*margin)])
    return np.asarray(result,dtype=np.float64)


def scan(env, output, *, reference=None, tolerance_m=.0001):
    from omni.physx import get_physx_scene_query_interface
    from policies.ours.privileged import PrivilegedScene
    from pxr import UsdPhysics
    import open3d as o3d
    truth=PrivilegedScene(env);native=get_physx_scene_query_interface()
    names=sorted(env.cfg.object_prim_paths)
    old=None;prior=None
    if reference:
        reference=Path(reference)
        old=json.loads((reference/'collision_scan.json').read_text())
        if old['entity_names']!=names:raise AssertionError('collision entity catalog changed')
        if hashlib.sha256((reference/'collision_rays.npz').read_bytes()).hexdigest()!=old['arrays_sha256']:
            raise AssertionError('collision reference array bytes changed')
        with np.load(reference/'collision_rays.npz',allow_pickle=False) as data:
            prior={k:data[k].copy() for k in data.files}
    arrays={};rows=[];issues=[];hit_total=0
    for i,name in enumerate(names):
        key=f'e{i:03d}';root=truth.entities[name]
        meshes=[m for m in truth.get_surface_geometry(name).data['meshes'] if m['visibility']!='invisible']
        if not meshes:raise AssertionError('no visible geometry for declared entity '+name)
        if prior is not None:rays=prior[key+'_rays']
        else:
            bounds=np.array([np.min([m['bounds_world'][0] for m in meshes],axis=0),
                             np.max([m['bounds_world'][1] for m in meshes],axis=0)])
            # Include small parts (e.g. handles) as well as the whole object.
            selected=sorted(meshes,key=lambda m:float(np.prod(m['bounds_world'][1]-m['bounds_world'][0])))[:8]
            rays=np.concatenate([_rays(bounds),*[_rays(m['bounds_world']) for m in selected]])
        def ranges(radius=None):
            result=np.full(len(rays),np.nan,dtype=float)
            for j,ray in enumerate(rays):
                values=[];callback_errors=[]
                def hit(value):
                    try:
                        # Installed PhysX107.3 supplies Hit objects, not the
                        # dictionaries returned by the closest-hit variants.
                        paths=(value.collision,value.rigid_body)
                        if any(path==root or path.startswith(root+'/') for path in paths):
                            values.append(float(value.distance))
                        return True
                    except Exception as exc:
                        callback_errors.append(f'{type(exc).__name__}: {exc}')
                        return False
                args=(tuple(ray[:3]),tuple(ray[3:6]),float(ray[6]),hit,True)
                if radius is None:native.raycast_all(*args)
                else:native.sweep_sphere_all(float(radius),*args)
                if callback_errors:raise RuntimeError('native Hit binding: '+callback_errors[0])
                if values:result[j]=min(values)
            return result
        distances=ranges()
        hit_total+=int(np.isfinite(distances).sum())
        visual=np.full(len(rays),np.nan,dtype=float)
        nearest_visual=None
        supported=all(m['triangles'] is not None and m['subdivision_scheme']=='none' for m in meshes)
        if supported:
            vertices=[];triangles=[];offset=0
            for m in meshes:
                faces=np.asarray(m['triangles'],dtype=np.int32)
                holes=np.asarray(m['hole_indices'],dtype=np.int64)
                if np.any(holes<0) or np.any(holes>=len(faces)):
                    raise AssertionError('invalid visual hole indices for '+name)
                if len(holes):faces=np.delete(faces,holes,axis=0)
                vertices.append(np.asarray(m['vertices_world']))
                triangles.append(faces+offset);offset+=len(vertices[-1])
            mesh=o3d.geometry.TriangleMesh()
            mesh.vertices=o3d.utility.Vector3dVector(np.concatenate(vertices))
            mesh.triangles=o3d.utility.Vector3iVector(np.concatenate(triangles))
            ray_scene=o3d.t.geometry.RaycastingScene(nthreads=1)
            ray_scene.add_triangles(o3d.t.geometry.TriangleMesh.from_legacy(mesh))
            hits=ray_scene.cast_rays(o3d.core.Tensor(rays[:,:6].astype(np.float32)),nthreads=1)['t_hit'].numpy()
            valid=np.isfinite(hits)&(hits<=rays[:,6]);visual[valid]=hits[valid]
            native_valid=np.isfinite(distances)
            if native_valid.any():
                points=rays[native_valid,:3]+distances[native_valid,None]*rays[native_valid,3:6]
                nearest_visual=ray_scene.compute_distance(
                    o3d.core.Tensor(points.astype(np.float32)),nthreads=1).numpy()
        phys_hit=np.isfinite(distances);vis_hit=np.isfinite(visual);both=phys_hit&vis_hit
        row={'entity':name,'native_root':root,'ray_count':len(rays),'native_hit_count':int(phys_hit.sum()),
             'authored_visual_triangles_supported':supported,
             'visual_hit_native_miss':int((vis_hit&~phys_hit).sum()) if supported else None,
             'native_hit_visual_miss':int((phys_hit&~vis_hit).sum()) if supported else None,
             'native_visual_max_distance_gap_m':float(abs(distances[both]-visual[both]).max()) if both.any() else None}
        # A first-hit range gap can span the whole object for grazing rays.
        # Nearest triangle distance has a different, explicit meaning; neither
        # statistic alone proves an erroneous contact surface or an air wall.
        row['native_hit_nearest_visual_max_m']=float(nearest_visual.max()) if nearest_visual is not None else None
        row['native_hit_nearest_visual_p99_m']=float(np.quantile(nearest_visual,.99)) if nearest_visual is not None else None
        approximations=set()
        for prim in truth._backend.Usd.PrimRange(truth._backend.resolve(name)):
            if prim.HasAPI(UsdPhysics.MeshCollisionAPI):
                approximations.add(str(UsdPhysics.MeshCollisionAPI(prim).GetApproximationAttr().Get()))
        row['authored_approximation_tokens']=sorted(approximations)
        if prior is not None:
            baseline=prior[key+'_native'];old_hit=np.isfinite(baseline);common=old_hit&phys_hit
            changed=int(np.count_nonzero(old_hit!=phys_hit))
            delta=float(abs(distances[common]-baseline[common]).max()) if common.any() else 0.
            row.update(changed_native_hit_miss=changed,native_max_distance_change_m=delta)
            if changed or delta>tolerance_m:issues.append({'entity':name,'hit_miss_changes':changed,'max_distance_change_m':delta})
        row['finite_volume_probes']=[]
        for label,radius in [('3mm',.003),('30mm',.03)]:
            values=ranges(radius);array_key=key+'_sphere_'+label
            probe={'radius_m':radius,'hit_count':int(np.isfinite(values).sum()),
                   'scope':'Native synthetic sphere sweep; compares finite-volume clearance/contact surfaces, not a robot grasp-success test.'}
            if prior is not None and array_key in prior:
                old=prior[array_key];common=np.isfinite(old)&np.isfinite(values)
                changed=int(np.count_nonzero(np.isfinite(old)!=np.isfinite(values)))
                delta=float(abs(old[common]-values[common]).max()) if common.any() else 0.
                probe.update(status='compared',changed_hit_miss=changed,max_distance_change_m=delta)
                if changed or delta>tolerance_m:
                    issues.append({'entity':name,'sphere_radius_m':radius,'hit_miss_changes':changed,'max_distance_change_m':delta})
            else:
                probe['status']='reference_recorded' if prior is None else 'reference_unavailable'
            row['finite_volume_probes'].append(probe);arrays[array_key]=values
        arrays.update({key+'_rays':rays,key+'_native':distances,key+'_visual':visual});rows.append(row)
    if hit_total==0:raise AssertionError('native ray positive control failed: no declared object was hit')
    output=Path(output);np.savez_compressed(output/'collision_rays.npz',**arrays)
    result={'status':'requires_review' if issues else 'sampled_physics_consistent' if prior is not None else 'reference_recorded',
        'entity_names':names,'entities':rows,'issues':issues,'tolerance_m':tolerance_m,
        'arrays_sha256':hashlib.sha256((output/'collision_rays.npz').read_bytes()).hexdigest(),
        'helper_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'limitations':['Finite rays can miss small defects; no exhaustive no-air-wall claim.',
            'Visual comparison uses authored opaque triangle surfaces, not rendered pixels or opacity shaders.',
            'PhysX SDF scene-query intersections need not equal its contact solver surface.',
            'Original visual/collision approximation gaps are measured separately from new changes.']}
    (output/'collision_scan.json').write_text(json.dumps(result,indent=2)+'\n')
    return result

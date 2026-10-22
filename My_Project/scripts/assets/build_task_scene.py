#!/usr/bin/env python3
"""Build a task USD override from a scene asset manifest (scene-only tool)."""
from __future__ import annotations
import argparse, fnmatch, json, re, sys, os
from pathlib import Path
from collections import Counter

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.assets.optimize_usd_scene import _require_pxr, _disable_subtree, _under

def _enable_collisions(prim, Geom, Phys):
    for n in prim.GetStage().TraverseAll():
        if not n.IsValid() or not n.IsActive() or not _under(str(n.GetPath()),str(prim.GetPath())): continue
        if n.IsA(Geom.Mesh):
            c=Phys.CollisionAPI(n)
            if c: c.CreateCollisionEnabledAttr().Set(True)

def _activate_dynamic(prim, Geom, Phys):
    for n in prim.GetStage().TraverseAll():
        if not n.IsValid() or not n.IsActive() or not _under(str(n.GetPath()), str(prim.GetPath())): continue
        rb=Phys.RigidBodyAPI(n)
        if rb:
            rb.CreateRigidBodyEnabledAttr().Set(True)
            rb.CreateKinematicEnabledAttr().Set(False)
        if n.IsA(Geom.Mesh) and Phys.CollisionAPI(n):
            Phys.CollisionAPI(n).CreateCollisionEnabledAttr().Set(True)

def _freeze_subtree(prim, Geom, Phys, excluded):
    """Freeze an unused asset while retaining its authored collision meshes."""
    from collections import Counter
    out=Counter()
    for n in prim.GetStage().TraverseAll():
        path=str(n.GetPath())
        if not n.IsValid() or not n.IsActive() or not _under(path,str(prim.GetPath())) or any(_under(path,e) for e in excluded): continue
        rb=Phys.RigidBodyAPI(n)
        if rb: rb.CreateRigidBodyEnabledAttr().Set(False); out['rigid_disabled']+=1
        if n.IsA(Phys.Joint): Phys.Joint(n).CreateJointEnabledAttr().Set(False); out['joints_disabled']+=1
        # A disabled rigid body with an articulation root still gets treated
        # as a static articulation by PhysX. Remove the root API in the
        # override so no static-body articulation/joint is constructed.
        if n.HasAPI(Phys.ArticulationRootAPI):
            n.RemoveAPI(Phys.ArticulationRootAPI); out['articulation_roots_removed']+=1
        if n.IsA(Geom.Mesh) and Phys.CollisionAPI(n):
            Phys.CollisionAPI(n).CreateCollisionEnabledAttr().Set(True)
            out['collision_retained']+=1
    return out

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--scene-config',required=True,type=Path); ap.add_argument('--task-config',required=True,type=Path); ap.add_argument('--output',required=True,type=Path); ap.add_argument('--report',type=Path)
    a=ap.parse_args(); sc=json.loads(a.scene_config.read_text()); tc=json.loads(a.task_config.read_text()); src=Path(sc['source_usd']); Gf,Sdf,Usd,Geom,Phys=_require_pxr(); source=Usd.Stage.Open(str(src),Usd.Stage.LoadAll)
    if source is None or not source.GetDefaultPrim(): raise RuntimeError('source stage/default prim unavailable')
    layer=Sdf.Layer.CreateAnonymous('task_optimized.usda'); layer.subLayerPaths=[str(src.resolve())]
    # Stage metadata belongs to the outermost layer when this override is
    # opened directly.  Do not rely on sublayer metadata: otherwise USD may
    # default the viewport/grid to Y-up while the authored meshes are Z-up.
    # Keep the source layer's camera/viewport metadata.  This does not alter
    # geometry or physics, but prevents the GUI from opening with a different
    # orbit framing and being mistaken for a coordinate-system conversion.
    layer.customLayerData = dict(source.GetRootLayer().customLayerData)
    st=Usd.Stage.Open(layer,Usd.Stage.LoadAll); st.SetDefaultPrim(st.GetPrimAtPath(source.GetDefaultPrim().GetPath()))
    # Author metadata through UsdGeom so it is serialized on the override
    # root layer (Sdf.SetField silently ignores schema metadata in some USD
    # versions).
    active={str(p.GetPath()) for p in st.TraverseAll() if p.IsValid() and p.IsActive()}; targets=list(dict.fromkeys(tc.get('activate',[])+sc.get('interactive_defaults',[])))
    missing=[p for p in targets if p not in active]
    if missing: raise ValueError('interactive paths not found: '+str(missing))
    def excluded(path): return any(_under(path,t) for t in targets)
    stats=Counter(); matched=[]; root=st.GetDefaultPrim()
    # Visual fixed: regex roots, descendants suppressed by root matching.
    visual=[re.compile(x['path']) for x in sc.get('visual_fixed',[])]
    for p in list(st.TraverseAll()):
        if not p.IsValid() or not p.IsActive() or p==root: continue
        path=str(p.GetPath())
        if any(r.search(path) for r in visual) and not excluded(path):
            stats.update(_disable_subtree(p,Geom,Phys)); stats['visual_fixed_roots']+=1; matched.append({'path':path,'role':'visual_fixed'})
    # Static roots: preserve authored collision meshes exactly. Never create an
    # aggregate AABB: it fills furniture cavities and overlaps objects that are
    # merely inside the root bounds.
    for item in sc.get('static_collision',[]):
        pattern=item['path']; roots=[p for p in st.TraverseAll() if p.IsValid() and p.IsActive() and (re.search(pattern,str(p.GetPath())) if pattern.startswith('^') or '.*' in pattern else str(p.GetPath())==pattern)]
        for p in roots:
            path=str(p.GetPath()); ex=set(targets)|{x for x in active if any(fnmatch.fnmatch(x,e) for e in item.get('exclude',[]))}
            stats.update(_freeze_subtree(p,Geom,Phys,ex))
            matched.append({'path':path,'role':'static_collision_exact_mesh','excluded_interactive':sorted(ex)}); stats['static_roots']+=1
    # Freeze non-target articulation explicitly requested; target subtrees remain untouched.
    for freeze in tc.get('freeze_articulations',[]):
        p=st.GetPrimAtPath(freeze)
        if p and p.IsValid(): stats.update(_freeze_subtree(p,Geom,Phys,set(targets))); stats['frozen_roots']+=1
    # Freeze every authored rigid body outside the task interaction allowlist.
    # Otherwise unclassified furniture/appliance parts can fall or topple on
    # Play even though their visual role was not explicitly listed.
    for node in st.TraverseAll():
        if not node.IsValid() or not node.IsActive(): continue
        path=str(node.GetPath())
        if any(_under(path,t) for t in targets): continue
        rb=Phys.RigidBodyAPI(node)
        if rb and rb.GetRigidBodyEnabledAttr().Get() is not False:
            rb.CreateRigidBodyEnabledAttr().Set(False); stats['non_target_rigid_bodies_frozen']+=1
        if node.HasAPI(Phys.ArticulationRootAPI):
            node.RemoveAPI(Phys.ArticulationRootAPI); stats['non_target_articulation_roots_removed']+=1
        if node.IsA(Phys.Joint) and not any(_under(path,t) for t in targets):
            j=Phys.Joint(node)
            if j.GetJointEnabledAttr().Get() is not False:
                j.CreateJointEnabledAttr().Set(False); stats['non_target_joints_disabled']+=1
    # Re-assert task targets after all broad freeze passes. This is important
    # for assets whose body is nested below a visual root or authored with a
    # stale kinematic override.
    for target in targets:
        _activate_dynamic(st.GetPrimAtPath(target), Geom, Phys)
    a.output.parent.mkdir(parents=True,exist_ok=True); st.GetRootLayer().Export(str(a.output)); exp=Sdf.Layer.FindOrOpen(str(a.output)); exp.subLayerPaths=[os.path.relpath(src.resolve(),a.output.parent.resolve()).replace(os.sep,'/')]; exp.Save()
    # Re-open the exported root and author Stage metadata after sublayer
    # normalization; this is the layer Isaac Sim uses for the grid/up-axis.
    exp = Sdf.Layer.FindOrOpen(str(a.output)); exp.subLayerPaths=[os.path.relpath(src.resolve(),a.output.parent.resolve()).replace(os.sep,'/')]; exp.Save()
    # Some USD 5.0 builds drop stage metadata when subLayerPaths is rewritten;
    # make the contract explicit in the serialized USDA header.
    text = a.output.read_text(encoding='utf-8')
    # Insert stage metadata into the one existing root parentheses block.
    text = text.replace('#usda 1.0\n(\n', '#usda 1.0\n(\n    metersPerUnit = 1\n    upAxis = "Z"\n', 1)
    a.output.write_text(text, encoding='utf-8')
    rep={'source':str(src.resolve()),'output':str(a.output.resolve()),'task_id':tc.get('task_id'),
         'interactive_targets':targets,
         'static_collision_strategy':'authored_collision_meshes_no_aggregate_aabb',
         'stats':dict(stats),'matched':matched}
    report_path = a.report or (a.output.parent / 'physics_report.json')
    report_path.parent.mkdir(parents=True,exist_ok=True); report_path.write_text(json.dumps(rep,indent=2,ensure_ascii=False)+'\n')
    # Package the exact manifests used for this build next to the generated
    # USD.  The source manifests remain in configs/ as editable inputs.
    import shutil
    package_dir = a.output.parent
    shutil.copy2(a.scene_config, package_dir / 'scene_config.json')
    shutil.copy2(a.task_config, package_dir / 'task_config.json')
    print(json.dumps(rep,indent=2,ensure_ascii=False));
    import optimize_usd_scene as o
    if o._SIMULATION_APP: o._SIMULATION_APP.close()
if __name__=='__main__':
    try: main()
    except Exception as e: print('error:',e,file=sys.stderr); sys.exit(2)

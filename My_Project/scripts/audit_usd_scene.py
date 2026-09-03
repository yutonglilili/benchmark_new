#!/usr/bin/env python3
"""Audit a composed Isaac Sim USD stage without modifying it."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path

APP = None
def pxr():
    global APP
    try:
        from isaacsim import SimulationApp
        APP = SimulationApp({"headless": True}) if APP is None else APP
        from pxr import Usd, UsdGeom, UsdPhysics
        return Usd, UsdGeom, UsdPhysics
    except ModuleNotFoundError as e:
        raise RuntimeError("Run with lyt_isaac50 Isaac Sim Python") from e

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--input',required=True,type=Path); ap.add_argument('--output',type=Path)
    a=ap.parse_args(); Usd,Geom,Phys=pxr(); st=Usd.Stage.Open(str(a.input),Usd.Stage.LoadAll)
    if st is None: raise RuntimeError(f'cannot open {a.input}')
    rows=[]
    for p in st.TraverseAll():
        if not p.IsValid() or not p.IsActive(): continue
        ca=Phys.CollisionAPI(p); rb=Phys.RigidBodyAPI(p)
        ce=ca.GetCollisionEnabledAttr().Get() if ca and ca.GetCollisionEnabledAttr().IsDefined() else None
        re=rb.GetRigidBodyEnabledAttr().Get() if rb and rb.GetRigidBodyEnabledAttr().IsDefined() else None
        imageable=Geom.Imageable(p)
        visibility=imageable.ComputeVisibility() if imageable else None
        purpose=imageable.ComputePurpose() if imageable else None
        r={'path':str(p.GetPath()),'type':p.GetTypeName(),'mesh':p.IsA(Geom.Mesh),'visibility':str(visibility) if visibility is not None else None,'purpose':str(purpose) if purpose is not None else None,'collision_api':bool(ca),'collision_enabled':ce,'rigid_body_api':bool(rb),'rigid_body_enabled':re,'joint':p.IsA(Phys.Joint),'articulation_root':bool(Phys.ArticulationRootAPI(p)),'layers':[]}
        for spec in p.GetPrimStack():
            ident=str(spec.layer.realPath or spec.layer.identifier)
            if ident and ident not in r['layers']: r['layers'].append(ident)
        rows.append(r)
    report={'input':str(a.input.resolve()),'default_prim':str(st.GetDefaultPrim().GetPath()) if st.GetDefaultPrim() else None,'prim_count':len(rows),'meshes':sum(x['mesh'] for x in rows),'collision_api_prims':sum(x['collision_api'] for x in rows),'collision_enabled_prims':sum(x['collision_enabled'] is True for x in rows),'rigid_body_api_prims':sum(x['rigid_body_api'] for x in rows),'rigid_body_enabled_prims':sum(x['rigid_body_enabled'] is True for x in rows),'joints':sum(x['joint'] for x in rows),'articulation_roots':sum(x['articulation_root'] for x in rows),'prims':rows}
    out=json.dumps(report,indent=2,ensure_ascii=False); print(out)
    if a.output: a.output.parent.mkdir(parents=True,exist_ok=True); a.output.write_text(out+'\n',encoding='utf-8')
    if APP: APP.close()
if __name__=='__main__':
    try: main()
    except Exception as e: print(f'error: {e}',file=sys.stderr); sys.exit(2)

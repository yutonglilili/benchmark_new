#!/usr/bin/env python3
"""Render one low-memory 48-seed contact sheet per task.

By default this is a single-task worker. ``--all`` starts one fresh Python/
Isaac-Sim process per task, so Kit/Hydra caches are reclaimed by the OS.
"""
from __future__ import annotations
import argparse, asyncio, json, os, shutil, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "configs/benchmark/single_skill_seed_pipeline.json"

def resolve(p):
    p = Path(p).expanduser(); return p.resolve() if p.is_absolute() else (ROOT/p).resolve()

def catalog_task(task_id, config):
    cat=json.loads(resolve(config["task_catalog"]).read_text())
    rows=[x for x in cat["tasks"] if x["task_id"]==task_id]
    if len(rows)!=1: raise ValueError(f"unknown task {task_id}")
    return rows[0]

def seed_paths(task, config):
    d=resolve(config["scene_root"])/Path(task["source"]).stem
    m=json.loads((d/"seeds/manifest.json").read_text())
    return d, {int(x["seed_id"]): resolve(x["scene_usd"]) for x in m["seeds"]}

def bbox_center(stage, paths, Usd, UsdGeom, Gf):
    cache=UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])
    lo=hi=None
    for p in paths:
        prim=stage.GetPrimAtPath(p)
        if not prim or not prim.IsValid(): continue
        b=cache.ComputeWorldBound(prim).ComputeAlignedBox(); a,c=b.GetMin(),b.GetMax()
        lo = Gf.Vec3d(a) if lo is None else Gf.Vec3d(min(lo[0],a[0]),min(lo[1],a[1]),min(lo[2],a[2]))
        hi = Gf.Vec3d(c) if hi is None else Gf.Vec3d(max(hi[0],c[0]),max(hi[1],c[1]),max(hi[2],c[2]))
    if lo is None: return None, 2.0
    return (lo+hi)*0.5, max(float(max(hi[i]-lo[i] for i in range(3))), 0.5)

def worker(task_id, config_path, tile, out_root, seed_filter=None):
    from isaacsim import SimulationApp
    app=SimulationApp({"headless": True, "width": tile, "height": tile})
    try:
        import omni.usd, omni.replicator.core as rep
        from pxr import Usd, UsdGeom, UsdLux, Gf
        print(f"[contact-sheet] starting {task_id}", flush=True)
        config=json.loads(config_path.read_text()); task=catalog_task(task_id,config); task_dir,seeds=seed_paths(task,config)
        out=resolve(out_root); out.mkdir(parents=True,exist_ok=True); tmp=out/"_tiles"/task_id; tmp.mkdir(parents=True,exist_ok=True)
        targets=list(task.get("dynamic_objects",[]))+list(task.get("static_targets",[]))
        # Articulated task containers are listed by profile in the catalog.
        profiles=json.loads((ROOT/"configs/single_skill_scene_optimization.json").read_text()).get("profiles",{})
        for profile_name in task.get("articulated_profiles",[]):
            profile=profiles.get(profile_name,{})
            if profile.get("asset_root"): targets.append(profile["asset_root"])
        if task_id>= "Task_41": targets=["/root/lift2_mount_bbox"]
        from PIL import Image, ImageDraw
        rendered=[]
        for sid in (seed_filter or range(1,49)):
            print(f"[contact-sheet] {task_id} seed {sid}", flush=True)
            if seed_filter and sid not in seed_filter: continue
            scene=seeds[sid]; ctx=omni.usd.get_context()
            # Open synchronously with USD first.  UsdContext.open_stage() can
            # cause standalone/headless Kit to quit while its asynchronous
            # stage switch is still pending on this Isaac Sim build.
            stage=Usd.Stage.Open(str(scene), Usd.Stage.LoadAll)
            if stage is None: raise RuntimeError(f"could not open {scene}")
            future=asyncio.ensure_future(ctx.attach_stage_async(stage))
            for _ in range(600):
                app.update()
                if future.done(): break
            if not future.done(): raise TimeoutError(f"timed out attaching {scene}")
            ok,message=future.result()
            if not ok: raise RuntimeError(f"could not attach {scene}: {message}")
            print(f"[contact-sheet] stage ready {sid}", flush=True)
            # Manifest poses avoid an expensive full-scene BBox traversal.
            rec=json.loads((task_dir/"seeds/manifest.json").read_text())["seeds"][sid-1]
            poses=[v["position_world_m"] for p,v in rec.get("root_states",{}).items() if p in targets or any(p.startswith(t+"/") for t in targets)]
            if task_id >= "Task_41" and rec.get("navigation_start"): poses=[rec["navigation_start"]["position_world_m"]]
            if poses:
                center=Gf.Vec3d(sum(p[0] for p in poses)/len(poses),sum(p[1] for p in poses)/len(poses),sum(p[2] for p in poses)/len(poses)); size=1.5
            else: center,size=bbox_center(stage,targets,Usd,UsdGeom,Gf)
            if center is None: center=Gf.Vec3d(0,0,0); size=2.0
            print(f"[contact-sheet] camera center {center}", flush=True)
            height=1.5; pos=(float(center[0]),float(center[1]),float(center[2])+height)
            camera_path="/SeedVisualizationCamera"
            print("[contact-sheet] defining camera", flush=True)
            stage.SetEditTarget(stage.GetSessionLayer())
            cam=UsdGeom.Camera.Define(stage,camera_path)
            print("[contact-sheet] camera defined", flush=True)
            cam.CreateFocalLengthAttr(24.0); cam.CreateHorizontalApertureAttr(20.955)
            cam.CreateClippingRangeAttr(Gf.Vec2f(0.01,1000.0))
            xform=UsdGeom.Xformable(cam.GetPrim()); xform.ClearXformOpOrder()
            xform.AddTranslateOp().Set(Gf.Vec3d(*pos))
            # USD cameras look along local -Z, hence identity is top-down.
            xform.AddOrientOp().Set(Gf.Quatf(1.0,Gf.Vec3f(0.0,0.0,0.0)))
            # Neutral fill light exists only in the anonymous session layer;
            # it makes dark appliances/floors readable without touching seeds.
            fill=UsdLux.DomeLight.Define(stage,"/SeedVisualizationFillLight")
            # Strong neutral fill keeps dark appliance materials readable even
            # when a source task has no effective room light in headless RTX.
            fill.CreateIntensityAttr(100000.0)
            fill.CreateColorAttr(Gf.Vec3f(1.0,1.0,1.0))
            from omni.kit.viewport.utility import get_active_viewport, capture_viewport_to_file
            viewport=get_active_viewport()
            viewport.set_active_camera(camera_path)
            # Give Hydra/materials/lights and auto-exposure time to converge.
            # A single app.update() can capture before RTX has uploaded the
            # scene, which is especially visible in dark appliance/navigation
            # views.  These frames are intentionally not saved.
            for _ in range(120):
                app.update()
            target_file=str(tmp/f"seed_{sid:04d}.png")
            print(f"[contact-sheet] rendering {sid}", flush=True)
            capture_future=asyncio.ensure_future(capture_viewport_to_file(viewport,file_path=target_file,is_hdr=False).wait_for_result())
            for _ in range(600):
                app.update()
                if capture_future.done(): break
            if not capture_future.done(): raise TimeoutError(f"timed out rendering {task_id} seed {sid}")
            capture_future.result()
            print(f"[contact-sheet] rendered {sid}", flush=True)
            if not Path(target_file).is_file(): raise RuntimeError(f"missing screenshot {target_file}")
            rendered.append(sid)
            ctx.close_stage(); stage=None
            for _ in range(4): app.update()
        # Build sheet from disk, never retaining all rendered arrays.
        sheet=Image.new("RGB",(tile*8,tile*6),(32,32,32)); draw=ImageDraw.Draw(sheet)
        for sid in rendered:
            im=Image.open(tmp/f"seed_{sid:04d}.png").convert("RGB"); x=((sid-1)%8)*tile; y=((sid-1)//8)*tile; sheet.paste(im,(x,y)); draw.rectangle((x+3,y+3,x+95,y+21),fill=(0,0,0)); draw.text((x+6,y+5),f"seed {sid:02d}",fill="white")
        final=out/(Path(task["source"]).stem + ".png"); sheet.save(final)
        if seed_filter is None:
            shutil.rmtree(tmp, ignore_errors=True)
        print(f"[contact-sheet] {task_id}: {final}")
    finally: app.close()

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--task"); ap.add_argument("--all",action="store_true"); ap.add_argument("--config",type=Path,default=CONFIG); ap.add_argument("--tile-size",type=int,default=320); ap.add_argument("--output-dir",type=Path,default=ROOT/"assets/optimized_single_skill_tasks/seed_contact_sheets"); ap.add_argument("--resume",action="store_true"); ap.add_argument("--seed-ids",default=None,help="comma-separated seed IDs for a small test")
    a=ap.parse_args(); cfg=json.loads(resolve(a.config).read_text()); tasks=json.loads(resolve(cfg["task_catalog"]).read_text())["tasks"]; seed_filter=[int(x) for x in a.seed_ids.split(",")] if a.seed_ids else None
    if a.all:
        for t in tasks:
            out=resolve(a.output_dir)/(Path(t["source"]).stem+".png")
            if a.resume and out.exists(): continue
            # One fresh Isaac Sim process per task; all 48 seeds are handled
            # serially inside it, then the process exits before the next task.
            cmd=[sys.executable,__file__,"--task",t["task_id"],"--config",str(resolve(a.config)),"--tile-size",str(a.tile_size),"--output-dir",str(resolve(a.output_dir))]
            subprocess.run(cmd,check=True)
    elif a.task:
        # A Kit process can tear down its USD context after repeated stage
        # replacement.  For multi-seed tests/full runs, isolate every seed in
        # its own child process and compose only after all PNGs are on disk.
        if seed_filter and len(seed_filter)>1:
            for sid in seed_filter:
                cmd=[sys.executable,__file__,"--task",a.task,"--config",str(resolve(a.config)),"--tile-size",str(a.tile_size),"--output-dir",str(resolve(a.output_dir)),"--seed-ids",str(sid)]
                subprocess.run(cmd,check=True)
            from PIL import Image, ImageDraw
            cfg_task=catalog_task(a.task,cfg); out=resolve(a.output_dir); tmp=out/"_tiles"/a.task
            cols=8 if len(seed_filter)==48 else min(5,len(seed_filter)); rows=(len(seed_filter)+cols-1)//cols
            sheet=Image.new("RGB",(a.tile_size*cols,a.tile_size*rows),(32,32,32)); draw=ImageDraw.Draw(sheet)
            for index,sid in enumerate(seed_filter):
                f=tmp/f"seed_{sid:04d}.png"
                if not f.is_file(): raise FileNotFoundError(f)
                im=Image.open(f).convert("RGB"); x=(index%cols)*a.tile_size; y=(index//cols)*a.tile_size; sheet.paste(im,(x,y)); draw.rectangle((x+3,y+3,x+95,y+21),fill=(0,0,0)); draw.text((x+6,y+5),f"seed {sid:02d}",fill="white")
            sheet.save(out/(Path(cfg_task["source"]).stem+".png"))
            # Keep only the requested task-level sheet after composition.
            shutil.rmtree(tmp, ignore_errors=True)
        else: worker(a.task,resolve(a.config),a.tile_size,resolve(a.output_dir),seed_filter)
    else: ap.error("choose --task TASK or --all")
if __name__=="__main__": main()

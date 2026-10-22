"""Use a centered public handle observation directly, avoiding a second dock."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import compile_program,freeze_manual_source


HELPER='''
GUIDANCE29_LAST_MASK=None

def guidance29_current_scene(object_name='microwave door'):
    global GUIDANCE29_LAST_MASK
    if object_name!='microwave door':return GUIDANCE29_PREVIOUS_OBSERVE(object_name)
    rgb,_=get_env_observation();rgb=np.asarray(rgb)
    mask=select_visible_mask('black vertical microwave door handle',vertical_bar=True,
                             verify_point=True,rgb=rgb)
    GUIDANCE29_LAST_MASK=None
    if mask is None:return None
    mask=np.asarray(mask,dtype=bool)
    if mask.shape!=rgb.shape[:2]:return None
    GUIDANCE29_LAST_MASK=mask
    yy,xx=np.nonzero(mask)
    # Only the grasp target must be clear of the image border. A cropped
    # appliance roof is not a reason to reject useful door/handle geometry.
    if (len(xx)<8 or xx.min()<2 or xx.max()>mask.shape[1]-3
            or yy.min()<2 or yy.max()>mask.shape[0]-3
            or yy.max()-yy.min()<2*max(1,xx.max()-xx.min())):return None
    position,q,extent,points,_=get_object_pose('microwave door handle',
                                             return_bbox_extent=True,mask=mask)
    if position is None or points is None:return None
    points=np.asarray(points,dtype=float)
    if points.ndim!=2 or points.shape[1]!=3 or len(points)<8 or not np.isfinite(points).all():return None
    values,axes=np.linalg.eigh(np.cov(points.T))
    # A diagonal roof/edge cloud is not the visible vertical bar. Avoid
    # changing to a horizontal-handle wrist merely because that cloud is bad.
    if values[-1]<=1e-8 or abs(float(axes[2,-1]))<.85:return None
    handle=dict(name='microwave door handle',position=np.asarray(position),
                quaternion_wxyz=np.asarray(q),extent=extent,points=points,approximate=False,
                guidance_vertical_bar=True)
    panel=_validated_microwave_geometry_of('microwave door')
    if panel is None:return None
    arms=[arm for arm in (0,1)if check_object_in_hand(arm=arm)]
    if arms:
        # The leaf rotates away from its closed bounding box. Track the
        # observed handle near the currently contacting public TCP instead.
        if min(np.linalg.norm(np.median(points,axis=0)-np.asarray(get_current_eef_pose(arm=arm)[0]))for arm in arms)>.05:return None
    elif not handle_fits_panel(panel,handle):
        # This observer uses the glass window as its moving-leaf reference.
        # The adjacent bar can extend above/below that window (job427).
        # Keep the same centre/width association, with bounded window crop
        # allowance, rather than requiring a bar shorter than the glass.
        lower,upper=np.percentile(panel['points'],[1,99],axis=0)
        centre=np.median(points,axis=0);span=np.ptp(points,axis=0)
        margin=np.array([.10,.10,.04]);panel_span=upper-lower
        face=max(float(panel_span[2]),float(np.linalg.norm(panel_span[:2])))
        if (np.any(centre<lower-margin)or np.any(centre>upper+margin)
                or span[2]>max(.9*face+.02,float(panel_span[2])+.06)
                or np.linalg.norm(span[:2])>.5*np.linalg.norm(panel_span[:2])+.03):return None
    return panel,handle


def guidance29_prepare_view():
    if check_object_in_hand(arm=0)or check_object_in_hand(arm=1):return None
    needs_heading=True
    retreated_for_view=False
    for attempt in range(4):
        if needs_heading:
            # Whole-appliance geometry is only a coarse initial bearing.
            # After image feedback, qualify the current handle directly;
            # a failed body segmentation must not discard that observation.
            body=geometry_of('microwave')
            if body is None:return guidance29_current_scene()
            base,_,yaw=get_robot_position();base=np.asarray(base,dtype=float)
            delta=np.asarray(body['position'])[:2]-base[:2]
            if np.linalg.norm(delta)<.1:return None
            heading=math.atan2(delta[1],delta[0])
            error=math.atan2(math.sin(heading-yaw),math.cos(heading-yaw))
            if abs(error)>.08:
                moved=navigate_to_pose([float(base[0]),float(base[1]),heading])
                if not moved.get('success'):
                    # Only a rejected, unexecuted rotation permits a retreat.
                    if moved.get('failure_code')!='GOAL_IN_COLLISION':return None
                    after,_,after_yaw=get_robot_position()
                    if np.linalg.norm(np.asarray(after)[:2]-base[:2])>.005 or abs(math.atan2(math.sin(after_yaw-yaw),math.cos(after_yaw-yaw)))>.03:return None
                    if not navigate_relative(forward_m=-.15).get('success'):return None
                    needs_heading=True
                    continue
        needs_heading=False
        scene=guidance29_current_scene()
        if scene is not None:return scene
        mask=GUIDANCE29_LAST_MASK
        if attempt==3:return None
        if mask is not None:
            yy,xx=np.nonzero(mask)
            if len(xx)<8:return None
            pixel=np.array([np.mean(xx),np.mean(yy)],dtype=float)
        else:
            point=globals().get('GUIDANCE29_LAST_POINT')
            if point is None:return None
            pixel=np.asarray(point,dtype=float)
            rgb,_=get_env_observation();rgb=np.asarray(rgb)
            if (pixel.shape!=(2,)or not np.isfinite(pixel).all()
                    or np.any(pixel<0)or pixel[0]>=rgb.shape[1]
                    or pixel[1]>=rgb.shape[0]):return None
            mask=np.zeros(rgb.shape[:2],dtype=bool)
        # Bounded image feedback corrects residual camera/base offset using
        # observed pixels; no camera calibration file or hidden pose is read.
        horizontal=float(pixel[0]/mask.shape[1]-.5)
        vertical=float(pixel[1]/mask.shape[0]-.5)
        correction=float(np.clip(-.6*horizontal,-.18,.18))
        if abs(correction)>.03:
            before,_,before_yaw=get_robot_position()
            moved=navigate_relative(delta_yaw=correction)
            if not moved.get('success'):
                after,_,after_yaw=get_robot_position()
                stationary=(np.linalg.norm(np.asarray(after)[:2]-np.asarray(before)[:2])<=.005
                    and abs(math.atan2(math.sin(after_yaw-before_yaw),math.cos(after_yaw-before_yaw)))<=.03)
                if (retreated_for_view or moved.get('failure_code')!='GOAL_IN_COLLISION'
                        or not stationary):return None
                # An opened leaf can occupy an otherwise useful camera turn.
                # Both hands are empty here. Let the same checked navigator
                # widen the view before observing again; never force the turn.
                if not navigate_relative(forward_m=-.15).get('success'):return None
                retreated_for_view=True
                continue
        lift=float(get_current_joint_positions()[3])
        desired=float(np.clip(lift-.16*vertical,.05,.46))
        if abs(desired-lift)>.015 and move_lift(desired)is False:return None
    return None


GUIDANCE29_PREVIOUS_OBSERVE=guidance_observe_door
guidance_observe_door=guidance29_current_scene
GUIDANCE29_PREVIOUS_COMPONENT=run_component

def run_component(stem,namespace):
    if stem!='task_35_open_microwaveA':return GUIDANCE29_PREVIOUS_COMPONENT(stem,namespace)
    # combo_fixture already reached and observed the appliance. Reusing an
    # atomic opener's second navigation shifted it sideways and cropped the
    # handle again in job391. This entry owns its PUBLIC contact/arc directly.
    scene=guidance29_prepare_view()
    if scene is None:return False
    save_current_observation('combo29_centered_vertical_handle')
    return guidance_body_arc_open('microwave door',80.,0,scene)
'''


def patch_program(code):
    old='if span[2] <= 1.8*max(float(span[0]), float(span[1]), .008):'
    new="if not handle.get('guidance_vertical_bar',False) and span[2] <= 1.8*max(float(span[0]), float(span[1]), .008):"
    assert code.count(old)+code.count(new)==1
    code=code.replace(old,new,1)
    marker='\nRESULT = ';assert code.count(marker)==1
    result=code.replace(marker,'\n'+HELPER+marker)
    compile(result,'task_29.py','exec');return result


def build(baseline,output):
    assert not output.exists()
    assert output.resolve().is_relative_to('/data-training/lyt/outputs')
    original=compile_program('combo_29',baseline);changed=patch_program(original)
    freeze_manual_source(baseline,output)
    manifest=json.loads((output/'MANIFEST.json').read_text());entry=manifest['tasks']['combo_29']
    (output/entry['file']).write_text(changed);entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured')
    (output/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    files=[output/'MANIFEST.json']+[output/e['file']for e in manifest['tasks'].values()]
    (output/'public_source_manifest.json').write_text(json.dumps({'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(files))}},indent=2)+'\n')
    (output/'candidate_provenance.json').write_text(json.dumps(dict(task='combo_29',baseline_dir=str(baseline),baseline_code_sha256=hashlib.sha256(original.encode()).hexdigest(),candidate_code_sha256=entry['sha256'],public_api_only=True,shared_tool_changes=False,assets_changed=False,other_tasks_byte_identical=True,change='After composition dock, center current public handle using object point cloud, own pose and bounded pixel feedback; require a vertical unclipped handle rather than whole-appliance view. Enter contact/arc directly instead of a redundant atomic-component dock. Original closing,600s budget and formal predicates unchanged.'),indent=2)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--baseline-dir',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args();build(a.baseline_dir,a.output_dir)

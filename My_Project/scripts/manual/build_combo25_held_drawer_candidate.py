"""Keep the opened drawer held until the opposite hand extracts the apple."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import compile_program,freeze_manual_source


HOLD_BRANCH='''    if (result and globals().get('GUIDANCE25_KEEP_FIXTURE',False)
            and family=='pull' and label=='drawer on the dining table'):
        if not check_object_in_hand(arm=arm):return False
        globals()['GUIDANCE25_FIXTURE_ARM']=arm
        position,_,yaw=get_robot_position()
        COMBO_FIXTURE_VIEWS[label]=[float(position[0]),float(position[1]),float(yaw)]
        save_current_observation('combo25_drawer_held_open')
        return True
'''

HELPER='''
GUIDANCE25_KEEP_FIXTURE=False
GUIDANCE25_FIXTURE_ARM=None

def guidance25_checked_empty_hand(position,qxy,arm,fixture_arm):
    if not check_object_in_hand(arm=fixture_arm)or check_object_in_hand(arm=arm):return False
    try:move_hand((position,qxy),arm=arm,allow_lift=False)
    except (ValueError,RuntimeError,TimeoutError):return False
    actual,actual_q=get_current_eef_pose(arm=arm)
    return bool(check_object_in_hand(arm=fixture_arm)
        and np.linalg.norm(np.asarray(actual)-position)<=.015
        and (Rotation.from_quat(actual_q).inv()*Rotation.from_quat(qxy)).magnitude()<=math.radians(7.))


def guidance25_extract_with_other_hand(fixture_arm):
    arm=1-fixture_arm
    if not check_object_in_hand(arm=fixture_arm)or check_object_in_hand(arm=arm):return None
    # Observe now, while the drawer remains fully pulled. Do not navigate,
    # restore lift or run the old source approach with a hand on its handle.
    source=combo_grasp_geometry('apple')
    fixture=geometry_of('drawer on the dining table')
    if source is None or fixture is None:return None
    points=np.asarray(source['points'],dtype=float);rim=np.asarray(fixture['points'],dtype=float)
    if any(p.ndim!=2 or p.shape[1]!=3 or len(p)<4 or not np.isfinite(p).all()for p in(points,rim)):return None
    if np.max(np.ptp(points,axis=0))>.12:return None
    grasp=np.asarray(source['position'],dtype=float)
    base=np.asarray(get_robot_position()[0],dtype=float)
    forward=normalize_xy(grasp[:2]-base[:2])
    down=np.array([0.,0.,-1.]);closing=np.array([-forward[1],forward[0],0.])
    qxy=Rotation.from_matrix(np.column_stack([down,closing,np.cross(down,closing)])).as_quat()
    radius=max(.03,.5*float(np.max(np.ptp(points,axis=0))))
    clearance=max(float(np.percentile(rim[:,2],95))+radius+.06,float(grasp[2])+.14)
    pre=grasp.copy();pre[2]=clearance
    if open_gripper(arm=arm)is False:return None
    if not guidance25_checked_empty_hand(pre,qxy,arm,fixture_arm):return None
    # The commanded approach stays vertical; a midpoint keeps the descending
    # wrist aligned before the final contact goal, without moving the lift.
    middle=(pre+grasp)/2.
    if not guidance25_checked_empty_hand(middle,qxy,arm,fixture_arm):return None
    if not guidance25_checked_empty_hand(grasp,qxy,arm,fixture_arm):return None
    if close_gripper(arm=arm)is False:return None
    if not check_object_in_hand(arm=arm)or not check_object_in_hand(arm=fixture_arm):return None
    actual,actual_q=get_current_eef_pose(arm=arm)
    held=dict(arm=arm,index='public_dual_hand_top_down',
        grasp=(np.asarray(actual,dtype=float),to_wxyz(actual_q)),
        source_geometry=source,lift_done=False,drawer_withdrawn=False)
    raised=np.asarray(actual,dtype=float).copy();raised[2]=clearance
    if not guidance_checked_hand(raised,actual_q,arm):return None
    if not check_object_in_hand(arm=fixture_arm):return None
    held.update(lift_done=True,drawer_withdrawn=True)
    save_current_observation('combo25_apple_clear_before_drawer_release')
    return held


def guidance25_release_and_place(held,fixture_arm):
    if not held.get('lift_done')or not check_object_in_hand(arm=held['arm']):return False
    # Any return motion of the released drawer now occurs below the apple.
    if open_gripper(arm=fixture_arm)is False:return False
    if not check_object_in_hand(arm=held['arm']):return False
    if not combo_clear_fixture_arm(fixture_arm,under_roof=True):return False
    if not check_object_in_hand(arm=held['arm'])or not home(fixture_arm):return False
    if not check_object_in_hand(arm=held['arm']):return False
    if not combo_compact_carry(held):return False
    destination=combo_query('pink plate')
    if destination is None:
        destination=ensure_visible('pink plate',geometry_query=combo_query,max_turns=4)
    if destination is None:return False
    destination=combo25_receiving_dock(held,'pink plate',destination)
    if destination is None:return False
    source=held['source_geometry']
    center=combo_apple_landing_target(source,destination)
    result=place_held(held,source,destination['points'],top_down=True,clearance=.10,
                      strict_orientation=False,target_center=center)
    if not result and not check_object_in_hand(arm=held['arm']):
        if open_gripper(arm=held['arm'])is False:return False
        result=combo_observed_on_surface('apple','pink plate')
    return bool(result and home(held['arm']))


def guidance25_run(namespace):
    global GUIDANCE25_KEEP_FIXTURE,GUIDANCE25_FIXTURE_ARM
    bind(namespace)
    if not home(0)or not home(1)or move_lift(.34)is False:return False
    GUIDANCE25_FIXTURE_ARM=None
    GUIDANCE25_KEEP_FIXTURE=True
    try:
        opened=combo_stage('open_source_drawer',lambda:combo_fixture(
            'task_21_open_drawerA1','drawer on the dining table','dining_room'))
    finally:GUIDANCE25_KEEP_FIXTURE=False
    if not opened or GUIDANCE25_FIXTURE_ARM not in (0,1):return False
    fixture_arm=GUIDANCE25_FIXTURE_ARM
    def extract_and_place():
        held=guidance25_extract_with_other_hand(fixture_arm)
        return held is not None and guidance25_release_and_place(held,fixture_arm)
    if not combo_stage('place_apple',extract_and_place):return False
    return combo_stage('close_source_drawer',lambda:combo_fixture(
        'task_26_close_drawerA1','drawer on the dining table','dining_room'))
'''


def patch_successful_pull_hold(code):
    node=[n for n in ast.parse(code).body if isinstance(n,ast.FunctionDef)and n.name=='pull_open'][-1]
    lines=code.splitlines(keepends=True);text=''.join(lines[node.lineno-1:node.end_lineno])
    marker='''        open_gripper(arm=candidate_arm)
        if moved >= remaining * 0.99:
'''
    assert text.count(marker)==1
    branch='''        if (moved >= remaining * 0.99
                and globals().get('GUIDANCE25_KEEP_FIXTURE',False)
                and object_name=='drawer on the dining table'
                and check_object_in_hand(arm=candidate_arm)):
            globals()['COMBO_LAST_FIXTURE_ARM']=candidate_arm
            return True
'''
    text=text.replace(marker,branch+marker,1)
    early='''                    if completed_distance >= float(distance):
                        return True
'''
    if early in text:
        text=text.replace(early,'''                    if completed_distance >= float(distance):
                        if not (globals().get('GUIDANCE25_KEEP_FIXTURE',False)
                                and object_name=='drawer on the dining table'):return True
                        # Reacquire the already-open handle without pulling
                        # it farther; the composition needs retained contact.
                        completed_distance=float(distance)
''',1)
    lines[node.lineno-1:node.end_lineno]=[text]
    result=''.join(lines);compile(result,'keep_pull_contact','exec');return result


def patch_program(code):
    if 'def pull_open('in code:code=patch_successful_pull_hold(code)
    tree=ast.parse(code)
    fixture=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='combo_fixture'][-1]
    lines=code.splitlines(keepends=True);text=''.join(lines[fixture.lineno-1:fixture.end_lineno])
    marker='    if open_gripper(arm=arm) is False:return False\n'
    assert text.count(marker)==1
    text=text.replace(marker,HOLD_BRANCH+marker,1)
    lines[fixture.lineno-1:fixture.end_lineno]=[text]
    code=''.join(lines)
    marker="\nRESULT = run_combo('combo_25', globals())"
    assert code.count(marker)==1
    result=code.replace(marker,'\n'+HELPER+'\nRESULT = guidance25_run(globals())')
    compile(result,'task_25.py','exec');return result


def build(baseline,output):
    assert not output.exists()
    assert output.resolve().is_relative_to('/data-training/lyt/outputs')
    original=compile_program('combo_25',baseline);changed=patch_program(original)
    freeze_manual_source(baseline,output)
    manifest=json.loads((output/'MANIFEST.json').read_text());entry=manifest['tasks']['combo_25']
    (output/entry['file']).write_text(changed);entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured')
    (output/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    files=[output/'MANIFEST.json']+[output/e['file']for e in manifest['tasks'].values()]
    (output/'public_source_manifest.json').write_text(json.dumps({'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(files))}},indent=2)+'\n')
    (output/'candidate_provenance.json').write_text(json.dumps(dict(task='combo_25',baseline_dir=str(baseline),baseline_code_sha256=hashlib.sha256(original.encode()).hexdigest(),candidate_code_sha256=entry['sha256'],other_tasks_byte_identical=True,public_api_only=True,shared_tool_changes=False,assets_changed=False,change='Keep source drawer held after opening; no lift/base reset while attached. Opposite hand grasps apple vertically with lift locked, raises clear, then releases/clears fixture hand and places apple before original closing component. No task predicate access.'),indent=2)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--baseline-dir',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);a=p.parse_args();build(a.baseline_dir,a.output_dir)

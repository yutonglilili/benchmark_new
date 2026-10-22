"""Try bounded checked source departure before retrying a held-object room route."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source

HELPER='''
def combo34_route_after_retained_departure(destination,route):
    if route.get('success'):return route
    if (route.get('failure_code')!='NO_COLLISION_FREE_ROOM_ROUTE'
            or route.get('goal_pose_collision_free')is not True):return route
    arms=[arm for arm in (0,1)if check_object_in_hand(arm=arm)]
    if len(arms)!=1:return route
    arm=arms[0]
    for _ in range(2):
        if not check_object_in_hand(arm=arm)or check_object_in_hand(arm=1-arm):return route
        # Keep the folded held posture. The existing public navigator checks
        # the departure; failed or partial navigation is never treated as safe.
        moved=navigate_relative(forward_m=-.12)
        if not moved.get('success'):return route
        if not check_object_in_hand(arm=arm)or check_object_in_hand(arm=1-arm):return route
        route=get_room_navigation_route(destination)
        if route.get('success'):return route
        if (route.get('failure_code')!='NO_COLLISION_FREE_ROOM_ROUTE'
                or route.get('goal_pose_collision_free')is not True):return route
    return route

'''

def patch_program(code):
    start=code.rindex('\ndef enter_room(');end=code.index('\ndef ',start+2)
    function=code[start:end]
    old='    route=get_room_navigation_route(destination)\n'
    assert function.count(old)==2
    function=function.replace(old,'    route=combo34_route_after_retained_departure(destination,get_room_navigation_route(destination))\n',1)
    result=HELPER+code[:start]+function+code[end:]
    compile(result,'task_34.py','exec')
    return result

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest=json.loads((args.baseline_dir/'MANIFEST.json').read_text())
    entry=manifest['tasks']['combo_34'];original=(args.baseline_dir/entry['file']).read_bytes()
    assert hashlib.sha256(original).hexdigest()==entry['sha256']
    changed=patch_program(original.decode());freeze_manual_source(args.baseline_dir,args.output_dir)
    (args.output_dir/entry['file']).write_text(changed)
    entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured')
    (args.output_dir/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    paths=[args.output_dir/'MANIFEST.json']+[args.output_dir/e['file']for e in manifest['tasks'].values()]
    (args.output_dir/'public_source_manifest.json').write_text(json.dumps({'files':{
        p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(paths))}},indent=2)+'\n')
    (args.output_dir/'candidate_provenance.json').write_text(json.dumps({
        'task':'combo_34','baseline_dir':str(args.baseline_dir),
        'baseline_code_sha256':hashlib.sha256(original).hexdigest(),
        'candidate_code_sha256':entry['sha256'],
        'change':'When initial room route fails with collision-free goal and exactly one held arm, attempt up to2 checked12cm backward departures with retention checks and fresh route after each. Preserve original route following and no forced collision escape. Applies only to initial route request in one enter_room call.',
        'public_api_only':True,'shared_tool_changes':False,
        'other_tasks_byte_identical':True},indent=2)+'\n')

if __name__=='__main__':main()

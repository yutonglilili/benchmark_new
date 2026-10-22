"""Build an isolated public-policy candidate from the measured 12/16 baseline."""
import argparse
import hashlib
import json
from pathlib import Path
import math
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source

BASELINE_SHA256 = 'a40ee943e123831d4a9a29edc8d97474acfd546065f4eeb458cfd0179f9a1c15'

NEARER_PLACEMENT_HELPER = r'''
def combo27_nearer_bin_target(source,destination,current_tcp):
    points=np.asarray(destination['points'],dtype=float)
    carried=np.asarray(source['points'],dtype=float)
    tcp=np.asarray(current_tcp,dtype=float)
    grasp=np.asarray(source['_placement_grasp_position'],dtype=float)
    if (points.ndim!=2 or carried.ndim!=2 or points.shape[1]!=3 or carried.shape[1]!=3
            or min(len(points),len(carried))<12 or tcp.shape!=(3,) or grasp.shape!=(3,)
            or not np.isfinite(np.r_[points.ravel(),carried.ravel(),tcp,grasp]).all()):return None
    origin=np.median(points[:,:2],axis=0)
    _,basis=np.linalg.eigh(np.cov(points[:,:2].T))
    bounds=np.percentile((points[:,:2]-origin)@basis,[2,98],axis=0)
    # Preserve the original grasp quaternion: its local-to-world rotations
    # cancel, so these are the same offsets used by place_held's first pose.
    offsets=carried-grasp
    projected=offsets[:,:2]@basis
    lo=bounds[0]+.025-projected.min(0)
    hi=bounds[1]-.025-projected.max(0)
    if np.any(lo>hi):return None
    nearest=origin+basis@np.clip((tcp[:2]-origin)@basis,lo,hi)
    centre,floor=combo27_bin_release_target(source,destination)
    previous=np.asarray(centre)[:2]-np.median(offsets[:,:2],axis=0)
    if np.linalg.norm(nearest-previous)<.015:return None
    return nearest+np.median(offsets[:,:2],axis=0),floor


def combo27_try_nearer_bin(held,source,destination):
    arm=held['arm']
    if source.get('name')!='banana':return False
    if not check_object_in_hand(arm=arm) or check_object_in_hand(arm=1-arm):return False
    tcp,_=get_current_eef_pose(arm=arm)
    shape=dict(source);shape['_placement_grasp_position']=held['grasp'][0]
    target=combo27_nearer_bin_target(shape,destination,tcp)
    if target is None:return False
    centre,floor=target
    return bool(place_held(held,source,destination['points'],top_down=True,
        clearance=.10,target_center=centre,support_height=floor+.025,strict_orientation=True))

'''


def patch_program(code,prefer_nearer=False,keep_centre_check=False):
    start=code.index('\ndef combo27_place(')
    end=code.index('\ndef run_combo27(',start)
    function=code[start:end]
    before="    result=place_held(held,held.get('source_geometry') or geometry,\n"
    assert function.count(before)==1
    if prefer_nearer:
        original=(before+"        destination['points'],top_down=True,clearance=.10,**placement)\n")
        assert function.count(original)==1
        replacement=("    used_nearer=False\n"
            "    result=False\n"
            "    if target=='pink storage box':\n"
            "        result=combo27_try_nearer_bin(held,held.get('source_geometry') or geometry,destination)\n"
            "        used_nearer=bool(result)\n"
            "        if not result and not check_object_in_hand(arm=held['arm']):return False\n"
            "    if not result:\n"+
            ''.join('    '+line for line in original.splitlines(keepends=True)))
        function=function.replace(original,replacement)
    else:
        function=function.replace(before,'    used_nearer=False\n'+before)
    before="    if not result and target=='pink storage box':\n"
    assert function.count(before)==1
    if not prefer_nearer:
        function=function.replace(before,
            before+"        result=combo27_try_nearer_bin(held,held.get('source_geometry') or geometry,destination)\n"
            "        used_nearer=bool(result)\n"+before)
    before='if not combo27_bin_centred(current_item,current_bin):'
    assert function.count(before)==1
    if not keep_centre_check:
        function=function.replace(before,'if not combo27_bin_centred(current_item,current_bin,require_centre=not used_nearer):')
    result=code[:start]+'\n'+NEARER_PLACEMENT_HELPER+function+code[end:]
    compile(result,'task_27.py','exec')
    return result


def patch_extraction_reserve(code, distance):
    """Pair extraction travel with working height and pre-motion reserve gates."""
    distance = float(distance)
    if not math.isfinite(distance) or not .10 <= distance <= .20:
        raise ValueError('Extraction must be finite and between0.10 and0.20m')
    working = round(.44-distance, 6)
    profile = ("\ndef combo27_extraction_profile(name):\n"
               f"    return ({distance!r},{working!r}) if name=='banana' else (.10,.34)\n\n")
    start = code.index('\ndef _fixed_lift_grasp_attempt(')
    end = code.index('\ndef ', start+2)
    function = code[start:end]
    old = '    initial_lift = float(get_current_joint_positions()[3])\n'
    assert function.count(old) == 1
    function = function.replace(old, '    extraction,_ = combo27_extraction_profile(name)\n'+old, 1)
    assert function.count('initial_lift+.10') == 2
    function = function.replace('initial_lift+.10', 'initial_lift+extraction')
    old = 'if float(np.asarray(raised)[2]-contact_position[2]) < .075:'
    assert function.count(old) == 1
    function = function.replace(old, 'if float(np.asarray(raised)[2]-contact_position[2]) < extraction-.025:')
    code = code[:start]+profile+function+code[end:]
    start = code.index('\ndef combo27_place(')
    end = code.index('\ndef run_combo27(',start)
    function = code[start:end]
    old = 'if move_lift(.34)is False:return False'
    assert function.count(old) == 1
    function = function.replace(old,"if move_lift(combo27_extraction_profile('banana')[1])is False:return False")
    function = function.replace('The fixed-height helper already verifies a10cm lift;',
                                'The fixed-height helper verifies its planned extraction lift;')
    code = code[:start]+function+code[end:]
    start = code.index('\ndef run_combo27(')
    function = code[start:]
    old = 'move_lift(.34)'
    assert function.count(old) == 2
    # Keep the initial can stage unchanged; reserve travel before the banana.
    index = function.rindex(old)
    function = function[:index]+function[index:].replace(old,
        "move_lift(combo27_extraction_profile('banana')[1])",1)
    function = function.replace('before observing/reaching for banana; keep10cm post-grasp travel.',
                                'before observing/reaching for banana; reserve the planned extraction travel.')
    result = code[:start]+function
    compile(result,'task_27.py','exec')
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-dir',type=Path,required=True)
    parser.add_argument('--collection-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--prefer-nearer',action='store_true')
    parser.add_argument('--keep-centre-check',action='store_true')
    parser.add_argument('--banana-extraction-m',type=float)
    args=parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    code=(args.baseline_dir/'task_27.py').read_text()
    assert hashlib.sha256(code.encode()).hexdigest()==BASELINE_SHA256
    freeze_manual_source(args.collection_dir,args.output_dir)
    patched=patch_program(code,prefer_nearer=args.prefer_nearer,keep_centre_check=args.keep_centre_check)
    if args.banana_extraction_m is not None:
        patched=patch_extraction_reserve(patched,args.banana_extraction_m)
    (args.output_dir/'task_27.py').write_text(patched)
    manifest=json.loads((args.output_dir/'MANIFEST.json').read_text())
    baseline=json.loads((args.baseline_dir/'MANIFEST.json').read_text())
    manifest['tasks']['combo_27']=baseline['tasks']['combo_27']
    manifest['tasks']['combo_27']['sha256']=hashlib.sha256(patched.encode()).hexdigest()
    manifest['tasks']['combo_27']['status']='unmeasured'
    manifest['tasks']['combo_27']['candidate_baseline_sha256']=BASELINE_SHA256
    manifest['tasks']['combo_27']['candidate_strategy']=('nearer_then_central'if args.prefer_nearer else'central_then_nearer')
    manifest['tasks']['combo_27']['keep_original_centre_check']=args.keep_centre_check
    if args.banana_extraction_m is not None:
        manifest['tasks']['combo_27']['banana_extraction_m']=args.banana_extraction_m
        manifest['tasks']['combo_27']['banana_working_height_m']=round(.44-args.banana_extraction_m,6)
    (args.output_dir/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    paths=[p for p in args.output_dir.iterdir()if p.suffix=='.py' or p.name=='MANIFEST.json']
    (args.output_dir/'public_source_manifest.json').write_text(json.dumps(
        {'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(paths)}},indent=2))


if __name__=='__main__':
    main()

"""Bound ineffective public joint retries without relaxing the TCP pose gate."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import freeze_manual_source

def patch_program(code):
    start=code.index('\ndef move_grasp_contact_with_feedback(')
    end=code.index('\ndef ',start+2)
    function=code[start:end]
    old='''                if globals().get('COMBO_CLOSING_FIXTURE') is not None:
                    tcp,_ = get_current_eef_pose(arm=arm)
                    tcp = np.asarray(tcp,dtype=float)
                    stalled_chunks = stalled_chunks+1 if previous_tcp is not None and np.linalg.norm(tcp-previous_tcp)<.001 else 0
                    previous_tcp = tcp.copy()
                    if stalled_chunks>=2:
                        _log('Drawer push stalled across repeated commands; use existing base assistance')
                        return False
'''
    new='''                tcp,quaternion = get_current_eef_pose(arm=arm)
                tcp = np.asarray(tcp,dtype=float)
                current_rotation = Rotation.from_quat(quaternion)
                stationary = (previous_tcp is not None
                    and np.linalg.norm(tcp-previous_tcp)<.001
                    and (previous_rotation.inv()*current_rotation).magnitude()<math.radians(.5))
                stalled_chunks = stalled_chunks+1 if stationary else 0
                previous_tcp = tcp.copy()
                previous_rotation = current_rotation
                if stalled_chunks>=2:
                    _log('Contact approach stalled in both position and orientation; retain failure and use existing recovery')
                    return False
'''
    assert function.count(old)==1
    function=function.replace(old,new,1)
    old='    only at the same15mm/7degree pose gate as the normal manual motion wrapper.'
    new='''    successfully at the same15mm/7degree pose gate as the normal manual
    motion wrapper. Repeated stationary position and orientation end the
    attempt as failure, allowing the caller's existing recovery.'''
    assert function.count(old)==1
    function=function.replace(old,new,1)
    result=code[:start]+function+code[end:]
    compile(result,'manual-contact-stall-candidate','exec')
    return result

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline-dir',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    assert args.output_dir.resolve().is_relative_to('/data-training/lyt/outputs')
    assert not args.output_dir.exists()
    manifest=json.loads((args.baseline_dir/'MANIFEST.json').read_text())
    entry=manifest['tasks']['combo_32']
    original=(args.baseline_dir/entry['file']).read_bytes()
    assert hashlib.sha256(original).hexdigest()==entry['sha256']
    changed=patch_program(original.decode())
    freeze_manual_source(args.baseline_dir,args.output_dir)
    (args.output_dir/entry['file']).write_text(changed)
    entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured')
    (args.output_dir/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    paths=[args.output_dir/'MANIFEST.json']+[args.output_dir/e['file']for e in manifest['tasks'].values()]
    (args.output_dir/'public_source_manifest.json').write_text(json.dumps({'files':{
        p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(paths))}},indent=2)+'\n')
    (args.output_dir/'candidate_provenance.json').write_text(json.dumps({
        'task':'combo_32','baseline_dir':str(args.baseline_dir),
        'baseline_code_sha256':hashlib.sha256(original).hexdigest(),
        'candidate_code_sha256':entry['sha256'],
        'change':'Stop an unsuccessful contact approach after two consecutive nearly stationary position/orientation intervals. Existing15mm/7deg success gate, original80-step upper bound and caller recovery remain. Meaningful angular motion cannot be mistaken for positional stall.',
        'public_api_only':True,'shared_tool_changes':False,
        'other_tasks_byte_identical':True},indent=2)+'\n')

if __name__=='__main__':main()

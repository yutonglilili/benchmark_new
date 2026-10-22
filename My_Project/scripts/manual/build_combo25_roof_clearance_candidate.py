"""Keep a steep downward apple grasp with the wrist outside the drawer roof."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import compile_program,freeze_manual_source


def patch_program(code,tilt_degrees=75.):
    if not 60.<=tilt_degrees<=90.:raise ValueError('Downward approach must remain between60 and90degrees')
    n=next(n for n in ast.parse(code).body if isinstance(n,ast.FunctionDef)and n.name=='guidance25_extract_with_other_hand')
    text=ast.get_source_segment(code,n)
    old='''    down=np.array([0.,0.,-1.]);closing=np.array([-forward[1],forward[0],0.])
    qxy=Rotation.from_matrix(np.column_stack([down,closing,np.cross(down,closing)])).as_quat()'''
    if old not in text:
        lines=text.splitlines(keepends=True)
        index=next(i for i,line in enumerate(lines)if line.startswith('    approach=math.cos(math.radians('))
        while index>0 and lines[index-1].lstrip().startswith('#'):index-=1
        begin=sum(map(len,lines[:index]))
        end=text.index('    radius=',begin)
        old=text[begin:end].rstrip('\n')
    assert text.count(old)==1
    new=f'''    # Lean the wrist outward while descending from above, leaving room
    # for the finger backs at the drawer roof edge. After grasping, lift
    # vertically clear before retracting; the fixture hand stays attached.
    approach=math.cos(math.radians({float(tilt_degrees)!r}))*forward+np.array([0.,0.,-math.sin(math.radians({float(tilt_degrees)!r}))])
    closing=np.array([-forward[1],forward[0],0.])
    qxy=Rotation.from_matrix(np.column_stack([approach,closing,np.cross(approach,closing)])).as_quat()'''
    text=text.replace(old,new,1);lines=code.splitlines(keepends=True);lines[n.lineno-1:n.end_lineno]=[text+'\n']
    result=''.join(lines);compile(result,'roof_clear_steep_grasp','exec');return result


def build(baseline,output,tilt_degrees=75.):
    assert not output.exists()and output.resolve().is_relative_to('/data-training/lyt/outputs')
    original=compile_program('combo_25',baseline);changed=patch_program(original,tilt_degrees)
    freeze_manual_source(baseline,output)
    manifest=json.loads((output/'MANIFEST.json').read_text());entry=manifest['tasks']['combo_25']
    (output/entry['file']).write_text(changed)
    entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(),status='unmeasured')
    (output/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    files=[output/'MANIFEST.json']+[output/e['file']for e in manifest['tasks'].values()]
    (output/'public_source_manifest.json').write_text(json.dumps({'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(set(files))}},indent=2)+'\n')
    (output/'candidate_provenance.json').write_text(json.dumps(dict(task='combo_25',baseline_dir=str(baseline),baseline_code_sha256=hashlib.sha256(original.encode()).hexdigest(),candidate_code_sha256=entry['sha256'],tilt_degrees=float(tilt_degrees),other_tasks_byte_identical=True,public_api_only=True,shared_tool_changes=False,assets_changed=False,change=f'Only change apple wrist to{tilt_degrees:g}degree downward approach, leaning the wrist toward the robot to clear the drawer roof. Preserve arm-only opening, retained fixture, compensated carriage, vertical pre/middle/contact TCP path and raise-before-release. No deadline/predicate or tool changes.'),indent=2)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--baseline-dir',type=Path,required=True);p.add_argument('--output-dir',type=Path,required=True);p.add_argument('--tilt-degrees',type=float,default=75.);a=p.parse_args();build(a.baseline_dir,a.output_dir,a.tilt_degrees)

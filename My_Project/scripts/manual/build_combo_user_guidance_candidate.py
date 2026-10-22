"""Freeze one coherent public-API combo revision from audited task revisions."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.manual.run_formal_single_skill_suite import compile_program

VERSIONS = {25:458, 26:403, 27:436, 28:459, 29:435,
            30:439, 31:431, 32:457, 33:460, 34:453}


def horizontal_entry_height(code):
    """Keep pinch safety checks without inheriting an above-rim entry path."""
    placements = [n for n in ast.parse(code).body
                  if isinstance(n, ast.FunctionDef) and n.name == 'place_held']
    placement = placements[-1]
    targets = next(n for n in placement.body
                   if isinstance(n, ast.FunctionDef) and n.name == 'targets')
    gate = next(n for n in targets.body if isinstance(n, ast.If)
                and isinstance(n.test, ast.Name) and n.test.id == 'preserve_pinch')
    lines = code.splitlines(keepends=True)
    line = lines[gate.lineno-1]
    assert line.strip() == 'if preserve_pinch:'
    lines[gate.lineno-1] = line.replace('if preserve_pinch:', 'if preserve_pinch and top_down:')
    return ''.join(lines)


def patch_program(code, task):
    code = horizontal_entry_height(code)
    helpers = Path(__file__).with_name('combo_user_guidance_public.py').read_text()
    setup = '''
GUIDANCE_EMPTY_HOME = {}
GUIDANCE_RAW_HOME = goto_home_joint_position
GUIDANCE_RAW_PLACE = place_held
goto_home_joint_position = guidance_home
combo_compact_carry = guidance_carry
combo_compact_carry_arm_only = guidance_carry
place_held = guidance_front_place
guidance_observe_door = observe_door
'''
    if 'def combo_drawer_snack_grasp(' in code:
        setup += '\nGUIDANCE_RAW_DRAWER_GRASP = combo_drawer_snack_grasp\ncombo_drawer_snack_grasp = guidance_drawer_grasp\n'
    # Ensure older per-task full-view helpers cannot survive later in the file.
    if task == 29:
        setup += '\ncombo29_full_front_view = guidance_microwave_view\n'
    if task == 34:
        setup += '\ncombo34_try_tighter_carry = guidance_route_carry\n'
    if task in (26, 29, 33):
        if task == 33:
            setup += '\nguidance_observe_door = _validated_green_observe_door\n'
        if task == 29 and 'def _validated_microwave_observe_door(' in code:
            setup += '\nguidance_observe_door = _validated_microwave_observe_door\n'
        # Retain each component's existing perception/docking/lift setup and
        # closing controller. Replace only its opening motion controller.
        names = ['swing_door']
        if task == 33:
            names += ['_validated_green_swing_door']
        if task == 29 and 'def _validated_microwave_swing_door(' in code:
            names += ['_validated_microwave_swing_door']
        for index, name in enumerate(names):
            setup += f'\nGUIDANCE_RAW_SWING_{index} = {name}\n'
            setup += f'''
def {name}(object_name,degrees,arm=0,segments=8,direction=1.,observed=None,**options):
    if direction>0:
        scene=observed
        if scene is None:scene=guidance_observe_door(object_name)
        if scene is None:return False
        tcp,_=get_current_eef_pose(arm=arm)
        lift=float(get_current_joint_positions()[3])
        desired=float(np.clip(lift+float(np.median(scene[1]['points'][:,2]))-float(tcp[2]),.05,.46))
        if abs(desired-lift)>.015:
            if move_lift(desired) is False:return False
            scene=guidance_observe_door(object_name)
            if scene is None:return False
        return guidance_body_arc_open(object_name,80.,arm,scene)
    return GUIDANCE_RAW_SWING_{index}(object_name,degrees,arm=arm,segments=segments,
        direction=direction,observed=observed,**options)
'''
    results = [n for n in ast.parse(code).body if isinstance(n, ast.Assign)
               and any(isinstance(t, ast.Name) and t.id == 'RESULT' for t in n.targets)]
    assert len(results) == 1
    lines = code.splitlines(keepends=True)
    index = results[0].lineno-1
    code = ''.join(lines[:index])+'\n'+helpers+'\n'+setup+''.join(lines[index:])
    compile(code, f'task_{task}.py', 'exec')
    return code


def build(root, output):
    if output.exists():
        raise FileExistsError(output)
    if not output.resolve().is_relative_to('/data-training/lyt/outputs'):
        raise ValueError('Experiment sources must live on the data disk')
    manifest = json.loads((root/'v460_prepared_source/MANIFEST.json').read_text())
    prepared, provenance = {}, {}
    for task, version in VERSIONS.items():
        source = root/f'v{version}_prepared_source'
        original = compile_program(f'combo_{task}', source)
        changed = patch_program(original, task)
        entry = manifest['tasks'][f'combo_{task}']
        entry.update(sha256=hashlib.sha256(changed.encode()).hexdigest(), status='unmeasured')
        prepared[entry['file']] = changed
        provenance[f'combo_{task}'] = dict(baseline_dir=str(source),
            baseline_sha256=hashlib.sha256(original.encode()).hexdigest(),
            candidate_sha256=entry['sha256'])
    output.mkdir(parents=True)
    for name, code in prepared.items():
        (output/name).write_text(code)
    (output/'MANIFEST.json').write_text(json.dumps(manifest, indent=2)+'\n')
    files = [output/'MANIFEST.json']+[output/name for name in prepared]
    (output/'public_source_manifest.json').write_text(json.dumps({'files':{
        p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(files)}}, indent=2)+'\n')
    (output/'candidate_provenance.json').write_text(json.dumps(dict(
        tasks=provenance, public_api_only=True, shared_tool_changes=False,
        assets_changed=False, evaluator_changed=False, policy_seconds=600,
        change='User-directed vertical apple extraction, elevated loaded home and waypoints, forward insertion, coordinated80degree opening and usable microwave view.'), indent=2)+'\n')
    for task in VERSIONS:
        compile_program(f'combo_{task}', output)
    return provenance


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    build(args.root, args.output_dir)

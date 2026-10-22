"""Keep destination search intent across a room-transfer boundary."""
import argparse
import ast
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.manual.build_combo_policy_extension_candidate import build


def extension(code):
    functions=[n for n in ast.parse(code).body if isinstance(n,ast.FunctionDef)]
    original=next(n for n in functions if n.name=='navigate_to' and n.end_lineno-n.lineno>30)
    source=ast.get_source_segment(code,original)
    signature='geometry_query=None):'
    assert source.count(signature)==1
    source=source.replace('def navigate_to(', 'def guidance34_target_room_navigation(',1)
    source=source.replace(signature,'geometry_query=None, search_room=None):',1)
    lookup="room = context.get('current_room')"
    assert source.count(lookup)==1
    source=source.replace(lookup,"room = search_room or context.get('current_room')",1)
    dock=next(n for n in functions if n.name=='combo_dock')
    dock=ast.parse(ast.get_source_segment(code,dock)).body[0]
    count=0
    for call in ast.walk(dock):
        if isinstance(call,ast.Call)and isinstance(call.func,ast.Name)and call.func.id=='navigate_to':
            assert not any(k.arg=='search_room'for k in call.keywords)
            call.keywords.append(ast.keyword(arg='search_room',value=ast.Name(id='room',ctx=ast.Load())))
            count+=1
    assert count>=1
    ast.fix_missing_locations(dock)
    result=source+'\n\nCOMBO_ORIGINAL_NAVIGATE_TO=guidance34_target_room_navigation\n\n'+ast.unparse(dock)+'\n'
    compile(result,'target_room_policy','exec')
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--baseline-dir',type=Path,required=True)
    p.add_argument('--output-dir',type=Path,required=True)
    p.add_argument('--extension-path',type=Path,required=True)
    a=p.parse_args()
    code=(a.baseline_dir/'task_34.py').read_text()
    a.extension_path.write_text(extension(code))
    build(a.baseline_dir,a.output_dir,'combo_34',a.extension_path)

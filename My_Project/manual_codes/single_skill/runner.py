"""Host-side compatibility loader; never injected into the formal policy."""
import json
from pathlib import Path

DIRECTORY=Path(__file__).resolve().parent
TASKS=json.loads((DIRECTORY/'MANIFEST.json').read_text())['tasks']

def run(task_id,tools):
    from scripts.manual.run_formal_single_skill_suite import compile_program
    namespace=dict(tools)
    namespace['__name__']='__manual__'
    exec(compile(compile_program(task_id,DIRECTORY),'<fixed-public-manual>','exec'),namespace)
    return namespace.get('RESULT')

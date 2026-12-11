"""Save the actual issued prompts and reconstruct schemas from each frozen arm.

No model call, stage execution, or material re-assembly is performed here.
"""
from pathlib import Path
import hashlib,json,os,subprocess
ROOT=Path(__file__).resolve().parent
read=lambda path:json.loads(Path(path).read_text())
m=read(ROOT/'manifest.json');summary=read(ROOT/'summary.json');index=[]
schema_code='''import json,sys
from pathlib import Path
from robolab.benchmark.stage_tools import StageTools
from robolab.benchmark import workspace_tools
p=Path(sys.argv[1]);cap=json.loads((p/'capability.json').read_text());host=cap['host_tools']
tools=list(workspace_tools.WORKSPACE_TOOLS)
if cap['role']=='A2' and hasattr(workspace_tools,'WRITE_FILES_TOOL'):tools.append(workspace_tools.WRITE_FILES_TOOL)
tools+=StageTools(p/'workspace',host).schemas
print(json.dumps([dict(name=t['name'],description=t['description'],inputSchema=t['parameters']) for t in tools]))
'''
for row in summary['rows']:
    data=read(ROOT/row['details']);stage=Path(data['stage'])
    dest=ROOT/'issuance'/Path(row['details']).stem;dest.mkdir(parents=True,exist_ok=True)
    paths={}
    for rel in ('system_prompt.txt','prompt.txt','capability.json','workspace/inputs/brief.md','workspace/inputs/task_packet.json'):
        source=stage/rel
        if not source.exists():continue
        content=source.read_bytes()
        if len(content)>100_000_000:raise ValueError('issued artifact needs splitting')
        target=dest/rel;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(content)
        paths[rel]=dict(archive=str(target.relative_to(ROOT)),bytes=len(content),sha256=hashlib.sha256(content).hexdigest())
    raw=subprocess.check_output([m['execution']['python'],'-c',schema_code,str(stage)],cwd=m['arms'][row['arm']]['project_root'],env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1'))
    schemas=json.loads(raw);(dest/'native_tool_schemas.json').write_text(json.dumps(schemas,indent=2)+'\n')
    index.append(dict(arm=row['arm'],repeat=row['repeat'],role=row['role'],stage=str(stage),files=paths,
        schema_origin='Read-only reconstruction from the actual issued capability using its frozen arm code; no Agent or extra grants',schema_file=str((dest/'native_tool_schemas.json').relative_to(ROOT))))
(ROOT/'issuance_index.json').write_text(json.dumps(index,indent=2)+'\n')
print(json.dumps(dict(stages=len(index))))

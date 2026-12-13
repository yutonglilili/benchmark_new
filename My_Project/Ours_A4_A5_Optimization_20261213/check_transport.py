"""Replay frozen public deliveries through Host serialization; zero model calls."""
import hashlib
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from policies.ours.tool_pool.scripted_stage import delivery_files
from policies.ours.tool_pool.scripted_workflow import initial_brief, tool_schemas
SOURCE=Path('/data-training/lyt/outputs/ours_three_tasks_scripted_o5_i3_w4_20261212_1853/execution')
rows=[]
for task in (11,12,15):
    for outer in range(1,6):
        for role,name in [('A4','programs'),('A5','maintenance')]:
            stage=SOURCE/f'ours/tasks/task_{task}/stages/outer_{outer:02d}'/name
            workspace=stage/'workspace'
            delivery=workspace/'outputs/submission'
            if role=='A4':
                programs=[]
                for folder in sorted(p for p in delivery.iterdir() if p.is_dir()):
                    helpers={str(p.relative_to(folder)):p.read_text() for p in folder.rglob('*.py') if p.name!='policy.py'}
                    programs.append(dict(code=(folder/'policy.py').read_text(),aliases=json.loads((folder/'tool_requirements.json').read_text())['aliases'],helpers=helpers))
                payload=dict(programs=programs)
            else:
                payload=json.loads((delivery/'pool_update.json').read_text())
            compiled=delivery_files(role,payload)
            differences=[]
            for name,raw in compiled.items():
                old=(delivery/name).read_bytes()
                if (json.loads(raw)!=json.loads(old)) if name.endswith('.json') else (raw!=old):
                    differences.append(name)
            cap=json.loads((stage/'capability.json').read_text())['host_tools']
            cap=dict(cap,role=role,workspace=str(workspace),stage_workflow='scripted_v1')
            brief=initial_brief(workspace,cap)
            schemas=tool_schemas(workspace,cap)
            original_packet=json.loads((workspace/'inputs/task_packet.json').read_text())
            parsed=json.loads(brief)
            evidence_preserved=True
            if role=='A5':
                old=original_packet['facts']['maintenance_evidence']['value']
                new=parsed['facts']['maintenance_evidence']
                assert len(old)==len(new)
                for before,after in zip(old,new):
                    restored=dict(after);restored.pop('full_contract_query')
                    restored['contract']=dict(restored['contract'])
                    for field in ('input_schema','output_schema'):
                        if field in before.get('contract',{}):restored['contract'][field]=before['contract'][field]
                    assert restored==before, 'maintenance count/judgment changed'
            if role=='A4':
                assert parsed['facts'].get('program_source')==original_packet['facts'].get('program_source',{}).get('value')
            rows.append(dict(task=task,outer=outer,role=role,evidence_preserved=evidence_preserved,files=len(compiled),differences=differences,
                old_brief_bytes=(stage/'prompt.txt').stat().st_size,new_brief_bytes=len(brief.encode()),
                schemas_bytes=len(json.dumps(schemas).encode()),
                brief_sha256=hashlib.sha256(brief.encode()).hexdigest()))
result=dict(model_calls=0,robot_trials=0,rows=rows,all_equal=all(not r['differences'] for r in rows))
(ROOT/'Ours_A4_A5_Optimization_20261213/transport_audit.json').write_text(json.dumps(result,indent=2))
print(json.dumps(dict(all_equal=result['all_equal'],stages=len(rows),model_calls=0,robot_trials=0)))

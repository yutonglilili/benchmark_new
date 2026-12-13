import json
from pathlib import Path
HERE=Path(__file__).resolve().parent
r=Path('/data-training/lyt/outputs/ours_a45_paired_20261213/a5_effect_scope')
s=Path('/data-training/lyt/outputs/ours_three_tasks_scripted_o5_i3_w4_20261212_1853/execution')
rows=[]
for p in sorted(r.glob('*/repeat_*/independent_A5/ours/tasks/*/stages/*/*/workspace/outputs/submission/pool_update.json')):
 sample,repeat=p.relative_to(r).parts[:2];task=int(sample[4:6]);outer=int(sample[-2:]);proposal=json.loads(p.read_text());packet=json.loads((p.parents[2]/'inputs/task_packet.json').read_text())
 defs=packet['tool_definitions'];offered={d['selection_name'] for d in json.loads((s/f'ours/tasks/task_{task}/outer_{outer:02d}/C_t.json').read_text()).values()};adds=proposal.get('add',[])+[a for pair in proposal.get('replace',[]) for a in pair['new']];removed=proposal.get('remove',[])+[a for pair in proposal.get('replace',[]) for a in pair['old']]
 checks=dict(additions_are_offered=set(adds)<=offered,removals_unlocked=all(a in defs and not defs[a].get('locked') for a in removed),note_aliases_issued=set(proposal.get('notes',{}))<=set(defs),group_aliases_issued=set(proposal.get('groups',{}))<=set(defs))
 rows.append(dict(sample=sample,repeat=repeat,checks=checks,operations={k:proposal.get(k,[]) for k in ('add','remove','replace')},proposal=str(p)))
(HERE/'a5_effect_scope_contract_audit.json').write_text(json.dumps(dict(rows=rows,all_structural_checks_pass=all(all(r['checks'].values()) for r in rows),semantic_review_required=True),indent=2))
print('audited',len(rows))

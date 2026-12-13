"""Count observable read loops; do not infer model private reasoning."""
from collections import Counter
from pathlib import Path
import json
R=Path(__file__).resolve().parent
rows=[]
for arm,folder in [('H8','final_A3_verification'),('H9','final_A3_read_guide_verification')]:
 for n in (1,2):
  cases=Counter();sections=Counter();errors=[];calls=0
  for p in (R/f'{folder}/r{n}/stage_records').rglob('public_actions/*.json'):
   d=json.loads(p.read_text());a=d['function_call']['payload']
   if a['name']!='stage_read':continue
   calls+=1;args=a['arguments'];args=json.loads(args) if isinstance(args,str) else args
   if set(args)=={'arguments'}:args=json.loads(args['arguments'])
   for req in args.get('requests',[]):cases.update(req.get('cases',[]));sections.update(req.get('sections',[]))
   raw=d.get('function_call_output',{}).get('payload',{}).get('output','')
   try:out=json.loads(raw) if isinstance(raw,str) else raw
   except (ValueError,TypeError):out={}
   if out.get('ok') is False:errors.append(dict(arguments=args,error_type=out.get('error_type'),error=out.get('error')))
  if calls or (R/f'{folder}/r{n}/usage_summary.json').exists():
   rows.append(dict(arm=arm,contract=n,stage_read_calls=calls,errors=len(errors),error_details=errors,case_selections=sum(cases.values()),unique_case_ids=len(cases),repeated_case_selections=sum(c-1 for c in cases.values()),repeated_sections={k:v for k,v in sections.items() if v>1}))
(R/'public_read_review.json').write_text(json.dumps(dict(rows=rows,scope='Public stage_read selections including failed requests. A repeated ID may request different fields; this is not an exact repeated-byte count or a causal accounting of tokens.'),ensure_ascii=False,indent=2)+'\n')
print([{k:v for k,v in row.items() if k not in ('error_details','repeated_sections')} for row in rows])

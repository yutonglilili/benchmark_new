from pathlib import Path
import json
for d in Path('/data-training/lyt/outputs/ours_quality_1213_early/quality').glob('*/repeat_1/chain/ours/tasks/*/outer_*/problems/*'):
 p=d/'problem_state.json'
 if not p.exists():continue
 x=json.load(p.open());print(d.parts[-4],len(x['case_plan']),len({r['seed'] for r in x['case_plan'] if r['evaluation_status']=='quality'}),'host_comparison' in x['critic']['parameters'],x['critic']['scoring']['description'][:490])
 for f in sorted(d.glob('inner_*/feedback.json')):
  a=json.load(f.open());print([v['score_q'] for v in a['candidate_summaries']],str(a['round_comparisons'][-1])[:172] if a.get('round_comparisons') else '-')

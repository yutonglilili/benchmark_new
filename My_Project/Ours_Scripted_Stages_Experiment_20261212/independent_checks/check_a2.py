"""Independent probes, using production isolated critic execution and schema checks.

Probe expectations must be written independently for the accepted scientific contract.
The script never modifies frozen code, thresholds, cases or model state.
"""
from pathlib import Path
import argparse,hashlib,json,sys
PROJECT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(PROJECT))
from policies.ours.tool_pool.sandbox import IsolatedCalls
from policies.ours.tool_pool.ours_critic_api import public_case
from policies.ours.tool_pool.validation import validate_input,validate_output
from scripts.ours.experiments.stagewise_replay import read,write


def examine(state,probes,output,*,calls_root=None):
 calls=IsolatedCalls(Path(calls_root) if calls_root else Path(output).parent/(Path(output).stem+'_calls'),python=sys.executable)
 rows=[];by_name={};threshold=state['critic']['scoring']['ready_threshold']
 for probe in probes:
  inputs=probe['inputs'];value=probe['output'];context=probe.get('context',{});refs=probe.get('references',{})
  validate_input(inputs,state['target']['input_schema']);validate_output(value,state['target']['output_schema'])
  request=dict(inputs=public_case(dict(inputs=inputs,context=context)),references=refs,parameters=state['critic']['parameters'])
  required={r['id'] for r in state['critic']['references'] if r['required']}
  classification=calls.execute('classify',state['critic_code'],dict(request,references={k:v for k,v in refs.items() if k in required}))
  assessment=classification.get('assessment',{})
  status=assessment.get('evaluation_status');expected=probe.get('expected_status','quality')
  passed=classification.get('status')=='ok' and status==expected
  score=None;response=None;effects=[]
  if status=='quality' or (status=='expected_rejection' and probe.get('exercise_rejection')):
   response=calls.execute('critic',state['critic_code'],dict(request,output=value));score=response.get('assessment',{}).get('score')
   passed=passed and response.get('status')=='ok' and isinstance(score,(int,float))
   if probe.get('useful') is True:passed=passed and score is not None and score>=threshold
   if probe.get('useful') is False:passed=passed and score is not None and score<threshold
   for checker in state['critic']['effect_checkers']:
    if checker['goal_kind']!='output_quality':continue
    event=dict(checker_id=checker['checker_id'],goal_kind='output_quality',public_context=context,
        subjects=[dict(inputs=inputs,output=value,subject_role=checker.get('subject_role','output'))],
        checkpoint=dict(reached=True,event=checker['checkpoint'],operations=[]))
    effect=calls.execute('effect',state['critic_code'],dict(inputs=event,references=refs,parameters=state['critic']['parameters']))
    actual=effect.get('assessment',{}).get('status')
    want=probe.get('effects',{}).get(checker['name'])
    if want is not None:passed=passed and actual==want and effect.get('status')=='ok'
    effects.append(dict(checker=checker['name'],expected=want,response=effect))
  row=dict(name=probe['name'],basis=probe['basis'],inputs=inputs,output=value,expected_status=expected,
      expected_useful=probe.get('useful'),classification=classification,response=response,effects=effects,score=score,passed=bool(passed))
  rows.append(row);by_name[probe['name']]=row
 for probe in probes:
  if probe.get('must_rank_below'):
   row=by_name[probe['name']];other=by_name[probe['must_rank_below']]
   row['ordering_passed']=row['score'] is not None and other['score'] is not None and row['score']<other['score']
   row['passed']=row['passed'] and row['ordering_passed']
 result=dict(epoch=state.get('epoch_id'),threshold=threshold,rows=rows,passed=all(r['passed'] for r in rows),
     limitations=['Contract-specific public independent probes; no hidden task criteria.','Synthetic inputs do not establish formal coverage or physical action success.','Host suppresses missing-checkpoint effects before calling a checker; these probes only compare reached output-quality events.'])
 write(output,result);return result


def self_check(output):
 from policies.ours.tool_pool.delivery import normalize_critic
 schema=lambda keys:dict(type='object',required=keys,properties={k:dict(type='number') for k in keys},additionalProperties=False)
 target=dict(input_schema=schema(['x','y']),output_schema=dict(normal=schema(['first','second']),rejection=None))
 raw=dict(parameters={},references=[],metrics=[],effects=[dict(name='values',kind='output_quality',checkpoint='subject_output_available')],scoring=dict(direction='higher_is_better',aggregation='seed_balanced_mean',ready_threshold=.9,description='Independent checker fixture; both exact public identities necessary.'))
 critic=normalize_critic(raw,{},'perception')
 code="""def classify_case(case,api):
    return dict(evaluation_status='quality',reason='independent public identities')
def quality(output,inputs):
    return min(max(0.,1.-abs(output['first']-inputs['x'])),max(0.,1.-abs(output['second']-inputs['y'])))
def evaluate(output,case,api):
    return dict(score=quality(output,case.inputs),measurements={})
def check_effect(event,api):
    s=event.subjects[0]
    return dict(status='pass' if quality(s.output,s.inputs)>=.9 else 'fail',measurements={},reason='both identities')
"""
 state=dict(target=target,critic=critic,critic_code=code,epoch_id='checker-fixture')
 probes=[dict(name='normal',inputs={'x':1,'y':2},output={'first':1,'second':2},basis='public identity',useful=True,effects={'values':'pass'}),
         dict(name='wrong_second',inputs={'x':1,'y':2},output={'first':1,'second':3},basis='second must equal public y=2',useful=False,effects={'values':'fail'},must_rank_below='normal')]
 good=examine(state,probes,Path(output)/'correct.json');assert good['passed'],good
 state['critic_code']=state['critic_code'].replace("abs(output['second']-inputs['y'])","0.0")
 bad=examine(state,probes,Path(output)/'omitted_second.json');assert not bad['passed'] and not bad['rows'][1]['passed'],bad
 write(Path(output)/'verification.json',dict(correct_function_passed=True,omitted_necessary_measurement_detected=True))
 print('PASS: correct function accepted; omitted necessary measurement detected')


def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--run');parser.add_argument('--probes');parser.add_argument('--output',required=True);parser.add_argument('--self-check',action='store_true')
 parser.add_argument('--calls-root')
 args=parser.parse_args()
 if args.self_check:self_check(args.output);return
 if not args.run or not args.probes:parser.error('--run and --probes required')
 base=Path(args.run);run=read(base/'result_A2.json')
 if run['status']!='complete':raise ValueError('accepted A2 required')
 state=read(run['details']['state_file']);sub=Path(state['source_submission'])
 for name,sha in state['source_files'].items():
  if hashlib.sha256((sub/name).read_bytes()).hexdigest()!=sha:raise ValueError('accepted bytes changed: '+name)
 result=examine(state,read(args.probes),args.output,calls_root=args.calls_root)
 result.update(source_submission=str(sub),source_files=state['source_files'],probes_sha256=hashlib.sha256(Path(args.probes).read_bytes()).hexdigest())
 write(args.output,result)
 print(json.dumps(dict(passed=result['passed'],probes=len(result['rows']),passed_count=sum(r['passed'] for r in result['rows']))))
if __name__=='__main__':main()

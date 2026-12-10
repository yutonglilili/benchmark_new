"""Small CPU fixtures for the current production protocol; no archived imports."""
from contextlib import contextmanager
from pathlib import Path
import sys
import tempfile
from policies.ours.tool_pool.agent import checker_runtime_files
from policies.ours.tool_pool.delivery import normalize_critic

SCORING = dict(direction='higher_is_better', aggregation='seed_balanced_mean',
               ready_threshold=.9, description='Independent numerical fidelity: 1 is exact, 0 is unusable; mean >= .9.')
TARGET = dict(input_schema={'type':'object'}, input_description='Public dimensionless number x.',
 output_schema={'normal':{'type':'object','required':['value'],'properties':{'value':{'type':'number'}}}, 'rejection':None},
 output_description='Dimensionless value, independently compared with public x.',
 output_handling={'normal':'Use value.','rejection':None}, objective='Compute public x.',primary_Q='perception')
CODE = '''from critic_math import score_result, effect_result
def classify_case(case, api): return dict(evaluation_status='quality',reason='public x available')
def evaluate(output, case, api):
    fidelity=max(0., 1.-abs(output['value']-case.inputs['x']))
    return score_result(fidelity, {'fidelity':fidelity})
def check_effect(event, api):
    if not event.subjects: return effect_result('unknown')
    s=event.subjects[0]
    return effect_result('pass' if s.output['value']==s.inputs['x'] else 'fail')
'''
def config(threshold=.9):
 return normalize_critic(dict(scoring=dict(SCORING,ready_threshold=threshold),metrics=[],references=[],effects=[]),{},'perception')
def fixtures():
 source={'kind':'analytic_literal','explanation':'Independent arithmetic: public x=1; value=1 exact, value=0 wrong.'}
 case={'inputs':{'x':1},'context':{'observation':{'x':1}}}
 return [dict(id=role,role=role,pair_id='fidelity',case=case,output={'value':value},references={},
              expected={'score_min':score,'score_max':score},answer_source=source,_line=i)
         for i,(role,value,score) in enumerate([('worse',0,0),('better',1,1)],1)] + [
 dict(id='extraction',case=case,prepare_from_context=True,references={},expected={'evaluation_status':'quality'},answer_source=source,_line=3),
 dict(id='effect',event=dict(checker_id='goal_1',goal_kind='output_quality',public_context={},
      subjects=[dict(inputs={'x':1},output={'value':1},subject_role='output')],checkpoint={'reached':True,'event':'subject_output_available'}),
      references={},expected={'status':'pass'},answer_source=source,_line=4)]
@contextmanager
def runtime():
 with tempfile.TemporaryDirectory(prefix='ours-score-ready-') as tmp:
  root=Path(tmp); inputs=root/'inputs';inputs.mkdir()
  for name,path in checker_runtime_files().items(): (inputs/name).write_bytes(path.read_bytes())
  old=sys.path[:]; sys.path.insert(0,str(inputs))
  loaded=set(sys.modules)
  try: yield root,inputs
  finally:
   sys.path[:]=old
   for name in set(sys.modules)-loaded:
    file=getattr(sys.modules[name],'__file__',None)
    if file and str(file).startswith(str(inputs)):sys.modules.pop(name,None)

@contextmanager
def critic_workspace():
    """Complete tiny A2 checker package; prepared loader is the only data-source stub."""
    import json, hashlib, importlib
    from types import SimpleNamespace
    with runtime() as (root, inputs):
        st = importlib.import_module('self_test')
        case_data = importlib.import_module('case_data')
        submission = root / 'outputs/submission'
        submission.mkdir(parents=True)
        target = dict(TARGET, context_operations=['read_value'])
        prepare = 'def prepare_inputs(context):\n    return context["observation"]\n'
        for name, data in [('problem.json', {'id':'p01'}), ('stage_context.json',
                {'reference_profiles_file':'profiles.json','formal_tools_file':'tools.json'}),
                ('profiles.json', {}), ('tools.json', {})]:
            (inputs / name).write_text(json.dumps(data))
        bundle = dict(problem={'id':'p01'}, target=target,
            prepare_sha256=hashlib.sha256(prepare.encode()).hexdigest(), preview=[{'case_ref':'one'}])
        (inputs / 'prepared/p01').mkdir(parents=True)
        (inputs / 'prepared/p01/bundle.json').write_text(json.dumps(bundle))
        for name, data in [('target.json', target), ('critic.json',
                dict(scoring=SCORING, metrics=[], references=[], effects=[])),
                ('submit.json', {'status':'prepared'})]:
            (submission / name).write_text(json.dumps(data))
        (submission / 'prepare_inputs.py').write_text(prepare)
        (submission / 'critic.py').write_text(CODE)
        (submission / 'critic_fixtures.jsonl').write_text('\n'.join(json.dumps(f) for f in fixtures()))
        loaded = case_data.CaseRead(SimpleNamespace(inputs={'x':1}, context={'observation':{'x':1}},
            case_id='one', seed=1), None, dict(config=config(), references={}, unavailable={}, assets={}))
        yield root, st, submission, loaded

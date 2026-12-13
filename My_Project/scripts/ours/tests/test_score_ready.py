from unittest.mock import patch
import unittest
from fractions import Fraction
from copy import deepcopy
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from pathlib import Path
from policies.ours.tool_pool.scoring_core import aggregate_exact, aggregate
from policies.ours.tool_pool.validation import candidate_summary
from policies.ours.tool_pool.search import ProblemSearch
from policies.ours.tool_pool.delivery import critic_config
from policies.ours.tool_pool.critic_math import score_result, direction_error, orientation_error_xyzw, distance3, axial_transverse
from score_ready_helpers import SCORING, runtime

def rows(scores):
 return [dict(case_id=str(i),seed=seed,score=score,evaluation_status='scored',hard_contract_ok=True) for i,(seed,score) in enumerate(scores)]
def plan(rs):return [dict(case_id=r['case_id'],seed=r['seed'],evaluation_status='quality') for r in rs]
class ScoreReady(unittest.TestCase):
 def test_exact_seed_balance_and_scales(self):
  rs=rows([(1,0),(1,1),(2,1)]);self.assertEqual(aggregate_exact(rs),Fraction(3,4))
  for scale in [1,10]:
   data=rows([(1,.9*scale)])
   self.assertTrue(candidate_summary(data,plan(data),dict(SCORING,ready_threshold=.9*scale))['ready'])
 def test_threshold_boundary_and_individual_low_case(self):
  for value,expected in [(.8999998,False),(.9,True),(.9000002,True)]:
   rs=rows([(1,value)]);self.assertEqual(candidate_summary(rs,plan(rs),SCORING)['ready'],expected)
  rs=rows([(1,0),(1,1),(1,1),(1,1),(1,1),(1,1),(1,1),(1,1),(1,1),(1,1)])
  self.assertTrue(candidate_summary(rs,plan(rs),SCORING)['ready'])
 def test_exact_rank_and_tie(self):
  s=ProblemSearch.__new__(ProblemSearch);s.critic={'scoring':SCORING,'metrics':[],'parameters':{}};s.champion='a'
  s.result_rows={'a':rows([(1,.8999998)]),'b':rows([(1,.9000002)])};s.case_plan=plan(s.result_rows['a'])
  self.assertEqual(aggregate(s.result_rows['a']),aggregate(s.result_rows['b']));self.assertEqual(s.ranked(),['b','a'])
  s.result_rows['a']=s.result_rows['b'];self.assertEqual(s.ranked(),['a','b'])
 def test_incomplete_errors_and_rejection(self):
  rs=rows([(1,1),(2,1)]);p=plan(rs)
  for invalid in [rs[:1],rs+[rs[0]],rs[:1]+[dict(rs[1],case_id='unknown')], [dict(rs[0],error_domain='candidate'),rs[1]], [dict(rs[0],hard_contract_ok=False),rs[1]]]:
   result=candidate_summary(invalid,p,SCORING);self.assertFalse(result['eligible']);self.assertFalse(result['ready'])
  p[1]['evaluation_status']='expected_rejection';self.assertFalse(candidate_summary(rs,p,SCORING)['eligible'])
 def test_real_search_loop_second_round_and_caps(self):
  for scores,missing,reason,used in [([.5,1],False,'READY',2),([1],False,'READY',1),([.4,.5,.6],False,'MAX_ROUNDS',3),([1],True,'INSUFFICIENT_EVIDENCE',1),([.4,.5,.6],True,'MAX_ROUNDS',3)]:
   with self.subTest(scores=scores,missing=missing),TemporaryDirectory() as tmp:
    s=ProblemSearch.__new__(ProblemSearch);s.root=Path(tmp);s.cap=3;s.target={};s.contract={};s.prepare='';s.feedback={};s.problem_state={};s.preparation_version='p';s.epoch='e';s.versions={'a':(1,0)};s.summaries=[];s.champion=None;s.critic={'scoring':SCORING,'metrics':[],'parameters':{}}
    s.result_rows={};s.case_plan=plan(rows([(1,0)]))
    if missing:s.case_plan.append(dict(case_id='u',seed=2,evaluation_status='unscorable'))
    count=[]
    s.stage='outer_01/problems/p01';s.s=SimpleNamespace(root=s.root)
    from policies.ours.tool_pool.storage import publish
    publish(s.root/'problem_state.json',{'epoch_id':'e'})
    seal=s.root/'sealed';seal.mkdir();publish(s.root/'delivery.json',{'job':'test','files':{}})
    s.stage_call=lambda *args:count.append(args[1]);s.final=lambda:{}
    def score():
     s.result_rows={'a':rows([(1,scores[len(count)-1])])}
     if missing:s.result_rows['a'].append(dict(case_id='u',seed=2,evaluation_status='unscorable',hard_contract_ok=True))
    s.score_all=score
    with patch('policies.ours.tool_pool.search.accepted_submission',return_value=seal):s.run()
    import json
    exit=json.loads((s.root/'search_exit.json').read_text());self.assertEqual((exit['stop_reason'],exit['inner_used']),(reason,used))
 def test_protocol_and_invalid_numbers(self):
  for value in [True,-1,float('inf'),float('nan')]:
   with self.assertRaises(ValueError):score_result(value)
  for threshold in [True,0,-1,float('inf'),None]:
   with self.assertRaises(ValueError):critic_config(dict(metrics=[],scoring=dict(SCORING,ready_threshold=threshold)))
  with self.assertRaises(ValueError):critic_config(dict(metrics=[]))
  with self.assertRaises((TypeError,ValueError)):score_result(1,True,{})
  from policies.ours.tool_pool.ours_critic_api import assessment
  with self.assertRaisesRegex(ValueError,'legacy'):assessment(dict(status='ok',assessment={'score':1,'ready':True,'measurements':{}}))
 def test_stable_math(self):
  for scale in [1e308,1e-308]:
   self.assertEqual(direction_error([scale,0,0],[scale,0,0]),0)
   self.assertEqual(orientation_error_xyzw([0,0,0,scale],[0,0,0,-scale]),0)
  self.assertEqual(distance3([0,0,0],[3,4,0]),5)
  self.assertEqual(axial_transverse([3,4,0],[0,0,0],[1e308,0,0]),(3,4))
  with self.assertRaises(ValueError):distance3([1e308]*3,[-1e308]*3)
 def test_legacy_pool_and_protocol_rejected(self):
  from policies.ours.tool_pool.pool import Pool
  from policies.ours.tool_pool.config import resolve_config
  from policies.ours.tool_pool.storage import publish
  with TemporaryDirectory() as tmp:
   pool=Pool(Path(tmp),[]);self.assertEqual(pool.load(pool.initial)['protocol'],'ours-tool-pool-v11-score-ready')
   publish(Path(tmp)/'snapshots/old.json',{'tools':{},'lineage':{}})
   with self.assertRaisesRegex(RuntimeError,'incompatible'):pool.load('old')
   publish(Path(tmp)/'artifacts/old.json',{'implementation':{}})
   with self.assertRaisesRegex(RuntimeError,'incompatible'):pool.artifact('old')
  with self.assertRaises(ValueError):resolve_config({'protocol_id':'ours-tool-pool-v10-a1-a2'},list(range(12)))
 def test_common_critic_error_invalidates_comparison(self):
  from policies.ours.tool_pool.agent import DeliveryError
  for result in [dict(status='error',error='critic failed'),dict(status='ok',assessment={'score':1,'ready':True,'measurements':{}})]:
   with TemporaryDirectory() as tmp:
    s=ProblemSearch.__new__(ProblemSearch);s.root=Path(tmp);s.s=SimpleNamespace(shared=Path(tmp),pool=SimpleNamespace(artifact=lambda v:{'implementation':{'contract':{'input_schema':{},'output_schema':{'normal':{},'rejection':None}},'public_dependencies':[],'code':'unused'}}))
    s.versions={'v':(1,0)};s.result_rows={};s.outputs={};s.epoch='epoch';s.target={'Q':'motion'};s.critic_code='unused';s.critic={'parameters':{},'metrics':[]};s.cases=[{'case_id':'c','seed':1,'inputs':{},'context':{},'refs':{}}];s.case_plan=[{'case_id':'c','evaluation_status':'quality'}]
    s.s.dependency_files=lambda deps:{}
    s.calls=SimpleNamespace(execute=lambda mode,*args,**kw:dict(status='ok',output={}) if mode=='tool' else result)
    s.preparation_capability={'workspace':str(s.root)};s.problem_state={'source_submission':str(s.root)}
    from policies.ours.tool_pool.storage import publish
    publish(s.root/'inputs/bundle.json',{'preview':[{'case_id':'c','case_ref':'one'}]})
    with patch('policies.ours.tool_pool.preparation.verify_prepared_request',return_value=({}, {'bundle':'bundle.json'})):
     with self.assertRaisesRegex(DeliveryError,'critic implementation failed'):s.score_all()
    self.assertTrue((s.root/'invalid_evaluation.json').is_file());self.assertEqual(s.result_rows,{})
 def test_formal_tool_and_critic_execute_in_real_process_jobs(self):
  import sys
  from policies.ours.tool_pool.sandbox import IsolatedCalls
  from score_ready_helpers import TARGET,CODE,config
  with TemporaryDirectory(dir='/data-training/lyt/outputs',prefix='ours-score-ready-test-') as tmp:
   root=Path(tmp);s=ProblemSearch.__new__(ProblemSearch);s.root=root/'search';s.stage='outer_01/problems/p01';s.summaries=[];s.champion=None
   implementations={name:dict(code='def run(inputs):\n    return {"value":'+value+'}\n',contract=TARGET,public_dependencies=[]) for name,value in [('bad','0'),('good','inputs["x"]')]}
   s.s=SimpleNamespace(shared=root/'library',seed=0,outer=1,pool=SimpleNamespace(artifact=lambda v:dict(implementation=implementations[v])),dependency_files=lambda deps:{})
   s.calls=IsolatedCalls(root/'offline',python=sys.executable,execution_seconds=30)
   s.versions={'bad':(1,0),'good':(1,1)};s.result_rows={};s.result_records={};s.case_records={};s.outputs={};s.epoch='epoch';s.target={'Q':'perception'};s.critic_code=CODE;s.critic=config();s.problem={'id':'p01','use_plan':'Use the value.'};s.q='perception'
   s.cases=[dict(case_id='case',seed=1,inputs={'x':1},context={},refs={})];s.case_plan=plan(s.cases)
   s.score_all();self.assertEqual(s.ranked(),['good','bad'])
   summary=s.feedback['candidate_summaries'];self.assertFalse(summary[0]['ready']);self.assertTrue(summary[1]['ready']);self.assertEqual(summary[1]['score_exact'],'1')
   self.assertTrue(all('ready' not in r for rs in s.result_rows.values() for r in rs))
   from policies.ours.tool_pool.storage import publish
   publish(s.root/'search_exit.json',{'stop_reason':'READY'})
   handoff=s.final()['good'];self.assertEqual(handoff['scoring'],SCORING);self.assertEqual(handoff['stop_reason'],'READY')
   comparison=handoff['selection_comparison']
   self.assertEqual(comparison,s.feedback['round_comparisons'][0])
   self.assertEqual((comparison['shared_scored_cases'],comparison['distinct_scores'],comparison['identical_outputs']),(1,2,0))
   from policies.ours.tool_pool.services import evaluation_projection
   publish(s.s.shared/'epochs/epoch.json',dict(protocol='ours-tool-pool-v11-score-ready',critic=s.critic))
   projected=evaluation_projection(s.s.shared,handoff['evaluation']);self.assertEqual(projected['scoring'],SCORING);self.assertTrue(projected['ranking']['coverage']['ready'])

 def test_aabb_extremes_and_geometric_projection(self):
  import math
  import numpy as np
  from policies.ours.tool_pool.critic_math import boundary_distance
  ordinary=[[-1,-2,-3],[1,2,3]];wide=[[-1e308,-1,-1],[1e308,1,1]];point_box=[[0,0,0],[0,0,0]]
  cases=[([0,0,0],ordinary,-1),([.25,0,0],ordinary,-.75),([3,6,0],ordinary,math.sqrt(20)),([1,0,0],ordinary,0),
      ([1e308,0,0],wide,0),([1e308,2,0],wide,1),([1e308,4,5],wide,5),
      ([0,0,0],[[-1e308]*3,[1e308]*3],-1e308),([0,0,0],point_box,0),([3,4,0],point_box,5),
      ([0,.5,.5],[[0,0,0],[0,1,1]],0),([5e-324,0,0],point_box,5e-324)]
  for point,bounds,expected in cases:
   with self.subTest(point=point,bounds=bounds):
    p,b=np.array(point),np.array(bounds);p0,b0=p.copy(),b.copy()
    self.assertEqual(boundary_distance(p,b),expected);np.testing.assert_array_equal(p,p0);np.testing.assert_array_equal(b,b0)
  for point,bounds in [([1e308,0,0],[[-1e308,-1,-1],[-1e308,1,1]]),([1.3e308,1.3e308,0],point_box),
      ([float('nan'),0,0],ordinary),([float('inf'),0,0],ordinary),([0,0],ordinary),([0,0,0],[[1,1,1],[0,0,0]])]:
   with self.assertRaises(ValueError):boundary_distance(point,bounds)

 def test_controlled_functional_quality_ignores_self_reports_and_matches_online(self):
  # Trusted illustrative critic, with independent literal answers: not an oracle for arbitrary Agent critics.
  from score_ready_helpers import CODE
  code=CODE[:CODE.index('def evaluate')]+'''def functional(output, inputs):
    return max(0.,1.-abs(output['value']-inputs['x']))
def evaluate(output, case, api):
    value=functional(output,case.inputs)
    return score_result(value,{'fidelity':value})
def check_effect(event, api):
    if event.goal_kind=='execution_effect' or not event.subjects or 'x' not in event.subjects[0].inputs:
        return effect_result('unknown')
    subject=event.subjects[0];value=functional(subject.output,subject.inputs)
    return effect_result('pass' if value>=.8 else 'fail',{'fidelity':value})
'''
  with runtime():
   scope={};exec(code,scope)
   case=SimpleNamespace(inputs={'x':1})
   def score(output):return scope['evaluate'](output,case,None)['score']
   self.assertEqual(score({'value':0,'confidence':1,'residual':0}),0)
   self.assertEqual(score({'value':0,'confidence':0,'residual':100}),0)
   self.assertEqual([round(score({'value':v}),2) for v in [1,.9,.7]],[1,.9,.7])
   self.assertEqual(score({'value':1,'confidence':0}),score({'value':1,'confidence':1}))
   event=SimpleNamespace(goal_kind='output_quality',subjects=[SimpleNamespace(inputs={'x':1},output={'value':.9})])
   self.assertEqual(scope['check_effect'](event,None)['measurements'],scope['evaluate'](event.subjects[0].output,case,None)['measurements'])
   for e in [SimpleNamespace(goal_kind='output_quality',subjects=[]),SimpleNamespace(goal_kind='execution_effect',subjects=event.subjects)]:
    self.assertEqual(scope['check_effect'](e,None)['status'],'unknown')

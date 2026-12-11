from copy import deepcopy
import json
import unittest
from policies.ours.tool_pool.views import preparation_brief,feedback_brief,task_packet,render_brief

class VolumeProjection(unittest.TestCase):
    def test_preparation_is_display_only_and_does_not_invent_counts(self):
        value=dict(problems=[dict(problem=dict(id='p01',Q='perception',problem='estimate',use_plan='consume',tool_goal={'function':'f','input_schema':{'large':'x'*1000}}),status='prepared',candidate_issues=[{'judgment':'x'*20000}],source_contexts=['hash']*1000)])
        original=deepcopy(value);short=preparation_brief(value,'previous_preparation')
        self.assertEqual(value,original);self.assertLess(len(json.dumps(short)),len(json.dumps(value))//3)
        self.assertNotIn('score',short['problems'][0]);self.assertNotIn('quality_count',short['problems'][0])
    def test_all_candidate_formal_results_preserved_long_feedback_reduced(self):
        summaries=[dict(version=str(i),inner=2,score=.1*i,eligible=True,ready=False,quality_count=10,rejection_count=2,unscorable_count=1,ready_threshold=.9) for i in range(3)]
        rows=[dict(version='1',label='regress',evaluation_status='scored',case_id=str(i),score=.1,output={'array':'x'*10000},measurements={'error':3},file='diagnostics/'+str(i)+'.json') for i in range(12)]
        value=dict(candidate_summaries=summaries,diagnostics=rows,errors=[],epoch_id='epoch')
        original=deepcopy(value);short=feedback_brief(value)
        self.assertEqual(value,original);self.assertEqual(short['candidate_summaries'],summaries)
        self.assertEqual(short['diagnostics']['groups'][0]['published_diagnostic_count'],12)
        self.assertLess(len(json.dumps(short)),len(json.dumps(value))//10)
    def test_a3_catalog_coverage_and_full_contract_authority(self):
        target=dict(objective='scalar',context_operations=['read_value'],input_schema={'type':'object'})
        contract={'input_schema':{'required':['x']},'output_schema':{'normal':{},'rejection':None}}
        docs=dict(target=target,contract=contract,formal_tools={str(i):dict(name=n,locked=True,signature=n+'()',contract={'description':n,'details':'x'*1000}) for i,n in enumerate(['read_value','unrelated'])})
        packet=task_packet('test','A3',dict(target_file='target.json',contract_file='contract.json',formal_tools_file='tools.json'),docs,{})
        before=deepcopy(packet);brief=render_brief(packet)
        self.assertEqual(packet,before);self.assertEqual(packet['facts']['contract']['value'],contract)
        for alias in packet['tool_definitions']:self.assertIn(alias,brief)
        self.assertIn('Required dependency contracts',brief)

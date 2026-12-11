from copy import deepcopy
import json
import unittest

from policies.ours.tool_pool.views import preparation_brief


class PreparationBrief(unittest.TestCase):
    def test_all_distinct_judgments_and_candidate_associations_survive(self):
        same={'field':'limitations','judgment':['No actual action evidence.','Output quality alone is insufficient.']}
        other={'field':'limitations','judgment':['Necessary output is sometimes missing.']}
        issues=[dict(same,candidate='c1',source_stage='inner_01'),
                dict(same,candidate='c2',source_stage='inner_01'),
                dict(other,candidate='c1',source_stage='inner_02')]
        original=dict(prepared=1,problem_count=1,problems=[dict(problem={'id':'p01','tool_goal':{'outputs':'necessary output'}},
            status='prepared',known_issues=['Missing independent measurement.'],candidate_issues=issues,
            source_contexts=[['execution_'+str(i),'capture_'+str(i)] for i in range(100)])])
        before=deepcopy(original)
        result=preparation_brief(original,'previous_preparation')
        row=result['problems'][0]
        reconstructed=[]
        for group in row['candidate_issues']:
            content={k:v for k,v in group.items() if k!='candidate_sources'}
            reconstructed.extend(dict(content,**association) for association in group['candidate_sources'])
        self.assertEqual(reconstructed,issues)
        self.assertEqual(row['known_issues'],original['problems'][0]['known_issues'])
        self.assertEqual(row['problem'],original['problems'][0]['problem'])
        self.assertEqual(row['source_context_count'],100)
        self.assertEqual(row['source_contexts_query'],{'sections':['previous_preparation']})
        self.assertEqual(original,before)
        self.assertLess(len(json.dumps(result)),len(json.dumps(original)))

    def test_failed_preparation_keeps_failure_and_zero_problem_is_valid(self):
        value={'problems':[{'problem':{'id':'p01'},'status':'failed','failure':{'reason':'invalid critic'}}]}
        result=preparation_brief(value,'problem_preparation_summary')
        self.assertEqual(result['problems'],value['problems'])
        self.assertEqual(preparation_brief({'problems':[]},'previous_preparation')['problems'],[])


if __name__=='__main__':unittest.main()

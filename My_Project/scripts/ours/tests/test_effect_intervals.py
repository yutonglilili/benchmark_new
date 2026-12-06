from test_tool_pool import tool_contract, critic_contract
"""Actual outputs and operation checkpoints determine each effect's subjects."""
from types import SimpleNamespace
import unittest

from test_tool_pool import work, PYTHON, trace_row
from policies.ours.tool_pool.effects import classify
from policies.ours.tool_pool.sandbox import IsolatedCalls
from policies.ours.tool_pool.storage import identity, publish


class EffectIntervals(unittest.TestCase):
    def classify(self, spec, calls):
        root=work()
        critic=dict(metrics=[],effect_checkers=[dict(goal_id='goal',checker_id='goal',Q='motion',
            goal_kind='output_quality',checkpoint='subject_output_available',subject_role='output',
            reference_ids=[]) | spec],references=[],parameters={})
        epoch=dict(critic=critic,code='def check_effect(event,api): return {"status":"pass"}\n',contract=tool_contract({}))
        epoch_id=identity(epoch);publish(root/'epochs'/(epoch_id+'.json'),epoch)
        final=dict(version='v',epoch_id=epoch_id);ev=identity(final)
        publish(root/'evaluations'/(ev+'.json'),final)
        publish(root/'monitor.json',dict(calls=calls))
        publish(root/'trace.json',dict(monitor_ref=str(root/'monitor.json')))
        service=SimpleNamespace(shared=root,calls=IsolatedCalls(root/'offline',python=PYTHON))
        return classify(service,trace_row(root/'trace.json',root/'monitor.json',execution='execution'),
                        dict(registry=dict(sites=[dict(call_site='v',version='v',evaluation=ev,epoch_id=epoch_id)])))[1]

    @staticmethod
    def row(name, role, number, event):
        return dict(invocation_id=name,version='v',call_site='v',scope='scope',call_no=number,
                    status='returned',inputs={},output={},context={},subject_role=role,consumers=[event])

    def test_joint_ignores_unrelated_outputs_and_uses_its_last_actual_return(self):
        event=dict(uses=['center','angle','unrelated'],operations=[],completed=False,checkpoint='scope_end')
        rows=[self.row('center','center',1,event),self.row('angle','angle',2,event),
              self.row('unrelated','output',99,event)]
        effects=self.classify(dict(subject_roles=['center','angle']),rows)
        self.assertEqual(len(effects),1)
        self.assertEqual(effects[0]['subjects'],['angle','center'])
        self.assertEqual(effects[0]['checkpoint_ref'],'angle')
        self.assertEqual(effects[0]['status'],'pass')

    def test_completed_scope_and_completed_operation_are_distinct_checkpoints(self):
        event=dict(uses=['output'],operations=[dict(name='move',capture_id='after_move')],
                   completed=False,checkpoint='scope_end')
        rows=[self.row('output','output',1,event)]
        # A later policy exception does not erase the operation that already happened.
        after=self.classify(dict(goal_kind='execution_effect',checkpoint='after_move'),rows)
        self.assertEqual(after[0]['status'],'pass')
        completed=self.classify(dict(goal_kind='execution_effect',checkpoint='consumer_completed'),rows)
        self.assertEqual(completed[0]['status'],'unknown')

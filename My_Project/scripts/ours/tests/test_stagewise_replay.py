import json
from pathlib import Path
import tempfile
import unittest
from scripts.ours.experiments.stagewise_replay import run_root,arm_config
from scripts.ours.experiments.workload import ledger,host_activity

class Replay(unittest.TestCase):
    def test_scripted_checks_count_host_receipts_and_preserve_failed_attempts(self):
        with tempfile.TemporaryDirectory() as d:
            stage=Path(d)
            def save(path,value):
                path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value))
            for name,phase,response in [('design','design',{'preparation':{'case_count':3},'ok':True}),
                ('bad','critic',None),('good','critic',{'check':{'passed':True,'cached':False},'ok':True}),
                ('again','critic',{'check':{'passed':True,'cached':True},'ok':True})]:
                p=stage/'scripted/attempts'/name
                save(p/'model_payload.json',{'phase':phase,'payload':{}})
                if response is not None:save(p/'result.json',{'response':response})
            for name,passed in [('failure',False),('success',True)]:
                save(stage/'host_checks/runs'/name/'receipt.json',dict(passed=passed,state='complete',returncode=0))
            result=host_activity(stage);metrics=result['metrics']
            self.assertEqual(metrics['scripted_delivery_attempts'],4)
            self.assertEqual(metrics['host_self_test_executions'],2)
            self.assertEqual(metrics['host_self_test_failed'],1)
            self.assertEqual(metrics['host_self_test_cached'],1)
            self.assertIsNone(next(r for r in result['deliveries'] if r['attempt']=='bad')['ok'])

    def test_scripted_tool_milestones_do_not_falsely_report_removed_self_test(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'session.jsonl'
            rows=[dict(type='response_item',timestamp='2026-01-01T00:00:00Z',payload=dict(type='function_call',name='stage_deliver',call_id='c',arguments=json.dumps({'phase':'critic','payload':{}}))),
                  dict(type='response_item',timestamp='2026-01-01T00:00:01Z',payload=dict(type='function_call_output',call_id='c',output=json.dumps({'ok':True,'check':{'passed':True}})))]
            f.write_text('\n'.join(map(json.dumps,rows)))
            result=ledger([f])
            self.assertIn('deliver_critic',result['milestones'])
            self.assertIn('self_test_success',result['milestones'])
            self.assertEqual(result['metrics']['self_test_calls'],0)

    def test_roots_isolate_old_contract_and_share_accepted_new_a2(self):
        m={'output_root':'/tmp/replay'}
        a2=run_root(m,'E0','sample',1,'A2','independent')
        chain=run_root(m,'E0','sample',1,'A2','chain-from-a2')
        self.assertEqual(a2,chain)
        paths=[a2,run_root(m,'E0','sample',1,'A3','independent'),run_root(m,'E0','sample',1,'A1','independent'),run_root(m,'E1','sample',1,'A2','independent'),run_root(m,'E0','sample',2,'A2','independent')]
        self.assertEqual(len(set(paths)),5)
    def test_numeric_receipts_deduplicate_compaction_and_preserve_unknown(self):
        with tempfile.TemporaryDirectory() as d:
            file=Path(d)/'session.jsonl'
            rows=[dict(type='token_usage_record',timestamp='2026-01-01T00:00:00Z',payload=dict(response_id='one',usage=dict(input_tokens=100,output_tokens=4,total_tokens=104))),dict(type='compacted',timestamp='2026-01-01T00:00:01Z',payload=dict(compaction_response_id='one')),dict(type='token_usage_record',timestamp='2026-01-01T00:00:02Z',payload=dict(response_id='two',usage=dict(input_tokens=50,output_tokens=2,total_tokens=52,cached_input_tokens=20)))]
            file.write_text('\n'.join(map(json.dumps,[*rows,rows[0]])))
            result=ledger([file]);m=result['metrics']
            self.assertEqual(m['responses'],2);self.assertEqual(m['business_responses'],1);self.assertEqual(m['total_tokens'],156)
            self.assertIsNone(m['cached_input_tokens']);self.assertEqual(result['compaction_windows'][0]['next_business_input'],50)

    def test_report_retains_non_e_arm_and_repair_without_api_key(self):
        from unittest.mock import patch
        from scripts.ours.experiments.workload import report
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);stage=root/'V2/sample/repeat_1/chain/ours/tasks/task_1/stages/target'
            workspace=stage/'workspace';workspace.mkdir(parents=True)
            (stage/'capability.json').write_text(json.dumps(dict(role='A2',stage='target')))
            calls=stage.parents[1]/'model/calls'
            for jid,parent,idx in [('initial',None,0),('repair','initial',1)]:
                p=calls/jid;p.mkdir(parents=True)
                (p/'request.json').write_text(json.dumps(dict(job_id=jid,parent_job=parent,repair_index=idx,
                    model=dict(api_key_env='ABSENT_TEST_KEY',context_window=131072),workspace=str(workspace),conversation_root=str(root/'conversation'))))
                (p/'response.json').write_text(json.dumps(dict(payload=dict(terminal_reason='completed' if idx else 'cli_error',usage_unknown=True))))
            with patch.dict('os.environ',{'ROBOLAB_CODEX_RUNTIME_DIR':str(root/'runtime')},clear=True):
                result=report(dict(output_root=str(root),arms={'V2':{}},execution={}))
            rows=json.loads((root/'analysis/summary.json').read_text())['rows']
            self.assertEqual(result['stage_count'],1)
            self.assertEqual(rows[0]['job_count'],2);self.assertEqual(rows[0]['repair_index'],1)
            self.assertIsNone(rows[0]['total_tokens']);self.assertFalse(rows[0]['usage_complete'])

    def test_phase_boundaries_use_time_across_initial_and_repair_files(self):
        with tempfile.TemporaryDirectory() as d:
            files=[]
            for second in (2,1):
                file=Path(d)/('attempt'+str(second)+'.jsonl')
                events=[dict(type='response_item',timestamp=f'2026-12-11T00:00:0{second}Z',payload=dict(type='function_call',name='self_test',call_id=str(second),arguments='{}')),
                    dict(type='response_item',timestamp=f'2026-12-11T00:00:0{second}.5Z',payload=dict(type='function_call_output',call_id=str(second),output=json.dumps(dict(passed=True))))]
                file.write_text('\n'.join(map(json.dumps,events)));files.append(file)
            result=ledger(files)
            self.assertEqual(result['milestones']['self_test'],'2026-12-11T00:00:01Z')
            self.assertEqual(result['milestones']['self_test_success'],'2026-12-11T00:00:01.5Z')

    def test_checked_identity_binds_configuration_not_schedule(self):
        from unittest.mock import patch
        from copy import deepcopy
        from scripts.ours.experiments.stagewise_replay import check_binding
        m=dict(arms={'E0':{'commit':'frozen'}},source_execution={'path':'/tmp/source'},
            source_inputs={'files':{'a':'sha'}},samples={'s':{}},execution={'python':'python'},schedule=[])
        with patch('scripts.ours.experiments.stagewise_replay.arm_config',return_value={'model':{'x':1},'deployment':{'python':'p'}}),patch('policies.ours.tool_pool.agent.stage_runtime_revision',return_value='runtime'):
            before=check_binding(m,'E0');m['schedule'].append({'new':'run'})
            self.assertEqual(before,check_binding(m,'E0'))
            m['source_inputs']['files']['a']='same length new bytes'
            self.assertNotEqual(before,check_binding(m,'E0'))

    def test_source_content_change_with_same_length_changes_inventory(self):
        from scripts.ours.experiments.stagewise_replay import source_inputs
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'resolved.json').write_text('{}')
            task=root/'ours/tasks/task_1';task.mkdir(parents=True);(task/'task_manifest.json').write_text('{}')
            stage=root/'stage';(stage/'workspace/inputs').mkdir(parents=True)
            (stage/'capability.json').write_text(json.dumps(dict(role='A3',files={'inputs/value':4})))
            p=stage/'workspace/inputs/value';p.write_bytes(b'left')
            m=dict(source_execution={'path':str(root)},samples={'s':dict(task=1,stages={'A3':'stage'})})
            before=source_inputs(m);p.write_bytes(b'rite');after=source_inputs(m)
            self.assertEqual(before['file_count'],after['file_count']);self.assertNotEqual(before['files_sha256'],after['files_sha256'])

    def test_report_accounts_all_repair_responses_using_saved_session_without_key(self):
        from unittest.mock import patch
        from scripts.ours.experiments.workload import report
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);stage=root/'C64/sample/repeat_1/chain/ours/tasks/task_1/stages/target'
            workspace=stage/'workspace';workspace.mkdir(parents=True)
            (stage/'capability.json').write_text(json.dumps(dict(role='A2',stage='target')))
            calls=stage.parents[1]/'model/calls'
            for jid,parent,idx in [('initial',None,0),('repair','initial',1)]:
                p=calls/jid;p.mkdir(parents=True)
                (p/'request.json').write_text(json.dumps(dict(job_id=jid,parent_job=parent,repair_index=idx,
                    model=dict(api_key_env='ABSENT_TEST_KEY',context_window=131072),workspace=str(workspace),conversation_root=str(root/'conversation'))))
                (p/'response.json').write_text(json.dumps(dict(payload=dict(terminal_reason='completed',usage_unknown=False,session_id='thread',provider_response_ids=[jid]))))
            session=root/'runtime/home/sessions/2026/12/11/rollout-thread.jsonl';session.parent.mkdir(parents=True)
            events=[dict(type='token_usage_record',timestamp='2026-12-11T00:00:0'+str(i)+'Z',payload=dict(response_id=jid,usage=dict(input_tokens=100+100*i,output_tokens=7,total_tokens=107+100*i))) for i,jid in enumerate(['initial','repair'])]
            session.write_text('\n'.join(map(json.dumps,events+[events[0]])))
            with patch.dict('os.environ',{'ROBOLAB_CODEX_RUNTIME_DIR':str(root/'runtime')},clear=True):
                report(dict(output_root=str(root),arms={'C64':{}},execution={}))
            row=json.loads((root/'analysis/summary.json').read_text())['rows'][0]
            self.assertEqual(row['responses'],2);self.assertEqual(row['total_tokens'],314)
            self.assertTrue(row['usage_complete']);self.assertEqual(row['job_count'],2)

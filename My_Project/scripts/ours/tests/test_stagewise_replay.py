import json
from pathlib import Path
import tempfile
import unittest
from scripts.ours.experiments.stagewise_replay import run_root,arm_config
from scripts.ours.experiments.workload import ledger

class Replay(unittest.TestCase):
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

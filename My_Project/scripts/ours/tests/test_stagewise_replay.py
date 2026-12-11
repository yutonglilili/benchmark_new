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

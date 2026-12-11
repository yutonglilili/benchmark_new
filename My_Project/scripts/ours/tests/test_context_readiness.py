import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.ours.experiments.context_readiness import (
    CONTEXT_MATRIX, COMPARISONS, estimate_initial_context,
)
from scripts.ours.experiments.stagewise_replay import check_binding


class ContextReadiness(unittest.TestCase):
    def test_capacity_comparisons_keep_compaction_threshold_fixed(self):
        for row in COMPARISONS:
            baseline, candidate = CONTEXT_MATRIX[row['baseline']], CONTEXT_MATRIX[row['candidate']]
            self.assertEqual([key for key in baseline if baseline[key] != candidate[key]], [row['changed']])
        self.assertEqual(CONTEXT_MATRIX['L64']['context_window'], 65536)
        self.assertEqual(CONTEXT_MATRIX['L32']['context_window'], 32768)
        self.assertEqual(CONTEXT_MATRIX['C64']['context_window'], 131072)

    def test_crossing_compaction_threshold_does_not_reject_capacity(self):
        result = estimate_initial_context(dict(provider='codex_cli',context_window=2048,auto_compact_token_limit=512),
            system_prompt='instructions',prompt='complete contract ' * 40,tool_schemas=[],
            policy=dict(planning_reserve_tokens=128,envelope_reserve_tokens=128))
        self.assertEqual(result['status'], 'fits_conservative_estimate')
        self.assertTrue(result['estimated_initial_compaction_risk'])
        self.assertEqual(result['native_value'],'unknown')
        self.assertFalse(result['truncated'])

    def test_byte_proxy_overflow_is_pending_not_proven_failure(self):
        prompt = 'required contract ' * 1000
        result = estimate_initial_context(dict(provider='codex_cli',context_window=8192,auto_compact_token_limit=4096),
            system_prompt='system',prompt=prompt,tool_schemas=[],
            policy=dict(planning_reserve_tokens=128,envelope_reserve_tokens=128))
        self.assertEqual(result['status'],'needs_tokenizer_verification')
        self.assertEqual(result['component_sha256']['prompt'],hashlib.sha256(prompt.encode()).hexdigest())
        self.assertEqual(result['component_bytes']['prompt'],len(prompt.encode()))

    def test_admission_policy_changes_binding_but_schedule_does_not(self):
        manifest=dict(arms={'C48':{}},source_execution={},samples={},source_inputs={},execution={},schedule=[])
        with patch('scripts.ours.experiments.stagewise_replay.arm_config',return_value=dict(model={},deployment={})), \
                patch('policies.ours.tool_pool.agent.stage_runtime_revision',return_value='runtime'):
            old=check_binding(manifest,'C48')
            manifest['context_admission']=dict(planning_reserve_tokens=8192,envelope_reserve_tokens=2048)
            checked=check_binding(manifest,'C48')
            self.assertNotEqual(old,checked)
            manifest['schedule'].append({'repeat':2})
            self.assertEqual(checked,check_binding(manifest,'C48'))
            manifest['context_admission']['planning_reserve_tokens']=4096
            self.assertNotEqual(checked,check_binding(manifest,'C48'))

    def test_local_tokenizer_identity_and_complete_input(self):
        try:
            from tokenizers import Tokenizer
            from tokenizers.models import WordLevel
            from tokenizers.pre_tokenizers import Whitespace
        except ImportError:
            self.skipTest('optional local tokenizer package unavailable')
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'tokenizer.json'
            tokenizer=Tokenizer(WordLevel({'[UNK]':0,'required':1,'contract':2},unk_token='[UNK]'))
            tokenizer.pre_tokenizer=Whitespace()
            tokenizer.save(str(path))
            policy=dict(planning_reserve_tokens=128,envelope_reserve_tokens=128,
                        tokenizer_json=dict(path=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
            args=dict(system_prompt='system',prompt='required contract '*1000,tool_schemas=[],policy=policy)
            model=dict(provider='codex_cli',name='test-model',context_window=4096,auto_compact_token_limit=2048)
            result=estimate_initial_context(model,**args)
            self.assertEqual(result['status'],'needs_tokenizer_model_verification')
            policy['tokenizer_json'].update(model_name='test-model',model_match_verified=True,
                verification_evidence='Unit-test fixture model uses this exact WordLevel tokenizer; not production evidence.')
            result=estimate_initial_context(model,**args)
            self.assertEqual(result['status'],'fits_tokenizer_estimate')
            self.assertGreater(result['input_tokens_estimate'],2000)
            self.assertEqual(result['native_value'],'unknown')
            policy['tokenizer_json']['model_name']='other-model'
            with self.assertRaisesRegex(ValueError,'different model'):
                estimate_initial_context(model,**args)
            policy['tokenizer_json']['model_name']='test-model'
            path.write_text('{}')
            with self.assertRaisesRegex(ValueError,'identity changed'):
                estimate_initial_context(model,**args)


if __name__ == '__main__':
    unittest.main()

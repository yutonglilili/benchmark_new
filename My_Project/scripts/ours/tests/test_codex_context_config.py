import json
from pathlib import Path
import tempfile
import unittest
from robolab.benchmark.model_runtime import resolve_model
from robolab.benchmark.codex_cli_agent import _benchmark_codex_home

class ContextConfig(unittest.TestCase):
    def test_default_overrides_capacity_and_thread_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            homes=[]
            for limit,expected in [(None,104857),(65536,65536),(49152,49152)]:
                model=resolve_model(dict(profile='codex_deepseek',auto_compact_token_limit=limit))
                env=dict(BENCHMARK_CODEX_PROVIDER=json.dumps(model),DEEPSEEK_API_KEY='fixture-only',ROBOLAB_CODEX_RUNTIME_DIR=folder,BENCHMARK_CONVERSATION_ROOT='same-conversation')
                result=_benchmark_codex_home(Path(folder)/'workspace',env)
                home=result[0] if isinstance(result,tuple) else result
                homes.append(str(home))
                text=(Path(home)/'config.toml').read_text()
                self.assertIn('model_auto_compact_token_limit = '+str(expected),text)
                self.assertIn('model_context_window = 131072',text)
            self.assertEqual(len(set(homes)),3)
    def test_invalid_explicit_and_profile_limits(self):
        for limit in [True,False,0,-1,131072,131073,'65536',65536.0]:
            for settings in [dict(profile='codex_deepseek'),dict(provider='codex_cli',context_window=131072)]:
                with self.subTest(limit=limit,settings=settings),self.assertRaises(ValueError):
                    resolve_model(dict(settings,auto_compact_token_limit=limit))

    def test_codex_capacity_is_validated_even_with_default_compaction(self):
        for capacity in [True,False,None,0,-1,'131072',131072.0]:
            with self.subTest(capacity=capacity),self.assertRaises(ValueError):
                resolve_model(dict(provider='codex_cli',context_window=capacity,auto_compact_token_limit=None))

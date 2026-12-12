import json
from pathlib import Path
import tempfile
import unittest
from robolab.benchmark.model_runtime import resolve_model
from robolab.benchmark.codex_cli_agent import _benchmark_codex_home

class ContextConfig(unittest.TestCase):
    def test_scripted_tool_batch_has_explicit_display_limit_and_separate_home(self):
        with tempfile.TemporaryDirectory() as folder:
            model=resolve_model(dict(profile='codex_deepseek'))
            env=dict(BENCHMARK_CODEX_PROVIDER=json.dumps(model),DEEPSEEK_API_KEY='fixture-only',ROBOLAB_CODEX_RUNTIME_DIR=folder)
            legacy=Path(_benchmark_codex_home(Path(folder)/'workspace',env))
            scripted=Path(_benchmark_codex_home(Path(folder)/'workspace',dict(env,BENCHMARK_TOOL_OUTPUT_LIMIT='131072')))
            self.assertNotEqual(legacy,scripted)
            self.assertEqual(json.loads((legacy/'models.json').read_text())['models'][0]['truncation_policy']['limit'],10000)
            self.assertEqual(json.loads((scripted/'models.json').read_text())['models'][0]['truncation_policy']['limit'],131072)
            with self.assertRaises(ValueError):
                _benchmark_codex_home(Path(folder)/'workspace',dict(env,BENCHMARK_TOOL_OUTPUT_LIMIT='131073'))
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
        for capacity in [True,False,None,0,1,-1,'131072',131072.0]:
            with self.subTest(capacity=capacity),self.assertRaises(ValueError):
                resolve_model(dict(provider='codex_cli',context_window=capacity,auto_compact_token_limit=None))

    def test_small_capacity_profiles_reach_toml_catalog_and_isolated_home(self):
        with tempfile.TemporaryDirectory() as folder:
            homes=[]
            for capacity,limit in [(131072,49152),(65536,49152),(131072,24576),(32768,24576)]:
                model=resolve_model(dict(profile='codex_deepseek',context_window=capacity,auto_compact_token_limit=limit))
                env=dict(BENCHMARK_CODEX_PROVIDER=json.dumps(model),DEEPSEEK_API_KEY='fixture-only',
                    ROBOLAB_CODEX_RUNTIME_DIR=folder,BENCHMARK_CONVERSATION_ROOT='same-conversation')
                home=Path(_benchmark_codex_home(Path(folder)/'workspace',env));homes.append(home)
                config=(home/'config.toml').read_text()
                self.assertIn('model_context_window = '+str(capacity),config)
                self.assertIn('model_auto_compact_token_limit = '+str(limit),config)
                catalog=json.loads((home/'models.json').read_text())['models'][0]
                self.assertEqual(catalog['context_window'],capacity)
                self.assertEqual(catalog['max_context_window'],capacity)
            self.assertEqual(len(set(homes)),4)

    def test_direct_native_home_rejects_invalid_context_before_writing(self):
        with tempfile.TemporaryDirectory() as folder:
            model=resolve_model(dict(profile='codex_deepseek'))
            model.update(context_window=32768,auto_compact_token_limit=49152)
            env=dict(BENCHMARK_CODEX_PROVIDER=json.dumps(model),DEEPSEEK_API_KEY='fixture-only',ROBOLAB_CODEX_RUNTIME_DIR=folder)
            with self.assertRaises(ValueError):
                _benchmark_codex_home(Path(folder)/'workspace',env)
            self.assertEqual(list(Path(folder).iterdir()),[])

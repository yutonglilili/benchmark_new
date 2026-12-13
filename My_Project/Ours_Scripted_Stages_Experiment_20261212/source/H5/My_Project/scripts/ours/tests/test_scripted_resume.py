"""Resume accepted A2 without treating tool presentation as scientific capability."""
import copy
import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from policies.ours.tool_pool.search import ProblemSearch
from policies.ours.tool_pool.agent import DeliveryError


class ReachedPreparedLoader(Exception): pass


class ScriptedResumeTests(unittest.TestCase):
    def test_recovery_ignores_only_transport_metadata_and_keeps_binding_checks(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);sub=root/'sealed';sub.mkdir()
            (sub/'critic.py').write_text('independent expectation')
            source_hash=hashlib.sha256((sub/'critic.py').read_bytes()).hexdigest()
            search=ProblemSearch.__new__(ProblemSearch)
            search.problem={'id':'p01'};search.stage='outer_02/problems/p01'
            search.packet={'problem_identity':'p'};search.contexts=SimpleNamespace(digest='source')
            search.s=SimpleNamespace(root=root)
            capability=dict(role='A2',workspace=str(root/'workspace'),source_identity='source',root=str(root/'prepared'))
            state=dict(problem=search.problem,problem_identity='p',source_identity='source',preparation_version='v',
                preparation_capability=dict(capability,preparation_version='v'),source_submission=str(sub.resolve()),
                source_stage=search.stage+'/target_critic',source_files={'critic.py':source_hash})
            issued=dict(capability,stage_workflow='scripted_v1',validator_revision='validator')
            with patch('policies.ours.tool_pool.search.accepted_submission',return_value=sub), \
                 patch('policies.ours.tool_pool.search.read_json',return_value={'host_tools':issued}), \
                 patch('policies.ours.tool_pool.preparation.load_prepared',side_effect=ReachedPreparedLoader) as loader:
                with self.assertRaises(ReachedPreparedLoader): search.load_state(state)
                self.assertEqual(loader.call_args.args[0],state['preparation_capability'])
                for field in ['root','source_identity','workspace']:
                    original=issued[field];issued[field]='changed'
                    with self.assertRaises(DeliveryError): search.load_state(state)
                    issued[field]=original
                (sub/'critic.py').write_text('modified scientific code')
                with self.assertRaisesRegex(DeliveryError,'sources changed'):search.load_state(state)


if __name__=='__main__':unittest.main()

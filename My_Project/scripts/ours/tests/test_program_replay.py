import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from policies.ours.tool_pool.pool import Pool
from policies.ours.tool_pool.storage import identity, publish
from scripts.ours.experiments.stagewise_replay import replay_program_stage


class ProgramReplay(unittest.TestCase):
    def fixture(self, root):
        source=root/'source'
        outer=source/'ours/tasks/task_1/outer_02'
        pool=Pool(root/'branch/library',[dict(tool_id='public@1',name='public')])
        candidates={'new':dict(version='new',evaluation='evaluation',selection_name='candidate_01')}
        publish(pool.root/'artifacts/new.json',dict(protocol=pool.load(pool.initial)['protocol'],card={'description':'candidate'}))
        stats={'new':{'calls':0,'status':'unobserved'}}
        publish(outer/'deployment_manifest.json',dict(base_pool_ref=pool.initial))
        publish(outer/'maintenance_receipt.json',dict(before=pool.initial,statistics=identity(stats),wave='real-wave'))
        publish(outer/'C_t.json',candidates)
        draft=root/'draft'
        publish(draft/'pool_update.json',dict(add=['candidate_01'],remove=[],notes={'candidate_01':'Unobserved; no claim of task benefit.'}))
        called=[]
        def run(*args,**kwargs):
            called.append(args[1])
            return kwargs['accept'](draft)
        svc=SimpleNamespace(pool=pool,root=root/'branch/task',stages=SimpleNamespace(run=run),
                            stage_capability=lambda stage,role:dict(stage=stage,role=role))
        manifest=dict(source_execution=dict(path=str(source)),samples={'s':dict(task=1,outer=2)})
        packet=dict(candidates=candidates,formal_tools=pool.load(pool.initial)['tools'],execution_stats=stats)
        return manifest,svc,packet,called,source

    def test_real_pool_transaction_preserves_public_api_and_source(self):
        with tempfile.TemporaryDirectory() as directory:
            m,svc,packet,called,source=self.fixture(Path(directory))
            before={str(p):p.read_bytes() for p in source.rglob('*.json')}
            result=replay_program_stage(m,'s','A5',svc,packet,{})
            self.assertEqual(called,['A5'])
            self.assertEqual(result['delta']['add'],['new'])
            self.assertEqual(result['robot_trials'],0)
            snapshot=svc.pool.load(result['after'])
            self.assertEqual(snapshot['tools']['public@1'],packet['formal_tools']['public@1'])
            self.assertIn('Unobserved',snapshot['tools']['new']['card']['experience'])
            self.assertEqual(before,{str(p):p.read_bytes() for p in source.rglob('*.json')})

    def test_changed_execution_evidence_fails_before_model_submission(self):
        with tempfile.TemporaryDirectory() as directory:
            m,svc,packet,called,_=self.fixture(Path(directory))
            packet['execution_stats']['new']['calls']=1
            with self.assertRaisesRegex(ValueError,'statistics differ'):
                replay_program_stage(m,'s','A5',svc,packet,{})
            self.assertEqual(called,[])


if __name__=='__main__':
    unittest.main()

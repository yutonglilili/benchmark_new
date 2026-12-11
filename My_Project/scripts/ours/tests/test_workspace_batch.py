import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from robolab.benchmark.workspace_tools import _dispatch_tool,CloseoutAccess,execute_workspace_tool

def parse(result):
    return json.loads(result if isinstance(result,str) else result[0]['text'])

class WorkspaceBatch(unittest.TestCase):
    def test_preflight_no_partial_write_on_invalid_targets(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'outputs').mkdir();(root/'inputs').mkdir()
            fixed=root/'outputs/fixed';fixed.write_text('fixed');fixed.chmod(0o444)
            link=root/'outputs/link';link.symlink_to(fixed)
            hard=root/'outputs/hard';os.link(fixed,hard)
            invalid=[['inputs/a'],['outputs/fixed'],['outputs/link'],['outputs/hard'],['outputs/a','outputs/./a'],['outputs/x','outputs/x/b']]
            for names in invalid:
                with self.subTest(names=names),self.assertRaises((ValueError,PermissionError)):
                    _dispatch_tool(root,'write_files',dict(files=[dict(path='outputs/first',content='first')]+[dict(path=n,content='x') for n in names]),references=())
                self.assertFalse((root/'outputs/first').exists())
    def test_saved_syntax_error_partial_io_and_cancellation(self):
        import robolab.benchmark.workspace_tools as tools
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);rows=[dict(path='outputs/a.py',content='def broken('),dict(path='outputs/b',content='complete')]
            result=parse(_dispatch_tool(root,'write_files',dict(files=rows),references=()))
            self.assertTrue(result['ok']);self.assertTrue(result['files'][0]['saved']);self.assertFalse(result['files'][0]['python_syntax']['valid'])
            original=tools._save_text_file
            def fail(path,content,**kw):
                if path.name=='b':raise OSError('disk fixture')
                return original(path,content,**kw)
            with patch.object(tools,'_save_text_file',side_effect=fail):
                result=parse(_dispatch_tool(root,'write_files',dict(files=rows),references=()))
            self.assertFalse(result['ok']);self.assertEqual([r['saved'] for r in result['files']],[True,False])
            stopped=threading.Event()
            def cancel(path,content,**kw):
                result=original(path,content,**kw);stopped.set();return result
            with patch.object(tools,'_save_text_file',side_effect=cancel):
                result=parse(_dispatch_tool(root,'write_files',dict(files=rows),references=(),cancel_event=stopped))
            self.assertEqual([r['saved'] for r in result['files']],[True,False]);self.assertEqual((root/'outputs/a.py').read_text(),'def broken(')
    def test_isolated_batch_and_closeout(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'inputs').mkdir();(root/'outputs').mkdir()
            result=parse(execute_workspace_tool(root,'write_files',json.dumps(dict(files=[dict(path='outputs/a',content='a'),dict(path='outputs/b',content='b')]))))
            self.assertTrue(result['ok'],result)
            policy=dict(read_paths=[],read_trees=[],write_paths=['outputs/a'],write_trees=[],delivery_mode='gated')
            access=CloseoutAccess(root,policy);access.active=True
            with self.assertRaises(PermissionError):access.check('write_files',dict(files=[dict(path='outputs/a',content='x'),dict(path='outputs/b',content='x')]))
    def test_independent_static_errors_are_returned_together(self):
        from policies.ours.tool_pool.validation import authoring_preflight
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'target.json').write_text('{');(root/'prepare_inputs.py').write_text('def broken(')
            with self.assertRaises(ValueError) as ctx:authoring_preflight(root,['target.json','prepare_inputs.py'])
            self.assertEqual(len(ctx.exception.details['errors']),2)

    def test_self_test_reports_two_missing_sources_before_manifest_or_worker(self):
        from policies.ours.tool_pool.trusted_checks import run
        from policies.ours.tool_pool.authoring import example_files
        with tempfile.TemporaryDirectory() as d:
            workspace=Path(d)/'workspace';sub=workspace/'outputs/submission';sub.mkdir(parents=True)
            for name,value in example_files().items():
                if name not in ('critic.py','self_test_cases.json'):
                    (sub/name).write_text(value if isinstance(value,str) else json.dumps(value))
            cap=dict(role='A2',workspace=str(workspace))
            with patch('policies.ours.tool_pool.agent.require_active_stage'),patch('policies.ours.tool_pool.evaluation_repair.validate_frozen_draft'),patch('policies.ours.tool_pool.preparation.verify_prepared_request') as verify,patch('policies.ours.tool_pool.trusted_checks.manifest') as manifest:
                with self.assertRaises(ValueError) as exc:run(cap,workspace,{})
                self.assertEqual({r['file'] for r in exc.exception.details['errors']},{'critic.py','self_test_cases.json'})
                verify.assert_not_called();manifest.assert_not_called()

    def test_preparation_preview_is_small_verified_and_read_only(self):
        from robolab.benchmark.stage_tools import preparation_preview
        from policies.ours.tool_pool.storage import identity
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'inputs').mkdir()
            bundle=dict(preview=[dict(case_ref='case_'+str(i),case_id=str(i),seed=1,operation='read',input_schema='s',file='case.json') for i in range(6)],input_schemas={'s':{'type':'dict'}})
            p=root/'inputs/bundle.json';p.write_text(json.dumps(bundle));state=dict(bundle='bundle.json',bundle_identity=identity(bundle))
            first=preparation_preview(root,state);self.assertEqual(first,preparation_preview(root,state))
            self.assertEqual(first['preview_count'],3);self.assertEqual(first['case_count'],6);self.assertFalse(first['preview_complete'])
            self.assertNotIn('file',first['preview'][0]);self.assertEqual(first['case_query']['cases'],['case_0','case_1','case_2'])
            bundle['preview'][0]['seed']=9;p.write_text(json.dumps(bundle))
            with self.assertRaisesRegex(RuntimeError,'integrity'):preparation_preview(root,state)

    def test_success_hint_has_no_query_and_does_not_accept(self):
        from robolab.benchmark.stage_tools import StageTools
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);tools=StageTools(root,dict(role='A2',workspace=str(root)))
            with patch('policies.ours.tool_pool.agent.require_active_stage'),patch('robolab.benchmark.workspace_tools.finish_workspace_jobs'),patch('policies.ours.tool_pool.trusted_checks.run',return_value=dict(passed=True,source_version='s',checked_sources={},preparation_version='p',cached=False)):
                result=json.loads(tools.execute('self_test',{}))
            self.assertNotIn('query',result['workflow_hint']);self.assertEqual(result['source_version'],'s')
            self.assertFalse((root.parent/'acceptance.json').exists())

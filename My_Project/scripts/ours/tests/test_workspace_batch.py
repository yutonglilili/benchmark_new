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

    def test_complete_guides_and_document_boundary_pagination(self):
        from policies.ours.tool_pool.views import a2_guide_files,task_packet
        from policies.ours.tool_pool.agent import published_runtime_files
        from policies.ours.tool_pool.packet_reader import Reader
        from robolab.benchmark.stage_tools import StageTools
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);inputs=root/'inputs';inputs.mkdir()
            material={**a2_guide_files(),**{k:v.read_bytes() for k,v in published_runtime_files('A2').items()}}
            for name,data in material.items():
                path=inputs/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
            packet=task_packet('test','A2',{}, {},material);(inputs/'task_packet.json').write_text(json.dumps(packet))
            reader=Reader(inputs,capability={'role':'A2'})
            sections=['a2_guide_design','a2_guide_prepare','a2_guide_critic']
            for section in sections:
                result=reader.query(dict(sections=[section]));self.assertTrue(result['complete'],section)
                documents=[r for r in result['records'] if 'text' in r];self.assertEqual(len(documents),1)
                self.assertTrue(documents[0]['document_complete'])
                rendered=StageTools(root,dict(role='A2',workspace=str(root))).execute('packet_read',dict(sections=[section]))
                self.assertIn(documents[0]['text'],rendered)
            query=dict(sections=sections);seen=[]
            while query:
                result=reader.query(query);seen += [r['document'] for r in result['records'] if 'text' in r]
                query=result['next_query']
            self.assertEqual(seen,sections)

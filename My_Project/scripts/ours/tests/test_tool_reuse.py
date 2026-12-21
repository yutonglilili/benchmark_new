import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from policies.ours.tool_pool.packet_reader import Reader
from policies.ours.tool_pool.reuse import shortlist
from policies.ours.tool_pool.scripted_workflow import initial_brief, resolve_program_sources, wrap_initial
from policies.ours.tool_pool.search import ProblemSearch
from scripts.ours.experiments.tool_evolution import export, replacements


def registry():
    names = ['cup grasp', 'door hinge', 'jaw closure'] + ['unrelated'] * 10
    definitions = {f'pool_tool_{i:02}': dict(version=f'{i:012x}' + 'f' * 52,
                   contract=dict(objective=goal, input_schema=dict(properties={'tcp': {}}),
                                 output_schema=dict(normal=dict(properties={'result': {}}))))
                   for i, goal in enumerate(names, 1)}
    catalog = [dict(alias=a, version=d['version'], locked=False) for a, d in definitions.items()]
    return dict(role='A3', sources={}, available_sections=['tools'], tool_definitions=definitions,
                facts=dict(tools=dict(value=catalog))), catalog


class Reuse(unittest.TestCase):
    def test_balance_decisions_and_follow_version_not_position(self):
        packet, catalog = registry()
        packet['facts']['problem_summaries'] = dict(value=[
            dict(problem=dict(tool_goal=dict(function=goal))) for goal in ('grasp', 'hinge')])
        rows = shortlist(packet, {}, catalog[::-1])
        self.assertEqual([r['alias'] for r in rows], ['pool_tool_01', 'pool_tool_02'])
        facts = dict(analysis_summary=dict(integration_note='A1 alias differs, use @000000000003'))
        self.assertEqual(shortlist(packet, facts, catalog)[0]['alias'], 'pool_tool_03')
        self.assertEqual(shortlist(packet, facts, []), [])

    def test_bounded_prompt_preserves_registry_and_frozen_contract(self):
        packet, catalog = registry()
        target = dict(objective='door hinge', input_schema=dict(properties={'tcp': {}}))
        packet['facts'].update(contract=dict(value=target),
                               objective=dict(value=dict(target=dict(target, extra='kept'))))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            inputs = root / 'inputs'
            inputs.mkdir()
            (inputs/'task_packet.json').write_text(json.dumps(packet))
            brief = json.loads(initial_brief(root, {'role': 'A3'}))
            self.assertEqual(len(shortlist(packet, {'contract': target}, catalog)), 8)
            self.assertNotIn('reuse_options', brief['facts'])
            self.assertEqual(brief['facts']['composition_option']['module'], 'tool_pool_tool_02')
            self.assertEqual(brief['facts']['contract'], target)
            self.assertEqual(brief['facts']['objective']['target'], {'extra': 'kept'})
            self.assertEqual(Reader(inputs).read_tools(['pool_tool_13'])['pool_tool_13'],
                             packet['tool_definitions']['pool_tool_13'])

    def test_references_are_distinct_from_imports(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'tool.py').write_text('import tool_parent as base\ndef run(inputs): return base.run(inputs)\n')
            (root/'card.json').write_text(json.dumps(dict(based_on=['idea', 'unknown'], reference_versions=['fake'])))
            captured = {}
            def store(impl, card):
                captured.update(impl=impl, card=card)
                return 'new'
            svc = SimpleNamespace(pool=SimpleNamespace(store_tool=store), formal={'tools': {}})
            search = SimpleNamespace(s=svc, champion=None, versions={}, tools={}, choices={'parent':'a', 'idea':'b'},
                                     contract={}, prepare='')
            ProblemSearch.new_tool(search, root, 1, 0)
            self.assertEqual(captured['impl']['public_dependencies'], ['a'])
            self.assertEqual(captured['card']['reference_versions'], ['b'])
            self.assertIn('import tool_a as base', captured['impl']['code'])

    def test_initial_edits_preserve_api_bindings_and_multiline_strings(self):
        from unittest.mock import Mock
        reader = Mock()
        script = 'msg = """first\nsecond"""\ndef go(): return measure(obs)\ntools.store(msg, go())'
        reader.source.return_value = dict(files={'program:code.py': dict(source=script)})
        reader.packet.return_value = dict(tool_definitions={'measure': dict(locked=True)})
        edits = dict(source='program:code.py', wrap_initial=True,
                     replacements=[dict(old='first', new='edited')])
        payload = dict(programs=[dict(code=edits, aliases=[])])
        code = resolve_program_sources(payload, Path('.'), reader=reader)['programs'][0]['code']
        module = {}
        exec(code, module)
        tools = Mock()
        module['run_task'](SimpleNamespace(measure=lambda x: x + 2, obs=3), tools)
        tools.store.assert_called_once_with('edited\nsecond', 5)
        with self.assertRaises(ValueError):
            wrap_initial('global result\nresult = 1', [])
        with self.assertRaises(ValueError):
            wrap_initial('x = globals()', [])
        edits['source'] = 'program:policy.py'
        reader.source.return_value = dict(files={'program:policy.py': dict(source=script)})
        with self.assertRaisesRegex(ValueError, 'program:code.py'):
            resolve_program_sources(payload, Path('.'), reader=reader)

    def test_graph_distinguishes_merge_split_and_actual_use(self):
        self.assertEqual(list(replacements(dict(replace=[dict(old=['a','b'],new='c')]))),
                         [('a','c','merge'), ('b','c','merge')])
        self.assertEqual(list(replacements(dict(replace=[dict(old=['a'],new='b'),dict(old=['a'],new='c')]))),
                         [('a','b','split'), ('a','c','split')])
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            def write(name, data):
                path = root/name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(data))
            public = dict(locked=True, name='read')
            old = dict(locked=False, card={})
            write('library/snapshots/base.json',dict(tools=dict(api=public)))
            write('library/snapshots/one.json',dict(tools=dict(api=public, parent=old)))
            write('library/snapshots/two.json',dict(tools=dict(api=public, parent=old,
                  child=dict(locked=False,card=dict(reference_versions=['parent'])))))
            for n, before, after, v, dep in [(1,'base','one','parent','api'),(2,'one','two','child','parent')]:
                write(f'library/batches/batch_{n}/merge.json',dict(before=before,after=after,branches={f'task_{n}':after}))
                write(f'library/artifacts/{v}.json',dict(implementation=dict(public_dependencies=[dep],contract=dict(objective=v))))
                write(f'tasks/task_{n}/outer_01/maintenance_receipt.json',dict(after=after,delta=dict(add=[v],replace=[])))
            call = dict(version='parent',status='returned',parent_invocation='call_1')
            write('tasks/task_2/outer_01/wave.json',dict(fresh=[dict(calls=[call,call])], rows=[dict(calls=[call])]))
            edges = export(root)['edges']
            self.assertEqual([e['kind'] for e in edges], ['depends','depends','reference','cross_task_call'])
            self.assertEqual(edges[-1]['count'], 2)
            self.assertTrue(edges[-1]['nested'])
            # A nested dependency can outlive its public pool alias.
            write('library/snapshots/three.json',dict(tools=dict(api=public, child=old)))
            write('library/batches/batch_3/merge.json',dict(before='two',after='three',branches={'task_3':'three'}))
            write('library/batches/batch_4/merge.json',dict(before='three',after='three',branches={'task_4':'three'}))
            write('tasks/task_4/outer_01/wave.json',dict(fresh=[dict(calls=[call])]))
            data = export(root)
            self.assertEqual(data['batches'][2]['removed'], 1)
            self.assertFalse(data['nodes']['parent']['active'])
            self.assertEqual(data['edges'][-1]['target'], 'task_4')
            self.assertEqual(data['edges'][-1]['source'], 'parent')

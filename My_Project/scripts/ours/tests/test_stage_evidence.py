"""Local projections only. No model, robot or stage replay."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from policies.ours.tool_pool.scripted_workflow import initial_brief
from policies.ours.tool_pool.stage_evidence import candidate_comparison, preparation_evidence, reason_enum_checks
from policies.ours.tool_pool.services import candidate_associations
from policies.ours.tool_pool.views import feedback_brief


class StageEvidenceTests(unittest.TestCase):
    def packet(self, role):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        inputs = root / 'inputs'
        records = inputs / 'records'
        records.mkdir(parents=True)
        manifest = dict(packet_id='p', snapshot_id='s', scope='global', files={}, records={})
        traces = []
        for n, outcome in enumerate(('success', 'failure'), 1):
            tid = f'T{n:02d}'
            ref = dict(record_id='global:' + tid, source_program_hash='current', execution_id=tid)
            traces.append(ref)
            event = dict(version='v', invocation_id='c', status='returned', fragment_ids=['F01'])
            call = dict(event, output={'verdict': 'blocked'},
                        consumers=[dict(completed=n == 1, operations=[])])
            body = dict(execution=dict(ref, task_outcome=outcome),
                        timeline=[event, dict(version='move@1', status='returned' if n == 1 else 'raised')],
                        fragments=[dict(calls=[call]), dict(calls=[call])])
            data = json.dumps(body).encode()
            (records / tid).write_bytes(data)
            manifest['records'][tid] = dict(file=tid)
            manifest['files'][tid] = hashlib.sha256(data).hexdigest()
        raw = json.dumps(manifest).encode()
        (records / 'manifest.json').write_bytes(raw)
        binding = dict(manifest, root='inputs/records/', manifest_sha256=hashlib.sha256(raw).hexdigest())
        traces.extend([traces[0], dict(record_id='global:unissued', source_program_hash='other')])
        facts = dict(program=dict(entry=dict(program_id='current')), trace_sources=traces,
                     tools=[dict(alias='advisor', version='v')])
        packet = dict(role=role, source_version='v', sources={}, tool_definitions={},
                      record_binding=binding, available_sections=list(facts),
                      facts={k:dict(value=v) for k,v in facts.items()})
        (inputs / 'task_packet.json').write_text(json.dumps(packet))
        return root

    def test_incumbent_only_dedup_scopes_and_outcomes(self):
        for role in ('A1', 'A4'):
            brief = json.loads(initial_brief(self.packet(role), {'role': role}))
            evidence = brief['facts']['incumbent_evidence']
            self.assertEqual(evidence['sampled_executions'], dict(success=1, failure=1))
            advisor, move = evidence['operations']
            self.assertEqual(advisor['frequent_labels'], [['verdict=blocked', 2]])
            self.assertEqual(advisor['calls'], dict(returned_calls=2, with_completed_scope=1, with_scope_operations=0))
            self.assertEqual(move['executions'], dict(success_called=1, success_returned=1, failure_called=1))
            self.assertEqual(advisor['examples']['failure'], 'global:T02:F01')

    def test_reader_integrity_not_bypassed(self):
        workspace = self.packet('A1')
        (workspace / 'inputs/records/T01').write_text('{}')
        with self.assertRaisesRegex(ValueError, 'content changed'):
            initial_brief(workspace, {'role':'A1'})

    def test_presence_counts_zero_false_empty_null_and_absent_separately(self):
        from policies.ours.tool_pool.views import value_schema
        import numpy as np
        rows = [dict(x=None, y=[], z=np.empty((0, 3))), dict(x=0, y=False, z={}),
                dict(x=0, y=True, z={}), dict(x=None, y=[])]
        schemas = {i:value_schema(row) for i,row in enumerate(rows)}
        preview = [dict(seed=i//2, case_ref=str(i), input_schema=i) for i in range(len(rows))]
        result = preparation_evidence(preview, schemas)
        self.assertEqual(result['field_counts']['x'], dict(present=2, null=2))
        self.assertEqual(result['field_counts']['y'], dict(present=2, empty=2))
        self.assertEqual(result['field_counts']['z'], dict(empty=3, absent=1))
        self.assertEqual(result['never_present'], ['z'])
        self.assertEqual(result['example_refs'], ['1','0','3'])

    def test_reason_review_only_flags_closed_enums_that_exclude_null(self):
        reasons = dict(properties=dict(usable=dict(enum=[None,'miss']), review=dict(enum=['miss'])))
        schema = dict(properties=dict(choices=dict(items=dict(properties=dict(unavailable_reason=reasons)))))
        self.assertEqual(list(reason_enum_checks(schema)), ['normal.choices[].unavailable_reason.review'])

    def test_prepared_coverage_is_by_seed(self):
        preview = [dict(seed=i, case_ref=str(j)) for j,i in enumerate([1,1,2,3,4])]
        self.assertEqual(preparation_evidence(preview)['example_refs'], ['0','2','3'])
        self.assertEqual(preparation_evidence(preview)['distinct_seeds'], 4)
        self.assertEqual(preparation_evidence([])['prepared_cases'], 0)

    def test_only_shared_scored_cases_in_same_round(self):
        summaries = [dict(version=v,inner=2,score_exact=s) for v,s in zip('abc',['1','1',None])]
        summaries.append(dict(version='old',inner=1,score_exact='0',champion=True))
        def case(i, value):
            return dict(evaluation_status='scored', case_id=i, seed=1, score=1, output=dict(result=value))
        rows = {v:[case(1,v), case(2,0), case(3,0)] for v in 'abc'}
        rows['c'][2] = dict(case_id=3,evaluation_status='error')
        result = candidate_comparison(summaries, rows, 2)
        self.assertEqual(result['shared_scored_cases'], 2)
        self.assertEqual(result['quality_seeds'], 1)
        self.assertEqual(result['identical_outputs'], 1)
        self.assertEqual(result['equal_case_scores'], 2)
        self.assertEqual(result['valid_scores'], 2)
        self.assertEqual(result['distinct_scores'], 1)
        self.assertIsNone(candidate_comparison(summaries, rows, 1))
        feedback = feedback_brief(dict(candidate_summaries=summaries, round_comparisons=[dict(inner=1),result]))
        self.assertEqual(feedback['round_comparisons'], [result])
        candidate = dict(epoch_id='e',problem_id='p',scoring={},ranking={},use_plan='measure',
                         stop_reason='READY',selection_comparison=result)
        association = candidate_associations([], {'a':candidate}, {}, {})[0]
        self.assertEqual(association['selection_comparison'], result)
        self.assertEqual(association['ranking'], {})

    def test_no_inference_from_empty_intersection(self):
        summaries = [dict(inner=1, version=v, score_exact=None) for v in 'ab']
        result = candidate_comparison(summaries, dict(a=[],b=[]), 1)
        self.assertEqual(result['shared_scored_cases'], 0)
        self.assertEqual(result['identical_outputs'], 0)
        self.assertEqual(result['valid_scores'], 0)

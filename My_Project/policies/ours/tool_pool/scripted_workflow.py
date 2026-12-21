"""Host-driven A1–A5 workflow over the existing stage budget and acceptance.

Only public issued reads and structured delivery are exposed to the model. The
original preparation, isolated self-test and formal scientific acceptance remain
authoritative; this module owns their mechanical scheduling, not their outcomes.
"""
import copy
import hashlib
import json
from pathlib import Path
import re
import shutil
from uuid import uuid4

from .packet_reader import Reader, dumps
from .scripted_stage import read_bundle, materialize_delivery
from .stage_evidence import incumbent_evidence, preparation_evidence, reason_enum_checks
from .storage import identity, locked, publish, read_json


def business_sections(names):
    return [name for name in names if name not in
            ('deliverables', 'submission_contract', 'conditional_deliverables')
            and not name.startswith('a2_guide')]


def payload_schema(role):
    """Put fixed delivery structure at the call site; business schemas stay open."""
    obj = dict(type='object')
    text = dict(type='string', minLength=1)
    chunk = dict(type='object', properties=dict(content=dict(type='string',minLength=1,description='Exact source fragment; aim below 5000 characters to leave room within the model output budget.')),
                     required=['content'],additionalProperties=False)
    parts = dict(type='object', properties=dict(parts=dict(type='array', minItems=1,
        items=dict(type='string', pattern='^[a-f0-9]{64}$'))), required=['parts'], additionalProperties=False)
    source = dict(oneOf=[text, parts], description='Python text or ordered source_ref parts saved in this stage.')
    if role == 'A4':
        edit = dict(type='object', properties=dict(old=text, new=dict(type='string')),
                    required=['old','new'], additionalProperties=False)
        reuse = dict(type='object', properties=dict(source=text, wrap_initial=dict(type='boolean'),
            replacements=dict(type='array', items=edit)), required=['source','replacements'], additionalProperties=False,
            description='Exact issued source file ID, e.g. program:policy.py, plus ordered unique literal replacements. Empty replacements copies unchanged bytes. Each old string must occur exactly once at its step; no fuzzy edits.')
        content = dict(oneOf=[text, parts, reuse],
            description='Python text, ordered source_ref parts, or an issued source file with exact replacements. Prefer reuse for unchanged large code.')
        helpers = dict(type='object', additionalProperties=content,
            description='Python filenames such as core.py; Host writes helpers/core.py. Import from helpers.core.')
        item = dict(type='object', properties=dict(code=content,
            aliases=dict(type='array', items=text, uniqueItems=True), helpers=helpers),
            required=['code', 'aliases'], additionalProperties=False)
        complete = dict(type='object', properties=dict(programs=dict(type='array', items=item, minItems=1, maxItems=5),
            shared_helpers=helpers), required=['programs'], additionalProperties=False)
        return dict(oneOf=[complete,chunk])
    if role == 'A5':
        names = dict(type='array', items=text, uniqueItems=True)
        replacement = dict(type='object', properties=dict(old=names, new=names),
                           required=['old','new'], additionalProperties=False)
        return dict(type='object', properties=dict(add=names, remove=names,
            replace=dict(type='array', items=replacement), notes=dict(type='object', additionalProperties=text),
            groups=dict(type='object', additionalProperties=text)), required=['add','remove'], additionalProperties=False)
    if role == 'A3':
        item = dict(type='object', properties=dict(code=source, card=obj),
                    required=['code', 'card'], additionalProperties=False)
        complete = dict(type='object', properties=dict(shared_code=source,
                    candidates=dict(type='array', items=item, minItems=3, maxItems=3)),
                    required=['candidates'], additionalProperties=False)
        return dict(oneOf=[complete, chunk])
    if role == 'A1':
        example = business_reference('A1')['payload']['problems'][0]
        fields = {name: text for name in ('Q', 'problem', 'use_plan')}
        fields.update(tool_goal=dict(type='object', properties={k: (dict(type='array', items=text, minItems=1)
            if isinstance(v, list) else text) for k,v in example['tool_goal'].items()}, required=list(example['tool_goal'])),
            evidence_refs=dict(type='array', items=text, minItems=1))
        return dict(type='object', properties=dict(problems=dict(type='array', minItems=0, maxItems=3,
            items=dict(type='object', properties=fields, required=list(fields), additionalProperties=False)), integration_note=text),
            required=['problems'], additionalProperties=False)
    from .validation import TARGET_REQUIRED_FIELDS
    role_binding = dict(type='object', properties=dict(operation=text, target_entity=text, required=dict(type='boolean'),
        max_public_calls=dict(type='integer', minimum=0), invalidated_by=dict(type='array', items=text)),
        required=['operation', 'required', 'max_public_calls', 'invalidated_by'], additionalProperties=False)
    target = dict(type='object', required=list(TARGET_REQUIRED_FIELDS), properties=dict(
        objective=text, context_operations=dict(type='array', items=text, minItems=1),
        context_bindings=dict(type='object', additionalProperties=role_binding,
            description='Optional object keyed by history role, e.g. joints_start. Omit when no history is needed.'),
        input_schema=obj, input_description=text, output_description=text,
        output_schema=dict(type='object', properties=dict(normal=obj, rejection=dict(type=['object','null'])),
                           required=['normal','rejection'], additionalProperties=False),
        output_handling=dict(type='object', properties=dict(normal=text, rejection=dict(type=['string','null'])),
                             required=['normal','rejection'], additionalProperties=False)))
    design = dict(type='object', properties=dict(prepare_inputs=source, target=target),
                  description='Write prepare_inputs first, then target as its sibling. Descriptions and output_handling belong directly in target.',
                  required=['target','prepare_inputs'], additionalProperties=False)
    tolerance = dict(type='object', properties=dict(atol=dict(type='number', minimum=0), rtol=dict(type='number', minimum=0)),
                     required=['atol','rtol'], additionalProperties=False)
    comparison = dict(type='object', properties=dict(default_tolerance=tolerance,
        tolerances=dict(type='object', additionalProperties=tolerance), effect_min_quality=dict(type='number', exclusiveMinimum=0, maximum=1)),
        required=['default_tolerance','tolerances','effect_min_quality'], additionalProperties=False)
    critic = dict(type='object', properties=dict(critic=dict(type='object',
        description='For quality use ranking or diagnostic. gate only applies to effects and needs operator ge/le/eq and finite threshold. Omit critic only for code repair.',
        required=['parameters','references','metrics','scoring','effects']),
        critic_code=dict(source, description='Use for open solutions, graded quality or action effects. Measure against independent evidence.'),
        expected_code=dict(source, description='For uniquely justified answers only: define classify_case(case,api) and expected_output(case,api). A deterministic predictor does not establish ground truth.'),
        comparison=dict(comparison, description='Required for a new recipe; omit during expected_code repair to reuse the saved Host comparison unchanged.'),
        self_test_cases=dict(type='array', items=obj, minItems=1, maxItems=5), direction_notes=obj),
        required=['self_test_cases'], oneOf=[dict(required=['critic_code']), dict(required=['expected_code'])], additionalProperties=False)
    return dict(oneOf=[design,critic,chunk], description='Source fragment, design payload or critic payload, according to phase. JSON objects are not serialized strings.')


def delivery_phases(role):
    if role == 'A2':
        return ['source', 'design', 'critic']
    return ['source', 'complete'] if role in ('A3', 'A4') else ['complete']


def tool_schemas(workspace, capability):
    from robolab.benchmark.stage_tools import StageTools
    legacy = StageTools(workspace, {k: v for k, v in capability.items() if k != 'stage_workflow'})
    query = copy.deepcopy(next(s['parameters'] for s in legacy.schemas if s['name'] == 'packet_read'))
    for name in ('offset', 'version'):
        query['properties'].pop(name)
    query['properties']['sections']['description'] = 'Select named facts from available_sections; Host supplies complete selected values.'
    section_schema = query['properties']['sections']['items']
    section_schema['enum'] = business_sections(section_schema.get('enum', []))
    packet_path = Path(workspace) / 'inputs/task_packet.json'
    if packet_path.exists():
        packet = read_json(packet_path)
        if packet['sources']:
            query['properties']['source']['enum'] = list(packet['sources'])
    query['properties']['records']['description'] = ('Exact issued trace/fragment IDs from read_guide. '
        'A2 also accepts original evidence refs via the issued evidence_mapping; never replace only the prefix. '
        'Historical result_id values are not record IDs. '
        'For trace summaries select record_fields=["/summary","/execution"]. view=summary does not reduce trace records.')
    if 'case_fields' in query['properties']:
        query['properties']['case_fields']['description'] = (
            'Top-level decoded case fields. Use ["inputs"] for the complete business input, '
            'or ["inputs","outcome","seed"] for context. Input property names, case_ref, '
            'expected and expected_output are not case fields. Omit for the complete authorized case.')
    role = capability['role']
    phases = delivery_phases(role)
    payload = payload_schema(role)
    hint = ""
    if 'source' in phases:
        hint = (' Save Python incrementally before composing the final payload. Call stage_deliver '
                'with phase="source", payload={"content":"exact Python fragment"} for each part '
                '(aim below 5000 characters). Wait for the receipt before the next part. '
                'Use {"parts":["<source_ref>", ...]} in a Python field, joined with no separator. '
                'Keep JSON metadata inline. Source receipts are not acceptance.')
        if role == 'A3':
            hint += ' Save one candidate at a time, then submit all three cards and code references together.'
    return [dict(name='stage_read', description='Batch related requests for issued facts, exact tool contracts, registered sources/functions, records or authorized cases/materials. Host assembles complete selections; no pagination. Request only the facts needed for the next decision.',
                 parameters=dict(type='object', properties=dict(requests=dict(type='array', items=query, minItems=1, maxItems=16)), required=['requests'], additionalProperties=False)),
            dict(name='stage_deliver', description='Submit business content. Host writes all files, checks format and references, prepares A2 inputs or automatically checks A2 critic examples. A3 candidates are executed only by formal Host evaluation. A successful final delivery ends this stage.' + hint,
                 parameters=dict(type='object', properties=dict(phase=dict(type='string', enum=phases), payload=payload), required=['phase', 'payload'], additionalProperties=False))]


def business_reference(role, step=None):
    from .authoring import reference_for_step
    from .delivery import problem_manifest_reference, candidate_delivery_reference
    if role == 'A1':
        ref = problem_manifest_reference()
        for row in ref['example']['problems']:
            row.pop('id')
        return dict(payload=ref['example'], empty_payload=ref['empty_example'],
                    directions=ref['directions'], tool_goal=ref['tool_goal'],
                    evidence_refs=ref['evidence_refs'], text_max_characters=ref['text_max_characters'],
                    instruction='Choose 0–3 problems; Host assigns consecutive IDs. Each problem has Q, problem, use_plan, tool_goal, evidence_refs. integration_note is required when problems is empty.')
    if role == 'A3':
        return dict(payload=dict(candidates=[dict(code='def run(inputs): ...', card={'method': 'approach, dependencies and limitations'})] * 3),
                    candidate_count=candidate_delivery_reference()['candidate_count'],
                    instruction='Optional shared_code is prepended to each of three candidates. Each code defines run(inputs). No local candidate execution or self-test.')
    if role == 'A4':
        return dict(payload=dict(programs=[dict(code='def run_task(public, tools): ...', aliases=[], helpers={})]),
            instruction='Submit 1–5 complete distinct programs in intended tie-break order. Host assigns program_01 etc. helpers maps Python filenames (core.py) to source; Host writes helpers/core.py. Import from helpers.core. shared_helpers is copied into every program. Prefer {source:exact_issued_file_ID,replacements:[{old:unique_literal,new:replacement}]} to reuse existing code; an empty array copies the exact file. Each old must match once, in order. For wholly new large source send phase=source chunks aiming below 5000 characters, then use {parts:[returned source_ref,...]} instead of code/helper text. Host concatenates exact parts without adding newlines. Declare exact aliases, including conditional uses. Host builds and evaluates; no local execution or self-test.')
    if role == 'A5':
        return dict(payload=dict(add=[], remove=[], replace=[], notes={}, groups={}),
            instruction='add/remove are alias lists; replace contains {old:[aliases],new:[aliases]}. notes/groups map aliases to text. Only offered candidates may be added. Host validates dependencies and commits atomically; evidence judgment is yours.')
    if step == 'design':
        ref = reference_for_step('prepare')
        example = ref.pop('interface_example')
        return dict(payload=dict(prepare_inputs=example['prepare_inputs.py'], target=example['target.json']),
                    semantics=ref, example_scope='Format illustration only. Replace objective, units, operations and schemas for this problem.')
    ref = reference_for_step('critic')
    example = ref.pop('interface_example')
    ref.pop('example')  # Same self-test is already in both payload examples.
    example['critic.json']['scoring'].pop('direction')
    example['critic.json']['scoring'].pop('aggregation')
    ref['signatures'].pop('prepare_inputs', None)
    ref['self_test']['tool'] = 'Host runs the existing check automatically after critic delivery.'
    # Prefer the smaller deterministic interface without deleting the custom
    # interface needed by action-dependent and nonunique-output tasks.
    recipe_critic = copy.deepcopy(example['critic.json'])
    recipe_critic['parameters'] = {}
    recipe_critic['metrics'] = [dict(name='agreement', semantic='All independent expected fields within explicit tolerances',
        unit='1', reference='independent expected_output', applicability='quality', role='ranking', missing='error',
        scopes=['quality','output_quality'])]
    recipe_critic['scoring']['description'] = ('Binary score 1 iff every independently expected field agrees within its explicit tolerance; '
        'otherwise 0. All quantities are necessary. Example tolerance 0.1 is illustrative only.')
    recipe = dict(critic=recipe_critic,
        expected_code="def classify_case(case, api):\n    return {'evaluation_status':'quality','reason':'public independent x/y'}\n\ndef expected_output(case, api):\n    return {'first':case.inputs['x'],'second':case.inputs['y']}\n",
        comparison=dict(default_tolerance=dict(atol=0.1,rtol=0),tolerances={},effect_min_quality=0.9),
        self_test_cases=example['self_test_cases.json'])
    return dict(payload=dict(critic=example['critic.json'], critic_code=example['critic.py'],
                             self_test_cases=example['self_test_cases.json']), semantics=ref,
                expected_output_recipe=recipe,
                comparison_semantics='Use critic_code for graded or nonunique answers and execution_effect. Use expected_code + comparison only for independently justified unique answers. Exact keys, array lengths, null, bool and closed text; numeric abs(error)<=atol+rtol*abs(expected), exact JSON Pointer overrides. Score and agreement are 1 iff all fields pass. Declare agreement or metrics=[]. Host freezes critic.parameters.host_comparison and reuses it for single-subject output_quality.',
                instruction='Send critic, self_test_cases and either expected_code+comparison or critic_code; optional direction_notes. Host reuses target/preparer and fills fixed direction/aggregation. Threshold, measurement definitions and independent expectations remain your responsibility.')


def design_response(bundle, reader):
    """A2 sees coverage once. Keep full schemas and all case IDs in the issued reader."""
    summary = bundle['summary']
    evidence = preparation_evidence(bundle['preview'], bundle['input_schemas'])
    bindings = summary.get('accepted_bindings', {}).get('counts', {})
    evidence['never_bound'] = [role for role, counts in bindings.items() if not counts.get('available')]
    # Use the issued case reader. Include only a whole, modest-sized input, never a clipped array.
    from .case_data import declared_path
    from .packet_reader import compact
    if evidence['example_refs']:
        ref = evidence['example_refs'][0]
        row = next(item for item in bundle['preview'] if item['case_ref'] == ref)
        record = read_json(declared_path(row['file'], inputs_root=reader.inputs_root))
        path = declared_path(record['inputs_ref']['file'], inputs_root=reader.inputs_root)
        if path.stat().st_size <= 16384:
            inputs = compact(reader.read_case(ref).case.inputs, full=True)
            if len(dumps(inputs).encode()) <= 8192:
                evidence['real_example'] = dict(case_ref=ref, inputs=inputs)
    normal = bundle.get('target', {}).get('output_schema', {}).get('normal')
    checks = list(reason_enum_checks(normal))
    if checks:
        evidence['review_reason_enums'] = dict(exclude_null=checks,
            action='For each measurable branch, verify its success reason is representable. '
                   'Keep permanently unavailable quantities honest.')
    preparation = {key:summary[key] for key in ('case_count', 'attempted', 'source_seed_count',
        'seed_counts', 'seed_coverage', 'exclusion_counts', 'accepted_bindings', 'binding_counts') if key in summary}
    return dict(ok=True, phase='critic', preparation=preparation, evidence=evidence,
                read_examples=dict(cases=evidence['example_refs'], case_fields=['inputs'], view='full'),
                full_index=dict(sections=['prepared']), delivery=business_reference('A2', 'critic'))


def _maintenance_summary(evidence):
    """Keep exact aggregate counters for candidates and tools used this wave."""
    rows = []
    for row in evidence.values():
        item = {k: row[k] for k in ("alias", "version", "active", "current_candidate")}
        attempted = row["current_wave"]["runtime"]["attempted"]
        item["current_attempts"] = attempted
        if attempted or row["current_candidate"]:
            for scope in ("current_wave", "deduplicated_history"):
                # Per-goal conditions and task breakdowns remain issued reads.
                item[scope] = {k: v for k, v in row[scope].items()
                               if k in ("runtime", "output_quality", "execution_effect", "primary_goals")}
        rows.append(item)
    return rows


def _catalog_entry(row, definitions):
    entry = {k: row[k] for k in ("alias", "signature", "purpose", "version") if k in row}
    if row.get("locked"):
        entry["locked"] = True
        return entry
    card = definitions.get(row["alias"], {}).get("card_judgment", {})
    purpose = entry.get("purpose") or card.get("method") or card.get("approach")
    if purpose:
        text = purpose if isinstance(purpose, str) else dumps(purpose)
        entry["purpose"] = text[:160] + ("…" if len(text) > 160 else "")
    return entry


def initial_brief(workspace, capability, *, as_prompt=False):
    workspace = Path(workspace)
    reader = Reader(workspace / 'inputs')
    packet = reader.packet()
    role = packet['role']
    selected = {
        'A1': ['objective', 'program', 'policy_execution_diagnostics', 'program_results', 'execution_summary', 'record_summary',
               'incumbent_sample_coverage', 'previous_analysis', 'program_source'],
        'A2': ['objective', 'program', 'coordinate_definitions', 'context_catalog', 'evidence_mapping',
               'previous_preparation', 'reference_capabilities'],
        'A3': ['objective', 'contract', 'evaluation', 'feedback', 'coordinate_definitions'],
        'A4': ['objective', 'delivery_correction', 'program', 'policy_execution_diagnostics', 'program_source',
               'program_results', 'execution_summary', 'analysis_summary', 'problem_preparation_summary',
               'candidate_contracts', 'candidate_associations', 'coordinate_definitions'],
        'A5': ['objective', 'policy_execution_diagnostics', 'program_results', 'execution_summary', 'maintenance_evidence',
               'problem_summaries'],
    }[role]
    facts = {}
    from .views import feedback_brief, preparation_brief
    for name in selected:
        if name not in packet['facts']:
            continue
        value = reader.read_sections([name])[name]['value']
        if name == 'record_summary':
            value = {k: value[k] for k in ('scope', 'sampled_records', 'history_records', 'official_cohorts', 'sampled_program_statistics', 'coverage', 'statistics_query') if k in value}
        elif name == 'feedback':
            value = feedback_brief(value)
        elif name in ('previous_preparation', 'problem_preparation_summary'):
            value = preparation_brief(value, name)
        elif name == 'execution_summary' and value.get('current_wave') == value.get('allowed_history'):
            value = dict(value, allowed_history={'same_as': 'current_wave', 'scope_note': 'Counts are identical in these issued scopes.'})
        if role == 'A5' and name == 'maintenance_evidence':
            if isinstance(value, dict):
                value = _maintenance_summary(value)
                facts['maintenance_scope'] = dict(
                    scope='Actionable versions only. Counts cover this wave and deduplicated development history. Other versions retain their original counters in execution_stats.',
                    details='Use sections=["maintenance_evidence"], fields=[exact version] for the complete card, contract, goal evidence and task breakdown. Use pool_contributions for prior batch judgments by task.')
            else:
                # Historical stage replays issued a list without version selectors.
                value = [dict(row, contract={k: v for k, v in row.get('contract', {}).items()
                             if k not in ('input_schema', 'output_schema')},
                             full_contract_query=dict(tools=[row['alias']])) for row in value if row.get('alias')]
        if role in ('A4', 'A5') and name in ('candidate_associations', 'problem_summaries'):
            # Large provenance arrays duplicate the frozen prepared handoff. They
            # remain accessible by section; preserve all actual judgment fields.
            value = [{k: v for k, v in row.items() if k != 'source_contexts'} for row in value]
        facts[name] = value
    if role in ('A1', 'A2', 'A4', 'A5') and 'pool_notes' in packet['facts']:
        notes = packet['facts']['pool_notes']['value']
        facts['historical_annotations'] = dict(
            scope='Prior agent annotations, not current wave or current sampled-record facts. They may contain obsolete counts and fragment IDs.',
            query=dict(sections=['pool_notes'], **({'fields': [next(iter(notes))]} if len(notes) > 1 else {})),
            instruction='Use fields=[exact version] for individual notes. Verify any cited fragment in the current issued record scope.')
    catalog = packet['facts'].get('tools', {}).get('value', [])
    traces = packet['facts'].get('trace_sources', {}).get('value', [])
    if role in ('A1', 'A4') and traces:
        entry = facts['program']['entry'] or {}
        sample = incumbent_evidence(reader, traces, entry.get('program_id'), catalog)
        if sample:
            facts['incumbent_evidence'] = sample
    examples = [dict(sections=['objective'])]
    if facts.get('maintenance_scope') and facts['maintenance_evidence']:
        examples.append(dict(sections=['maintenance_evidence'], fields=[facts['maintenance_evidence'][0]['version']]))
    if catalog:
        examples.append(dict(tools=[catalog[0]['alias']]))
    if traces:
        examples.append(dict(records=[traces[0]['record_id']], record_fields=['/summary', '/execution']))
    cases = packet['facts'].get('cases', {}).get('value', {}).get('registered', [])
    if cases:
        examples.append(dict(cases=[row['case_ref'] for row in cases[:2]], case_fields=['inputs']))
    context_catalog = packet['facts'].get('context_catalog', {}).get('value', {})
    if context_catalog.get('examples'):
        examples.append(dict(materials=dict(entry_ids=[context_catalog['examples'][0]['entry_id']]),
                             material_fields=['observation'], view='full'))
    text = dumps(facts.get('objective', {}))
    related = [row['alias'] for row in catalog if row.get('alias') in packet['tool_definitions'] and
               (re.search(r'(?<![A-Za-z0-9_])' + re.escape(row['alias']) + r'(?![A-Za-z0-9_])', text)
                or row.get('version') and row['version'] in text)]
    from .reuse import shortlist
    previous = shortlist(packet, facts, catalog)
    if previous:
        facts['reuse_options'] = previous
    if role == 'A4':
        source = (facts.get('program_source') or {}).get('files', {}).get('program:code.py')
        if source and 'global ' not in source['source'] and 'globals(' not in source['source']:
            facts['initial_edit'] = dict(source='program:code.py', wrap_initial=True, replacements=[])
    # Keep the complete registry addressable via stage_read, including unranked tools.
    entries = [_catalog_entry(row, packet['tool_definitions']) for row in catalog
               if row.get('locked') or not row['alias'].startswith('pool_tool_') or not previous]
    if role in ('A3', 'A5'):
        # A3 runs offline. A5 cannot change public APIs. Keep full docs on demand.
        facts['locked_api_names'] = [r['alias'] for r in entries if r.get('locked')]
        entries = [r for r in entries if not r.get('locked')]
    if previous and role in ('A1', 'A2', 'A4'):
        entry = (facts.get('program') or {}).get('entry') or {}
        inherited = entry.get('inherited_aliases', {})
        if inherited:
            # Hide duplicate hashes only when the exact alias is still resolvable.
            entry['inherited_aliases'] = {a: v for a, v in inherited.items()
                if packet['tool_definitions'].get(a, {}).get('version') != v or not a.startswith('pool_tool_')}
    if role == 'A3':
        # A2 target repeats the frozen contract. Transmit shared fields once.
        target = facts.get('objective', {}).get('target')
        if isinstance(target, dict) and isinstance(facts.get('contract'), dict):
            facts['objective']['target'] = {k: v for k, v in target.items()
                                            if k not in facts['contract'] or facts['contract'][k] != v}
        related = [a for a in related if not packet['tool_definitions'][a].get('locked')]
        if previous:
            alias = previous[0]['alias']
            parent = packet['tool_definitions'][alias]
            contract = parent.get('contract') or {}
            if contract.get('input_schema') and contract.get('output_schema'):
                # A3 implements a frozen decision. One complete I/O contract replaces
                # the discovery list, avoiding a second survey of partial matches.
                facts.pop('reuse_options')
                facts['composition_option'] = dict(alias=alias, module='tool_' + alias,
                    contract={k: v for k, v in contract.items() if k in
                              ('objective', 'input_description', 'input_schema', 'output_description',
                               'output_schema', 'output_handling')})
                related = [a for a in related if a != alias]
    related_contracts = reader.read_tools(related) if related else {}
    brief = dict(role=role, facts=facts,
                      relevant_tool_contracts=related_contracts,
                      tool_catalog=entries,
                      available_sections=business_sections(packet['available_sections']), sources=[a for a in packet['sources']
                              if (not previous or not a.startswith('pool_tool_'))
                              and (role != 'A3' or not a.startswith('history:'))],
                      read_guide=dict(examples=examples,
                          trace_ids=[t['record_id'] for t in traces],
                          case_shape='cases selects case_ref from the case catalog; case_fields=["inputs"] returns the complete business input. Input property names and expected_output are not top-level case fields.',
                          historical_ids='Historical result_id values are not trace IDs. Use the supplied evaluation/feedback and public contract; historical outcomes are not expected answers for a new contract.',
                          record_shapes='Trace keys: summary, execution, fragments, effects, timeline. Fragment IDs return execution + fragment; use /fragment/calls for their calls.',
                          evidence_aliases='A2 accepts the original source_ref and resolves ALL exact current_queries using evidence_mapping. Replacing a global prefix manually can select a different execution.',
                          large_reads='For traces use specific fragment IDs or record_fields. view affects cases/materials/assets only. Context catalog: fields=[operations,examples]; material entry_ids are hashes, not trace IDs.',
                          delivery='The complete business delivery reference is below. Old file-oriented guides are not part of this workflow.'),
                      delivery=business_reference(role, 'design' if role == 'A2' else None))
    if role == 'A3':
        brief['read_guide'] = dict(cases=brief['read_guide']['case_shape'],
            tools='composition_option already includes its I/O. Other contracts via sections=["tools"] then tools=[alias].')
        brief['sources'] = [a for a in brief['sources'] if not a.startswith(('runtime:tool_', 'runtime:prepare_'))]
    if not as_prompt or not entries:
        return dumps(brief)
    from .views import render_tool_catalog
    # The prompt can show real line breaks. Keep the machine-readable brief as JSON.
    brief.pop("tool_catalog")
    brief["relevant_tool_contracts"] = {
        alias: {k: v for k, v in contract.items() if k != "summary"}
        for alias, contract in related_contracts.items()
    }
    return dumps(brief) + "\n\n## Tool catalog\n\n" + render_tool_catalog(entries)


def verify_issued(workspace, capability):
    workspace = Path(workspace)
    if str(workspace.resolve()) != capability['workspace']:
        raise RuntimeError('scripted workspace differs from issued capability')
    issued = read_json(workspace.parent / 'capability.json')
    for key, name in (('packet_sha256', 'task_packet.json'), ('stage_context_sha256', 'stage_context.json')):
        if hashlib.sha256((workspace / 'inputs' / name).read_bytes()).hexdigest() != issued[key]:
            raise RuntimeError('issued stage input changed: ' + name)
    if read_json(workspace / 'inputs/task_packet.json')['role'] != capability['role']:
        raise RuntimeError('scripted role differs from issued packet')


def install_submission(prepared, workspace, host):
    """One Host writer installs a validated complete directory, with crash recovery.

    The caller holds submit.lock and exposes no filesystem tools to the model.
    Prior immutable attempts remain in host/attempts for audit and repair.
    """
    active = workspace / 'outputs/submission'
    previous = host / 'previous_submission'
    incoming = host / 'incoming_submission'
    if previous.exists():
        if not active.exists():
            previous.rename(active)
        else:
            shutil.rmtree(previous)
    if incoming.exists():
        shutil.rmtree(incoming)
    if active.is_symlink():
        raise ValueError('indirect active submission')
    shutil.copytree(prepared, incoming)
    if active.exists():
        active.rename(previous)
    try:
        incoming.rename(active)
    except BaseException:
        if previous.exists() and not active.exists():
            previous.rename(active)
        raise
    if previous.exists():
        shutil.rmtree(previous)


def preserve_frozen_bytes(stage, submission):
    """Permit JSON key reordering in a technical repair without altering science."""
    from .evaluation_repair import active_repair
    repair = active_repair(stage)
    if repair is None:
        return
    baseline = Path(repair['baseline'])
    original = read_json(baseline.parent / 'delivery.json')['files']
    actual = {str(p.relative_to(submission)) for p in submission.rglob('*') if p.is_file()}
    if actual != set(original):
        raise ValueError('runtime repair must preserve the original delivery file set')
    for name, expected in original.items():
        if name in ('critic.py', 'self_test_cases.json'):
            continue
        raw = (baseline / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise RuntimeError('frozen runtime repair baseline changed')
        target = submission / name
        equal = json.loads(raw) == read_json(target) if name.endswith('.json') else raw == target.read_bytes()
        if not equal:
            raise ValueError('runtime technical repair must preserve ' + name)
        target.write_bytes(raw)


def resolve_source(value, source_root):
    if isinstance(value, str):
        return value
    if not isinstance(value, dict) or set(value) != {'parts'}:
        raise ValueError('source must be text or {parts:[source_ref,...]}')
    parts = value['parts']
    if not isinstance(parts, list) or not parts:
        raise ValueError('source parts must be a nonempty list')
    chunks = []
    size = 0
    for ref in parts:
        if not isinstance(ref, str) or not re.fullmatch('[a-f0-9]{64}', ref):
            raise ValueError('invalid source_ref')
        path = source_root / (ref + '.txt')
        if path.is_symlink() or not path.is_file():
            raise ValueError('Unknown source_ref in this stage')
        size += path.stat().st_size
        if size >= 100_000_000:
            raise ValueError('assembled source exceeds archive file size budget')
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != ref:
            raise ValueError('source part integrity mismatch')
        chunks.append(raw.decode())
    return ''.join(chunks)


def wrap_initial(source, names):
    """Convert a single, self-contained initial script to the A4 entrypoint."""
    import ast
    import textwrap
    tree = ast.parse(source)
    if any(isinstance(n, ast.Global) or isinstance(n, ast.Name) and n.id == 'globals'
           or isinstance(n, ast.FunctionDef) and n.name == 'run_task' for n in ast.walk(tree)):
        raise ValueError('wrap_initial requires a script without globals or run_task')
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    bindings = ''.join(f'    {name} = public.{name}\n' for name in sorted(used & (set(names) | {'obs'})))
    # Re-emit parsed statements to preserve literal values in multiline strings.
    wrapped = 'def run_task(public, tools):\n' + bindings + textwrap.indent(ast.unparse(tree), '    ') + '\n'
    compile(wrapped, 'policy.py', 'exec')
    return wrapped


def resolve_program_sources(payload, source_root, *, reader=None):
    """Resolve only this stage's immutable source parts; no filesystem grants."""
    def content(value):
        if isinstance(value, str):
            return value
        if isinstance(value, dict) and set(value) - {'wrap_initial'} == {'source', 'replacements'}:
            if reader is None or not isinstance(value['source'], str):
                raise ValueError('source reuse requires an exact issued file ID')
            files = reader.source(value['source'])['files']
            if set(files) != {value['source']}:
                raise ValueError('source reuse requires a single exact file ID, not a source group')
            source = files[value['source']]['source']
            edits = value['replacements']
            if not isinstance(edits, list):
                raise ValueError('replacements must be an ordered array')
            for index, edit in enumerate(edits, 1):
                if (not isinstance(edit, dict) or set(edit) != {'old','new'}
                        or not isinstance(edit['old'], str) or not edit['old']
                        or not isinstance(edit['new'], str)):
                    raise ValueError('each replacement requires nonempty old text and new text')
                matches = source.count(edit['old'])
                if matches != 1:
                    raise ValueError(f'replacement {index} matched {matches} times; expected exactly one. Use an exact unique source excerpt.')
                source = source.replace(edit['old'], edit['new'], 1)
            if value.get('wrap_initial'):
                if value['source'] != 'program:code.py' or value['wrap_initial'] is not True:
                    raise ValueError('wrap_initial requires program:code.py')
                definitions = reader.packet()['tool_definitions']
                return wrap_initial(source, [a for a, d in definitions.items() if d.get('locked')])
            return source
        return resolve_source(value, source_root)
    if not isinstance(payload, dict) or not isinstance(payload.get('programs'), list):
        raise ValueError('complete requires programs')
    value = copy.deepcopy(payload)
    for row in value['programs']:
        row['code'] = content(row['code'])
        if 'helpers' in row:
            row['helpers'] = {name:content(code) for name,code in row['helpers'].items()}
    if 'shared_helpers' in value:
        value['shared_helpers'] = {name:content(code) for name,code in value['shared_helpers'].items()}
    return value


def execute(workspace, capability, name, arguments, *, cancel_event=None):
    workspace = Path(workspace)
    verify_issued(workspace, capability)
    if cancel_event is not None and cancel_event.is_set():
        raise InterruptedError('scripted stage cancelled')
    if name == 'stage_read':
        requests = arguments.get('requests')
        if not isinstance(requests, list) or not 1 <= len(requests) <= 16:
            raise ValueError('requests must contain 1–16 related queries')
        catalog = {f'request_{i}': q for i, q in enumerate(requests, 1)}
        bundle = read_bundle(workspace / 'inputs', catalog, list(catalog), capability=capability,
                             max_bytes=120_000, cancel_event=cancel_event)
        publish(workspace.parent / 'scripted/reads' / (identity(bundle['audit']) + '.json'), bundle['audit'])
        response = dict(ok=True, complete=True, resources=bundle['resources'])
        if capability['role'] == 'A1':
            from .scripted_stage import observed_call_facts, summarize_observed_calls
            new_facts = observed_call_facts(bundle['resources'])
            if new_facts:
                path = workspace.parent / 'scripted/observed_calls'
                with locked(path / 'index.lock'):
                    publish(path / (identity(new_facts)+'.json'), new_facts)
                    facts = {}
                    for batch in path.glob('*.json'):
                        for key, row in read_json(batch).items():
                            if key in facts and facts[key] != row:
                                raise ValueError('issued call facts changed across reads: ' + key)
                            facts[key] = row
                response['observed_sample_summary'] = summarize_observed_calls(facts)
        return response
    if name != 'stage_deliver' or set(arguments) != {'phase', 'payload'}:
        raise ValueError('stage_deliver requires phase and payload')
    role, phase, payload = capability['role'], arguments['phase'], copy.deepcopy(arguments['payload'])
    if phase not in delivery_phases(role):
        raise ValueError('invalid delivery phase for this role')
    from .agent import require_active_stage
    require_active_stage(workspace.parent)
    host = workspace.parent / 'scripted'
    with locked(host / 'submit.lock'):
        if phase == 'source':
            if (not isinstance(payload, dict) or set(payload) != {'content'}
                    or not isinstance(payload['content'], str) or not payload['content']):
                raise ValueError('source requires nonempty exact source content')
            from .storage import publish_bytes
            raw = payload['content'].encode()
            if len(raw) >= 100_000_000:
                raise ValueError('source part exceeds archive file size budget')
            ref = hashlib.sha256(raw).hexdigest()
            publish_bytes(host / 'sources' / (ref + '.txt'), raw)
            return dict(ok=True, source_ref=ref, characters=len(payload['content']),
                        ready_for_acceptance=False, action='Save the next fragment in a separate call or use {"parts":[source_ref,...]} in the original delivery phase.')
        if role == 'A4':
            payload = resolve_program_sources(payload, host / 'sources',
                reader=Reader(workspace / 'inputs', capability=capability))
        elif role == 'A2' and isinstance(payload, dict):
            for field in ('prepare_inputs', 'critic_code', 'expected_code'):
                if field in payload:
                    payload[field] = resolve_source(payload[field], host / 'sources')
        elif role == 'A3' and isinstance(payload, dict) and isinstance(payload.get('candidates'), list):
            shared = resolve_source(payload.pop('shared_code', ''), host / 'sources')
            prefix = shared + '\n' if shared else ''
            for row in payload['candidates']:
                if isinstance(row, dict) and 'code' in row:
                    row['code'] = prefix + resolve_source(row['code'], host / 'sources')
        active = workspace / 'outputs/submission'
        # Complete a directory installation interrupted between its two renames.
        if not active.exists() and (host / 'previous_submission').exists():
            (host / 'previous_submission').rename(active)
        case_refs = []
        if role == 'A2' and phase == 'critic':
            allowed = {'critic', 'critic_code', 'expected_code', 'comparison', 'self_test_cases', 'direction_notes'}
            if not isinstance(payload, dict) or set(payload) - allowed:
                raise ValueError('critic phase fields: critic, self_test_cases, expected_code+comparison OR critic_code, optional direction_notes')
            from .preparation import verify_prepared_request
            _, state = verify_prepared_request(capability, active)
            bundle = read_json(workspace / 'inputs' / state['bundle'])
            case_refs = [row[k] for row in bundle['preview'] for k in ('case_ref', 'case_id')]
            payload.update(target=read_json(active / 'target.json'), prepare_inputs=(active / 'prepare_inputs.py').read_text())
            if 'critic' not in payload:
                payload['critic'] = read_json(active / 'critic.json')
            if 'expected_code' in payload and 'comparison' not in payload:
                saved = payload['critic'].get('parameters', {}).get('host_comparison')
                if saved is None:
                    raise ValueError('A new expected-output recipe requires comparison; only an existing Host comparison can be reused.')
                payload['comparison'] = copy.deepcopy(saved)
            if 'direction_notes' not in payload and (active / 'direction_notes.json').exists():
                payload['direction_notes'] = read_json(active / 'direction_notes.json')
        attempt = host / 'attempts' / uuid4().hex
        attempt.mkdir(parents=True)
        publish(attempt / 'model_payload.json', dict(phase=phase, payload=arguments['payload']))
        receipt = materialize_delivery(role, payload, attempt / 'submission',
            phase='design' if phase == 'design' else 'complete', case_refs=case_refs,
            public_operations=capability.get('public_operations'))
        if role == 'A1':
            reader = Reader(workspace / 'inputs', capability=capability)
            binding, packet, prefix = reader.record_manifest()
            for row in read_json(attempt / 'submission/problems.json')['problems']:
                for ref in row['evidence_refs']:
                    if not ref.startswith('global:T'):
                        raise ValueError('A1 evidence must use issued global trace/fragment IDs')
                    reader.record_value(ref, binding, packet, prefix)
        if role == 'A2':
            from .evaluation_repair import validate_frozen_draft
            # A runtime critic repair cannot silently change frozen design.
            preserve_frozen_bytes(workspace.parent, attempt / 'submission')
            validate_frozen_draft(workspace.parent, attempt / 'submission')
        install_submission(attempt / 'submission', workspace, host)
        if role == 'A2' and phase == 'design':
            from .preparation import prepare
            result = prepare(capability, workspace, cancel_event)
            if not result.get('case_count'):
                return dict(ok=False, phase='design', preparation=result, action='Repair this extraction or input design; no cases were prepared.')
            bundle = read_json(workspace / 'inputs' / capability['bundle_path'])
            response = design_response(bundle, Reader(workspace / 'inputs', capability=capability))
        elif role == 'A2':
            from .trusted_checks import run
            result = run(capability, workspace, {}, cancel_event)
            response = dict(ok=result.get('passed') is True, check=result,
                            ready_for_acceptance=result.get('passed') is True,
                            action='Return a short completion now.' if result.get('passed') else
                                   'Repair the reported code or justified independent expectation, preserving the scientific target. Resubmit critic content; Host checks it automatically.')
        else:
            response = dict(ok=True, ready_for_acceptance=True, action='Return a short completion now. Host performs final acceptance and formal evaluation.')
        publish(attempt / 'result.json', dict(delivery=receipt, response=response))
        return response

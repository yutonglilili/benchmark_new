"""Opt-in Host adapters for scripted stage experiments (no model or simulator calls).

The model selects published resource IDs and returns business content. The Host
owns read assembly, fixed filenames and mechanical checks. These adapters do not
issue acceptance/self-test receipts or replace the scientific evaluation path.
"""
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from collections import Counter, defaultdict
from itertools import combinations


def observed_call_facts(resources):
    """Compact facts from full public call objects actually returned by a read.

    A record reference + invocation deduplicates fragments and full-trace reads.
    No extra record is read; partial projections never imply cohort completeness.
    Index comparisons report numerical ordering only, without causal inference.
    """
    facts = {}
    for resource in resources.values():
        for ref, record in resource.get('execution_records', {}).items():
            trace = ref.split(':F', 1)[0]
            def visit(value):
                if isinstance(value, list):
                    for item in value: visit(item)
                elif isinstance(value, dict):
                    required = {'invocation_id','call_site','inputs','output','status'}
                    if required <= value.keys():
                        gaps = {}
                        def times(obj, path=''):
                            if not isinstance(obj, dict): return
                            for key, item in obj.items():
                                pointer = path + '/' + key.replace('~','~0').replace('/','~1')
                                if (key.endswith('_gap') or key == 'gap_public_calls') and type(item) in (int,float):
                                    gaps[pointer] = item
                                elif isinstance(item, dict): times(item, pointer)
                        times(value['inputs'])
                        relations = {a+' versus '+b: ('equal' if gaps[a]==gaps[b] else 'less' if gaps[a]<gaps[b] else 'greater')
                                     for a,b in combinations(sorted(gaps),2)}
                        output = value['output'] if isinstance(value['output'],dict) else {}
                        facts[trace+'/'+value['invocation_id']] = dict(operation=value['call_site'],
                            status=value['status'], null_outputs=sorted(k for k,v in output.items() if v is None),
                            observed_output_fields=sorted(output),
                            categories={k:v for k,v in output.items() if isinstance(v,str) and len(v)<=80},
                            index_relations=relations)
                        return
                    for item in value.values(): visit(item)
            visit(record.get('value'))
    return facts


def summarize_observed_calls(facts):
    groups = defaultdict(list)
    for row in facts.values(): groups[row['operation']].append(row)
    result = {}
    for operation, rows in sorted(groups.items()):
        categories, relations = defaultdict(Counter), defaultdict(Counter)
        for row in rows:
            for key, value in row['categories'].items(): categories[key][value] += 1
            for key, value in row['index_relations'].items(): relations[key][value] += 1
        result[operation] = dict(unique_calls=len(rows),
            null_output_counts=dict(Counter(k for r in rows for k in r['null_outputs'])),
            output_field_counts=dict(Counter(k for r in rows for k in r['observed_output_fields'])),
            categorical_output_counts={k:dict(v) for k,v in categories.items()},
            numeric_index_comparisons={k:dict(v) for k,v in relations.items()})
    return dict(scope='Only full call objects returned in this A1 session; deduplicated across reads. Not a full-cohort census. Index comparisons do not establish temporal or causal meaning.',
                operations=result)

from .packet_reader import Reader, dumps
from .delivery import (
    NEW_CANDIDATES, a2_submission, candidate_layout, candidate_names,
    critic_config, normalize_direction_notes, python_entries, problem_manifest,
)
from .validation import context_binding_contract, io_contract, self_test_samples


def digest(value):
    return hashlib.sha256(dumps(value).encode()).hexdigest()


class CompleteReader(Reader):
    """Use the normal authorized query, consuming its value before display paging.

    No export is written to a historical workspace. Reader still validates role,
    source hashes, selectors, prepared bindings and public material capabilities.
    An instance deliberately has no export cache: prepared data can change.
    """

    def response(self, value, *, offset=0, expected_version=None, query=None):
        if offset or expected_version is not None:
            raise ValueError("pagination is owned by Host")
        return value

    def query(self, arguments):
        arguments = copy.deepcopy(arguments)
        aliases = {}
        if self.packet()['role'] == 'A2' and arguments.get('records'):
            mapping = {r['source_ref']: r['current_queries'] for r in
                       self.packet()['facts'].get('evidence_mapping', {}).get('value', [])}
            records = []
            for name in arguments['records']:
                if name in mapping:
                    aliases[name] = mapping[name]
                    records.extend(mapping[name])
                else:
                    records.append(name)
            arguments['records'] = list(dict.fromkeys(records))
        result = super().query(arguments)
        if aliases:
            result['resolved_record_aliases'] = aliases
        return result

    def read_sections(self, names, fields=None, problem_id=None):
        result = super().read_sections(names, fields, problem_id)
        if fields is None:
            if self.packet()['role'] == 'A5' and 'pool_notes' in result:
                aliases = {}
                for alias, entry in self.packet()['tool_definitions'].items():
                    aliases.setdefault(entry['version'], []).append(alias)
                original = result['pool_notes']['value']
                result['pool_notes'] = dict(result['pool_notes'], value=dict(
                    scope='Historical agent annotations. Embedded aliases, this-wave counts and fragment IDs refer to the original annotation, not the current packet.',
                    entries=[dict(version=version, current_aliases=sorted(aliases.get(version, [])),
                                  historical_annotation=note) for version, note in original.items()]))
            if self.packet()['role'] == 'A5' and 'analysis_summary' in result:
                original = result['analysis_summary']['value']
                result['analysis_summary'] = dict(result['analysis_summary'], value=dict(
                    scope="A1 integration judgment prepared before this outer round's program development wave. Its inspected fragments and current-sample phrases refer to the A1 input scope, not a new A5 inspection.",
                    prior_judgment=original))
            for name, keys in {
                'prepared': ('version', 'summary', 'preview', 'input_schemas'),
                'context_catalog': ('source_identity', 'entry_count', 'operations', 'examples',
                                    'displayed_examples', 'material_projection', 'structure_kind'),
            }.items():
                if name not in result:
                    continue
                original = result[name]['value']
                result[name] = dict(result[name], value={k: original[k] for k in keys if k in original})
                result[name]['value']['host_selection'] = dict(
                    kind='index_summary', omitted_fields=sorted(set(original)-set(keys)),
                    access='Select named section fields explicitly for other values; use cases or exact material entry_ids for data.')
        return result


def resource_catalog(packet):
    """Stable display IDs; large raw values stay in their existing authorized store."""
    catalog = {"fact:" + name: {"sections": [name]}
               for name in packet["available_sections"]}
    catalog.update({"tool:" + name: {"tools": [name]}
                    for name in packet["tool_definitions"]})
    catalog.update({"source:" + name: {"source": name}
                    for name in packet["sources"]})
    return catalog


def read_bundle(inputs_root, catalog, resource_ids, *, capability=None,
                max_bytes=250_000, cancel_event=None):
    """Read a whole selected batch, deduplicate it and keep provenance Host-side.

    max_bytes is a UTF-8 transport guard, NOT a model context/token limit. Never
    silently truncate a contract or evidence. A model runner must separately
    count its complete rendered prompt and reserve room for the output.
    """
    if (not isinstance(resource_ids, list) or not resource_ids
            or any(not isinstance(x, str) or x not in catalog for x in resource_ids)):
        raise ValueError("read requires a nonempty list of registered resource IDs")
    if type(max_bytes) is not int or max_bytes <= 0:
        raise ValueError("max_bytes must be positive")
    reader = CompleteReader(inputs_root, capability=capability, cancel_event=cancel_event)
    packet_hash = hashlib.sha256((reader.inputs_root / "task_packet.json").read_bytes()).hexdigest()
    resources, receipts, query_cache, value_cache = {}, {}, {}, {}
    for name in dict.fromkeys(resource_ids):
        if cancel_event is not None and cancel_event.is_set():
            raise InterruptedError('stage read cancelled')
        query = copy.deepcopy(catalog[name])
        if set(query) & {"offset", "version"}:
            raise ValueError("catalog must describe complete selections, without pagination")
        key = dumps(query)
        if key not in query_cache:
            query_cache[key] = reader.query(query)
        value = query_cache[key]
        # Remove only the Reader's section provenance wrapper, never business
        # fields, units, schemas or evidence values. Audit retains that wrapper.
        display = dict(value)
        display["sections"] = {n: row["value"] for n, row in value.get("sections", {}).items()}
        display = {k: v for k, v in display.items() if v != {} and v != []}
        value_hash = digest(display)
        if value_hash in value_cache:
            resources[name] = {"same_as": value_cache[value_hash]}
        else:
            resources[name] = display
            value_cache[value_hash] = name
        receipts[name] = dict(query=query, content_sha256=digest(value),
                              display_sha256=value_hash,
                              provenance={n: {k: v for k, v in row.items() if k != "value"}
                                          for n, row in value.get("sections", {}).items()})
    after_hash = hashlib.sha256((reader.inputs_root / "task_packet.json").read_bytes()).hexdigest()
    if after_hash != packet_hash:
        raise ValueError("issued packet changed during batch read")
    size = len(dumps(resources).encode())
    if size > max_bytes:
        raise ValueError(f"selected bundle requires {size} UTF-8 bytes, budget {max_bytes}; select fewer resources. "
                         "For whole traces select record_fields=['/summary','/execution'] or exact fragment IDs. "
                         "view=summary does not reduce trace records. For context_catalog select fields=['operations','examples']; "
                         "read exact material entry_ids from those examples.")
    return dict(resources=resources, audit=dict(packet_sha256=packet_hash,
                source_version=reader.packet()["source_version"], resources=receipts,
                unique_queries=len(query_cache), model_bytes=size))


def _fields(value, required, optional=()):
    if not isinstance(value, dict) or set(value) - set(required) - set(optional) or set(required) - set(value):
        raise ValueError("payload fields: required=" + str(list(required)) + "; optional=" + str(list(optional)))


def _code(source, names):
    if not isinstance(source, str) or not source.strip():
        raise ValueError("Python source must be nonempty text")
    python_entries(source, names)
    return source


def compile_expected_critic(payload):
    """Host owns deterministic comparison/effect plumbing; A2 owns expectations.

    This recipe is intentionally limited to single-output quality. Graded
    perceptual metrics and downstream action checks keep the custom critic path.
    Comparison settings persist in frozen critic.json, not only executable code.
    """
    from .critic_math import comparison_contract
    source = _code(payload['expected_code'], ('classify_case', 'expected_output'))
    comparison = comparison_contract(payload['comparison'])
    critic = payload['critic']
    if any(metric['name'] != 'agreement' for metric in critic['metrics']):
        raise ValueError('expected-output recipe numeric metric is agreement (0/1); use metrics=[] or declare agreement. Per-field errors are diagnostics.')
    if not 0 < critic['scoring']['ready_threshold'] <= 1:
        raise ValueError('expected-output recipe uses binary all-fields score; ready_threshold must be in (0,1]')
    if any(e.get('kind', 'output_quality') != 'output_quality' or e.get('subject_roles') for e in critic['effects']):
        raise ValueError('expected-output recipe supports single-subject output_quality; use critic_code for execution effects or joint outputs')
    parameters = critic.setdefault('parameters', {})
    if 'host_comparison' in parameters and parameters['host_comparison'] != comparison:
        raise ValueError('comparison differs from frozen critic.parameters.host_comparison')
    parameters['host_comparison'] = copy.deepcopy(comparison)
    # The output schema is validated again in the sandbox. An incomplete
    # expectation is a critic error; it can never omit a required field silently.
    template = '''

# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = %s

def _host_measure(output, case, api):
    expected = expected_output(case, api)
    _host_validate_output(expected, _HOST_OUTPUT_SCHEMA)
    return _host_compare(output, expected, api.parameters['host_comparison'])

def evaluate(output, case, api):
    return _host_measure(output, case, api)

def check_effect(event, api):
    if not event.checkpoint.reached:
        return {'status':'unknown','measurements':{},'reason':'output checkpoint unavailable'}
    if len(event.subjects) != 1:
        raise ValueError('expected-output recipe requires one subject')
    subject = event.subjects[0]
    case = _HostCase(inputs=subject.inputs, context=event.public_context)
    measured = _host_measure(subject.output, case, api)
    return {'status':'pass' if measured['score'] >= api.parameters['host_comparison']['effect_min_quality'] else 'fail',
            'measurements':measured['measurements'],'reason':'all independent expected output fields'}
''' % repr(payload['target']['output_schema'])
    return source.rstrip() + '\n' + template


def _design_layout(payload):
    """Unnest misplaced siblings in a draft. Never choose between two declarations."""
    target = payload.get('target') if isinstance(payload, dict) else None
    if not isinstance(target, dict):
        return

    def move(src, dst, name):
        if name in src:
            if name in dst:
                raise ValueError(f'duplicate design field {name}: submit it once at the documented level')
            dst[name] = src.pop(name)

    move(target, payload, 'prepare_inputs')
    output = target.get('output_schema')
    if not isinstance(output, dict):
        return
    for field in ('input_description', 'output_description', 'output_handling'):
        move(output, target, field)
    handling = target.get('output_handling')
    # Only an explicit null consumption rule permits a single normal schema.
    if isinstance(handling, dict) and 'rejection' in handling and handling['rejection'] is None:
        if set(output) == {'normal'}:
            output['rejection'] = None
        elif output.get('type') == 'object' and 'properties' in output and not {'normal','rejection'} & output.keys():
            target['output_schema'] = dict(normal=output, rejection=None)


def delivery_files(role, payload, *, phase="complete", case_refs=(), public_operations=None):
    """Compile content into the existing delivery format; never change science.

    The optional A2 design phase is target + preparer only. Host must prepare
    cases before the critic step and perform the original checks after complete.
    Code is parsed, never executed here. All scores, thresholds, units, metric
    definitions and reference choices are supplied by the agent, without defaults.
    """
    payload = copy.deepcopy(payload)
    if role == 'A1' and phase == 'complete':
        _fields(payload, ('problems',), ('integration_note',))
        if not isinstance(payload['problems'], list):
            raise ValueError('problems must be an array')
        for i, row in enumerate(payload['problems'], 1):
            if not isinstance(row, dict):
                raise ValueError('each problem must be an object')
            if 'id' in row and row['id'] != f'p{i:02d}':
                raise ValueError('conflicting problem order/id')
            row['id'] = f'p{i:02d}'
        problem_manifest(payload)
        files = {'problems.json': payload}
    elif role == "A2":
        required = ("target", "prepare_inputs")
        if phase == "complete":
            expected_recipe = 'expected_code' in payload or 'comparison' in payload
            required += ("critic", "self_test_cases") + (("expected_code", "comparison") if expected_recipe else ("critic_code",))
        elif phase == "design":
            _design_layout(payload)
        else:
            raise ValueError("A2 phase must be design or complete")
        _fields(payload, required, ("direction_notes",) if phase == "complete" else ())
        target = payload["target"]
        # No history roles is represented by an omitted optional binding. An
        # empty object has the same meaning and need not cost a model repair.
        if isinstance(target, dict) and target.get('context_bindings') == {}:
            target.pop('context_bindings')
        if isinstance(target, dict) and isinstance(target.get('context_bindings'), list):
            bindings = target['context_bindings']
            if bindings and all(isinstance(row,dict) and isinstance(row.get('role'),str) and row['role'] for row in bindings):
                roles = [row['role'] for row in bindings]
                if len(set(roles)) == len(roles):
                    target['context_bindings'] = {row['role']: {k:v for k,v in row.items() if k!='role'} for row in bindings}
        io_contract(target)
        operations = target.get("context_operations")
        if not isinstance(operations, list) or not operations or any(not isinstance(x, str) or not x for x in operations):
            raise ValueError("context_operations must name public anchor operations")
        if public_operations is not None and set(operations) - set(public_operations):
            raise ValueError("context_operations includes unpublished operations")
        if "context_bindings" in target:
            context_binding_contract(target["context_bindings"], public_operations)
        files = {"target.json": target,
                 "prepare_inputs.py": _code(payload["prepare_inputs"], ("prepare_inputs",))}
        if phase == "complete":
            critic = payload["critic"]
            if not isinstance(critic, dict) or not isinstance(critic.get("scoring"), dict):
                raise ValueError("critic.scoring must describe threshold and score meaning")
            if not expected_recipe and 'host_comparison' in critic.get('parameters', {}):
                raise ValueError('This critic uses Host comparison. Repair with expected_code; omit comparison to reuse its saved settings. '
                                 'A custom critic requires an explicit complete critic without host_comparison; frozen scientific configuration still cannot change.')
            # These two values are required constants of the existing runtime.
            # Missing scientific fields remain errors; never invent thresholds.
            for key, value in dict(direction="higher_is_better", aggregation="seed_balanced_mean").items():
                if key in critic["scoring"] and critic["scoring"][key] != value:
                    raise ValueError("incompatible fixed scoring field: " + key)
                critic["scoring"][key] = value
            checked = critic_config(copy.deepcopy(critic), public_operations=public_operations)
            code = compile_expected_critic(payload) if expected_recipe else payload['critic_code']
            checker_ids = [r.get("name", f"goal_{i}") for i, r in enumerate(checked["effects"], 1)]
            self_test_samples(payload["self_test_cases"], case_refs, checker_ids)
            files.update({"submit.json": a2_submission({"status": "prepared"}),
                          "critic.json": critic,
                          "critic.py": _code(code, ("classify_case", "evaluate", "check_effect")),
                          "self_test_cases.json": payload["self_test_cases"]})
            if "direction_notes" in payload:
                normalize_direction_notes(payload["direction_notes"])
                files["direction_notes.json"] = payload["direction_notes"]
    elif role == "A3" and phase == "complete":
        _fields(payload, ("candidates",))
        rows = payload["candidates"]
        if not isinstance(rows, list) or len(rows) != NEW_CANDIDATES:
            raise ValueError("A3 requires exactly three candidates")
        names = candidate_names([f"candidate_{i:02d}" for i in range(1, NEW_CANDIDATES + 1)])
        files = {"submit.json": {"candidates": names}}
        for name, row in zip(names, rows):
            _fields(row, ("code", "card"))
            if not isinstance(row["card"], dict):
                raise ValueError("candidate card must be an object")
            files[name + "/tool.py"] = _code(row["code"], ("run",))
            files[name + "/card.json"] = row["card"]
    elif role == "A4" and phase == "complete":
        from .delivery import MAX_PROGRAMS, tool_requirements
        _fields(payload, ("programs",), ("shared_helpers",))
        rows = payload["programs"]
        if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_PROGRAMS:
            raise ValueError("A4 requires one to five programs")
        files = {}
        for i, row in enumerate(rows, 1):
            _fields(row, ("code", "aliases"), ("helpers",))
            # Validate shape here; production acceptance resolves actual grants.
            aliases = row["aliases"]
            tool_requirements({"aliases": aliases},
                              {a: a for a in aliases if isinstance(a, str)} if isinstance(aliases, list) else {})
            prefix = f"program_{i:02d}/"
            files[prefix + "policy.py"] = _code(row["code"], ("run_task",))
            files[prefix + "tool_requirements.json"] = {"aliases": aliases}
            shared = payload.get("shared_helpers", {})
            own = row.get("helpers", {})
            if not isinstance(shared, dict) or not isinstance(own, dict):
                raise ValueError("helpers must map Python filenames to source")
            if shared.keys() & own.keys():
                raise ValueError("shared and per-program helper names must not overlap")
            helpers = shared | own
            if not isinstance(helpers, dict):
                raise ValueError("helpers must map relative Python paths to source")
            for name, code in helpers.items():
                if (not isinstance(name, str) or not name.endswith(".py")
                        or not name[:-3].isidentifier()):
                    raise ValueError("helper name must be a Python filename, e.g. core.py; Host writes helpers/core.py")
                files[prefix + "helpers/" + name] = _code(code, ())
    elif role == "A5" and phase == "complete":
        from .delivery import pool_proposal
        _fields(payload, ("add", "remove"), ("replace", "notes", "groups"))
        pool_proposal(payload)
        # Retain original annotations so the transaction records its own warnings.
        files = {"pool_update.json": payload}
    else:
        raise ValueError("unsupported scripted role or phase")
    return {name: (value.encode() if name.endswith(".py") else
                   (json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode())
            for name, value in files.items()}


def materialize_delivery(role, payload, destination, *, phase="complete", case_refs=(),
                         public_operations=None, max_file_bytes=99_999_999):
    """Publish a NEW attempt atomically; failed writes leave no half-delivery.

    destination is chosen by Host, never a model field. An isolated single Host
    writer owns its parent. Existing or indirect destinations are never replaced.
    """
    files = delivery_files(role, payload, phase=phase, case_refs=case_refs,
                           public_operations=public_operations)
    if any(len(raw) > max_file_bytes for raw in files.values()):
        raise ValueError("delivery file exceeds size budget")
    destination = Path(destination).absolute()
    if any(p.is_symlink() for p in (destination, *destination.parents)):
        raise ValueError("indirect delivery destination")
    if destination.exists():
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".scripted-", dir=destination.parent))
    try:
        for name, raw in files.items():
            path = staging / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        if role == "A3":
            candidate_layout(staging, json.loads(files["submit.json"])["candidates"])
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(destination)
        os.rename(staging, destination)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    return dict(role=role, phase=phase, status="written_for_host_checks", accepted=False,
                files={n: dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest()) for n, raw in files.items()})


def render_request(role, instruction, bundle, available_resources, *, feedback=None):
    """Build a fresh model input from current facts, without tool-call transcripts."""
    return dumps(dict(role=role, task=instruction, resources=bundle["resources"],
                      available_resources=list(available_resources), feedback=feedback,
                      actions=dict(read={"read": ["registered resource ID", "another ID"]},
                                   deliver={"deliver": "business payload described in task"}),
                      workflow="Return exactly one JSON action. Batch missing resources in read. "
                      "Host reads, writes files and runs checks. A write is not acceptance. "
                      "Preserve the capability, units, missing-data semantics and independent expectations."))


def handle_action(action, *, role, inputs_root, catalog, destination, capability=None,
                  phase="complete", case_refs=(), public_operations=None, max_read_bytes=250_000):
    """Handle one parsed JSON response; Host supplies all paths and capabilities."""
    if not isinstance(action, dict) or len(action) != 1:
        raise ValueError("return exactly one read or deliver action")
    if Reader(inputs_root).packet()["role"] != role:
        raise ValueError("action role differs from issued packet")
    if capability is not None and capability.get("role") != role:
        raise ValueError("action role differs from Host capability")
    if "read" in action:
        return read_bundle(inputs_root, catalog, action["read"], capability=capability,
                           max_bytes=max_read_bytes)
    if "deliver" in action:
        return materialize_delivery(role, action["deliver"], destination, phase=phase,
                                    case_refs=case_refs, public_operations=public_operations)
    raise ValueError("unknown action; use read or deliver")

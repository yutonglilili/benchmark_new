"""Compile agent-selected boundaries into an unchanged reference draft."""
import ast
import copy
from pathlib import Path

from .artifacts import write_json
from .discovery import extraction_reference, region_adapter_source
from .ownership import validate_optimization_plan
from .registry import fingerprint


def prepare_reference_draft(parent, directory, catalogue, plan, *, outer_program_editing=False):
    """No target selection, numerical repair, public observation or teacher data."""
    directory = Path(directory)
    source = Path(parent['files']['policy.py']).read_text()
    lines = source.splitlines(keepends=True)
    names = {n.id for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Name)}
    entries = {e['source_ref']:e for e in catalogue['entries']}
    registry = copy.deepcopy(parent['registry'])
    prepared = copy.deepcopy(plan)
    validate_optimization_plan(prepared)
    targets = {t['tool_id']:t for t in prepared['tool_targets']}
    adapters, replacements, descriptors = [], [], []
    tool_files, contracts = {}, {}
    regions = False
    candidates = [c for c in prepared['tool_candidates'] if c['disposition'] == 'extract']
    if prepared.get('discovery_error') and not candidates and not registry['tools']:
        raise ValueError('invalid discovery has no selected tool boundary; repair the plan before compilation')
    # Validate every selected boundary before writing any draft. Unrelated routing
    # metadata can remain rejected; it never transfers code generation to the agent.
    references = [extraction_reference(c, entries[c['source_ref']], source, check_interfaces=True)
                  for c in candidates]
    for candidate, reference in zip(candidates, references):
        entry = entries[candidate['source_ref']]
        boundary = candidate.get('extraction', {'mode':'function'})
        ordinal = 1
        while f't{ordinal:03d}' in registry['tools']: ordinal += 1
        tid = f't{ordinal:03d}'
        site = 'extracted_' + tid
        adapter = {'candidate_id':candidate['candidate_id'],'source_ref':candidate['source_ref'],
                   'tool_id':tid, **copy.deepcopy(boundary)}
        if boundary['mode'] == 'function':
            span = entry['line_range']
            body = (f'def {entry["name"]}(*args, **kwargs):\n'
                    f'    from runtime import call_tool\n'
                    f'    return call_tool({tid!r}, {{"args":args,"kwargs":kwargs}}, call_site_id={site!r})\n')
        else:
            regions = True
            span = boundary['line_range']
            result = 'extracted_' + tid + '_result'
            while result in names: result += '_'
            names.add(result); adapter['result_name'] = result
            body = region_adapter_source(source, adapter, tid, site)
        if any(not (span[1] < old[0] or span[0] > old[1]) for old, _ in replacements):
            raise ValueError('selected extraction regions overlap; choose independent boundaries')
        indent = lines[span[0]-1][:len(lines[span[0]-1])-len(lines[span[0]-1].lstrip())]
        replacements.append((span, ''.join(indent+line for line in body.splitlines(keepends=True))))
        origin = 'source:' + fingerprint([parent['version'],candidate['source_ref'],adapter.get('line_range')])
        registry['tools'][tid] = {'name':tid,'origin':origin,'call_sites':[site]}
        contract = {'name':tid,'purpose':candidate['reason'],'replayable':True,
                    'input_notes':candidate['optimization']['input_names'],
                    'output_notes':candidate['optimization']['preserved_semantics'],
                    'replay_comparison':{'mode':'exact'}}
        tool_files[tid] = reference
        contracts[tid] = contract
        targets[tid] = {'tool_id':tid,'failure_hypothesis':candidate['failure_hypothesis'],
            'evidence_refs':candidate['evidence_refs'],'depends_on':[],
            'optimization':copy.deepcopy(candidate['optimization'])}
        adapters.append(adapter)
        descriptors.append({'tool_id':tid,'source_ref':candidate['source_ref'],'adapter':adapter,
                            'source_hash':fingerprint(reference)})
    for span, body in sorted(replacements, key=lambda item:item[0][0], reverse=True):
        lines[span[0]-1:span[1]] = [body]
    policy = ''.join(lines)
    if regions: policy = 'from runtime import call_tool\n' + policy
    ast.parse(policy)
    for tid, reference in tool_files.items():
        path = directory/'tools'/(tid+'.py')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(reference)
        write_json(directory/'contracts'/(tid+'.json'), contracts[tid])
    (directory/'policy.py').write_text(policy)
    prepared['tool_targets'] = list(targets.values())
    write_json(directory/'registry.json', registry)
    write_json(directory/'plan.json', prepared)
    write_json(directory/'extraction.json', adapters)
    tools = sorted(registry['tools'])
    return {'extractions':descriptors, 'draft_tools':tools,
            'frozen_tools':[] if outer_program_editing else tools,
            'editable_tools':tools if outer_program_editing else [],
            'scope':('Controller supplied an original-code starting draft. The outer agent may edit the complete program and tools before fresh capture; only the subsequent inner comparison freezes interfaces.'
                     if outer_program_editing else
                     'Controller compiled selected original algorithms and transparent adapters. Legacy preparation preserves these algorithms.')}

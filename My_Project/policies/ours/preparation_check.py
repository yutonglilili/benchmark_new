"""Read-only preparation checks; also runnable as a published standalone script."""
import argparse
import ast
import json
import math
from pathlib import Path


def validate_schema(schema, path='output_schema'):
    """Reject malformed generated contracts before they reach evaluation."""
    if not isinstance(schema, dict):
        raise ValueError('output_schema must be an object')
    allowed = {'type', 'required', 'properties', 'items', 'shape', 'finite', 'minimum', 'maximum', 'nullable'}
    if set(schema) - allowed:
        raise ValueError(f'{path}: unsupported output_schema keys {sorted(set(schema) - allowed)}')
    if 'type' in schema and schema['type'] not in {'dict', 'list', 'tuple', 'array', 'number', 'string', 'bool'}:
        raise ValueError(f"{path}: unsupported output_schema type {schema['type']!r}; "
                         'use dict/list/tuple/array/number/string/bool')
    if 'required' in schema and (not isinstance(schema['required'], list) or any(not isinstance(k, str) for k in schema['required'])):
        raise ValueError('schema required must contain property names')
    if 'properties' in schema:
        if not isinstance(schema['properties'], dict) or any(not isinstance(k, str) for k in schema['properties']):
            raise ValueError('schema properties must be an object')
        for name, child in schema['properties'].items():
            validate_schema(child, path + '.' + name)
    if 'items' in schema:
        if schema.get('type') not in (None, 'list', 'tuple', 'array'):
            raise ValueError(path + ': items require a sequence type')
        if isinstance(schema['items'], list):
            for index, child in enumerate(schema['items']):
                validate_schema(child, f'{path}.items[{index}]')
        else:
            validate_schema(schema['items'], path + '.items')
    if 'shape' in schema and (not isinstance(schema['shape'], list) or any(d is not None and (type(d) is not int or d < 0) for d in schema['shape'])):
        raise ValueError('shape must contain nonnegative dimensions or null')
    if 'finite' in schema and type(schema['finite']) is not bool:
        raise ValueError('schema finite must be boolean')
    if 'nullable' in schema and type(schema['nullable']) is not bool:
        raise ValueError('schema nullable must be boolean')
    for key in ('minimum', 'maximum'):
        if key in schema and (type(schema[key]) not in (float, int) or not math.isfinite(schema[key])):
            raise ValueError('schema bound must be a finite number')
    if 'minimum' in schema and 'maximum' in schema and schema['minimum'] > schema['maximum']:
        raise ValueError('schema minimum exceeds maximum')


def check_target_coverage(required, prepared, registry):
    if not isinstance(prepared, dict) or not isinstance(prepared.get('tool_targets'), list):
        raise ValueError('plan.json.tool_targets must be a list')
    if not isinstance(registry, dict) or not isinstance(registry.get('tools'), dict):
        raise ValueError('registry.json.tools must be an object')
    targets = {t['tool_id'] for t in prepared['tool_targets']}
    missing_targets = sorted(set(required) - targets)
    missing_registry = sorted(set(required) - registry['tools'].keys())
    if missing_targets or missing_registry:
        raise ValueError('policy preparation silently dropped a selected tool: '
                         f'plan.json.tool_targets missing={missing_targets}; '
                         f'registry.json.tools missing={missing_registry}. '
                         'Restore these selected tool IDs in the submitted files; '
                         'the discovery feedback plan may predate extraction and '
                         'must not replace the prepared plan.')


def check_inventory_coverage(required, reviewed):
    missing = sorted(set(required) - set(reviewed))
    if missing:
        raise ValueError('discovery omitted source entries: ' + ', '.join(missing))


def check_candidate_evidence(candidate, valid_refs=None):
    cid, ref = candidate.get('candidate_id'), candidate.get('source_ref')
    refs = candidate.get('evidence_refs')
    if not isinstance(refs, list) or not refs:
        raise ValueError(f'candidate {cid} ({ref}) needs actual execution/call evidence_refs')
    invalid = [r for r in refs if not isinstance(r, str) or not r.strip()
               or (valid_refs is not None and r not in valid_refs)]
    if invalid:
        raise ValueError(f'candidate {cid} ({ref}) has invalid evidence_refs: {invalid!r}; '
                         'copy exact IDs from development.executions/cases')


def check_plan_coverage(plan, required):
    if not isinstance(plan, dict):
        raise ValueError('plan.json must be an object')
    candidates = plan.get('tool_candidates')
    if not isinstance(candidates, list):
        raise ValueError('tool_candidates must review the actual source inventory')
    check_inventory_coverage(required, [c.get('source_ref') for c in candidates
                                       if isinstance(c, dict)])
    for candidate in candidates:
        if not isinstance(candidate, dict):
            raise ValueError('tool candidate must be an object')
        check_candidate_evidence(candidate)


def check_runtime_binding(tree, filename):
    """Catch an unbound canonical dispatcher without guessing dynamic globals."""
    nodes = list(ast.walk(tree))
    references = [n for n in nodes if isinstance(n, ast.Attribute)
                  and n.attr == 'call_tool' and isinstance(n.value, ast.Name)
                  and n.value.id == 'runtime']
    if not references:
        return
    bound = any(isinstance(n, ast.Name) and n.id == 'runtime' and isinstance(n.ctx, ast.Store)
                or isinstance(n, ast.arg) and n.arg == 'runtime'
                or isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == 'runtime'
                or isinstance(n, ast.ExceptHandler) and n.name == 'runtime'
                for n in nodes)
    for n in nodes:
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            bound |= any((a.asname or a.name.split('.')[0]) == 'runtime' for a in n.names)
    dynamic = any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                  and n.func.id in {'globals', 'locals', 'exec', 'eval'} for n in nodes)
    if not bound and not dynamic:
        raise ValueError(f'{filename}:{references[0].lineno}: runtime.call_tool uses an undefined runtime; '
                         'import runtime before calling it. The runner does not inject this name.')


def check_preparation(directory, required, required_source_refs=None):
    root = Path(directory)
    problems = []

    def read(name):
        path = root / name
        if not path.resolve().is_relative_to(root.resolve()):
            raise ValueError('file resolves outside submission: ' + name)
        return path.read_text()

    try:
        plan = json.loads(read('plan.json'))
        registry = json.loads(read('registry.json'))
        check_target_coverage(required, plan, registry)
        if required_source_refs is not None:
            check_plan_coverage(plan, required_source_refs)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        problems.append(str(exc))
        registry = None
    names = ['policy.py']
    if registry is not None:
        for tid in registry['tools']:
            if not isinstance(tid, str) or Path(tid).name != tid or tid in {'.', '..'}:
                problems.append('invalid tool ID: ' + repr(tid))
                continue
            names.append('tools/' + tid + '.py')
            try:
                contract = json.loads(read('contracts/' + tid + '.json'))
                if 'output_schema' in contract:
                    validate_schema(contract['output_schema'])
                if contract['name'] != registry['tools'][tid]['name']:
                    problems.append('contract name differs from registry: ' + tid)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                problems.append('contract ' + tid + ': ' + str(exc))
    for name in names:
        try:
            check_runtime_binding(ast.parse(read(name), filename=name), name)
        except (OSError, ValueError, SyntaxError) as exc:
            problems.append(name + ': ' + str(exc))
    return {'passed': not problems, 'problems': problems,
            'scope': 'Selected tool coverage, required program/tool/contract files, Python syntax, '
                     'obviously unbound runtime dispatch, contract names and output-schema definitions; '
                     'when source requirements are supplied, source coverage and nonempty evidence references. '
                     'Evidence ID membership, remaining controller checks, interface wiring and physical '
                     'behavior remain unverified.'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory')
    parser.add_argument('--requirements', required=True)
    args = parser.parse_args()
    requirements = json.loads(Path(args.requirements).read_text())
    result = check_preparation(args.directory, requirements['required_tool_ids'],
                               requirements.get('required_source_refs'))
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result['passed'] else 1)

"""Source-grounded tool discovery and controller-owned extraction references."""
from __future__ import annotations

import ast
import copy
import symtable
from pathlib import Path

from .artifacts import read_json, semantic_tree, canonical_function_order, _reads_metadata
from .bootstrap import extract, NUMERICAL_IMPORTS, PURE_BUILTINS, literal_initializer
from .evidence import scoped_archive
from .registry import fingerprint, tool_view
from .preparation_check import check_target_coverage, check_inventory_coverage, check_candidate_evidence

DISPOSITIONS = {'select', 'extract', 'blocked', 'not_relevant'}
BLOCKERS = {'missing_calls', 'non_replayable', 'runtime_dependency'}


def supported_blockers(entry):
    """Controller-declared capabilities, using the same facts as validation."""
    kinds = []
    if entry.get('tool_id') and not entry.get('compatible_calls'):
        kinds.append('missing_calls')
    if not entry.get('replayable', True):
        kinds.append('non_replayable')
    if 'tool_id' not in entry and entry.get('extraction_issue'):
        kinds.append('runtime_dependency')
    return kinds


def evidence_ids(archive):
    return {row['id'] for key in ('cases', 'executions') for row in archive[key]}


def inventory_index(catalogue, details_file):
    """Model-facing index; original source stays available in the detail file.

    Controller validation and reference compilation use the full catalogue.
    Keeping code out of the index avoids repeating the policy and its helpers.
    """
    return {**catalogue, 'details_file': details_file, 'entries': [
        {k: v for k, v in entry.items() if k not in ('source', 'function_reference')}
        | {'function_reference_available': bool(entry.get('function_reference'))}
        for entry in catalogue['entries']]}


def inventory(bundle, task_id, archive):
    source = Path(bundle['files']['policy.py']).read_text()
    tree = ast.parse(source)
    entries = []
    for tid, entry in bundle['registry']['tools'].items():
        data = scoped_archive(archive, tool_view(bundle, task_id, tid), version=bundle['version'])
        calls = sum(bool(c.get('input_replayable')) for c in data['cases'])
        entries.append({'source_ref': 'tool:' + tid, 'tool_id': tid, 'name': entry['name'],
            'origin': entry['origin'], 'replayable': bundle['contracts'][tid]['replayable'],
            'compatible_calls': calls, 'eligible_hint': bundle['contracts'][tid]['replayable'],
            'controller_ready': bool(calls and bundle['contracts'][tid]['replayable'])})

    class Visitor(ast.NodeVisitor):
        def __init__(self):
            self.scope = []

        def visit_FunctionDef(self, node):
            qualified = '.'.join([*self.scope, node.name])
            text = ast.get_source_segment(source, node)
            # IDs bind this inventory snapshot. Tool identities bind the saved
            # extraction lineage and do not change when the next snapshot does.
            ref = 'code:' + qualified + ':' + fingerprint(text)[:16]
            error, reference = None, None
            try:
                if self.scope:
                    raise ValueError('nested scope needs explicit snapshot inputs')
                reference = extract(source, node.name)[1]
            except ValueError as exc:
                error = str(exc)
            calls = sorted({ast.unparse(n.func) for n in ast.walk(node) if isinstance(n, ast.Call)})
            dispatcher = None
            if (len(node.body) == 2 and isinstance(node.body[0], ast.ImportFrom)
                    and node.body[0].module == 'runtime' and isinstance(node.body[1], ast.Return)
                    and isinstance(node.body[1].value, ast.Call)):
                call = node.body[1].value
                names = {a.asname or a.name for a in node.body[0].names if a.name == 'call_tool'}
                if (isinstance(call.func, ast.Name) and call.func.id in names and call.args
                        and isinstance(call.args[0], ast.Constant) and call.args[0].value in bundle['registry']['tools']
                        and not any(isinstance(n, (ast.BinOp, ast.UnaryOp, ast.Subscript)) for arg in call.args[1:] for n in ast.walk(arg))):
                    dispatcher = call.args[0].value
                    reference, error = None, 'registered dispatcher; select tool:' + dispatcher
            entries.append({'source_ref': ref, 'name': qualified, 'line_range': [node.lineno, node.end_lineno],
                'body_line_range': [node.body[0].lineno, node.body[-1].end_lineno],
                'source_sha256': fingerprint(text), 'source': text,
                'statement_ranges': [[n.lineno, n.end_lineno] for n in node.body],
                'calls': calls, 'eligible_hint': error is None, 'extraction_issue': error,
                'function_reference': reference,
                'capture_interface': {'input_names':['args','kwargs'],'output_names':['output'],
                    'parameter_names':[a.arg for a in [*node.args.posonlyargs,*node.args.args]],
                    'note':'Function arguments are inside args/kwargs, not top-level replay dictionary keys.'} if reference else None,
                'function_origin': 'source:' + fingerprint([bundle['version'], ref, None]),
                'registered_dispatcher': dispatcher,
                'controller_ready': False})
            self.scope.append(node.name)
            self.generic_visit(node)
            self.scope.pop()

    Visitor().visit(tree)
    numerical_aliases = {a.asname or a.name.split('.')[0] for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))
                         for a in n.names if (getattr(n, 'module', None) or a.name).split('.')[0] in NUMERICAL_IMPORTS}
    computations = [n for n in tree.body if isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign)) and any(
        isinstance(v, (ast.BinOp, ast.UnaryOp)) or (isinstance(v, ast.Call) and
        (ast.unparse(v.func).split('.')[0] in numerical_aliases or ast.unparse(v.func) in PURE_BUILTINS))
        for v in ast.walk(n))]
    if computations:
        ref = 'code:<module>:' + fingerprint(source)[:16]
        entries.append({'source_ref': ref, 'name': '<module>', 'kind': 'module',
            'line_range': [1, len(source.splitlines())], 'statement_ranges': [[n.lineno, n.end_lineno] for n in computations],
            'source_sha256': fingerprint(source), 'source': source[:4096],
            'eligible_hint': True, 'extraction_issue': 'module statements need explicit snapshot inputs',
            'controller_ready': False, 'function_reference': None})
    for entry in entries:
        entry['supported_blockers'] = supported_blockers(entry)
    return {'bundle_id': bundle['version'], 'policy_hash': bundle['hashes']['policy.py'],
            'entries': entries, 'inventory_id': fingerprint(entries)}


def extraction_reference(candidate, entry, source=None, *, check_interfaces=False):
    """One validation path for plan admission and original-code compilation."""
    cid, ref = candidate['candidate_id'], candidate['source_ref']
    boundary = candidate.get('extraction', {'mode': 'function'})
    if not isinstance(boundary, dict):
        raise ValueError(f'candidate {cid} extraction must be a boundary object')
    if boundary.get('mode') == 'function' and not entry.get('function_reference'):
        raise ValueError(f'candidate {cid} ({ref}) cannot extract the whole function: '
                         f'{entry.get("extraction_issue")}; declare extraction with mode=region, '
                         'line_range, input_names and output_names for a numerical region')
    if boundary.get('mode') not in {'function', 'region'}:
        raise ValueError(f'candidate {cid} has invalid extraction mode')
    if check_interfaces and boundary.get('mode') == 'function':
        brief = candidate.get('optimization', {})
        if brief.get('input_names') != ['args', 'kwargs'] or brief.get('output_names') != ['output']:
            raise ValueError(f'candidate {cid}: whole-function run(inputs) captures input_names=["args","kwargs"] '
                             'and output_names=["output"]. Describe original parameters and return meaning in preserved_semantics; '
                             'parameter names are not replay dictionary keys. Use a named region if that interface is required.')
    if source is not None:
        try:
            reference = reference_source(source, entry, boundary)
            compile(reference, '<discovery-reference>', 'exec')
            return reference
        except (ValueError, SyntaxError, TypeError, KeyError) as exc:
            raise ValueError(f'candidate {cid} ({ref}) has an invalid offline boundary: {exc}') from exc


def validate_discovery(plan, catalogue, archive, *, required=True, source=None, check_interfaces=False, joint_scope=False, allow_interface_changes=False):
    """An empty target list must not hide runnable tools or omitted source."""
    items = {e['source_ref']: e for e in catalogue['entries']}
    candidates = plan.get('tool_candidates')
    if not isinstance(candidates, list):
        raise ValueError('tool_candidates must review the actual source inventory')
    seen, names = set(), set()
    valid_refs = evidence_ids(archive)
    selected = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            raise ValueError('tool candidate must be an object')
        ref, cid = candidate.get('source_ref'), candidate.get('candidate_id')
        if ref not in items or (ref in seen and 'tool_id' in items[ref]) or not isinstance(cid, str) or not cid or cid in names:
            raise ValueError('each inventory source needs one unique candidate identity (candidate_id); '
                             f'rejected source_ref={ref!r}, candidate_id={cid!r}')
        seen.add(ref); names.add(cid)
        disposition = candidate.get('disposition')
        refs = candidate.get('evidence_refs')
        if disposition not in DISPOSITIONS or not isinstance(candidate.get('reason'), str) or not candidate['reason'].strip():
            raise ValueError('candidate requires disposition and specific reason')
        check_candidate_evidence(candidate, valid_refs)
        entry = items[ref]
        if disposition in {'select', 'extract'}:
            if not isinstance(candidate.get('failure_hypothesis'), str) or not candidate['failure_hypothesis'].strip():
                raise ValueError('selected candidate needs an improvement hypothesis')
            if disposition == 'select' and 'tool_id' not in entry:
                if entry.get('registered_dispatcher'):
                    raise ValueError(f'candidate {cid} ({ref}) is a dispatcher for registered '
                        f'tool:{entry["registered_dispatcher"]}; review this code alias as not_relevant '
                        'and select the canonical tool source. Do not extract or re-register the wrapper.')
                raise ValueError(f'candidate {cid} ({ref}): unregistered source requires extraction first')
            if disposition == 'extract' and 'tool_id' in entry:
                raise ValueError('an existing identity cannot be extracted again')
            if disposition == 'extract' and entry.get('registered_dispatcher'):
                raise ValueError('registered dispatcher must use its existing tool identity')
            if disposition == 'extract':
                extraction_reference(candidate, entry, source, check_interfaces=check_interfaces and not allow_interface_changes)
            selected.append(candidate)
        if disposition == 'blocked':
            blocker = candidate.get('blocker', {})
            if not isinstance(blocker, dict):
                raise ValueError(f'candidate {cid} ({ref}) blocker must be an object with kind')
            kind = blocker.get('kind')
            if kind not in BLOCKERS:
                raise ValueError('blocked candidate requires a supported objective blocker')
            allowed = supported_blockers(entry)
            if kind not in allowed:
                reasons = {'missing_calls': 'missing_calls contradicts capture evidence',
                    'non_replayable': 'non_replayable contradicts the frozen contract',
                    'runtime_dependency': 'runtime_dependency requires an actual unresolved source dependency'}
                raise ValueError(f'{reasons[kind]}: candidate {cid} ({ref}); supported_blockers={allowed}')
    check_inventory_coverage(items, seen)
    available = [e for e in items.values() if e.get('controller_ready') or e.get('eligible_hint')]
    if required and available and not selected:
        raise ValueError('inner loop required: review cannot discard all available computations')
    # Whole-function dependency hints cannot veto an agent-selected pure region.
    # Extraction, reference reproduction and post-capture admission still have
    # to establish actual replayability before an unavailable target can count.
    if required and available and not any(c['disposition'] == 'extract'
                                          or items[c['source_ref']].get('controller_ready')
                                          or items[c['source_ref']].get('eligible_hint') for c in selected):
        raise ValueError('selected blockers cannot substitute for available tool candidates')
    if len(selected) > 3:
        raise ValueError('nominate at most three tools; review the remaining source without extracting it')
    if check_interfaces:
        spans = []
        for candidate in selected:
            if candidate['disposition'] != 'extract': continue
            entry = items[candidate['source_ref']]
            boundary = candidate.get('extraction', {'mode':'function'})
            span = boundary['line_range'] if boundary['mode'] == 'region' else entry['line_range']
            if any(not (span[1] < old[0] or span[0] > old[1]) for old in spans):
                raise ValueError('selected extraction regions overlap; select independent source boundaries')
            spans.append(span)
    if required and not joint_scope and selected and not any(c['disposition'] == 'extract' for c in selected) and not any(
            not t.get('depends_on') for t in plan['tool_targets']):
        raise ValueError('inner loop required: all selected tools cannot hide behind unresolved dependencies')
    return selected


def region_return_kind(source, extraction):
    """Explicit output names map a final value/tuple; preserve the caller return."""
    import textwrap
    start, end = extraction['line_range']
    region = ast.parse(textwrap.dedent('\n'.join(source.splitlines()[start-1:end])))
    returns = [n for n in ast.walk(region) if isinstance(n, ast.Return)]
    if not returns:
        return None
    if not isinstance(region.body[-1], ast.Return) or any(n.value is None for n in returns):
        raise ValueError('return region must finish with a value on every normal path')
    if any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) for n in ast.walk(region)):
        raise ValueError('return region may not contain nested definitions')
    shapes = set()
    unpack = len(extraction['output_names']) > 1
    for node in returns:
        value = node.value
        kind = 'tuple' if unpack and isinstance(value, ast.Tuple) else 'value'
        if isinstance(value, ast.Tuple) and any(isinstance(n, ast.Starred) for n in value.elts):
            raise ValueError('returned tuple must have a fixed number of outputs')
        count = len(value.elts) if kind == 'tuple' else 1
        if count != len(extraction['output_names']):
            raise ValueError('region output_names must match returned values in order')
        shapes.add(kind)
    if len(shapes) != 1:
        raise ValueError('return region must preserve one return shape across branches')
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Try) and node.finalbody and node.lineno <= start <= end <= node.end_lineno:
            raise ValueError('return region inside try/finally cannot discard caller locals')
    return shapes.pop()


def region_state_inputs(region, inputs):
    """Find fall-through outputs whose old caller value must be captured.

    Python treats a name assigned in one branch as local on every path. A
    module constant or copied helper cannot supply that name on the other
    branch. Loops may execute zero times; exception handlers are alternatives.
    This checks state outputs, not a complete Python data-flow analysis.
    """
    def targets(nodes):
        return {n.id for node in nodes for n in ast.walk(node)
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}

    def bound_after(body, bound):
        bound = set(bound)
        for node in body:
            if isinstance(node, ast.Assign):
                bound.update(targets(node.targets))
            elif isinstance(node, ast.AnnAssign) and node.value is not None:
                bound.update(targets([node.target]))
            elif isinstance(node, ast.If):
                bound = bound_after(node.body, bound) & bound_after(node.orelse, bound)
            elif isinstance(node, ast.Try):
                normal = bound_after(node.orelse, bound_after(node.body, bound))
                branches = [normal, *(bound_after(h.body, bound) for h in node.handlers)]
                bound = bound_after(node.finalbody, set.intersection(*branches))
            elif isinstance(node, (ast.For, ast.While, ast.With, ast.Match)):
                # Do not assume a loop executes, an exception is unsuppressed,
                # or a pattern matches. Preserve already captured state only.
                pass
        return bound

    assigned = targets(region.body)
    return assigned - bound_after(region.body, inputs)


def reference_source(source, entry, extraction):
    """Keep the selected algorithm verbatim; interface adaptation is explicit."""
    if extraction.get('mode') == 'function':
        if '.' in entry['name']:
            raise ValueError('nested function requires region extraction with explicit inputs')
        return extract(source, entry['name'])[1]
    if extraction.get('mode') != 'region':
        raise ValueError('extraction mode must be function or region')
    span = extraction.get('line_range')
    inputs, outputs = extraction.get('input_names'), extraction.get('output_names')
    if (not isinstance(span, list) or len(span) != 2 or any(type(x) is not int for x in span)
            or not entry['line_range'][0] + (entry.get('kind') != 'module') <= span[0] <= span[1] <= entry['line_range'][1]):
        raise ValueError('region must be inside the reviewed source function')
    for names in (inputs, outputs):
        if not isinstance(names, list) or len(set(names)) != len(names) or any(not isinstance(n, str) or not n.isidentifier() for n in names):
            raise ValueError('region input/output names must be explicit identifiers')
    if not outputs:
        raise ValueError('region must return actual downstream variables')
    import textwrap
    original = ast.parse(source)
    # A region must consist of consecutive complete statements in one body.
    # Walking every body also permits regions inside loops/branches.
    complete = False
    for node in ast.walk(original):
        for field in ('body', 'orelse', 'finalbody'):
            statements = getattr(node, field, [])
            if not isinstance(statements, list):
                continue
            for start, statement in enumerate(statements):
                if not isinstance(statement, ast.stmt) or statement.lineno != span[0]:
                    continue
                complete |= any(isinstance(last, ast.stmt) and last.end_lineno == span[1]
                                for last in statements[start:])
    if not complete:
        raise ValueError('region boundary must contain consecutive complete AST statements')
    body = textwrap.dedent('\n'.join(source.splitlines()[span[0]-1:span[1]]))
    region = ast.parse(body)
    return_kind = region_return_kind(source, extraction)
    if not region.body or any(isinstance(n, (ast.Global, ast.Nonlocal, ast.Yield, ast.Await)) for n in ast.walk(region)):
        raise ValueError('region control transfer or implicit state cannot be adapted silently')
    if not return_kind:
        missing_state = set(outputs) & region_state_inputs(region, inputs)
        if missing_state:
            raise ValueError('region outputs need prior caller state in input_names or a complete assignment boundary: '
                             + ', '.join(sorted(missing_state)))
    if return_kind:
        class BindReturns(ast.NodeTransformer):
            def visit_Return(self, node):
                values = node.value.elts if return_kind == 'tuple' else [node.value]
                return ast.copy_location(ast.Return(value=ast.Dict(
                    keys=[ast.Constant(n) for n in outputs], values=values)), node)
        region = BindReturns().visit(region)
        body = ast.unparse(ast.fix_missing_locations(region))
    imports = [n for n in ast.parse(source).body if isinstance(n, (ast.Import, ast.ImportFrom))
               and all((getattr(n, 'module', None) or a.name).split('.')[0] in NUMERICAL_IMPORTS
                       for a in n.names)]
    constants = []
    numpy_aliases = {a.asname or a.name for n in imports if isinstance(n, ast.Import)
                     for a in n.names if a.name == 'numpy'}
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and all(isinstance(t, ast.Name) for t in node.targets):
            if literal_initializer(node.value, numpy_aliases): constants.append(node)
    bindings = '\n'.join(f'    {n} = inputs[{n!r}]' for n in inputs)
    returned = ', '.join(f'{n!r}: {n}' for n in outputs)
    def render(constants):
        return ('\n'.join(ast.unparse(n) for n in [*imports, *constants]) + '\n\ndef run(inputs):\n'
                + bindings + '\n' + textwrap.indent(body, '    ') + '\n'
                + ('' if return_kind else '    return {' + returned + '}\n'))
    result = render(constants)
    # Reuse the existing syntax-only dependency closure for pure helpers.
    # This does not execute generated code and keeps the helper in this tool.
    functions = {n.name: n for n in original.body if isinstance(n, ast.FunctionDef)}
    helpers = {}
    def missing_globals(program):
        table = symtable.symtable(program, '<extraction-reference>', 'exec')
        known_names = set(table.get_identifiers()) | PURE_BUILTINS
        missing = set()
        def visit(scope):
            missing.update(s.get_name() for s in scope.get_symbols()
                           if s.is_referenced() and s.is_global() and s.get_name() not in known_names)
            for child in scope.get_children():
                visit(child)
        for child in table.get_children():
            visit(child)
        return missing
    for dependency in sorted(missing_globals(result)):
        if dependency not in functions:
            raise ValueError('region has uncaptured dependencies: ' + dependency)
        # A copied dependency need not itself produce the region's output:
        # diagnostic logging helpers remain helpers, never separate tool targets.
        helper_source = ast.parse(extract(source, dependency, require_output=False)[1])
        for node in helper_source.body:
            if isinstance(node, ast.FunctionDef) and node.name == 'run':
                continue
            helpers[ast.dump(node, include_attributes=False)] = node
    helper_nodes = list(helpers.values())
    def render_with_helpers(constants):
        return '\n'.join(ast.unparse(n) for n in helper_nodes) + '\n' + render(constants)
    result = render_with_helpers(constants)
    module = symtable.symtable(result, '<extraction-reference>', 'exec')
    known = set(module.get_identifiers()) | PURE_BUILTINS
    def inspect(scope):
        missing = {s.get_name() for s in scope.get_symbols() if s.is_referenced() and s.is_global()} - known
        if missing:
            raise ValueError('region has uncaptured dependencies: ' + ', '.join(sorted(missing)))
        for child in scope.get_children():
            inspect(child)
    for child in module.get_children():
        inspect(child)
    # Only constants read by the extracted computation belong to its boundary.
    # Caller-bound inputs are locals, even when a same-named policy constant
    # exists. Literal assignments have no dependencies or execution effects.
    required_globals = set()
    def collect_globals(scope):
        required_globals.update(s.get_name() for s in scope.get_symbols()
                                if s.is_referenced() and s.is_global())
        for child in scope.get_children():
            collect_globals(child)
    for child in module.get_children():
        collect_globals(child)
    constants = [node for node in constants
                 if any(target.id in required_globals for target in node.targets)]
    return render_with_helpers(constants)


def same_extracted_algorithm(reference, submitted):
    """Ignore unused/redundant numerical imports; keep computations exact.

    Region adapters include math/NumPy imports even when the selected region
    does not use them, or repeat imports from copied helpers. Their omission
    is packaging cleanup, not optimization. New imports, necessary imports,
    dynamic namespace access and executable AST
    changes remain subject to the original exact comparison.
    """
    original = semantic_tree(reference)
    candidate = semantic_tree(submitted)
    dump = lambda tree: ast.dump(tree, include_attributes=False)
    if dump(original) == dump(candidate):
        return True
    names = {n.id for n in ast.walk(original) if isinstance(n, ast.Name)}
    if names & {'globals', 'locals', 'vars', 'eval', 'exec', '__import__', '__builtins__'}:
        return False
    removable = {dump(n) for n in original.body if isinstance(n, ast.Import)
                 and all(a.name in {'math', 'numpy'}
                         and (a.asname or a.name) not in names for a in n.names)}
    for tree in (original, candidate):
        body, imports = [], {}
        for node in tree.body:
            key = dump(node)
            if key in removable:
                continue
            if isinstance(node, ast.Import) and all(a.name in {'math', 'numpy'} for a in node.names):
                if key in imports:
                    continue
                bound = {a.asname or a.name for a in node.names}
                imports = {k: v for k, v in imports.items() if not v & bound}
                imports[key] = bound
            elif isinstance(node, ast.FunctionDef):
                args = [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs,
                        *[a for a in (node.args.vararg, node.args.kwarg) if a is not None]]
                safe = (not node.decorator_list and node.returns is None
                        and all(a.annotation is None for a in args)
                        and all(v is None or literal_initializer(v, set())
                                for v in [*node.args.defaults, *node.args.kw_defaults])
                        and all(node.name not in bound for bound in imports.values()))
                if not safe:
                    imports.clear()
            else:
                # Executable module statements may rebind import aliases.
                imports.clear()
            body.append(node)
        tree.body = body
        canonical_function_order(tree)
    return dump(original) == dump(candidate)


def _lexical_function(scope, name):
    """Find one immediate lexical function through non-scope control blocks."""
    matches = []

    def visit(node):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.FunctionDef):
                if child.name == name:
                    matches.append(child)
            elif not isinstance(child, (ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                visit(child)

    visit(scope)
    return matches[0] if len(matches) == 1 else None


def region_adapter_source(source, item, tool_id, call_site):
    """One transparent caller representation for compilation and verification."""
    result = item['result_name']
    inputs = ', '.join(f'{name!r}: {name}' for name in item['input_names'])
    body = f'{result} = call_tool({tool_id!r}, {{{inputs}}}, call_site_id={call_site!r})\n'
    return_kind = region_return_kind(source, item)
    if return_kind:
        values = ', '.join(f'{result}[{name!r}]' for name in item['output_names'])
        body += f'return ({values},)\n' if return_kind == 'tuple' else f'return {values}\n'
    else:
        body += ''.join(f'{name} = {result}[{name!r}]\n' for name in item['output_names'])
    return body


def _same_region_adapter(actual, expected):
    """Preserve original bindings while accepting extra, already-bound inputs."""
    dump = lambda node: ast.dump(node, include_attributes=False)
    if len(actual) != len(expected) or any(dump(a) != dump(b)
                                         for a, b in zip(actual[1:], expected[1:])):
        return False
    first = actual[0]
    if not (isinstance(first, ast.Assign) and isinstance(first.value, ast.Call)
            and len(first.value.args) == 2 and isinstance(first.value.args[1], ast.Dict)):
        return False
    supplied = first.value.args[1]
    if any(not isinstance(key, ast.Constant) or not isinstance(key.value, str)
           for key in supplied.keys):
        return False
    keys = [key.value for key in supplied.keys]
    if len(set(keys)) != len(keys):
        return False
    required = {key.value for key in expected[0].value.args[1].keys}
    if any(not isinstance(value, ast.Name) for key, value in zip(keys, supplied.values)
           if key not in required):
        return False
    # Project only for comparison; never rewrite the submitted caller or its
    # captured inputs. Required key/value bindings, order, call identity and
    # every output consumer retain the exact controller-generated AST.
    projected = copy.deepcopy(first)
    inputs = projected.value.args[1]
    keep = [i for i, key in enumerate(keys) if key in required]
    inputs.keys = [inputs.keys[i] for i in keep]
    inputs.values = [inputs.values[i] for i in keep]
    return dump(projected) == dump(expected[0])


def verify_extractions(parent, submitted, catalogue, discovery, output_root, *, allow_outer_edits=False):
    registry = read_json(submitted / 'registry.json')
    new_ids = set(registry['tools']) - set(parent['registry']['tools'])
    path = submitted / 'extraction.json'
    manifests = read_json(path) if path.exists() else []
    if not isinstance(manifests, list):
        raise ValueError('extraction.json must be a list')
    candidates = {c['candidate_id']: c for c in discovery.get('tool_candidates', []) if c['disposition'] == 'extract'}
    entries = {e['source_ref']: e for e in catalogue['entries']}
    source = Path(parent['files']['policy.py']).read_text()
    references = {}
    for item in manifests:
        if not isinstance(item, dict) or item.get('candidate_id') not in candidates:
            raise ValueError('extraction must match a source-grounded selected candidate')
        candidate = candidates[item['candidate_id']]
        tid = item.get('tool_id')
        if tid not in new_ids or tid in references or item.get('source_ref') != candidate['source_ref']:
            raise ValueError('extraction mapping or stable tool identity is invalid')
        entry = entries[item['source_ref']]
        boundary = candidate.get('extraction')
        if boundary is not None and any(item.get(k) != boundary.get(k) for k in
                ('mode', 'line_range', 'input_names', 'output_names')):
            raise ValueError(f'extraction {item["candidate_id"]} changed its reviewed offline boundary')
        reference = reference_source(source, entry, item)
        expected_origin = 'source:' + fingerprint([parent['version'], item['source_ref'], item.get('line_range')])
        if registry['tools'][tid]['origin'] != expected_origin:
            raise ValueError('new tool origin must equal controller supplied source identity: ' + expected_origin)
        reference_path = Path(output_root) / (tid + '.py')
        reference_path.parent.mkdir(parents=True, exist_ok=True)
        if reference_path.exists() or reference_path.is_symlink():
            if reference_path.is_symlink() or reference_path.read_bytes() != reference.encode():
                raise ValueError('extraction reference changed on resume: ' + tid)
        else:
            reference_path.write_text(reference)
        if not allow_outer_edits and not same_extracted_algorithm(reference_path, submitted / f'tools/{tid}.py'):
            raise ValueError('policy preparation changed the extracted algorithm; optimize it in the inner loop')
        if allow_outer_edits:
            # Retain the source-grounded extraction as provenance. The outer
            # submission may rewrite its implementation/caller; fresh sealed
            # program captures, not original-reference equality, validate it.
            reference_path.chmod(0o444)
            references[tid] = {'source': str(reference_path), 'origin': expected_origin,
                'candidate_id': item['candidate_id'], 'source_ref': item['source_ref'],
                'adapter': item, 'source_hash': fingerprint(reference),
                'original_source': str(reference_path), 'original_source_hash': fingerprint(reference)}
            continue
        if item['mode'] == 'function':
            tree = ast.parse((submitted / 'policy.py').read_text())
            wrapper = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == entry['name']), None)
            if wrapper is None or wrapper.args.vararg is None or wrapper.args.kwarg is None:
                raise ValueError('function extraction must retain a transparent *args/**kwargs dispatcher wrapper')
            sites = registry['tools'][tid]['call_sites']
            if len(sites) != 1:
                raise ValueError('function extraction wrapper requires one registered call site')
            expected = ast.parse(f'def {entry["name"]}(*{wrapper.args.vararg.arg}, **{wrapper.args.kwarg.arg}):\n'
                f'    from runtime import call_tool\n'
                f'    return call_tool({tid!r}, {{"args": {wrapper.args.vararg.arg}, "kwargs": {wrapper.args.kwarg.arg}}}, call_site_id={sites[0]!r})\n').body[0]
            if ast.dump(wrapper, include_attributes=False) != ast.dump(expected, include_attributes=False):
                raise ValueError('function wrapper changed original argument/return semantics')
        else:
            result_name = item.get('result_name')
            sites = registry['tools'][tid]['call_sites']
            if (not isinstance(result_name, str) or not result_name.isidentifier() or len(sites) != 1
                    or result_name in item['input_names'] + item['output_names']):
                raise ValueError('region extraction requires a distinct result_name and one call site')
            adapter_source = region_adapter_source(source, item, tid, sites[0])
            expected = ast.parse(adapter_source).body
            tree = ast.parse((submitted / 'policy.py').read_text())
            scope = tree
            if entry.get('kind') != 'module':
                for name in entry['name'].split('.'):
                    scope = _lexical_function(scope, name)
                    if scope is None:
                        raise ValueError('region extraction lost its original caller scope')
            matched = False
            # Returning through fresh local names is equivalent when those
            # names have no other use in this function. Otherwise assigning a
            # local can shadow an earlier global read or change a closure.
            named_expected = None
            if isinstance(scope, ast.FunctionDef) and isinstance(expected[-1], ast.Return):
                assignments = ''.join(f'{n} = {result_name}[{n!r}]\n' for n in item['output_names'])
                values = ', '.join(item['output_names'])
                tail = f'return ({values},)\n' if region_return_kind(source, item) == 'tuple' else f'return {values}\n'
                named_expected = ast.parse(ast.unparse(expected[0]) + '\n' + assignments + tail).body
            for node in ast.walk(scope):
                for field in ('body', 'orelse', 'finalbody'):
                    body = getattr(node, field, [])
                    if not isinstance(body, list):
                        continue
                    matched |= any(_same_region_adapter(body[i:i+len(expected)], expected)
                                   for i in range(len(body) - len(expected) + 1))
                    if named_expected and not _reads_metadata(scope):
                        for i in range(len(body) - len(named_expected) + 1):
                            if not _same_region_adapter(body[i:i+len(named_expected)], named_expected):
                                continue
                            adapter_nodes = {id(n) for statement in body[i:i+len(named_expected)]
                                             for n in ast.walk(statement)}
                            outputs = set(item['output_names'])
                            outside = [n for n in ast.walk(scope) if id(n) not in adapter_nodes]
                            shadows = any((isinstance(n, ast.Name) and n.id in outputs)
                                          or (isinstance(n, ast.arg) and n.arg in outputs)
                                          or (isinstance(n, (ast.Global, ast.Nonlocal))
                                              and outputs.intersection(n.names)) for n in outside)
                            matched |= not shadows
            if not matched:
                raise ValueError('region caller must preserve original input and output bindings: '
                                 f'{tid} in {entry["name"]}. Preserve this controller-generated '
                                 'consecutive adapter; bind missing public inputs before it:\n'
                                 + adapter_source)
        reference_path.chmod(0o444)
        references[tid] = {'source': str(reference_path), 'origin': expected_origin,
                           'candidate_id': item['candidate_id'], 'source_ref': item['source_ref'],
                           'adapter': item, 'source_hash': fingerprint(reference)}
    if set(references) != new_ids or set(candidates) != {r['candidate_id'] for r in references.values()}:
        implemented = {r['candidate_id'] for r in references.values()}
        raise ValueError('every selected extraction needs exactly one preserved implementation; '
                         f'missing candidates={sorted(set(candidates) - implemented)}, '
                         f'unmapped tools={sorted(new_ids - set(references))}')
    return references


def reconcile_targets(discovery, prepared, registry, references, *, refine_goal=False, allow_interface_changes=False):
    targets = {t['tool_id']: t for t in prepared['tool_targets']}
    required = []
    for candidate in discovery.get('tool_candidates', []):
        mapped = []
        if candidate['disposition'] == 'select':
            mapped = [candidate['source_ref'].removeprefix('tool:')]
        elif candidate['disposition'] == 'extract':
            mapped = [t for t, r in references.items() if r['candidate_id'] == candidate['candidate_id']]
        required.extend(mapped)
        for tid in mapped:
            if tid in targets and candidate.get('optimization'):
                prepared_brief = targets[tid].get('optimization', candidate['optimization'])
                if not refine_goal and prepared_brief != candidate['optimization']:
                    raise ValueError('preparation changed selected tool decision ownership')
                if not allow_interface_changes and any(prepared_brief.get(k) != candidate['optimization'].get(k)
                       for k in ('input_names', 'output_names')):
                    raise ValueError('preparation changed selected tool interface')
                # The agent may refine its explanation and optimization goal.
                # Interface wiring, rather than identical prose, is invariant.
                targets[tid]['optimization'] = prepared_brief
    check_target_coverage(required, prepared, registry)
    return required

"""Start tool evolution from a frozen Fix function without regenerating Fix.

Extraction is syntax-only: generated source is never executed in the controller.
Only self-contained numerical functions are supported by this diagnostic adapter.
Actual replay, rather than extraction alone, establishes reproducibility.
"""
import ast
import hashlib
import json
from pathlib import Path
import symtable

NUMERICAL_IMPORTS = {'numpy', 'math', 'scipy', 'statistics', 'collections', 'functools', 'open3d', 'pose_api'}
PURE_BUILTINS = set('abs all any bool dict enumerate filter float getattr hasattr int isinstance iter len list map max min next print range reversed round set sorted str sum tuple type zip Exception ArithmeticError AttributeError IndexError KeyError ValueError TypeError RuntimeError ZeroDivisionError'.split())


def literal_initializer(value, numpy_aliases):
    """Recognize only literal data and NumPy's literal-data constructors, without eval."""
    try:
        ast.literal_eval(value)
        return True
    except (ValueError, TypeError): pass
    if not (isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute)
            and isinstance(value.func.value, ast.Name) and value.func.value.id in numpy_aliases
            and value.func.attr in {'array','asarray','zeros','ones','eye','full'}): return False
    for argument in [*value.args, *(k.value for k in value.keywords)]:
        if isinstance(argument, ast.Name) and argument.id in {'float','int','bool'}: continue
        if (isinstance(argument, ast.Attribute) and isinstance(argument.value, ast.Name)
                and argument.value.id in numpy_aliases
                and argument.attr in {'float32','float64','int32','int64','uint8','bool_'}): continue
        try: ast.literal_eval(argument)
        except (ValueError, TypeError): return False
    return not any(k.arg is None for k in value.keywords)


def extract(source, function, *, require_output=True):
    tree = ast.parse(source)
    functions = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    if function not in functions or function == 'run':
        raise ValueError('bootstrap requires a named top-level function other than run')
    root = functions[function]
    class ReturnedValue(ast.NodeVisitor):
        found = False
        def visit_Return(self, node):
            value = node.value
            if value is not None and not (isinstance(value, ast.Constant) and value.value is None):
                if not (isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id == 'print'):
                    self.found = True
        def visit_FunctionDef(self, node):
            if node is root: self.generic_visit(node)
        def visit_ClassDef(self, node): pass
    returns = ReturnedValue(); returns.visit(root)
    if require_output and not returns.found:
        raise ValueError('no returned numerical computation; print/orchestration-only helpers need a useful explicit output region')
    imports = {}
    constants = {}
    numpy_aliases = {a.asname or a.name for n in tree.body if isinstance(n, ast.Import)
                     for a in n.names if a.name == 'numpy'}
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            module = node.module if isinstance(node, ast.ImportFrom) else None
            for alias in node.names:
                base = (module or alias.name).split('.')[0]
                if base in NUMERICAL_IMPORTS:
                    imports[alias.asname or (alias.name if module else alias.name.split('.')[0])] = node
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            # Literal constants only; mutable state and executable initializers
            # require an explicit input adapter instead of guessed dependencies.
            if literal_initializer(node.value, numpy_aliases): constants[node.targets[0].id] = node
    needed = set()
    def include(name):
        if name in needed or name in PURE_BUILTINS:
            return
        if name in imports:
            needed.add(name)
            return
        if name in constants:
            needed.add(name)
            for dependency in ast.walk(constants[name].value):
                if isinstance(dependency, ast.Name): include(dependency.id)
            return
        node = functions.get(name)
        if node is None:
            raise ValueError(f'bootstrap dependency {name!r} is not a captured numerical dependency')
        if node.decorator_list or any(isinstance(n, (ast.Global, ast.Nonlocal)) for n in ast.walk(node)):
            raise ValueError('bootstrap does not support decorators or mutable global bindings')
        needed.add(name)
        table = symtable.symtable(ast.get_source_segment(source, node), '<fix-function>', 'exec')
        def inspect(scope):
            for symbol in scope.get_symbols():
                if symbol.is_referenced() and symbol.is_global():
                    include(symbol.get_name())
            for child in scope.get_children():
                inspect(child)
        inspect(table)
    include(function)
    nodes = {id(n): n for name in needed for n in [functions.get(name) or imports.get(name) or constants.get(name)]}
    tool = '\n\n'.join(ast.get_source_segment(source, n) for n in sorted(nodes.values(), key=lambda n: n.lineno))
    tool += f'\n\ndef run(inputs):\n    return {function}(*inputs["args"], **inputs["kwargs"])\n'
    node = functions[function]
    lines = source.splitlines(keepends=True)
    wrapper = (f'def {function}(*args, **kwargs):\n'
               '    from runtime import call_tool\n'
               '    return call_tool("t001", {"args": args, "kwargs": kwargs}, call_site_id="fix_helper")\n')
    policy = ''.join(lines[:node.lineno-1]) + wrapper + ''.join(lines[node.end_lineno:])
    return policy, tool, sorted(needed)


def prepare(workspace, task_root, binding, settings):
    from .artifacts import seal_bundle
    source = Path(binding['code']).read_text()
    if hashlib.sha256(source.encode()).hexdigest() != binding['sha256']:
        raise ValueError('frozen ASPIRE Fix source changed after configuration resolution')
    extraction_error = None
    try:
        policy, tool, dependencies = extract(source, binding['function'])
    except ValueError as exc:
        policy, tool, dependencies = source, None, []
        extraction_error = str(exc)
    package = Path(workspace) / 'outputs/fix_baseline'
    package.mkdir(parents=True, exist_ok=True)
    (package/'policy.py').write_text(policy)
    (package/'tools').mkdir(exist_ok=True)
    (package/'contracts').mkdir(exist_ok=True)
    if tool is not None:
        (package/'tools/t001.py').write_text(tool)
    spec = {'name': binding['function'], 'purpose': 'Numerical helper from the unchanged ASPIRE Fix continuation.',
            'replayable': True, 'input_notes': 'args and kwargs captured at the original function call, including actual public observation arrays/geometry.',
            'output_notes': 'Original function return value consumed at the same Fix call site.'}
    registry = {'tools': {}}
    if tool is not None:
        (package/'contracts/t001.json').write_text(json.dumps(spec, indent=2))
        registry['tools']['t001'] = {
            'name': binding['function'], 'origin': 'fix:' + binding['sha256'] + ':' + binding['function'],
            'call_sites': ['fix_helper']}
    (package/'registry.json').write_text(json.dumps(registry, indent=2))
    origin = Path(task_root)/'bootstrap'
    origin.mkdir(exist_ok=True)
    (origin/'fix_code.py').write_text(source)
    (origin/'provenance.json').write_text(json.dumps(binding | {
        'dependencies': dependencies, 'extraction_error': extraction_error, 'mode': 'extracted' if tool else 'policy_only', 'modification': ('Only selected function delegates to recorded registry dispatcher; remaining Fix source unchanged.' if tool else 'Unchanged complete Fix; extraction deferred to bounded policy preparation.'),
        'scope': 'Initial reference from ASPIRE Fix; subsequent outer proposals may repair or refactor policy and tool.'}, indent=2))
    return seal_bundle(package, Path(task_root)/'bundles/fix_baseline', settings)

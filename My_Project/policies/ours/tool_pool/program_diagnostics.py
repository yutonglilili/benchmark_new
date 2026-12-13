"""Bounded public diagnostics; never rewrite a program or change its score."""
import ast
import json
from pathlib import Path
import re


def method_call_diagnostics(source):
    """Advisory checks for direct instance calls with too many positional args.

    Dynamic Python can override binding, so these are source diagnostics, not
    a new acceptance gate. Inherited/custom-decorated methods are not inferred.
    """
    tree = ast.parse(source)
    findings = []
    for cls in tree.body:
        if not isinstance(cls, ast.ClassDef) or cls.decorator_list:
            continue
        if any(not isinstance(b, ast.Name) or b.id != 'object' for b in cls.bases):
            continue
        methods = {n.name: n for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        for caller in methods.values():
            args = [*caller.args.posonlyargs, *caller.args.args]
            if not args or caller.decorator_list:
                continue
            receiver = args[0].arg
            nodes = list(caller.body)
            while nodes:
                node = nodes.pop()
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                    continue
                nodes.extend(ast.iter_child_nodes(node))
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and isinstance(node.func.value, ast.Name) and node.func.value.id == receiver):
                    continue
                method = methods.get(node.func.attr)
                if method is None or method.decorator_list or method.args.vararg:
                    continue
                if any(isinstance(a, ast.Starred) for a in node.args):
                    continue
                maximum = len(method.args.posonlyargs) + len(method.args.args)
                if len(node.args) + 1 <= maximum:
                    continue
                findings.append(dict(kind='bound_method_positional_arity', class_name=cls.name,
                    method=method.name, definition_line=method.lineno, call_line=node.lineno,
                    supplied_positional=len(node.args) + 1, declared_positional=maximum,
                    message='Direct instance call adds a receiver argument. Check the missing receiver parameter or @staticmethod. Dynamic rebinding is not analyzed.'))
    return sorted(findings, key=lambda row: row['call_line'])


def policy_exception(text):
    """Extract only a bounded final Python exception, never stdout or model text."""
    marker = 'Traceback (most recent call last):'
    if marker not in text:
        return None
    tail = text.rsplit(marker, 1)[1]
    for line in tail.splitlines():
        match = re.fullmatch(r'([A-Za-z_][\w.]*(?:Error|Exception)):\s*(.*)', line.strip())
        if match:
            return dict(exception_type=match[1], message=match[2][:512])
    return None


def sampled_policy_failures(waves, allowed_execution_ids):
    """Read only trace-bound receipts for executions authorized by this packet."""
    from .execution import load_trace
    allowed = set(allowed_execution_ids)
    seen, result = set(), []
    for wave in waves[-3:]:
        for row in wave['rows']:
            eid = row['execution_id']
            if eid not in allowed or eid in seen:
                continue
            seen.add(eid)
            trace = load_trace(row, verify_files=False)
            terminal_ref = trace.get('policy_terminal_ref')
            if terminal_ref:
                terminal = json.loads(trace.read(terminal_ref))
            else:
                refs = [name for name in trace['files'] if Path(name).name == 'native-response.json']
                if len(refs) != 1:
                    continue
                trial = json.loads(trace.read(refs[0])).get('trial', {})
                terminal = {key: trial.get(key) for key in ('execution_success', 'sandbox_rc')}
                terminal['exception'] = None
            if terminal.get('execution_success') is not False and terminal.get('sandbox_rc') in (None, 0):
                continue
            result.append(dict(execution_id=eid, program_id=row['program_id'], seed=row['seed'],
                **terminal, evidence='trace-bound policy terminal; distinct from task success',
                exception_detail='recorded' if terminal.get('exception') else 'not_recorded_in_legacy_trace'))
    return result

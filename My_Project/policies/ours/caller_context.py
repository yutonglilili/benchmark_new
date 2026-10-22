"""Bounded source-grounded call/consumer context, without executing policy code."""
import ast
import json


def caller_context(source, tool_id, *, max_lines=96, max_sites=16):
    tree = ast.parse(source)
    lines = source.splitlines()
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    dispatch_names = {'call_tool'}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == 'runtime':
            dispatch_names.update(a.asname or a.name for a in node.names if a.name == 'call_tool')

    def ancestors(node):
        while node in parents:
            node = parents[node]
            yield node

    def name(node):
        return node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else None

    direct = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
              and name(n.func) in dispatch_names and n.args
              and isinstance(n.args[0], ast.Constant) and n.args[0].value == tool_id]
    wrappers = {fn.name for call in direct for fn in [next(
        (p for p in ancestors(call) if isinstance(p, (ast.FunctionDef, ast.AsyncFunctionDef))), None)] if fn}
    consumers = sorted([n for n in ast.walk(tree) if isinstance(n, ast.Call)
                        and name(n.func) in wrappers], key=lambda n: n.lineno)
    # Preserve early and late consumers when many sites exist, including loops.
    chosen = consumers if len(consumers) <= max_sites else consumers[:max_sites // 2] + consumers[-(max_sites - max_sites // 2):]
    sites = []
    for call in chosen:
        loops = sorted([p for p in ancestors(call) if isinstance(p, (ast.For, ast.AsyncFor, ast.While))], key=lambda p: p.lineno)
        sites.append({'line': call.lineno, 'callee': name(call.func),
                      'enclosing_loops': [{'line': p.lineno, 'header': lines[p.lineno - 1][:240]} for p in loops]})
    centers = sorted({n.lineno for n in direct + chosen})
    selected = set(centers[:max_lines])
    for site in sites:
        for loop in site['enclosing_loops']:
            if len(selected) < max_lines:
                selected.add(loop['line'])
    for radius in range(1, 8):
        for center in centers:
            for line in (center - radius, center + radius):
                if 1 <= line <= len(lines) and len(selected) < max_lines:
                    selected.add(line)
    referenced = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)
                  and isinstance(n.ctx, ast.Load) and n.lineno in selected}
    literals = {}
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        relevant = [t.id for t in targets if isinstance(t, ast.Name) and t.id in referenced]
        if not relevant:
            continue
        try:
            value = ast.literal_eval(node.value)
            if len(json.dumps(value, allow_nan=False)) > 512:
                continue
        except (ValueError, TypeError, SyntaxError):
            continue
        for key in relevant:
            literals[key] = {'value': value, 'line': node.lineno}
    return {'tool_id': tool_id, 'direct_dispatch_lines': sorted(n.lineno for n in direct),
            'consumer_sites': sites, 'consumer_site_count': len(consumers),
            'consumer_sites_truncated': len(chosen) != len(consumers),
            'caller_literals': literals, 'source_lines': len(selected),
            'source_excerpt': '\n'.join(f'{i}: {lines[i - 1]}' for i in sorted(selected)),
            'scope': 'Syntactic target dispatcher and consumers in the current frozen scaffold; no policy execution or task-truth inference'}

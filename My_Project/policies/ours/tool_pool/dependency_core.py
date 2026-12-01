"""Dependency discovery and recorded-read binding shared by formal and self-test calls."""
import ast
import io
import tokenize

def tool_dependencies(code, available, aliases):
    """Resolve ordinary tool imports and public API uses without a second declaration."""
    tree = ast.parse(code)
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    names.update(n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute))
    names.update(n.args[1].value for n in ast.walk(tree)
                 if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "getattr"
                 and len(n.args) >= 2 and isinstance(n.args[1], ast.Constant)
                 and isinstance(n.args[1].value, str))
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    mapping = {"tool_" + name: "tool_" + version for name, version in aliases.items()}
    deps = {aliases[m[5:]] for m in modules if m.startswith("tool_") and m[5:] in aliases}
    deps.update(v for v, entry in available.items() if entry.get("locked") and entry["name"] in names)
    deps.update(v for v in available if "tool_" + v in modules)
    tokens = tokenize.generate_tokens(io.StringIO(code).readline)
    code = tokenize.untokenize(t._replace(string=mapping.get(t.string, t.string)) if t.type == tokenize.NAME else t
                               for t in tokens)
    return code, sorted(deps)


def offline_bindings(dependencies, context, api, get_dependencies, frozen_reads):
    bindings = {}
    def visit(module, deps):
        if module in bindings:
            return
        bindings[module] = [api[v] for v in deps if v in api]
        for v in deps:
            if v not in api:
                visit("tool_" + v, get_dependencies(v))
    visit("submitted", dependencies)
    names = {name for group in bindings.values() for name in group}
    if not names:
        return {}
    packet = {"native_bindings": {key:group for key,group in bindings.items() if group}}
    if context.get("operation") in frozen_reads and context["operation"] in names:
        packet["recorded_read"] = {key:context[key] for key in ("operation","args","kwargs","observation")}
    return packet

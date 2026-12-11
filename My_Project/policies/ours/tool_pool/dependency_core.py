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
    unknown = {m for m in modules if m.startswith("tool_") and m[5:] not in aliases and m[5:] not in available}
    if unknown:
        raise ValueError("unauthorized/unknown tool import: " + ", ".join(sorted(unknown)))
    mapping = {"tool_" + name: "tool_" + version for name, version in aliases.items()}
    deps = {aliases[m[5:]] for m in modules if m.startswith("tool_") and m[5:] in aliases}
    deps.update(v for v, entry in available.items() if entry.get("locked") and entry["name"] in names)
    deps.update(v for v in available if "tool_" + v in modules)
    tokens = tokenize.generate_tokens(io.StringIO(code).readline)
    code = tokenize.untokenize(t._replace(string=mapping.get(t.string, t.string)) if t.type == tokenize.NAME else t
                               for t in tokens)
    return code, sorted(deps)


class DependencyError(RuntimeError):
    """A frozen dependency graph is missing, conflicting or cyclic."""


def dependency_closure(roots, public, get_node):
    graph, visiting = {}, set()
    def visit(version):
        if version in public or version in graph:
            return
        if version in visiting:
            raise DependencyError("cyclic frozen dependency: " + version)
        visiting.add(version)
        try:
            node = get_node(version)
        except (KeyError,FileNotFoundError) as exc:
            raise DependencyError("missing frozen dependency: " + version) from exc
        if not isinstance(node,dict):
            raise DependencyError("invalid frozen dependency node: " + version)
        deps = node.get("public_dependencies")
        if not isinstance(deps,list) or any(not isinstance(v,str) for v in deps):
            raise DependencyError("invalid dependencies for " + version)
        for dependency in deps:
            visit(dependency)
        visiting.remove(version)
        graph[version] = node
    for version in sorted(set(roots)):
        visit(version)
    return graph


def offline_bindings(dependencies, context, api, get_dependencies, frozen_reads):
    graph = dependency_closure(dependencies,api,lambda v:dict(public_dependencies=get_dependencies(v)))
    bindings = {"submitted":[api[v] for v in dependencies if v in api]}
    for version,node in graph.items():
        bindings["tool_"+version] = [api[v] for v in node["public_dependencies"] if v in api]
    names = {name for group in bindings.values() for name in group}
    if not names:
        return {}
    packet = {"native_bindings": {key:group for key,group in bindings.items() if group}}
    if context.get("operation") in frozen_reads and context["operation"] in names:
        packet["recorded_read"] = {key:context[key] for key in ("operation","args","kwargs","observation")}
    return packet


def offline_capability(entry):
    """Describe the executor's existing code/replay boundary, without new grants."""
    if __package__:
        from .ours_public_api import FROZEN_READS
    else:
        from ours_public_api import FROZEN_READS
    if not entry.get('locked'):
        return dict(mode='local_code', description='Sealed code executes locally; its transitive public dependencies retain their own offline restrictions.')
    if entry.get('name') in FROZEN_READS:
        return dict(mode='matching_capture_replay', description='Only the saved capture with the same operation and exact args/kwargs can replay; no arbitrary new query.')
    return dict(mode='online_only', description='No offline execution; declare only when the actual online consumer supplies it.')

"""Freeze program code and the complete catalog available to its tool calls."""
import ast
import hashlib
import json
import stat
from pathlib import Path

from .agent import DeliveryError, regular_file
from .storage import encode, identity, locked, publish
from .views import link_object


def digest(data):
    return hashlib.sha256(data).hexdigest()


from .dependency_core import tool_dependencies, dependency_closure


def runtime_registry(registry):
    return {key: registry[key] for key in ("tools", "aliases", "api")}


def required_tool_sites(sources, aliases):
    """Resolve declared Scope.call names from frozen source, never execute code.

    Unresolved names fail delivery; the full registry still grants exactly the
    same permissions. This set only controls preflight resource preparation.
    """
    required = set()
    def statements(nodes):
        for node in nodes:
            yield node
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                yield from statements(ast.iter_child_nodes(node))
    def analyze(nodes, outer, filename, function_outer=None):
        bindings = dict(outer)
        assigned = set()
        direct_calls = {id(n.func) for n in statements(nodes) if isinstance(n,ast.Call)}
        plain_targets = {id(t) for n in statements(nodes) if isinstance(n,(ast.Assign,ast.AnnAssign))
                         for t in (n.targets if isinstance(n,ast.Assign) else [n.target]) if isinstance(t,ast.Name)}
        unsafe = set()
        for node in statements(nodes):
            if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
                bindings[node.id] = [None]
                if id(node) not in plain_targets:
                    unsafe.add(node.id)
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                for item in node.names:
                    name = item.asname or item.name.split('.')[0]
                    bindings[name] = [None]
                    unsafe.add(name)
        for node in statements(nodes):
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    if isinstance(target, ast.Name) and target.id not in unsafe:
                        if target.id not in assigned:
                            bindings[target.id] = []; assigned.add(target.id)
                        bindings[target.id].append(node.value)
            elif isinstance(node,(ast.AugAssign,ast.NamedExpr,ast.For,ast.AsyncFor)) and isinstance(node.target,ast.Name):
                bindings[node.target.id] = [None]
                assigned.add(node.target.id)
            elif isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
                bindings[node.name] = [None]
        def constant(node, seen=()):
            if isinstance(node, ast.Constant) and type(node.value) in (str, int):
                return node.value
            if isinstance(node, ast.Name) and node.id not in seen:
                values = [constant(v, (*seen, node.id)) for v in bindings.get(node.id, [])]
                if values and all(v == values[0] for v in values):
                    return values[0]
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
                a,b = constant(node.left,seen),constant(node.right,seen)
                if type(a) is type(b) and type(a) in (str,int):
                    return a+b
            if isinstance(node, ast.JoinedStr):
                parts = [constant(v.value,seen) if isinstance(v,ast.FormattedValue) else constant(v,seen) for v in node.values]
                if all(type(v) in (str,int) for v in parts) and all(not isinstance(v,ast.FormattedValue) or (v.format_spec is None and v.conversion in (-1,115)) for v in node.values):
                    return ''.join(map(str,parts))
            if isinstance(node, ast.Call) and not node.keywords and len(node.args)==1:
                value=constant(node.args[0],seen)
                if isinstance(node.func,ast.Name) and node.func.id=='str' and 'str' not in bindings and type(value) in (str,int):
                    return str(value)
                if isinstance(node.func,ast.Attribute) and node.func.attr=='zfill':
                    base=constant(node.func.value,seen)
                    if isinstance(base,str) and type(value) is int and 0<=value<=128:
                        return base.zfill(value)
            raise ValueError('use a literal or statically resolvable tool alias')
        for node in statements(nodes):
            if isinstance(node,ast.Attribute) and node.attr=='call' and id(node) not in direct_calls:
                raise DeliveryError(f'{filename}:{node.lineno}: use an explicit Scope.call(alias) declaration')
            if isinstance(node,ast.ClassDef):
                analyze([*node.decorator_list,*node.bases,*[k.value for k in node.keywords]],bindings,filename)
                # Methods and nested class bodies do not close over a class's
                # namespace. Preserve the actual enclosing lexical scope.
                lexical = bindings if function_outer is None else function_outer
                analyze(node.body,lexical,filename,function_outer=lexical)
            elif isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.Lambda)):
                expressions = [*node.args.defaults,*[v for v in node.args.kw_defaults if v is not None]]
                if not isinstance(node,ast.Lambda):
                    expressions += node.decorator_list
                    if node.returns is not None:expressions.append(node.returns)
                for arg in (*node.args.posonlyargs,*node.args.args,*node.args.kwonlyargs):
                    if arg.annotation is not None:expressions.append(arg.annotation)
                analyze(expressions,bindings,filename)
                local = dict(bindings if function_outer is None else function_outer)
                for arg in (*node.args.posonlyargs,*node.args.args,*node.args.kwonlyargs,
                            *([node.args.vararg] if node.args.vararg else []),
                            *([node.args.kwarg] if node.args.kwarg else [])):
                    local[arg.arg] = []
                analyze([node.body] if isinstance(node,ast.Lambda) else node.body,local,filename)
            elif isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and node.func.attr=='call':
                try:
                    expr=node.args[0] if node.args else next(k.value for k in node.keywords if k.arg=='name')
                    name=constant(expr)
                    version=aliases.get(name,name)
                    if not isinstance(name,str) or version not in aliases.values():
                        raise ValueError('unknown frozen tool alias: '+str(name))
                    required.add(version)
                except (ValueError,StopIteration,TypeError) as exc:
                    raise DeliveryError(f'{filename}:{node.lineno}: Scope.call: {exc}') from exc
    for filename,source in sources.items():
        analyze(ast.parse(source).body,{},filename)
    return sorted(required)


class Builder:
    def __init__(self, root, pool, manifest):
        self.root, self.pool, self.manifest = root, pool, manifest

    @staticmethod
    def verify(bundle, *, contents=False):
        hashes, files = bundle["hashes"], bundle["files"]
        if not isinstance(hashes,dict) or not isinstance(files,dict) or set(files) != set(hashes):
            raise RuntimeError("program files/hashes differ")
        if bundle.get("program_id") != bundle["program_hash"] or identity(hashes) != bundle["program_hash"]:
            raise RuntimeError("program identity mismatch")
        required = {"code.py","runtime.py","registry.json"}
        if not required <= files.keys():
            raise RuntimeError("incomplete frozen program")
        entry = Path(bundle["code"])
        base = entry.parent
        if not entry.is_absolute() or entry.name != "code.py":
            raise RuntimeError("invalid declared program entry")
        data = {}
        def read(path):
            if path.is_symlink() or path.resolve() != path or not stat.S_ISREG(path.stat().st_mode):
                raise RuntimeError("indirect or nonregular frozen program file: " + str(path))
            return path.read_bytes()
        for name, path in files.items():
            relative = Path(name)
            if relative.is_absolute() or str(relative)!=name or not relative.parts or any(p in ("..", ".") for p in relative.parts):
                raise RuntimeError("invalid frozen program filename: " + name)
            expected = base / name if name == "registry.json" else base / "workspace/outputs/package" / name
            if Path(path) != expected:
                raise RuntimeError("frozen program file outside sealed layout: " + name)
            data[name] = read(expected)
            if digest(data[name]) != hashes[name]:
                raise RuntimeError("frozen program changed: " + name)
        entry_bytes = read(entry)
        if digest(entry_bytes) != hashes["code.py"]:
            raise RuntimeError("declared program entry changed")
        registry = json.loads(data["registry.json"])
        if registry != bundle["registry"] or not isinstance(registry,dict):
            raise RuntimeError("program registry differs from sealed bytes")
        if not all(isinstance(registry.get(k),dict) for k in ("tools","aliases","api")) or not isinstance(registry.get("sites"),list):
            raise RuntimeError("invalid sealed registry")
        for version,tool in registry["tools"].items():
            if tool.get("module") != "tool_"+version:
                raise RuntimeError("invalid sealed tool module")
            required.update(("tool_"+version+".py","prepare_"+version+".py"))
        dependency_closure(registry["tools"],registry["api"],
                           lambda v:dict(public_dependencies=registry["tools"][v].get("dependencies")))
        if not required <= files.keys():
            raise RuntimeError("missing sealed tool/preparer files")
        if any(v not in registry["tools"] for v in registry["aliases"].values()) or any(s["version"] not in registry["tools"] for s in registry["sites"]):
            raise RuntimeError("registry references missing tool")
        sources = {name:content.decode() for name,content in data.items()
                   if name == 'policy.py' or name.startswith('helpers/') and name.endswith('.py')}
        if registry.get('required_tool_sites') != required_tool_sites(sources,registry['aliases']):
            raise RuntimeError('required tool sites differ from frozen source')
        verified = dict(bundle,registry=registry)
        return (verified,entry_bytes) if contents else verified

    def seal(self, files, registry):
        sources = {name:(data.decode() if isinstance(data,bytes) else data) for name,data in files.items()
                   if name == 'policy.py' or name.startswith('helpers/') and name.endswith('.py')}
        registry = dict(registry, required_tool_sites=required_tool_sites(sources,registry['aliases']))
        files = {**files, "registry.json": encode(registry),
                 "runtime.py": Path(__file__).with_name("runtime_public.py").read_bytes()}
        files = {k: v.encode() if isinstance(v, str) else v for k, v in files.items()}
        hashes = {name: digest(data) for name, data in files.items()}
        pid = identity(hashes)
        base = self.root / "programs" / pid
        pkg = base / "workspace/outputs/package"
        store = self.pool.root / "objects" if self.pool else self.root / "objects"
        with locked(base / "build.lock"):
            paths = {name: str(link_object(store, (base if name == "registry.json" else pkg) / name, data))
                     for name, data in files.items()}
            code = link_object(store, base / "code.py", store / hashes["code.py"])
            for folder in ("inputs", "evidence"):
                (base / "workspace" / folder).mkdir(parents=True, exist_ok=True)
            return publish(base / "bundle.json", dict(code=str(code), program_id=pid, program_hash=pid,
                registry=registry, files=paths, hashes=hashes, dependency_lock=self.manifest["dependency_lock_hash"]))

    def initial(self):
        source = self.manifest["initial"]
        files = {name: Path(spec["path"]).read_bytes() for name, spec in source.get("public_files", {}).items()}
        files["code.py"] = Path(source["path"]).read_bytes()
        return self.seal(files, dict(tools={}, sites=[], aliases={},
            api={a["tool_id"]: a["name"] for a in self.manifest["public_api"]}))

    def build(self, directory, offered, aliases, *, inherited=None):
        if inherited is not None:
            previous = self.verify(inherited)["registry"]["aliases"]
            if any(a in aliases and aliases[a] != v for a,v in previous.items()):
                raise DeliveryError("cannot rebind an inherited frozen alias")
            aliases = dict(previous) | aliases
        policy = regular_file(directory, "policy.py").read_text()
        files = {"policy.py": policy}
        helpers = directory / "helpers"
        if helpers.is_dir():
            files["helpers/__init__.py"] = ""
            for file in sorted(helpers.glob("*.py")):
                files["helpers/" + file.name] = file.read_text()
        for source in files.values():
            ast.parse(source)
        registry = dict(tools={}, sites=[], aliases=dict(aliases),
                        api={a["tool_id"]: a["name"] for a in self.manifest["public_api"]})

        graph = dependency_closure(aliases.values(),registry["api"],lambda v:self.pool.artifact(v)["implementation"])
        for version,impl in graph.items():
            registry["tools"][version] = dict(module="tool_"+version,dependencies=impl["public_dependencies"])
            files["tool_"+version+".py"] = impl["code"]
            files["prepare_"+version+".py"] = impl["prepare"]
        for version in sorted(set(aliases.values())):
            registry["sites"].append(dict(call_site=version, version=version,
                evaluation=offered[version]["evaluation"], epoch_id=offered[version]["epoch_id"],
                capture_requirements=[dict(checkpoint=t["checkpoint"], reference=r)
                    for t in offered[version]["checkers"] for r in offered[version]["reference_profiles"]
                    if r["id"] in t["reference_ids"]]))
        files["ours_public_api.py"] = Path(__file__).with_name("ours_public_api.py").read_bytes()
        files["public_codec.py"] = Path(__file__).resolve().parent.parent.joinpath("runtime.py").read_bytes()
        names = sorted(registry["api"].values())
        files["code.py"] = (
            "from types import SimpleNamespace\nimport policy, runtime\n"
            + f"public=SimpleNamespace(**{{k:globals()[k] for k in {names!r}}},obs=obs)\n"
            + "policy.run_task(public,runtime.Runtime(_ours_invoke('registry',None,None,{}),_ours_invoke))\n"
        )
        tree = ast.parse(policy)
        if not any(isinstance(n, ast.FunctionDef) and n.name == "run_task" for n in tree.body):
            raise DeliveryError("policy.py needs run_task(public, tools)")
        return self.seal(files, registry)

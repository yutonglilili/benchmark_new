"""Freeze program code and the complete catalog available to its tool calls."""
import ast
import hashlib
import io
import tokenize
from pathlib import Path

from .agent import DeliveryError, regular_file
from .storage import encode, identity, locked, publish
from .views import link_object


def digest(data):
    return hashlib.sha256(data).hexdigest()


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


def runtime_registry(registry):
    return {key: registry[key] for key in ("tools", "aliases", "api")}


class Builder:
    def __init__(self, root, pool, manifest):
        self.root, self.pool, self.manifest = root, pool, manifest

    @staticmethod
    def verify(bundle):
        if identity(bundle["hashes"]) != bundle["program_hash"]:
            raise RuntimeError("program identity mismatch")
        for name, path in bundle["files"].items():
            if digest(Path(path).read_bytes()) != bundle["hashes"][name]:
                raise RuntimeError("frozen program changed: " + name)
        return bundle

    def seal(self, files, registry):
        files = {"registry.json": encode(registry),
                 "runtime.py": Path(__file__).with_name("runtime_public.py").read_bytes(), **files}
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

    def build(self, directory, offered, aliases):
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

        def bind(version):
            if version in registry["api"] or version in registry["tools"]:
                return
            impl = self.pool.artifact(version)["implementation"]
            registry["tools"][version] = dict(module="tool_" + version, dependencies=impl["public_dependencies"])
            for dep in impl["public_dependencies"]:
                bind(dep)
            files["tool_" + version + ".py"] = impl["code"]
            files["prepare_" + version + ".py"] = impl["prepare"]
        for version in sorted(set(aliases.values())):
            bind(version)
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

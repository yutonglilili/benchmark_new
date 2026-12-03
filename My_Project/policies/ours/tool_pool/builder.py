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
from .delivery import tool_requirements


def runtime_registry(registry):
    return {key: registry[key] for key in ("tools", "aliases", "api", "required_tool_sites")}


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
        required = {"code.py","runtime.py","registry.json","tool_requirements.json"}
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
        if registry.get("required_tool_sites") != tool_requirements(json.loads(data["tool_requirements.json"]),registry["aliases"]):
            raise RuntimeError("required tool sites differ from frozen tool_requirements.json")
        verified = dict(bundle,registry=registry)
        return (verified,entry_bytes) if contents else verified

    def seal(self, files, registry):
        required = tool_requirements(json.loads(files["tool_requirements.json"]),registry["aliases"])
        registry = dict(registry, required_tool_sites=required)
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
        files["tool_requirements.json"] = encode(dict(aliases=[]))
        return self.seal(files, dict(tools={}, sites=[], aliases={},
            api={a["tool_id"]: a["name"] for a in self.manifest["public_api"]}))

    def build(self, directory, offered, aliases, *, inherited=None):
        if inherited is not None:
            previous = self.verify(inherited)["registry"]["aliases"]
            if any(a in aliases and aliases[a] != v for a,v in previous.items()):
                raise DeliveryError("cannot rebind an inherited frozen alias")
            aliases = dict(previous) | aliases
        policy = regular_file(directory, "policy.py").read_text()
        files = {"policy.py": policy,
                 "tool_requirements.json": regular_file(directory,"tool_requirements.json").read_bytes()}
        helpers = directory / "helpers"
        if helpers.is_dir():
            files["helpers/__init__.py"] = ""
            for file in sorted(helpers.glob("*.py")):
                files["helpers/" + file.name] = file.read_text()
        for name, source in files.items():
            if name.endswith(".py"):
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

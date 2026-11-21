"""Build standalone public program bundles directly from A4 submissions."""

import ast
import hashlib
from pathlib import Path
from .agent import DeliveryError, identifier, regular_file, submission_json
from .storage import encode, identity, locked, publish, publish_bytes, read_json


def digest(data):
    return hashlib.sha256(data).hexdigest()


FORBIDDEN_CALLS = {"eval", "exec", "compile", "__import__", "open", "globals", "locals", "breakpoint"}
POLICY_IMPORTS = {"types", "time", "re", "json", "dataclasses", "enum", "traceback", "operator", "bisect", "contextlib", "ours_public_api"}


def source_check(source, imports):
    tree = ast.parse(source)
    for node in ast.walk(tree):
        names = (
            [a.name for a in node.names]
            if isinstance(node, ast.Import)
            else [node.module or ""]
            if isinstance(node, ast.ImportFrom)
            else []
        )
        for name in names:
            if name.split(".")[0] not in imports:
                raise DeliveryError("unpublished import: " + name)
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in FORBIDDEN_CALLS
        ):
            raise DeliveryError("unsupported executable dependency: " + node.func.id)
    return tree


NUMERIC = set(
    "__future__ numpy math scipy statistics collections functools itertools heapq copy typing random open3d PIL cv2 decimal fractions".split()
)


class Builder:
    def __init__(self, root, pool, manifest, calls):
        self.root, self.pool, self.manifest, self.calls = root, pool, manifest, calls

    @staticmethod
    def verify(bundle):
        if identity(bundle["hashes"]) != bundle["program_hash"]:
            raise ValueError("program identity mismatch")
        if (
            set(bundle["files"]) != set(bundle["hashes"])
            or read_json(bundle["files"]["registry.json"]) != bundle["registry"]
        ):
            raise ValueError("unsealed program registry or file set")
        for k, path in bundle["files"].items():
            if Path(path).is_symlink() or digest(Path(path).read_bytes()) != bundle["hashes"][k]:
                raise ValueError("sealed program file changed: " + k)
        if digest(Path(bundle["code"]).read_bytes()) != bundle["hashes"]["code.py"]:
            raise ValueError("sealed entry changed")
        return bundle

    def seal(self, files, registry):
        files = {
            "registry.json": encode(registry),
            "runtime.py": Path(__file__).with_name("runtime_public.py").read_bytes(),
            **files,
        }
        files = {k: v.encode() if isinstance(v, str) else v for k, v in files.items()}
        hashes = {k: digest(v) for k, v in files.items()}
        pid = identity(hashes)
        base = self.root / "programs" / pid
        pkg = base / "workspace/outputs/package"
        with locked(base / "build.lock"):
            paths = {k: str(publish_bytes((base if k == "registry.json" else pkg) / k, v)) for k, v in files.items()}
            code = publish_bytes(base / "code.py", files["code.py"])
            for folder in ("inputs", "evidence"):
                (base / "workspace" / folder).mkdir(parents=True, exist_ok=True)
            return publish(
                base / "bundle.json",
                dict(
                    code=str(code),
                    program_id=pid,
                    program_hash=pid,
                    registry=registry,
                    files=paths,
                    hashes=hashes,
                    dependency_lock=self.manifest["dependency_lock_hash"],
                ),
            )

    def initial(self):
        path = Path(self.manifest["initial"]["path"])
        code = path.read_bytes()
        if digest(code) != self.manifest["initial"]["sha256"]:
            raise ValueError("Fix bytes changed")
        files = {}
        for key, info in self.manifest["initial"].get("public_files", {}).items():
            name = Path(key)
            if (
                name.is_absolute()
                or ".." in name.parts
                or name in map(Path, ("code.py", "runtime.py", "registry.json"))
            ):
                raise ValueError("invalid public Fix dependency: " + key)
            data = Path(info["path"]).read_bytes()
            if digest(data) != info["sha256"]:
                raise ValueError("Fix dependency changed: " + key)
            files[key] = data
        return self.seal(
            {"code.py": code, **files},
            {"tools": {}, "sites": [], "api": {a["tool_id"]: a["name"] for a in self.manifest["public_api"]}},
        )

    def build(self, root, program, bindings, sites, offered):
        name = identifier(program["program_name"])
        files = {}
        local = root / name
        policy = regular_file(root, program["policy_file"])
        if policy.parent != local or policy.name != "policy.py" or program["entry"] != "run_task":
            raise DeliveryError("invalid program entry")
        for path in local.glob("*.py"):
            key = identifier(path.name)
            if key in ("runtime.py", "code.py", "ours_critic_api.py") or key.startswith(("tool_", "prepare_")):
                raise DeliveryError("reserved public module")
            if not path.stem.isidentifier():
                raise DeliveryError("invalid module name")
            files[key] = regular_file(local, key).read_text()
        local_modules = {Path(k).stem for k in files}
        registry = {
            "tools": {},
            "sites": [],
            "api": {a["tool_id"]: a["name"] for a in self.manifest["public_api"]},
        }
        by_binding = {}
        api = {r["tool_id"]: r["name"] for r in self.manifest["public_api"]}

        def bind(v):
            if v in api or v in registry["tools"]:
                return
            a = self.pool.artifact(v)["implementation"]
            for dep in a["public_dependencies"]:
                bind(dep)
            registry["tools"][v] = {"module": "tool_" + v, "dependencies": a["public_dependencies"]}
            files["tool_" + v + ".py"] = a["code"]
            files["prepare_" + v + ".py"] = a["prepare"]
            files["contracts/" + v + ".json"] = encode(a["contract"])

        for b in bindings:
            v = b["tool_version_id"]
            if v not in offered:
                raise DeliveryError("root tool outside current pool/candidate bundle")
            if b["binding_id"] in by_binding:
                raise DeliveryError("duplicate binding")
            by_binding[b["binding_id"]] = v
            bind(v)
        for site in sites:
            v = by_binding[site["binding_id"]]
            if v in api:
                continue
            contract = self.pool.artifact(v)["implementation"]["contract"]
            expected_consumer = contract["consumer_contract"]["consumer_contract_id"]
            site = dict(site)
            site.setdefault("consumer_contract_id", expected_consumer)
            site.setdefault("goal_bindings", [
                {k: checker[k] for k in ("goal_id", "checker_id", "target_binding", "checkpoint")}
                for checker in offered[v]["checkers"]
            ])
            if site["consumer_contract_id"] != expected_consumer:
                raise DeliveryError("consumer contract mismatch")
            if {g["goal_id"] for g in site["goal_bindings"]} != {g["goal_id"] for g in contract["local_goals"]}:
                raise DeliveryError("incomplete goal bindings")
            for g in site["goal_bindings"]:
                template = next(t for t in offered[v]["checkers"] if t["goal_id"] == g["goal_id"])
                if any(g[k] != template[k] for k in ("checker_id", "target_binding", "checkpoint")):
                    raise DeliveryError("modified effect template")
            if not isinstance(site["consumer"], str):
                raise DeliveryError("consumer must name a program function")
            parts = site["consumer"].split(".")
            module = parts[-2] if len(parts) > 1 else "policy"
            fn = parts[-1]
            if (
                module not in local_modules
                or not fn.isidentifier()
                or not any(
                    isinstance(node, ast.FunctionDef) and node.name == fn
                    for node in ast.parse(files[module + ".py"]).body
                )
            ):
                raise DeliveryError("consumer is not a declared program function")
            if not any(
                site["subject_role"] in (t.get("subject_roles") or [t.get("subject_role")])
                for t in offered[v]["checkers"]
            ):
                raise DeliveryError("invalid subject role")
            registry["sites"].append(
                dict(
                    site,
                    version=v,
                    consumer_module=module,
                    consumer_name=fn,
                    evaluation=offered[v]["evaluation"],
                    epoch_id=offered[v]["epoch_id"],
                    capture_requirements=[
                        dict(checkpoint=t["checkpoint"], reference=r)
                        for t in offered[v]["checkers"]
                        if t["availability"] == "available"
                        for r in offered[v].get("reference_profiles", [])
                        if r["id"] in t["reference_ids"]
                    ],
                )
            )
        if len({s["call_site"] for s in sites}) != len(sites):
            raise DeliveryError("duplicate call site")
        if {v for v in by_binding.values() if v not in api} != {s["version"] for s in registry["sites"]}:
            raise DeliveryError("binding without a call site")
        for k in local_modules:
            source_check(
                files[k + ".py"],
                NUMERIC
                | local_modules
                | POLICY_IMPORTS
                | {"prepare_" + v for v in registry["tools"]},
            )
        files["ours_public_api.py"] = Path(__file__).with_name("ours_public_api.py").read_bytes()
        api_names = sorted(api.values())
        public_expr = f"SimpleNamespace(**{{k:globals()[k] for k in {api_names!r}}}, obs=obs)"
        dispatch_registry = {
            "api": registry["api"],
            "tools": registry["tools"],
            "sites": [
                {
                    k: s[k]
                    for k in (
                        "call_site",
                        "scope_key",
                        "version",
                        "consumer",
                        "consumer_module",
                        "consumer_name",
                        "binding_id",
                    )
                }
                for s in registry["sites"]
            ],
        }
        files["code.py"] = (
            "from types import SimpleNamespace\nimport runtime, policy\n"
            + f"public={public_expr}\npolicy.run_task(public,runtime.Runtime({dispatch_registry!r},_ours_invoke))\n"
        )
        reached = set()
        for fixture in program["fixtures"]:
            data = submission_json(root, fixture)
            source = (
                "import runtime\nfrom types import SimpleNamespace\ndef run(inputs):\n"
                + "    def stub(name):\n        def call(*args,**kwargs):\n            return inputs['api_results'][name].pop(0)\n        return call\n"
                + f"    public=SimpleNamespace(**{{k:stub(k) for k in {api_names!r}}},obs=inputs.get('obs'))\n"
                + f"    return runtime.smoke({registry!r},public,inputs)\n"
            )
            helpers = {k: v for k, v in files.items() if k.endswith(".py") and k != "code.py"}
            helpers["runtime.py"] = Path(__file__).with_name("runtime_public.py").read_bytes()
            result = self.calls.execute("smoke", source, {"inputs": data}, helpers=helpers)
            if result["status"] != "ok":
                raise DeliveryError("program smoke: " + result["error"])
            reached.update((fixture, *entry) for entry in result["assessment"])
        if not program["fixtures"] or any(
            not any((call, key) == (s["call_site"], s["consumer"]) for _, call, key in reached)
            for s in registry["sites"]
        ):
            raise DeliveryError("fixture misses selected tool/consumer path")
        for fixture, site in program.get("required_coverage", []):
            if not any((fx, call) == (fixture, site) for fx, call, _ in reached):
                raise DeliveryError("declared coverage fixture does not reach the specified consumer")
        return self.seal(files, registry)

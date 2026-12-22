"""Build a content-bound library. Never import acquired code in the controller."""

from pathlib import Path
import json
import re
import tempfile

from .skill_evidence import files, read, snapshot, sections, key, put
from policies.ours.tool_pool.storage import identity
from policies.ours.tool_pool.config import PROTOCOL
from policies.ours.tool_pool.dependency_core import dependency_closure
from policies.ours.tool_pool.manifest import public_tool_catalog

POOL = Path(__file__).resolve().parents[2] / "policies/ours/tool_pool"


def aspire(source):
    tree = snapshot(source)
    index = sections(source)
    entries = {}
    for name, section in index.items():
        ref = "s" + key(name)[:20]
        body = re.sub(
            r"(?im)^(?:source task|source code path|development seeds|date|validation score|heldout score)\s*:.*$",
            "",
            section["body"],
        )
        body = re.sub(r"/(?:home|data-training|tmp)/\S+", "[private path]", body)
        if body.strip():
            entries[ref] = dict(title=section["title"], purpose=body.strip().splitlines()[0][:160], body=body)
    refs = {"s" + key(name)[:20]: name for name in index}
    return dict(entries=entries), dict(
        tree=tree,
        sections=index,
        references=refs,
        excluded={k: "metadata_only" for k in refs if k not in entries},
    )


def campaign(run, expected):
    cfg = read(run / "resolved.json")
    lib = run / "ours/library"
    campaign = read(lib / "campaign.json")
    ids = campaign["order"]
    state = read(run / "ours/state.json")["tasks"]
    if (
        cfg["architecture"] != "ours"
        or sorted(ids) != sorted(expected)
        or [k for batch in campaign["batches"] for k in batch] != ids
        or any(state[k]["status"] != "complete" for k in ids)
    ):
        raise ValueError("Incomplete Ours source")

    def load(k):
        if not re.fullmatch("[a-f0-9]{64}", k):
            raise ValueError("Invalid snapshot ID")
        obj = read(lib / "snapshots" / (k + ".json"))
        if identity(obj) != k or obj["protocol"] != PROTOCOL:
            raise ValueError("Pool snapshot mismatch")
        return obj

    from policies.ours.tool_pool.batch import merge_snapshots

    prev = campaign["start"]
    load(prev)
    for i, batch in enumerate(campaign["batches"], 1):
        merge = read(lib / "batches" / f"batch_{i:02}" / "merge.json")
        if merge["before"] != prev or sorted(merge["branches"]) != sorted(batch):
            raise ValueError("Invalid Ours batch chain")
        if read(lib / "batches" / f"batch_{i:02}" / "start.json") != dict(tasks=batch, pool=prev):
            raise ValueError("Invalid batch start")
        branches = {}
        for tid, v in merge["branches"].items():
            task = run / "ours/tasks" / tid
            report = read(task / "final/report.json")
            if (
                read(task / "pool_start.json")["pool_ref"] != prev
                or report["status"] != "complete"
                or report["freeze"]["pool"] != v
            ):
                raise ValueError("Branch does not match final program")
            if read(run / "ours/tasks" / tid / "pool_end.json")["pool_ref"] != v:
                raise ValueError("Ours branch changed")
            branches[tid] = load(v)
        after = load(merge["after"])
        if "merge_policy" in campaign:
            merged, _ = merge_snapshots(load(prev), branches)
            merged["execution_stats_ref"] = after["execution_stats_ref"]
            if merged != after:
                raise ValueError("Published snapshot differs from actual merge")
        elif len(branches) != 1 or next(iter(branches.values())) != after:
            raise ValueError("Invalid sequential merge")
        prev = merge["after"]
    return cfg, prev, load(prev)


def export_tools(tools, loader, api):
    from policies.ours.tool_pool.validation import io_contract

    roots = {v: t for v, t in tools.items() if t["locked"] is False}

    def checked(v):
        if not re.fullmatch("[a-f0-9]{64}", v):
            raise ValueError("Unknown public API or invalid version")
        impl = loader(v)
        if identity(impl) != v:
            raise ValueError("Implementation hash mismatch")
        return impl

    graph = dependency_closure(roots, api, checked)
    modules = {
        n: (POOL / (n + ".py")).read_text() for n in ("runtime_public", "validation", "ours_public_api")
    }
    modules["public_codec"] = (POOL.parent / "runtime.py").read_text()
    registry = {}
    for v, x in graph.items():
        registry[v] = dict(
            module="tool_" + v, dependencies=x["public_dependencies"], contract=io_contract(x["contract"])
        )
        for prefix, field in [("tool_", "code"), ("prepare_", "prepare")]:
            name = prefix + v
            modules[name] = x[field]
            compile(modules[name], name, "exec")
    entries = {}
    for v, t in roots.items():
        if t.get("version", v) != v:
            raise ValueError("Root tool version mismatch")
        card = t["card"]
        entries[v] = dict(
            title=str(card.get("name", card.get("title", v))),
            purpose=str(card.get("description", card.get("summary", ""))),
            body=json.dumps(
                dict(card=card, contract=registry[v]["contract"], call=f'call_skill("{v}", inputs=...)'),
                ensure_ascii=False,
            ),
        )
    return dict(entries=entries, registry=registry, modules=modules, api=api)


def ours(run):
    cfg, end, obj = campaign(run, [f"combo_{n}" for n in range(25, 35)])
    inputs = cfg["ours_inputs"]
    upstream = Path(inputs["pool_source"]).resolve().parent
    single, start, _ = campaign(upstream, [f"task_{n:02}" for n in range(1, 25)])
    if inputs["pool_snapshot"] != start or read(run / "ours/library/campaign.json")["start"] != start:
        raise ValueError("Single library provenance mismatch")
    api = {a["tool_id"]: a["name"] for a in public_tool_catalog()}
    if {v: t for v, t in obj["tools"].items() if t["locked"]} != {
        a["tool_id"]: dict(a, locked=True, origin="initial_api") for a in public_tool_catalog()
    }:
        raise ValueError("Public API changed")

    def load(v):
        for r in (run, upstream):
            path = r / "ours/library/artifacts" / (v + ".json")
            if path.exists():
                artifact = read(path)
                if artifact["protocol"] != PROTOCOL or artifact["version"] != v:
                    raise ValueError("Bad Ours artifact")
                return artifact["implementation"]
        raise KeyError(v)

    return export_tools(obj["tools"], load, api), dict(
        snapshot=end,
        upstream=start,
        sources=[
            dict(model=c["model"], assets=c["task_assets"], fix=c["ours_inputs"]["fix_source"])
            for c in (single, cfg)
        ],
    )


def build(path, kind, source, series_id):
    data, private = {"ours": ours, "aspire": aspire}[kind](source)
    if kind == "ours":
        from .skill_evidence import program_id
        from policies.ours.tool_pool.manifest import frozen_fix, _selected_fix_program

        match = True
        for suite, src in zip(("single", "combo"), private["sources"]):
            baseline = path.parents[1] / suite
            if not (baseline / "seal.json").exists():
                match = False
                continue
            cfg = read(baseline / "resolved.json")
            fixes = read(baseline / "private_evidence/fixes.json")
            if cfg["model"] != src["model"] or cfg["task_assets"] != src["assets"]:
                match = False
            for tid, fix in fixes.items():
                if program_id(frozen_fix(_selected_fix_program(Path(src["fix"]), tid))) != fix["program_id"]:
                    match = False
        private["acquisition_mismatch"] = not match
    payload = dict(
        schema_version=1,
        kind=kind,
        series_id=series_id,
        source_sha256=key(private),
        count=len(data["entries"]),
        rule="markdown-sections-and-rows-v1" if kind == "aspire" else "active-unlocked-tools-v1",
        **data,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    put(path.parent / (kind + "-source.json"), dict(path=str(source), private=private), once=True)
    if not path.exists():
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            stage = Path(tmp) / "bundle"
            put(stage / "bundle.json", payload)
            (stage / "bundle.json").chmod(0o444)
            stage.replace(path)
            path.chmod(0o555)
    if read(path / "bundle.json") != payload:
        raise ValueError("Library binding changed")
    return key(payload)


def load_bundle(path, kind, expected):
    if (
        path.is_symlink()
        or set(files(path)) != {"bundle.json"}
        or (path / "bundle.json").stat().st_mode & 0o222
    ):
        raise ValueError("Expected sealed bundle")
    data = read(path / "bundle.json")
    if data["kind"] != kind or data["schema_version"] != 1 or key(data) != expected:
        raise ValueError("Wrong or modified bundle")
    return data


def applicable(bundle, allowed):
    if bundle.get("kind") != "ours":
        return bundle["entries"], None, {}
    api = bundle["api"]
    registry = bundle["registry"]
    entries, excluded, graph = {}, {}, {}
    for v, entry in bundle["entries"].items():
        deps = dependency_closure([v], api, lambda k: dict(public_dependencies=registry[k]["dependencies"]))
        missing = sorted(
            {
                d
                for node in deps.values()
                for d in node["public_dependencies"]
                if d in api and d not in allowed
            }
        )
        if missing:
            excluded[v] = missing
        else:
            entries[v] = entry
            graph.update({k: registry[k] for k in deps})
    modules = {
        k: s
        for k, s in bundle["modules"].items()
        if not k.startswith(("tool_", "prepare_")) or k.split("_", 1)[1] in graph
    }
    return (
        entries,
        dict(
            modules=modules,
            registry=dict(
                aliases={v: v for v in entries},
                required_tool_sites=list(entries),
                tools=graph,
                api={k: v for k, v in api.items() if k in allowed},
            ),
        ),
        excluded,
    )

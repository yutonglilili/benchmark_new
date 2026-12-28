"""Reconcile native outputs by exact identities, never by maximum seed."""

import json
import re
from pathlib import Path
from . import skill_evidence as ev
from .skill_series import Pending, UNITS, output
from .evaluation_selection import select_validation_winner
from .frozen_trials import identity


def check_task(run, cfg, tid):
    task = run / "aspire/tasks" / tid
    validation = ev.read(task / "validation/iter_summary.json")
    winner = select_validation_winner(validation, "fix", "evo", expected_seeds=cfg["seeds"]["validation"])[
        "winner"
    ]
    if len(validation["candidates"]) != 2 or winner != ev.read(task / "selection.json")["winner"]:
        raise ValueError("Wrong validation winner")
    (held,) = ev.read(task / "heldout/iter_summary.json")["candidates"]
    if (
        held["candidate"] != winner
        or sorted(t["instance_id"] for t in held["trials"]) != cfg["seeds"]["evaluation"]
    ):
        raise ValueError("Wrong held-out coverage")
    private = run / "private_evidence"
    selection = ev.read(task / "evo/selection.json")
    for candidate in [*validation["candidates"], held]:
        for t in candidate["trials"]:
            path = private / t["evidence_ref"]
            if t["status"] != "complete" or ev.digest(path) != t["evidence_sha256"]:
                raise ValueError(f"Missing evidence {path}")
            row = ev.read(path)
            if (row["task_id"], row["seed"], row["submission"]) != (
                tid,
                t["instance_id"],
                candidate["candidate"],
            ):
                raise ValueError("Trial key mismatch")
            phase = "aspire_evosearch_heldout" if candidate is held else "aspire_validation"
            expected = selection[
                "fix_program_id" if candidate["candidate"] == "fix" else "selected_program_id"
            ]
            if row["phase"] != phase or not row["selected_attempt"] or row["program_id"] != expected:
                raise ValueError("Validation or held-out program changed")
            ev.verify_trial(private, row)
    for delivery in (task / "evo").glob("iter_*/candidate-delivery.json"):
        actual = ev.read(delivery)["identities"]
        generation = ev.read(delivery.parent / "eval/iter_summary.json")
        for candidate in generation["candidates"]:
            name = candidate["candidate"]
            if sorted(t["instance_id"] for t in candidate["trials"]) != cfg["seeds"]["development"]:
                raise ValueError("Missing development seeds")
            for t in candidate["trials"]:
                path = private / t["evidence_ref"]
                row = ev.read(path)
                if (
                    ev.digest(path) != t["evidence_sha256"]
                    or not row["selected_attempt"]
                    or row["program_id"] != actual[name]["evaluated"]
                    or (row["seed"], row["task_id"], row["submission"]) != (t["instance_id"], tid, name)
                ):
                    raise ValueError("Bad development receipt")
                ev.verify_trial(private, row)
    binding = ev.read(private / "bindings" / tid / "evo.json")
    first = ev.read(task / "actors/evo/turn_001/input-manifest.json")
    if (
        first["skill_version"] != binding["version"]
        or ev.version(first["skill_files_sha256"]) != binding["version"]
    ):
        raise ValueError("First Evo input differs from binding")


def requests(root, cfg):
    if cfg["series"]["condition"]:
        for group in [root, *sorted((root / "history").glob("*"))]:
            for p in sorted(group.glob("capx/*/seed_*/model-requests/*/request.json")):
                yield p.parents[3].name, p, ev.read(p)
    else:
        for pattern in ["tasks/*/actors/*/turn_*/response.json", "actors/coordinator/turn_*/response.json"]:
            turns = {p.parent for p in (root / "aspire").glob(pattern)}
            turns.update(
                p.parents[1]
                for p in (root / "aspire").glob(
                    pattern.replace("response.json", "codex_call_*/request-start.json")
                )
            )
            for turn in sorted(turns):
                p = turn / "response.json"
                tid = p.parents[3].name if pattern.startswith("tasks") else "coordinator"
                yield (
                    tid,
                    p,
                    dict(
                        role=p.parents[1].name,
                        turn=p.parent.name,
                        request_id=ev.key(str(p.relative_to(root))),
                    ),
                )


def usage(root, cfg):
    for tid, p, row in requests(root, cfg):
        # Each CLI call is one row. The aggregate turn is never charged again.
        starts = sorted(p.parent.glob("codex_call_*/request-start.json"))
        for start in starts or [p]:
            response = start.with_name("response.json")
            payload = ev.read(response) if response.exists() else {}
            tokens = payload.get("usage_known") or payload.get("usage") or {}
            end = start.with_name("request-end.json")
            facts = ev.read(start) if starts else {}
            if end.exists():
                facts.update(ev.read(end))
            usage_complete = bool(tokens) and not payload.get("usage_unknown", False)
            data = dict(ev.meta(cfg, tid), sample_id=None, trial_id=None, attempt=None, turn=None)
            data.update(row)
            data.update(facts)
            if starts:
                data.update(
                    parent_request_id=row["request_id"],
                    request_id=ev.key([row["request_id"], start.parent.name]),
                )
            if not cfg["series"]["condition"]:
                session = p.parents[1] / "session.json"
                if session.exists():
                    stage = next(
                        (
                            k
                            for k, v in ev.read(session)["stages"].items()
                            if str(p) in v.get("responses", []) or str(p) == v.get("response")
                        ),
                        None,
                    )
                    if (p.parent / "stage.json").is_file():
                        stage = ev.read(p.parent / "stage.json")["stage"]
                    data["stage"] = stage
                    if stage and stage.startswith("promotion_"):
                        data["task_id"] = stage[len("promotion_") : -4]
            yield dict(
                data,
                raw_ref=str((p if p.exists() else start).relative_to(root)),
                start_ref=str(start.relative_to(root)),
                end_ref=str(end.relative_to(root)) if end.exists() else None,
                response_ref=str(response.relative_to(root)) if response.exists() else None,
                usage=tokens if usage_complete else None,
                known_partial=tokens if not usage_complete and tokens else None,
                usage_status="known" if usage_complete else "unknown_or_partial",
                granularity="native_call" if starts else "native_invocation",
                terminal_reason=payload.get("terminal_reason"),
                capx_continuation=payload.get("capx_continuation"),
            )


def sources(root, cfg):
    for t in cfg["selected_tasks"]:
        tid = t["task_id"]
        evo = root / "aspire/tasks" / tid / "evo"
        path = evo / "development-findings.md"
        if not path.exists():
            path = evo / "actor-summary.json"
        binding = ev.read(root / "private_evidence/bindings" / tid / "evo.json")
        library = root / "aspire/skill-library/versions" / binding["version"]
        sections = ev.sections(library)
        chain = ev.read(root / "private_evidence/chain" / f"{binding['sequence']:04}.json")
        rows = ev.structured(
            path.read_text() if path.suffix == ".md" else ev.read(path).get("result"), "findings"
        )
        if not isinstance(rows, list) or not rows:
            rows = [{}]
        for i, f in enumerate(rows):
            if not isinstance(f, dict):
                f = {}
            candidate = str(f.get("candidate", ""))
            source = None
            if re.fullmatch("iter_[0-9]+/candidate_[A-Z]", candidate):
                source = evo / candidate / "code.py"
            elif candidate in ("final", "evosearch_best_code.py"):
                source = evo / "evosearch_best_code.py"
            if source and source.is_file():
                pid = ev.program(root / "private_evidence", source)
                lines = source.read_text().splitlines()
            else:
                pid = None
                lines = []

            def match(s):
                return [n for n, line in enumerate(lines, 1) if isinstance(s, str) and s and s in line]

            refs = []
            if isinstance(f.get("prior"), list):
                for claim in f["prior"]:
                    if not isinstance(claim, dict):
                        continue
                    found = [
                        dict(ref=k, version_id=v["version_id"], skill_id=chain["index"].get(k))
                        for k, v in sections.items()
                        if v["path"] == claim.get("file")
                        and (not claim.get("section") or str(claim["section"]) in v["title"])
                        and (not claim.get("quote") or str(claim["quote"]) in v["body"])
                    ]
                    refs.append(
                        dict(claim=claim, matches=found, status="unique" if len(found) == 1 else "unresolved")
                    )
            if pid and f.get("file") not in (None, "code.py", source.name):
                name = Path(str(f["file"]))
                candidate_file = root / "private_evidence/programs" / pid / "deps" / name
                if name.is_absolute() or ".." in name.parts or not candidate_file.is_file():
                    lines = []
                else:
                    source = candidate_file
                    lines = source.read_text().splitlines()
            hits = match(f.get("anchor"))
            yield dict(
                ev.meta(cfg, tid),
                finding_id=f.get("ref", str(i)),
                binding_id=tid + "/evo",
                prior_refs=refs,
                actor_references=f,
                program_id=pid,
                candidate=candidate,
                file_sha256=ev.digest(source) if pid else None,
                anchor_lines=hits,
                changed_lines=match(f.get("changed_anchor")),
                match_status="unique" if len(hits) == 1 else "unresolved",
                raw_ref=str(path.relative_to(root)),
            )


def paired(cfg, rows):
    expected = {
        (t["task_id"], s): identity(cfg, t["task_id"], s)
        for t in cfg["selected_tasks"]
        for s in cfg["seeds"]["evaluation"]
    }
    pairs = {}
    for row in rows:
        if not row["selected_attempt"]:
            continue
        k = (row["task_id"], row["seed"])
        if k not in expected or not row.items() >= expected.pop(k).items() or row["pair_id"] in pairs:
            raise ValueError(f"Duplicate or incompatible Frozen pair: {k}")
        if row["result"]["status"] not in ("complete", "trial_timeout"):
            raise ValueError("Invalid Frozen terminal")
        pairs[row["pair_id"]] = row["trial_id"]
    if expected:
        raise ValueError(f"Missing {len(expected)} Frozen episodes")
    return pairs


def seal(root):
    from .aspire import promotion

    cfg = ev.read(root / "resolved.json")
    private = root / "private_evidence"
    index = private / "index"
    tasks = [t["task_id"] for t in cfg["selected_tasks"]]
    frozen = cfg["series"]["condition"]
    if ev.read(root / "run.json")["status"] != "complete":
        raise ValueError("Incomplete native run")
    entries = []
    paths = [root / "resolved.json", root / "run.json"]
    paths.extend(root.glob("invocations/*/resolved.json"))
    paths.extend(root.glob("invocations.jsonl"))
    if (root / "import_manifest.json").exists():
        paths.extend([root / "import_manifest.json", root / "fix-task-selection.json"])
    final = None
    if not frozen:
        for tid in tasks:
            check_task(root, cfg, tid)
            folder = root / "aspire/tasks" / tid
            paths.extend(
                folder / f
                for f in (
                    "report.json",
                    "selection.json",
                    "evo/selection.json",
                    "validation/iter_summary.json",
                    "heldout/iter_summary.json",
                    "evo/actor-summary.json",
                    "development/fix_code.py",
                    "development/fix-development.json",
                    "development/fix_code.py.context.json",
                )
            )
        ledger = sorted(promotion.read_ledger(root / "aspire", "lift2"), key=lambda x: x["sequence"])
        if sorted(x["task"] for x in ledger) != sorted(tasks):
            raise ValueError("Missing promotion")
        for n, x in enumerate(ledger, 1):
            data = ev.read(private / "promotions" / x["promotion_id"] / "skill-changes.json")
            if data["record"] != x or x["sequence"] != n:
                raise ValueError("Promotion identity mismatch")
            entries.extend(ev.meta(cfg, x["task"]) | row for row in data["changes"])
        final = ev.read(private / "chain" / f"{len(tasks):04}.json")
        if ev.version(ev.snapshot(root / "aspire/skill-library/frozen")) != final["version"]:
            raise ValueError("Final library mismatch")
        ev.put(private / "final-index.json", final, once=True)
        paths += list((root / "aspire/skill-library/versions").rglob("*.md"))
        paths += [
            root / "aspire/skill-library/snapshot-manifest.json",
            root / "aspire/skill-library/evo-origin.json",
        ]
        for pattern in (
            "tasks/*/actors/*/turn_*/input-manifest.json",
            "tasks/*/actors/*/turn_*/prompt.md",
            "tasks/*/evo/development-findings.md",
            "tasks/*/evo/iter_*/candidate-delivery.json",
            "tasks/*/evo/iter_*/eval/iter_summary.json",
            "tasks/*/evo/search-state.json",
            "tasks/*/actors/*/session.json",
            "actors/coordinator/session.json",
            "tasks/*/evo/iter_*/submitted_A/code.py*",
            "tasks/*/evo/iter_*/candidate_*/code.py*",
            "tasks/*/development/**/iter_summary.json",
            "tasks/*/actors/*/turn_*/stage.json",
            "actors/coordinator/turn_*/stage.json",
            "tasks/*/evo/evosearch_best_code.py",
            "actors/coordinator/turn_*/prompt.md",
        ):
            paths.extend((root / "aspire").glob(pattern))
        paths.extend((root / "aspire/promotions").rglob("*"))
    trials = []
    for p in sorted(private.glob("trials/*/*/identity.json")):
        path = p.with_name("trial.json")
        if path.exists():
            row = ev.read(path)
            ev.verify_trial(private, row)
        else:
            row = dict(ev.read(p), selected_attempt=False, evidence_status="interrupted", result=None)
        if frozen:
            blocks = ev.read(p.with_name("execution-hits.json"))["blocks"]
            row["program_ids"] = [v["sha256"] for v in blocks.values()]
            if row["selected_attempt"]:
                result = row["result"]
                if result.get("native"):
                    native = root / result["native"]
                    if ev.digest(native) != result["native_sha256"]:
                        raise ValueError("Native Frozen output changed")
                    paths.append(native)
                out = root / "capx" / row["task_id"] / f"seed_{row['seed']}"
                paths.append(out / "stage-status.json")
                paths.extend(out.glob("*.json"))
                directory = out.parent / row["model"].replace("/", "_") / out.name
                paths.extend(directory.rglob("bounded_rounds.json"))
                paths.extend(directory.rglob("subtask_progress.json"))
        else:
            paths.append(root / row["location"] / "manifest.json")
            if row["selected_attempt"]:
                paths.extend([Path(row["result"]["native_result"]), root / row["result_ref"]])
        native_dir = None
        if frozen and row["selected_attempt"]:
            native_dir = directory
        elif not frozen and row["selected_attempt"]:
            native_dir = Path(row["result"]["native_result"]).parent
        if native_dir:
            traces = [
                p
                for pat in (
                    "agent_evidence/evidence-index.jsonl",
                    "agent_evidence/operations/*/manifest.json",
                    "subtask_progress.json",
                    "*progress*.jsonl",
                    "timing*.json*",
                    "timing/*.json*",
                    "timing/*.py",
                    "trial_*/all_responses.json",
                    "trial_*/code.py",
                    "trial_*/raw_response.sh",
                    "trial_*/trace.json",
                )
                for p in native_dir.glob(pat)
            ]
            paths.extend(traces)
            row["native_evidence"] = [str(p.relative_to(root)) for p in sorted(traces)]
        row.setdefault("result_ref", (row.get("result") or {}).get("native", str(path.relative_to(root))))
        row.setdefault("program_ids", [])
        row["hits_ref"] = str(p.with_name("execution-hits.json").relative_to(root))
        row["calls_ref"] = str(p.with_name("calls.jsonl").relative_to(root))
        trials.append(row)
    pairs = paired(cfg, trials) if frozen else {}
    if frozen:
        state = ev.read(root / "capx-state.json")["tasks"]
        if set(state) != {f"{t}/seed_{s}" for t in tasks for s in cfg["seeds"]["evaluation"]}:
            raise ValueError("Frozen queue incomplete")
        paths.append(root / "capx-state.json")
        for r in trials:
            if r["selected_attempt"]:
                entry = state[f"{r['task_id']}/seed_{r['seed']}"]
                if entry["attempt_id"] != r["attempt_id"] or entry["status"] != r["result"]["status"]:
                    raise ValueError("State mismatch")
    req = list(usage(root, cfg))
    for r in req:
        paths.extend(root / r[k] for k in ("raw_ref", "response_ref", "start_ref", "end_ref") if r[k])
    if (not req and not frozen) or len({r["request_id"] for r in req}) != len(req):
        raise ValueError("Missing or duplicate request evidence")
    for name, rows in dict(
        entries=entries, sources=[] if frozen else sources(root, cfg), trials=trials, requests=req
    ).items():
        ev.atomic(index / (name + ".jsonl"), "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    raw = {str(p.relative_to(root)): ev.digest(p) for p in set(paths) if not p.is_dir()}
    selected = [r for r in trials if r["selected_attempt"]]
    ev.put(
        root / "seal.json",
        dict(
            cfg["series"],
            tasks=tasks,
            seeds=cfg["seeds"],
            pairs=pairs,
            final=final,
            evidence=ev.files(private),
            raw=raw,
            attempts=len(trials),
            terminal_counts={
                s: sum(r["result"]["status"] == s for r in selected) for s in ("complete", "trial_timeout")
            },
            incomplete_evidence=[r["trial_id"] for r in selected if r["evidence_status"] != "complete"],
            coverage={
                t: {
                    phase: sorted(r["seed"] for r in selected if r["task_id"] == t and r["phase"] == phase)
                    for phase in sorted({r["phase"] for r in selected if r["task_id"] == t})
                }
                for t in tasks
            },
            requests=len(req),
        ),
        once=True,
    )


def verify(root):
    if not (root / "seal.json").is_file():
        raise Pending(f"Unsealed upstream: {root}")
    seal = ev.read(root / "seal.json")
    private = root / "private_evidence"
    cfg = ev.read(root / "resolved.json")
    if not seal.items() >= cfg["series"].items() or ev.files(private) != seal["evidence"]:
        raise ValueError(f"Seal mismatch: {root}")
    for name, h in seal["raw"].items():
        if ev.digest(root / name) != h:
            raise ValueError(f"Artifact changed: {name}")
    if seal["final"]:
        if ev.version(ev.snapshot(root / "aspire/skill-library/frozen")) != seal["final"]["version"]:
            raise ValueError("Changed final snapshot")
    else:
        rows = map(json.loads, (private / "index/trials.jsonl").read_text().splitlines())
        if paired(cfg, rows) != seal["pairs"]:
            raise ValueError("Pair index changed")
    return seal


def collect_pairs(root, scope):
    series = ev.read(root / "series.json")
    if ev.key(series["protocol"]) != series["sha256"]:
        raise ValueError("Corrupt registered protocol")
    sets = {}
    origin = ev.version(series["protocol"]["template"])
    for unit in UNITS[: 4 if scope == "aspire" else 5]:
        seal = verify(output(root, unit))
        if (
            seal["suite"] != unit
            or seal["series_id"] != series["series_id"]
            or seal["protocol"] != series["sha256"]
        ):
            raise ValueError("Incorrect series identity")
        if not seal["condition"]:
            if seal["origin"] != origin:
                raise ValueError("Unexpected initial Evo snapshot")
            origin = seal["final"]["version"]
        if seal["condition"] and seal["condition"] != "none":
            from .frozen_bundle import load_bundle

            kind = seal["condition"]
            bundle = load_bundle(root / "bundles" / kind, kind, seal["bundle_sha256"])
            provenance = ev.read(root / "bundles" / (kind + "-source.json"))
            if (kind == "aspire" and ev.version(provenance["private"]["tree"]) != origin) or bundle[
                "series_id"
            ] != series["series_id"]:
                raise ValueError("Wrong bundle source")
            if ev.key(provenance["private"]) != bundle["source_sha256"]:
                raise ValueError("Bundle provenance changed")
        if seal["condition"]:
            sets[unit] = seal["pairs"]
    baseline = sets["frozen-none"]
    if not baseline or any(set(s) != set(baseline) for s in sets.values()):
        raise ValueError("Unpaired initial states")
    return {k: {u: s[k] for u, s in sets.items()} for k in baseline}


def audit(root, scope):
    pairs = collect_pairs(root, scope)
    series = ev.read(root / "series.json")
    presets = series.get("protocol", {}).get("presets")
    if presets and "frozen" in presets:
        frozen = presets["frozen"]
        expected = len(frozen["task_order"]) * len(frozen["seeds"]["evaluation"])
    else:
        # Small legacy fixtures do not carry a registered protocol and retain
        # the original full-cohort audit contract.
        expected = 720
    if len(pairs) != expected:
        raise ValueError(f"Expected {expected} paired initial states, got {len(pairs)}")
    return pairs

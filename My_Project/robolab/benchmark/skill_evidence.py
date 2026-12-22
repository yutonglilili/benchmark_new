"""Host-only data for the opt-in series. No model or simulation calls."""

from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import time
import uuid


def sha(data):
    return hashlib.sha256(data).hexdigest()


def key(value):
    return sha(json.dumps(value, sort_keys=True, separators=(",", ":")).encode())


def read(path):
    return json.loads(Path(path).read_text())


def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + uuid.uuid4().hex)
    tmp.write_text(text)
    tmp.replace(path)


def put(path, obj, *, once=False):
    if once and path.exists():
        if read(path) != obj:
            raise ValueError(f"Immutable record changed: {path}")
        return
    atomic(path, json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2))


def files(root):
    if not root.is_dir():
        raise ValueError(f"Missing tree: {root}")
    result = {}
    for p in sorted(root.rglob("*")):
        if p.is_symlink():
            raise ValueError(f"Link in sealed tree: {p}")
        if p.is_file():
            result[p.relative_to(root).as_posix()] = digest(p)
    return result


def template():
    from .aspire import PROMPTS

    root = PROMPTS / "skills"
    tree = files(root)
    if len(tree) != 8 or any(not re.fullmatch(r"# [^\n]+", (root / n).read_text().strip()) for n in tree):
        raise ValueError("ASPIRE requires eight title-only templates")
    return root, tree


def version(tree):
    from .aspire import promotion

    return promotion.library_sha256({str(promotion.SKILLS_REL / n): v for n, v in tree.items()})


def snapshot(root):
    from policies.ASPIRE.aspire.sim.scripts.lift2.freeze_snapshot import _tree_manifest

    manifest = read(root.parent / "snapshot-manifest.json")
    tree = files(root)
    if _tree_manifest(root) != (manifest["frozen_files"], manifest["frozen_tree_sha256"]):
        raise ValueError("Frozen snapshot drift")
    return tree


def sections(root):
    """Keep code fences intact and independently address repeated table rows."""
    result = {}
    for path in sorted(root.rglob("*.md")):
        rel = str(path.relative_to(root))
        lines = path.read_text().splitlines(keepends=True)
        headings, counts = [], {}
        start = 0
        fence = header = ""

        def emit(end, row=False):
            body = "".join(lines[start:end])
            if not body.strip():
                return
            title = " / ".join(headings)
            name = rel + "#" + title
            if row:
                name += ":" + body.strip().strip("|").split("|")[0].strip()
            counts[name] = counts.get(name, 0) + 1
            ref = name + "@" + str(counts[name])
            result[ref] = dict(
                ref=ref,
                path=rel,
                title=title,
                lines=[start + 1, end],
                body=(header if row else "") + body,
                version_id=key([title, header if row else "", body]),
            )

        for i, line in enumerate(lines):
            s = line.strip()
            if fence:
                if s.startswith(fence):
                    fence = ""
                continue
            if s.startswith(("```", "~~~")):
                fence = s[:3]
                continue
            match = re.match(r"^(#{1,6})\s+(.+)", s)
            if match:
                emit(i)
                headings[:] = headings[: len(match[1]) - 1] + [match[2]]
                header = ""
                start = i + 1
            elif (
                s.startswith("|")
                and i + 1 < len(lines)
                and re.fullmatch(r"[ |:\-]+", lines[i + 1].strip())
                and "-" in lines[i + 1]
            ):
                emit(i)
                header = line + lines[i + 1]
                start = i + 2
            elif header and s.startswith("|") and i >= start:
                emit(i + 1, True)
                start = i + 1
            elif i >= start:
                header = ""
        emit(len(lines))
    return result


def prepare_origin(campaign):
    from .aspire import promotion

    library = campaign.skills.parent
    source, blank = template()
    cfg = campaign.config
    if cfg.get("evo_skill_library"):
        source = Path(cfg["evo_skill_library"])
        tree = snapshot(source)
    else:
        tree = blank
    target = version(tree)
    if cfg.get("series") and cfg["series"]["origin"] != target:
        raise ValueError("Unexpected Evo source")
    record = library / "evo-origin.json"
    expected = dict(
        source=str(source), files=tree, expected_version=target, entries=sections(source), start_sequence=0
    )
    ledger = promotion.read_ledger(campaign.root, "lift2")
    if record.exists():
        if (
            read(record) != dict(expected, actual_version=target)
            or files(library / "versions" / target) != tree
        ):
            raise ValueError("Evo origin changed")
        if not promotion.pending_promotions(campaign.root, "lift2"):
            expected_current = (
                max(ledger, key=lambda row: row["sequence"])["library_after_sha256"] if ledger else target
            )
            if version(files(campaign.skills)) != expected_current:
                raise ValueError("Working library differs from committed version")
        return
    if ledger:
        raise ValueError("Promotion without origin")
    put(library / "origin-transaction.json", expected, once=True)
    working = campaign.skills
    if working.exists() and files(working) not in (blank, tree):
        raise ValueError("Unexplained working tree before Evo")
    if not working.exists() or files(working) != tree:
        staging = library / "origin-staging"
        if staging.exists():
            shutil.rmtree(staging)
        shutil.copytree(source, staging, copy_function=shutil.copyfile)
        for p in [staging, *staging.rglob("*")]:
            p.chmod(0o755 if p.is_dir() else 0o644)
        if files(staging) != tree:
            raise ValueError("Origin copy mismatch")
        if working.exists():
            working.replace(library / "fix-template")
        staging.replace(working)
    actual = promotion.publish_library(campaign.root)
    if actual.name != target or files(actual) != tree:
        raise ValueError("Bad initial publication")
    put(record, dict(expected, actual_version=actual.name), once=True)


def verify_fixes(root, cfg):
    from policies.ours.tool_pool.manifest import _selected_fix_program, frozen_fix

    _, blank = template()
    result = {}
    for t in cfg["selected_tasks"]:
        tid = t["task_id"]
        path = _selected_fix_program(root, tid)
        first = read(path.parents[1] / "actors/fix/turn_001/input-manifest.json")
        if first["skill_version"] != version(blank) or first["skill_files_sha256"] != blank:
            raise ValueError(f"Non-template Fix input: {tid}")
        info = frozen_fix(path)
        ctx = path.with_name(path.name + ".context.json")
        info.update(context=read(ctx), context_sha256=digest(ctx))
        info["program_id"] = program_id(info)
        result[tid] = info
    return result


def program_id(info):
    return key([info["sha256"], {k: v["sha256"] for k, v in info["public_files"].items()}])


def program(base, path):
    from policies.ours.tool_pool.manifest import frozen_fix

    try:
        info = frozen_fix(path)
    except (SyntaxError, UnicodeError):
        info = dict(sha256=digest(path), public_files={}, syntax_error=True)
    pid = program_id(info)
    dest = base / "programs" / pid
    for name, source in [
        ("main.py", path),
        *(("deps/" + k, Path(v["path"])) for k, v in info["public_files"].items()),
    ]:
        target = dest / name
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name("." + uuid.uuid4().hex)
            shutil.copyfile(source, tmp)
            tmp.replace(target)
        if digest(target) != digest(source):
            raise ValueError("Program snapshot changed")
    return pid


def meta(cfg, tid):
    s = cfg["series"]
    return {k: s[k] for k in ("schema_version", "series_id", "run_id", "suite")} | {"task_id": tid}


def changes(before, after, record, previous, claims):
    event = record["promotion_id"]
    changes = []
    index = {}
    mapping = {}

    def locate(ref, data):
        return [k for k in data if k == ref or k.rsplit("@", 1)[0] == ref]

    ambiguous = set()
    for claim in claims if isinstance(claims, list) else []:
        if not isinstance(claim, dict):
            continue
        refs = claim.get("before", [])
        targets = claim.get("after", [])
        if not isinstance(refs, list) or not isinstance(targets, list):
            continue
        for target in targets:
            matched = locate(target, after)
            if len(matched) == 1:
                parents = [locate(r, before) for r in refs]
                if matched[0] in mapping or not all(len(p) == 1 for p in parents):
                    ambiguous.add(matched[0])
                else:
                    mapping[matched[0]] = ([p[0] for p in parents], claim.get("refs", []))
    for name in ambiguous:
        mapping.pop(name, None)
    for ref in sorted(before.keys() | after.keys()):
        old, new = before.get(ref), after.get(ref)
        parents, refs = mapping.get(ref, ([ref] if old else [], []))
        if new:
            if old and old["version_id"] == new["version_id"]:
                index[ref] = previous[ref]
                continue
            sid = previous[parents[0]] if len(parents) == 1 else key([event, ref])
            index[ref] = sid
        else:
            sid = previous[ref]
        changes.append(
            dict(
                event_id=event,
                change_id=key([event, ref]),
                skill_id=sid,
                version_id=(new or old)["version_id"],
                before_ref=old,
                after_ref=new,
                parent_refs=[dict(before[k], skill_id=previous[k]) for k in parents],
                finding_refs=refs,
                status="deleted" if not new else "declared" if ref in mapping else "unresolved",
            )
        )
    if not changes:
        changes.append(
            dict(
                event_id=event,
                change_id=None,
                skill_id=None,
                version_id=None,
                before_ref=None,
                after_ref=None,
                parent_refs=[],
                finding_refs=[],
                status="no_op" if record["no_op"] else "unresolved",
            )
        )
    return index, changes


def publication(campaign, record, before_publish=True):
    root = campaign.root
    cfg = campaign.config
    if not cfg.get("series"):
        return
    tid = record["task"]
    private = root.parent / "private_evidence"
    dest = private / "promotions" / record["promotion_id"]
    receipt = read(dest / "response.json")
    prior = record["library_before_sha256"]
    current = record["library_after_sha256"]
    library = campaign.skills.parent
    before = library / "versions" / prior
    after = campaign.skills if before_publish else library / "versions" / current
    if version(files(before)) != prior or version(files(after)) != current:
        raise ValueError("Promotion tree mismatch")
    n = record["sequence"]
    chain = private / "chain"
    last = read(chain / f"{n - 1:04}.json")
    if last["version"] != prior:
        raise ValueError("Broken publication chain")
    claims = structured(receipt.get("result"), "changes")
    index, rows = changes(sections(before), sections(after), record, last["index"], claims)
    put(
        dest / "skill-changes.json",
        dict(
            meta(cfg, tid),
            record=record,
            changes=rows,
            binding=read(private / "bindings" / tid / "evo.json"),
            coordinator_merge_sources=claims,
        ),
        once=True,
    )
    put(chain / f"{n:04}.json", dict(version=current, index=index, event=record["promotion_id"]), once=True)


def structured(value, name):
    if isinstance(value, dict):
        return value.get(name, [])
    for m in reversed(list(re.finditer(r'\{\s*"' + name + '"\s*:', str(value)))):
        try:
            return json.JSONDecoder().raw_decode(str(value)[m.start() :])[0][name]
        except (ValueError, TypeError, KeyError):
            continue
    return []


def current_trial():
    if os.environ.get("ROBOLAB_TRIAL_RECEIPT"):
        return Path(read(os.environ["ROBOLAB_TRIAL_RECEIPT"])["path"])
    public = os.environ.get("ROBOLAB_PUBLIC_OUTPUT_DIR")
    if public and len(Path(public).parents) >= 3:
        marker = Path(public).parents[2] / "private-job.json"
        if marker.is_file():
            return Path(read(marker)["path"])
    return None


def hits(root, block, message, status):
    path = root / "execution-hits.json"
    state = read(path)
    row = state["blocks"][block]
    row["status"] = status
    row["observed_at"] = time.time()
    for name, delta in message.get("hits", {}).items():
        dest = row["locations"].setdefault(name, dict(line_ranges=[], edges=[]))
        intervals = []
        for start, end in sorted(dest["line_ranges"] + [[n, n] for n in delta["lines"]]):
            if intervals and start <= intervals[-1][1] + 1:
                intervals[-1][1] = max(end, intervals[-1][1])
            else:
                intervals.append([start, end])
        dest["line_ranges"] = intervals
        dest["edges"] = sorted({tuple(e) for e in delta["edges"] + dest["edges"]})
    put(path, state)


def call_event(root, block, message, event, **data):
    with (root / "calls.jsonl").open("a") as f:
        f.write(
            json.dumps(
                dict(
                    block_id=block,
                    time=time.time(),
                    event=event,
                    name=message.get("name"),
                    category=(
                        "skill"
                        if message.get("kind") == "skill"
                        else "library"
                        if message.get("name") in ("list_skills", "read_skill")
                        else "environment"
                    ),
                    call_id=message.get("number"),
                    parent=message.get("parent"),
                    location=message.get("location"),
                    **data,
                )
            )
            + "\n"
        )


def start_block(root, code):
    path = root / "execution-hits.json"
    state = read(path)
    block = f"<program-{len(state['blocks']) + 1}-{sha(code.encode())[:16]}>"
    info = read(root / "identity.json")
    source = None
    if "program_id" in info:
        source = root.parents[2] / "programs" / info["program_id"] / "main.py"
    elif info.get("phase") == "frozen":
        # The current raw response is persisted before dispatch, even on watchdog termination.
        source = root / "pending-program.txt"
    raw = source.read_text() if source and source.exists() else None
    offset = raw.find(code) if raw is not None else -1
    first = raw[:offset].count("\n") + 1 if offset >= 0 else None
    state["blocks"][block] = dict(
        raw=raw,
        raw_first_line=first,
        code=code,
        sha256=sha(code.encode()),
        locations={},
        status="partial",
        started_at=time.time(),
    )
    put(path, state)
    return block


def begin_trial(base, info):
    path = base / "trials" / info["trial_id"] / info["attempt_id"]
    put(path / "identity.json", dict(info, path=str(path)), once=True)
    put(path / "execution-hits.json", dict(blocks={}), once=True)
    (path / "calls.jsonl").touch(exist_ok=False)
    return path / "identity.json"


def verify_trial(base, row):
    root = base / "trials" / row["trial_id"] / row["attempt_id"]
    if not row.items() >= read(root / "identity.json").items():
        raise ValueError("Trial receipt identity changed")
    if row.get("program_id"):
        path = base / "programs" / row["program_id"]
        deps = files(path / "deps") if (path / "deps").exists() else {}
        if key([digest(path / "main.py"), deps]) != row["program_id"]:
            raise ValueError("Trial source or dependency changed")
    if not row["evidence"] or any(digest(root / n) != h for n, h in row["evidence"].items()):
        raise ValueError(f"Invalid trial evidence: {root}")
    native = row.get("result", {}).get("native_result")
    if native and digest(native) != row["native_sha256"]:
        raise ValueError("Native trial changed")
    return root


# Count top-level robot-control API requests, not inferred low-level physics steps.
MOTION_CALLS = frozenset(
    {
        "navigate_to_pose",
        "navigate_relative",
        "find_object_base_rotate",
        "grasp_object",
        "move_to_joint_positions",
        "goto_home_joint_position",
        "move_hand",
        "move_lift",
        "lift_arm",
        "open_gripper",
        "close_gripper",
    }
)


def trial_record(path, result, selected):
    info = read(path / "identity.json")
    hits = read(path / "execution-hits.json")["blocks"]
    evidence = {n: digest(path / n) for n in ("execution-hits.json", "calls.jsonl", "identity.json")}
    calls = [json.loads(line) for line in (path / "calls.jsonl").read_text().splitlines()]
    if info.get("phase") == "frozen":
        evidence.update({n: digest(path / n) for n in ("loaded.json", "reset.json")})
    if selected and info.get("phase") != "frozen" and result.get("execution_success") and not hits:
        raise ValueError("Successful program has no execution evidence")
    if info.get("phase") != "frozen" and result.get("native_result"):
        evidence_native = digest(result["native_result"])
    else:
        evidence_native = result.get("native_sha256")
    invoked = [c for c in calls if c["event"] == "invoked"]
    public = [c for c in invoked if c["category"] == "environment"]
    first_success = next((b["observed_at"] for b in hits.values() if b["status"] == "terminal"), None)
    row = dict(
        info,
        selected_attempt=selected,
        native_sha256=evidence_native,
        result=result,
        evidence=evidence,
        block_count=len(hits),
        calls=len(invoked),
        environment_calls=len(public),
        action_calls=sum(c["name"] in MOTION_CALLS for c in public),
        read_calls=sum(c["name"] == "read_skill" for c in invoked),
        active_execution_seconds=sum(v["observed_at"] - v["started_at"] for v in hits.values())
        if hits and all("observed_at" in v and v["status"] != "partial" for v in hits.values())
        else None,
        first_success_observed_at=first_success if result.get("task_completed") else None,
        success_interval=[
            result.get("started_at", info.get("started_at")),
            first_success or result.get("finished_at"),
        ]
        if result.get("task_completed")
        else None,
        wall_seconds=result.get("finished_at", 0) - info["started_at"]
        if info.get("started_at") and result.get("finished_at")
        else result.get("execution_wall_seconds"),
        evidence_status="partial" if any(v["status"] == "partial" for v in hits.values()) else "complete",
        no_block_reason=None
        if hits
        else result.get("terminal_reason") or result.get("status", "no_execution"),
        hits_ref=str(path / "execution-hits.json"),
        calls_ref=str(path / "calls.jsonl"),
    )
    put(path / "trial.json", row, once=True)
    return row

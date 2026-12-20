import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

out = Path(__file__).resolve().parent
outputs = Path("/data-training/lyt/outputs")
run_dir = outputs / "ours24_scripted_o5_i3_b4_w4_20261213/ours"


def read(f):
    return json.loads(f.read_bytes())


def write(name, rows):
    with (out / (name + ".csv")).open("w", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, rows[0].keys(), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def results(path):
    return {
        c["candidate"]: {a["instance_id"] for a in c["trials"] if a["task_completed"]}
        for c in read(path / "summary.json")["candidates"]
    }


budget = defaultdict(list)
for line in next(out.parent.glob("ours_single_skill24_scripted*md")).read_text().splitlines():
    if line.startswith("### 3."):
        num = int(line.split()[2][-2:])
    if line.startswith("| 0") and line.count(" / ") >= 2:
        cells = line.strip("|").split("|")
        budget[num, int(cells[0])] = [
            0 if z.strip() == "—" else float(z.split("/")[-1].replace("*", "")) for z in cells[1:]
        ]
devcalls = Counter()
tasks = []
rounds = []
seeds = []
tests = []
progs = []
held = defaultdict(set)


def wins(rows, p):
    return {a["seed"] for a in rows if a["program_id"] == p and a["task_outcome"] == "success"}


for row in list(csv.reader((run_dir.parent / "ours_aspire_24.csv").open(encoding="utf-8-sig")))[1:]:
    t = row[0]
    i = int(t[-2:])
    d = run_dir / "tasks" / t
    skill = next(
        k
        for k, v in dict(
            nav=[1, 2, 7, 13, 14, 19],
            pnp=[3, 4, 8, 9, 15, 16],
            drawer=[5, 10, 11, 17, 20, 21],
            door=[6, 12, 18, 22, 23, 24],
        ).items()
        if i in v
    )
    f = read(d / "freeze.json")
    fix, evo = f["initial"], f["final"] or f["initial"]
    W = wins(read(d / "wave_00.json")["rows"], fix)
    prev = W
    pid = fix
    pool = set()
    union = W.copy()
    curve = [len(W)]
    waves = sorted(d.glob("outer_*/wave.json"))
    for n, folder in enumerate(sorted(d.glob("outer_??")), 1):
        p = folder / "wave.json"
        assert (i, n) in budget
        cost = round(sum(budget[i, n]), 2)
        if not p.exists():
            rounds.append(dict(task=i, r=n, score="", gain="", loss="", delta="", switch="", invalid=0, M=cost))
            curve.append("-")
            continue
        w = read(p)
        devcalls.update(c["version"] for b in w["fresh"] for c in b["calls"] if len(c["version"]) == 64)
        best = w["best_after"]
        now = wins(w["rows"], best)
        assert wins(w["rows"], pid) == prev
        for j in sorted(set(a["program_id"] for a in w["fresh"])):
            a = wins(w["fresh"], j)
            union.update(a)
            pool.update(a)
            tools = {
                c["version"] for b in w["fresh"] if b["program_id"] == j for c in b["calls"] if len(c["version"]) == 64
            }
            progs.append(
                dict(
                    task=i,
                    r=n,
                    program=j,
                    tools=len(tools),
                    before=len(prev),
                    score=len(a),
                    gain=len(a - prev),
                    loss=len(prev - a),
                    success_seeds=" ".join(map(str, sorted(a))),
                    selected=int(j == best),
                )
            )
        rounds.append(
            dict(
                task=i,
                r=n,
                score=len(now),
                gain=len(now - prev),
                loss=len(prev - now),
                delta=len(now) - len(prev),
                switch=int(pid != best),
                invalid=int((p.parent / "invalid_program_set.json").exists()),
                M=cost,
            )
        )
        curve.append(len(now))
        prev = now
        pid = best
    v = results(d / "final/validation")
    h = results(d / "final/heldout")
    j, H = next(iter(h.items()))
    F = v[fix]
    E = v[evo]
    assert pid == evo and len(H) == int(row[1])
    assert len(h) == 1 and j in v and len(v[j]) == max(map(len, v.values()))
    if waves:
        assert len(v) == 2
    for a in read(d / "final/heldout/summary.json")["candidates"][0]["trials"]:
        path = next(
            z
            for z in Path(a["artifact_dir"]).parents
            if z.parent.name == "attempts" and z.parent.parent.parent.name == "executions"
        )
        calls = read(path / "record.json")["tool_call_index"]
        vs = [c["version"] for c in calls if len(c["version"]) == 64]
        for version in vs:
            held[version].add(i)
        tests.append(
            dict(
                task=i,
                seed=a["instance_id"],
                ok=int(a["task_completed"]),
                ran=int(a["execution_success"]),
                seconds=round(a["execution_wall_seconds"], 2),
                generated=len(vs),
                calls=len(calls),
                last=calls[-1]["call_site"] if calls else "-",
            )
        )
    for s in range(13, 25) if waves else ():
        seeds.append(dict(task=i, seed=s, fix=int(s in F), evo=int(s in E), delta=int(s in E) - int(s in F)))
    rt = outputs / "ours_evo10_retest_20261216" / t / "heldout"
    k, B = next(iter(results(rt).items())) if rt.exists() else (None, set())
    if k:
        assert k == evo
    tasks.append(
        dict(
            task=i,
            skill=skill,
            n=len(curve) - 1,
            curve="/".join(map(str, curve)),
            dev=len(prev) - len(W),
            new_union=len(pool),
            union=len(union),
            gap=len(union - prev),
            fix=len(F),
            evo=len(E) if waves else "",
            gain=len(E - F),
            loss=len(F - E),
            delta=len(E) - len(F),
            chosen="Fix" if j == fix else "Evo",
            held=len(H),
            aspire=int(row[2]),
            M=round(int(row[6]) / 1e6, 4),
            retest=len(B) if k else "",
            same=int(k == j) if k else "",
            plus=len(B - H) if k else "",
            minus=len(H - B) if k else "",
        )
    )
for name, rows in zip(["tasks", "rounds", "programs", "validation", "heldout"], [tasks, rounds, progs, seeds, tests]):
    write(name, rows)
events = list(csv.DictReader((outputs / "ours_tool_audit_20261217/calls.csv").open()))
phases = defaultdict(set)
for a in events:
    phases[a["version"]].add(a["phase"])
problems = []
for a in csv.DictReader((out.parent / "ours_a1_problem_tools.csv").open(encoding="utf-8-sig")):
    if not a["任务"].startswith("task_"):
        continue
    d = Path(a["问题目录"])
    f = d / "search_exit.json"
    x = read(f) if f.exists() else {}
    v = x.get("top1")
    files = sorted(d.glob("inner_*/candidate_bindings.json"))
    problems.append(
        dict(
            id=a["编号"],
            task=int(a["任务"][-2:]),
            category=a["A1类别"],
            cases=a["A2案例数"],
            inner=len(files),
            candidates=sum(len(read(z)["summaries"]) for z in files),
            top=int(bool(v)),
            ready=int(x.get("stop_reason") == "READY"),
            fresh=int(int(a["本轮开发调用数"] or 0) > 0),
            dev=int(v in devcalls),
            val=int("val" in phases[v]),
            held=int("held" in phases[v]),
            version=v,
        )
    )
write("problems", problems)

assert len(budget) == 74 and sum(devcalls.values()) == 17264 and len(tests) == 576 and len(seeds) == 216
assert sum(a["held"] for a in tasks) == 355 and len(progs) == 257

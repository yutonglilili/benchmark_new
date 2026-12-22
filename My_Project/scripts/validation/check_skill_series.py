"""CPU regression checks. No simulator, API credentials or model calls."""

from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from robolab.benchmark import skill_series as ss, skill_evidence as ev, frozen_bundle as fb
from robolab.benchmark import model_completion as mc
from robolab.benchmark import frozen_trials as ft, series_audit as audit
from robolab.benchmark.frozen_skills import Skills
from robolab.benchmark.aspire import AspireCampaign
from robolab.benchmark.policy_trace import Trace, bridge
from policies.ASPIRE.aspire.sim.scripts.lift2.freeze_snapshot import freeze_snapshot


# Fail closed even if a module reload bypasses the test transport.
OFFLINE_MODEL = json.dumps(dict(provider="offline"))
CAMERAS = ["head_camera", "left_wrist_camera", "right_wrist_camera"]


def fixture(delivery="explicit"):
    return dict(
        code='def run(inputs): return inputs["x"]+1',
        prepare='def prepare_inputs(context): return {"x":context["observation"]["x"]}',
        public_dependencies=[],
        contract=dict(
            input_schema={"type": "object"},
            input_delivery=delivery,
            output_schema={"normal": {"type": "integer"}, "rejection": None},
            input_description="x",
            output_description="integer",
            output_handling=dict(normal="return", rejection=None),
        ),
    )


def pool_sample(root, combo, upstream=None):
    ids = [f"combo_{i}" for i in range(25, 35)] if combo else [f"task_{i:02}" for i in range(1, 25)]
    lib = root / "ours/library"
    api = {a["tool_id"]: dict(a, locked=True, origin="initial_api") for a in fb.public_tool_catalog()}
    obj = dict(tools=api, protocol=fb.PROTOCOL, lineage={}, execution_stats_ref="sample")
    start = fb.identity(obj)
    ev.put(lib / "snapshots" / (start + ".json"), obj)
    inputs = dict(fix_source="sample")
    end = start
    if combo:
        inputs.update(pool_source=str(upstream / "ours"), pool_snapshot=start)
        impl = fixture()
        v = fb.identity(impl)
        api[v] = dict(locked=False, card=dict(title="Arithmetic"))
        ev.put(lib / "artifacts" / (v + ".json"), dict(protocol=fb.PROTOCOL, implementation=impl, version=v))
        end = fb.identity(obj)
        ev.put(lib / "snapshots" / (end + ".json"), obj)
    ev.put(root / "resolved.json", dict(architecture="ours", ours_inputs=inputs, task_assets={}, model={}))
    ev.put(root / "ours/state.json", dict(tasks={t: dict(status="complete") for t in ids}))
    from policies.ours.tool_pool.batch import merge_snapshots

    final = merge_snapshots(ev.read(lib / "snapshots" / (start + ".json")), {k: obj for k in ids})[0]
    ev.put(lib / "snapshots" / (fb.identity(final) + ".json"), final)
    ev.put(lib / "campaign.json", dict(order=ids, batches=[ids], start=start, merge_policy="sample"))
    ev.put(lib / "batches/batch_01/start.json", dict(tasks=ids, pool=start))
    ev.put(
        lib / "batches/batch_01/merge.json",
        dict(before=start, branches={t: end for t in ids}, after=fb.identity(final)),
    )
    for t in ids:
        ev.put(root / "ours/tasks" / t / "pool_start.json", dict(pool_ref=start))
        ev.put(root / "ours/tasks" / t / "final/report.json", dict(status="complete", freeze=dict(pool=end)))
        ev.put(root / "ours/tasks" / t / "pool_end.json", dict(pool_ref=end))


def smoke():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        blank = ev.template()[1]
        cfg = ss.config("single")
        cfg["series"] = dict(
            schema_version=1,
            suite="single",
            run_id="sample",
            series_id="sample",
            template=ev.version(blank),
            origin=ev.version(blank),
        )
        first = AspireCampaign(cfg, root / "single/aspire")
        first.ensure_evo_origin()
        (first.skills / "grasp.md").write_text("# Example\n## Demo\nUNIQUE_SAMPLE\n")
        dest = first.skills.parent / "frozen"
        freeze_snapshot(first.skills, dest, dest.parent / "snapshot-manifest.json", [])
        tree = ev.snapshot(dest)
        ev.put(
            root / "single/private_evidence/final-index.json",
            dict(index={n: ev.key(n) for n in ev.sections(dest)}),
        )
        c = ss.config("combo")
        c.update(
            series=dict(cfg["series"], suite="combo", origin=ev.version(tree)), evo_skill_library=str(dest)
        )
        run = AspireCampaign(c, root / "combo/aspire")
        task = c["selected_tasks"][0]
        workspace = run.workspace(task, "fix")
        assert "UNIQUE_SAMPLE" not in (workspace / "inputs/skills/grasp.md").read_text()
        from robolab.benchmark.aspire import promotion

        with patch.object(promotion, "publish_library", side_effect=InterruptedError()):
            try:
                run.ensure_evo_origin()
            except InterruptedError:
                pass
            else:
                raise AssertionError("expected interrupted publication")
        run = AspireCampaign(c, root / "combo/aspire")
        run.ensure_evo_origin()
        w = run.workspace(task, "evo")
        assert "UNIQUE_SAMPLE" in (w / "inputs/skills/grasp.md").read_text()
        run.ensure_evo_origin()
        assert ev.files(dest) == tree
        combo = run.skills.parent / "frozen"
        freeze_snapshot(run.skills, combo, combo.parent / "snapshot-manifest.json", [])
        pool_sample(root / "src", False)
        pool_sample(root / "acquired", True, root / "src")
        for kind in ("none", "aspire", "ours"):
            bundle = root / "samples/bundles" / kind
            h = None
            if kind != "none":
                h = fb.build(bundle, kind, combo if kind == "aspire" else root / "acquired", "sample")
            skills = Skills(
                dict(
                    condition=kind,
                    path=str(root / "trials" / kind),
                    bundle=str(bundle),
                    bundle_sha256=h,
                    display_chars=8192,
                ),
                [],
                [],
                "Demo",
            )
            if kind == "none":
                assert not skills.text
            if kind == "aspire":
                assert "UNIQUE_SAMPLE" in skills.read_skill(skills.list_skills()[0][0])
            if kind == "ours":
                assert len(skills.entries) == 1 and skills.bridge


class SeriesChecks(unittest.TestCase):
    def test_smoke(self):
        smoke()

    def test_protocol(self):
        for suite in ss.PRESETS:
            cfg = ss.config(suite)
            spec = ss.protocol(cfg, suite)
            if suite == "frozen":
                self.assertEqual(spec["method"], cfg["capx"])
                self.assertEqual(spec["method"]["trial_timeout_seconds"], 3600)
                self.assertEqual(spec["method"]["parallel_samples"], 1)
                self.assertIs(spec["method"]["synthesis"], False)
                self.assertIs(spec["method"]["image_differencing"], False)
                self.assertIs(spec["method"]["visual_feedback"], True)
                self.assertEqual(spec["method"]["feedback_cameras"], CAMERAS)
                with self.assertRaises(ValueError):
                    ss.protocol(dict(cfg, capx=dict(cfg["capx"], parallel_samples=9, synthesis=True)), suite)
                with self.assertRaises(ValueError):
                    ss.protocol(dict(cfg, capx=dict(cfg["capx"], trial_timeout_seconds=1800)), suite)
            self.assertEqual(len(ss.assets(cfg)), len(cfg["selected_tasks"]))
            for bad in (
                dict(cfg, initial_skills="old"),
                dict(cfg, model=dict(cfg["model"], name="wrong")),
                dict(cfg, selected_tasks=cfg["selected_tasks"][:-1]),
            ):
                with self.assertRaises(ValueError):
                    ss.protocol(bad, suite)
            task = dict(cfg["selected_tasks"][0], scene_usd=cfg["selected_tasks"][1]["seed_file"])
            with self.assertRaises(ValueError):
                ss.assets(dict(cfg, selected_tasks=[task]))
            cfg["seeds"]["evaluation"].pop()
            with self.assertRaises(ValueError):
                ss.protocol(cfg, suite)

    def test_local_dependencies(self):
        from policies.ours.tool_pool.manifest import frozen_fix, _selected_fix_program

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            code = root / "aspire/tasks/task_01/development/fix_code.py"
            ev.atomic(code, "from helper import f\nf()\n")
            ev.put(
                code.with_name("fix-development.json"), dict(candidates=[dict(code_sha256=ev.digest(code))])
            )
            ev.put(root / "aspire/state.json", dict(tasks=dict(task_01=dict(fix="complete"))))
            ev.put(
                code.with_name("fix_code.py.context.json"),
                dict(working_directory=tmp, import_directory=str(code.parent)),
            )

            def version_of(v):
                ev.atomic(code.with_name("helper.py"), f"def f(): return {v}\n")
                actual = ev.program(root / "private_evidence", code)
                self.assertEqual(actual, ev.program_id(frozen_fix(_selected_fix_program(root, "task_01"))))
                return actual

            self.assertNotEqual(version_of(1), version_of(2))

    def test_observer_cost(self):
        import time
        from robolab.benchmark.policy_execution import PolicyProcess
        from robolab.benchmark.evaluation_selection import select_validation_winner

        metrics = {}
        with TemporaryDirectory(dir=Path.home()) as tmp, patch.dict(os.environ, ROBOLAB_ACTOR_ROOTS_DIR=tmp):
            os.environ.pop("ROBOLAB_TRIAL_RECEIPT", None)
            for tracked in (False, True):
                root = Path(tmp) / str(tracked)
                public = root / "oracle/run/public"
                os.environ["ROBOLAB_PUBLIC_OUTPUT_DIR"] = str(public)
                if tracked:
                    job = ev.begin_trial(root, dict(trial_id="sample", attempt_id="1"))
                    ev.put(root / "private-job.json", dict(path=str(job.parent)))
                actions = []
                worker = PolicyProcess(None, None, task_tmp=None)
                try:
                    worker.prepare(lambda: None)
                    start = time.perf_counter()
                    result = worker.execute(
                        "for i in range(20):\n    move_hand(i)",
                        {},
                        {},
                        {"move_hand": actions.append},
                        lambda: None,
                        {},
                    )
                    wall = time.perf_counter() - start
                    self.assertTrue(result["ok"], result)
                    self.assertEqual(actions, list(range(20)))
                    if tracked:
                        row = ev.trial_record(job.parent, dict(execution_success=True), True)
                        self.assertEqual(row["action_calls"], 20)
                    choices = [
                        dict(
                            candidate=n,
                            complete=True,
                            success_rate=float(len(actions) == 20),
                            mean_progress_score=1,
                        )
                        for n in ("fix", "evo")
                    ]
                    winner = select_validation_winner(dict(candidates=choices), "fix", "evo")["winner"]
                    self.assertEqual(winner, "evo")
                    metrics[str(tracked)] = dict(
                        seconds=round(wall, 6),
                        winner=winner,
                        calls=len(actions),
                        evidence_bytes=sum(p.stat().st_size for p in root.rglob("*") if p.is_file()),
                    )
                finally:
                    worker.close()
        print("Sandbox observer CPU sample", json.dumps(metrics), file=sys.stderr)

    def test_pairs(self):
        cfg = ss.config("frozen")
        cfg.update(
            series=dict(
                condition="none",
                bundle_sha256=None,
                schema_version=1,
                series_id="a",
                run_id="b",
                suite="frozen-none",
                protocol="p",
            ),
            frozen_assets=ss.assets(cfg),
        )
        rows = [
            dict(ft.identity(cfg, t["task_id"], i), selected_attempt=True, result=dict(status="complete"))
            for t in cfg["selected_tasks"]
            for i in range(25, 49)
        ]
        baseline = audit.paired(cfg, rows)
        self.assertEqual(len(baseline), 720)
        all_trials = set(baseline.values())
        for bad in (rows[:-1], rows + [rows[0]], [dict(rows[0], pair_id="bad"), *rows[1:]]):
            with self.assertRaises(ValueError):
                audit.paired(cfg, bad)

        for condition in ("aspire", "ours"):
            cfg["series"].update(
                condition=condition, run_id=condition, suite="frozen-" + condition, bundle_sha256=condition
            )
            group = [
                dict(ft.identity(cfg, t["task_id"], i), selected_attempt=True, result=dict(status="complete"))
                for t in cfg["selected_tasks"]
                for i in cfg["seeds"]["evaluation"]
            ]
            pairs = audit.paired(cfg, group)
            self.assertEqual(pairs.keys(), baseline.keys())
            all_trials.update(pairs.values())
        self.assertEqual(len(all_trials), 2160)

    def exercise_frozen(self, root, protocol):
        from robolab.benchmark import frozen_skills as fs
        from scripts.capx import run_capx_qwen_pilot_parallel as pilot
        from scripts.benchmark import run_capx
        from types import SimpleNamespace
        import time

        self.enterContext(
            patch.object(
                sys, "path", [str(Path(__file__).resolve().parents[2] / "policies/cap-x"), *sys.path]
            )
        )
        from capx.llm.client import query_model

        def transport(**kw):
            system = kw["completion_contract"]["system_prompt"]
            prompts.append(system)
            req = ev.read(kw["response_path"].with_name("request.json"))
            if req["attempt"] == 1 and req["role"] == "code":
                payload = dict(idle_timeout=True, usage_unknown=True, terminal_reason="idle")
                ev.put(kw["response_path"], payload)
                return 1, payload
            payload = dict(result="FINISH", usage={}, usage_unknown=True, terminal_reason="completed")
            ev.put(kw["response_path"], payload)
            return 0, payload

        def simulation(model, job, *args, base_environment, **kwargs):
            tid, task, _, seed, out = job
            calls.append(seed)
            receipt = ev.read(base_environment["ROBOLAB_TRIAL_RECEIPT"])
            jobdir = Path(receipt["path"])
            env = dict(
                base_environment,
                CAPX_STAGE_STATUS=str(out / "stage-status.json"),
                CAPX_MODEL_ROOT=str(out / "model-requests"),
                BENCHMARK_MODEL_CONFIG=OFFLINE_MODEL,
            )
            start = time.time()
            self.assertEqual(receipt["trial_timeout_seconds"], 3600)
            self.assertEqual(env["CAPX_TRIAL_TIMEOUT_SECONDS"], "3600")
            self.assertEqual(env["ENSEMBLE_MODE"], "off")
            self.assertEqual(env["CAPX_IMAGE_MODE"], "direct")
            self.assertEqual(env["CAPX_FEEDBACK_CAMERAS"], ",".join(CAMERAS))
            status = dict(status="running", phase="trial", initialized_at=start, deadline=start + 3600)
            ev.put(out / "stage-status.json", status)
            instruction = c["frozen_assets"][tid]["instruction"]
            active = Skills(receipt, [], [], instruction)
            ev.put(jobdir / "reset.json", dict(seed=seed, scene=receipt["scene_sha256"]))
            with (
                patch.dict(os.environ, env, clear=True),
                patch.object(fs, "active", active),
                patch.object(fs, "round_number", 1),
                patch.object(mc, "run_model_agent", transport),
            ):
                args = SimpleNamespace(
                    server_url="https://example.invalid",
                    max_tokens=200,
                    temperature=1,
                    api_key=None,
                    model=model,
                    reasoning_effort="low",
                )
                messages = [dict(role="system", content="base"), dict(role="user", content="request")]
                with self.assertRaisesRegex(ValueError, "labeled head"):
                    query_model(args, messages)
                image = dict(
                    type="image_url",
                    image_url=dict(
                        url="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
                    ),
                )
                content = [dict(type="text", text="request")]
                messages[1]["content"] = content
                for name in CAMERAS:
                    content.extend([dict(type="text", text=f"Current RGB view from {name}."), image])
                content[-2], content[-4] = content[-4], content[-2]
                with self.assertRaisesRegex(ValueError, "labeled head"):
                    query_model(args, messages)
                content[-2], content[-4] = content[-4], content[-2]
                query_model(args, messages)
                for role in ("candidate", "synthesis", "visual"):
                    with self.assertRaisesRegex(ValueError, "only permits direct"):
                        query_model(args, messages, request_role=role)
            for p in out.glob("model-requests/*/request.json"):
                req = ev.read(p)
                self.assertEqual(req["deadline"], start + 3600)
                self.assertEqual(
                    (req["role"], req["image_count"], req["requested_temperature"]), ("code", 3, 1.0)
                )
            self.assertEqual(prompts[-1], prompts[-2])
            self.assertEqual(prompts[-1] == "base", kind == "none")
            self.assertEqual("Optional library:" in prompts[-1], kind != "none")
            self.assertEqual(len(list(out.glob("model-requests/*/request.json"))), 2)
            if seed == 26:
                ev.put(out / "stage-status.json", dict(status, status="timed_out", finished_at=start + 3600))
                return 124
            native = out.parent / model / out.name
            name = Path(task).stem
            trial = dict(instance_id=seed, task=name, task_completed=False, progress=dict(score=1.0))
            ev.put(
                native / "benchmark_results.json",
                dict(
                    architecture="capx",
                    model=model,
                    trial_count=1,
                    ensemble_mode="single_sample",
                    benchmark_seed=dict(seed_id=seed, seed_scene=ev.read(out / "series-job.json")["scene"]),
                    tasks={name: dict(trials=[trial])},
                ),
            )
            ev.put(
                native / "bounded_rounds.json",
                dict(attempts=1, rounds=[{}], max_rounds=10, trial_timeout_seconds=3600),
            )
            ev.put(out / "stage-status.json", dict(status, status="finished", finished_at=time.time()))
            return 0

        with patch.object(pilot, "_run_job", simulation), patch.dict(os.environ):
            pool_sample(root / "src", False)
            pool_sample(root / "acquired", True, root / "src")
            for pool, suite in (("src", "single"), ("acquired", "combo")):
                path = root / pool / "resolved.json"
                config = ev.read(path)
                config["ours_inputs"]["fix_source"] = str(root / suite)
                ev.put(path, config)
            pairs = []
            for kind in ("none", "aspire", "ours"):
                calls, prompts = [], []
                c = ss.config("frozen")
                c["selected_tasks"] = c["selected_tasks"][:1]
                assets = ss.assets(c)
                c["seeds"]["evaluation"] = [25, 26]
                c["runtime"].update(cuda_mps=False, workers_per_task=1, gpu_groups=[[1]])
                h = None
                if kind != "none":
                    bundle = root / "bundles" / kind
                    h = fb.build(
                        bundle,
                        kind,
                        root / "combo/aspire/skill-library/frozen" if kind == "aspire" else root / "acquired",
                        "example",
                    )
                    c.update(frozen_bundle=str(bundle))
                c.update(
                    series=dict(
                        condition=kind,
                        bundle_sha256=h,
                        schema_version=1,
                        series_id="example",
                        run_id=kind,
                        suite="frozen-" + kind,
                        protocol=ev.key(protocol),
                        display_chars=8192,
                    ),
                    frozen_assets=assets,
                )
                run = root / "frozen" / kind
                ev.put(run / "resolved.json", c)
                self.assertEqual(run_capx(c, run, False), 0)
                self.assertEqual(run_capx(c, run, True), 0)
                self.assertEqual(calls, [25, 26])
                stage_path = run / "capx" / c["selected_tasks"][0]["task_id"] / "seed_25/stage-status.json"
                stage = ev.read(stage_path)
                ev.put(stage_path, dict(stage, deadline=stage["initialized_at"] + 1800))
                with self.assertRaisesRegex(ValueError, "different trial budget"):
                    run_capx(c, run, True)
                ev.put(stage_path, stage)
                self.assertEqual(calls, [25, 26])
                ev.put(run / "run.json", dict(status="complete"))
                audit.seal(run)
                sealed = audit.verify(run)
                self.assertEqual(sealed["requests"], 4)
                self.assertTrue(all(r["usage"] is None for r in audit.usage(run, c)))
                pairs.append(set(sealed["pairs"]))
            self.assertEqual(pairs[0], pairs[1])
            self.assertEqual(pairs[0], pairs[2])

    def test_watchdog(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)
            ev.put(p / "stage-status.json", dict(status="initializing", phase="trial"))
            self.assertFalse(ft.timeout_proof(p, 3600))
            s = dict(status="running", phase="trial", initialized_at=1, deadline=3601)
            from scripts.capx.run_capx_qwen_pilot_parallel import _watchdog_stalled

            self.assertFalse(_watchdog_stalled(s, 3601))
            self.assertFalse(_watchdog_stalled(s, 3616))
            self.assertTrue(_watchdog_stalled(s, 3616.1))
            ev.put(p / "stage-status.json", dict(s, status="timed_out", finished_at=1801, deadline=1801))
            self.assertFalse(ft.timeout_proof(p, 3600))
            ev.put(p / "stage-status.json", s)
            self.assertFalse(ft.timeout_proof(p, 3600))
            ev.put(
                p / "infrastructure-failure.json",
                dict(
                    reason="trial watchdog expired before native process unwound", observed_at=3617, stage=s
                ),
            )
            self.assertTrue(ft.timeout_proof(p, 3600))

    def test_bridge(self):
        child = fixture()
        v = fb.identity(child)
        parent = fixture("context_preparer")
        parent.update(
            code=f"import tool_{v}\ndef run(inputs): return tool_{v}.run(inputs)", public_dependencies=[v]
        )
        p = fb.identity(parent)
        impl = {p: parent, v: child}
        data = fb.export_tools({k: dict(locked=False, card={}) for k in impl}, impl.__getitem__, {})
        _, bridge_data, _ = fb.applicable(dict(kind="ours", **data), [])
        events = []
        with patch.dict(sys.modules), patch.object(sys, "meta_path", sys.meta_path[:]):
            call = bridge(bridge_data, dict(obs={"x": 4}), Trace("/fake", None), events.append)
            self.assertEqual(call(v, {"x": 1}), 2)
            self.assertEqual(call(p), 5)
            self.assertEqual(len(events), 6)
            with self.assertRaises(KeyError):
                call("not-known")
        parent["code"] = "changed"
        with self.assertRaises(ValueError):
            fb.export_tools({p: dict(locked=False, card={})}, impl.__getitem__, {})

    def test_sandbox(self):
        from robolab.benchmark.policy_execution import PolicyProcess
        from robolab.benchmark import frozen_skills
        from types import SimpleNamespace

        with TemporaryDirectory(dir=Path.home()) as tmp:
            root = Path(tmp)
            job = ev.begin_trial(root, dict(trial_id="a", attempt_id="1"))
            impl = fixture("context_preparer")
            v = fb.identity(impl)
            data = fb.export_tools({v: dict(locked=False, card={})}, lambda _: impl, {})
            _, bridge_data, _ = fb.applicable(dict(kind="ours", **data), [])
            with (
                patch.dict(os.environ, ROBOLAB_TRIAL_RECEIPT=str(job), ROBOLAB_ACTOR_ROOTS_DIR=tmp),
                patch.object(frozen_skills, "active", SimpleNamespace(bridge=bridge_data)),
            ):
                calls = []
                worker = PolicyProcess(None, None, task_tmp=None)
                try:

                    def execute(code, stop=False):
                        result = worker.execute(
                            code,
                            {"x": 4},
                            {},
                            {"action": calls.append},
                            lambda: None,
                            {},
                            task_completed=lambda: stop,
                        )
                        self.assertTrue(result["ok"], result)

                    execute(
                        "def f(flag):\n    if flag:\n        action(1)\n    else:\n        action(2)\nf(True)"
                    )
                    execute(f'assert call_skill("{v}")==5\nf(False)', True)
                    self.assertEqual(calls, [1, 2])
                    blocks = list(ev.read(job.parent / "execution-hits.json")["blocks"].values())
                    self.assertFalse(
                        any(
                            a <= 5 <= b for a, b in next(iter(blocks[0]["locations"].values()))["line_ranges"]
                        )
                    )
                    self.assertEqual(blocks[1]["status"], "terminal")
                finally:
                    worker.close()

    def test_continuous_trial(self):
        import types
        from robolab.benchmark.policy_execution import PolicyProcess
        from robolab.benchmark import frozen_skills

        src = Path(__file__).resolve().parents[2] / "policies/cap-x"
        # Match the Lift2 adapter's minimal simulator imports without launching Kit.
        self.enterContext(patch.dict(sys.modules))
        self.enterContext(patch.object(sys, "path", [str(src), *sys.path]))
        for name in ("capx.envs.simulators", "capx.integrations"):
            mod = types.ModuleType(name)
            mod.__path__ = [str(src.joinpath(*name.split(".")))]
            sys.modules.setdefault(name, mod)
        from robolab.benchmark.unified import capx_trial_environment

        self.enterContext(patch.dict(os.environ, capx_trial_environment(ss.config("frozen")["capx"])))
        os.environ.pop("CAPX_REPLAY_SOURCE", None)
        from capx.envs import bounded_trial as b, runner

        import base64
        import io
        import numpy as np
        from PIL import Image
        from robolab.benchmark.codex_runtime import completion_input

        prompt = [
            dict(role="system", content="base"),
            dict(role="user", content=[dict(type="text", text="move")]),
        ]

        def transport(**kw):
            req = ev.read(kw["response_path"].with_name("request.json"))
            content = completion_input(kw["completion_contract"])
            images = [item for item in content if item["type"] != "text"]
            calls.append((req["round"], req["role"], len(images)))
            self.assertEqual(len(images), 3)
            self.assertEqual(req["feedback_cameras"], CAMERAS)
            for idx, name in enumerate(CAMERAS):
                self.assertEqual(content[-6 + idx * 2]["text"], f"Current RGB view from {name}.")
                self.assertEqual(images[idx]["type"], "image")
                raw = base64.b64decode(images[idx]["url"].split(",", 1)[1])
                with Image.open(io.BytesIO(raw)) as frame:
                    np.testing.assert_array_equal(np.asarray(frame), env.rgb(name))
            reply = (
                first
                if req["round"] == 1
                else "REGENERATE\n```python\nassert get_position()==1\nstep_again()\n```"
            )
            payload = dict(result=reply, usage={}, usage_unknown=True, terminal_reason="completed")
            ev.put(kw["response_path"], payload)
            return 0, payload

        class Env:
            low_level_env = types.SimpleNamespace()
            resets = 0

            def reset(self, **kwargs):
                self.resets += 1
                self.position = 0
                return self.observe(), dict(
                    instance_id=seed, benchmark_seed_id=seed, benchmark_seed_scene=scene
                )

            def observe(self):
                return dict(
                    full_prompt=prompt, **{name: {"images": {"rgb": self.rgb(name)}} for name in CAMERAS}
                )

            def rgb(self, name):
                return np.full((120, 160, 3), self.position * 10 + CAMERAS.index(name), dtype=np.uint8)

            def render(self):
                raise AssertionError("Camera feedback must reuse the current observation")

            def step(self, code):
                result = worker.execute(
                    code,
                    {},
                    {},
                    dict(
                        move_hand=lambda x: setattr(self, "position", x), get_position=lambda: self.position
                    ),
                    lambda: None,
                    {},
                )
                if not result["ok"]:
                    raise AssertionError(result)
                done = self.position == 2
                return (
                    self.observe(),
                    float(done),
                    done,
                    False,
                    dict(task_completed=done, sandbox_rc=0, stdout="", stderr=""),
                )

        args = types.SimpleNamespace(
            model="deepseek-flash",
            server_url="https://example.invalid",
            api_key=None,
            use_legacy_multi_turn_decision_prompt=False,
            visual_differencing_model="deepseek-flash",
            visual_differencing_model_server_url="local",
            visual_differencing_model_api_key="",
            max_tokens=100,
            temperature=1,
            reasoning_effort="low",
            debug=False,
        )
        first = "\x60\x60\x60python\n\nassert 'step_again' not in globals() and get_position()==0\ndef step_again():\n    move_hand(get_position()+1)\nstep_again()\n\x60\x60\x60"
        with (
            TemporaryDirectory(dir=Path.home()) as tmp,
            patch.dict(
                os.environ,
                ROBOLAB_ACTOR_ROOTS_DIR=tmp,
                CAPX_AGENT_PROVIDER="codex_cli",
                BENCHMARK_MODEL_CONFIG=OFFLINE_MODEL,
            ),
            patch.object(b.native, "VLM_MODELS", [args.model]),
            patch.object(mc, "run_model_agent", transport),
        ):
            for seed in (25, 26):
                root = Path(tmp) / str(seed)
                scene = root / "scene"
                ev.atomic(scene, str(seed))
                marker = ev.begin_trial(
                    root,
                    dict(
                        phase="frozen",
                        trial_timeout_seconds=3600,
                        trial_id=str(seed),
                        attempt_id="1",
                        scene_sha256=ev.digest(scene),
                        seed=seed,
                        condition="none",
                        display_chars=8192,
                    ),
                )
                os.environ["ROBOLAB_TRIAL_RECEIPT"] = str(marker)
                worker = PolicyProcess(None, None, task_tmp=None)
                try:
                    env = Env()
                    with patch.object(frozen_skills, "active", Skills(ev.read(marker), [], [], "example")):
                        os.environ["CAPX_STAGE_STATUS"] = str(root / "stage-status.json")
                        calls = []
                        os.environ["CAPX_MODEL_ROOT"] = str(root / "model-requests")
                        config = dict(
                            output_dir=str(root / "native"),
                            record_video=False,
                            use_visual_feedback=True,
                            feedback_cameras=CAMERAS,
                            use_img_differencing=False,
                            use_parallel_ensemble=False,
                            use_multimodel=False,
                        )
                        summary = runner._run_trial_with_retries(
                            env, 1, args, config, "{executed_code} {console_stdout} {console_stderr}"
                        )
                        self.assertEqual(calls, [(1, "code", 3), (2, "code", 3)])
                    self.assertEqual(
                        (summary.num_code_blocks, summary.task_completed, env.resets), (2, True, 1)
                    )
                    stage = ev.read(root / "stage-status.json")
                    self.assertEqual(stage["status"], "finished")
                    self.assertAlmostEqual(stage["deadline"] - stage["initialized_at"], 3600, delta=0.1)
                    self.assertEqual(
                        ev.read(root / "native/bounded_rounds.json")["trial_timeout_seconds"], 3600
                    )
                    blocks = list(ev.read(marker.parent / "execution-hits.json")["blocks"].values())
                    self.assertEqual(blocks[0]["raw_first_line"], 3)
                    self.assertTrue(any("<program-1-" in name for name in blocks[1]["locations"]))
                finally:
                    worker.close()

    def test_controller(self):
        from robolab.benchmark.aspire_execution import ResidentReplayExecutor
        from types import SimpleNamespace

        class Actor:
            def __init__(self, cfg, root, workspace, role):
                self.root = root
                self.w = workspace
                self.turn = 0
                self.role = role

            def run(self, stage, templates, facts):
                self.turn += 1
                turn = self.root / f"turn_{self.turn:03}"
                if self.role != "coordinator":
                    ev.put(turn / "input-manifest.json", self.prepare_inputs())
                if stage == "initial":
                    assert "Test text" not in (self.w / "inputs/skills/grasp.md").read_text()
                    (self.w / facts["output"]).write_text("RESULT=True\n")
                elif stage.startswith("iter_"):
                    for k in ["A", "B"]:
                        ev.atomic(self.w / facts["directory"] / f"candidate_{k}/code.py", "RESULT=False\n")
                elif stage == "final_diagnosis":
                    (self.w / "outputs/development-findings.md").write_text('{"findings":[]}')
                elif stage.startswith("promotion"):
                    with (self.w / "working/grasp.md").open("a") as f:
                        f.write("\n## Sample\nTest text\n")
                ev.put(turn / "response.json", dict(result=stage))
                return dict(result=stage)

        def simulation(worker, cmd, **kw):
            def arg(k):
                return cmd[cmd.index(k) + 1]

            out = Path(arg("--output-dir")).parent / "oracle/run"
            seed = int(arg("--instance-ids"))
            code = Path(arg("--replay-code"))
            receipt = Path(ev.read(out.parents[1] / "private-job.json")["path"])
            block = ev.start_block(receipt, code.read_text())
            trace = Trace("/unused", None)
            sys.settrace(trace.trace)
            try:
                exec(
                    compile(code.read_text(), block, "exec"), dict(get_env_observation=lambda *a, **kw: None)
                )
            finally:
                sys.settrace(None)
            ev.hits(receipt, block, dict(hits=trace.drain()), "complete")
            trial = dict(
                instance_id=seed,
                executed_code_sha256=ev.digest(code),
                execution_success=True,
                task_completed=True,
                progress=dict(score=1),
            )
            native = dict(tasks=dict(sample=dict(trials=[trial])))
            ev.put(
                out / "benchmark_results.json",
                dict(architectures=dict(aspire=dict(protocols={arg("--protocol"): native}))),
            )
            return SimpleNamespace(returncode=0)

        with TemporaryDirectory() as tmp, patch.object(ResidentReplayExecutor, "run", simulation):
            protocol = dict(template=ev.template()[1])
            ev.put(
                Path(tmp) / "series.json",
                dict(series_id="example", protocol=protocol, sha256=ev.key(protocol)),
            )
            for suite in ("single", "combo"):
                root = Path(tmp) / suite
                c = ss.config(suite)
                c["selected_tasks"] = c["selected_tasks"][:1]
                c["runtime"]["gpu_groups"] = [[0]]
                blank = ev.version(ev.template()[1])
                c["series"] = dict(
                    schema_version=1,
                    series_id="example",
                    run_id=suite,
                    protocol=ev.key(protocol),
                    suite=suite,
                    condition=None,
                    origin=blank,
                    template=blank,
                )
                if suite == "combo":
                    source = root.parent / "single/aspire/skill-library/frozen"
                    c.update(evo_skill_library=str(source))
                    c["series"]["origin"] = ev.version(ev.snapshot(source))
                ev.put(root / "resolved.json", c)
                run = AspireCampaign(c, root / "aspire", actor_type=Actor)
                self.assertEqual(run.run(), 0, ev.read(run.root / "state.json"))
                ev.put(root / "run.json", dict(status="complete"))
                audit.seal(root)
                sealed = audit.verify(root)
                self.assertEqual(sealed["attempts"], 73)
                self.assertEqual(AspireCampaign(c, run.root, actor_type=Actor).run(), 0)
                audit.verify(root)
                if suite == "combo":
                    from scripts.aspire.run_fix_continuation import AspireFixContinuation

                    continued = AspireFixContinuation(
                        c, root.parent / "continued/aspire", source=root, actor_type=Actor
                    )
                    self.assertEqual(ev.files(continued.skills), ev.template()[1])
                    continued.ensure_evo_origin()
                    self.assertEqual(ev.files(continued.skills), ev.files(source))
            self.exercise_frozen(Path(tmp), protocol)
            self.assertTrue(
                ev.read(Path(tmp) / "bundles/ours-source.json")["private"]["acquisition_mismatch"]
            )
            self.assertEqual(len(audit.collect_pairs(Path(tmp), "all")), 2)
            self.assertEqual(len(audit.collect_pairs(Path(tmp), "aspire")), 2)
            with self.assertRaisesRegex(ValueError, "Expected 720"):
                audit.audit(Path(tmp), "all")

    def test_recover_promotion(self):
        from robolab.benchmark.aspire import promotion

        class Actor:
            def __init__(self, c, r, w, role):
                self.w = w

            def run(self, stage, templates, facts):
                calls.append(stage)
                with (self.w / "working/grasp.md").open("a") as f:
                    f.write("\n## Entry " + stage + "\nline\n")
                return dict(result='{"changes":[]}')

        with TemporaryDirectory() as tmp:
            calls = []
            c = ss.config("single")
            c["selected_tasks"] = c["selected_tasks"][:2]
            blank = ev.version(ev.template()[1])
            c["series"] = dict(
                schema_version=1, series_id="sample", run_id="a", suite="single", origin=blank, template=blank
            )
            root = Path(tmp) / "aspire"
            run = AspireCampaign(c, root, actor_type=Actor)
            run.ensure_evo_origin()
            a, b = c["selected_tasks"]
            for t in (a, b):
                w = run.workspace(t, "evo")
                ev.put(w.parent / "turn_001/input-manifest.json", run.refresh_inputs(t, w))
                d = root / "tasks" / t["task_id"] / "evo"
                ev.put(d / "actor-summary.json", dict(result="sample"))
                ev.atomic(d / "evosearch_best_code.py", "x=1\n")
            for t, method in [(b, "finish_promotion"), (a, "publish_library")]:
                final = root / "tasks" / t["task_id"] / "evo/evosearch_best_code.py"
                with patch.object(promotion, method, side_effect=InterruptedError()):
                    with self.assertRaises(InterruptedError):
                        run.promote(t, "sample", final)
                run = AspireCampaign(c, root, actor_type=Actor)
                run.promote(t, "sample", final)
            self.assertEqual(len(calls), 2)
            self.assertEqual(len(promotion.read_ledger(root, "lift2")), 2)
            for t in (a, b):
                self.assertEqual(run.refresh_inputs(t, run.workspace(t, "evo"))["skill_version"], blank)
            self.assertEqual(len(ev.sections(run.skills)), 2)

    def test_sections(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.md"
            path.write_text("# A\n## B\n|a|b|\n|---|---|\n|one|x|\n|two|x|\n")
            before = ev.sections(path.parent)
            self.assertEqual(len(before), 2)
            path.write_text(path.read_text().replace("two|x", "two|y"))
            ids = {k: ev.key(k) for k in before}
            current, delta = ev.changes(
                before, ev.sections(path.parent), dict(promotion_id="x", no_op=False), ids, []
            )
            self.assertEqual(ids, current)
            self.assertEqual(len(delta), 1)
            _, noop = ev.changes(before, before, dict(promotion_id="y", no_op=True), ids, [])
            self.assertEqual(noop[0]["status"], "no_op")
            path.write_text("# A\n## Revised\ncombined\n")
            after = ev.sections(path.parent)
            new = next(iter(after))
            for parents in (list(before), [next(iter(before))], ["unknown"]):
                index, delta = ev.changes(
                    before,
                    after,
                    dict(promotion_id="z", no_op=False),
                    ids,
                    [dict(before=parents, after=[new], refs=["f1"])],
                )
                added = next(row for row in delta if row["after_ref"])
                self.assertEqual(len([r for r in delta if r["status"] == "deleted"]), 2)
                if parents == ["unknown"]:
                    self.assertEqual(added["status"], "unresolved")
                else:
                    self.assertEqual(len(added["parent_refs"]), len(parents))
                    if len(parents) == 1:
                        self.assertEqual(index[new], ids[parents[0]])

    def test_eligibility(self):
        impl = fixture()
        impl["public_dependencies"] = ["required"]
        v = fb.identity(impl)
        data = fb.export_tools({v: dict(locked=False, card={})}, lambda _: impl, {"required": "move_hand"})
        entries, bridge_data, excluded = fb.applicable(dict(kind="ours", **data), [])
        self.assertEqual(entries, {})
        self.assertEqual(bridge_data["registry"]["tools"], {})
        self.assertEqual(excluded[v], ["required"])
        with self.assertRaises((ValueError, KeyError)):
            fb.export_tools({v: dict(locked=False, card={})}, lambda _: impl, {})
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            ev.put(path / "bundle.json", dict(kind="ours", schema_version=1, **data))
            (path / "bundle.json").chmod(0o444)
            for kind, hash_ in (("aspire", ev.key(ev.read(path / "bundle.json"))), ("ours", "bad")):
                with self.assertRaises(ValueError):
                    fb.load_bundle(path, kind, hash_)


def run_samples():
    # Keep preflight independent of a real campaign, simulator or model.
    import contextlib
    import io

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(SeriesChecks)
    with contextlib.redirect_stdout(io.StringIO()):
        result = unittest.TextTestRunner(stream=sys.stderr).run(suite)
    if not result.wasSuccessful():
        raise RuntimeError("Offline series regression failed")


if __name__ == "__main__":
    unittest.main()

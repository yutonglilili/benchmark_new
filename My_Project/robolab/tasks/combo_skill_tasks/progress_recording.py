"""Observer-only, durable combo milestones; never supplied to the policy.

The success predicate calls this on every control step, independently of the
optional legacy Subtask recorder. Sparse changes flush immediately; snapshots
heartbeat at most once a second and at CAP-X round boundaries.
"""
import ast
import hashlib
import json
import logging
import os
from pathlib import Path
import tempfile
import time
import weakref

from robolab.tasks.benchmark_geometry import RULESET

_LOG = logging.getLogger(__name__)
_ACTIVE_RECORDER = None
_CONTEXT = {}
_DIRECTORY = None


def configure_progress(directory, **context):
    global _DIRECTORY
    directory = Path(directory)
    if directory != _DIRECTORY:
        recorder = _ACTIVE_RECORDER() if _ACTIVE_RECORDER is not None else None
        if recorder is not None:
            recorder.flush()
            recorder.directory = directory
            recorder.envs.clear()
            recorder.episodes.clear()
            recorder.pending_events.clear()
            recorder.last_flush = float('-inf')
            recorder.run_id = f'{os.getpid()}-{time.time_ns()}'
            recorder.sequence = 0
    _DIRECTORY = directory
    _CONTEXT.clear()
    _CONTEXT.update(context)


def flush_progress(**context):
    _CONTEXT.update(context)
    recorder = _ACTIVE_RECORDER() if _ACTIVE_RECORDER is not None else None
    if recorder is not None:
        recorder.flush()


def make_observer(task, stages, score_stages=None, *, cumulative=False):
    if os.environ.get('ROBOLAB_COMBO_PROGRESS', '1') == '0':
        return None
    directory = _DIRECTORY or os.environ.get('ROBOLAB_COMBO_PROGRESS_DIR')
    if not directory and os.environ.get('CAPX_STAGE_STATUS'):
        directory = Path(os.environ['CAPX_STAGE_STATUS']).parent
    directory = directory or os.environ.get('OUTPUT_DIR')
    return ProgressRecorder(directory, task, stages, score_stages=score_stages, cumulative=cumulative) if directory else None


COMBO_RULESET = "combo-weighted-2026-12-21"


def milestone_score(stages, rows):
    weights = [stage["weight"] for stage in stages.values()]
    if any(type(w) is not int or w <= 0 for w in weights) or sum(weights) != 100:
        raise ValueError("Combo weights must be positive integers adding up to 100")
    return sum(spec["weight"] for name, spec in stages.items() if rows[name]["completed"]) / 100


def combo_result(stages, env, success):
    rows = env["stages"]
    if (env["env_id"] != 0 or env["scored_stages"] != list(stages)
            or set(rows) != set(stages) or env["total"] != len(stages)
            or env["completed"] != sum(bool(row["completed"]) for row in rows.values())
            or env["score"] != milestone_score(stages, rows)
            or env["task_success"] != success or (success and env["score"] != 1.)):
        raise RuntimeError("Combo progress differs from the simulator result")
    return dict(score=env["score"], completed=env["completed"], total=len(stages),
                ruleset=COMBO_RULESET, scored_stages=list(stages),
                stages={k: dict(completed=rows[k]["completed"], current=rows[k]["current"],
                                weight=v["weight"]) for k, v in stages.items()})


def read_combo_result(snapshot, task_file, task_name, trial):
    expected = next(ast.literal_eval(n.value) for n in ast.parse(Path(task_file).read_text()).body
                    if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) == "STAGES")
    if (snapshot["ruleset"] != COMBO_RULESET or snapshot["stage_definitions"] != expected
            or snapshot["task"].casefold() != task_name.casefold()
            or str(snapshot["seed"]) != str(trial["instance_id"])):
        raise RuntimeError("Combo progress does not match the selected task, seed or stage definitions")
    env, = snapshot["environments"]
    return combo_result(expected, env, trial["task_completed"])


def active_combo_result(success):
    recorder = _ACTIVE_RECORDER() if _ACTIVE_RECORDER else None
    if recorder is not None and recorder.cumulative and recorder.envs:
        return combo_result(recorder.stages, recorder.envs[0], success)
    return None


def progress_fractions(stages, scored, rows):
    """Weighted historical and live credit. Legacy stages have unit weight."""
    weights = {name: stages[name].get("weight", 1) for name in scored}
    if not weights or any(type(w) is not int or w <= 0 for w in weights.values()):
        raise ValueError("Scored stages require positive integer weights")
    reached = [n for n in scored if rows[n]["completed"]]
    live = [n for n in reached if not stages[n].get("final") or rows[n]["current"]]
    total = sum(weights.values())
    return (round(sum(weights[n] for n in reached) / total, 2),
            round(sum(weights[n] for n in live) / total, 2))


class ProgressRecorder:
    def __init__(self, directory, task, stages, interval=1.0, *, score_stages=None, cumulative=False):
        global _ACTIVE_RECORDER
        self.directory = Path(directory)
        self.task = task
        self.stages = stages
        self.stage_sha256 = hashlib.sha256(json.dumps(stages, sort_keys=True).encode()).hexdigest()
        self.score_stages = tuple(stages if score_stages is None else score_stages)
        if (not self.score_stages or len(set(self.score_stages)) != len(self.score_stages)
                or not set(self.score_stages) <= set(stages)):
            raise ValueError('Scored stages must be distinct defined task stages')
        self.cumulative = cumulative
        if cumulative and self.score_stages != tuple(stages):
            raise ValueError("Every combo milestone must have a weight")
        self.interval = interval
        self.envs = {}
        self.episodes = {}
        self.last_flush = float('-inf')
        self.pending_events = []
        self.run_id = f'{os.getpid()}-{time.time_ns()}'
        self.sequence = 0
        self.last_error = None
        _ACTIVE_RECORDER = weakref.ref(self)

    def _event(self, kind, **values):
        self.sequence += 1
        self.pending_events.append(dict(event=kind, sequence=self.sequence,
            run_id=self.run_id, task=self.task, timestamp=time.time(),
            context=dict(_CONTEXT), **values))

    def reset(self, ids):
        ids = ids.tolist() if hasattr(ids, 'tolist') else list(ids)
        for eid in ids:
            self.episodes[eid] = self.episodes.get(eid, 0) + 1
            self.envs.pop(eid, None)
            self._event('reset', env_id=eid, episode=self.episodes[eid])
        self.flush()

    def observe(self, names, current, done, final, tick, dependencies, guards):
        import torch
        # A single synchronization for all environments and progress fields.
        guards = guards or {}
        columns = [current, done, final[:, None], *(v[:, None] for v in guards.values()), tick[:, None]]
        packed = torch.cat(columns, dim=1).detach().cpu()
        flags = packed[:, :-1].bool()
        width = len(names)
        current, done = flags[:, :width].tolist(), flags[:, width:2*width].tolist()
        final, tick = flags[:, 2*width].tolist(), packed[:, -1].tolist()
        guard_values = {n: flags[:, 2*width+1+i].tolist() for i, n in enumerate(guards)}
        changed = False
        for eid, step in enumerate(tick):
            previous = self.envs.get(eid)
            if (previous is not None and previous['step'] == step
                    and previous['task_success'] == final[eid]
                    and all(previous['stages'][name]['current'] == current[eid][i]
                            and previous['stages'][name]['completed'] == done[eid][i]
                            for i, name in enumerate(names))):
                continue
            rows = {}
            for i, name in enumerate(names):
                old = previous['stages'].get(name, {}) if previous else {}
                missing = [dep for dep in dependencies.get(name, ()) if not done[eid][names.index(dep)]]
                guard = guard_values.get(name, [True] * len(tick))[eid]
                first = old.get('first_completed_step')
                first_time = old.get('first_completed_at')
                if done[eid][i] and first is None:
                    first, first_time = step, time.time()
                    self._event('milestone_completed', env_id=eid, episode=self.episodes.get(eid, 0),
                                step=step, stage=name, inferred=not current[eid][i])
                    changed = True
                rows[name] = dict(completed=done[eid][i], current=current[eid][i],
                    first_completed_step=first, first_completed_at=first_time,
                    missing_dependencies=missing, proximity_satisfied=guard,
                    eligible_next_step=not done[eid][i] and guard and
                    (not missing or (not self.stages[name].get('requires') and self.stages[name]['kind'] != 'close')))
                if previous and old.get('current') != current[eid][i]:
                    self._event('condition_changed', env_id=eid, episode=self.episodes.get(eid, 0),
                                step=step, stage=name, current=current[eid][i])
                    changed = True
            completed = sum(bool(rows[name]['completed']) for name in self.score_stages)
            if self.cumulative:
                metrics = dict(score=milestone_score(self.stages, rows))
            else:
                fraction, score = progress_fractions(self.stages, self.score_stages, rows)
                live = sum(bool(rows[n]['completed']) and
                           (not self.stages[n].get('final') or bool(rows[n]['current']))
                           for n in self.score_stages)
                metrics = dict(score=score, fraction=fraction, terminal_completed=live)
            self.envs[eid] = dict(env_id=eid, episode=self.episodes.get(eid, 0), step=step,
                observed_at=time.time(), completed=completed, total=len(self.score_stages), **metrics,
                scored_stages=list(self.score_stages),
                task_success=final[eid], stages=rows)
            if previous is None or previous['score'] != self.envs[eid]['score']:
                changed = True
            if previous is None or previous['task_success'] != final[eid]:
                self._event('success_changed', env_id=eid, episode=self.episodes.get(eid, 0),
                            step=step, task_success=final[eid])
                changed = True
        if changed or time.monotonic() - self.last_flush >= self.interval:
            self.flush()

    def flush(self):
        if not self.envs and not self.pending_events:
            return
        temporary = None
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            # Never replace event history when a new process resumes/replays.
            if self.pending_events:
                with (self.directory / 'subtask_events.jsonl').open('a') as stream:
                    stream.write(''.join(json.dumps(e) + '\n' for e in self.pending_events))
                    stream.flush()
                self.pending_events.clear()
            payload = dict(schema_version=2 if self.cumulative else 1,
                ruleset=COMBO_RULESET if self.cumulative else RULESET, task=self.task, run_id=self.run_id,
                seed=_CONTEXT.get('seed', os.environ.get('SEED_ID')), updated_at=time.time(),
                context=dict(_CONTEXT), stage_definitions=self.stages,
                stage_sha256=self.stage_sha256,
                environments=list(self.envs.values()))
            with tempfile.NamedTemporaryFile(mode='w', dir=self.directory, delete=False,
                                             prefix='.subtask_progress-') as stream:
                temporary = Path(stream.name)
                json.dump(payload, stream, indent=2)
            temporary.replace(self.directory / 'subtask_progress.json')
            self.last_flush = time.monotonic()
            self.last_error = None
        except OSError as exc:
            # Recording must not turn an otherwise valid action into a failure.
            if self.last_error != str(exc):
                _LOG.warning('Combo progress recording failed: %s', exc)
            self.last_error = str(exc)
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass

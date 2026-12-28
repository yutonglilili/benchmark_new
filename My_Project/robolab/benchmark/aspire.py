"""ASPIRE method: stage prompts, independent Fix, Evo search and skill promotion.

Execution, workspace tools and model transport have their own owners. This module
never repairs model formatting or implements a second agent/retry loop.
"""
from __future__ import annotations
import concurrent.futures
import json
import os
from pathlib import Path
import queue
from robolab.benchmark import skill_evidence as evidence
import shutil
import socketserver
import threading
import time

from robolab.benchmark.aspire_execution import ROOT, TrialExecutor, digest, write_json, freeze, development_succeeded
from robolab.benchmark.cuda_mps import (quarantined_mps_gpus, recover_quarantined_mps,
    MpsResourceUnavailable, MpsClientTerminationError)
from robolab.benchmark.aspire_workspace import prepare_task_agent_workspace, publish_development_evidence, bind_skill_version
from robolab.benchmark.aspire_reports import usage_report
from robolab.benchmark.evaluation_selection import evaluate_frozen_policies, policy_rank
from robolab.benchmark.unified import worker_gpu_ids, source_manifest_sha256
from policies.ASPIRE.aspire.sim.scripts.lift2 import record_skill_promotion as promotion

PROMPTS = ROOT / 'policies/ASPIRE/aspire/sim/.claude/lift2'


def supply_program(source: Path, destination: Path, workspace: Path) -> None:
    """Expose an evaluated program and its original dependencies to the Actor."""
    shutil.copyfile(source, destination)
    origin = source.with_name(source.name + '.context.json')
    if origin.exists():
        shutil.copyfile(origin, destination.with_name(destination.name + '.context.json'))
        from robolab.benchmark.readonly_evidence import register_public_files
        context = json.loads(origin.read_text())
        register_public_files(workspace, [Path(context['working_directory'])])
    else:
        destination.with_name(destination.name + '.context.json').unlink(missing_ok=True)


def evo_generation_count(task_root: Path) -> int:
    state = task_root / 'evo/search-state.json'
    if not state.exists():
        return 5  # Completed historical runs used five generations.
    count = json.loads(state.read_text())['completed_generations']
    if type(count) is not int or not 1 <= count <= 5:
        raise ValueError('Invalid completed Evo generation count')
    return count


def evo_parents(generations: list[dict]) -> list[dict]:
    """Upstream Step 6 selects survivors from the just-evaluated generation."""
    if not generations:
        return []
    return sorted(generations[-1]['candidates'], key=policy_rank, reverse=True)[:3]


def select_evo(generations: list[dict], fix_code: Path, *, successful_candidate: dict | None = None,
               use_best_completed: bool = False) -> tuple[Path, dict]:
    # Upstream Step 7a compares across generations, then submits the final
    # leaderboard winner or falls back to the original Fix.
    final = generations[-1]['candidates']
    eligible = [r for r in final if r['mean_progress_score'] is not None]
    if not eligible:
        raise RuntimeError('Final generation has no evaluated candidate results')
    chosen = max(eligible, key=policy_rank)
    history = [r for generation in generations for r in generation['candidates'] if r['mean_progress_score'] is not None]
    best = max(history, key=policy_rank)
    baseline = max((r for r in history if r['candidate'] == 'candidate_A'), key=policy_rank, default=None)
    use_evo = baseline is not None and policy_rank(best) > policy_rank(baseline)
    if use_best_completed:
        completed = [row for row in history if row.get('complete') is True and not row.get('missing_seeds')]
        if not completed:
            raise RuntimeError('No completely evaluated Evo candidate before model timeout')
        chosen, use_evo = max(completed, key=policy_rank), True
        best = chosen
        baseline = max((row for row in completed if row['candidate'] == 'candidate_A'), key=policy_rank, default=None)
    if successful_candidate is not None:
        # A later candidate_A can itself be evolved. The historical A gate
        # must not throw away a measured all-development-success solution.
        chosen, use_evo = successful_candidate, True
    selected = Path(chosen['code_path']) if use_evo else fix_code
    return selected, {'selected_from': ('development_all_success' if successful_candidate is not None
        else 'best_completed_before_timeout' if use_best_completed
        else 'final_generation' if use_evo else 'fix_baseline'),
        'selection_stage': 'development_before_heldout',
        'selection_rule': ('Freeze a candidate completing every development seed.' if successful_candidate is not None else
            'Use the best completely evaluated candidate before model-stage timeout, then compare with Fix on validation.' if use_best_completed else
            'Use the final-generation leader if the best historical score exceeds the best candidate_A score. Compare task success rate first, then mean progress. Otherwise use Fix.'),
        'selected_code_sha256': digest(selected), 'fix_code_sha256': digest(fix_code),
        'selected_code_is_fix': selected.read_bytes() == fix_code.read_bytes(),
        'final_candidate': chosen['candidate'], 'final_candidate_rate': chosen['success_rate'],
        'final_candidate_progress_score': chosen['mean_progress_score'],
        'cross_generation_best_rate': best['success_rate'],
        'cross_generation_best_progress_score': best['mean_progress_score'],
        'comparison_baseline_rate': baseline['success_rate'] if baseline else None,
        'comparison_baseline_progress_score': baseline['mean_progress_score'] if baseline else None,
        'comparison_baseline_source': 'max_candidate_A_across_all_generations',
        'candidate_A_is_verbatim_fix': all(r['code_sha256'] == digest(fix_code)
            for r in history if r['candidate'] == 'candidate_A'), 'selected_code': str(selected)}




class StageBudgetExhausted(RuntimeError):
    def __init__(self, stage: str, payload: dict):
        self.stage, self.payload = stage, payload
        super().__init__(f"{stage}: stage_time_exhausted: {payload.get('result', '')}")


class TaskActor:
    """ASPIRE chooses the current prompt; the Agent runtime owns session history."""
    def __init__(self, config: dict, root: Path, workspace: Path, role: str):
        from robolab.benchmark.agent_session import AgentSession
        # AgentSession records the exact prompt of every executed turn. A second
        # cached template tree would silently ignore source repairs on resume.
        self.prompts = PROMPTS
        self.session = AgentSession(config['model'], root, workspace, role=role)
        self.cancelled = None
        self.prepare_inputs = None
        self.development_seeds = list(config.get('seeds', {}).get('development', []))

    def run(self, stage: str, templates: list[str], facts: dict) -> dict:
        from robolab.benchmark.workspace_tools import scratch_directory
        prompt = '\n\n'.join((self.prompts / name).read_text() for name in templates)
        instructions = ((self.prompts / 'agent-rules.md').read_text()
                        if 'skill-promotion.md' not in templates else None)
        bindings = {'scratch_directory': str(scratch_directory(self.session.workspace)),
                    'development_seeds': self.development_seeds, **facts}
        prompt += '\n\nCurrent stage: ' + stage + '\nTask bindings and available evidence:\n' + json.dumps(bindings, ensure_ascii=False, indent=2)
        payload = self.session.run(stage, prompt, cancel_event=self.cancelled,
                                   workspace_instructions=instructions,
                                   request_policy=self.request_policy(stage, facts), prepare_inputs=self.prepare_inputs)
        if payload.get('is_error'):
            if payload.get('terminal_reason') == 'stage_time_exhausted':
                raise StageBudgetExhausted(stage, payload)
            # A file left by an interrupted/failed turn is not a submission.
            # Only the runtime's accepted delivery may be frozen or evaluated.
            raise RuntimeError(f"{stage}: {payload.get('terminal_reason', 'agent_failed')}: "
                               f"{payload.get('result', '')}")
        return payload

    def request_policy(self, stage: str, facts: dict) -> dict:
        """Current-stage deliverables, not a second copy of the experiment flow."""
        workspace = self.session.workspace
        reads = {p.relative_to(workspace).as_posix() for p in (workspace / 'inputs').glob('*.md')}
        reads.add('outputs/task_analysis.md')

        def collect(value):
            if isinstance(value, dict):
                for item in value.values(): collect(item)
            elif isinstance(value, list):
                for item in value: collect(item)
            elif isinstance(value, str) and value.startswith(('inputs/', 'outputs/')):
                if (workspace / value).is_file():
                    reads.add(value)
        collect(facts)
        writes, trees = set(), []
        if stage.startswith('promotion_'):
            trees = ['working']
        elif stage == 'final_diagnosis':
            writes.update({'outputs/task_analysis.md', 'outputs/development-findings.md'})
        elif stage == 'findings':
            writes.add('outputs/findings.md')
        else:
            writes.add('outputs/task_analysis.md')
            if facts.get('output'):
                writes.add(facts['output'])
            if facts.get('directory'):
                trees = [f"{facts['directory']}/candidate_{letter}" for letter in 'ABCDEFGH']
        scope = {'read_paths': sorted(reads | writes),
                 'read_trees': ['inputs/research', 'inputs/skills', 'inputs/public-source'],
                 'write_paths': sorted(writes), 'write_trees': trees}
        if stage.startswith('iter_'):
            scope['required_files'] = ['outputs/task_analysis.md',
                f"{facts['directory']}/candidate_A/code.py"]
            scope['optional_files'] = [f"{facts['directory']}/candidate_{letter}/code.py"
                for letter in 'BCDEFGH']
            scope['distinct_files'] = scope['required_files'][1:] + scope['optional_files']
        elif stage == 'generate' or stage.startswith('generate_retry_'):
            # Frozen transfer has one declared code artifact and deliberately
            # does not ask for a development-analysis document.
            scope['required_files'] = [facts['output']]
        elif stage == 'initial' or stage.startswith('shared_repair_'):
            scope['required_files'] = ['outputs/task_analysis.md', facts['output']]
        elif stage == 'final_diagnosis':
            scope['required_files'] = ['outputs/task_analysis.md', 'outputs/development-findings.md']
        elif stage == 'findings':
            scope['required_files'] = ['outputs/findings.md']
        if 'outputs/task_analysis.md' in scope.get('required_files', []):
            # This document is carried across Fix rounds and Evo generations,
            # but every stage that declares it also instructs the Actor to
            # update it with that stage's evidence.  Tell the shared runtime
            # which existing deliverable needs a current-stage publication;
            # the runtime still performs no semantic or strategy assessment.
            scope['required_updates'] = ['outputs/task_analysis.md']
        return self.session.request_policy(scope)


# This is the workspace counterpart of the original replay CLI. The Actor uses
# Bash normally; the parent owns resources and validates development seed access.
REPLAY_CLIENT = '''import argparse,json,os,socket,sys
from pathlib import Path
p=argparse.ArgumentParser()
mode=p.add_mutually_exclusive_group(required=True)
mode.add_argument('--probe',type=Path)
mode.add_argument('--candidate')
p.add_argument('--seed',type=int,required=True)
a=p.parse_args()
request={'seed':a.seed}
if a.probe:
    request['probe']=a.probe.read_text(encoding='utf-8')
else:
    request['candidate']=a.candidate
s=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
address=json.loads(Path(__file__).with_name('execution.json').read_text())['address']
# Use a directory descriptor to avoid Unix socket pathname length limits.
directory=os.open(Path(__file__).parent,os.O_PATH)
s.connect(f'/proc/self/fd/{directory}/{address}')
os.close(directory)
s.sendall((json.dumps(request)+'\\n').encode())
f=s.makefile('r')
result=json.loads(f.readline())
print(json.dumps(result,ensure_ascii=False,indent=2))
s.close()
sys.exit(0 if result['ok'] else 1)
'''


class ReplayService:
    def __init__(self, executor: TrialExecutor, workspace: Path, task_root: Path, seeds: list[int], *, phase: str):
        self.executor, self.workspace, self.task_root, self.seeds = executor, workspace, task_root, seeds
        self.phase = phase
        self.candidates = {}
        self.active = False
        self.lock = threading.Lock()
        service = self
        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                try:
                    value = json.loads(self.rfile.readline())
                    answer = service.replay(value)
                except Exception as error:
                    answer = {'ok': False, 'error': f'{type(error).__name__}: {error}'}
                self.wfile.write((json.dumps(answer) + '\n').encode())
        address = '.replay.sock'
        self.socket_path = workspace / 'inputs' / address
        self.socket_path.unlink(missing_ok=True)
        directory = os.open(self.socket_path.parent, os.O_PATH)
        try:
            self.server = socketserver.UnixStreamServer(f'/proc/self/fd/{directory}/{address}', Handler)
        finally:
            os.close(directory)
        write_json(workspace / 'inputs/execution.json', {'address': address})
        client = workspace / 'inputs/replay.py'
        temporary = client.with_suffix('.tmp')
        temporary.write_text(REPLAY_CLIENT)
        temporary.replace(client)
        client.chmod(0o444)
        research = workspace / 'inputs/research'
        research.mkdir(exist_ok=True)
        replay_guide = research / 'development-replay.md'
        guide = PROMPTS / 'evosearch/skills/development-replay.md'
        if not replay_guide.exists() or replay_guide.read_bytes() != guide.read_bytes():
            temporary = replay_guide.with_suffix('.tmp')
            shutil.copyfile(guide, temporary)
            temporary.replace(replay_guide)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def run_stage(self, actor, stage, templates, facts):
        # Only research turns may request diagnostics. Drain any in-flight run
        # before returning the simulation workers to the scheduled evaluation.
        self.active = True
        try:
            return actor.run(stage, templates, facts)
        finally:
            with self.lock:
                self.active = False

    def replay(self, request):
        with self.lock:
            if not self.active:
                raise PermissionError('Diagnostics are only available during Evo research')
            return self._run_once(request)

    def _run_once(self, request):
        if not isinstance(request, dict) or set(request) not in ({'seed', 'probe'}, {'seed', 'candidate'}):
            raise ValueError('Expected a development seed and exactly one probe or evaluated candidate')
        seed = request['seed']
        if type(seed) is not int or seed not in self.seeds:
            raise ValueError('Only development seeds are available to the research Actor')
        probe = 'probe' in request
        if probe:
            if not isinstance(request['probe'], str) or not request['probe'].strip():
                raise ValueError('Expected a nonempty observation program')
        else:
            code = self.candidates.get(request['candidate'])
            if code is None:
                raise ValueError('Select a candidate from a completed population, e.g. iter_00/candidate_A')
        runs = self.task_root / 'diagnostic-replays'
        runs.mkdir(exist_ok=True)
        run = runs / f'{len(list(runs.iterdir())) + 1:04d}'
        run.mkdir()
        if probe:
            code = run / 'probe.py'
            code.write_text(request['probe'], encoding='utf-8')
        # Candidate paths and dependency snapshots come only from the controller.
        summary = self.executor.evaluate({'replay': code}, [seed], run / 'eval', self.phase,
                                         media=True, diagnostic='probe' if probe else 'replay')
        visible = self.workspace / 'evidence' / ('replay_' + run.name)
        publish_development_evidence(run / 'eval', visible, diagnostic=True)
        row = summary['candidates'][0]
        return {'ok': row['complete'] and row['execution_success_count'] == 1,
                'evidence': visible.relative_to(self.workspace).as_posix()}

    def close(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join()
        self.socket_path.unlink(missing_ok=True)


def public_summary(summary, workspace: Path, evidence: Path, source: Path | None = None) -> dict:
    """Scores remain public; private filesystem paths are replaced by evidence references."""
    candidates = []
    for row in summary['candidates']:
        if source is not None:
            for trial in row['trials']:
                native = trial.get('native_result')
                artifact = Path(native).parent if native else Path(trial['artifact_dir']) if trial.get('artifact_dir') else None
                if artifact is not None:
                    relative = artifact.resolve().relative_to(source.resolve())
                    trial['evidence'] = (evidence / relative).relative_to(workspace).as_posix()
                if trial.get('program_workspace') and Path(trial['program_workspace']) != workspace.resolve():
                    from robolab.benchmark.readonly_evidence import register_public_files, task_host_path
                    program = Path(trial['program_workspace'])
                    register_public_files(workspace, [program], task_tmp_paths=True)
                    # The replay's two shared directories resolve outside /tmp.
                    # Publish those exact frozen roots for Bash and file tools;
                    # publishing the replay directory alone cannot grant them.
                    host = task_host_path(workspace, program)
                    register_public_files(workspace, [(host / name).resolve()
                        for name in ('inputs', 'evidence') if (host / name).is_symlink()])
        candidates.append({key: value for key, value in row.items() if key not in {'trials', 'code_path'}} |
            {'trials': [{k: v for k, v in trial.items() if k in {
                'instance_id', 'task_completed', 'execution_success', 'reward', 'sandbox_rc', 'status', 'error', 'evidence'}
                or (source is not None and k == 'program_workspace')}
                | ({'progress_score': trial['progress']['score']} if 'progress' in trial else {})
                for trial in row['trials']]})
    return {'candidates': candidates, 'evidence': evidence.relative_to(workspace).as_posix()}


class AspireCampaign:
    phases = ("fix", "evo")

    def __init__(self, config: dict, root: Path, *, executor_type=TrialExecutor, actor_type=TaskActor):
        self.config, self.root = config, root.resolve()
        self.executor_type, self.actor_type = executor_type, actor_type
        self.skills = self.root / 'skill-library/working'
        self.promotion_lock = threading.Lock()
        self.cancelled = threading.Event()
        self.series = config.get('series')
        self.private = self.root.parent/'private_evidence'
        self.slot = threading.local()
        if self.series:
            _, blank = evidence.template()
            if config.get('initial_skills') or evidence.version(blank)!=self.series['template']:
                raise ValueError('Invalid Fix template')
            if self.series['suite']=='combo' and not config.get('evo_skill_library'):
                raise ValueError('Missing S')
        if not self.skills.exists() and not (self.skills.parent/'origin-transaction.json').exists():
            shutil.copytree(Path(config['initial_skills']) if config.get('initial_skills') else PROMPTS / 'skills', self.skills)
            for path in self.skills.rglob('*'):
                path.chmod((path.stat().st_mode & 0o777) | (0o700 if path.is_dir() else 0o600))
            self.skills.chmod(0o755)
        if self.series:
            if not (self.skills.parent/'origin-transaction.json').exists():
                if evidence.files(self.skills)!=blank:
                    raise ValueError('Unexpected initial library')
                promotion.publish_library(self.root)
        elif not promotion.pending_promotions(self.root, 'lift2'):
            promotion.publish_library(self.root)
        self.seeds = config['seeds']

    def ensure_evo_origin(self):
        with self.promotion_lock:
            evidence.prepare_origin(self)
            if self.series:
                index = {}
                if self.config.get('evo_skill_library'):
                    upstream = Path(self.config['evo_skill_library']).parents[2]
                    index = evidence.read(upstream/'private_evidence/final-index.json')['index']
                evidence.put(self.private/'chain/0000.json',dict(version=self.series['origin'],index=index),once=True)

    @staticmethod
    def _skill_version(manifest):
        return promotion.library_sha256({
            str(promotion.SKILLS_REL / name): sha
            for name, sha in manifest['skill_files_sha256'].items()
        })

    def _task_library(self, workspace):
        # The first recorded input survives a missing or replaced workspace link.
        # Never substitute a newer publication when resuming an existing turn.
        library = self.root / 'skill-library'
        if self.series:
            role = workspace.parent.name
            tid = workspace.parents[2].name
            receipt = self.private/'bindings'/tid/(role+'.json')
            if not receipt.exists():
                ledger = promotion.read_ledger(self.root,'lift2') if role!='fix' else []
                v = self.series['template'] if role=='fix' else (library/'published').resolve(strict=True).name
                if role!='fix' and v!=evidence.read(self.private/'chain'/f'{len(ledger):04}.json')['version']:
                    raise ValueError('Unexpected visible publication')
                evidence.put(receipt,dict(evidence.meta(self.config,tid),role=role,time=time.time(),
                    slot=getattr(self.slot,'number',None),version=v,sequence=len(ledger),
                    origin=self.series['origin'] if role!='fix' else v,
                    visible=[r['task'] for r in ledger]),once=True)
            v = evidence.read(receipt)['version']
            path = library/'versions'/v
            if evidence.version(evidence.files(path))!=v:
                raise ValueError('Task binding changed')
            first = workspace.parent/'turn_001/input-manifest.json'
            if first.exists() and (evidence.read(first)['skill_version']!=v or self._skill_version(evidence.read(first))!=v):
                raise ValueError('First-turn snapshot changed')
            return path
        first = workspace.parent / 'turn_001/input-manifest.json'
        if first.is_file():
            manifest = json.loads(first.read_text())
            version = self._skill_version(manifest)
            if version != manifest['skill_version']:
                raise ValueError(f'Inconsistent initial skill snapshot: {first}')
            return (library / 'versions' / version).resolve(strict=True)
        binding = workspace / 'inputs/skills'
        return (binding if binding.is_symlink() else library / 'published').resolve(strict=True)

    def workspace(self, task, kind):
        workspace = self.root / 'tasks' / task['task_id'] / 'actors' / kind / 'workspace'
        with self.promotion_lock:
            pending = promotion.pending_promotions(self.root, 'lift2')
            if pending:
                promotion.verify_promotion(self.root, suite='lift2', task=pending[0][1]['task'], stage=pending[0][1].get('stage', 'fix'))
            ledger = promotion.read_ledger(self.root, 'lift2')
            if ledger:
                latest = max(ledger, key=lambda row: row['sequence'])
                promotion.verify_promotion(self.root, suite='lift2', task=latest['task'], stage=latest.get('stage', 'fix'))
            if self.series and kind=='evo' and not (self.skills.parent/'evo-origin.json').is_file():
                raise ValueError('Cannot open Evo before origin commit')
            library = self._task_library(workspace)
            prepare_task_agent_workspace(task_file=ROOT / task['task_file'], skill_library=library, workspace=workspace,
                reference_revision=source_manifest_sha256(self.config))
            if (workspace / 'inputs/skills').resolve() != library:
                workspace.joinpath('inputs').chmod(0o755)
                bind_skill_version(workspace, library)
            from robolab.benchmark.readonly_evidence import bind_task_tmp
            bind_task_tmp(workspace, self.root / 'tasks' / task['task_id'] / 'tmp')
        return workspace

    def refresh_inputs(self, task, workspace):
        # workspace() binds the published version once per task and role. A
        # promotion on another slot must not change this session on resume.
        library = self._task_library(workspace)
        workspace.joinpath('inputs').chmod(0o755)
        prepare_task_agent_workspace(task_file=ROOT / task['task_file'], skill_library=library,
            workspace=workspace, reference_revision=source_manifest_sha256(self.config))
        manifest = bind_skill_version(workspace, library)
        actual = self._skill_version(manifest)
        if actual != library.name:
            raise ValueError(f'Published skill snapshot contents changed: {library}')
        return manifest

    def actor(self, task, kind, workspace):
        actor = self.actor_type(self.config, self.root / 'tasks' / task['task_id'] / 'actors' / kind, workspace, kind)
        actor.cancelled = self.cancelled
        actor.prepare_inputs = lambda: self.refresh_inputs(task, workspace)
        return actor

    def evaluate_public(self, executor, codes, seeds, destination, workspace, name, phase="aspire_fix_loop", *, media=False):
        summary = executor.evaluate(codes, seeds, destination, phase, media=media)
        evidence = workspace / 'evidence' / name
        publish_development_evidence(destination, evidence, scene_snapshot=name == "scene")
        view = public_summary(summary, workspace, evidence, destination)
        write_json(workspace / 'inputs' / (name + '.json'), view)
        return summary, {'results': 'inputs/' + name + '.json', 'evidence': view['evidence']}

    def promote(self, task, actor_summary: str, final: Path):
        stage = 'evo'
        task_id = task['task_id']
        with self.promotion_lock:
            if promotion.completed_record(self.root, 'lift2', task_id, stage):
                # Finish is idempotent and fills a ledger write interrupted after record.json.
                saved=promotion.finish_promotion(self.root, suite='lift2', task=task_id, stage=stage)
                evidence.publication(self,saved,before_publish=not (self.skills.parent/'versions'/saved['library_after_sha256']).exists())
                latest = max(promotion.read_ledger(self.root, 'lift2'), key=lambda row: row['sequence'])
                promotion.verify_promotion(self.root, suite='lift2', task=latest['task'], stage=latest.get('stage', 'fix'))
                promotion.publish_library(self.root)
                return
            pending = [record for _, record in promotion.pending_promotions(self.root, 'lift2') if record['task'] == task_id and record.get('stage', 'fix') == stage]
            if not pending:
                promotion.begin_promotion(self.root, suite='lift2', task=task_id, stage=stage)
            workspace = self.root / 'skill-library'
            inputs, outputs = workspace / 'inputs', workspace / 'outputs'
            inputs.mkdir(parents=True, exist_ok=True); outputs.mkdir(exist_ok=True)
            findings = self.root / 'tasks' / task_id / 'evo/development-findings.md'
            source = 'findings.md' if findings.is_file() else 'actor_return_summary'
            task_inputs = inputs / task_id / stage
            task_inputs.mkdir(parents=True, exist_ok=True)
            report_name = 'findings.md' if findings.is_file() else 'actor-summary.txt'
            (task_inputs / report_name).write_text(findings.read_text() if findings.is_file() else actor_summary)
            code_name = 'evosearch_best_code.py'
            # Promotion reads source text; it never executes a policy or needs its
            # execution workspace (which may contain held-out reports).
            shutil.copyfile(final, task_inputs / code_name)
            write_json(workspace / '.readonly-evidence.json', {})
            actor = self.actor_type(self.config, self.root / 'actors/coordinator', workspace, 'coordinator')
            actor.cancelled = self.cancelled
            begin = next(row for _,row in promotion.pending_promotions(self.root,'lift2') if row['task']==task_id)
            response = self.private/'promotions'/begin['promotion_id']/'response.json'
            payload = evidence.read(response) if self.series and response.exists() else actor.run('promotion_' + task_id + '_evo', ['skill-promotion.md'], {
                'findings': f'inputs/{task_id}/{stage}/{report_name}', 'findings_source': source,
                'final_code': f'inputs/{task_id}/{stage}/{code_name}', 'skills': 'working'})
            if self.series:
                evidence.put(response,payload,once=True)
            record = promotion.finish_promotion(self.root, suite='lift2', task=task_id, stage=stage,
                                                reason=payload.get('result') or 'Actor reported no reusable change')
            evidence.publication(self,record)
            promotion.verify_promotion(self.root, suite='lift2', task=task_id, stage=stage)
            write_json(self.root / 'actors/coordinator' / (task_id + '-' + stage + '-source.json'), {'findings_source': source, 'promotion_id': record['promotion_id']})
            promotion.publish_library(self.root)

    def fix(self, task, executor):
        task_root = self.root / 'tasks' / task['task_id']
        development = task_root / 'development'; development.mkdir(parents=True, exist_ok=True)
        workspace = self.workspace(task, 'fix'); workspace.joinpath('inputs').chmod(0o755)
        actor = self.actor(task, 'fix', workspace)
        scene = development / 'scene.py'
        if not scene.exists():
            scene.write_text(
                "for camera in ('head_camera', 'left_wrist_camera', 'right_wrist_camera'):\n"
                "    get_env_observation(camera, include_calibration=True)\n"
                "RESULT = False\n"
            )
        scene_result, evidence = self.evaluate_public(executor, {'scene': scene}, [self.seeds['development'][0]],
            development / 'scene', workspace, 'scene', media=True)
        if not scene_result['candidates'][0]['execution_success_count']:
            raise RuntimeError('Scene observation failed; see actual native execution results')
        actor.run('initial', ['fix-loop/prompts/initial.md'], evidence | {'output': 'outputs/initial_code.py'})
        initial = freeze(workspace / 'outputs/initial_code.py', development / 'initial_code.py')
        current, evidence = self.evaluate_public(executor, {'initial': initial}, self.seeds['development'],
            development / 'initial', workspace, 'initial')
        best = current['candidates'][0]; last = initial
        seed_count = len(self.seeds['development'])
        target_successes = 8 if seed_count == 12 else seed_count
        for round_number in range(1, self.config['aspire']['fix_rounds'] + 1):
            if best['missing_seeds']: raise RuntimeError('Shared Fix needs the complete configured development cohort')
            if current['candidates'][0]['success_count'] >= target_successes: break
            parent = Path(best['code_path'])
            target = f'outputs/fix_round_{round_number:02d}.py'
            public_parent = workspace / 'inputs' / f'parent_{round_number:02d}.py'
            supply_program(parent, public_parent, workspace)
            parent_results = workspace / 'inputs' / f'parent_{round_number:02d}.json'
            write_json(parent_results, public_summary({'candidates': [best]}, workspace, workspace / 'evidence'))
            try:
                actor.run(f'shared_repair_{round_number}', ['fix-loop/prompts/shared-repair.md'], {
                    'round': round_number, 'parent_code': public_parent.relative_to(workspace).as_posix(),
                    'parent_results': parent_results.relative_to(workspace).as_posix(), 'output': target,
                    'new_evidence': evidence})
            except StageBudgetExhausted as error:
                # A timed-out revision is never a submission, including on resume.
                if not current['candidates'][0]['complete'] or actor.cancelled.is_set():
                    raise
                current = dict(current, stopping_reason='stage_time_exhausted',
                               unfinished_stage=error.stage)
                break
            last = freeze(workspace / target, development / f'round_{round_number:02d}/code.py')
            current, evidence = self.evaluate_public(executor, {'revision': last}, self.seeds['development'],
                development / f'round_{round_number:02d}/eval', workspace, f'round_{round_number:02d}')
            row = current['candidates'][0]
            if row['missing_seeds']: raise RuntimeError('Shared Fix replay has missing results')
            if policy_rank(row) >= policy_rank(best): best = row
        freeze(last, development / 'fix_code.py')
        write_json(development / 'fix-development.json', current)

    def evo(self, task, executor):
        task_root = self.root / 'tasks' / task['task_id']
        fix = task_root / 'development/fix_code.py'
        workspace = self.workspace(task, 'evo'); workspace.joinpath('inputs').chmod(0o755)
        supply_program(fix, workspace / 'inputs/fix_code.py', workspace)
        publish_development_evidence(task_root / 'development/scene', workspace / 'evidence/scene', scene_snapshot=True)
        # Only development feedback is available while changing code. Match
        # the final Fix hash, including when resuming an older completed Fix.
        records = [task_root / 'development/fix-development.json']
        records += sorted((task_root / 'development').rglob('iter_summary.json'))
        baseline = next((row for path in records if path.is_file()
            for row in json.loads(path.read_text())['candidates']
            if row.get('code_sha256') == digest(fix)
            and row.get('requested_instance_ids') == self.seeds['development']
            and row.get('complete')), None)
        if baseline is None:
            raise RuntimeError('Final Fix lacks matching complete development evidence')
        write_json(workspace / 'inputs/fix-development.json', {
            'seed_partition': 'development', 'code_sha256': digest(fix),
            **{k: v for k, v in baseline.items() if k in {'requested_instance_ids',
                'success_count', 'success_rate', 'mean_progress_score', 'trial_count', 'missing_seeds', 'complete'}}})
        actor = self.actor(task, 'evo', workspace)
        service = ReplayService(executor, workspace, task_root, self.seeds['development'], phase='aspire_evosearch_development')
        generations = []
        successful_candidate = None
        stopping_reason = 'max_generations'
        failed_generation = None
        try:
            for generation in range(5):
                name = f'iter_{generation:02d}'
                templates = ['evosearch/prompts/initial.md', 'evosearch/prompts/generate.md'] if generation == 0 else [
                    'evosearch/prompts/iterate.md', 'evosearch/prompts/generate.md']
                ranked = evo_parents(generations)
                parents = []
                for index, row in enumerate(ranked):
                    destination = workspace / 'inputs' / f'{name}_parent_{index}.py'
                    supply_program(Path(row['code_path']), destination, workspace)
                    parents.append({'code': destination.relative_to(workspace).as_posix(),
                        'candidate': row['candidate'], 'generation': generation,
                        'success_rate': row['success_rate'], 'success_count': row['success_count'],
                        'mean_progress_score': row['mean_progress_score'],
                        'trial_count': row['trial_count'], 'trials': [{k: v for k, v in trial.items()
                            if k in {'instance_id', 'task_completed', 'execution_success', 'reward', 'status', 'error', 'evidence', 'program_workspace'}}
                            | ({'progress_score': trial['progress']['score']} if 'progress' in trial else {})
                            for trial in row['trials']]})
                try:
                    service.run_stage(actor, name, templates, {'generation': generation + 1, 'directory': f'outputs/{name}',
                        'development_seeds': self.seeds['development'],
                        'baseline': 'inputs/fix_code.py', 'baseline_report': 'inputs/fix-development.json', 'parents': parents,
                        'scene': 'evidence/scene', 'previous_results': f'inputs/iter_{generation-1:02d}.json' if generation else None,
                        'evaluated_directory': f'evidence/iter_{generation-1:02d}' if generation else None})
                except StageBudgetExhausted as error:
                    if not generations:
                        raise
                    stopping_reason = 'model_stage_time_exhausted'
                    failed_generation = {'generation': generation + 1, 'stage': name,
                        'terminal_reason': 'stage_time_exhausted',
                        'response': actor.session.state['stages'][name]['response'],
                        'included_in_selection': False}
                    break
                # The first A is a controller-owned baseline, including its
                # original dependencies. Never score an edited copy as Fix.
                codes = {path.parent.name: freeze(
                    fix if generation == 0 and path.parent.name == 'candidate_A' else path,
                    task_root / 'evo' / name / path.parent.name / 'code.py', snapshot=task_root / 'evo' / name / 'workspace')
                    for path in sorted((workspace / 'outputs' / name).glob('candidate_*/code.py'))}
                delivery = {'target_candidates': 8, 'actual_candidates': len(codes),
                    'partial_delivery': len(codes) < 8,
                    'candidate_names': sorted(codes)}
                if generation == 0:
                    delivery['candidate_A_source'] = 'frozen_fix'
                    delivery['submitted_A_matches_fix'] = (
                        (workspace / 'outputs' / name / 'candidate_A/code.py').read_bytes() == fix.read_bytes())
                if self.series:
                    delivery['identities'] = {}
                    for k, code in codes.items():
                        submitted = code
                        if generation == 0 and k == 'candidate_A':
                            # Preserve the Actor's original imports even when A is replaced.
                            submitted = freeze(workspace/'outputs'/name/k/'code.py',
                                task_root/'evo'/name/'submitted_A/code.py',
                                snapshot=task_root/'evo'/name/'workspace')
                        delivery['identities'][k] = dict(submitted=evidence.program(self.private, submitted),
                                                         evaluated=evidence.program(self.private, code))
                write_json(task_root / 'evo' / name / 'candidate-delivery.json', delivery)
                if not codes:
                    raise RuntimeError('Evo generation delivered no candidates')
                result, _ = self.evaluate_public(executor, codes, self.seeds['development'],
                    task_root / 'evo' / name / 'eval', workspace, name, phase='aspire_evosearch_development')
                missing = {row['candidate']: row['missing_seeds'] for row in result['candidates'] if row['missing_seeds']}
                if missing:
                    raise RuntimeError(f'Evo development replay has missing results: {missing}')
                result['candidate_delivery'] = delivery
                generations.append(result)
                service.candidates.update({f'{name}/{key}': path for key, path in codes.items()})
                successful_candidate = next((row for row in result['candidates']
                    if development_succeeded(row, self.seeds['development'])), None)
                if successful_candidate is not None:
                    stopping_reason = 'development_all_success'
                    break
            count = len(generations)
            search_state = {'completed_generations': count, 'max_generations': 5,
                'candidate_deliveries': [row['candidate_delivery'] for row in generations],
                'stopping_reason': stopping_reason,
                'successful_candidate': successful_candidate['candidate'] if successful_candidate else None,
                'failed_generation': failed_generation,
                'development_seeds': self.seeds['development']}
            write_json(task_root / 'evo/search-state.json', search_state)
            selected, selection = select_evo(generations, fix, successful_candidate=successful_candidate,
                use_best_completed=failed_generation is not None)
            selection.update(search_state)
            if self.series:
                selected_id=evidence.program(self.private,selected)
                fix_id=evidence.program(self.private,fix)
                selection.update(selected_program_id=selected_id,fix_program_id=fix_id,
                    selected_code_is_fix=selected_id==fix_id)
            final = freeze(selected, task_root / 'evo/evosearch_best_code.py')
            supply_program(final, workspace / 'inputs/evosearch_best_code.py', workspace)
            payload = service.run_stage(actor, 'final_diagnosis', ['evosearch/prompts/iterate.md'], {
                'generation': count, 'results': f'inputs/iter_{count-1:02d}.json',
                'evaluated_directory': f'evidence/iter_{count-1:02d}',
                'stopping_reason': stopping_reason,
                'next_generation': None, 'final_code': 'inputs/evosearch_best_code.py',
                'development_results': [f'inputs/iter_{i:02d}.json' for i in range(count)],
                'instruction': 'Finish development analysis and outputs/development-findings.md; do not generate more code.'})
            findings = workspace / 'outputs/development-findings.md'
            if findings.exists(): shutil.copyfile(findings, task_root / 'evo/development-findings.md')
            write_json(task_root / 'evo/actor-summary.json', {'result': payload.get('result', '')})
            self.promote(task, payload.get('result', ''), final)
            write_json(task_root / 'evo/selection.json', selection)
            evaluation = evaluate_frozen_policies(executor.evaluate, {'fix': fix, 'evo': final},
                initial='fix', final='evo', validation_seeds=self.seeds['validation'],
                evaluation_seeds=self.seeds['evaluation'], validation_path=task_root / 'validation',
                heldout_path=task_root / 'heldout', validation_phase='aspire_validation',
                heldout_phase='aspire_evosearch_heldout')
            stage2 = evaluation['heldout']
            write_json(task_root / 'report.json', evaluation)
            evaluation_selection = {k: evaluation[k] for k in ('selection_method', 'selection_scores',
                'selection_score_fields', 'winner', 'validation_winner', 'heldout_not_evaluated')}
            write_json(workspace / 'inputs/evaluation-selection.json', evaluation_selection)
            write_json(workspace / 'inputs/stage2.json', public_summary(stage2, workspace, workspace / 'evidence'))
            write_json(workspace / 'inputs/selection.json', {k:v for k,v in selection.items() if k != 'selected_code'})
            winner_code = fix if evaluation['winner'] == 'fix' else final
            supply_program(winner_code, workspace / 'inputs/selected_policy.py', workspace)
            actor.run('findings', ['evosearch/prompts/findings.md'], {
                'final_code': 'inputs/selected_policy.py',
                'frozen_evo_code': 'inputs/evosearch_best_code.py',
                'development_results': [f'inputs/iter_{i:02d}.json' for i in range(count)],
                'evaluation_selection': 'inputs/evaluation-selection.json',
                'run_directory': str(task_root),
                'search_directory': str(task_root / 'evo'),
                'stage2': 'inputs/stage2.json', 'selection': 'inputs/selection.json',
                **search_state})
            findings = workspace / 'outputs/findings.md'
            if findings.exists(): shutil.copyfile(findings, task_root / 'evo/findings.md')
        finally:
            service.close()

    def cancel(self):
        self.cancelled.set()
        # Workers own cancellation and durable result settlement. Killing their
        # runtimes here races the final usage/terminal events and loses evidence.
        # The entrypoint closes runtimes after the worker pool has drained.

    def run(self, *, task_ids: list[str] | None = None) -> int:
        tasks = self.config['selected_tasks']
        scheduled = set(task_ids) if task_ids is not None else {t['task_id'] for t in tasks}
        if not scheduled or not scheduled <= {t['task_id'] for t in tasks}:
            raise ValueError('Resume scheduling subset must belong to the experiment task set')
        # Restore the original promotion/verification step before any task can
        # receive a skill snapshot. A stopped Coordinator may have edited only
        # part of the library, or written record.json before its ledger entry.
        for directory in promotion.promotion_directories(self.root, 'lift2'):
            record_path = directory / 'record.json'
            if record_path.exists():
                record = json.loads(record_path.read_text())
                promotion.finish_promotion(self.root, suite='lift2', task=record['task'], stage=record.get('stage', 'fix'))
        ledger = sorted(promotion.read_ledger(self.root,'lift2'),key=lambda r:r['sequence'])
        if self.series and ledger:
            for record in ledger:
                evidence.publication(self,record,before_publish=not (self.skills.parent/'versions'/record['library_after_sha256']).exists())
            if not promotion.pending_promotions(self.root,'lift2') and evidence.version(evidence.files(self.skills))!=ledger[-1]['library_after_sha256']:
                raise ValueError('Working library diverged')
        for _, record in promotion.pending_promotions(self.root, 'lift2'):
            task = next(task for task in tasks if task['task_id'] == record['task'])
            if record.get('stage') != 'evo':
                raise ValueError('A pending shared Fix promotion cannot resume in an independent Fix campaign')
            directory = self.root / 'tasks' / task['task_id'] / 'evo'
            summary = json.loads((directory / 'actor-summary.json').read_text())['result']
            self.promote(task, summary, directory / 'evosearch_best_code.py')
        if not self.series or ledger or (self.skills.parent/'evo-origin.json').exists():
            if self.series and not promotion.read_ledger(self.root,'lift2') and evidence.version(evidence.files(self.skills))!=self.series['origin']:
                raise ValueError('Evo library drift')
            promotion.publish_library(self.root)
        runtime = self.config['runtime']
        slots = [worker_gpu_ids(runtime, group) for group in runtime['gpu_groups']]
        state_path = self.root / 'state.json'
        state = json.loads(state_path.read_text()) if state_path.exists() else {'tasks': {}}
        guard = threading.Lock()
        # Infrastructure failures are recoverable.  Keep retrying with the
        # worker's one-second recovery backoff; a transient MPS/Isaac failure
        # must never strand a task merely because several consecutive cleanup
        # attempts happened to fail.  The task's evidence remains durable on
        # every attempt, and cancellation still stops the campaign promptly.
        infrastructure_attempts: dict[tuple[str, str], int] = {}
        for phase in self.phases:
            # Include tasks outside a resume subset in the independent Fix barrier.
            if phase == 'evo':
                unfinished = [t['task_id'] for t in tasks
                              if state['tasks'].get(t['task_id'], {}).get('fix') != 'complete']
                if unfinished:
                    print(f"ASPIRE Evo blocked by incomplete Fix tasks: {unfinished}", flush=True)
                    break
                if self.series:
                    source = self.root.parent
                    if (source/'import_manifest.json').exists():
                        source = Path(evidence.read(source/'import_manifest.json')['source_run'])
                    evidence.put(self.private/'fixes.json',evidence.verify_fixes(source,self.config),once=True)
                if self.series or self.config.get('evo_skill_library'):
                    self.ensure_evo_origin()
            pending = queue.Queue()
            for task in tasks:
                if task['task_id'] not in scheduled: continue
                status = state['tasks'].get(task['task_id'], {})
                if status.get(phase) == 'complete': continue
                if phase == 'evo' and status.get('fix') != 'complete': continue
                pending.put(task)
            def worker(slot):
                self.slot.number = slots.index(slot)
                while not self.cancelled.is_set():
                    # The logical slot remains present. A failed physical GPU
                    # service is actively recovered instead of waiting forever.
                    while quarantined_mps_gpus(slot) and not self.cancelled.is_set():
                        for gpu in quarantined_mps_gpus(slot):
                            try:
                                recover_quarantined_mps(gpu)
                            except Exception:
                                # Keep the marker and retry with backoff; only
                                # an owned private service is ever considered.
                                pass
                        if quarantined_mps_gpus(slot):
                            self.cancelled.wait(1.)
                    if self.cancelled.is_set():
                        return
                    try: task = pending.get_nowait()
                    except queue.Empty: return
                    with guard:
                        row = state['tasks'].setdefault(task['task_id'], {})
                        row.pop(phase + '_error', None)
                        row.pop(phase + '_cleanup_error', None)
                        row[phase] = 'running'; write_json(state_path, state)
                    executor = None
                    infrastructure_error = False
                    try:
                        executor = self.executor_type(self.config, task, slot,
                            task_tmp=self.root / 'tasks' / task['task_id'] / 'tmp',
                            workspace=self.root / 'tasks' / task['task_id'] / 'actors' / phase / 'workspace',
                            evaluation_reference_workspaces=(self.root / 'tasks' / task['task_id'] / 'actors/fix/workspace',)
                                if phase == 'evo' else ())
                        executor.cancelled = self.cancelled
                        getattr(self, phase)(task, executor)
                        if self.series and phase=='evo':
                            from robolab.benchmark.series_audit import check_task
                            check_task(self.root.parent, self.config, task['task_id'])
                        task_root = self.root / 'tasks' / task['task_id']
                        summary_path = task_root / {'fix': 'development/fix-development.json',
                            'evo': 'heldout/iter_summary.json', 'transfer': 'evaluation/iter_summary.json'}[phase]
                        summaries = [summary_path]
                        if phase == 'fix':
                            summaries.extend((task_root / 'development').rglob('iter_summary.json'))
                        elif phase == 'evo':
                            summaries.extend(task_root / f'evo/iter_{i:02d}/eval/iter_summary.json'
                                             for i in range(evo_generation_count(task_root)))
                            summaries.append(task_root / 'validation/iter_summary.json')
                        complete = all(p.is_file() and bool((rows := json.loads(p.read_text())['candidates']))
                            and all(r['complete'] for r in rows) for p in summaries)
                        with guard: row[phase] = 'complete' if complete else 'partial'
                    except Exception as error:
                        infrastructure_error = isinstance(error, (MpsResourceUnavailable, MpsClientTerminationError))
                        if self.series and not infrastructure_error:
                            self.cancelled.set()
                        with guard:
                            row[phase] = ('interrupted' if self.cancelled.is_set() else
                                          'infrastructure_blocked' if infrastructure_error else 'failed')
                            row[phase + '_error'] = f'{type(error).__name__}: {error}'
                    finally:
                        if executor is not None:
                            try:
                                executor.close()
                            except Exception as error:
                                with guard:
                                    row[phase] = ('infrastructure_blocked' if isinstance(error, (MpsResourceUnavailable, MpsClientTerminationError)) else 'failed')
                                    row[phase + '_cleanup_error'] = f'{type(error).__name__}: {error}'
                                    infrastructure_error = infrastructure_error or isinstance(error, (MpsResourceUnavailable, MpsClientTerminationError))
                        if infrastructure_error and not self.cancelled.is_set():
                            key = (task['task_id'], phase)
                            with guard:
                                infrastructure_attempts[key] = infrastructure_attempts.get(key, 0) + 1
                                attempt = infrastructure_attempts[key]
                            recovered = True
                            recovery_errors = []
                            for gpu in slot:
                                try:
                                    recover_quarantined_mps(gpu)
                                except Exception as recovery_error:
                                    recovery_errors.append(f'GPU {gpu}: {type(recovery_error).__name__}: {recovery_error}')
                                    recovered = False
                            # Recovery itself can fail while the driver is
                            # tearing down a client.  Keep the task queued and
                            # retry with backoff instead of converting a
                            # recoverable infrastructure event into a terminal
                            # state.  Only explicit campaign cancellation ends
                            # this loop.
                            with guard:
                                row[phase] = 'retrying'
                                row[phase + '_recovery_attempt'] = attempt
                                row[phase + '_recovery_error'] = '; '.join(recovery_errors) if recovery_errors else None
                                pending.put(task)
                            self.cancelled.wait(min(30.0, 2.0 ** min(attempt, 4)))
                        with guard: write_json(state_path, state)
                        pending.task_done()
            with concurrent.futures.ThreadPoolExecutor(max_workers=len(slots)) as pool:
                list(pool.map(worker, slots))
            if self.cancelled.is_set():
                break
        reports = {task['task_id']: json.loads((self.root / 'tasks' / task['task_id'] / 'report.json').read_text())
                   for task in tasks if (self.root / 'tasks' / task['task_id'] / 'report.json').exists()}
        complete = all(all(state['tasks'].get(t['task_id'], {}).get(phase) == 'complete' for phase in self.phases) for t in tasks)
        write_json(self.root / 'report.json', {'status': 'complete' if complete else 'partial', 'tasks': reports, 'state': state, 'usage': usage_report(self.root), 'scheduled_tasks': sorted(scheduled)})
        if complete:
            from policies.ASPIRE.aspire.sim.scripts.lift2.freeze_snapshot import freeze_snapshot
            library = self.root / 'skill-library'
            # A Fix-only checkpoint must leave the final Evo destination free.
            if tuple(self.phases) == ('fix',):
                library = library / 'fix-checkpoint'
            freeze_snapshot(self.skills, library / 'frozen', library / 'snapshot-manifest.json',
                            [ROOT / name for name in self.config.get('source_sha256', {})])
        scheduled_complete = all(all(state['tasks'].get(t, {}).get(phase) == 'complete'
                                     for phase in self.phases) for t in scheduled)
        return 0 if scheduled_complete else 1


class AspireTransfer(AspireCampaign):
    """Frozen-skill experiment: one code-generation turn and unchanged held-out execution."""
    phases = ("transfer",)

    def transfer(self, task, executor):
        if not self.config.get('initial_skills'):
            raise ValueError('Frozen transfer requires an explicit skill library')
        task_root = self.root / 'tasks' / task['task_id']
        workspace = self.workspace(task, 'transfer')
        actor = self.actor(task, 'transfer', workspace)
        session_path = task_root / 'actors/transfer/session.json'
        previous = json.loads(session_path.read_text())['stages'].get('generate') if session_path.exists() else None
        if previous and previous['status'] != 'complete':
            raise RuntimeError('The single zero-shot generation was interrupted; it is not automatically repeated')
        actor.run('generate', ['transfer.md'], {'output': 'outputs/zero_shot_code.py'})
        code = freeze(workspace / 'outputs/zero_shot_code.py', task_root / 'frozen/code.py')
        result = executor.evaluate({'transfer': code}, self.seeds['evaluation'],
            task_root / 'evaluation', 'aspire_zero_shot_transfer')
        write_json(task_root / 'report.json', {'method': 'frozen_zero_shot',
            'policy_sha256': digest(code), 'evaluation': result['candidates'][0]})

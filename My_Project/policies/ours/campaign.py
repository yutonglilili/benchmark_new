"""Ours method controller; models, robot trials and scoring stay in RoboLab."""
from __future__ import annotations

import concurrent.futures
import hashlib
import json
from pathlib import Path
import queue
import shutil
import threading
import time

from robolab.benchmark.aspire_execution import ROOT, digest, write_json
from robolab.benchmark.aspire_workspace import prepare_task_agent_workspace, publish_development_evidence
from robolab.benchmark.readonly_evidence import bind_task_tmp, register_reference
from robolab.benchmark.unified import worker_gpu_ids
from robolab.benchmark.evaluation_selection import evaluate_frozen_policies
from robolab.eval.benchmark_results import aggregate_documents, single_task_document
from .simulation import OursTrialExecutor
from .agent import OursAgent, PROMPTS
from .artifacts import (read_json, seal_bundle, stage_bundle, collect_cases, safe_file,
                        behavior_signature, verify_bundle, verify_single_tool_diff, verify_tool_diff,
                        verify_handoff_source, semantic_digest, editable_files)
from .registry import fingerprint, validate_registry, verify_lineage, tool_view
from .offline import OfflineRunner
from .selection import select_tool, promote
from .lineage import continuation_head, best_observed, skeleton_selection
from .evidence import archive_view, report_view, scoped_archive, latest_archive, public_execution_view, split_archive, developer_seeds, developer_archive, all_development_succeeded, recorded_development_success
from .routing import PROTOCOL_VERSION, DESIGN_ID, SCHEMA_VERSION, DESIGN_FINGERPRINT, validate_plan, validate_handoff, validate_tool_proposal
from .skills import relocate_skill, relocate_library
from .caller_context import caller_context
from .privacy import reject_prior_artifacts, restrict_initial_references, register_training_files
from .ownership import validate_optimization_plan
from .scheduler import Budget, Journal, ToolSession, InnerObligation, ModelStageTimeout, admit
from .discovery import (inventory, inventory_index, validate_discovery, evidence_ids,
                        verify_extractions, reconcile_targets)
from .ledger import ToolEvolutionLedger
from .feedback import execution_feedback, critic_revision_reason


class PreparationRejected(ValueError):
    """Generated scaffold violates the extraction/capture requirements."""


class GenerationExhausted(ValueError):
    """Bounded actor preparation/routing failed, distinct from execution faults."""


def public_result(summary):
    """Task feedback without host paths, private artifacts or evaluation state."""
    return {'candidates': [{k: row[k] for k in ('candidate', 'success_rate', 'success_count',
            'reward_sum', 'execution_success_count', 'complete', 'missing_seeds')} |
            {'trials': [{k: trial[k] for k in ('instance_id', 'status', 'task_completed',
                        'execution_success', 'reward') if k in trial} for trial in row['trials']]}
            for row in summary['candidates']]}


def bundle_view(bundle):
    return {k: bundle[k] for k in ('version', 'registry', 'contracts', 'hashes')}


def submission_view(submission):
    view = {k: submission[k] for k in ('stage', 'status', 'error', 'proposal', 'handoff') if k in submission}
    if submission.get('bundle'):
        b = submission['bundle']
        view.update(bundle_id=b['version'], search_parent=b['search_parent'],
                    tool_hashes={k: v for k, v in b['hashes'].items() if k.startswith('tools/')})
    return view


def lineage_view(event):
    result = {k: event[k] for k in ('tool_id', 'outer', 'status', 'candidate', 'parent_tool_version',
        'scaffold_effect', 'incumbent_effect', 'prediction', 'prediction_mismatch', 'unresolved_issues',
        'candidate_versions', 'program_outcomes',
        'local_selection_status', 'evaluation_status', 'local_risks', 'boundary_status', 'closure_status') if k in event}
    if event.get('submission'):
        result['submission'] = submission_view(event['submission'])
    if event.get('critic'):
        result['critic'] = {k: event['critic'][k] for k in ('status', 'context_id', 'code_sha256',
            'evaluation_support', 'goal_coverage', 'lost_verified_metrics') if k in event['critic']}
    return result


def critic_epoch(critic):
    return fingerprint([critic['code_sha256'], critic['calibration_id'], critic['calibrated'],
                        critic['evaluation_spec_hash'], critic['checks']['verified_metrics']])[:16]


def quarantine_tool_draft(source, root, stage, parent, tool_id, *, tool_ids=None):
    """Retain scoped rejected source without validating or evaluating it."""
    tool_ids = tool_ids or [tool_id]
    verify_tool_diff(source, parent, tool_ids)
    targets = [f'tools/{tid}.py' for tid in tool_ids]
    if any(semantic_digest(safe_file(source, name)) != semantic_digest(parent['files'][name])
           for name in targets):
        # Preserve only structurally scoped source and proposal bytes.
        # This quarantine neither validates code nor creates a Replay report.
        draft_root = Path(root) / 'repair_drafts' / stage
        files = {}
        for name in [*targets, 'proposal.json']:
            original = source / name
            if not original.exists():
                continue
            original = safe_file(source, name)
            saved = draft_root / name
            saved.parent.mkdir(parents=True, exist_ok=True)
            if saved.exists() and digest(saved) != digest(original):
                raise ValueError('rejected draft snapshot changed')
            if not saved.exists():
                saved.write_bytes(original.read_bytes()); saved.chmod(0o444)
            files[name] = {'path': str(saved), 'sha256': digest(saved)}
        return {'stage': stage, 'parent_hashes': parent['hashes'], 'files': files}
    return None

class OursCampaign:
    def __init__(self, config, root, *, executor_type=OursTrialExecutor,
                 agent_type=OursAgent, offline_type=OfflineRunner,
                 revalidate_failed_submissions=False, revalidation_scope=None):
        self.config, self.root = config, Path(root).resolve()
        self.settings, self.seeds = config['ours'], config['seeds']
        development = self.seeds['development']
        if self.coordinated() and (not development or
                any(type(seed) is not int for seed in development) or
                len(set(development)) != len(development)):
            raise ValueError('multicandidate Ours requires a nonempty list of distinct integer development seeds')
        self.revalidate_failed_submissions = revalidate_failed_submissions
        self.revalidation_scope = None if revalidation_scope is None else frozenset(revalidation_scope)
        reject_prior_artifacts(config)
        for task_dir in (self.root / 'tasks').glob('*'):
            marker = task_dir / 'protocol.json'
            if not marker.exists() or not self._protocol_compatible(read_json(marker), self.protocol()):
                raise ValueError('legacy or changed Ours protocol; preserve old outputs and use a new output directory')
        if self.settings.get('bootstrap_fix') and len(config['selected_tasks']) != 1:
            raise ValueError('a frozen Fix bootstrap is scoped to exactly one selected task')
        self.executor_type, self.agent_type, self.offline_type = executor_type, agent_type, offline_type
        self.cancelled = threading.Event()
        self.guard = threading.Lock()
        self.runners = {}
        self.skills = self.root / 'skill-library/working'
        if not self.skills.exists():
            if config.get('initial_skills'):
                shutil.copytree(config['initial_skills'], self.skills)
                relocate_library(self.skills)
                for directory in (self.skills, *[p for p in self.skills.rglob('*') if p.is_dir()]):
                    directory.chmod(directory.stat().st_mode | 0o700)
            else:
                self.skills.mkdir(parents=True)
                (self.skills / 'README.md').write_text('Validated Ours tool packages, with context and provenance.\n')

    def cancel(self):
        self.cancelled.set()

    def coordinated(self):
        return (self.settings.get('inner_mode') == 'privileged'
                and self.settings.get('outer_flow', 'legacy') == 'coordinated')

    def _inner_required(self, ctx):
        return self.settings['inner_loop_required'] and (
            not self.coordinated() or not ctx.get('prior_inner_attempted', False))

    def workspace(self, task, role):
        task_root = self.root / 'tasks' / task['task_id']
        workspace = task_root / 'actors' / role / 'workspace'
        snapshot = task_root / 'initial-skills'
        with self.guard:
            if not snapshot.exists():
                shutil.copytree(self.skills, snapshot)
                relocate_library(snapshot)
            if role == 'actor':
                prepare_task_agent_workspace(task_file=ROOT / task['task_file'], skill_library=snapshot, workspace=workspace)
                restrict_initial_references(workspace)
            else:
                for name in ('inputs', 'outputs', 'evidence'):
                    (workspace / name).mkdir(parents=True, exist_ok=True)
                if role.startswith('tool_') and self.settings.get('inner_mode') == 'privileged':
                    # Share exactly the task's public contract and static API
                    # implementation, never the outer workspace or its evidence.
                    public_inputs = task_root / 'actors/actor/workspace/inputs'
                    for name in ('api-reference.md', 'public-source'):
                        source = (public_inputs / name).resolve(strict=True)
                        destination = workspace / 'inputs' / name
                        if destination.exists() or destination.is_symlink():
                            if destination.resolve() != source:
                                raise ValueError('inner public API reference changed: ' + name)
                        else:
                            destination.symlink_to(source, target_is_directory=source.is_dir())
                        register_reference(destination, source)
            # Critic scratch is separate: calibration files must never become
            # visible through another role's shared /tmp or conversation.
            bind_task_tmp(workspace, task_root / (role + '-tmp'))
            (workspace / 'inputs').chmod(0o755)
            rules = (PROMPTS / ('rules_privileged.md' if self.settings.get('inner_mode') == 'privileged' else 'rules.md')).read_text()
            self.publish(workspace, 'agent-rules.md', rules, text=True)
            self.publish(workspace, 'replay_codec.py', Path(__file__).with_name('runtime.py').read_text(), text=True)
            self.publish(workspace, 'pose_api.py', Path(__file__).with_name('pose_api.py').read_text(), text=True)
            execution_budget = self.config['runtime']['execution_seconds'][task['tier']]
            self.publish(workspace, 'execution-budget.json', {
                'task_tier': task['tier'], 'policy_wall_seconds': execution_budget,
                'scope': 'Controller-enforced wall time for one complete policy execution, including policy initialization, perception, planning and actions; simulator startup is separate.',
                'remaining_time': 'This is a duration limit, not a live deadline. Measure elapsed time from the start of policy execution.',
                'authored_policy_guards': 'Elapsed-time guards inherited from generated Fix/policy code are editable policy behavior, not controller budgets or user constraints.',
                'controller_constraints': 'Use the stated execution duration and supplied public API contracts.'})
            manifest = workspace / 'inputs/workspace-manifest.json'
            if manifest.exists():
                value = read_json(manifest)
                value['static_files_sha256']['agent-rules.md'] = hashlib.sha256(rules.encode()).hexdigest()
                value['static_files_sha256']['execution-budget.json'] = digest(workspace / 'inputs/execution-budget.json')
                self.publish(workspace, 'workspace-manifest.json', value)
        return workspace

    @staticmethod
    def publish(workspace, name, value, *, text=False):
        path = workspace / 'inputs' / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.parent.chmod(0o755)
        if text:
            temp = path.with_suffix(path.suffix + '.tmp')
            temp.write_text(value)
            temp.replace(path)
        else:
            write_json(path, value)
        path.chmod(0o444)
        return 'inputs/' + name

    def _evaluate(self, task_root, executor, codes, name, phase, *, workspace=None, seeds_override=None):
        destination = task_root / 'executions' / name
        seeds = self.seeds[{'ours_development': 'development', 'ours_validation': 'validation',
                            'ours_heldout': 'evaluation'}[phase]]
        if seeds_override is not None:
            if phase != 'ours_development' or not seeds_override or not set(seeds_override) <= set(seeds):
                raise ValueError('only development probes may use a nonempty seed subset')
            seeds = list(seeds_override)
        index_path = task_root / 'stage_index.json'
        index = read_json(index_path) if index_path.exists() else {'stages': {}}
        previous_stage = index['stages'].get(name, {})
        if previous_stage and (previous_stage['seeds'] != seeds or previous_stage['candidates'] != list(codes)):
            raise ValueError('execution stage inputs changed on resume')
        index['stages'][name] = {'phase': phase, 'status': 'running', 'seeds': seeds,
                                'candidates': list(codes), 'summary': str(destination / 'iter_summary.json')}
        write_json(index_path, index)
        began = time.monotonic()
        result = executor.evaluate(codes, seeds, destination, phase, media=name == 'scene')
        index['stages'][name]['wall_seconds'] = previous_stage.get('wall_seconds', time.monotonic() - began)
        index['stages'][name]['kind'] = 'probe' if '_probe_' in name else ('scaffold_control' if name.endswith('_scaffold_control') else phase)
        index['stages'][name].update(status='complete' if all(row['complete'] for row in result['candidates']) else 'incomplete',
            results=[{k: row[k] for k in ('candidate', 'trial_count', 'success_count', 'execution_success_count', 'complete')}
                     for row in result['candidates']])
        write_json(index_path, index)
        if any(not row['complete'] for row in result['candidates']):
            raise RuntimeError(f'incomplete simulator execution: {destination}; resume missing seeds')
        if workspace is not None:
            if phase != 'ours_development':
                raise ValueError('only development evidence may be published to Ours agents')
            # Privileged developers see the full development cohort. Historical
            # critics retain their training/calibration evidence isolation.
            training_seeds = set(self._developer_seeds())
            published = set()
            public = public_result(result)
            for row in result['candidates']:
                for trial in row['trials']:
                    if trial['instance_id'] not in training_seeds or not trial.get('artifact_dir'):
                        continue
                    relative = Path(trial['artifact_dir']).relative_to(destination)
                    seed_index = next(i for i, part in enumerate(relative.parts) if part.startswith('seed_'))
                    prefix = Path(*relative.parts[:seed_index + 1])
                    if prefix not in published:
                        publish_development_evidence(destination / prefix, workspace / 'evidence' / name / prefix,
                                                     scene_snapshot=name == 'scene')
                        register_training_files(workspace, destination / prefix, task_root / 'tmp')
                        published.add(prefix)
            for row in public['candidates']:
                row['trials'] = [t for t in row['trials'] if t['instance_id'] in training_seeds]
                row.update(success_count=sum(t.get('task_completed', False) for t in row['trials']),
                    reward_sum=sum(t.get('reward', 0) for t in row['trials']),
                    execution_success_count=sum(t.get('execution_success', False) for t in row['trials']),
                    missing_seeds=[s for s in training_seeds if s not in {t['instance_id'] for t in row['trials']}])
                row['success_rate'] = row['success_count'] / len(row['trials']) if row['trials'] else 0
            self.publish(workspace, name + '.json', public)
        return result

    def _archive(self, task, task_root, workspace, summary, bundles, archive=None, *, source_kind='real_execution'):
        path = task_root / 'archive.json'
        # Reconstruct only the causal prefix during resume. Reading a future
        # round's saved archive here would leak future evidence into old scores.
        archive = archive if archive is not None else {'cases': [], 'executions': []}
        by_case = {c['id']: c for c in archive['cases']}
        by_execution = {e['id']: e for e in archive['executions']}
        for row in summary['candidates']:
            identity = {'source_kind': source_kind, 'version': row['candidate'], 'code_sha256': row['code_sha256'],
                        'trials': [{k: t[k] for k in ('instance_id', 'artifact_dir', 'task_completed')}
                                   for t in row['trials']]}
            key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
            batch = task_root / 'case-batches' / (key + '.json')
            if batch.exists():
                captured = read_json(batch)
                cases, executions = captured['cases'], captured['executions']
            else:
                cases, executions = collect_cases({'candidates': [row]}, bundles[row['candidate']],
                    workspace, task['task_id'], self.settings, source_kind=source_kind, execution_tmp=task_root / 'tmp')
                trials = {fingerprint([f'{task["task_id"]}/seed_{t["instance_id"]}', bundles[row['candidate']]['version'],
                                       t.get('artifact_dir')]): t for t in row['trials']}
                if self.settings.get('inner_mode') == 'privileged':
                    from .inner.evidence import attach
                    attach(cases, executions, trials)
                for execution in executions:
                    artifact = trials[execution['id']].get('artifact_dir')
                    if artifact:
                        try:
                            relative = Path(artifact).relative_to(task_root / 'executions')
                        except ValueError:
                            continue
                        public = workspace / 'evidence' / relative
                        if public.is_dir():
                            execution['public_evidence_dir'] = str(public.relative_to(workspace))
                write_json(batch, {'identity': identity, 'cases': cases, 'executions': executions})
                batch.chmod(0o444)
            by_case.update({c['id']: c for c in cases})
            by_execution.update({e['id']: e for e in executions})
        archive = {'cases': list(by_case.values()), 'executions': list(by_execution.values())}
        write_json(path, archive)
        return archive

    def _model(self, ctx, stage, template, facts, budget, kind, tool_id=None):
        facts = facts | {'outer_flow': self.settings.get('outer_flow', 'legacy')}
        identity = facts | {'input_hashes': {str(p.relative_to(ctx['workspace'])): digest(p)
            for p in (ctx['workspace'] / 'inputs').glob(stage + '*') if p.is_file()}}
        state = ctx['journal'].model(stage, identity,
            lambda: ctx['actor'].run(stage, template, facts), budget, kind, tool_id)
        if state.get('status') == 'timeout':
            # The journal is the durable source of truth.  Never re-enter the
            # same AgentSession stage after this point; the owner decides
            # whether the timeout consumes an inner round or an outer round.
            raise ModelStageTimeout(stage, {
                'result': state.get('result'), 'error': state.get('error'),
                'wall_seconds': state.get('wall_seconds')})
        if state['status'] == 'complete' and facts.get('mode') in {
                'inner_batch', 'inner_selection', 'outer_batch', 'outer_selection'}:
            from .batch_artifacts import freeze_outputs
            freeze_outputs(ctx['root'], ctx['workspace'], stage, facts)
        return state

    def _developer_seeds(self):
        return developer_seeds(self.seeds['development'],
                               inner_mode=getattr(self, 'settings', {}).get('inner_mode', 'critic'))

    def _developer_archive(self, data):
        return developer_archive(data['cases'], data['executions'], self.seeds['development'],
                                 inner_mode=getattr(self, 'settings', {}).get('inner_mode', 'critic'))

    def _planning_archive(self, ctx):
        """Planning availability and provenance use only generatively visible data."""
        data = self._developer_archive(ctx['archive'])
        if getattr(self, 'settings', {}).get('inner_mode') == 'privileged':
            from .inner.evidence import public_archive
            data = public_archive(data)
        return data

    def _inventory_view(self, ctx, stage, catalogue):
        """Publish source once; every privileged outer stage uses the same index."""
        if self.settings.get('inner_mode') != 'privileged':
            return catalogue
        details = self.publish(ctx['workspace'], stage + '_inventory_details.json', catalogue)
        return inventory_index(catalogue, details)

    def _submit(self, ctx, stage, budget, kind, *, parent=None, tool_id=None, feedback=None):
        integrating = bool(ctx.get('outer_integration'))
        outer_editing = bool(parent and not tool_id and not integrating and self.coordinated())
        package_scope = bool(tool_id and self.settings.get('inner_mode') == 'privileged')
        tool_ids = ctx.get('tool_scope', sorted(parent['registry']['tools'])) if package_scope else ([tool_id] if tool_id else [])
        destination = ctx['root'] / 'bundles' / stage
        record = ctx['root'] / 'submissions' / (stage + '.json')
        identity = {'parent': parent['hashes'] if parent else None, 'tool_id': tool_id, 'feedback': feedback,
                    'feedback_sha256': digest(ctx['workspace'] / feedback) if feedback else None,
                    'tool_context_sha256': digest(ctx['workspace'] / ctx['tool_context']) if ctx.get('tool_context') else None,
                    'repair_draft': ctx.get('repair_draft') if tool_id else None}
        delivery = ctx.get('provided_delivery')
        if delivery:
            identity['provided_delivery'] = delivery
        if record.exists():
            saved = read_json(record)
            if saved['identity'] != identity:
                raise ValueError('submission inputs changed on resume')
            if saved.get('bundle'):
                verify_bundle(saved['bundle'])
            scope = getattr(self, 'revalidation_scope', None)
            if not (getattr(self, 'revalidate_failed_submissions', False)
                    and (scope is None or f'{ctx["task"]["task_id"]}/{stage}' in scope)
                    and saved['status'] == 'invalid'):
                return saved
            # Explicit debugging repair: recheck the existing delivery with
            # the cached model turn and the same consumed budget slot.
            # An invalid recheck retains the old feedback verbatim, so later
            # persisted stages keep their original causal input identity.
            previous_invalid = saved
        else:
            previous_invalid = None
        source = (Path(delivery['source']) if delivery else ctx['workspace'] / 'outputs' / stage)
        if delivery and (not source.resolve().is_relative_to((ctx['workspace'] / 'outputs').resolve()) or source.is_symlink()):
            raise ValueError('batch delivery must be inside its generating workspace')
        seeded = ctx['root'] / 'preparation' / (stage + '_reference.json')
        if not source.exists():
            if parent:
                stage_bundle(parent, source)
                draft = ctx.get('repair_draft') if tool_id else None
                if draft:
                    if draft['parent_hashes'] != parent['hashes']:
                        raise ValueError('rejected draft search parent changed')
                    for name, descriptor in draft['files'].items():
                        original = Path(descriptor['path'])
                        if digest(original) != descriptor['sha256']:
                            raise ValueError('rejected draft artifact changed')
                        shutil.copyfile(original, source / name)
                        (source / name).chmod(0o644)
            else:
                source.mkdir(parents=True)
        preparation_error = None
        if parent and not tool_id and not integrating and self.settings.get('inner_mode') == 'privileged' and not seeded.exists():
            from .scaffold import prepare_reference_draft
            plan = read_json(ctx['workspace'] / feedback)['plan']
            try:
                write_json(seeded, prepare_reference_draft(parent, source, ctx['catalogue'], plan,
                    outer_program_editing=outer_editing))
            except (ValueError, SyntaxError, TypeError, KeyError) as exc:
                preparation_error = f'{type(exc).__name__}: {exc}'
        facts = {'output': 'outputs/' + stage, 'mode': 'outer_integration' if integrating else 'inner_tool' if tool_id else ('policy_prepare' if parent else 'initial'),
                 'parent': parent['version'] if parent else None, 'tool_id': tool_id, 'feedback': feedback}
        facts['outer_program_editing'] = outer_editing
        if integrating:
            facts['allowed_write_files'] = [*editable_files(parent['registry']), 'integration.json']
        elif tool_id:
            published = read_json(ctx['workspace'] / feedback)
            facts['allowed_evidence_refs'] = published['allowed_evidence_refs']
            facts['reused_invalid_draft'] = ({'stage': ctx['repair_draft']['stage'],
                'status': 'unvalidated draft, not a candidate or search incumbent'} if ctx.get('repair_draft') else None)
            facts['tool_context'] = ctx.get('tool_context')
            facts['optimizable_tool_ids'] = tool_ids
            facts['allowed_write_files'] = [*(f'tools/{tid}.py' for tid in tool_ids), 'proposal.json', 'decision.json']
            facts['read_scope'] = {'trees': ['inputs'], 'paths': [
                *(facts['output'] + '/' + name for name in editable_files(parent['registry'])),
                facts['output'] + '/proposal.json', facts['output'] + '/decision.json']}
        elif preparation_error:
            # Repair the declaration, never reconstruct the original tool code.
            # This uses one of the existing policy preparation attempts.
            facts.update(mode='discovery_repair', discovery_repair_only=True,
                         preparation_error=preparation_error,
                         reference_policy=facts['output'] + '/policy.py',
                         allowed_write_files=['plan.json'])
        elif seeded.exists():
            descriptor = read_json(seeded)
            facts['prepared_scaffold'] = self.publish(ctx['workspace'], stage + '_reference.json', descriptor)
            facts['prepared_plan'] = facts['output'] + '/plan.json'
            checker = self.publish(ctx['workspace'], stage + '_check.py',
                Path(__file__).with_name('preparation_check.py').read_text(), text=True)
            discovery_plan = read_json(ctx['workspace'] / feedback)['plan']
            required_ids = {t['tool_id'] for t in discovery_plan['tool_targets']}
            required_ids.update(c['source_ref'].removeprefix('tool:') for c in
                discovery_plan.get('tool_candidates', []) if c['disposition'] == 'select')
            required_ids.update(e['tool_id'] for e in descriptor['extractions'])
            requirements = self.publish(ctx['workspace'], stage + '_requirements.json',
                {'required_tool_ids': sorted(required_ids),
                 'required_source_refs': sorted(e['source_ref'] for e in ctx['catalogue']['entries'])})
            facts['preparation_check'] = {
                'argv': ['python3', checker, facts['output'], '--requirements', requirements],
                'scope': 'Read-only structural checks; run before submitting. '
                         'Passing is not final controller acceptance or physical validation.'}
            draft_tools = descriptor.get('draft_tools', descriptor['frozen_tools'])
            facts['allowed_write_files'] = ['policy.py','registry.json','plan.json','extraction.json',
                *(f'contracts/{tid}.json' for tid in draft_tools),
                *(f'tools/{tid}.py' for tid in draft_tools if outer_editing)]
        template = ('outer_integrate.md' if integrating else 'outer.md' if preparation_error else
                    ctx.get('tool_template', 'tool_actor.md') if tool_id else
                    'policy_prepare.md' if parent else 'initial.md')
        # Batch model turns are already journalled and charged. Materializing
        # their individual candidates is deterministic, never another model call.
        state = ({'status': 'complete'} if delivery else
                 self._model(ctx, stage, template, facts, budget, kind, tool_id))
        result = {'identity': identity, 'stage': stage, 'status': state['status'], 'bundle': None}
        if state['status'] != 'complete':
            result['error'] = state.get('error', 'interrupted attempt')
        else:
            try:
                if preparation_error:
                    repaired = validate_plan(read_json(safe_file(source, 'plan.json')), parent['registry'],
                                             evidence_ids(self._planning_archive(ctx)))
                    self._check_skeleton_source(ctx, repaired, parent)
                    validate_discovery(repaired, ctx['catalogue'], self._planning_archive(ctx),
                        required=self._inner_required(ctx),
                        source=Path(parent['files']['policy.py']).read_text(), check_interfaces=True,
                        joint_scope=self.settings.get('inner_mode') == 'privileged')
                    validate_optimization_plan(repaired, ctx.get('pending_boundary_repairs', []),
                        enforce_boundary_change=self.settings.get('inner_mode') != 'privileged')
                    reconcile_targets(repaired, repaired, parent['registry'], {}, refine_goal=True)
                    repaired.pop('discovery_error', None)
                    result.update(status='plan_repaired', plan=repaired)
                elif tool_id and (source / 'decision.json').exists():
                    if self.settings.get('inner_mode') == 'privileged':
                        result['handoff_source'] = verify_handoff_source(source, parent, tool_id,
                            ctx.get('repair_draft'), tool_ids=tool_ids)
                    else:
                        verify_single_tool_diff(source, parent, tool_id, allow_change=False)
                    result['handoff'] = validate_handoff(read_json(source / 'decision.json'),
                        evidence_ids=set(facts['allowed_evidence_refs']), source=Path(parent['files']['policy.py']).read_text(),
                        optimization=ctx.get('optimization'))
                    if self.settings.get('inner_mode') == 'privileged' and result['handoff']['action'] == 'critic_repair':
                        raise ValueError('privileged inner loop has no critic; request evidence or boundary repair')
                    if self.settings.get('inner_mode') == 'privileged' and result['handoff']['action'] == 'collect_evidence':
                        raise ValueError('new observations require an explicit boundary_repair; inner simulation is disabled')
                else:
                    registry = validate_registry(source)
                    if tool_id:
                        verify_tool_diff(source, parent, tool_ids)
                        proposal = read_json(safe_file(source, 'proposal.json'))
                        result['proposal'] = validate_tool_proposal(proposal, set(facts['allowed_evidence_refs']))
                    elif integrating:
                        from .coordination import validate_integration
                        result['integration_review'] = validate_integration(source, parent,
                            read_json(safe_file(source, 'integration.json')),
                            read_json(ctx['workspace'] / feedback)['issues'],
                            prepared_parent=ctx.get('integration_round_baseline'),
                            prepared_issue_ids=ctx.get('integration_prepared_issue_ids', ()))
                    elif parent:
                        verify_lineage(parent['registry'], registry)
                        for tid in parent['registry']['tools'] if not outer_editing else []:
                            if tid in registry['tools'] and digest(safe_file(source, f'tools/{tid}.py')) != parent['hashes'][f'tools/{tid}.py']:
                                raise ValueError('policy preparation cannot silently optimize an existing tool')
                        result['plan'] = validate_plan(read_json(safe_file(source, 'plan.json')), registry,
                            evidence_ids(self._planning_archive(ctx)))
                        self._check_skeleton_source(ctx, result['plan'], parent)
                        validate_discovery(result['plan'], ctx['catalogue'], self._planning_archive(ctx),
                                           required=self._inner_required(ctx),
                                           source=Path(parent['files']['policy.py']).read_text(),
                                           check_interfaces=self.settings.get('inner_mode') == 'privileged',
                                           joint_scope=self.settings.get('inner_mode') == 'privileged',
                                           allow_interface_changes=outer_editing)
                        validate_optimization_plan(result['plan'], ctx.get('pending_boundary_repairs', []),
                            enforce_boundary_change=self.settings.get('inner_mode') != 'privileged',
                            allow_interface_changes=outer_editing)
                        discovery = result['plan'] if ctx['discovery_plan'].get('discovery_error') else ctx['discovery_plan']
                        result['extraction_references'] = verify_extractions(parent, source, ctx['catalogue'],
                            discovery, ctx['root'] / 'extractions' / stage, allow_outer_edits=outer_editing)
                        reconcile_targets(discovery, result['plan'], registry, result['extraction_references'],
                                          refine_goal=self.settings.get('inner_mode') == 'privileged',
                                          allow_interface_changes=outer_editing)
                        reconcile_targets(result['plan'], result['plan'], registry, result['extraction_references'],
                                          refine_goal=self.settings.get('inner_mode') == 'privileged',
                                          allow_interface_changes=outer_editing)
                        if outer_editing:
                            from .coordination import check_call_bindings
                            result['unverified_dynamic_bindings'] = check_call_bindings(source, registry)
                    for tid in registry['tools']:
                        if self.settings.get('inner_mode') == 'privileged':
                            from .inner.evaluate import candidate_boundary
                            violations = candidate_boundary(source / f'tools/{tid}.py')
                            if violations:
                                raise ValueError('; '.join(violations))
                        readiness = ctx['runner'].call(source / f'tools/{tid}.py', {'mode': 'probe'})
                        if readiness['status'] != 'ok':
                            raise ValueError('tool readiness failed: ' + str(readiness))
                    result['bundle'] = seal_bundle(source, destination, self.settings, parent=parent,
                        target_tool=tool_id, scaffold_id=ctx.get('scaffold_id') if tool_id else None,
                        target_tools=tool_ids if package_scope else None)
                    if outer_editing:
                        # The edited program, not the pre-edit extraction, is the
                        # baseline for fresh capture and subsequent inner comparison.
                        refs = result['extraction_references']
                        for tid in registry['tools']:
                            name = f'tools/{tid}.py'
                            changed = (tid not in parent['registry']['tools'] or
                                result['bundle']['hashes'][name] != parent['hashes'][name] or
                                registry['tools'][tid] != parent['registry']['tools'][tid] or
                                result['bundle']['hashes'][f'contracts/{tid}.json'] != parent['hashes'][f'contracts/{tid}.json'])
                            if changed:
                                previous = refs.get(tid, {})
                                active = result['bundle']['files'][name]
                                refs[tid] = previous | {
                                    'source': active, 'source_hash': fingerprint(Path(active).read_text()),
                                    'origin': registry['tools'][tid]['origin'],
                                    'candidate_id': previous.get('candidate_id'),
                                    'outer_prepared': True,
                                    'scope': 'Fresh prepared-program replay only; original extraction is provenance, not an unchanged-algorithm claim.'}
                    if integrating:
                        bundle = result['bundle']
                        affected = set(result['integration_review']['affected_tools'])
                        bundle['extraction_references'] = {tid: ref for tid, ref in
                            bundle.get('extraction_references', {}).items() if tid not in affected}
                        bundle['outer_integration'] = {'parent': parent['version'],
                            'changed_files': result['integration_review']['changed_files'],
                            'affected_tools': sorted(affected)}
                        write_json(destination / 'bundle.json', bundle)
                    if result.get('extraction_references'):
                        result['bundle']['extraction_references'] = (result['bundle'].get('extraction_references', {})
                                                                   | result['extraction_references'])
                        write_json(destination / 'bundle.json', result['bundle'])
            except (OSError, ValueError, TypeError, KeyError, SyntaxError) as exc:
                result.update(status='invalid', bundle=None, error=f'{type(exc).__name__}: {exc}')
                result.pop('handoff', None)
        if tool_id and result['status'] == 'invalid':
            try:
                draft = quarantine_tool_draft(source, ctx['root'], stage, parent, tool_id, tool_ids=tool_ids)
                if draft:
                    result['repair_draft'] = draft
            except (OSError, ValueError, TypeError, KeyError, SyntaxError) as exc:
                result['repair_draft_error'] = f'{type(exc).__name__}: {exc}'
        if previous_invalid is not None:
            if result['status'] == 'invalid':
                check = record.parent/'repair_checks'/(stage + '_' + fingerprint(result)[:16] + '.json')
                if not check.exists():
                    write_json(check, {'prior_submission': str(record), 'result': result,
                                      'model_stage_reused': True, 'budget_slot_reused': True})
                return previous_invalid
            prior = record.parent/'repair_history'/(stage + '_' + fingerprint(previous_invalid)[:16] + '.json')
            if not prior.exists():
                write_json(prior, previous_invalid)
            result['repair_revalidation'] = {'prior_submission': str(prior),
                'model_stage_reused': True, 'budget_slot_reused': True,
                'source_hashes': result['bundle']['hashes'] if result.get('bundle') else None}
        write_json(record, result)
        return result

    def _check_skeleton_source(self, ctx, plan, parent):
        if self.settings.get('inner_mode') == 'privileged' and 'skeleton_selection' in plan:
            choice = skeleton_selection(plan, ctx.get('source_bundles', {parent['version']: parent}), parent['version'])
            if choice['base_version'] != parent['version']:
                raise ValueError('skeleton source changed inside preparation; select its source during outer planning')

    def _plan(self, ctx, number, baseline, budget, pending):
        ctx['pending_boundary_repairs'] = pending
        ctx['skeleton_source'] = baseline
        ctx['skeleton_selection'] = skeleton_selection({}, {baseline['version']: baseline}, baseline['version'])
        stage = f'outer_{number:03d}_plan'
        path = ctx['workspace'] / 'outputs' / stage
        path.mkdir(parents=True, exist_ok=True)
        visible = self._planning_archive(ctx)
        ctx['catalogue'] = inventory(baseline, ctx['task']['task_id'], visible)
        tool_sources = {tid: self.publish(ctx['workspace'], stage + '_' + tid + '_source.py',
            Path(baseline['files'][f'tools/{tid}.py']).read_text(), text=True) for tid in baseline['registry']['tools']}
        catalogue = self.publish(ctx['workspace'], stage + '_inventory.json',
                                 self._inventory_view(ctx, stage, ctx['catalogue']))
        policy = self.publish(ctx['workspace'], stage + '_reference_policy.py',
                              Path(baseline['files']['policy.py']).read_text(), text=True)
        sources = ctx.get('source_bundles', {baseline['version']: baseline})
        history_sources = self._skeleton_sources(ctx, stage, sources) if self.settings.get('inner_mode') == 'privileged' else []
        ctx['skeleton_sources'] = history_sources
        feedback = self.publish(ctx['workspace'], stage + '_context.json', {
            'baseline': bundle_view(baseline), **self._outer_evidence(ctx, baseline, stage, previous_outer=number - 1),
            'source_inventory': catalogue, 'reference_policy': policy,
            'tool_sources': tool_sources, 'replay_codec': 'inputs/replay_codec.py',
            'skeleton_sources': history_sources,
            'tool_history': [lineage_view(e) for e in ctx['ledger'].history() if e.get('outer', 0) < number],
            'pending_policy_repairs': pending})
        facts = {'output': 'outputs/' + stage, 'feedback': feedback, 'mode': 'outer_plan',
                 'source_inventory': catalogue, 'reference_policy': policy,
                 'inner_loop_required': self._inner_required(ctx),
                 'allowed_write_files': ['plan.json']}
        state = self._model(ctx, stage, 'outer.md', facts, budget, 'plan')
        plan = None
        try:
            if state['status'] != 'complete':
                raise ValueError(state.get('error'))
            plan = read_json(safe_file(path, 'plan.json'))
            if self.settings.get('inner_mode') == 'privileged':
                # Select the actual staged package AND its discovery inventory.
                # Publishing old code alone would still force the latest parent.
                choice = skeleton_selection(plan, sources, baseline['version'])
                ctx['skeleton_selection'] = choice
                baseline = sources[choice['base_version']]
                ctx['skeleton_source'] = baseline
                ctx['catalogue'] = inventory(baseline, ctx['task']['task_id'], visible)
            plan = validate_plan(plan, baseline['registry'], evidence_ids(visible))
            validate_discovery(plan, ctx['catalogue'], visible, required=self._inner_required(ctx),
                               source=Path(baseline['files']['policy.py']).read_text(),
                               check_interfaces=self.settings.get('inner_mode') == 'privileged',
                               joint_scope=self.settings.get('inner_mode') == 'privileged')
            validate_optimization_plan(plan, pending,
                                       enforce_boundary_change=self.settings.get('inner_mode') != 'privileged')
            reconcile_targets(plan, plan, baseline['registry'], {})
        except (ValueError, OSError, TypeError, KeyError) as exc:
            plan = (plan if isinstance(plan, dict) else {'tool_targets': [], 'tool_candidates': []}) | {
                'policy_issue': (plan.get('policy_issue') if isinstance(plan, dict) else None)
                    or 'repair invalid outer discovery: ' + str(exc), 'discovery_error': str(exc)}
        ctx['discovery_plan'] = plan
        return plan

    def _skeleton_sources(self, ctx, stage, sources):
        """Publish causal task history; never scan future bundles or private trials."""
        result = []
        visible = self._planning_archive(ctx)
        for index, (version, bundle) in enumerate(sources.items()):
            prefix = f'{stage}_history_{index:03d}'
            catalogue = inventory(bundle, ctx['task']['task_id'], visible)
            archived = self._developer_archive(latest_archive(ctx['archive'], version))
            from .inner.evidence import public_archive
            archived = public_archive(archived)
            result.append({'version': version, 'bundle': bundle_view(bundle),
                'reference_policy': self.publish(ctx['workspace'], prefix + '_policy.py',
                    Path(bundle['files']['policy.py']).read_text(), text=True),
                'tool_sources': {tid: self.publish(ctx['workspace'], prefix + '_' + tid + '.py',
                    Path(bundle['files'][f'tools/{tid}.py']).read_text(), text=True)
                    for tid in bundle['registry']['tools']},
                'source_inventory': self.publish(ctx['workspace'], prefix + '_inventory.json',
                    self._inventory_view(ctx, prefix, catalogue)),
                'development_archive': self.publish(ctx['workspace'], prefix + '_development.json', archived),
                'execution_evidence': [view for execution in archived['executions']
                    if (view := public_execution_view(ctx['workspace'], execution,
                        max_bytes=self.settings['max_trace_bytes']))]})
        return result

    def _outer_evidence(self, ctx, baseline, stage, *, previous_outer=None):
        current = latest_archive(ctx['archive'], baseline['version'])
        current = self._developer_archive(current)
        if self.settings.get('inner_mode') == 'privileged':
            from .inner.evidence import public_archive
            current = public_archive(current)
        references = []
        for execution in current['executions']:
            cases = [c for c in current['cases'] if c['execution_id'] == execution['id']]
            references.append({'execution_id': execution['id'], 'case_count': len(cases),
                'archive': self.publish(ctx['workspace'], stage + '_' + execution['id'][:16] + '_cases.json',
                                        {'executions': [execution], 'cases': cases})})
        interventions = []
        if previous_outer is not None and previous_outer > 0:
            previous = read_json(ctx['root'] / 'rounds' / f'{previous_outer:03d}.json')
            for version in dict.fromkeys(previous['evaluated']):
                if version == baseline['version']:
                    continue
                archived = latest_archive(ctx['archive'], version)
                training = self._developer_archive(archived)
                if self.settings.get('inner_mode') == 'privileged':
                    training = public_archive(training)
                records = []
                for execution in training['executions']:
                    cases = [c for c in training['cases'] if c['execution_id'] == execution['id']]
                    records.append({'execution_id': execution['id'], 'case_count': len(cases),
                        'archive': self.publish(ctx['workspace'], stage + '_intervention_' + execution['id'][:16] + '_cases.json',
                                                {'executions': [execution], 'cases': cases}),
                        'execution_evidence': public_execution_view(ctx['workspace'], execution,
                                                                    max_bytes=self.settings['max_trace_bytes'])})
                if records:
                    interventions.append({'outer': previous_outer, 'version': version,
                        'baseline': previous['baseline'], 'scaffold': previous['scaffold'],
                        'retained': previous['retained'], 'records': records,
                        'scope': 'Observed training-side full-task intervention; not a local correctness label or promoted skill.'})
        view = archive_view(current | {'cases': current['cases'][:self.settings['max_cases']]})
        return {'development': view, 'development_case_count': len(current['cases']),
                'development_archives': references,
                'development_execution_evidence': [v for e in current['executions']
                    if (v := public_execution_view(ctx['workspace'], e, max_bytes=self.settings['max_trace_bytes']))],
                'previous_outer_intervention_evidence': interventions,
                'evidence_scope': 'Supplied task-development execution records.'}

    def _prepare_scaffold(self, ctx, number, baseline, plan, budget, pending):
        needs_extract = any(c.get('disposition') == 'extract' for c in plan.get('tool_candidates', []))
        choice = ctx.get('skeleton_selection', {})
        if not (plan.get('policy_issue') or plan.get('discovery_error') or pending or needs_extract
                or choice.get('strategy') in {'merge', 'rewrite'} or self.coordinated()):
            return baseline, plan, {}
        failures = []
        for repair in range(self.settings['policy_repairs_per_outer']):
            stage = f'outer_{number:03d}_policy_{repair + 1:03d}'
            feedback = self.publish(ctx['workspace'], stage + '_context.json', {
                'plan': plan, 'pending': pending, 'baseline': bundle_view(baseline),
                'skeleton_selection': choice,
                'skeleton_sources': ctx.get('skeleton_sources', []),
                'source_inventory': self._inventory_view(ctx, stage, ctx['catalogue']),
                'input_capture_requirements': self._preparation_input_requirements(ctx, baseline, plan),
                **self._outer_evidence(ctx, baseline, stage, previous_outer=number - 1), 'previous_preparation_failures': failures})
            submission = self._submit(ctx, stage, budget, 'policy', parent=baseline, feedback=feedback)
            if submission['status'] == 'plan_repaired':
                plan = submission['plan']
                ctx['discovery_plan'] = plan
                continue
            if submission.get('bundle'):
                try:
                    scaffold = submission['bundle']
                    if behavior_signature(scaffold) == behavior_signature(baseline):
                        scaffold = baseline
                    self._preflight_scaffold(ctx, scaffold, submission['plan'],
                        submission.get('extraction_references', {}), number, budget)
                    return scaffold, submission['plan'], submission.get('extraction_references', {})
                except PreparationRejected as exc:
                    failures.append({'stage': stage, 'status': 'preflight_failed', 'error': str(exc),
                        'failed_version': scaffold['version'],
                        'failed_prepared_program': 'outputs/' + stage,
                        'failed_execution_evidence': self._failed_preparation_evidence(ctx, scaffold)})
                    continue
            failures.append({'stage': stage, 'status': submission['status'], 'error': submission.get('error')})
        write_json(ctx['root'] / 'rounds' / f'{number:03d}_discovery_failure.json', {
            'plan': plan, 'failures': failures, 'budget': budget.state})
        raise GenerationExhausted('bounded policy/tool preparation failed; required inner loop cannot be silently skipped')

    def _failed_preparation_evidence(self, ctx, scaffold):
        """Hand the next repair its own public failure, rather than only the incumbent."""
        executions = [e for e in ctx['archive']['executions']
                      if e.get('version') == scaffold['version']]
        if not executions:
            return []
        archive = self._developer_archive(latest_archive(
            {'cases': ctx['archive']['cases'], 'executions': executions}, scaffold['version']))
        fields = ('execution_id', 'seed', 'execution_success', 'task_success',
                  'public_paths', 'stdout.txt_tail', 'stderr.txt_tail', 'summary.txt_tail')
        result = []
        for execution in archive['executions']:
            view = public_execution_view(ctx['workspace'], execution,
                                         max_bytes=self.settings['max_trace_bytes'])
            if view:
                result.append({key: view[key] for key in fields if key in view})
        return result

    def _preparation_input_requirements(self, ctx, baseline, plan):
        """Expose capture gaps before preparation, using training records only.

        These are interface obligations, not invented input values or permission
        to change the original algorithm or the selected optimization scope.
        """
        requirements = []
        # Discovery validation can fail before target ownership is inherited.
        # A diagnostic capture obligation may still use a selected canonical
        # candidate; it does not accept the plan or release validation gates.
        selected = {}
        candidates = plan.get('tool_candidates', [])
        for candidate in candidates if isinstance(candidates, list) else []:
            if not isinstance(candidate, dict) or candidate.get('disposition') != 'select':
                continue
            ref = candidate.get('source_ref')
            if isinstance(ref, str) and ref.startswith('tool:'):
                tid = ref[5:]
                if tid in baseline['registry']['tools']:
                    selected[tid] = candidate.get('optimization')
        targets = plan.get('tool_targets', [])
        targets = list(targets) if isinstance(targets, list) else []
        target_ids = {target.get('tool_id') for target in targets
                      if isinstance(target, dict) and isinstance(target.get('tool_id'), str)}
        targets.extend({'tool_id': tid} for tid in selected if tid not in target_ids)
        for target in targets:
            if not isinstance(target, dict):
                continue
            tid = target.get('tool_id')
            brief = target.get('optimization')
            if not isinstance(brief, dict) and isinstance(tid, str):
                brief = selected.get(tid)
            if not isinstance(tid, str) or tid not in baseline['registry']['tools'] or not isinstance(brief, dict):
                continue
            names = brief.get('input_names')
            if not isinstance(names, list) or not names or any(not isinstance(name, str) for name in names):
                continue
            cases = scoped_archive(ctx['archive'], tool_view(baseline, ctx['task']['task_id'], tid),
                                   version=baseline['version'], latest=True,
                                   limit=self.settings['max_cases'])['cases']
            training = [case for case in cases if case.get('input_replayable')
                        and case['seed'] in self._developer_seeds()]
            dictionaries = [set(case['inputs']['items']) for case in training
                            if isinstance(case['inputs'], dict)
                            and case['inputs'].get('__ours_type__') == 'dict']
            captured_keys = sorted(set.intersection(*dictionaries)) if dictionaries else []
            missing = sorted(set(names) - set(captured_keys)) if names != ['inputs'] else []
            requirements.append({'tool_id': tid, 'required_input_keys': list(names),
                'captured_training_keys': captured_keys, 'training_calls': len(training),
                'missing_required_keys': missing,
                'status': 'missing_training_calls' if not training else
                    ('whole_input' if not dictionaries else ('requires_capture' if missing else 'captured')),
                'repair_scope': 'Bind declared inputs in policy call_tool arguments from allowed public API/state/parameters; '
                    'keep the tool implementation and selected ownership unchanged. Do not remove or reframe required inputs.'})
        return requirements

    def _preflight_scaffold(self, ctx, scaffold, plan, references, number, budget):
        """Capture and validate the optimization interface BEFORE freezing it."""
        if not any(e['version'] == scaffold['version'] for e in ctx['archive']['executions']):
            stage = f'outer_{number:03d}_scaffold_control'
            index_path = ctx['root'] / 'stage_index.json'
            previous = read_json(index_path)['stages'].get(stage) if index_path.exists() else None
            same_scaffold = previous is None or previous['candidates'] == [scaffold['version']]
            if budget.remaining('scaffold') or (stage in budget.state['events'] and same_scaffold):
                budget.reserve(stage, 'scaffold')
                self._execute_archive(ctx, {scaffold['version']: scaffold}, stage)
            elif not self._probe(ctx, scaffold, number, budget, {'reason': 'revised scaffold preflight', 'version': scaffold['version']}):
                raise PreparationRejected('scaffold preflight execution budget exhausted')
        if self.settings.get('inner_mode') == 'privileged' and ctx.get('prior_inner_attempted'):
            success = recorded_development_success(ctx['root'], {scaffold['version']}, self.seeds['development'])
            if success:
                # A prior successful inner cohort can skip re-running the
                # expensive reference replay, but later coordination still
                # needs the controller-owned validation map. Restore the
                # matching durable record when available; preserve unknown
                # status when the scaffold/reference identity changed.
                restored = {}
                for path in sorted((ctx['root'] / 'extractions').glob('*_verification.json'), reverse=True):
                    try:
                        findings = read_json(path)
                    except Exception:
                        continue
                    if not isinstance(findings, dict):
                        continue
                    for tid, item in findings.items():
                        if tid in restored or not isinstance(item, dict):
                            continue
                        reference = item.get('reference', {})
                        expected = references.get(tid, {}) if isinstance(references, dict) else {}
                        if (isinstance(reference, dict) and isinstance(expected, dict)
                                and reference.get('source_hash') == expected.get('source_hash')):
                            restored[tid] = item
                ctx['reference_validation'] = {}
                for tid, reference in (references.items() if isinstance(references, dict) else []):
                    ctx['reference_validation'][tid] = restored.get(tid, {
                        'reference': reference, 'cases': [], 'status': 'unknown',
                        'scope': 'No matching durable reference validation for resumed scaffold.'})
                ctx['development_success'] = success
                ctx['preflight_scaffold'] = scaffold['version']
                return
        ctx['reference_validation'] = self._verify_reference_calls(ctx, scaffold, references, number, budget)
        ready, deferred = [], []
        for target in plan['tool_targets']:
            tid = target['tool_id']
            status = ctx['reference_validation'].get(tid, {}).get('status', 'verified')
            if status == 'reference_mismatch':
                raise PreparationRejected('selected extraction failed actual reference Replay: ' + tid)
            data = scoped_archive(ctx['archive'], tool_view(scaffold, ctx['task']['task_id'], tid),
                                  version=scaffold['version'], latest=True, limit=self.settings['max_cases'])
            captured = any(c.get('input_replayable') and c['seed'] in self._developer_seeds()
                           for c in data['cases'])
            (ready if status == 'verified' and captured else deferred).append(target)
        # Availability of one target must not suppress another real step. The
        # routing/session gates below record unavailable targets explicitly and
        # still require a completed inner loop on an actionable tool. Keep the
        # original bounded preparation repair when none has training inputs.
        self._check_target_inputs(ctx, scaffold, plan | {'tool_targets': ready or plan['tool_targets']}, number, budget)
        write_json(ctx['root'] / 'extractions' / f'outer_{number:03d}_availability.json', {
            'ready_tool_ids': [t['tool_id'] for t in ready],
            'deferred_tool_ids': [t['tool_id'] for t in deferred],
            'package_eligible_tool_ids': sorted(self._package_eligible_tools(ctx, scaffold)),
            'scope': 'Ready/deferred describe historical replay availability. Package evidence may support '
                     'investigation of an unreached module; replay remains unknown until observed. '
                     'No reference mismatch or observed missing declared input is waived.'})
        ctx['preflight_scaffold'] = scaffold['version']

    def _check_target_inputs(self, ctx, scaffold, plan, number, budget):
        eligible = self._package_eligible_tools(ctx, scaffold)
        for target in plan['tool_targets']:
            tid = target['tool_id']
            reference_status = ctx['reference_validation'].get(tid, {}).get('status', 'verified')
            if reference_status != 'verified' and not (
                    reference_status in {'missing_inputs', 'non_replayable_output'} and tid in eligible):
                if reference_status == 'missing_inputs':
                    raise PreparationRejected('selected tool has no actual replay inputs: ' + tid +
                        '; no captured invocation was available to verify the extraction. '
                        'This is not a reference mismatch; select an exercised numerical step '
                        'or repair its public call wiring without changing the extracted algorithm.')
                raise PreparationRejected('selected extraction failed actual reference Replay: ' + tid +
                                 ' (status=' + reference_status + ')')
            brief = target.get('optimization')
            if not brief:
                raise PreparationRejected('selected target has no decision ownership: ' + tid)
            cases = scoped_archive(ctx['archive'], tool_view(scaffold, ctx['task']['task_id'], tid),
                                   version=scaffold['version'], latest=True, limit=self.settings['max_cases'])['cases']
            captured = [c for c in cases if c.get('input_replayable')
                        and c['seed'] in self._developer_seeds()]
            if not captured and tid in eligible:
                # Static extraction/wiring was checked above; old values are
                # unavailable. The changed package still needs the full development cohort.
                continue
            if not captured:
                self._probe(ctx, scaffold, number, budget, {'tool': tid, 'reason': 'preflight missing calls'})
                captured = [c for c in scoped_archive(ctx['archive'], tool_view(scaffold, ctx['task']['task_id'], tid),
                    version=scaffold['version'], latest=True, limit=self.settings['max_cases'])['cases']
                    if c.get('input_replayable') and c['seed'] in self._developer_seeds()]
            if not captured:
                raise PreparationRejected('selected tool has no training-side actual replay inputs: ' + tid)
            for case in captured:
                encoded = case['inputs']
                if isinstance(encoded, dict) and encoded.get('__ours_type__') == 'dict':
                    missing = set(brief['input_names']) - set(encoded['items'])
                    if missing and brief['input_names'] != ['inputs']:
                        raise PreparationRejected(f'{tid}: declared optimization inputs were not captured: {sorted(missing)}')

    def _verify_reference_calls(self, ctx, scaffold, references, number, budget):
        from .replay_compare import equivalent, missing_output_reference
        findings = {}
        for tid, reference in references.items():
            data = scoped_archive(ctx['archive'], tool_view(scaffold, ctx['task']['task_id'], tid),
                                  version=scaffold['version'], latest=True, limit=self.settings['max_cases'])
            if not data['cases']:
                self._probe(ctx, scaffold, number, budget, {'tool': tid, 'reason': 'missing extraction reference inputs'})
                data = scoped_archive(ctx['archive'], tool_view(scaffold, ctx['task']['task_id'], tid),
                                      version=scaffold['version'], latest=True, limit=self.settings['max_cases'])
            rows = []
            if fingerprint(Path(reference['source']).read_text()) != reference['source_hash']:
                raise ValueError('controller extraction reference changed')
            for case in data['cases']:
                if case.get('input_replayable'):
                    if missing_output_reference(case):
                        rows.append({'case_id':case['id'],'matched':None,'reference_status':'unavailable',
                                     'error':case['recording_error']})
                        continue
                    result = ctx['runner'].tool(reference['source'], case)
                    if result['status'] == 'timeout':
                        raise RuntimeError('extraction reference execution incomplete: ' + tid +
                            ' case ' + case['id'] + '; offline timeout cannot establish an algorithm mismatch')
                    matched = bool(result['status'] == 'ok' and case.get('output_replayable')
                                   and equivalent(result.get('output'), case.get('output'), case['spec']))
                    matched = matched or bool(case.get('tool_error') and result.get('error') == case['tool_error'])
                    rows.append({'case_id': case['id'], 'matched': matched, 'reference_status': result['status'],
                                 'error': result.get('error')})
            status = ('reference_mismatch' if any(r['matched'] is False for r in rows)
                      else 'non_replayable_output' if any(r['matched'] is None for r in rows)
                      else 'verified' if rows else 'missing_inputs')
            findings[tid] = {'reference': reference, 'cases': rows, 'status': status}
        write_json(ctx['root'] / 'extractions' / f'outer_{number:03d}_verification.json', findings)
        return findings

    def _package_eligible_tools(self, ctx, scaffold):
        if self.settings.get('inner_mode') != 'privileged':
            return set()
        from .inner.package import eligible_tools, package_cases
        data = package_cases(ctx['archive'], scaffold, ctx['task']['task_id'], self.settings['max_cases'])
        return eligible_tools(scaffold, data, ctx['reference_validation'], set(self._developer_seeds()),
                              require_target_calls=self.coordinated())

    def _ensure_actionable_targets(self, ctx, scaffold, plan, number, budget):
        """A failed extraction cannot hide other tools with actual replay inputs."""
        if not self._inner_required(ctx):
            return plan
        visible = self._planning_archive(ctx)
        catalogue = inventory(scaffold, ctx['task']['task_id'], visible)
        ready = {e['tool_id'] for e in catalogue['entries'] if e.get('controller_ready')
                 and ctx['reference_validation'].get(e['tool_id'], {}).get('status', 'verified') == 'verified'}
        if self.settings.get('inner_mode') == 'privileged':
            matched = self._package_eligible_tools(ctx, scaffold)
            if ready and not matched:
                raise ValueError('no matched training-side same-call privileged evidence for required inner loop')
            ready = matched
        ctx['eligible_tool_ids'] = sorted(ready)
        minimum = min(len(ready), self.settings['min_tool_sessions_per_outer'])

        def satisfies(value):
            targets, _ = admit(value['tool_targets'], scaffold['registry'],
                min(self.settings['max_tools_per_outer'], self.settings['tool_candidates_per_outer']),
                ctx['ledger'].priorities(),
                joint_scope=self.settings.get('inner_mode') == 'privileged',
                eligible=ready if self.settings.get('inner_mode') == 'privileged' else None)
            return len({t['tool_id'] for t in targets} & ready) >= minimum

        if satisfies(plan):
            return plan
        failure = None
        while budget.remaining('policy') > 0:
            slot = self.settings['policy_repairs_per_outer'] - budget.remaining('policy') + 1
            stage = f'outer_{number:03d}_routing_{slot:03d}'
            destination = ctx['workspace'] / 'outputs' / stage; destination.mkdir(parents=True, exist_ok=True)
            feedback = self.publish(ctx['workspace'], stage + '_context.json', {
                'baseline': bundle_view(scaffold), **self._outer_evidence(ctx, scaffold, stage, previous_outer=number - 1),
                'source_inventory': self.publish(ctx['workspace'], stage + '_inventory.json',
                    self._inventory_view(ctx, stage, catalogue)),
                'previous_plan': plan, 'ready_tool_ids': sorted(ready), 'minimum_ready_targets': minimum,
                'extraction_checks': ctx['reference_validation'], 'previous_error': failure})
            facts = {'output': 'outputs/' + stage, 'feedback': feedback, 'mode': 'routing_repair',
                     'inner_loop_required': True, 'routing_repair_only': True, 'allowed_write_files': ['plan.json']}
            state = self._model(ctx, stage, 'outer.md', facts, budget, 'policy')
            try:
                if state['status'] != 'complete':
                    raise ValueError(state.get('error', state['status']))
                revised = validate_plan(read_json(safe_file(destination, 'plan.json')), scaffold['registry'], evidence_ids(visible))
                validate_discovery(revised, catalogue, visible, required=True,
                                   source=Path(scaffold['files']['policy.py']).read_text(),
                                   joint_scope=self.settings.get('inner_mode') == 'privileged')
                validate_optimization_plan(revised)
                if any(c['disposition'] == 'extract' for c in revised['tool_candidates']):
                    raise ValueError('routing repair cannot alter the frozen scaffold or extract another tool')
                if not satisfies(revised):
                    raise ValueError('routing repair must select currently eligible tools')
                reconcile_targets(revised, revised, scaffold['registry'], {})
                self._check_target_inputs(ctx, scaffold, revised, number, budget)
                write_json(ctx['root'] / 'rounds' / f'{number:03d}_routing_repair.json', {
                    'previous_plan': plan, 'revised_plan': revised, 'ready_tool_ids': sorted(ready),
                    'replacement_reason': 'actual capture/reference checks blocked the prior targets'})
                return revised
            except (ValueError, OSError, TypeError, KeyError) as exc:
                failure = str(exc)
        raise GenerationExhausted('required inner-loop routing failed within policy budget: ' + str(failure))

    def _execute_archive(self, ctx, bundles, name, *, probe=False, seeds=None):
        summary = self._evaluate(ctx['root'], ctx['executor'], {k: Path(v['code']) for k, v in bundles.items()},
            name, 'ours_development', workspace=ctx['workspace'], seeds_override=seeds)
        ctx['archive'] = self._archive(ctx['task'], ctx['root'], ctx['workspace'], summary, bundles,
            ctx['archive'], source_kind='probe_execution' if probe else 'real_execution')
        return summary

    def _reuse_development(self, ctx, bundles, name, *, prefer_success=True):
        """Reuse complete cohorts; coordinated delivery always uses latest results."""
        index_path = ctx['root'] / 'stage_index.json'
        index = read_json(index_path)
        rows, sources = {}, {}
        for stage, entry in reversed(list(index['stages'].items())):
            if entry.get('kind') == 'development_reuse':
                continue
            if entry['phase'] != 'ours_development' or entry['status'] != 'complete' or set(entry['seeds']) != set(self.seeds['development']):
                continue
            needed = {v for v in bundles if v not in rows or
                      prefer_success and not all_development_succeeded(rows[v]['trials'], self.seeds['development'])}
            available = needed & set(entry['candidates'])
            if not available:
                continue
            summary = read_json(entry['summary'])
            for row in summary['candidates']:
                if (row['candidate'] in available and row['complete'] and
                        (row['candidate'] not in rows or
                         prefer_success and all_development_succeeded(row['trials'], self.seeds['development']))):
                    rows[row['candidate']] = row
                    sources[row['candidate']] = stage
        if set(rows) != set(bundles):
            raise ValueError('successful round is missing complete development trials')
        result = {'candidates': [rows[v] for v in bundles], 'candidate_count': len(bundles),
                  'reused_source_stages': sources,
                  'scope': 'Completed full development trials; no new simulator execution. Different source stages use separate resets.'}
        path = ctx['root'] / 'executions' / name / 'iter_summary.json'
        write_json(path, result)
        index['stages'][name] = {'phase': 'ours_development', 'status': 'complete',
            'seeds': list(self.seeds['development']), 'candidates': list(bundles),
            'summary': str(path), 'wall_seconds': 0., 'kind': 'development_reuse',
            'reused_source_stages': sources,
            'results': [{k: row[k] for k in ('candidate', 'trial_count', 'success_count', 'execution_success_count', 'complete')}
                        for row in result['candidates']]}
        write_json(index_path, index)
        return result

    def _probe(self, ctx, scaffold, number, budget, reason):
        # Stable stage identity; completed probes are replayed from shared artifacts on resume.
        key = f'outer_{number:03d}_probe_{fingerprint(reason)[:12]}'
        if key not in budget.state['events'] and budget.remaining('probe') <= 0:
            return False
        budget.reserve(key, 'probe')
        self._execute_archive(ctx, {scaffold['version']: scaffold}, key, probe=True)
        return True

    def _tool_session(self, ctx, number, scaffold, target, budget):
        if self.settings.get('inner_mode') == 'privileged':
            from .inner.loop import PrivilegedInnerLoop
            return PrivilegedInnerLoop(self).run(ctx, number, scaffold, target, budget)
        from .critic import CriticManager
        tid = target['tool_id']
        ctx['scaffold_id'] = scaffold['version']
        base = tool_view(scaffold, ctx['task']['task_id'], tid)
        name = f'outer_{number:03d}_{tid}'
        session = ToolSession(ctx['root'] / 'sessions' / f'{number:03d}', tid, scaffold, base['contexts'], target)
        final_path = ctx['root'] / 'sessions' / f'{number:03d}' / (tid + '_result.json')
        if final_path.exists():
            final = read_json(final_path)
            if final['scaffold_id'] != scaffold['version']:
                raise ValueError('completed tool session scaffold changed')
            # Keep the exact evidence prefix, including session probes, on resume.
            ctx['archive'] = read_json(ctx['root'] / final['archive_file'])
            if final.get('complete_candidate_bundle_id'):
                verify_bundle(read_json(ctx['root'] / 'bundles' / final['complete_candidate_bundle_id'] / 'bundle.json'))
            return final
        reference_check = ctx.get('reference_validation', {}).get(tid)
        if reference_check and reference_check['status'] != 'verified':
            session.state.update(status='deferred', reason=reference_check['status'], reference_check=reference_check)
            return self._finish_session(ctx, number, session, final_path)
        data = scoped_archive(ctx['archive'], base, version=scaffold['version'], latest=True, limit=self.settings['max_cases'])
        if not base['spec']['replayable'] or not any(c.get('input_replayable') for c in data['cases']):
            session.state.update(status='deferred', reason='no compatible replay evidence or non-replayable tool')
            return self._finish_session(ctx, number, session, final_path)
        role = 'tool_' + tid
        tw = self.workspace(ctx['task'], role)
        actor = ctx.setdefault('tool_agents', {}).get(tid)
        if actor is None:
            actor = self.agent_type(self.config, ctx['root'] / 'actors' / role, tw, role, cancelled=self.cancelled)
            ctx['tool_agents'][tid] = actor
        tool_ctx = ctx | {'workspace': tw, 'actor': actor}
        tool_ctx['optimization'] = target['optimization']
        task_doc = ctx['workspace'] / 'inputs/task.md'
        if task_doc.exists():
            self.publish(tw, 'task.md', task_doc.read_text(), text=True)
        tool_ctx['tool_context'] = self.publish(tw, name + '_tool_context.json', {
            'task_id': ctx['task']['task_id'], 'tool_id': tid, 'scaffold_id': scaffold['version'],
            'contract': base['spec'], 'call_contexts': base['contexts'],
            'policy_hash': scaffold['hashes']['policy.py'],
            'caller_context': caller_context(Path(scaffold['files']['policy.py']).read_text(), tid),
            'hypothesis_scope': 'Outer hypothesis originated before scaffold preparation. Verify it against these current consumers and current execution evidence; do not request already implemented repairs.'})
        cw = self.workspace(ctx['task'], 'critic_' + tid)
        agent = self.agent_type(self.config, ctx['root'] / 'actors' / ('critic_' + tid), cw, 'critic', cancelled=self.cancelled)
        manager = CriticManager(ctx['root'] / 'critics', self.settings, ctx['runner'], self.seeds['development'],
            self.publish, cw, agent, ctx['journal'], patterns=ctx['root'] / 'critic_patterns', optimization=target['optimization'])
        critic = manager.prepare(name + '_prepare', base, ctx['archive'], budget)
        session.state['submissions'] = []  # reconstruct from durable stages; budget events remain untouched
        session.state['unresolved_issues'] = []
        session.state['search_history'] = []
        session.state['duplicate_candidates'] = []
        proposals, bundles, reports = {}, {}, {}
        parent = scaffold
        replay_root = ctx['root'] / 'offline' / name
        def rescore():
            epoch = critic_epoch(critic)
            baseline_report = ctx['runner'].evaluate(base, critic['source'], data,
                calibrated=critic['calibrated'], output=replay_root / ('baseline_' + epoch + '.json'),
                baseline=base, calibration_id=critic['calibration_id'], evaluation_spec=critic['evaluation_spec'],
                verified_metrics=critic['checks']['verified_metrics'])
            for version, bundle in bundles.items():
                reports[version] = ctx['runner'].evaluate(tool_view(bundle, ctx['task']['task_id'], tid),
                    critic['source'], data, calibrated=critic['calibrated'],
                    output=replay_root / (version + '_' + epoch + '.json'), baseline=base,
                    calibration_id=critic['calibration_id'], evaluation_spec=critic['evaluation_spec'],
                    verified_metrics=critic['checks']['verified_metrics'])
            return baseline_report
        search = {'selected': None}
        def choose_parent():
            nonlocal search, parent
            search = select_tool(reports, proposals, self.settings, incumbent=search['selected'])
            parent = bundles[search['selected']] if search['selected'] else scaffold

        def revision_evidence():
            return [row | {'candidate_tool_hash': report['identity']['tool'], 'critic_hash': report['identity']['critic']}
                    for report in reports.values() for row in report['rows']]
        baseline_report = rescore()
        for slot in range(self.settings['actor_submissions_per_tool']):
            stage = name + f'_actor_{slot + 1:03d}'
            model_data = split_archive(data['cases'], data['executions'], self.seeds['development'])[0]
            model_ids = {c['id'] for c in model_data['cases']}
            def compact_report(report, label):
                projection = report | {'rows': [r for r in report['rows'] if r['case_id'] in model_ids],
                    'prediction_groups': [g for g in report.get('prediction_groups', [])
                                          if any(e['id'] == g['execution_id'] for e in model_data['executions'])],
                    'controller_case_count': len(report['rows']), 'scope': 'Training rows only; formal aggregate scores computed privately on full controller data'}
                return report_view(projection, max_rows=12, full_report=self.publish(
                    tw, stage + '_' + label + '_full_report.json', projection))
            rejected = critic.get('generation_diagnostics')
            if rejected and not rejected['checks'].get('diagnostic_usable', rejected['checks']['usable']):
                if digest(Path(rejected['source'])) != rejected['code_sha256']:
                    raise ValueError('rejected Critic source changed')
                rejected = {k: rejected[k] for k in ('stage', 'evaluation_spec', 'checks', 'code_sha256', 'scope')} | {
                    'source': self.publish(tw, stage + '_rejected_critic.py', Path(rejected['source']).read_text(), text=True)}
            else:
                rejected = None
            executions = []
            current = latest_archive(ctx['archive'], scaffold['version'])
            for execution in split_archive(current['cases'], current['executions'], self.seeds['development'])[0]['executions']:
                view = public_execution_view(ctx['workspace'], execution, max_bytes=self.settings['max_trace_bytes'])
                if view:
                    paths = view.pop('public_paths', {})
                    trace = paths.get('trace')
                    if trace and (ctx['workspace'] / trace).stat().st_size <= self.settings['max_trace_bytes']:
                        view['full_public_trace'] = self.publish(tw, stage + '_' + execution['id'][:12] + '_trace.json',
                            read_json(ctx['workspace'] / trace))
                    executions.append(view)
            feedback = self.publish(tw, stage + '_context.json', {
                'target': target, 'baseline': {k: base[k] for k in ('tool_id', 'version', 'spec', 'contexts')},
                'tool_context': tool_ctx['tool_context'], 'current_execution_context': executions,
                'search_parent': parent['version'], 'search_decision': search,
                'critic': {k: critic[k] for k in ('status', 'code_sha256', 'evaluation_spec', 'generation_error')} | {
                    'evaluation_support': critic['evaluation_support'],
                    'goal_coverage': critic['goal_coverage'],
                    'lost_verified_metrics': critic['lost_verified_metrics'],
                    'checks': {k: critic['checks'][k] for k in ('usable', 'verified_metrics', 'tested_cases', 'constant_probability')},
                    'diagnostics': self.publish(tw, stage + '_critic_diagnostics.json', {
                        'generation_error': critic['generation_error'], 'independent_checks': critic['checks'],
                        'generation_decision': critic['generation_decision'],
                        'calibration_limits': critic['comparison']['unsupported_reasons'],
                        'rejected_generation': rejected}),
                    'source': self.publish(tw, stage + '_critic.py', Path(critic['source']).read_text(), text=True)},
                'baseline_replay': compact_report(baseline_report, 'baseline'),
                'cases': archive_view(model_data, max_cases=12),
                'allowed_evidence_refs': sorted(evidence_ids(model_data) | (
                    set(target['evidence_refs']) & evidence_ids(split_archive(
                        ctx['archive']['cases'], ctx['archive']['executions'], self.seeds['development'])[0]))),
                'case_data': self.publish(tw, name + '_cases_' + fingerprint(model_data)[:16] + '.json', model_data),
                'reports': {v: compact_report(r, v) for v, r in reports.items()},
                'history': [{k: e[k] for k in ('tool_id', 'outer', 'status', 'candidate', 'scaffold_effect', 'unresolved_issues') if k in e}
                            for e in ctx['ledger'].history() if e.get('outer', 0) < number and e.get('tool_id') == tid][-12:],
                'previous_submissions': [submission_view(s) for s in session.state['submissions'][:slot]],
                'closure_requirement': 'At least one substantive changed candidate must undergo complete paired Replay and Critic evaluation. Handoffs do not fulfil this obligation.',
                'exit_feedback': session.state['search_history'],
                'remaining_submissions': self.settings['actor_submissions_per_tool'] - slot})
            tool_ctx['archive'] = ctx['archive']
            submission = self._submit(tool_ctx, stage, budget, 'actor', parent=parent, tool_id=tid, feedback=feedback)
            tool_ctx.pop('repair_draft', None)
            # Record actual immutable stage results; repeated reconstruction does not append twice.
            session.state['submissions'] = [s for s in session.state['submissions'] if s['stage'] != stage] + [submission]
            session.state['status'] = 'searching'; session.save()
            ctx['ledger'].record(stage, {'tool_id': tid, 'outer': number, 'status': submission['status'],
                'parent_tool_version': parent['hashes'][f'tools/{tid}.py'], 'submission': submission})
            if submission.get('handoff'):
                handoff = submission['handoff']; action = handoff['action']
                if action == 'critic_repair':
                    critic = manager.prepare(stage + '_critic_repair', base, ctx['archive'], budget,
                                             revise=True, revision_evidence=revision_evidence(),
                                             revision_reason=json.dumps({key: handoff[key] for key in
                                                 ('reason', 'evidence', 'evidence_refs')}, ensure_ascii=False))
                    baseline_report = rescore()
                    choose_parent()
                    continue
                if action == 'collect_evidence':
                    session.state['status'] = 'boundary_failed'
                    session.state['unresolved_issues'].append(handoff)
                    break
                session.state['unresolved_issues'].append(handoff)
                if action in ('policy_repair', 'boundary_repair'):
                    session.state['status'] = 'boundary_failed'
                    # A boundary failure does not fulfil the Replay obligation.
                    break
                if not reports:
                    session.state['search_history'].append({'stage': stage,
                        'rejected_exit': 'No changed candidate Replay exists. Submit an evidence-grounded candidate or a structured boundary failure.'})
                    continue
                session.state['status'] = 'stopped'
                break
            if not submission.get('bundle'):
                if submission.get('repair_draft'):
                    tool_ctx['repair_draft'] = submission['repair_draft']
                continue
            bundle = submission['bundle']
            # The candidate was edited from previous tool code but is structurally a fork of S_r.
            verify_single_tool_diff(Path(bundle['files']['policy.py']).parent, scaffold, tid)
            digest_candidate = semantic_digest(bundle['files'][f'tools/{tid}.py'])
            if digest_candidate in {semantic_digest(parent['files'][f'tools/{tid}.py']),
                                    semantic_digest(scaffold['files'][f'tools/{tid}.py'])}:
                session.state['search_history'].append({'stage': stage,
                    'rejected_candidate': 'No substantive candidate change from the search parent or fixed original baseline. This is not Replay closure.'})
                session.save()
                if reports:
                    session.state['stop_reason'] = 'unchanged_tool'
                    break
                continue
            duplicates = [v for v, b in bundles.items() if semantic_digest(b['files'][f'tools/{tid}.py'])
                          == semantic_digest(bundle['files'][f'tools/{tid}.py'])]
            if duplicates:
                session.state['duplicate_candidates'].append({'stage': stage, 'duplicate_of': duplicates[0]})
                session.save()
                continue
            version = bundle['version']
            edited_parent_version = parent['version']
            bundles[version] = bundle; proposals[version] = submission['proposal']; parent = bundle
            baseline_report = rescore()
            report = reports[version]
            revision_reason = critic_revision_reason(report, critic['evaluation_spec'], model_ids,
                                                     self.settings['critic_min_coverage'],
                                                     parent_report=reports.get(edited_parent_version),
                                                     goal_coverage=critic['goal_coverage'])
            if revision_reason:
                remaining = budget.remaining('critic', tid)
                revision_stage = stage + '_critic_blindspot'
                saved_revision = manager.root / 'stages' / (revision_stage + '.json')
                if saved_revision.exists():
                    remaining = read_json(saved_revision)['generation_decision']['remaining_budget_before']
                session.state['search_history'].append({'stage': stage, 'critic_revision_reason': revision_reason,
                    'critic_updates_remaining': remaining, 'critic_update_blocked': None if remaining else 'critic budget exhausted'})
                if remaining or saved_revision.exists():
                    critic = manager.prepare(revision_stage, base, ctx['archive'], budget,
                                             revise=True, revision_evidence=revision_evidence(), revision_reason=revision_reason)
                    baseline_report = rescore()
            choose_parent()
            session.state['search_history'].append({'stage': stage, 'selected_parent': parent['version'],
                                                     'decision': search, 'critic': critic['code_sha256']})
            session.save()
        selected = select_tool(reports, proposals, self.settings, incumbent=search['selected'])
        if selected['status'] == 'exploration':
            if critic['lost_verified_metrics']:
                selected['risks'].append('lost_verified_capability_checks')
            if critic['goal_coverage']['unknown_targets']:
                selected['risks'].append('uncovered_evaluation_targets')
        boundary_failed = session.state['status'] == 'boundary_failed'
        selection_status = selected['status']
        if boundary_failed:
            # Candidate delivery and unresolved boundary repair are independent.
            selected = selected | {'status': 'boundary_failed',
                'reason': 'boundary repair required; eligible candidate remains deliverable for outer exploration'}
        session.state.update(selected, candidate_versions=list(bundles), critic=critic,
            selection_status=selection_status, evaluation_completed=bool(reports),
            boundary_status='needs_outer_repair' if boundary_failed else 'unchanged',
            delivery_status='candidate_ready' if selected['selected'] else 'no_eligible_candidate',
            valid_replay_candidate_count=sum(r['candidate_valid_count'] > 0 and not r['tool_errors']
                and not r['hard_errors'] and r['readiness']['status'] == 'ok' for r in reports.values()),
            offline_replay_reports={v: str(replay_root / (v + '_' + critic_epoch(critic) + '.json')) for v in reports},
            selected_report=reports.get(selected['selected']),
            complete_candidate_bundle_id=selected['selected'])
        session.state['closure_status'] = ('boundary_failed' if boundary_failed else
                                         'completed' if reports else 'inner_incomplete')
        return self._finish_session(ctx, number, session, final_path)

    def _finish_session(self, ctx, number, session, path):
        archive_file = f'sessions/{number:03d}/{session.state["tool_id"]}_archive.json'
        write_json(ctx['root'] / archive_file, ctx['archive'])
        session.state['archive_file'] = archive_file
        session.save(); write_json(path, session.state)
        return session.state

    def _promote(self, task, bundle, critics, validation):
        if validation['success_count'] == 0:
            return
        with self.guard:
            name = behavior_signature(bundle)[:16]
            destination = self.skills / task['task_id'] / name
            if destination.exists():
                if read_json(destination / 'provenance.json')['bundle_hashes'] != bundle['hashes']:
                    raise ValueError('skill promotion changed')
                return
            destination.parent.mkdir(parents=True, exist_ok=True)
            temporary = destination.with_name(name + '.pending')
            if temporary.exists():
                shutil.rmtree(temporary)
            stage_bundle(bundle, temporary)
            for key in ('runtime.py', 'pose_api.py', 'code.py'):
                if key not in bundle['files']:
                    continue
                shutil.copyfile(bundle['files'][key], temporary / key)
            context = read_json(Path(bundle['code'] + '.context.json'))
            original_workspace = Path(context['working_directory'])
            shutil.copytree(original_workspace, temporary / 'workspace')
            write_json(temporary / 'code.py.context.json', {
                'working_directory': str(destination / 'workspace'),
                'import_directory': str(destination / 'workspace' / Path(context['import_directory']).relative_to(original_workspace))})
            write_json(temporary / 'bundle.json', bundle | {'files': {k: str(destination / k) for k in bundle['files']}})
            snapshots = {}
            for tid, critic in critics.items():
                path = temporary / 'critics' / tid / 'critic.py'
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(critic['source'], path)
                write_json(path.with_name('state.json'), {
                    k: critic[k] for k in ('tool_id', 'contexts', 'status', 'code_sha256',
                        'evaluation_spec', 'evaluation_spec_hash', 'checks', 'calibration_id')})
                snapshots[tid] = {k: critic[k] for k in ('contexts', 'status', 'code_sha256', 'calibration_id')}
            write_json(temporary / 'provenance.json', {'task_id': task['task_id'], 'version': bundle['version'],
                'bundle_hashes': bundle['hashes'], 'critics': snapshots, 'validation_success_rate': validation['success_rate'],
                'scope': 'Complete policy; transfer must establish new context and task validation'})
            task_root = self.root / 'tasks' / task['task_id']
            if (task_root / 'ledger').exists():
                if getattr(self, 'settings', {}).get('inner_mode') == 'privileged':
                    # Inner reasoning may quote exact teacher measurements.
                    # Keep that audit in this task, not in transferable skills.
                    # Publish only controller-owned identity/outcome fields.
                    for path in sorted((task_root / 'ledger').glob('*.json')):
                        event = read_json(path)
                        write_json(temporary / 'lineage' / path.name, {
                            k: event[k] for k in ('tool_id', 'outer', 'status', 'candidate',
                                'parent_tool_version', 'scaffold_effect', 'incumbent_effect',
                                'local_selection_status', 'evaluation_status', 'boundary_status',
                                'closure_status') if k in event})
                else:
                    shutil.copytree(task_root / 'ledger', temporary / 'lineage')
            if getattr(self, 'settings', {}).get('inner_mode') != 'privileged' and (task_root / 'critic_patterns').exists():
                shutil.copytree(task_root / 'critic_patterns', temporary / 'critic_patterns')
            relocate_skill(temporary, destination=destination)
            temporary.replace(destination)

    def _protocol_compatible(self, previous, current):
        stable = lambda p: {k:v for k,v in p.items() if k != 'implementation_fingerprint'}
        return previous == current or (getattr(self, 'revalidate_failed_submissions', False)
                                       and stable(previous) == stable(current))

    def _record_protocol(self, task_root):
        protocol = self.protocol()
        protocol_path = task_root / 'protocol.json'
        if protocol_path.exists():
            previous = read_json(protocol_path)
            if previous != protocol:
                if not self._protocol_compatible(previous, protocol):
                    raise ValueError('Ours protocol/settings changed; use a new output directory')
                # An explicitly recorded debugging implementation repair can
                # continue a checkpoint. Seeds, method settings and Fix import
                # identity still cannot change under that exception.
                archive = task_root/'protocol_history'/(fingerprint(previous)+'.json')
                if not archive.exists():
                    write_json(archive, previous)
        write_json(protocol_path, protocol)

    def task(self, task, executor):
        task_root = self.root / 'tasks' / task['task_id']
        workspace = self.workspace(task, 'actor')
        self._record_protocol(task_root)
        runner = self.runners.setdefault(task_root, self.offline_type(self.settings, cancelled=self.cancelled))
        ctx = {'root': task_root, 'task': task, 'executor': executor, 'workspace': workspace, 'runner': runner,
               'actor': self.agent_type(self.config, task_root / 'actors/actor', workspace, 'actor', cancelled=self.cancelled),
               'archive': {'cases': [], 'executions': []},
               'journal': Journal(task_root / 'model_stages', cancelled=self.cancelled),
               'ledger': ToolEvolutionLedger(task_root / 'ledger')}
        patterns = task_root / 'critic_patterns'
        if self.settings.get('inner_mode') != 'privileged' and not patterns.exists():
            patterns.mkdir(parents=True)
            for path in (task_root / 'initial-skills').glob('*/*/critic_patterns/*'):
                if path.is_dir() and not (patterns / path.name).exists():
                    shutil.copytree(path, patterns / path.name)
        if self.settings.get('bootstrap_fix'):
            from .bootstrap import prepare
            initial = prepare(workspace, task_root, self.settings['bootstrap_fix'], self.settings)
        else:
            scene = task_root / 'scene.py'
            if not scene.exists(): scene.write_text('get_env_observation()\nRESULT = False\n')
            self._evaluate(task_root, executor, {'scene': scene}, 'scene', 'ours_development', workspace=workspace)
            budget = Budget(task_root / 'initial_budget.json', {'initial': 1 + self.settings['initialization_repairs']})
            initial = None; feedback = None
            for slot in range(1 + self.settings['initialization_repairs']):
                stage = f'initial_{slot:03d}'
                try:
                    submission = self._submit(ctx, stage, budget, 'initial', feedback=feedback)
                except ModelStageTimeout as error:
                    # Initialization is the pre-outer boundary.  A timed out
                    # attempt consumes its slot and advances to the next
                    # bounded repair attempt; it never re-enters the stage.
                    submission = {'stage': stage, 'status': 'timeout',
                                  'error': str(error), 'timeout_stage': error.stage,
                                  'timeout_details': error.details}
                if submission.get('bundle'):
                    initial = submission['bundle']; break
                feedback = self.publish(workspace, stage + '_error.json', submission)
            if initial is None:
                raise ValueError('initialization repair budget exhausted without executable policy')
        initial_result = self._execute_archive(ctx, {initial['version']: initial}, 'initial')
        best_development = best_observed(None, {r['candidate']: r for r in initial_result['candidates']}, 'initial')
        incumbent, pending, history = initial, [], []
        ctx['source_bundles'] = {initial['version']: initial}
        for number in range(1, self.settings['outer_rounds'] + 1):
            if self.cancelled.is_set(): raise InterruptedError('cancelled')
            round_path = task_root / 'rounds' / f'{number:03d}.json'
            if round_path.exists():
                state = read_json(round_path)
                if state['baseline'] != incumbent['version']:
                    raise ValueError('round parent changed')
                incumbent = verify_bundle(read_json(task_root / 'bundles' / state['retained'] / 'bundle.json'))
                best_development = state.get('best_development', best_development)
                ctx['archive'] = read_json(task_root / 'rounds' / f'{number:03d}_archive.json')
                for version in state.get('available_source_versions', state['evaluated']):
                    ctx['source_bundles'][version] = verify_bundle(read_json(
                        task_root / 'bundles' / version / 'bundle.json'))
                pending = state['pending_policy_repairs']; history.append(state)
                if state['stop_reason']: break
                continue
            baseline = incumbent
            ctx.pop('development_success', None)
            ctx.pop('eligible_tool_ids', None)
            ctx['prior_inner_attempted'] = any(s.get('submissions') for h in history for s in h['sessions'].values())
            budget = Budget(task_root / 'rounds' / f'{number:03d}_budget.json', {
                'plan': 1, 'policy': self.settings['policy_repairs_per_outer'], 'probe': self.settings['probes_per_outer'],
                'scaffold': self.settings['scaffold_controls_per_outer'],
                'actor': (self.settings['inner_rounds_per_direction'] if self.coordinated() else self.settings['actor_submissions_per_tool']),
                'inner_selection': self.settings['inner_rounds_per_direction'],
                **({'integration': self.settings['outer_integration_submissions'],
                    'integration_simulation': 1,
                    'outer_selection': self.settings['outer_integration_submissions']}
                   if self.coordinated() else {}),
                **({'inner_simulation': self.settings['inner_simulations_per_tool']}
                   if self.settings.get('inner_mode') == 'privileged' else {'critic': self.settings['critic_updates_per_tool']})})
            try:
                plan = self._plan(ctx, number, baseline, budget, pending)
                source = ctx.get('skeleton_source', baseline)
                scaffold, plan, references = self._prepare_scaffold(ctx, number, source, plan, budget, pending)
                if behavior_signature(scaffold) == behavior_signature(baseline):
                    scaffold = baseline
                if ctx.get('preflight_scaffold') != scaffold['version']:
                    self._preflight_scaffold(ctx, scaffold, plan, references, number, budget)
                if not ctx.get('development_success'):
                    plan = self._ensure_actionable_targets(ctx, scaffold, plan, number, budget)
                if self.coordinated():
                    from .coordination import inner_decision
                    plan['inner_decision'] = inner_decision(plan, required=self._inner_required(ctx))
                    if plan['tool_targets']:
                        ctx['eligible_tool_ids'] = sorted(self._package_eligible_tools(ctx, scaffold))
            except ModelStageTimeout as error:
                state = {'round': number, 'baseline': baseline['version'],
                    'scaffold': baseline['version'], 'retained': baseline['version'],
                    'sessions': {}, 'deferred': [], 'evaluated': [],
                    'pending_policy_repairs': pending,
                    'stop_reason': 'outer round limit' if number == self.settings['outer_rounds'] else None,
                    'recoverable_failure': 'model_stage_timeout',
                    'timeout_stage': error.stage, 'timeout_details': error.details,
                    'best_development': best_development, 'budget': budget.state,
                    'inner_obligation': {'status': 'outer_timeout_before_inner',
                                         'completed_sessions': 0}}
                write_json(task_root / 'rounds' / f'{number:03d}_archive.json', ctx['archive'])
                write_json(round_path, state)
                history.append(state)
                # This round consumed its plan/preparation attempt. Resume at
                # the next outer round with the same delivered incumbent.
                continue
            except GenerationExhausted as error:
                # Generation exhaustion consumes this outer round, including
                # the first one.  The imported Fix/current incumbent remains
                # the delivery fallback, and the next outer round receives a
                # fresh bounded budget.  Never turn a recoverable stage into a
                # task-level exception merely because no prior round exists.
                state = {'round': number, 'baseline': baseline['version'],
                    'scaffold': baseline['version'], 'retained': baseline['version'],
                    'sessions': {}, 'deferred': [], 'evaluated': [],
                    'pending_policy_repairs': pending,
                    'stop_reason': 'outer round limit' if number == self.settings['outer_rounds'] else None,
                    'recoverable_failure': 'generation_exhausted',
                    'generation_failure': {'type': type(error).__name__, 'error': str(error)},
                    'best_development': best_development,
                    'budget': budget.state,
                    'inner_obligation': {'status': 'not_started_generation_exhausted',
                        'completed_sessions': 0}}
                write_json(task_root / 'rounds' / f'{number:03d}_archive.json', ctx['archive'])
                write_json(round_path, state)
                history.append(state)
                continue
            # The caller/contracts are fixed inside a session. Later sessions
            # inherit the preceding delivered tool package rather than reset it.
            targets, deferred = ([], []) if ctx.get('development_success') else admit(plan['tool_targets'], scaffold['registry'],
                min(self.settings['max_tools_per_outer'], self.settings['tool_candidates_per_outer']), ctx['ledger'].priorities(),
                joint_scope=self.settings.get('inner_mode') == 'privileged',
                eligible=ctx.get('eligible_tool_ids') if self.settings.get('inner_mode') == 'privileged'
                         and (self.settings['inner_loop_required'] or self.coordinated()) else None)
            ctx['integration_prepared_issue_ids'] = [fingerprint(issue) for issue in pending]
            sessions = {}; pending = list(pending) if self.coordinated() else []; boundary_return = None
            session_parent = scaffold
            ctx['offline_capture_scaffold'] = scaffold
            for index, target in enumerate(targets):
                try:
                    session = self._tool_session(ctx, number, session_parent, target, budget)
                except ModelStageTimeout as error:
                    state = {'round': number, 'baseline': baseline['version'],
                        'scaffold': baseline['version'], 'retained': baseline['version'],
                        'sessions': sessions, 'deferred': deferred, 'evaluated': [],
                        'pending_policy_repairs': pending,
                        'stop_reason': 'outer round limit' if number == self.settings['outer_rounds'] else None,
                        'recoverable_failure': 'model_stage_timeout',
                        'timeout_stage': error.stage, 'timeout_details': error.details,
                        'best_development': best_development, 'budget': budget.state,
                        'inner_obligation': {'status': 'outer_timeout_during_inner',
                                             'completed_sessions': sum(bool(s.get('submissions')) for s in sessions.values())}}
                    write_json(task_root / 'rounds' / f'{number:03d}_archive.json', ctx['archive'])
                    write_json(round_path, state)
                    history.append(state)
                    break
                sessions[target['tool_id']] = session
                if not self.coordinated() and self.settings.get('inner_mode') == 'privileged' and session.get('complete_candidate_bundle_id'):
                    session_parent = verify_bundle(read_json(task_root / 'bundles' /
                        session['complete_candidate_bundle_id'] / 'bundle.json'))
                pending.extend(i | {'tool_id': target['tool_id'], 'failed_optimization': target.get('optimization')}
                    for i in session.get('unresolved_issues', []) if i['action'] in ('policy_repair', 'boundary_repair'))
                if session.get('submissions') and self.settings.get('inner_mode') == 'privileged':
                    versions = {session_parent['version']}
                    success = recorded_development_success(ctx['root'], versions, self.seeds['development'])
                    if success: ctx['development_success'] = success
                if session.get('development_complete') or ctx.get('development_success'):
                    break
                if not self.coordinated() and self.settings.get('inner_mode') == 'privileged' and any(
                        issue['action'] == 'boundary_repair' for issue in session.get('unresolved_issues', [])):
                    # Only host-validated handoffs reach unresolved_issues.
                    # The caller remains frozen inside this session. A
                    # coordinated round hands it to the outer integration stage.
                    boundary_return = {'action': 'boundary_repair', 'tool_id': target['tool_id']}
                    deferred.extend(t | {'reason': 'return to outer loop after validated boundary repair',
                                         'boundary_tool_id': target['tool_id']} for t in targets[index + 1:])
                    break
            if history and history[-1].get('round') == number and history[-1].get('recoverable_failure') == 'model_stage_timeout':
                continue
            development_complete = bool(ctx.get('development_success')) or any(s.get('development_complete') for s in sessions.values())
            blockers = [{'tool_id': tid, 'reason': s.get('reason'), 'reference_check': s.get('reference_check')}
                        for tid, s in sessions.items() if s['status'] == 'deferred' and not s.get('submissions')]
            if not targets and not ctx.get('development_success'):
                blockers.extend({'source_ref': c['source_ref'], 'reason': c['reason'], 'blocker': c.get('blocker')}
                                for c in plan.get('tool_candidates', []) if c['disposition'] in {'blocked', 'not_relevant'})
                if not ctx['catalogue']['entries']:
                    blockers.append({'reason': 'source inventory has no computational tool candidates',
                                     'inventory_id': ctx['catalogue']['inventory_id']})
            if self.coordinated() and not sessions and not self._inner_required(ctx):
                obligation = {'scaffold_id': scaffold['version'], 'minimum': 0, 'required': False,
                    'status': 'not_requested', 'completed_sessions': 0, 'actor_attempts': 0,
                    'reason': plan['inner_decision']['reason']}
                write_json(task_root / 'rounds' / f'{number:03d}_obligation.json', obligation)
            elif development_complete and ctx.get('prior_inner_attempted') and not any(s.get('closure_status') == 'completed' for s in sessions.values()):
                obligation = {'scaffold_id': scaffold['version'], 'minimum': 0, 'required': False,
                    'status': 'not_required_development_success', 'completed_sessions': 0,
                    'actor_attempts': sum(len(s.get('submissions', [])) for s in sessions.values()),
                    'reason': 'Mandatory prior inner stage was attempted; actual public evolution cohort is already successful.',
                    'development_success': ctx.get('development_success') or next(s['development_completion'] for s in sessions.values() if s.get('development_completion'))}
                write_json(task_root / 'rounds' / f'{number:03d}_obligation.json', obligation)
            else:
                obligation = InnerObligation(task_root / 'rounds' / f'{number:03d}_obligation.json', scaffold['version'],
                    1 if development_complete or boundary_return else self.settings['min_tool_sessions_per_outer'], self._inner_required(ctx)).finish(
                        sessions, blockers, eligible_targets=list(sessions) if development_complete or boundary_return else ctx.get('eligible_tool_ids'), budget=budget,
                        development_success=(ctx.get('development_success') or next((s.get('development_completion') for s in sessions.values() if s.get('development_completion')), None))
                            if development_complete and ctx.get('prior_inner_attempted') else None)
            if self.coordinated() and boundary_return and obligation.get('actor_attempts'):
                obligation['status'] = 'returned_to_outer'
                obligation['scope'] = 'Validated inner handoff, not a claim of successful tool optimization.'
                write_json(task_root / 'rounds' / f'{number:03d}_obligation.json', obligation)
            bundles = {baseline['version']: baseline, scaffold['version']: scaffold}
            for session in sessions.values():
                if session.get('complete_candidate_bundle_id'):
                    name = session['complete_candidate_bundle_id']
                    bundles[name] = verify_bundle(read_json(task_root / 'bundles' / name / 'bundle.json'))
            integration = None
            integrated_id = None
            if self.coordinated():
                from .multicandidate import generate_and_execute, choose_program
                pending = list({fingerprint(issue): issue for issue in pending}.values())
                try:
                    candidates, execution = generate_and_execute(self, ctx, number, scaffold,
                        baseline, sessions, pending, budget)
                except ModelStageTimeout as error:
                    state = {'round': number, 'baseline': baseline['version'],
                        'scaffold': scaffold['version'], 'retained': baseline['version'],
                        'sessions': sessions, 'deferred': deferred, 'evaluated': [],
                        'pending_policy_repairs': pending,
                        'stop_reason': 'outer round limit' if number == self.settings['outer_rounds'] else None,
                        'recoverable_failure': 'model_stage_timeout',
                        'timeout_stage': error.stage, 'timeout_details': error.details,
                        'best_development': best_development, 'budget': budget.state,
                        'inner_obligation': obligation}
                    write_json(task_root / 'rounds' / f'{number:03d}_archive.json', ctx['archive'])
                    write_json(round_path, state)
                    history.append(state)
                    continue
                except GenerationExhausted as error:
                    state = {'round': number, 'baseline': baseline['version'],
                        'scaffold': scaffold['version'], 'retained': baseline['version'],
                        'sessions': sessions, 'deferred': deferred, 'evaluated': [],
                        'pending_policy_repairs': pending,
                        'stop_reason': 'outer round limit' if number == self.settings['outer_rounds'] else None,
                        'recoverable_failure': 'generation_exhausted',
                        'generation_failure': {'type': type(error).__name__, 'error': str(error)},
                        'best_development': best_development, 'budget': budget.state,
                        'inner_obligation': obligation}
                    write_json(task_root / 'rounds' / f'{number:03d}_archive.json', ctx['archive'])
                    write_json(round_path, state)
                    history.append(state)
                    continue
                bundles.update(candidates)
                try:
                    selection = choose_program(self, ctx, number, candidates, execution, budget)
                except ModelStageTimeout as error:
                    state = {'round': number, 'baseline': baseline['version'],
                        'scaffold': scaffold['version'], 'retained': baseline['version'],
                        'sessions': sessions, 'deferred': deferred, 'evaluated': [],
                        'pending_policy_repairs': pending,
                        'stop_reason': 'outer round limit' if number == self.settings['outer_rounds'] else None,
                        'recoverable_failure': 'model_stage_timeout',
                        'timeout_stage': error.stage, 'timeout_details': error.details,
                        'best_development': best_development, 'budget': budget.state,
                        'inner_obligation': obligation}
                    write_json(task_root / 'rounds' / f'{number:03d}_archive.json', ctx['archive'])
                    write_json(round_path, state)
                    history.append(state)
                    continue
                except GenerationExhausted as error:
                    state = {'round': number, 'baseline': baseline['version'],
                        'scaffold': scaffold['version'], 'retained': baseline['version'],
                        'sessions': sessions, 'deferred': deferred, 'evaluated': [],
                        'pending_policy_repairs': pending,
                        'stop_reason': 'outer round limit' if number == self.settings['outer_rounds'] else None,
                        'recoverable_failure': 'generation_exhausted',
                        'generation_failure': {'type': type(error).__name__, 'error': str(error)},
                        'best_development': best_development, 'budget': budget.state,
                        'inner_obligation': obligation}
                    write_json(task_root / 'rounds' / f'{number:03d}_archive.json', ctx['archive'])
                    write_json(round_path, state)
                    history.append(state)
                    continue
                integrated_id = selection['selected']
                integration = {'status': 'completed', 'delivered': integrated_id,
                    'candidates': list(candidates), 'selection': selection, 'execution': execution,
                    'review': execution['reviews'][integrated_id]}
                unresolved = set(integration['review']['unresolved_issue_ids'])
                pending = [issue for issue in pending if fingerprint(issue) in unresolved]
                actual = execution['native_results']
                actual_rows = {row['candidate']: row for row in actual['candidates']}
                result = self._reuse_development(ctx, {name: bundles[name] for name in
                    dict.fromkeys([baseline['version'], scaffold['version'], *candidates])},
                    f'outer_{number:03d}', prefer_success=False)
                ctx.pop('development_success', None)
                development_complete = all_development_succeeded(actual_rows[integrated_id]['trials'],
                    self.seeds['development'])
            else:
                result = (self._reuse_development(ctx, bundles, f'outer_{number:03d}') if development_complete
                          else self._execute_archive(ctx, bundles, f'outer_{number:03d}'))
            rows = {r['candidate']: r for r in result['candidates']}
            continuous = self.settings.get('inner_mode') == 'privileged'
            retained = (continuation_head(baseline['version'], scaffold['version'], sessions, rows,
                                          integrated_id=integrated_id)
                        if continuous else promote(baseline['version'], rows, scaffold_id=scaffold['version'],
                            tool_candidates=[s['complete_candidate_bundle_id'] for s in sessions.values()
                                             if s.get('complete_candidate_bundle_id')]))
            best_development = best_observed(best_development, rows, f'outer_{number:03d}')
            incumbent = bundles[retained]
            ctx['source_bundles'].update(bundles)
            if continuous:
                # Earlier inner drafts can contain useful ideas even when a
                # later draft was delivered. Admit only sealed, fully measured
                # packages; use recorded sessions, never future filesystem globs.
                for session in sessions.values():
                    for version, path in session.get('offline_replay_reports', {}).items():
                        measured = read_json(path)
                        if (measured.get('candidate_valid_count', 0) > 0
                                and not measured.get('hard_errors') and not measured.get('tool_errors')):
                            ctx['source_bundles'][version] = verify_bundle(read_json(
                                task_root / 'bundles' / version / 'bundle.json'))
            feedback = execution_feedback(baseline['version'], scaffold['version'], rows, sessions, retained,
                                          continuation=continuous)
            if self.coordinated():
                from .inner.selection import paired
                for tid, outcome in feedback['tools'].items():
                    outcome['program_outcomes'] = {}
                    for version in integration['candidates']:
                        choice = integration['execution']['provenance'][version]['tool_variants'].get(tid)
                        actual_hash = bundles[version]['hashes'][f'tools/{tid}.py']
                        original = ctx['source_bundles'].get(choice)
                        outcome['program_outcomes'][version] = {
                            'declared_tool_variant': choice,
                            'exact_variant': bool(original and actual_hash == original['hashes'][f'tools/{tid}.py']),
                            'actual_tool_hash': actual_hash,
                            'comparison': paired(rows[scaffold['version']], rows[version], tool_id=tid,
                                                 executions=ctx['archive']['executions']),
                            'scope': 'Invocation and complete-program outcomes; multiple edits prevent unique causal attribution.'}
            for tid, outcome in feedback['tools'].items():
                ctx['ledger'].record(f'outer_{number:03d}_{tid}_outcome', outcome | {'outer': number})
                critic = outcome.get('critic')
                if outcome.get('prediction_mismatch') and critic:
                    path = task_root / 'critics' / tid / critic['context_id'] / 'state.json'
                    write_json(path, read_json(path) | {'status': 'needs_revision', 'revision_reason': 'paired execution prediction mismatch; investigate attribution'})
            stop = None
            if self.settings.get('inner_mode') == 'privileged' and (
                    development_complete or all_development_succeeded(rows[retained]['trials'], self.seeds['development'])):
                stop = 'all development scenes succeeded; pending issues remain recorded'
            elif self.settings.get('inner_mode') != 'privileged' and all_development_succeeded(rows[retained]['trials'], self.seeds['development']):
                stop = 'all development scenes succeeded; pending issues remain recorded'
            elif len(bundles) == 1 and not pending:
                stop = 'no feasible candidate or evidence-backed progress'
            elif number == self.settings['outer_rounds']:
                stop = 'outer round limit'
            state = {'round': number, 'baseline': baseline['version'], 'scaffold': scaffold['version'],
                'retained': retained, 'sessions': sessions, 'deferred': deferred, 'feedback': feedback,
                'evaluated': list(rows), 'offline_candidates': [v for session in sessions.values()
                    for v in session.get('complete_candidate_bundle_ids', [])], 'pending_policy_repairs': pending, 'stop_reason': stop, 'budget': budget.state}
            state['best_development'] = best_development
            if integration is not None:
                state['outer_integration'] = integration
                state['inner_decision'] = plan['inner_decision']
            if continuous:
                state['skeleton_selection'] = ctx['skeleton_selection']
                state['available_source_versions'] = list(ctx['source_bundles'])
            if boundary_return:
                state['inner_exit'] = boundary_return
            if development_complete or integration is not None:
                state['reused_development_trials'] = result['reused_source_stages']
            state['inner_obligation'] = obligation
            write_json(task_root / 'rounds' / f'{number:03d}_archive.json', ctx['archive'])
            write_json(round_path, state); history.append(state)
            if stop: break
        # Final pure recalibration: no model request and no validation leakage.
        def final_critics(bundle):
            if self.settings.get('inner_mode') == 'privileged':
                return {}
            from .critic import CriticManager
            critics = {}
            for tid in bundle['registry']['tools']:
                cw = self.workspace(task, 'critic_' + tid)
                agent = self.agent_type(self.config, task_root / 'actors' / ('critic_' + tid), cw, 'critic', cancelled=self.cancelled)
                manager = CriticManager(task_root / 'critics', self.settings, runner, self.seeds['development'],
                    self.publish, cw, agent, ctx['journal'], patterns=patterns)
                budget = Budget(task_root / 'final_critic_budget.json', {'critic': 0})
                critics[tid] = manager.prepare('final_' + bundle['version'] + '_' + tid,
                    tool_view(bundle, task['task_id'], tid), ctx['archive'], budget, generate=False)
            return critics
        critics = final_critics(incumbent)
        codes = {b['version']: Path(b['code']) for b in (initial, incumbent)}
        evaluation = evaluate_frozen_policies(
            lambda codes, seeds, path, phase: self._evaluate(task_root, executor, codes, path.name, phase),
            codes, initial=initial['version'], final=incumbent['version'],
            validation_seeds=self.seeds['validation'], evaluation_seeds=self.seeds['evaluation'],
            validation_path=task_root / 'executions/validation',
            heldout_path=task_root / 'executions/heldout',
            validation_phase='ours_validation', heldout_phase='ours_heldout')
        validation, heldout = evaluation['validation'], evaluation['heldout']
        rows = {r['candidate']: r for r in validation['candidates']}
        selection = {k: evaluation[k] for k in ('selection_method', 'selection_scores',
            'selection_score_fields', 'winner', 'validation_winner', 'heldout_not_evaluated')}
        selected = incumbent if selection['winner'] == incumbent['version'] else initial
        if selected['version'] != incumbent['version']: critics = final_critics(selected)
        self._promote(task, selected, critics, rows[selected['version']])
        selected_heldout = evaluation['selected_result']
        report = {'architecture': 'ours', 'protocol': self.protocol(), 'selected': selected, 'history': history,
                  'validation': validation, 'heldout': heldout, 'evaluation_selection': selection,
                  **({'inner_protocol': 'privileged', 'policy_selection': {
                      'continuation': 'agent_selected_skeleton',
                      'final_selection': selection['selection_method'],
                      'best_development': best_development,
                      'score_diagnostics': ['success_count', 'reward_sum', 'execution_success_count'],
                      'reject_seed_regressions': False, 'require_complete_same_seed_cohort': True}}
                     if self.settings.get('inner_mode') == 'privileged' else {'critics': critics}),
                  'costs': self._costs(task_root)}
        obligations = [r['inner_obligation'] for r in history]
        report['mechanism_acceptance'] = {
            'passed': bool(obligations) and (any(o['status'] == 'completed' for o in obligations)
                      or all(o['status'] == 'not_requested' and not o.get('required') for o in obligations))
                      and not any(o['status'] == 'inner_incomplete' for o in obligations),
            'completed_tool_sessions': sum(o['completed_sessions'] for o in obligations),
            'incomplete_outer_rounds': [r['round'] for r in history if r['inner_obligation']['status'] == 'inner_incomplete'],
            'scope': 'Requested Replay closure and controller invariants, including valid outer-only rounds; not proof of tool optimization or task-performance advantage'}
        if self.coordinated():
            report['outer_flow'] = 'coordinated'
            report['mechanism_acceptance']['passed'] = (
                bool(obligations) and (any(o.get('actor_attempts', 0) for o in obligations)
                    or all(o['status'] == 'not_requested' and not o.get('required') for o in obligations))
                and all(r.get('outer_integration', {}).get('status') == 'completed' for r in history)
                and not any(o['status'] == 'inner_incomplete' for o in obligations))
            report['mechanism_acceptance']['scope'] = (
                'Outer edit -> optional evidence-grounded inner attempt/validated return -> '
                'outer integration -> exact-version native testing; valid outer-only rounds '
                'do not claim tool optimization. Missing replay coverage stays unknown.')
        write_json(task_root / 'report.json', report)
        document = single_task_document(task_name=task['task_id'], model=self.config['model']['name'],
            trials=selected_heldout['trials'], git_commit='', git_dirty=True,
            elapsed_time_s=sum(t.get('execution_wall_seconds', 0.) for t in selected_heldout['trials']),
            architecture='ours', protocol='ours_heldout', artifacts={'selected_bundle': str(task_root / 'bundles' / selected['version'])})
        write_json(task_root / 'selected_result.json', document)

    def protocol(self):
        sources = {str(p.relative_to(Path(__file__).parent)): digest(p) for p in Path(__file__).parent.rglob('*')
                   if p.is_file() and p.suffix in ('.py', '.md') and p.parent.name != '__pycache__' and p.name not in ('README.md', 'ALIGNMENT_VALIDATION.md', 'IMPLEMENTATION_VALIDATION.md')}
        return {'version': PROTOCOL_VERSION, 'design_id': DESIGN_ID, 'schema_version': SCHEMA_VERSION,
                'design_fingerprint': DESIGN_FINGERPRINT, 'implementation_fingerprint': fingerprint(sources),
                'benchmark_evaluation': 'validation_initial_final_then_winner_heldout_v1',
                'task_failure_policy': 'record_and_take_next_task_v1',
                'development_stop_policy': 'complete_cohort_success_pending_recorded_v1',
                'settings': self.settings, 'seeds': self.seeds}

    @staticmethod
    def _costs(root):
        from robolab.benchmark.aspire_reports import _usage_totals
        stages = [read_json(p) for p in (root / 'model_stages').glob('*.json')]
        sessions = [read_json(p) for p in (root / 'actors').glob('*/session.json')]
        for stage in stages:
            responses = {Path(session['stages'][stage['stage']]['response']) for session in sessions
                         if stage['stage'] in session['stages'] and Path(session['stages'][stage['stage']]['response']).exists()}
            stage['usage'] = (_usage_totals({'responses': responses, 'prompts': set(), 'executions': set()})
                              if responses else {'status': 'unknown', 'reason': 'no response usage artifact'})
        offline = [read_json(p) for p in (root / 'offline').rglob('*.json')]
        critics = [read_json(p) for p in (root / 'critics/stages').glob('*.json')]
        executions = read_json(root / 'stage_index.json')['stages'] if (root / 'stage_index.json').exists() else {}
        rounds = [read_json(p) for p in (root / 'rounds').glob('*.json') if p.stem.isdigit()]
        tool_sessions = [s for r in rounds for s in r['sessions'].values()]
        candidates = {v for s in tool_sessions for v in s.get('candidate_versions', [])}
        shortlisted = {v for s in tool_sessions for v in s.get('complete_candidate_bundle_ids',
            [s['complete_candidate_bundle_id']] if s.get('complete_candidate_bundle_id') else [])}
        learning = {
            'outer_rounds': len(rounds), 'tool_sessions': len(tool_sessions),
            'actor_attempts': sum(s['kind'] == 'actor' for s in stages),
            'inner_rounds': sum(len(s.get('rounds', [])) for s in tool_sessions),
            'candidate_submissions': sum(len(s.get('submissions', [])) for s in tool_sessions),
            'complete_program_candidates': sum(len(r.get('outer_integration', {}).get('candidates', [])) for r in rounds),
            'candidate_native_episodes': sum(
                row['trial_count'] for r in rounds
                for row in r.get('outer_integration', {}).get('execution', {}).get('native_results', {}).get('candidates', [])
                if row['candidate'] in r['outer_integration']['candidates']),
            'native_episodes_all_phases': sum(row['trial_count']
                for entry in executions.values() if entry.get('kind') != 'development_reuse'
                for row in entry.get('results', [])),
            'invalid_submissions': sum(s.get('status') in ('invalid', 'interrupted')
                for session in tool_sessions for s in session.get('submissions', [])),
            'duplicate_submissions': sum(len(s.get('duplicate_candidates', [])) for s in tool_sessions),
            'unchanged_stops': sum(s.get('stop_reason') == 'unchanged_tool' for s in tool_sessions),
            'unique_replayed_candidates': len(candidates),
            'candidates_pruned_before_simulation': len(candidates - shortlisted),
            'shortlisted_tool_branches': len(shortlisted),
            'tool_branches_promoted': sum(r['retained'] in {
                s.get('complete_candidate_bundle_id') for s in r['sessions'].values()} for r in rounds),
            'critic_model_attempts': sum(s['kind'] == 'critic' for s in stages),
            'critic_reuses_without_generation': sum(not c.get('generation_attempted', False) for c in critics),
            'unknown_ece_reports': sum(r.get('ece_pred') is None for r in offline if r.get('protocol') != 'privileged'),
            'unknown_cre_reports': sum(r.get('cre_pred') is None for r in offline if r.get('protocol') != 'privileged'),
            'privileged_replay_reports': sum(r.get('protocol') == 'privileged' for r in offline),
            'inner_simulated_candidates': sum(bool(r.get('live_comparison')) for r in offline),
        }
        return {'model_stages': stages,
                'inner_learning': learning,
                'offline_stages': [{'tool_id': r['tool_id'], 'evaluation': r.get('protocol', 'critic'),
                                    **({'critic': r['identity']['critic']} if 'critic' in r['identity'] else {}),
                                    'seconds': r['wall_seconds'], 'cases': r['case_count']} for r in offline],
                'offline_seconds_sum': sum(r.get('wall_seconds', 0.) for r in offline),
                'critic_seconds_sum': sum(r.get('calibration_wall_seconds', 0.) for r in critics),
                'execution_stages': executions,
                'note': 'Stage sums overlap; missing token/wait measurements remain unknown. Run wall time is separate.'}

    def run(self):
        began = time.monotonic()
        self.root.mkdir(parents=True, exist_ok=True)
        state_path = self.root / 'state.json'
        state = read_json(state_path) if state_path.exists() else {'architecture': 'ours', 'tasks': {}}
        pending = queue.Queue()
        # Put recoverable failed/interrupted checkpoints first, but keep fresh
        # tasks in the same queue.  Each healthy worker therefore retries the
        # priority cohort in order and immediately fills its slot with the next
        # task when it completes.  A failed task still retires only that slot;
        # other healthy slots must not be held behind a global repair barrier.
        failed_pending = []
        fresh_pending = []
        for task in self.config['selected_tasks']:
            task_status = state['tasks'].get(task['task_id'], {}).get('status')
            if task_status == 'complete':
                task_root = self.root / 'tasks' / task['task_id']
                required = [task_root / name for name in ('report.json', 'selected_result.json')]
                if not all(path.is_file() for path in required):
                    raise ValueError(f'completed Ours task is missing report artifacts: {task_root}')
                selected = read_json(task_root / 'report.json')['selected']
                if any(digest(Path(selected['files'][name])) != expected for name, expected in selected['hashes'].items()):
                    raise ValueError(f'completed Ours policy changed: {task_root}')
            elif task_status in {'failed', 'interrupted'}:
                failed_pending.append(task)
            else:
                fresh_pending.append(task)
        for task in failed_pending:
            pending.put(task)
        for task in fresh_pending:
            pending.put(task)
        def worker(group):
            # A failed task is recorded once; the persistent slot immediately
            # takes the next queued task. Failed checkpoints are retried only
            # by an explicit resumed invocation, ahead of fresh tasks.
            while not self.cancelled.is_set():
                try:
                    task = pending.get_nowait()
                except queue.Empty:
                    return
                task_root = self.root / 'tasks' / task['task_id']
                task_root.mkdir(parents=True, exist_ok=True)
                with self.guard:
                    state['tasks'][task['task_id']] = {'status': 'running'}
                    write_json(state_path, state)
                executor = None
                result = {'status': 'interrupted', 'error': 'Task interrupted during setup or execution'}
                try:
                    # Bind identity before setup so even an initialization
                    # failure has a resumable, protocol-checked task record.
                    self._record_protocol(task_root)
                    workspace = self.workspace(task, 'actor')
                    executor = self.executor_type(self.config, task, worker_gpu_ids(self.config['runtime'], group),
                        task_tmp=task_root / 'tmp', workspace=workspace)
                    executor.cancelled = self.cancelled
                    self.task(task, executor)
                    result = {'status': 'complete'}
                except Exception as exc:
                    result = {'status': 'interrupted' if self.cancelled.is_set() else 'failed',
                              'error': f'{type(exc).__name__}: {exc}'}
                finally:
                    if executor is not None:
                        try:
                            executor.close()
                        except Exception as exc:
                            cleanup_error = f'{type(exc).__name__}: {exc}'
                            if result['status'] == 'complete':
                                result = {'status': 'failed', 'error': 'Executor cleanup failed: ' + cleanup_error}
                            else:
                                result['cleanup_error'] = cleanup_error
                    pending.task_done()
                with self.guard:
                    state['tasks'][task['task_id']] = result
                    write_json(state_path, state)
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(self.config['runtime']['gpu_groups'])) as pool:
            list(pool.map(worker, self.config['runtime']['gpu_groups']))
        complete = all(state['tasks'].get(t['task_id'], {}).get('status') == 'complete' for t in self.config['selected_tasks'])
        reports = {t['task_id']: read_json(self.root / 'tasks' / t['task_id'] / 'report.json')
                   for t in self.config['selected_tasks'] if (self.root / 'tasks' / t['task_id'] / 'report.json').exists()}
        from robolab.benchmark.aspire_reports import _usage_totals
        usage = _usage_totals({
            'responses': set(self.root.glob('tasks/*/actors/*/turn_*/response.json')),
            'prompts': set(self.root.glob('tasks/*/actors/*/turn_*/prompt.md')),
            'executions': set(self.root.glob('tasks/*/executions/*/*/seed_*/attempts/*/execution-result.json'))})
        usage['offline_evaluation_wall_seconds_sum'] = sum(read_json(p).get('wall_seconds', 0.)
            for p in self.root.glob('tasks/*/offline/*/*.json'))
        usage['critic_calibration_wall_seconds_sum'] = sum(read_json(p).get('calibration_wall_seconds', 0.)
            for p in self.root.glob('tasks/*/critics/stages/*.json'))
        write_json(self.root / 'report.json', {'architecture': 'ours', 'status': 'complete' if complete else 'partial',
                                             'state': state, 'tasks': reports, 'usage': usage, 'invocation_wall_seconds': time.monotonic() - began})
        documents = [read_json(self.root / 'tasks' / t['task_id'] / 'selected_result.json')
                     for t in self.config['selected_tasks'] if (self.root / 'tasks' / t['task_id'] / 'selected_result.json').exists()]
        write_json(self.root / 'benchmark_summary.json', aggregate_documents(documents) | {
            'architecture': 'ours', 'protocol': 'ours_heldout', 'model': self.config['model']['name']})
        if complete and not (self.root / 'skill-library/frozen').exists():
            shutil.copytree(self.skills, self.root / 'skill-library/frozen')
            relocate_library(self.root / 'skill-library/frozen')
        return 0 if complete else 1

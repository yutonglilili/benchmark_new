"""Bounded A2 implementation repair over immutable accepted evaluations."""
import hashlib
from pathlib import Path

from .storage import encode, identity, locked, publish, read_json


def verify_failure(authorization):
    failure = authorization['failure']
    path = Path(failure['file'])
    if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != failure['sha256']:
        raise RuntimeError('critic failure evidence changed')
    value = read_json(path)
    if value['epoch_id'] != authorization['old_epoch']:
        raise RuntimeError('critic failure epoch changed')
    attachment = authorization['attachment']
    source = Path(authorization['workspace']) / 'inputs' / attachment['name']
    if not attachment['name'].startswith('repairs/') or '..' in Path(attachment['name']).parts:
        raise RuntimeError('invalid repair attachment path')
    if source.is_symlink() or hashlib.sha256(source.read_bytes()).hexdigest() != attachment['sha256']:
        raise RuntimeError('repair attachment changed')
    return value


def active_repair(directory):
    from .agent import a2_job_chain
    if read_json(Path(directory)/'capability.json').get('a2_evaluation_repair_version') != 1:
        return None
    chain = a2_job_chain(directory)
    return chain['runtime_repair']


def repair_inputs(capability):
    """Extra reads are authorized by the durable chain, never capability.files edits."""
    authorization = active_repair(Path(capability['workspace']).parent)
    if authorization is None:
        return {}
    verify_failure(authorization)
    return {authorization['attachment']['name']: authorization['attachment']['sha256']}


def validate_frozen_draft(directory, submission):
    authorization = active_repair(directory)
    if authorization is None:
        return
    baseline=Path(authorization['baseline'])
    files=read_json(baseline.parent/'delivery.json')['files']
    for name,digest in files.items():
        if name in ('critic.py','self_test_cases.json'):
            continue
        path=Path(submission)/name
        if not path.is_file() or path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
            error=ValueError('runtime technical repair must preserve '+name)
            error.reason_code,error.error_domain='runtime_repair_scope','critic'
            raise error


def authorize(stages, stage, failure):
    from .agent import a2_job_chain, repair_job, A2PreparationFailed
    from .views import link_object
    from robolab.benchmark.budget_handle import BudgetHandle
    if stages.backend.cancelled is not None and stages.backend.cancelled.is_set():
        raise InterruptedError('A2 runtime repair cancelled')
    directory = stages.root / 'stages' / stage
    issued = read_json(directory/'capability.json')
    if issued.get('a2_evaluation_repair_version') != 1:
        raise RuntimeError('runtime repair requires a newly issued supported A2 stage')
    cfg = issued['host_tools']
    if any((Path(cfg['root']).parent/name).exists() for name in ('handoff.json','search_exit.json')):
        raise RuntimeError('cannot repair an already closed candidate comparison')
    with locked(Path(cfg['root'])/'prepare.lock'):
        if stages.backend.cancelled is not None and stages.backend.cancelled.is_set():
            raise InterruptedError('A2 runtime repair cancelled')
        chain = a2_job_chain(directory)
        # A dispatched or authorized repair is resumed, not authorized twice.
        if chain['accepted'] and chain['job'] != chain['accepted'][-1]['job']:
            return
        if not chain['accepted']:
            raise RuntimeError('runtime repair has no accepted evaluation')
        previous = chain['accepted'][-1]
        path = previous['attempt']/'evaluation_repair.json'
        if path.exists():
            authorization = read_json(path)
            verify_failure(authorization)
        else:
            accepted = previous['acceptance']
            if accepted.get('epoch_id') != failure.detail['epoch_id']:
                raise RuntimeError('failure does not belong to the current accepted epoch')
            source = Path(failure.detail['failure_file'])
            frozen = read_json(source)
            if frozen['epoch_id'] != accepted['epoch_id']:
                raise RuntimeError('failure record epoch conflict')
            workspace = directory/'workspace'
            name = 'repairs/'+identity(frozen)+'.json'
            # Only the legal output and its exact formal case reference are disclosed.
            public = {k:frozen[k] for k in ('epoch_id','version','case_id','case_ref','output','response')}
            data = encode(public)
            link_object(directory/'repair_objects', workspace/'inputs'/name, data)
            budget = BudgetHandle(directory/'budget.json', budget_id=read_json(directory/'budget.json')['budget_id'], seconds=stages.seconds)
            remaining = budget.snapshot()['remaining_seconds']
            index = chain['repair_index']
            reason = 'a2_repair_exhausted' if index >= 2 else 'stage_time_exhausted' if remaining <= 0 else None
            prompt = (f'A2 technical repair {index+1} of 2 in this same conversation and workspace. '
                f'Formal critic failed on legal candidate output. Read inputs/{name} for the exact case_ref, output and error. '
                'Fix only critic.py and include the exact regression in self_test_cases.json (1–5 examples). Preserve independent expectations for retained examples, '
                'the complete critic.json, target, preparer, cases, classification, contract and threshold. '
                'Reuse preparation. Run self_test on final bytes. Low scores or ties do not authorize a design change.')
            repair = None if reason else dict(index=index+1,prompt=prompt,
                next_job=repair_job(read_json(directory/'budget.json')['budget_id'],chain['job'],index+1,prompt))
            authorization = dict(job=chain['job'],repair_index=index,old_epoch=accepted['epoch_id'],
                predecessor_state=accepted['state_file'],baseline=str(previous['attempt']/'sealed_submission'),
                failure=dict(file=str(source),sha256=hashlib.sha256(source.read_bytes()).hexdigest()),
                workspace=str(workspace),attachment=dict(name=name,sha256=hashlib.sha256(data).hexdigest()),
                repair=repair,final_reason=reason)
            publish(path,authorization)
        if authorization['repair'] is None:
            raise A2PreparationFailed(authorization['final_reason'],path)


def validate_submission(directory, submission):
    """Repair implementation with an exact small regression, preserving frozen design."""
    from .agent import a2_job_chain, A2PreparationFailed, A2RepairableError
    authorization = active_repair(directory)
    if authorization is None:
        return
    verify_failure(authorization)
    old = Path(authorization['baseline'])
    before = read_json(old.parent/'delivery.json')['files']
    after = read_json(Path(submission).parent/'delivery.json')['files']
    changed=sorted(set(before)^set(after)) + [n for n in before if n not in ('critic.py','self_test_cases.json') and before[n]!=after.get(n)]
    mismatch=bool(changed)
    if not mismatch:
        from .validation import canonical_value, MAX_SELF_TEST_CASES
        from ..runtime import restore_public
        previous = restore_public(read_json(old/'self_test_cases.json'))
        try:
            current = restore_public(read_json(Path(submission)/'self_test_cases.json'))
            if not isinstance(current, list) or not 1 <= len(current) <= MAX_SELF_TEST_CASES:
                raise ValueError('provide 1–5 examples, including the exact regression')
        except ValueError as exc:
            raise A2RepairableError(str(exc), reason_code='runtime_sample_invalid') from exc
        failure = verify_failure(authorization)
        regression = any(isinstance(sample, dict) and sample.get('case_ref') == failure['case_ref'] and
            'output' in sample and canonical_value(sample['output']) == canonical_value(failure['output']) and
            bool(sample.get('expected')) for sample in current)
        def independent_expectations(sample):
            # Tolerances define what an unchanged expected value accepts too.
            # Resolve defaults so spelling an existing default is not a design change.
            return canonical_value({**{k:sample.get(k) for k in ('expected','effects','references')},
                **{k:sample.get(k,1e-6) for k in ('atol','rtol')}})
        for sample in current:
            source = {k:sample.get(k) for k in ('case_ref','case','output')}
            before_sample = next((old_sample for old_sample in previous if canonical_value(source) ==
                canonical_value({k:old_sample.get(k) for k in ('case_ref','case','output')})), None)
            if before_sample is not None and independent_expectations(sample) != independent_expectations(before_sample):
                mismatch = True
                changed.append('self_test_cases.json: retained independent expectations changed')
                break
        if not mismatch and not regression:
            raise A2RepairableError('include the exact failed case_ref/output and its independent expectation in the 1–5 examples',
                reason_code='runtime_regression_required', location={'file':'self_test_cases.json'})
    if mismatch:
        chain = a2_job_chain(directory)
        path = chain['attempt']/'scope_failure.json'
        publish(path,dict(job=chain['job'],final_reason='evaluation_design_changed',old_epoch=authorization['old_epoch'],changed=changed))
        raise A2PreparationFailed('evaluation_design_changed',path)


def verify_problem_failure(directory, error):
    """Only durable business failures can be isolated by the controller."""
    from .agent import a2_job_chain
    directory=Path(directory)
    chain=a2_job_chain(directory)
    path=Path(error.record)
    if not path.is_relative_to(directory) or path.is_symlink():
        raise RuntimeError('invalid problem failure record')
    value=read_json(path)
    if value.get('final_reason') != error.final_reason:
        raise RuntimeError('problem failure reason changed')
    allowed={'a2_repair_exhausted':{'rejection.json','evaluation_repair.json'},
        'stage_time_exhausted':{'rejection.json','evaluation_repair.json','preparation_failed.json'},
        'evaluation_design_changed':{'scope_failure.json'}}
    if error.final_reason not in allowed or path.name not in allowed[error.final_reason]:
        raise RuntimeError('not an authorized business failure terminal')
    if value.get('job') != chain['job'] or path.parent != chain['attempt']:
        raise RuntimeError('problem failure outside authorized A2 chain')
    if not chain['terminal'] or not chain['terminal']['writer_stopped']:
        raise RuntimeError('problem writer has not stopped')
    if error.final_reason == 'a2_repair_exhausted' and chain['repair_index'] != 2:
        raise RuntimeError('repair allowance is not exhausted')
    if error.final_reason == 'stage_time_exhausted':
        from robolab.benchmark.budget_handle import BudgetHandle
        budget=read_json(directory/'budget.json')
        if BudgetHandle(directory/'budget.json',budget_id=budget['budget_id'],seconds=budget['limit_seconds']).snapshot()['remaining_seconds'] > 0:
            raise RuntimeError('stage budget is not exhausted')
    if error.final_reason == 'evaluation_design_changed' and chain['runtime_repair'] is None:
        raise RuntimeError('design failure is not a runtime repair')
    return dict(final_reason=error.final_reason,record=str(path),job=value['job'],details=value.get('changed',[]))

"""Fixed A2 interfaces and small implementation examples; no candidate execution."""
from copy import deepcopy
import json
from pathlib import Path

if __package__:
    from .ours_critic_api import normalize_effect_checkpoint
    from .ours_public_api import public_context
    from .delivery import a2_submission_reference
    from .validation import (CRITIC_SIGNATURES, CLASSIFICATIONS, EFFECT_STATUSES,
        TARGET_REQUIRED_FIELDS, IO_FIELDS, MAX_SELF_TEST_CASES, context_binding_reference, effect_operation)
else:
    from ours_critic_api import normalize_effect_checkpoint
    from ours_public_api import public_context
    from ours_delivery import a2_submission_reference
    from validation import (CRITIC_SIGNATURES, CLASSIFICATIONS, EFFECT_STATUSES,
        TARGET_REQUIRED_FIELDS, IO_FIELDS, MAX_SELF_TEST_CASES, context_binding_reference, effect_operation)


def prepared_case(problem_id, case_ref, *, inputs_root=None):
    if __package__:
        from .case_data import load_prepared_case
    else:
        from case_data import load_prepared_case
    loaded = load_prepared_case(problem_id, case_ref, inputs_root=inputs_root,
        include_reference_diagnostics=False, make_critic_api=False)
    return deepcopy(dict(inputs=loaded.case.inputs, context=loaded.case.context))


def effect_sample(checker, case, output, evidence):
    """Host supplies event shape and roles; author supplies only sample evidence."""
    roles = checker.get('subject_roles') or [checker['subject_role']]
    values = evidence.get('subjects')
    if values is None:
        if len(roles) != 1:
            raise ValueError('joint effect example needs subjects in the declared role order')
        values = [dict(inputs=case.inputs, output=output)]
    if not isinstance(values, list) or len(values) != len(roles):
        raise ValueError('effect example subjects must match the declared role count')
    subjects = []
    for role, value in zip(roles, values):
        if not isinstance(value, dict) or set(value) != {'inputs', 'output'}:
            raise ValueError('each effect example subject contains inputs and output only')
        subjects.append(dict(value, subject_role=role))
    for index, operation in enumerate(evidence.get('operations', [])):
        effect_operation(operation, pointer='/operations/'+str(index), synthetic=True)
    reached = evidence.get('reached', checker['goal_kind'] == 'output_quality')
    return dict(checker_id=checker['checker_id'], goal_kind=checker['goal_kind'],
        public_context=deepcopy(public_context(case.context)), subjects=subjects,
        checkpoint=normalize_effect_checkpoint(dict(reached=reached, event=checker['checkpoint'],
            operations=deepcopy(evidence.get('operations', [])))))


def write_self_test_cases(path, samples):
    if __package__:
        from ..runtime import encode
    else:
        from public_codec import encode
    if not isinstance(samples, list) or not 1 <= len(samples) <= MAX_SELF_TEST_CASES:
        raise ValueError('write 1–5 self-test examples')
    Path(path).write_text(json.dumps(samples, default=encode, ensure_ascii=False, allow_nan=False, indent=2))


def example_files():
    """Two necessary identity results; teaching numbers are not task defaults."""
    metric=lambda name:dict(name=name,semantic='Independent necessary absolute error',unit='1',
        reference='public input',applicability='in-domain',role='ranking',missing='error',scopes=['quality','output_quality'])
    return {
        'submit.json': a2_submission_reference()['prepared']['example'],
        'target.json': dict(objective='Return both supplied dimensionless values: first=x and second=y.',
            context_operations=['read_value'],
            input_schema=dict(type='object',required=['x','y'],properties={k:dict(type='number') for k in ('x','y')},additionalProperties=False),
            input_description='Public finite dimensionless x/y from read_value; either missing is unavailable.',
            output_schema=dict(normal=dict(type='object',required=['first','second'],properties={k:dict(type='number') for k in ('first','second')},additionalProperties=False),rejection=None),
            output_description='Both necessary results, first=x and second=y.',
            output_handling=dict(normal='Use both necessary scalar results.',rejection=None)),
        'prepare_inputs.py': "from ours_public_api import InputUnavailable\ndef prepare_inputs(context):\n    observation=context.get('observation')\n    if not isinstance(observation,dict) or not {'x','y'}<=observation.keys():\n        raise InputUnavailable('public x/y unavailable')\n    return {k:float(observation[k]) for k in ('x','y')}\n",
        'critic.py': """def classify_case(case, api):
    return {'evaluation_status':'quality','reason':'independent public x and y'}

def measure(output, inputs, parameters):
    errors={'first_error':abs(output['first']-inputs['x']),
            'second_error':abs(output['second']-inputs['y'])}
    quality=min(max(0.0,1.0-e/parameters['e_bad']) for e in errors.values())
    return quality,errors

def evaluate(output, case, api):
    quality,errors=measure(output,case.inputs,api.parameters)
    return {'score':quality,'measurements':errors}

def check_effect(event, api):
    subject=event.subjects[0]
    quality,errors=measure(subject.output,subject.inputs,api.parameters)
    return {'status':'pass' if quality>=api.parameters['effect_min_quality'] else 'fail',
            'measurements':errors,'reason':'both independent necessary results'}
""",
        'critic.json': dict(parameters={'e_bad':1.0,'effect_min_quality':0.9},references=[],
            metrics=[metric('first_error'),metric('second_error')],
            scoring=dict(direction='higher_is_better',aggregation='seed_balanced_mean',ready_threshold=.9,
                description='Teaching example only: q_i=max(0,1-error_i/1); score=min(q_i). Both results are necessary and cannot compensate. Minimum useful quality 0.9 means both errors <=0.1. Synonymous effect uses the same quality >=0.9; these scales are not task defaults.'),
            effects=[dict(name='values',kind='output_quality',checkpoint='subject_output_available',references=[])]),
        'self_test_cases.json': [dict(case=dict(inputs={'x':1,'y':2},context={}),
            output=out,expected=dict(score_min=q,score_max=q),
            effects={'values':{'expected':{'status':status}}})
            for out,q,status in [({'first':1,'second':2},1,'pass'),
                                 ({'first':2,'second':2},0,'fail'),
                                 ({'first':1,'second':3},0,'fail')]]}


def reference():
    """One format reference shared by delivery, guides and Host implementation."""
    import inspect
    if __package__:
        from . import critic_math
    else:
        import critic_math
    helpers = {name: dict(signature=name+str(inspect.signature(getattr(critic_math, name))),
        semantic=inspect.getdoc(getattr(critic_math, name))) for name in
        ('finite_array', 'distance3', 'rotate_vector_xyzw', 'direction_error', 'orientation_error_xyzw',
         'axial_transverse', 'boundary_distance', 'score_result', 'effect_result')}
    return dict(files=dict(submit=a2_submission_reference(), problem='Immutable inputs/problem.json',
        target=list(TARGET_REQUIRED_FIELDS), preparer='prepare_inputs.py', critic='critic.json + critic.py',
        self_test='self_test_cases.json: JSON list of 1–5 examples'),
        signatures={name:name+'('+','.join(args)+')' for name,args in CRITIC_SIGNATURES.items()},
        returns=dict(prepare_inputs='Decoded public context -> input_schema dict; InputUnavailable only for missing public data or out-of-domain inputs, never difficult valid cases. public_bindings contains declared public history.',
            classify_case=dict(evaluation_status=list(CLASSIFICATIONS), reason='text; only required:true references are provided here'),
            evaluate=dict(score='finite nonnegative number; no ready field', measurements='dict'),
            check_effect=dict(status=list(EFFECT_STATUSES), measurements='dict', reason='text')),
        classification=dict(quality='In-domain input with necessary evaluation evidence, including difficult/historical failures.',
            expected_rejection='Public applicability truly requires refusal; missing references or weak tools do not.',
            unscorable='In-domain function lacks necessary independent evaluation evidence.'),
        context_operations='List of exact public operation name strings, e.g. [read_value]; use issued catalog names.',
        visibility='Only issued authorized data/dependencies. Evaluation references cannot enter public tool inputs; api.resolve is evaluation-only.',
        optional_files=['direction_notes.json'],
        example_files=example_files(),
        io_fields=list(IO_FIELDS), context_bindings=context_binding_reference(), numerical_helpers=helpers,
        schemas='JSON Schema 2020-12; normal/rejection disjoint; no rejection means rejection/output_handling.rejection=null. ndarray={__ours_array__:true,dtype,shape,items}.',
        loading='authoring.prepared_case(problem_id,case_ref) loads decoded public inputs/context; these are not golden outputs. Use current preparation facts and exact case_ref; reference catalog presence does not prove case availability.',
        published_inputs=dict(bundle_fields=['version','preview','preparation_contract','prepare_sha256','input_schemas','summary'],
            summary='Preparation counts/coverage/exclusions are not critic quality or READY.',
            input_schemas='Sample structures, not the frozen input schema.',
            reference_profiles_file='stage_context.reference_profiles_file is relative to inputs/.'),
        self_test=dict(tool='self_test({})', max_cases=MAX_SELF_TEST_CASES,
            sample='Exactly one case_ref or case:{inputs,context}, output; optional references (synthetic case only), expected, effects, atol, rtol.',
            expected='Independent evaluation_status, score_min/score_max and selected measurements. Necessary normal/error quality examples check final score bounds and synonymous output-quality status. No exact answer needed for every diagnostic. Defaults atol=rtol=1e-6; choose units-appropriate tolerances.',
            effects='Optional object keyed by declared checker name. Value: expected:{status,measurements}, reached, operations, references, subjects. Host constructs event/checkpoint/roles. A single output defaults to this sample; joint subjects supply [{inputs,output},...] in declared role order. Output-quality checks run automatically; physical evidence must be explicitly supplied.',
            references='Synthetic references use declared names and available/value/semantic/frame/unit. Effect references may supply distinct after-action evidence or unavailable values. Synthetic examples prove implementation only, never actual physical success.',
            execution='Only selected examples, one classify per distinct prepared input, one evaluation per quality example; no preparer execution for prepared or synthetic examples. No full-case sweep, repeat determinism checks, paired calibration or candidate execution. Missing event evidence remains unknown/not_tested.',
            helper_query=dict(source='helper:authoring.py', functions=['write_self_test_cases'])),
        critic=dict(scoring=dict(required_fields=['direction','aggregation','ready_threshold','description'],
            direction='higher_is_better', aggregation='seed_balanced_mean', ready_threshold='finite positive literal',
            description='Explain formula, useful scale and independently justified minimum consumer quality.'),
            metrics='List of numeric measurements: name,semantic,unit,reference,applicability,role,missing,scopes. role=ranking/diagnostic/gate; scopes=quality/output_quality/execution_effect. missing=error means required, missing=unknown means optional. Numeric effect gates only; quality defects lower score. Never fill missing metrics with zero.',
            parameters='Frozen parameter object used by api.parameters; do not duplicate conflicting values.',
            references='List: profile, required:bool, optional name, exact entity_id/entity_binding (robot_id for robot references). visible_mask/visible_geometry need camera_binding and time_binding. camera_state needs camera subject and time_binding. Units and before/after/terminal phase explicit where needed.',
            effects='Explicit nonempty list: name,kind,checkpoint,subject_role or subject_roles,references (declared names). Pure output: output_quality/subject_output_available. Action-dependent function: execution_effect/consumer_completed or after_<authorized public operation>. Declare useful functional pass/fail/unknown criteria in check_effect; output existence is not function success.',
            objects='case.inputs/context are dicts; api.parameters dict; api.resolve(name) -> available/value/semantic/frame/unit. event.subjects are objects with inputs/output/subject_role; checkpoint has reached/event/ref/seq/operation_invocation_id/operations. Operations are dicts with name, inputs, output (the actual return type), status (returned/raised/interrupted); observation belongs to public context, never an operation. Formal identity/order metadata are Host-generated; synthetic examples must not invent them. Missing required references/checkpoint yields Host unknown.'),
        lifecycle='Finalize useful target I/O without weakening the consumer capability. Host preissues fixed submit.json; author five scientific files, archive six. Target/preparer changes require prepare_cases; critic-only changes reuse inputs. Current-byte self-test receipt is Host-owned. Final acceptance freezes evaluation; formal classification is independent of self-test. Only authorized original-session technical repairs share two continuations and the original budget; preserve frozen scientific design.',
        example=[dict(case_ref='EXACT_PREPARED_CASE_REF',output='independently computed normal result',
            expected=dict(score_min='independently justified lower bound'),effects={'DECLARED_CHECKER':{'expected':{'status':'pass'}}}),
            dict(case_ref='EXACT_PREPARED_CASE_REF',output='schema-valid necessary-function error',
            expected=dict(score_max='independently justified upper bound'),effects={'DECLARED_CHECKER':{'expected':{'status':'fail'}}})])


def reference_for_step(step):
    full = reference()
    if step == 'prepare':
        return {key:full[key] for key in ('io_fields','schemas','loading','context_bindings','published_inputs')} | dict(target=full['files']['target'], signature=full['signatures']['prepare_inputs'], returns=full['returns']['prepare_inputs'], context_operations=full['context_operations'], interface_example={k:full['example_files'][k] for k in ('target.json','prepare_inputs.py')})
    if step == 'critic':
        return {key:full[key] for key in ('signatures','returns','self_test','critic','example','numerical_helpers','classification')} | dict(api=dict(resolve='api.resolve(name): available/value/semantic/frame/unit',parameters='api.parameters; no api.scoring',evaluate_ik='Historical read-only solve: FOUND/NOT_FOUND/UNAVAILABLE, collision_checked=False. NOT_FOUND is not impossibility; no live robot/solver calls.'),interface_example={k:full['example_files'][k] for k in ('submit.json','critic.json','critic.py','self_test_cases.json')})
    raise ValueError('unknown A2 activity: '+str(step))

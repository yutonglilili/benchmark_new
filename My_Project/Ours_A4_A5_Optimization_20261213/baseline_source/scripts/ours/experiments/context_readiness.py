"""Offline context admission estimates; never invoke a model or trim inputs."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path


CONTEXT_MATRIX = {
    'R128': dict(context_window=131072, auto_compact_token_limit=104857),
    'C64': dict(context_window=131072, auto_compact_token_limit=65536),
    'C48': dict(context_window=131072, auto_compact_token_limit=49152),
    'L64': dict(context_window=65536, auto_compact_token_limit=49152),
    'C24': dict(context_window=131072, auto_compact_token_limit=24576),
    'L32': dict(context_window=32768, auto_compact_token_limit=24576),
}
COMPARISONS = [
    dict(baseline='R128', candidate='C64', changed='auto_compact_token_limit'),
    dict(baseline='R128', candidate='C48', changed='auto_compact_token_limit'),
    dict(baseline='C48', candidate='L64', changed='context_window'),
    dict(baseline='R128', candidate='C24', changed='auto_compact_token_limit'),
    dict(baseline='C24', candidate='L32', changed='context_window'),
]


def admission_policy(value=None):
    policy = dict(planning_reserve_tokens=8192, envelope_reserve_tokens=2048)
    if value is not None:
        if not isinstance(value, dict) or value.keys() - {*policy, 'tokenizer_json'}:
            raise ValueError('invalid context_admission policy')
        policy.update(deepcopy(value))
    for name in ('planning_reserve_tokens', 'envelope_reserve_tokens'):
        if type(policy[name]) is not int or policy[name] <= 0:
            raise ValueError(name + ' must be a positive non-bool integer')
    tokenizer = policy.get('tokenizer_json')
    if tokenizer is not None:
        required = {'path', 'sha256'}
        optional = {'model_name', 'model_match_verified', 'verification_evidence'}
        if not isinstance(tokenizer, dict) or not required <= tokenizer.keys() or tokenizer.keys() - required - optional:
            raise ValueError('tokenizer_json requires the local path and SHA256')
        if type(tokenizer.get('model_match_verified', False)) is not bool:
            raise ValueError('tokenizer model_match_verified must be a bool')
        if tokenizer.get('model_match_verified') and any(not isinstance(tokenizer.get(key), str) or not tokenizer[key].strip()
                for key in ('model_name','verification_evidence')):
            raise ValueError('verified tokenizer requires matching model name and verification evidence')
        path = Path(tokenizer['path'])
        if not path.is_absolute() or hashlib.sha256(path.read_bytes()).hexdigest() != tokenizer['sha256']:
            raise ValueError('local tokenizer identity changed')
    return policy


def estimate_initial_context(model, *, system_prompt, prompt, tool_schemas, policy=None):
    """A byte proxy cannot prove overflow; no native tokenizer readback is claimed.

    A supplied local tokenizer narrows the estimate but remains an offline
    estimate because the CLI's complete wire envelope is not observable here.
    """
    from robolab.benchmark.model_runtime import validate_context_config
    validate_context_config(model)
    if model.get('provider') != 'codex_cli':
        raise ValueError('context admission currently describes the Codex route only')
    policy = admission_policy(policy)
    components = dict(system_prompt=system_prompt, prompt=prompt,
                      tool_schemas=json.dumps(tool_schemas, ensure_ascii=False, separators=(',', ':')))
    sizes = {name: len(text.encode()) for name, text in components.items()}
    shas = {name: hashlib.sha256(text.encode()).hexdigest() for name, text in components.items()}
    estimator = 'utf8_bytes_conservative_proxy'
    estimate = sum(sizes.values())
    if policy.get('tokenizer_json'):
        provenance = policy['tokenizer_json']
        if provenance.get('model_name') and provenance['model_name'] != model.get('name'):
            raise ValueError('local tokenizer is declared for a different model')
        from tokenizers import Tokenizer
        tokenizer = Tokenizer.from_file(policy['tokenizer_json']['path'])
        estimate = sum(len(tokenizer.encode(text, add_special_tokens=False).ids) for text in components.values())
        estimator = 'local_tokenizer_with_explicit_envelope_reserve'
    reserve = policy['planning_reserve_tokens'] + policy['envelope_reserve_tokens']
    capacity = model['context_window']
    threshold = model.get('auto_compact_token_limit')
    threshold = int(capacity * .8) if threshold is None else threshold
    if estimate + reserve <= capacity:
        status = 'fits_conservative_estimate' if not policy.get('tokenizer_json') else 'fits_tokenizer_estimate'
    else:
        status = 'needs_tokenizer_verification' if not policy.get('tokenizer_json') else 'does_not_fit_tokenizer_estimate'
    if policy.get('tokenizer_json') and not policy['tokenizer_json'].get('model_match_verified',False):
        status = 'needs_tokenizer_model_verification'
    return dict(status=status, estimated=True, native_value='unknown', estimator=estimator,
                context_window=capacity, auto_compact_token_limit=threshold,
                component_bytes=sizes, component_sha256=shas, input_tokens_estimate=estimate,
                planning_reserve_tokens=policy['planning_reserve_tokens'],
                envelope_reserve_tokens=policy['envelope_reserve_tokens'],
                estimated_total_with_reserves=estimate + reserve,
                estimated_initial_compaction_risk=estimate + policy['envelope_reserve_tokens'] >= threshold,
                compaction_threshold_is_admission_boundary=False, truncated=False,
                model_tokenizer_match='operator_verified' if (policy.get('tokenizer_json') or {}).get('model_match_verified') else 'unknown',
                tokenizer_json=policy.get('tokenizer_json'))

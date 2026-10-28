"""Ours-only method limits; shared model and simulation settings are untouched."""
import math
import hashlib
from pathlib import Path

PROTOCOLS = ('ours_development', 'ours_validation', 'ours_heldout')
DEFAULTS = {
    'outer_flow': 'coordinated', 'outer_integration_submissions': 2,
    'inner_mode': 'privileged', 'inner_simulations_per_tool': 0,
    'inner_rounds_per_direction': 3, 'inner_candidates_per_round': 5,
    'inner_retained_candidates': 3, 'outer_candidate_count': 9,
    'inner_loop_required': False, 'min_tool_sessions_per_outer': 1,
    'outer_rounds': 5, 'max_tools_per_outer': 3, 'actor_submissions_per_tool': 3,
    'critic_updates_per_tool': 3, 'policy_repairs_per_outer': 2, 'probes_per_outer': 3,
    'tool_candidates_per_outer': 3, 'scaffold_controls_per_outer': 1,
    'combination_candidates_per_outer': 0, 'initialization_repairs': 2,
    'offline_timeout_seconds': 15, 'offline_memory_mb': 4096,
    'max_cases': 64, 'max_trace_bytes': 32 * 1024 * 1024,
    'max_captured_calls': 256,
    'critic_min_groups': 2, 'critic_min_coverage': .5, 'critic_update_margin': 0.,
    'local_cre_max': 0., 'local_prediction_min_coverage': 1.,
    'human_policy_enabled': True, 'human_policy_ruleset': 'builtin_v1',
}
LIMITS = {'outer_rounds': 5, 'max_tools_per_outer': 3, 'actor_submissions_per_tool': 3,
          'inner_rounds_per_direction': 3, 'inner_candidates_per_round': 5,
          'inner_retained_candidates': 3, 'outer_candidate_count': 9,
          'outer_integration_submissions': 2,
          'inner_simulations_per_tool': 0,
          'min_tool_sessions_per_outer': 3,
          'critic_updates_per_tool': 3, 'policy_repairs_per_outer': 2, 'probes_per_outer': 3,
          'tool_candidates_per_outer': 3, 'scaffold_controls_per_outer': 1,
          'combination_candidates_per_outer': 0}


def resolve_method(value):
    old = {'inner_rounds', 'critic_updates_per_outer', 'outer_candidates'}
    if isinstance(value, dict) and old & value.keys():
        raise ValueError('legacy Ours budget keys are not valid in the current protocol; migrate to actor_submissions_per_tool, critic_updates_per_tool, tool_candidates_per_outer; use a new output directory')
    if not isinstance(value, dict) or set(value) - set(DEFAULTS) - {'bootstrap_fix'}:
        raise ValueError('unknown Ours configuration fields')
    result = DEFAULTS | value
    if result['inner_mode'] == 'critic' and 'outer_flow' not in value:
        result['outer_flow'] = 'legacy'
    fractions = {'critic_min_coverage', 'critic_update_margin', 'local_cre_max', 'local_prediction_min_coverage'}
    zero_allowed = {'inner_simulations_per_tool', 'combination_candidates_per_outer', 'initialization_repairs', 'policy_repairs_per_outer', 'probes_per_outer', 'critic_updates_per_tool'}
    if type(result['inner_loop_required']) is not bool:
        raise ValueError('ours.inner_loop_required must be boolean')
    if result['inner_mode'] not in ('privileged', 'critic'):
        raise ValueError('ours.inner_mode must be privileged or critic')
    if result['outer_flow'] not in ('coordinated', 'legacy'):
        raise ValueError('ours.outer_flow must be coordinated or legacy')
    if result['inner_mode'] == 'critic' and result['outer_flow'] == 'coordinated':
        raise ValueError('coordinated outer flow requires privileged inner mode')
    if type(result['human_policy_enabled']) is not bool:
        raise ValueError('ours.human_policy_enabled must be boolean')
    if (not isinstance(result['human_policy_ruleset'], str)
            or not result['human_policy_ruleset'].strip()
            or not result['human_policy_ruleset'].isidentifier()):
        raise ValueError('ours.human_policy_ruleset must be a nonempty identifier')
    if result['human_policy_enabled'] and result['inner_mode'] != 'privileged':
        if 'human_policy_enabled' in value:
            raise ValueError('human policy interfaces require privileged inner mode')
        # The default is on for the production privileged protocol.  Legacy
        # critic fixtures have no L3 boundary and therefore receive an
        # explicit, deterministic opt-out instead of failing at construction.
        result['human_policy_enabled'] = False
    for key in set(DEFAULTS) - fractions - {'inner_loop_required', 'inner_mode', 'outer_flow',
                                            'human_policy_enabled', 'human_policy_ruleset'}:
        if type(result[key]) is not int or result[key] < (0 if key in zero_allowed else 1):
            raise ValueError(f'ours.{key} has invalid integer budget')
        if key in LIMITS and result[key] > LIMITS[key]:
            raise ValueError(f'ours.{key} exceeds architecture maximum {LIMITS[key]}')
    for key in fractions:
        if type(result[key]) not in (int, float) or not math.isfinite(result[key]) or not 0 <= result[key] <= 1:
            raise ValueError(f'ours.{key} must be in [0, 1]')
    if result['offline_memory_mb'] < 256:
        raise ValueError('ours.offline_memory_mb must be >= 256')
    if result['min_tool_sessions_per_outer'] > min(result['max_tools_per_outer'], result['tool_candidates_per_outer']):
        raise ValueError('minimum tool sessions exceeds available tool slots')
    if 'bootstrap_fix' in result:
        binding = result['bootstrap_fix']
        if not isinstance(binding, dict) or set(binding) != {'code', 'function'}:
            raise ValueError('bootstrap_fix requires code and function')
        if not isinstance(binding['function'], str) or not binding['function'].isidentifier():
            raise ValueError('bootstrap_fix.function must be a function name')
        path = Path(binding['code']).resolve(strict=True)
        result['bootstrap_fix'] = {**binding, 'code': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
    return result

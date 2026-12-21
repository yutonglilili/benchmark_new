"""Shared Benchmark selection over frozen initial/final validation results."""
import math


def policy_rank(row):
    """ASPIRE uses the same descending key for development and validation."""
    rate = row.get('success_rate')
    progress = row.get('mean_progress_score')
    return (rate if rate is not None else -1, progress if progress is not None else -1)


def select_validation_winner(validation, initial, final, *, expected_seeds=None, selection_mode="success_then_progress"):
    """Rank whole-task success then progress. Exact ties favor the final policy.

    This function accepts validation only. Held-out outcomes and method-specific
    training rewards cannot influence the selected policy.
    """
    if selection_mode not in ("success_then_progress", "success_only"):
        raise ValueError("unknown validation selection mode")
    rows = {}
    for row in (validation or {}).get('candidates', []):
        name = row.get('candidate')
        if name in rows:
            raise RuntimeError('Complete validation is required: duplicate candidate results')
        rows[name] = row
    scores = {}
    for name in {initial, final}:
        row = rows.get(name, {})
        values = ((row.get('success_rate'),) if selection_mode == 'success_only'
                  else policy_rank(row))
        usable = (row.get('complete') is True and not row.get('missing_seeds')
                  and all(type(v) in (int, float) and math.isfinite(v) and 0 <= v <= 1
                          for v in values))
        if expected_seeds is not None:
            observed = [t['instance_id'] for t in row.get('trials', [])
                        if t.get('status') == 'complete']
            usable = (usable and row.get('requested_instance_ids') == list(expected_seeds)
                      and len(observed) == len(expected_seeds)
                      and set(observed) == set(expected_seeds))
        if not usable:
            raise RuntimeError('Complete validation is required for selection; held-out results cannot select a strategy')
        scores[name] = values
    winner = final if scores[final] >= scores[initial] else initial
    return {'selection_method': ('ours-validation-success-only-tie-evolution-v1' if selection_mode == 'success_only'
                                 else 'validation_task_success_rate_then_mean_progress'),
            'selection_scores': scores,
            'selection_score_fields': (['task_success_rate'] if selection_mode == 'success_only'
                                       else ['task_success_rate', 'mean_progress_score']),
            'winner': winner, 'validation_winner': winner}


def evaluate_frozen_policies(evaluate, policies, *, initial, final, validation_seeds,
                             evaluation_seeds, validation_path, heldout_path,
                             validation_phase, heldout_phase, selection_mode="success_then_progress"):
    """One final evaluation protocol shared by ASPIRE and Ours.

    Methods hand over frozen policies. Validation selects between the initial
    and final submissions; only that winner is then evaluated on held-out seeds.
    """
    validation = evaluate(policies, validation_seeds, validation_path, validation_phase)
    selection = select_validation_winner(validation, initial, final,
                                         expected_seeds=validation_seeds, selection_mode=selection_mode)
    from pathlib import Path
    from .model_policy import _json
    _json(Path(validation_path).parent / 'selection.json', selection)
    winner = selection['winner']
    heldout = evaluate({winner: policies[winner]}, evaluation_seeds, heldout_path, heldout_phase)
    rows = heldout.get('candidates', [])
    if len(rows) != 1 or rows[0].get('candidate') != winner:
        raise RuntimeError('Selected validation winner lacks complete held-out results')
    row = rows[0]
    observed = [t['instance_id'] for t in row.get('trials', []) if t.get('status') == 'complete']
    if (row.get('complete') is not True or row.get('missing_seeds')
            or row.get('requested_instance_ids') != list(evaluation_seeds)
            or len(observed) != len(evaluation_seeds) or set(observed) != set(evaluation_seeds)):
        raise RuntimeError('Selected validation winner lacks complete held-out results')
    return {**selection, 'validation': validation, 'heldout': heldout,
            'selected_result': row,
            'heldout_not_evaluated': [name for name in policies if name != winner]}

"""Structural ownership metadata; semantic hypotheses remain agent decisions."""

def validate_optimization_plan(plan, pending=(), *, enforce_boundary_change=True, allow_interface_changes=False):
    """Require explicit decision ownership before consuming a ToolSession."""
    for candidate in plan.get('tool_candidates', []):
        if candidate.get('disposition') not in ('select', 'extract'):
            continue
        brief = candidate.get('optimization')
        if not isinstance(brief, dict):
            raise ValueError(f"candidate {candidate['candidate_id']} requires optimization ownership metadata")
        for key in ('input_names', 'output_names', 'owned_decisions', 'evaluation_targets'):
            if not isinstance(brief.get(key), list) or not brief[key] or any(
                    not isinstance(item, str) or not item.strip() for item in brief[key]):
                raise ValueError(f"candidate {candidate['candidate_id']} optimization.{key} must be nonempty strings")
        semantics = brief.get('preserved_semantics')
        if isinstance(semantics, list) and semantics and all(
                isinstance(item, str) and item.strip() for item in semantics):
            # Equivalent textual clauses, not relaxed ownership or fewer constraints.
            semantics = '\n'.join(semantics)
        if not isinstance(semantics, str) or not semantics.strip():
            raise ValueError(f"candidate {candidate['candidate_id']} optimization.preserved_semantics "
                             'must be nonempty text or a list of nonempty text clauses')
        brief['preserved_semantics'] = semantics
        if 'privileged_checks' in brief:
            from .inner.evaluate import validate_checks
            validate_checks(brief['privileged_checks'])
        boundary = candidate.get('extraction', {})
        if not allow_interface_changes and boundary.get('mode') == 'region' and (brief['input_names'] != boundary.get('input_names')
                or brief['output_names'] != boundary.get('output_names')):
            raise ValueError('optimization interface must match the exact region extraction inputs/outputs')
        for failure in pending if enforce_boundary_change else ():
            if candidate.get('source_ref') == 'tool:' + str(failure.get('tool_id')):
                old = failure.get('failed_optimization')
                if old and all(brief[key] == old[key] for key in ('input_names', 'output_names', 'owned_decisions')):
                    raise ValueError('repeated failed boundary must change inputs/output control or select another relevant computation')
    return plan

"""Branch protocol: plans, immutable scaffold, single-tool proposals and handoffs."""
import re
from .registry import fingerprint

PROTOCOL_VERSION = 20
DESIGN_ID = 'offline_multicandidate_tool_evolution'
SCHEMA_VERSION = 11
DESIGN_FINGERPRINT = fingerprint([DESIGN_ID, SCHEMA_VERSION])
ACTIONS = {'boundary_repair', 'policy_repair', 'critic_repair', 'collect_evidence', 'stop'}


def validate_tool_proposal(value, evidence_ids):
    if not isinstance(value, dict):
        raise ValueError('tool proposal must be an object')
    # Report every independent metadata defect together. Fail-fast feedback can
    # spend another bounded Actor submission repairing only the first defect.
    errors = []
    if not isinstance(value.get('hypothesis'), str) or not value['hypothesis'].strip():
        errors.append('tool proposal requires a nonempty string hypothesis')
    refs = value.get('evidence_refs')
    if not isinstance(refs, list) or not refs or any(not isinstance(ref, str) for ref in refs):
        errors.append('tool proposal evidence_refs must be a nonempty list of exact evidence ID strings')
    if isinstance(refs, list):
        invalid = [ref for ref in refs if isinstance(ref, str) and ref not in evidence_ids]
        if invalid:
            errors.append(f'tool proposal contains unknown evidence_refs: {invalid!r}; copy exact IDs from supplied evidence')
    if errors:
        raise ValueError('; '.join(errors))
    return value


def validate_plan(value, registry, evidence_ids):
    if not isinstance(value, dict) or not isinstance(value.get('tool_targets'), list):
        raise ValueError('plan requires tool_targets list and optional policy_issue')
    for target in value['tool_targets']:
        if not isinstance(target, dict) or not isinstance(target.get('tool_id'), str):
            raise ValueError('tool target must be an object with string tool_id')
        if type(target.get('priority', 100)) is not int:
            raise ValueError('target priority must be an integer')
        if not isinstance(target.get('depends_on', []), list) or any(not isinstance(t, str) for t in target.get('depends_on', [])):
            raise ValueError('depends_on must contain stable tool IDs')
        if target.get('tool_id') not in registry['tools']:
            raise ValueError('target tool_id is not registered; extract during policy preparation first')
        if not isinstance(target.get('failure_hypothesis'), str) or not target['failure_hypothesis']:
            raise ValueError('target requires failure_hypothesis')
        refs = target.get('evidence_refs')
        if not isinstance(refs, list) or not refs or any(not isinstance(ref, str) or ref not in evidence_ids for ref in refs):
            raise ValueError('target requires actual development evidence_refs')
        if any(t not in registry['tools'] for t in target.get('depends_on', [])):
            raise ValueError('unknown upstream dependency')
        if target['tool_id'] in target.get('depends_on', []):
            raise ValueError('a tool cannot depend on its own evolution')
    if value.get('policy_issue') is not None and not isinstance(value['policy_issue'], (dict, str)):
        raise ValueError('invalid policy_issue')
    return value


def validate_handoff(value, *, evidence_ids=None, source=None, optimization=None):
    if not isinstance(value, dict):
        raise ValueError('handoff requires action, evidence, reason')
    # A list of textual clauses carries the same explanation as paragraphs.
    # Normalize the returned view without rewriting the submitted document or
    # inventing missing fields, action aliases, evidence IDs or source ranges.
    for key in ('evidence', 'reason'):
        clauses = value.get(key)
        if isinstance(clauses, list) and clauses and all(
                isinstance(clause, str) and clause.strip() for clause in clauses):
            value = {**value, key: '\n'.join(clauses)}
    errors = []
    action = value.get('action') if isinstance(value.get('action'), str) else None
    if action not in ACTIONS or not all(
            isinstance(value.get(k), str) and value[k] for k in ('evidence', 'reason')):
        errors.append('handoff requires action, evidence, reason')
    # Explain independently malformed repair fields in the same bounded retry,
    # even when the required action key is missing. Never accept an alias.
    repair = action in ('boundary_repair', 'policy_repair') or (
        action not in ACTIONS and any(k in value for k in ('missing_inputs','missing_output_control','required_source_region')))
    if action in ('boundary_repair', 'policy_repair', 'critic_repair') or repair:
        if evidence_ids is not None:
            refs = value.get('evidence_refs')
            if not isinstance(refs, list) or not refs or any(not isinstance(r, str) or r not in evidence_ids for r in refs):
                errors.append('repair handoff requires exact actual evidence_refs')
    if repair:
        for key in ('missing_inputs', 'missing_output_control'):
            if not isinstance(value.get(key), list) or any(not isinstance(v, str) or not v.strip() for v in value[key]):
                errors.append('boundary handoff requires explicit ' + key)
        if not (value.get('missing_inputs') or value.get('missing_output_control')):
            errors.append('boundary handoff must identify missing inputs or output control')
        if not isinstance(value.get('required_source_region'), str) or not value['required_source_region'].strip():
            errors.append('boundary handoff requires a concrete required_source_region')
        elif source is not None:
            match = re.fullmatch(r'policy\.py:(\d+)-(\d+)', value['required_source_region'])
            if not match or not 1 <= int(match[1]) <= int(match[2]) <= len(source.splitlines()):
                errors.append('required_source_region must identify current policy.py:start-end lines')
        if optimization:
            if isinstance(value.get('missing_inputs'),list) and all(isinstance(v,str) for v in value['missing_inputs']):
                if set(value['missing_inputs']) & set(optimization['input_names']):
                    errors.append('claimed missing inputs already belong to the captured optimization interface')
            if isinstance(value.get('missing_output_control'),list) and all(isinstance(v,str) for v in value['missing_output_control']):
                if set(value['missing_output_control']) & set(optimization['output_names'] + optimization['owned_decisions']):
                    errors.append('claimed missing control already belongs to this optimization boundary')
    if errors:
        raise ValueError('; '.join(errors))
    return value

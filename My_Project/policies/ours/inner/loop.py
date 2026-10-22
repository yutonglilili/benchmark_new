"""Offline tool development over recorded public inputs and privileged snapshots."""
from pathlib import Path

from ..artifacts import read_json, verify_bundle, verify_tool_diff, write_json
from ..registry import tool_view, fingerprint
from ..evidence import scoped_archive, all_development_succeeded, recorded_development_success
from ..discovery import evidence_ids
from ..caller_context import caller_context
from ..scheduler import ToolSession
from .evidence import publish_cases, validate_queries, has_training_facts
from .evaluate import validate_checks
from .package import PackageEvaluator, package_cases, package_signature, candidate_catalog
from .selection import select, paired


def development_completion(reports, scaffold_version, seeds, root=None, *, prior_inner=False, head_version=None):
    """A completed inner comparison may succeed on either public-policy side."""
    for version, report in reports.items():
        if (head_version is None or version == head_version) and all_development_succeeded(report.get('live_trials', []), seeds):
            return {'version': version, 'report_candidate': version, 'side': 'candidate'}
        if (head_version is None or scaffold_version == head_version) and all_development_succeeded(report.get('live_baseline_trials', []), seeds):
            return {'version': scaffold_version, 'report_candidate': version, 'side': 'baseline'}
    if root is not None and (prior_inner or any(r.get('live_status') == 'complete' for r in reports.values())):
        observed = recorded_development_success(root, {head_version} if head_version else {scaffold_version, *reports}, seeds)
        if observed:
            return observed | {'report_candidate': None if observed['version'] == scaffold_version else observed['version'],
                               'side': 'baseline' if observed['version'] == scaffold_version else 'candidate'}
    return None


def candidate_interventions(archive, base, versions, training_seeds, *, execution_ids=None, whole_package=False):
    """Include exact paired runs, even when they never reach this tool."""
    data = archive if whole_package else scoped_archive(archive, base)
    executions = [e for e in data['executions'] if e['version'] in versions and e['seed'] in training_seeds
                  and (execution_ids is None or e['id'] in execution_ids)]
    ids = {i for e in executions for i in e['case_ids']}
    return {'cases': [c for c in data['cases'] if c['id'] in ids], 'executions': executions}


class PrivilegedInnerLoop:
    def __init__(self, campaign):
        self.campaign = campaign

    def run(self, ctx, number, scaffold, target, budget):
        if not self.campaign.coordinated():
            from .legacy import LegacyOfflineLoop
            return LegacyOfflineLoop(self.campaign).run(ctx, number, scaffold, target, budget)
        from .search import run
        return run(self.campaign, ctx, number, scaffold, target, budget)

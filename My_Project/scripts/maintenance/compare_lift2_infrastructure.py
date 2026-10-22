#!/usr/bin/env python3
"""Compare two agent_tool_manifest.json files; differences exit nonzero.

This checks shared execution infrastructure, not model/search-budget equivalence.
"""
import argparse
import json
from pathlib import Path

FIELDS = (
    'tool_ids', 'tool_schema_sha256', 'tool_contract_sha256',
    'lift2_tool_implementation_sha256', 'curobo_config_sha256',
    'service_models', 'record_agent_evidence', 'runtime_contract',
)


def differences(left, right):
    result = []
    for field in FIELDS:
        if field not in left or field not in right:
            result.append({'field': field, 'reason': 'missing provenance'})
        elif left[field] != right[field]:
            result.append({'field': field, 'left': left[field], 'right': right[field]})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('left', type=Path)
    parser.add_argument('right', type=Path)
    args = parser.parse_args()
    issues = differences(json.loads(args.left.read_text()), json.loads(args.right.read_text()))
    print(json.dumps({'shared_infrastructure_equal': not issues, 'differences': issues}, indent=2))
    return int(bool(issues))


if __name__ == '__main__':
    raise SystemExit(main())

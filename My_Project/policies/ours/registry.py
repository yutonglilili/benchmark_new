"""Controller-owned tool identities and complete comparison contexts."""
import ast
import hashlib
import json
from pathlib import Path
import re
import platform
import importlib.metadata


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def dependencies():
    versions = {'python': platform.python_version()}
    for distribution in importlib.metadata.distributions():
        name = distribution.metadata.get('Name')
        if name:
            versions[name.lower()] = distribution.version
    return versions


def validate_registry(source):
    source = Path(source)
    registry = json.loads((source / 'registry.json').read_text())
    if not isinstance(registry, dict) or set(registry) != {'tools'} or not isinstance(registry['tools'], dict):
        raise ValueError('registry.json requires tools mapping')
    origins = set()
    for tool_id, entry in registry['tools'].items():
        if not re.fullmatch(r't[0-9]{3,}', tool_id):
            raise ValueError('stable tool_id must be t followed by at least three digits')
        if not isinstance(entry, dict) or not all(isinstance(entry.get(k), str) and entry[k] for k in ('name', 'origin')):
            raise ValueError('tool entry requires name and stable extraction origin')
        if entry['origin'] in origins:
            raise ValueError('duplicate extraction origin cannot acquire a new tool identity')
        origins.add(entry['origin'])
        sites = entry.get('call_sites')
        if not isinstance(sites, list) or not sites or len(set(sites)) != len(sites) or any(not isinstance(s, str) or not s for s in sites):
            raise ValueError('tool requires unique nonempty call_sites')
        spec = json.loads((source / f'contracts/{tool_id}.json').read_text())
        if not isinstance(spec, dict):
            raise ValueError('contract must be an object')
        from .contract_checks import validate_schema
        from .replay_compare import validate_comparison
        try:
            validate_schema(spec.get('output_schema', {}))
        except ValueError as exc:
            raise ValueError(f'contracts/{tool_id}.json: {exc}') from exc
        validate_comparison(spec.get('replay_comparison', {}))
        if (type(spec.get('replayable')) is not bool or
                not all(isinstance(spec.get(k), str) and spec[k] for k in ('name', 'purpose'))):
            raise ValueError('contract requires name, purpose, replayable')
        if spec['name'] != entry['name']:
            raise ValueError('registry and contract name mismatch')
        ast.parse((source / f'tools/{tool_id}.py').read_text())
    ast.parse((source / 'policy.py').read_text())
    return registry


def verify_lineage(old, new):
    if set(old['tools']) - set(new['tools']):
        raise ValueError('registered identities must be retained, even when no longer called')
    old_origins = {e['origin']: k for k, e in old['tools'].items()}
    for key, entry in new['tools'].items():
        if entry['origin'] in old_origins and old_origins[entry['origin']] != key:
            raise ValueError('renaming/re-registering a tool cannot change its stable identity')
        if key in old['tools'] and old['tools'][key]['origin'] != entry['origin']:
            raise ValueError('cannot assign existing tool_id to another origin')


def context_scope(bundle, task_id, tool_id):
    bindings = bundle['registry']
    scope = {'task_id': task_id, 'tool_id': tool_id,
            'contract_hash': bundle['hashes'][f'contracts/{tool_id}.json'],
            'policy_hash': bundle['hashes']['policy.py'],
            'registry_binding_hash': fingerprint(bindings),
            'other_tools': {t: bundle['hashes'][f'tools/{t}.py'] for t in bindings['tools'] if t != tool_id},
            'runtime_hash': bundle['hashes']['runtime.py'],
            'dependencies': bundle['dependencies']}
    if 'pose_api.py' in bundle['hashes']:
        scope['pose_format_hash'] = bundle['hashes']['pose_api.py']
    return scope


def context_ids(bundle, task_id, tool_id):
    scope = context_scope(bundle, task_id, tool_id)
    return {site: fingerprint(scope | {'call_site_id': site})
            for site in bundle['registry']['tools'][tool_id]['call_sites']}


def tool_view(bundle, task_id, tool_id):
    return {'tool_id': tool_id, 'version': bundle['hashes'][f'tools/{tool_id}.py'],
            'source': bundle['files'][f'tools/{tool_id}.py'],
            'spec': bundle['contracts'][tool_id], 'contexts': context_ids(bundle, task_id, tool_id),
            'scope': context_scope(bundle, task_id, tool_id)}

"""Executable diagnostic experience. Rule reuse never transfers probability trust."""
from pathlib import Path
import shutil
from .artifacts import read_json
from .registry import fingerprint
from robolab.benchmark.aspire_execution import write_json, digest
from .runtime import encode

RIGID = '''def assess(inputs, output, context):
    import numpy as np
    a = np.asarray(output)
    if a.shape != (4, 4):
        return {"status":"unknown", "probability_success":None, "metrics":{}}
    finite = bool(np.isfinite(a).all())
    error = float(np.linalg.norm(a[:3,:3].T @ a[:3,:3] - np.eye(3))) if finite else None
    valid = finite and error < 1e-5 and abs(float(np.linalg.det(a[:3,:3])) - 1) < 1e-5 and bool(np.allclose(a[3], [0,0,0,1]))
    return {"status":"pass" if valid else "fail", "probability_success":None,
            "metrics":{"orthogonality_error":error, "finite":finite},
            "reason":"Rigid transform validity only; no target pose or task truth"}
'''


class PatternLibrary:
    def __init__(self, root):
        self.root = Path(root)
        path = self.root / 'rigid_transform_validity'
        if not path.exists():
            path.mkdir(parents=True)
            (path / 'critic.py').write_text(RIGID)
            import numpy as np
            write_json(path / 'pattern.json', {
                'evaluation_spec': {'purpose': 'Independent rigid-transform diagnostics',
                    'metrics': {'orthogonality_error': {'meaning': 'Rotation orthogonality residual', 'direction': 'min', 'unit': 'dimensionless', 'reference_kind': 'mathematical'},
                                'finite': {'meaning': 'All entries finite', 'direction': 'diagnostic', 'unit': 'boolean', 'reference_kind': 'mathematical'}},
                    'checks': [{'property': 'rotation_orthogonality', 'metric': 'orthogonality_error', 'path': []}],
                    'probability_model': {'kind': 'none', 'features': []}, 'unknown_when': ['No task probability reference']},
                'preconditions': {'output_kind': 'rigid_transform', 'units_required': False},
                'code_sha256': digest(path / 'critic.py'),
                'tests': [{'inputs': encode(None), 'output': encode(np.eye(4)), 'expected': 'pass'},
                          {'inputs': encode(None), 'output': encode(np.zeros((4, 4))), 'expected': 'fail'}],
                'known_failures': ['Does not establish frame consistency, target accuracy or task success'],
                'provenance': {'kind': 'controller_mathematical_rule', 'phase': 'training_only'}})

    def applicable(self, spec, runner):
        accepted = []
        for path in sorted(self.root.glob('*/pattern.json')):
            entry = read_json(path)
            if entry['provenance'].get('phase') != 'training_only':
                continue
            pre = entry['preconditions']
            if 'contract_hash' in pre and pre['contract_hash'] != fingerprint(spec):
                continue
            if 'output_kind' in pre and pre['output_kind'] != spec.get('output_kind'):
                continue
            source = path.parent / 'critic.py'
            if digest(source) != entry['code_sha256']:
                raise ValueError('frozen pattern changed')
            tests = entry['tests']
            if tests and all(runner.assess(source, {'inputs': t['inputs'], 'spec': spec}, t['output'])['status'] == t['expected'] for t in tests):
                accepted.append({'source': str(source), 'metadata': entry})
        return accepted

    def record(self, source, spec, training, runner, *, evaluation_spec=None):
        tests = []
        for case in training['cases'][:8]:
            if not case.get('input_replayable') or not case.get('output_replayable'):
                continue
            result = runner.assess(source, case, case['output'])
            if result['status'] != 'unknown':
                tests.append({'inputs': case['inputs'], 'output': case['output'], 'expected': result['status'],
                              'source_case': case['id'], 'source_group': case['group']})
        if not tests:
            return
        key = fingerprint([digest(source), spec, evaluation_spec])
        path = self.root / key
        if path.exists():
            return
        path.mkdir(parents=True)
        shutil.copyfile(source, path / 'critic.py')
        write_json(path / 'pattern.json', {'preconditions': {'contract_hash': fingerprint(spec)},
            'evaluation_spec': evaluation_spec,
            'code_sha256': digest(source), 'tests': tests,
            'known_failures': ['Regression fixtures verify executable behavior, not independent local correctness',
                               'Task probability must be recalibrated in every new context'],
            'provenance': {'kind': 'training_diagnostic', 'phase': 'training_only'}})

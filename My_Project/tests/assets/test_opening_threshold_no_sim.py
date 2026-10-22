"""Exercise the real pure predicates without importing/launching Isaac Sim."""
import ast
from pathlib import Path

import pytest
import torch


ROOT = Path(__file__).resolve().parents[2]


def load_nodes(relative, names, namespace):
    tree = ast.parse((ROOT / relative).read_text())
    nodes = [n for n in tree.body if
        isinstance(n, ast.FunctionDef) and n.name in names or
        isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in names for t in n.targets)]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), relative, 'exec'), namespace)
    return namespace


@pytest.mark.parametrize('env_id', [None, 0])
def test_single_revolute_strictly_above_sixty(env_id):
    ns = load_nodes('robolab/tasks/single_skill_tasks/common.py',
        {'REVOLUTE_OPEN_DEG', 'opened_revolute'},
        {'rotation_since_reset': lambda env, obj, env_id: torch.tensor([59.9, 60., 60.1])
            if env_id is None else torch.tensor(env)})
    assert ns['REVOLUTE_OPEN_DEG'] == 60.
    if env_id is None:
        assert ns['opened_revolute'](None, 'door').tolist() == [False, False, True]
    else:
        assert not ns['opened_revolute'](60., 'door', env_id=0)
        assert ns['opened_revolute'](60.1, 'door', env_id=0)


def test_combo_revolute_boundary_and_prismatic_criterion_unchanged():
    # Stub only quaternion arithmetic to produce exact boundary angles. The
    # native predicate's comparison and both branches execute unchanged.
    ns = load_nodes('robolab/tasks/combo_skill_tasks/evaluation.py', {'joint_open'},
        {'torch': torch, 'rotate': lambda q, p: p, 'conjugate': lambda q: q,
         'multiply': lambda a, b: b})
    class World:
        def get_pose(self, name):
            return torch.tensor([[.2, 0., 0.]], dtype=torch.float64), torch.tensor([[1., 0., 0., 0.]], dtype=torch.float64)
    ref = {'revolute': True, 'closed_quaternion': [1., 0., 0., 0.]}
    # At zero angular change, equality to a zero threshold must also fail.
    assert not ns['joint_open'](World(), 'door', 'fixed', ref, 0.).item()
    ref = {'revolute': False, 'closed_position': [-.2, 0., 0.], 'axis': [1., 0., 0.]}
    assert ns['joint_open'](World(), 'drawer', 'fixed', ref, .2).item()

"""A drawer remeasurement must preserve its old pose when detection is absent."""
import numpy as np
import pytest

from policies.ours.discovery import reference_source, inventory, validate_discovery


SOURCE = '''import numpy as np
def update(c2, contact, q_xyzw):
    if c2 is not None:
        progress = float(np.linalg.norm(c2 - contact))
        contact = c2
        q_xyzw = np.array([0., 0., 0., 1.])
    else:
        progress = None
    return progress, contact, q_xyzw
'''


def reference(inputs):
    return reference_source(SOURCE, {'name': 'update', 'line_range': [2, 9]},
        {'mode': 'region', 'line_range': [3, 8], 'input_names': inputs,
         'output_names': ['progress', 'contact', 'q_xyzw']})


def test_drawer_missing_prior_quaternion_is_rejected_before_reference_replay():
    with pytest.raises(ValueError, match='prior caller state.*q_xyzw'):
        reference(['c2', 'contact'])


def test_captured_old_pose_survives_missing_detection_without_recomputation():
    tool, caller = {}, {}
    exec(reference(['c2', 'contact', 'q_xyzw']), tool)
    exec(SOURCE, caller)
    old_contact = np.array([1., 2., 3.])
    old_quaternion = np.array([0., 0., .6, .8])
    for detected in (None, np.array([1., 2.1, 3.])):
        expected = caller['update'](detected, old_contact, old_quaternion)
        actual = tool['run']({'c2': detected, 'contact': old_contact, 'q_xyzw': old_quaternion})
        assert actual['progress'] == expected[0]
        np.testing.assert_array_equal(actual['contact'], expected[1])
        np.testing.assert_array_equal(actual['q_xyzw'], expected[2])


def test_both_branches_assigning_an_output_need_no_old_state():
    source = 'def choose(x):\n    if x:\n        goal = 1\n    else:\n        goal = 2\n'
    reference = reference_source(source, {'name': 'choose', 'line_range': [1, 5]},
        {'mode': 'region', 'line_range': [2, 5], 'input_names': ['x'], 'output_names': ['goal']})
    tool = {}; exec(reference, tool)
    assert tool['run']({'x': True}) == {'goal': 1}
    assert tool['run']({'x': False}) == {'goal': 2}


def test_zero_iteration_loop_needs_prior_state():
    source = 'def choose(items, goal):\n    for item in items:\n        goal = item\n'
    boundary = {'mode': 'region', 'line_range': [2, 3],
                'input_names': ['items'], 'output_names': ['goal']}
    with pytest.raises(ValueError, match='prior caller state.*goal'):
        reference_source(source, {'name': 'choose', 'line_range': [1, 3]}, boundary)
    boundary['input_names'].append('goal')
    tool = {}; exec(reference_source(source, {'name': 'choose', 'line_range': [1, 3]}, boundary), tool)
    assert tool['run']({'items': [], 'goal': 3}) == {'goal': 3}
    assert tool['run']({'items': [4, 5], 'goal': 3}) == {'goal': 5}


def test_declared_blockers_and_body_range_guide_a_nested_push_boundary(tmp_path):
    source = ('import numpy as np\ndef acquire():\n    return get_robot_position()[0]\n'
              'def main(point):\n    def push_line():\n'
              '        return point - np.array([.1,0,0]), point + np.array([.2,0,0])\n'
              '    return push_line()\n')
    path = tmp_path/'policy.py'; path.write_text(source)
    bundle = {'version':'parent','files':{'policy.py':str(path)},
              'hashes':{'policy.py':'source'},'registry':{'tools':{}}}
    catalogue = inventory(bundle,'task',{'cases':[],'executions':[]})
    acquire = next(e for e in catalogue['entries'] if e['name']=='acquire')
    push = next(e for e in catalogue['entries'] if e['name']=='main.push_line')
    assert acquire['supported_blockers'] == ['runtime_dependency']
    assert push['line_range'] == [5,6] and push['body_line_range'] == [6,6]
    boundary = {'mode':'region', 'line_range':push['body_line_range'],
                'input_names':['point'], 'output_names':['start','end']}
    tool = {}; exec(reference_source(source,push,boundary),tool)
    result = tool['run']({'point':np.array([1.,2.,3.])})
    np.testing.assert_allclose(result['start'],[.9,2,3])
    np.testing.assert_allclose(result['end'],[1.2,2,3])
    candidates = [{'candidate_id':e['name'],'source_ref':e['source_ref'],
                   'disposition':'not_relevant','reason':'not the selected step','evidence_refs':['execution']}
                  for e in catalogue['entries']]
    row = next(c for c in candidates if c['source_ref']==push['source_ref'])
    row.update(disposition='extract',failure_hypothesis='improve push targets',extraction=boundary)
    blocked = next(c for c in candidates if c['source_ref']==acquire['source_ref'])
    blocked.update(disposition='blocked',blocker={'kind':'runtime_dependency'})
    plan = {'tool_candidates':candidates,'tool_targets':[]}
    archive = {'cases':[],'executions':[{'id':'execution'}]}
    validate_discovery(plan,catalogue,archive,source=source,check_interfaces=True)
    # An actual wrong-kind submission must identify the candidate and tell
    # the Actor the supported replacement, rather than fail opaquely.
    blocked['blocker']['kind']='missing_calls'
    with pytest.raises(ValueError,match="candidate acquire.*supported_blockers=.*runtime_dependency"):
        validate_discovery(plan,catalogue,archive,source=source)

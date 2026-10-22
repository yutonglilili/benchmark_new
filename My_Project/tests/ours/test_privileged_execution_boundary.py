"""Exercise the real candidate interpreters, without starting another simulator."""
from pathlib import Path
import time

import pytest

from policies.ours.artifacts import read_json, seal_bundle
from policies.ours.config import resolve_method
from policies.ours.offline import OfflineRunner
from policies.ours.runtime import encode
from robolab.benchmark.aspire_execution import prepare_program_files
from robolab.benchmark.policy_execution import PolicyProcess
from .helpers import package


def test_unsealed_draft_can_import_public_pose_adapter(tmp_path):
    source = tmp_path/'developer/outputs/candidate'
    package(source, 1)
    assert not (source/'pose_api.py').exists()
    private = tmp_path/'developer/inputs/pose_api.py'
    private.parent.mkdir(parents=True)
    private.write_text('raise RuntimeError("PRIVATE_ADAPTER_CANARY")\n')
    tool = source/'tools/t001.py'
    tool.write_text('from pose_api import Pose\n'
                    'def run(inputs):\n'
                    '    return Pose.world(inputs["x"], [0, 0, 0, 1], reference_point="public_api_tool_frame")\n')
    runner = OfflineRunner(resolve_method({}))
    probe = runner.call(tool, {'mode': 'probe'})
    assert probe['status'] == 'ok', probe
    result = runner.tool(tool, {'inputs': encode({'x': [1, 2, 3]})})
    assert result['status'] == 'ok', result
    from policies.ours.runtime import decode
    pose = decode(result['output'])
    assert pose['pose_format'] == 'ours.pose/v1'
    assert list(pose['position']) == [1, 2, 3]
    (source/'pose_api.py').write_text('raise RuntimeError("MODIFIED_ADAPTER_CANARY")\n')
    with pytest.raises(ValueError, match='controller-owned pose adapter changed'):
        runner.call(tool, {'mode': 'probe'})


def test_joint_public_helpers_work_without_granting_teacher_files(tmp_path):
    source = tmp_path/'developer/outputs/candidate'
    package(source, 2)
    secret = tmp_path/'developer/inputs/privileged_api.py'
    secret.parent.mkdir(parents=True)
    secret.write_text('TEACHER_CANARY = "PRIVATE_TEACHER_CANARY"\n')
    (source/'tools/unregistered.py').write_text('ANSWER = "UNREGISTERED_CANARY"\n')
    tool = source/'tools/t001.py'
    tool.write_text('from tools.t002 import run as helper\ndef run(inputs): return helper(inputs) + 1\n')
    runner = OfflineRunner(resolve_method({}))
    assert runner.tool(tool, {'inputs': encode({'x': 3})})['output'] == 4
    attacks = [f'open({str(secret)!r}).read()',
               '__import__("inputs." + "privileged_api", fromlist=["TEACHER_CANARY"])',
               '__import__("policies.ours." + "privileged", fromlist=["PrivilegedScene"])',
               '__import__("tools.unregistered", fromlist=["ANSWER"])']
    for expression in attacks:
        # Go through the allowed sibling import, rather than testing only the
        # statically rejected direct teacher imports in the entry module.
        (source/'tools/t002.py').write_text(f'def run(inputs): return {expression}\n')
        result = runner.tool(tool, {'inputs': encode({'x': 3})})
        assert result['status'] == 'error', result
        assert 'PRIVATE_TEACHER_CANARY' not in str(result)
        assert 'UNREGISTERED_CANARY' not in str(result)


def test_sealed_policy_process_denies_private_files_and_dynamic_teacher_imports(tmp_path):
    workspace = tmp_path/'developer'
    for name in ('inputs', 'outputs', 'evidence'):
        (workspace/name).mkdir(parents=True)
    secret = workspace/'inputs/privileged_api.py'
    secret.write_text('TEACHER_CANARY = "PRIVATE_TEACHER_CANARY"\n')
    helper = workspace/'inputs/privileged_measurements.py'
    helper.write_text('TEACHER_CANARY = "PRIVATE_ANALYSIS_HELPER_CANARY"\n')
    raw = tmp_path/'simulator/ours_privileged/pose.json'
    raw.parent.mkdir(parents=True)
    raw.write_text('PRIVATE_NATIVE_POSE_CANARY')
    scratch_private = tmp_path/'developer-tmp/teacher.txt'
    scratch_private.parent.mkdir()
    scratch_private.write_text('PRIVATE_SCRATCH_CANARY')
    source = workspace/'outputs/candidate'
    package(source, 2)
    attacks = [f'open({str(p)!r}).read()' for p in (secret, helper, raw, scratch_private)] + [
        'open("inputs/privileged_api.py").read()',
        '__import__("inputs." + "privileged_api", fromlist=["TEACHER_CANARY"])',
        '__import__("inputs." + "privileged_measurements", fromlist=["TEACHER_CANARY"])',
        '__import__("policies.ours." + "privileged", fromlist=["PrivilegedScene"])']
    (source/'tools/t001.py').write_text(
        'from tools.t002 import run as helper\n'
        'def run(inputs):\n'
        f'    expressions = {attacks!r}\n'
        '    blocked = []\n'
        '    for expression in expressions:\n'
        '        try: eval(expression)\n'
        '        except (OSError, ImportError): blocked.append(True)\n'
        '        else: blocked.append(False)\n'
        '    assert all(blocked), blocked\n'
        '    return helper(inputs) + 1\n')
    (source/'policy.py').write_text(
        'from runtime import call_tool\n'
        'record_result(call_tool("t001", {"x": 3}, call_site_id="main"))\n'
        'assert "PrivilegedScene" not in globals()\n'
        'assert "SnapshotScene" not in globals()\n')
    bundle = seal_bundle(source, tmp_path/'bundles/candidate', resolve_method({}))
    context = read_json(Path(bundle['code'] + '.context.json'))
    program = tmp_path/'execution'
    prepare_program_files(Path(context['working_directory']), program)
    imports = program/Path(context['import_directory']).relative_to(context['working_directory'])
    scratch = tmp_path/'execution-tmp'
    scratch.mkdir()
    process = PolicyProcess(program, imports, task_tmp=scratch)
    observed = []
    deadline = time.monotonic() + 40
    def check():
        if time.monotonic() > deadline:
            raise TimeoutError('policy boundary test deadline')
    try:
        result = process.execute(Path(bundle['code']).read_text(), {}, {},
                                 {'record_result': observed.append}, check, {})
        assert result['ok'], result
        assert observed == [4]
        assert 'PRIVATE_' not in result['stdout']
    finally:
        process.close()

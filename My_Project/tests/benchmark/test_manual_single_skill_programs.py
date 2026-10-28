"""Contracts for the final, byte-identical public single-skill programs."""
import ast
import hashlib
import json
from pathlib import Path

import pytest

from scripts.manual.run_formal_single_skill_suite import compile_program, freeze_manual_source, selected_single_tasks

ROOT=Path(__file__).resolve().parents[2]
MANUAL=ROOT/'manual_codes/single_skill'
MANIFEST=json.loads((MANUAL/'MANIFEST.json').read_text())


def test_collection_contains_exactly_the_formal24_tasks_and_one_program_each():
    selected=set(selected_single_tasks(ROOT/'configs/benchmark/default.yaml'))
    assert len(selected)==24 and selected==set(MANIFEST['tasks'])
    assert {p.name for p in MANUAL.glob('task_*.py')}=={entry['file'] for entry in MANIFEST['tasks'].values()}
    assert MANIFEST['policy_seconds']==300 and MANIFEST['public_tools']==30
    assert not(MANUAL/'oracle.py').exists()and not(MANUAL/'tools_common.py').exists()


@pytest.mark.parametrize('task',sorted(MANIFEST['tasks']))
def test_formal_loader_preserves_actual_tested_bytes_and_public_imports(task):
    entry=MANIFEST['tasks'][task];data=(MANUAL/entry['file']).read_bytes()
    assert hashlib.sha256(data).hexdigest()==entry['sha256']
    assert compile_program(task,MANUAL).encode()==data
    tree=ast.parse(data)
    compile(tree,str(MANUAL/entry['file']),'exec')
    for node in ast.walk(tree):
        imports=([x.name for x in node.names]if isinstance(node,ast.Import)
                 else[node.module]if isinstance(node,ast.ImportFrom)else[])
        assert all(name.split('.')[0]in{'math','numpy','scipy'}for name in imports)
        if isinstance(node,ast.Call)and isinstance(node.func,ast.Name):
            assert node.func.id not in{'open','eval','exec','compile','__import__','getattr','setattr','vars'}
    assert entry['total']==16 and len(entry['failed_seeds'])==16-entry['successes']


def test_formal_loader_rejects_modified_fixed_program(tmp_path):
    task=next(iter(MANIFEST['tasks']));entry=MANIFEST['tasks'][task]
    manifest={**MANIFEST,'tasks':{task:entry}}
    (tmp_path/'MANIFEST.json').write_text(json.dumps(manifest))
    (tmp_path/entry['file']).write_bytes((MANUAL/entry['file']).read_bytes()+b'\n# changed\n')
    with pytest.raises(ValueError,match='verified code hash'):
        compile_program(task,tmp_path)


def test_legacy_source_compilation_remains_available_for_explicit_archived_sources(tmp_path):
    (tmp_path/'tools_common.py').write_text('import math\n')
    (tmp_path/'runner.py').write_text("TASKS={'example':None}\ndef run(task,tools):\n    return True\n")
    code=compile_program('example',tmp_path)
    assert "RESULT = run('example', globals())"in code


@pytest.mark.parametrize('kind',['fixed','legacy'])
def test_source_snapshot_preserves_both_supported_formats(tmp_path,kind):
    source=MANUAL
    if kind=='legacy':
        source=tmp_path/'legacy';source.mkdir()
        (source/'tools_common.py').write_text('import math\n')
        (source/'runner.py').write_text("TASKS={'example':None}\ndef run(task,tools):\n    return True\n")
    target=tmp_path/'snapshot';freeze_manual_source(source,target)
    if kind=='fixed':
        for task in MANIFEST['tasks']:
            assert compile_program(task,target)==compile_program(task,source)
        assert not(target/'runner.py').exists()
    else:
        assert compile_program('example',source)==compile_program('example',target)
    assert not(target/'oracle.py').exists()

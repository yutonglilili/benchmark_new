"""Harmless helper declaration order must not reject preserved extraction."""
import pytest

from policies.ours.artifacts import semantic_digest
from policies.ours.discovery import same_extracted_algorithm


def files(tmp_path, original, submitted):
    a, b = tmp_path/'reference.py', tmp_path/'submitted.py'
    a.write_text(original); b.write_text(submitted)
    return a, b


def test_banana_like_helpers_can_reorder_without_an_algorithm_change(tmp_path):
    helpers = ['def multiply(x): return x * 2\n', 'def rotate(x): return x + 1\n',
               'def yaw(x): return x / 2\n']
    run = 'def run(inputs): return multiply(rotate(yaw(inputs["x"])))\n'
    a, b = files(tmp_path, 'import numpy as np\n'+''.join(helpers)+run,
                 'import numpy as np\n'+helpers[0]+helpers[2]+helpers[1]+run)
    assert same_extracted_algorithm(a,b) and semantic_digest(a)==semantic_digest(b)
    # Controller dependency closure can also emit a redundant import between
    # the helper block and run; normalization still keeps the computation exact.
    a.write_text('import numpy as np\n'+''.join(helpers)+'import numpy as np\n'+run)
    assert same_extracted_algorithm(a,b)
    b.write_text(b.read_text().replace('return x + 1','return x + 2'))
    assert not same_extracted_algorithm(a,b)


@pytest.mark.parametrize('source,swap', [
    ('def first(): return 1\ndef second(value=first): return value()\n',
     'def second(value=first): return value()\ndef first(): return 1\n'),
    ('@register\ndef first(): return 1\n@register\ndef second(): return 2\n',
     '@register\ndef second(): return 2\n@register\ndef first(): return 1\n'),
    ('def first(): return 1\ndef first(): return 2\n',
     'def first(): return 2\ndef first(): return 1\n'),
    ('def first(): return 1\nSAVED = first\ndef second(): return 2\n',
     'def second(): return 2\nSAVED = first\ndef first(): return 1\n'),
    ('def first(): return 1\ndef second(): return 2\ndef run(inputs): return list(globals())\n',
     'def second(): return 2\ndef first(): return 1\ndef run(inputs): return list(globals())\n'),
])
def test_definition_time_effects_and_observed_order_remain_distinct(tmp_path,source,swap):
    a,b = files(tmp_path,source,swap)
    assert semantic_digest(a)!=semantic_digest(b)
    assert not same_extracted_algorithm(a,b)

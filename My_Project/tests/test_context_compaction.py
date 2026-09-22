import copy
import pytest
from robolab.benchmark.context_compaction import compact_history, completed_boundaries
from robolab.benchmark.context_compaction import ResponsesContextManager
from robolab.benchmark.context_compaction import partition_summary_chunks
import time


def history():
    return [{'role':'user','content':'task and constraints'},
            {'type':'function_call','call_id':'a','name':'read_file','arguments':'{}'},
            {'type':'function_call_output','call_id':'a','output':'old evidence '*100},
            {'role':'assistant','content':'old conclusion'},
            {'role':'user','content':'continue with candidate B'},
            {'type':'function_call','call_id':'b','name':'read_file','arguments':'{}'},
            {'type':'function_call_output','call_id':'b','output':'current evidence'}]


def test_compaction_preserves_task_latest_request_and_recent_pair():
    original = history(); saved = copy.deepcopy(original)
    reduced, audit = compact_history(original, count=lambda h:len(str(h)),
        summarize=lambda h:'Candidate A failed. Evidence remains in its original file.',
        target_tokens=800, keep_recent=2)
    assert reduced[0] == original[0]
    assert reduced[-3:] == original[-3:]
    assert original == saved
    assert audit['input_tokens_after'] < audit['input_tokens_before']
    completed_boundaries(reduced)


def test_incomplete_tool_pair_is_not_silently_removed():
    with pytest.raises(ValueError, match='completed tool calls'):
        completed_boundaries(history()[:-1])


def test_one_long_user_turn_can_be_compacted():
    original = history()
    original.pop(4)
    reduced, _ = compact_history(original, count=lambda h:len(str(h)),
        summarize=lambda h:'Archived old evidence.', target_tokens=800, keep_recent=2)
    assert reduced[0] == original[0]
    assert reduced[-2:] == original[-2:]


def test_failed_compaction_leaves_history_unchanged():
    original = history(); saved = copy.deepcopy(original)
    with pytest.raises(ValueError, match='insufficient'):
        compact_history(original, count=lambda h:len(str(h)),
                        summarize=lambda h:'too long '*1000, target_tokens=800, keep_recent=2)
    assert original == saved


def test_summary_transcript_is_data_and_images_stay_typed(tmp_path):
    manager = ResponsesContextManager(counter_url='http://localhost:8804',
        base_url='http://localhost:8000/v1', model='Qwen-test',
        instructions='Original task rules', tools=[{'type':'function','name':'write_file'}],
        client=None, archive_root=tmp_path, session_id='private',
        deadline=time.monotonic()+60)
    original = [{'role':'user','content':[
        {'type':'input_text','text':'Do the original task'},
        {'type':'input_image','image_url':'data:image/png;base64,PRIVATE_IMAGE'}]},
        {'type':'function_call','call_id':'a','name':'write_file','arguments':'{}'},
        {'type':'function_call_output','call_id':'a','output':'done'}]
    saved = copy.deepcopy(original)
    request = manager.request(original, instructions='Summarize only')
    assert request['tools'] == []
    content = request['input'][0]['content']
    assert content[1] == original[0]['content'][1]
    assert 'PRIVATE_IMAGE' not in content[0]['text']
    assert 'write_file' in content[0]['text']
    assert original == saved
    assert manager.request(original)['input'] == original


def test_duplicate_and_orphan_tool_results_are_rejected():
    with pytest.raises(ValueError, match='Orphan'):
        completed_boundaries([{'type':'function_call_output','call_id':'other','output':'x'}])
    with pytest.raises(ValueError, match='duplicate'):
        completed_boundaries(history()+[{'type':'function_call_output','call_id':'b','output':'x'}])


def test_soft_target_miss_can_fit_hard_context_limit():
    original = history(); saved = copy.deepcopy(original)
    counts = iter([129233, 90819])
    reduced, audit = compact_history(original, count=lambda _:next(counts),
        summarize=lambda _: 'Archived evidence with original references.',
        target_tokens=70000, hard_limit_tokens=106496, keep_recent=2)
    assert audit['target_met'] is False
    assert audit['input_tokens_after'] + 20480 + 4096 <= 131072
    assert original == saved
    assert reduced[-3:] == original[-3:]
    completed_boundaries(reduced)


@pytest.mark.parametrize('after', [106497, 129233])
def test_hard_limit_and_reduction_requirement_remain_enforced(after):
    original = history(); saved = copy.deepcopy(original)
    counts = iter([129233, after])
    with pytest.raises(ValueError, match='insufficient'):
        compact_history(original, count=lambda _:next(counts),
            summarize=lambda _: 'Archived evidence.', target_tokens=70000,
            hard_limit_tokens=106496, keep_recent=2)
    assert original == saved


def test_oversized_parallel_tool_group_remains_intact_when_safe():
    group = [
        {'type': 'function_call', 'call_id': 'a', 'name': 'read_file'},
        {'type': 'function_call', 'call_id': 'b', 'name': 'read_file'},
        {'type': 'function_call_output', 'call_id': 'a', 'output': 'first'},
        {'type': 'function_call_output', 'call_id': 'b', 'output': 'second'},
    ]
    original = [{'role': 'user', 'content': 'instructions'}] + group
    saved = copy.deepcopy(original)
    chunks = partition_summary_chunks(original, count=lambda h: len(h)*22500)
    assert chunks == [original[:1], group]
    assert [item for chunk in chunks for item in chunk] == saved
    for chunk in chunks:
        completed_boundaries(chunk)
    assert original == saved


def test_summary_group_above_safe_limit_is_rejected_without_truncation():
    original = history()
    saved = copy.deepcopy(original)
    with pytest.raises(ValueError, match='safe summary context limit'):
        partition_summary_chunks(original, count=lambda _:106497)
    assert original == saved

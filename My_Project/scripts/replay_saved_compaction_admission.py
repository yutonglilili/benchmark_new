"""Validate a saved summary against native token counting; no model generation."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import sys
import time
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from robolab.benchmark.context_compaction import ResponsesContextManager, compact_history
from robolab.benchmark.openai_workspace_agent import SYSTEM_INSTRUCTIONS, WORKSPACE_TOOLS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--response', type=Path, required=True)
    args = parser.parse_args()
    response = json.loads(args.response.read_text())
    event = response['context_compactions'][-1]
    raw = Path(event['archive']).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == event['sha256']
    history = json.loads(raw)
    original = copy.deepcopy(history)
    calls = response['context_compaction_calls']
    segments = []
    for i, call in enumerate(calls):
        saved = call['response']
        assert saved['status'] == 'completed'
        parts = [part['text'] for item in saved['output'] if item['type'] == 'message'
                 for part in item['content'] if part['type'] == 'output_text']
        assert parts
        segments.append(f'## Chronological archive segment {i+1}/{len(calls)}\n' + ''.join(parts))
    summary = ('These are chronological historical segments, not independent current-state '
        'reports. Later evidence supersedes earlier provisional conclusions. '
        'The retained recent messages follow this memory.\n\n' + '\n\n'.join(segments))
    model = calls[0]['response']['model']
    port = {'Qwen3.8-27B-FP8-gpu3':8000, 'Qwen3.8-27B-FP8-gpu6-mm':8001,
            'Qwen3.8-27B-FP8-gpu7':8002, 'Qwen3.8-27B-FP8-gpu5':8003}[model]
    manager = ResponsesContextManager(counter_url='http://127.0.0.1:8804',
        base_url=f'http://127.0.0.1:{port}/v1', model=model,
        instructions=SYSTEM_INSTRUCTIONS, tools=WORKSPACE_TOOLS, client=None,
        archive_root=args.response.parent, session_id=response['session_id'],
        deadline=time.monotonic()+120)
    _, audit = compact_history(history, count=manager.count,
        summarize=lambda _:summary, target_tokens=70000, hard_limit_tokens=106496)
    assert history == original
    audit.pop('summary')
    print(json.dumps({'source':str(args.response), 'archive_sha256':event['sha256'],
        'generation_requests':0, 'original_history_unchanged':True, **audit}, indent=2))


if __name__ == '__main__':
    main()

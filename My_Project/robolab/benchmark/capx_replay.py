"""Validate immutable original CAP-X rounds before fixed-code replay."""
import hashlib
import json
from pathlib import Path


def load_replay(source):
    source = Path(source).resolve()
    budget = json.loads((source / 'bounded_rounds.json').read_text())
    response_files = list(source.glob('trial_*/all_responses.json'))
    if len(response_files) != 1:
        raise ValueError('Replay requires exactly one original trial')
    responses = json.loads(response_files[0].read_text())
    if isinstance(responses, dict):
        responses = responses['responses']
    codes = {}
    for response in responses:
        if response.get('code_blocks'):
            index = response['round']
            if index in codes:
                raise ValueError('Duplicate original code round')
            codes[index] = '\n\n'.join(response['code_blocks'])
    rounds = []
    previous = 0
    for row in budget['rounds']:
        index = row['round']
        if index <= previous:
            raise ValueError('Original rounds are not strictly increasing')
        previous = index
        status = row['status']
        if status not in ('executed', 'execution_timeout', 'generation_timeout', 'finish'):
            raise ValueError(f'Cannot replay unfinished original round {index}')
        code = codes.get(index)
        if status in ('executed', 'execution_timeout') and not code:
            raise ValueError(f'Missing original code for round {index}')
        rounds.append(dict(round=index, original_status=status, code=code,
                           code_sha256=hashlib.sha256(code.encode()).hexdigest() if code else None))
    if budget['execution_seconds'] != 600:
        raise ValueError('Expected original 600-second execution budget')
    files = [source/'bounded_rounds.json', response_files[0], source/'benchmark_results.json']
    return dict(source=str(source), execution_seconds=600, rounds=rounds,
                original_sha256={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in files})

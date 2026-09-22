"""Read saved requests and usage; tokenize CAP-X prompts without generation."""
import argparse
import json
from pathlib import Path
import requests


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    http = requests.Session()
    http.trust_env = False
    records = []
    for root in ('outputs/qwen_two_task_architecture_20260921/capx',
                 'outputs/qwen_medium_capacity_20260921/actual_capx_5tasks_final'):
        for path in sorted(Path(root).glob('**/initial_prompt.txt')):
            if any(p.startswith('trial_') for p in path.parts):
                continue
            response = http.post('http://127.0.0.1:8000/tokenize', json={
                'model': 'Qwen3.8-27B-FP8-gpu3',
                'messages': [{'role': 'user', 'content': path.read_text()}],
                'chat_template_kwargs': {'enable_thinking': True},
            }, timeout=30)
            response.raise_for_status()
            records.append({'kind': 'capx_initial_text_only', 'path': str(path),
                            'input_tokens': response.json()['count'],
                            'limitation': 'Excludes images, synthesis candidates and later turns'})
    root = Path('outputs/qwen_medium_capacity_20260921/actual_aspire_5tasks_seed159')
    for path in sorted(root.glob('children/*/tasks/*/development/agent-invocations/*/turn_*/response.json')):
        payload = json.loads(path.read_text())
        calls = payload.get('api_calls', [])
        lengths = [c.get('usage', {}).get('input_tokens', 0) for c in calls]
        records.append({'kind': 'aspire_historical_invocation', 'path': str(path),
                        'peak_input_tokens': max(lengths, default=0),
                        'calls_over_128k_minus_20k': sum(n > 131072-20480 for n in lengths),
                        'errors': [c.get('error') for c in calls if c.get('error')],
                        'limitation': 'Historical modified run; not original-architecture acceptance'})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({'context_limit': 131072,
                                      'illustrative_output_reserve': 20480,
                                      'records': records}, indent=2) + '\n')
    for record in records:
        print(record['kind'], record.get('input_tokens', record.get('peak_input_tokens')), record['path'])


if __name__ == '__main__':
    main()

"""Synthetic long-context transport probe, not a benchmark score or capacity test."""
import argparse
import json
from pathlib import Path
import sys
import uuid
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from robolab.benchmark.deepseek_harness_agent import run_deepseek_harness_agent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--endpoint', required=True)
    parser.add_argument('--model', required=True)
    parser.add_argument('--dsh', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--repetition-penalty', type=float, default=None)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    workspace = args.output.resolve() / 'workspace'
    (workspace / 'outputs').mkdir(parents=True)
    facts = {key: uuid.uuid4().hex for key in ['first', 'middle', 'last']}
    filler = 'Background record: inspection complete; no change to the three private values.\n'
    def make_prompt(repeats):
        return ('Transport test. Preserve the three private values exactly.\n'
            + 'first=' + facts['first'] + '\n' + filler * repeats
            + 'middle=' + facts['middle'] + '\n' + filler * repeats
            + 'last=' + facts['last'] + '\n'
            + 'Write outputs/long.json as an object with keys first,middle,last and their exact values above. Reply DONE.')
    http = requests.Session()
    http.trust_env = False
    def count(prompt):
        result = http.post(args.endpoint.removesuffix('/v1') + '/tokenize',
                           json={'model': args.model, 'prompt': prompt}, timeout=30)
        result.raise_for_status()
        return result.json()['count']
    short_count, base = count(make_prompt(100)), count(make_prompt(0))
    repeats = int((100000 - base) * 100 / (short_count - base))
    prompt = make_prompt(repeats)
    raw_tokens = count(prompt)
    if not 98000 <= raw_tokens <= 102000:
        raise RuntimeError(f'Unexpected synthetic prompt size: {raw_tokens}')
    session = uuid.uuid4().hex
    results = []
    for turn, text in enumerate([prompt,
        'Without reading any file, write outputs/resumed.json with the same exact three private values under keys first,middle,last. Reply DONE.'], 1):
        rc, payload = run_deepseek_harness_agent(prompt=text, model=args.model,
            reasoning_effort='medium', workspace=workspace, role_root=args.output / 'history',
            turn=turn, session_id=session, timeout_seconds=600, max_output_tokens=65536,
            response_path=args.output / f'turn_{turn}.json', log_path=args.output / 'runtime.log',
            environment={'ASPIRE_DSH_BIN': args.dsh, 'ASPIRE_OPENAI_BASE_URL': args.endpoint,
                         'ASPIRE_OPENAI_API_KEY': 'local',
                         'DSH_QWEN_REPETITION_PENALTY': str(args.repetition_penalty) if args.repetition_penalty is not None else ''})
        results.append(payload)
        print(json.dumps({'turn': turn, 'rc': rc, 'reason': payload['terminal_reason'],
                          'raw_user_prompt_tokens': raw_tokens}), flush=True)
        if rc:
            break
    valid = True
    for name in ['long.json', 'resumed.json']:
        path = workspace / 'outputs' / name
        valid &= path.exists() and json.loads(path.read_text()) == facts
    calls = [call for result in results for call in result['api_calls']]
    report = {'passed': bool(valid and len(results) == 2 and all(not r['is_error'] for r in results)),
        'scope': 'synthetic long context + durable resume; no Isaac; not 32-worker acceptance',
        'raw_user_prompt_tokens': raw_tokens, 'model_calls': calls}
    (args.output / 'summary.json').write_text(json.dumps(report, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k != 'model_calls'}), flush=True)
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())

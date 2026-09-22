#!/usr/bin/env python3
"""Isolated real tool/session smoke test. Never launches Isaac or a campaign."""
import argparse
import json
from pathlib import Path
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from robolab.benchmark.deepseek_harness_agent import run_deepseek_harness_agent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dsh', required=True)
    parser.add_argument('--endpoint', required=True)
    parser.add_argument('--model', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--with-image', action='store_true')
    parser.add_argument('--marker', help='Fixed diagnostic marker for repeatable cross-endpoint probes')
    parser.add_argument('--trace-requests', action='store_true', help='Record synthetic request bodies locally, never credentials')
    parser.add_argument('--repetition-penalty', type=float, default=None)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    workspace = args.output.resolve() / 'workspace'
    (workspace / 'inputs').mkdir(parents=True)
    (workspace / 'outputs').mkdir()
    marker = args.marker or uuid.uuid4().hex
    (workspace / 'inputs/task.txt').write_text(f'Private marker: {marker}\n')
    if args.with_image:
        from PIL import Image
        Image.new('RGB', (320, 240), (0, 0, 255)).save(workspace / 'inputs/color.png')
    session = uuid.uuid4().hex
    results = []
    prompts = [
        'Read inputs/task.txt and write outputs/memory.json with the exact private marker under JSON key marker. Reply DONE after writing.',
        'Continue the previous session. Without reading any file, write outputs/verified.json with the same exact private marker under key marker and verified=true. Reply DONE.'
    ]
    if args.with_image:
        prompts[0] += ' Also use read_image on inputs/color.png and write outputs/image.json containing only key color with its dominant color as a lowercase English word.'
    for turn, prompt in enumerate(prompts, 1):
        rc, result = run_deepseek_harness_agent(prompt=prompt, model=args.model,
            reasoning_effort='medium', workspace=workspace, role_root=args.output / 'history',
            turn=turn, session_id=session, timeout_seconds=300, max_output_tokens=65536,
            response_path=args.output / f'turn_{turn}.json', log_path=args.output / 'runtime.log',
            environment={'ASPIRE_DSH_BIN': args.dsh, 'ASPIRE_OPENAI_BASE_URL': args.endpoint,
                         'ASPIRE_OPENAI_API_KEY': 'local',
                         'DSH_QWEN_REPETITION_PENALTY': str(args.repetition_penalty) if args.repetition_penalty is not None else '',
                         'DSH_DIAGNOSTIC_REQUEST_TRACE': '1' if args.trace_requests else '0'})
        results.append(result)
        print(json.dumps({'turn': turn, 'rc': rc, 'reason': result['terminal_reason'], 'result': result['result']}), flush=True)
        if rc:
            break
    target = workspace / 'outputs/verified.json'
    valid = target.exists() and json.loads(target.read_text()) == {'marker': marker, 'verified': True}
    if args.with_image:
        image_result = workspace / 'outputs/image.json'
        valid = valid and image_result.exists() and json.loads(image_result.read_text()) == {'color': 'blue'}
    report = {'passed': valid and len(results) == 2 and all(not r['is_error'] for r in results),
              'scope': 'two separate Harness processes; same durable session; no Isaac',
              'image_test': args.with_image,
              'turns': len(results)}
    (args.output / 'summary.json').write_text(json.dumps(report, indent=2))
    print(json.dumps(report), flush=True)
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())

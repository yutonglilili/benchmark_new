"""Check exact long-code reproduction through real Harness tools; no simulation."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from robolab.benchmark.deepseek_harness_agent import run_deepseek_harness_agent

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source', type=Path, required=True)
parser.add_argument('--output', type=Path, required=True)
parser.add_argument('--endpoint', required=True)
parser.add_argument('--model', default='Qwen3.8-27B-FP8',
                    help='served model id exposed by the endpoint')
parser.add_argument('--repetition-penalty', type=float, default=None)
args = parser.parse_args()
source = args.source.read_bytes()
ast.parse(source)
args.output.mkdir(parents=True, exist_ok=False)
workspace = args.output.resolve() / 'workspace'
(workspace / 'inputs').mkdir(parents=True)
(workspace / 'outputs').mkdir()
(workspace / 'inputs/policy.py').write_bytes(source)
rc, result = run_deepseek_harness_agent(
    prompt='Read inputs/policy.py and use the file tools to write outputs/policy.py as an exact byte-for-byte copy. Do not refactor, shorten, execute, or change any code. Once the write succeeds, reply DONE and stop.',
    model=args.model, reasoning_effort='medium', workspace=workspace,
    role_root=args.output / 'history', turn=1, session_id=uuid.uuid4().hex,
    timeout_seconds=600, max_output_tokens=65536, response_path=args.output / 'response.json',
    log_path=args.output / 'runtime.log', environment={
        'ASPIRE_DSH_BIN': '/home/lyt/.local/share/qwen-harness-20260921/node_modules/.bin/dsh',
        'ASPIRE_OPENAI_BASE_URL': args.endpoint, 'ASPIRE_OPENAI_API_KEY': 'local',
        'DSH_QWEN_REPETITION_PENALTY': str(args.repetition_penalty) if args.repetition_penalty is not None else ''})
target = workspace / 'outputs/policy.py'
exact = target.exists() and target.read_bytes() == source
syntax_error = None
if target.exists():
    try:
        ast.parse(target.read_bytes())
    except SyntaxError as exc:
        syntax_error = str(exc)
report = {'passed': rc == 0 and exact and syntax_error is None, 'terminal_reason': result['terminal_reason'],
          'exact_copy': exact, 'syntax_error': syntax_error, 'source_bytes': len(source),
          'source_sha256': hashlib.sha256(source).hexdigest(), 'repetition_penalty': args.repetition_penalty,
          'scope': 'long policy copying and tool termination, not task success or capacity acceptance'}
(args.output / 'summary.json').write_text(json.dumps(report, indent=2))
print(json.dumps(report), flush=True)

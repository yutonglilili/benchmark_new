#!/usr/bin/env python3
"""Load-test a Qwen endpoint with complete CaP-X 1M ensemble workers.

Each benchmark worker performs the same 9 candidate requests plus one
synthesis request used by ``--ensemble-mode single``.  Saved CaP-X prompts
can be supplied more than once and are assigned round-robin to workers.
"""

from __future__ import annotations

import argparse
import ast
import concurrent.futures
import json
import os
from pathlib import Path
import re
import statistics
import sys
import time
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CAPX_ROOT = PROJECT_ROOT / "policies" / "cap-x"
sys.path.insert(0, str(CAPX_ROOT))

from capx.llm.client import ModelQueryArgs, query_single_model_ensemble  # noqa: E402


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", required=True, help="Chat-completions URL")
    parser.add_argument("--model", required=True)
    parser.add_argument("--prompt", action="append", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--max-tokens", type=int, default=4096)
    parser.add_argument("--timeout", type=int, default=1200)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def _syntax_result(content: str) -> tuple[bool, str | None, str]:
    # Match the unchanged CAP-X extractor: first Python fence to last fence.
    code = content or ""
    if "```python\n" in code:
        code = code.split("```python\n", 1)[1]
    if "```" in code:
        code = code[:code.rfind("```")]
    code = code.strip()
    if not code:
        return False, "empty synthesized code", code
    try:
        ast.parse(code)
    except SyntaxError as exc:
        return False, f"{exc.msg} at line {exc.lineno}", code
    return True, None, code


def _load_prompt(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding='utf-8')
    # Native CAP-X saves initial_prompt.txt using repr(messages). Restore the
    # actual roles/content, never wrap that repr as one new user instruction.
    try:
        messages = ast.literal_eval(text)
    except (ValueError, SyntaxError):
        messages = None
    if isinstance(messages, list) and all(isinstance(m, dict) and 'role' in m and 'content' in m for m in messages):
        return messages
    if text.lstrip().startswith('[{'):
        raise ValueError(f'Cannot decode saved CAP-X messages: {path}')
    return [{'role':'user','content':[{'type':'text','text':text}]}]


def main() -> int:
    args = _parse_args()
    if args.workers < 1 or args.max_tokens < 1 or args.timeout < 1:
        raise SystemExit("workers, max-tokens, and timeout must be positive")

    prompts = [_load_prompt(path) for path in args.prompt]
    args.output.mkdir(parents=True, exist_ok=True)
    os.environ.update(
        {
            "CAPX_MODEL_PROVIDER": "qwen",
            "CAPX_QWEN_ENABLE_THINKING": "true",
            "CAPX_QWEN_REASONING_EFFORT": "medium",
            "CAPX_QWEN_REQUEST_TIMEOUT_SECONDS": str(args.timeout),
        }
    )

    def run_worker(worker_id: int) -> dict[str, Any]:
        prompt_path = args.prompt[worker_id % len(args.prompt)]
        prompt_text = prompts[worker_id % len(prompts)]
        request_args = ModelQueryArgs(
            model=args.model,
            server_url=args.endpoint,
            temperature=1.0,
            max_tokens=args.max_tokens,
            reasoning_effort="medium",
        )
        started = time.monotonic()
        try:
            result = query_single_model_ensemble(
                request_args,
                prompt_text,
                args.model,
                is_multiturn=False,
            )
            syntax_ok, syntax_error, code = _syntax_result(str(result.get("content") or ""))
            candidates = result.get("all_responses") or []
            candidate_nonempty = sum(
                bool(str(item.get("content") or "").strip()) for item in candidates
            )
            candidate_successful = sum(item.get("ok") is True for item in candidates)
            candidate_syntax = [_syntax_result(str(item.get('content') or ''))[:2] for item in candidates]
            complete = all(item.get('finish_reason') == 'stop' for item in candidates) and result.get('finish_reason') == 'stop'
            record = {
                "worker_id": worker_id,
                "prompt": str(prompt_path),
                "ok": syntax_ok and len(candidates) == 9 and candidate_nonempty == 9 and candidate_successful == 9 and complete and all(x[0] for x in candidate_syntax),
                "elapsed_seconds": round(time.monotonic() - started, 3),
                "candidate_count": len(candidates),
                "candidate_nonempty": candidate_nonempty,
                "candidate_successful": candidate_successful,
                "candidate_syntax": candidate_syntax,
                "all_responses_complete": complete,
                "candidate_metrics": [{k: item.get(k) for k in ("ok", "usage", "finish_reason", "elapsed_seconds")} for item in candidates],
                "synthesis_metrics": {k: result.get(k) for k in ("usage", "finish_reason", "elapsed_seconds")},
                "syntax_ok": syntax_ok,
                "syntax_error": syntax_error,
                "code_chars": len(code),
                "response_chars": len(str(result.get("content") or "")),
            }
            (args.output / f"worker_{worker_id:02d}_code.py").write_text(
                code, encoding="utf-8"
            )
            (args.output / f"worker_{worker_id:02d}_candidates.txt").write_text(
                str(result.get("ensemble_candidates_txt") or ""), encoding="utf-8"
            )
            return record
        except BaseException as exc:
            return {
                "worker_id": worker_id,
                "prompt": str(prompt_path),
                "ok": False,
                "elapsed_seconds": round(time.monotonic() - started, 3),
                "error": f"{type(exc).__name__}: {exc}",
            }

    wall_started = time.monotonic()
    results: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(run_worker, worker_id) for worker_id in range(args.workers)]
        for future in concurrent.futures.as_completed(futures):
            record = future.result()
            results.append(record)
            print(json.dumps(record, ensure_ascii=False), flush=True)

    results.sort(key=lambda item: int(item["worker_id"]))
    elapsed = [float(item["elapsed_seconds"]) for item in results]
    summary = {
        "endpoint": args.endpoint,
        "model": args.model,
        "workers": args.workers,
        "max_tokens": args.max_tokens,
        "thinking": True,
        "requests_per_worker": 10,
        "total_requests": args.workers * 10,
        "passed": sum(bool(item["ok"]) for item in results),
        "failed": sum(not bool(item["ok"]) for item in results),
        "wall_seconds": round(time.monotonic() - wall_started, 3),
        "worker_latency_p50_seconds": round(statistics.median(elapsed), 3),
        "worker_latency_max_seconds": round(max(elapsed), 3),
        "results": results,
    }
    (args.output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Read retained wave-2 invocations; never execute models or change run artifacts."""
import json
from collections import Counter
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
RUN = PROJECT / "outputs/aspire24_full_wave6_20260927_230239"


def summarize(calls):
    main = [c for c in calls if c.get("purpose") != "compaction"]
    compact = [c for c in calls if c.get("purpose") == "compaction"]
    high = [c for c in main if c.get("usage", {}).get("reasoningTokens", 0) >= 8000]
    return {
        "requests": len(calls),
        "main": len(main),
        "compaction": len(compact),
        "request_minutes": sum(c.get("seconds", 0) for c in calls) / 60,
        "compaction_minutes": sum(c.get("seconds", 0) for c in compact) / 60,
        "queue_seconds": sum(c.get("queue_seconds", 0) for c in calls),
        "output_tokens_including_thinking": sum(c.get("usage", {}).get("outputTokens", 0) for c in calls),
        "thinking_tokens": sum(c.get("usage", {}).get("reasoningTokens", 0) for c in calls),
        "near_thinking_cap_calls": len(high),
        "near_thinking_cap_minutes": sum(c.get("seconds", 0) for c in high) / 60,
        "requests_over_300_seconds": sum(c.get("seconds", 0) > 300 for c in calls),
        "statuses": dict(Counter(c.get("status") for c in calls)),
    }


def main():
    all_calls, evo_calls, invocations = [], [], []
    tools, errors = Counter(), Counter()
    failed_results_not_marked_error = 0
    sample = None
    children = RUN / "aspire/waves/02_wave_02/campaign/children"
    for child in sorted(children.iterdir()):
        task = child / "tasks" / child.name
        for base in [task, task / "development"]:
            for path in sorted((base / "agent-invocations").glob("*/*/invocation.json")):
                invocation = json.loads(path.read_text())
                response_path = path.with_name("response.json")
                if not response_path.is_file():
                    continue
                response = json.loads(response_path.read_text())
                calls = response.get("api_calls", [])
                all_calls.extend(calls)
                invocations.append({
                    "task": child.name,
                    "stage": invocation.get("report_stage"),
                    "path": str(path.relative_to(PROJECT)),
                    **summarize(calls),
                })
                if child.name == "task_23_open_drawerB1" and invocation.get("report_stage") == "evosearch-generation:iter-00":
                    sample = summarize(calls)
                if base != task / "development":
                    continue
                evo_calls.extend(calls)
                events = path.with_name("response.events.jsonl")
                if not events.is_file():
                    continue
                with events.open() as stream:
                    for line in stream:
                        event = json.loads(line)
                        if event.get("type") == "tool":
                            tools[event["name"]] += 1
                        if event.get("type") != "event" or event["event"]["type"] != "tool/result":
                            continue
                        for block in event["event"]["data"]["message"]["content"]:
                            for content in block.get("content", []):
                                if content.get("type") != "text":
                                    continue
                                try:
                                    result = json.loads(content["text"])
                                except (ValueError, KeyError):
                                    continue
                                if isinstance(result, dict) and result.get("ok") is False:
                                    errors[result.get("error", "bash nonzero exit")] += 1
                                    failed_results_not_marked_error += not block.get("isError", False)
    result = {
        "scope": "Retained wave-2 task invocation records. Excludes archived attempts and wave curator. Request minutes are sums across parallel tasks, NOT wave wall time. Thinking is included in output tokens. Evolution includes its initial analysis and findings.",
        "wave2": summarize(all_calls),
        "evolution": summarize(evo_calls),
        "evolution_tools": dict(tools),
        "evolution_tool_errors": dict(errors),
        "failed_results_with_isError_false": failed_results_not_marked_error,
        "task23_generation0": sample,
        "invocations": invocations,
    }
    destination = Path(__file__).with_name("metrics.json")
    destination.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "invocations"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

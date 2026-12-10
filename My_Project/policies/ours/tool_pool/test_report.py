"""Optional local-test detail files and bounded terminal summaries; no scoring writes."""
from collections import Counter
import json
from pathlib import Path
from public_codec import encode


def save_json(path, value):
    path = Path(path)
    pending = path.with_suffix(path.suffix + ".pending")
    pending.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2))
    pending.replace(path)


class TestReport:
    def __init__(self, directory, selected):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=False)
        self.selected = selected
        self.records = []
        self.planned = None
        self.active = None
        self.pending = None
        self.accounted = 0
        self.state = "incomplete"
        self.save()

    def plan(self, checks):
        self.pending = [dict(c) for c in checks]
        self.planned = len(self.pending)
        self.save()

    def add(self, record):
        record = dict(record)
        for key in ("candidate","case_ref","fixture_line","fixture_id","line","json_pointer","problem_id","step","role","file"):
            if key in (self.active or {}):record.setdefault(key,self.active[key])
        planned = self.pending is None
        if self.pending is not None:
            match = next((i for i,c in enumerate(self.pending) if all(record.get(k)==v for k,v in c.items())),None)
            if match is not None:
                self.pending.pop(match)
                planned = True
        if planned and record["status"] != "not_run":
            self.accounted += 1
        if getattr(self, "log_file", None):
            record["output_log"] = self.log_file
            record["output_log_start"] = (getattr(self, "active", None) or {}).get("log_start")
        index = len(self.records) + 1
        detail = self.directory / f"check_{index:03d}.json"
        save_json(detail, encode(record))
        self.records.append({key: (record[key][:240] if key == "message" else record[key]) for key in
            ("candidate", "kind", "case_ref", "fixture_line", "fixture_id", "line", "json_pointer", "expected", "actual", "problem_id", "step", "role", "file", "error_domain", "reason_code", "status", "error_type", "message", "score", "ready", "verdict", "unavailable")
            if key in record} | {"detail_file": str(detail)})
        self.save()
        return index

    def save(self):
        counts = Counter(r["status"] for r in self.records)
        for status in ("completed", "error", "not_run", "timeout", "interrupted"):
            counts.setdefault(status, 0)
        accounted = self.accounted
        errors = Counter(r.get("error_type", "unknown") for r in self.records if r["status"] == "error")
        verdicts = Counter(str(r["verdict"]) for r in self.records if "verdict" in r)
        unavailable = Counter(name + ": " + reason[:240] for r in self.records
                              for name, reason in r.get("unavailable", {}).items())
        failures = [{key: r[key] for key in ("candidate", "case_ref", "kind", "fixture_line", "fixture_id", "line", "json_pointer", "expected", "actual", "problem_id", "step", "file", "error_domain", "reason_code", "error_type", "message", "detail_file") if key in r}
                    for r in self.records if r["status"] in ("error", "timeout", "interrupted")]
        # All categories are visible; per-case verbose errors live in detail files.
        summary = dict(state=self.state, selected=self.selected, counts=dict(counts),
            planned_checks=self.planned,
            unfinished_checks=max(0, self.planned-accounted) if self.planned is not None else None,
            error_types=dict(errors),
            reference_unavailable=dict(unavailable), effect_statuses=dict(verdicts),
            ready_true=sum(r.get("ready") is True for r in self.records),
            ready_false=sum(r.get("ready") is False for r in self.records),
            scores={key: fn([r["score"] for r in self.records if "score" in r])
                    for key, fn in (("min", min), ("max", max))
                    if any("score" in r for r in self.records)},
            not_run=[{k:r[k] for k in ("kind","candidate","case_ref","fixture_id","line","file") if k in r}
                for r in self.records if r["status"]=="not_run"],
            failures=failures[:5], failure_details=str(self.directory / "index.json"),
            detail_directory=str(self.directory), active_check=getattr(self, "active", None),
            function_output_log=getattr(self, "log_file", None))
        if self.selected.get("role") == "A3":
            for key in ("scores", "ready_true", "ready_false", "effect_statuses"):
                summary.pop(key)
        save_json(self.directory / "index.json", dict(state=self.state, records=self.records,
                                                      active_check=getattr(self, "active", None)))
        save_json(self.directory / "summary.json", summary)
        return summary

    def finish(self, state="complete"):
        self.state = state
        self.active = None
        for check in list(self.pending or []):
            self.add(dict(check,status="not_run",message="planned check did not run: "+state))
        self.active = None
        return self.save()


from contextlib import contextmanager


@contextmanager
def capture_output(log):
    """Capture Python, native and inherited child fd 1/2 in one local log."""
    import ctypes
    import os
    import sys
    from contextlib import redirect_stdout, redirect_stderr

    def flush():
        sys.stdout.flush()
        sys.stderr.flush()
        ctypes.CDLL(None).fflush(None)

    flush()
    saved = [os.dup(1), os.dup(2)]
    try:
        os.dup2(log.fileno(), 1)
        os.dup2(log.fileno(), 2)
        with redirect_stdout(log), redirect_stderr(log):
            try:
                yield
            finally:
                flush()
    finally:
        os.dup2(saved[0], 1)
        os.dup2(saved[1], 2)
        for fd in saved:
            os.close(fd)

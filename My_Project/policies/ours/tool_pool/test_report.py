"""Small A2 implementation reports with detailed files and short error messages."""
from collections import Counter
import json
from pathlib import Path
from public_codec import encode


def save_json(path, value):
    path = Path(path)
    pending = path.with_suffix(path.suffix + '.pending')
    pending.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2))
    pending.replace(path)


class TestReport:
    FIELDS = ('kind', 'case_ref', 'problem_id', 'step', 'file', 'json_pointer', 'line',
              'expected', 'actual', 'error_domain', 'reason_code', 'status', 'error_type', 'message')

    def __init__(self, directory, selected):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=False)
        self.selected, self.records, self.pending = selected, [], []
        self.planned, self.active, self.state = 0, None, 'incomplete'
        self.save()

    def plan(self, checks):
        self.pending = list(checks)
        self.planned = len(checks)
        self.save()

    def add(self, record):
        record = {**(self.active or {}), **record}
        match = next((i for i,c in enumerate(self.pending) if all(record.get(k)==v for k,v in c.items())), None)
        if match is not None:
            self.pending.pop(match)
        detail = self.directory / f'check_{len(self.records)+1:03d}.json'
        save_json(detail, encode(record))
        brief = {}
        for key in self.FIELDS:
            if key not in record:
                continue
            value = record[key]
            if isinstance(value, str):
                value = value[:240]
            elif key in ('expected', 'actual') and isinstance(value, (dict, list, tuple)):
                value = dict(type=type(value).__name__, length=len(value))
            brief[key] = value
        self.records.append(dict(brief, detail_file=str(detail)))
        self.save()

    def save(self):
        counts = Counter(row['status'] for row in self.records)
        failures = [row for row in self.records if row['status'] in ('error','timeout','interrupted')]
        not_run = [row for row in self.records if row['status']=='not_run']
        summary = dict(state=self.state, selected=self.selected, counts=dict(counts),
            planned_checks=self.planned, unfinished_checks=len(self.pending)+len(not_run),
            failures=failures[:5], not_run=not_run, active_check=self.active,
            failure_details=str(self.directory/'index.json'), detail_directory=str(self.directory))
        save_json(self.directory/'index.json', dict(state=self.state, records=self.records, active_check=self.active))
        save_json(self.directory/'summary.json', summary)
        return summary

    def finish(self, state='complete'):
        self.state, self.active = state, None
        for check in list(self.pending):
            self.add(dict(check, status='not_run', message='check did not run: '+state))
        return self.save()

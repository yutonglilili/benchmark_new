"""Append-only tool evolution events with immutable evidence references."""
from pathlib import Path
from .artifacts import read_json
from .registry import fingerprint
from robolab.benchmark.aspire_execution import write_json


class ToolEvolutionLedger:
    def __init__(self, root):
        self.root = Path(root)

    def record(self, event_id, value):
        path = self.root / (event_id + '.json')
        if path.exists() and read_json(path) != value:
            raise ValueError('tool lineage event changed on resume')
        write_json(path, value)

    def history(self):
        return [read_json(p) for p in sorted(self.root.glob('*.json'))]

    def priorities(self):
        result = {}
        for event in self.history():
            if 'tool_id' in event:
                result[event['tool_id']] = {'unresolved': event.get('status') not in ('accepted', 'no_improvement'),
                                             'last_event': event}
        return result

"""One Frozen episode per evaluator process. No mutable library state."""

import os
import re
import time
import uuid
from pathlib import Path
from .skill_evidence import read, put, key
from .frozen_bundle import applicable, load_bundle

active = None
round_number = 0


def words(text):
    return set(re.findall("[a-z]+", text.lower()))


def view(entries, instruction, limit):
    query = words(instruction)

    def rank(ref):
        x = entries[ref]
        return (-len(query & words(x["title"] + " " + x["purpose"])), ref)

    text = ""
    for ref in sorted(entries, key=rank):
        x = entries[ref]
        head = f"\n[{ref}] {x['title']}\n"
        item = head + x["body"]
        if len(item) > limit - len(text):
            item = head + f'read_skill("{ref}")'
        if len(item) <= limit - len(text):
            text += item
    return text


class Skills:
    def __init__(self, job, allowed, names, instruction):
        started = time.perf_counter()
        self.job = job
        self.root = Path(job["path"])
        condition = job["condition"]
        bundle = (
            {"entries": {}}
            if condition == "none"
            else load_bundle(Path(job["bundle"]), condition, job["bundle_sha256"])
        )
        if set(names) & {"read_skill", "list_skills", "call_skill"}:
            raise ValueError("Reserved API name")
        self.entries, self.bridge, excluded = applicable(bundle, allowed)
        if self.bridge and not set(self.bridge["registry"]["api"].values()) <= set(names):
            raise ValueError("Required public API missing")
        self.text = view(self.entries, instruction, job["display_chars"])
        self.doc = ""
        if condition != "none":
            self.doc = "\nOptional library: list_skills(offset=0, limit=50) returns (reference,title) pairs. read_skill(ref, offset=0, limit=8192) returns text. Offsets start at zero."
            if condition == "ours":
                self.doc += " call_skill(ref, inputs=None) executes one allowed tool. Supply explicit inputs or omit for context_preparer."
        put(
            self.root / "loaded.json",
            dict(
                job,
                allowed=list(allowed),
                excluded=excluded,
                entries=list(self.entries),
                instruction_sha256=key(instruction),
                view_sha256=key(self.text),
                retrieval_seconds=time.perf_counter() - started,
                state="none"
                if condition == "none"
                else "empty"
                if not bundle["entries"]
                else "no_applicable"
                if not self.entries
                else "loaded",
            ),
            once=True,
        )

    def event(self, kind, **data):
        put(
            self.root / "events" / (uuid.uuid4().hex + ".json"),
            dict(kind=kind, time=time.time(), round=round_number, **data),
        )

    def list_skills(self, offset=0, limit=50):
        if type(offset) != int or offset < 0 or type(limit) != int or not 1 <= limit <= 50:
            raise ValueError("Invalid page")
        return [(k, self.entries[k]["title"]) for k in sorted(self.entries)[offset : offset + limit]]

    def read_skill(self, ref, offset=0, limit=8192):
        if type(offset) != int or offset < 0 or type(limit) != int or not 1 <= limit <= 8192:
            raise ValueError("Invalid page")
        started = time.perf_counter()
        body = self.entries[ref]["body"][offset : offset + limit]
        self.event(
            "read",
            ref=ref,
            offset=offset,
            count=len(body),
            digest=key(body),
            read_seconds=time.perf_counter() - started,
        )
        return body


def install(task, allowed, names):
    global active
    job = read(os.environ["ROBOLAB_TRIAL_RECEIPT"])
    active = Skills(job, allowed, names, task.instruction["default"])


def prompt(system, role):
    if active is None or role == "visual":
        return system
    return system + active.doc + ("\nOptional experience:" + active.text if active.text else "")

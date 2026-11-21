"""Reader shipped with each model workspace. Paths are relative to inputs/."""
import hashlib
import json
from pathlib import Path
import sys


def receipt_value(challenge, name, data):
    digest = hashlib.sha256()
    digest.update(challenge.encode("ascii") + b"\0" + name.encode("utf-8") + b"\0")
    digest.update(data)
    return digest.hexdigest()


def read(name):
    inputs = Path(__file__).resolve().parent
    plan = json.loads((inputs / "read_plan.json").read_text())
    index = plan["objects"][name]
    data = (inputs / name).read_bytes()
    (inputs.parent / "outputs" / "reads" / str(index)).write_text(receipt_value(plan["challenge"], name, data))
    return data


if __name__ == "__main__":
    for name in sys.argv[1:]:
        sys.stdout.buffer.write(read(name))
        sys.stdout.buffer.write(b"\n")

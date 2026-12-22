"""Read USD composition arcs with a standalone OpenUSD installation, without Kit."""

import json
from pathlib import Path
import sys
from pxr import UsdUtils


def dependencies(paths):
    seen = set()
    external = set()
    pending = list(map(Path, paths))
    while pending:
        p = pending.pop().resolve(strict=True)
        if p in seen:
            continue
        seen.add(p)
        if p.suffix.lower() not in {".usd", ".usda", ".usdc"}:
            continue
        for group in UsdUtils.ExtractExternalReferences(str(p)):
            for ref in group:
                if "://" in ref and not ref.endswith((".usd", ".usdc", ".usda")):
                    external.add(ref)
                    continue
                if "://" in ref:
                    raise ValueError("External non-local USD reference: " + ref)
                if not (p.parent / ref).is_file() and not ref.endswith((".usd", ".usdc", ".usda")):
                    external.add(ref)
                    continue
                pending.append(p.parent / ref)
    return sorted(map(str, seen)), sorted(external)


if __name__ == "__main__":
    print(json.dumps(dependencies(json.load(sys.stdin))))

"""Record public artifact hashes and enforce the requested <100 MB file limit."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXCLUDED = {"validation/manifest.json", "validation/file_size_audit.json"}


def main():
    rows = []
    for path in sorted(ROOT.rglob("*")):
        if path.is_symlink():
            raise ValueError("archive contains an indirect file: " + str(path))
        if not path.is_file() or str(path.relative_to(ROOT)) in EXCLUDED:
            continue
        raw = path.read_bytes()
        if len(raw) >= 100_000_000:
            raise ValueError("file must be smaller than 100 MB: " + str(path))
        rows.append(dict(file=str(path.relative_to(ROOT)), bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest()))
    (ROOT / "validation").mkdir(exist_ok=True)
    (ROOT / "validation/manifest.json").write_text(json.dumps(dict(files=rows, excluded=sorted(EXCLUDED)), indent=2) + "\n")
    report = dict(passed=True, single_file_limit_exclusive=100_000_000, indexed_files=len(rows),
                  indexed_bytes=sum(r["bytes"] for r in rows), largest_indexed_file=max(rows, key=lambda r: r["bytes"]),
                  scope="all record files except the two audit outputs; audit outputs also checked against size limit")
    (ROOT / "validation/file_size_audit.json").write_text(json.dumps(report, indent=2) + "\n")
    for path in ROOT.rglob("*"):
        if path.is_file() and path.stat().st_size >= 100_000_000:
            raise ValueError("oversized file: " + str(path))
    print(json.dumps(report))


if __name__ == "__main__":
    main()

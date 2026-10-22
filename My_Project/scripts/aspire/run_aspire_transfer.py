#!/usr/bin/env python3
"""Frozen-skill transfer entry; uses the canonical benchmark configuration and runtime."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.benchmark import main
if __name__ == '__main__':
    raise SystemExit(main(['run', '--architecture', 'aspire-transfer', *sys.argv[1:]]))

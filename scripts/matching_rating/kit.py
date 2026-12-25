#!/usr/bin/env python3
"""Blind rating test kit. Run with the services virtualenv, from the repository root:

    services/.venv/bin/python scripts/matching_rating/kit.py --help
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "services"), str(ROOT / "scripts")]

from matching_rating.cli import main

if __name__ == "__main__":
    sys.exit(main())

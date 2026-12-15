#!/usr/bin/env python3
"""Fail if the hook's rules copy drifts from shared/AGENTS-common.md."""
import pathlib
import sys

root = pathlib.Path(__file__).resolve().parent.parent
a = (root / "shared/AGENTS-common.md").read_text()
b = (root / "plugins/house-rules/hooks/rules.md").read_text()
sys.exit(0 if a == b else "rules.md differs from shared/AGENTS-common.md")

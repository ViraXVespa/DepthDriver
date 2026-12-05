#!/usr/bin/env python3
"""Run DepthDriver without installing it: `python dd.py studio --simulate` (or `python tools/depthdriver/dd.py ...` from a game)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
if sys.version_info < (3, 11):
    sys.exit("DepthDriver needs Python 3.11 or newer.")

from depthdriver.cli.main import main  # noqa: E402

sys.exit(main())

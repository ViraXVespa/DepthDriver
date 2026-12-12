"""Split out of smoke/cases.py (issue #961): the _ACTION_PURPOSE table, merged from its entry-split parts (each part under the file cap; the entries themselves are unchanged)."""
from __future__ import annotations

from depthdriver.smoke.casepurposes_action_a import _ACTION_PURPOSE_A
from depthdriver.smoke.casepurposes_action_b import _ACTION_PURPOSE_B

_ACTION_PURPOSE = {**_ACTION_PURPOSE_A, **_ACTION_PURPOSE_B}

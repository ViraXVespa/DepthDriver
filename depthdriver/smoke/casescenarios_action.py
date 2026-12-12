"""Split out of smoke/cases.py (issue #961): the _ACTION_SCENARIO table, merged from its entry-split parts (each part under the file cap; the entries themselves are unchanged)."""
from __future__ import annotations

from depthdriver.smoke.casescenarios_action_a import _ACTION_SCENARIO_A
from depthdriver.smoke.casescenarios_action_b import _ACTION_SCENARIO_B

_ACTION_SCENARIO = {**_ACTION_SCENARIO_A, **_ACTION_SCENARIO_B}

"""Split out of smoke/cases.py (issue #961): the _TERRITORY_SCENARIO table, merged from its entry-split parts (each part under the file cap; the entries themselves are unchanged)."""
from __future__ import annotations

from depthdriver.smoke.casescenarios_territory_a import _TERRITORY_SCENARIO_A
from depthdriver.smoke.casescenarios_territory_b import _TERRITORY_SCENARIO_B

_TERRITORY_SCENARIO = {**_TERRITORY_SCENARIO_A, **_TERRITORY_SCENARIO_B}

"""Split out of smoke/cases.py (issue #961): the _WORKFLOW_PURPOSE table, merged from its entry-split parts (each part under the file cap; the entries themselves are unchanged)."""
from __future__ import annotations

from depthdriver.smoke.casepurposes_workflow_a import _WORKFLOW_PURPOSE_A
from depthdriver.smoke.casepurposes_workflow_b import _WORKFLOW_PURPOSE_B
from depthdriver.smoke.casepurposes_workflow_c import _WORKFLOW_PURPOSE_C
from depthdriver.smoke.casepurposes_workflow_d import _WORKFLOW_PURPOSE_D

_WORKFLOW_PURPOSE = {**_WORKFLOW_PURPOSE_A, **_WORKFLOW_PURPOSE_B, **_WORKFLOW_PURPOSE_C, **_WORKFLOW_PURPOSE_D}

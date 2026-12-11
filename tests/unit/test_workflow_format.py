"""The saved UI workflows are pretty-printed so a review can read them.

`workflows/denoise/scunet-denoise.json` used to be one line (issue
#962). It now uses the same indent as the other UI workflows, and a
canonical hash of the parsed graph pins that the pretty-print did
not change the graph.
"""
from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCUNET = REPO / "workflows" / "denoise" / "scunet-denoise.json"

# sha256 of the parsed graph, dumped with sorted keys. Formatting
# is not part of it: a pretty-print that keeps the graph leaves
# this hash where it is (issue #962).
SCUNET_GRAPH = "ab652031b020d5d1809949cb905d06e772258baf747e003be624e26bdf4fab87"


class WorkflowFormat(unittest.TestCase):
    def test_scunet_denoise_is_pretty_and_the_graph_is_unchanged(self):
        text = SCUNET.read_text(encoding="utf-8")
        self.assertGreater(text.count("\n"), 1, "the denoise workflow is one line")
        doc = json.loads(text)
        self.assertEqual(text, json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
        canon = hashlib.sha256(
            json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        self.assertEqual(canon, SCUNET_GRAPH)
        self.assertEqual(len(doc["nodes"]), 4)
        self.assertEqual(len(doc["links"]), 3)

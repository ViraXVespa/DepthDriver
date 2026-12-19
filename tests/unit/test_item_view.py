"""The Smoke item-view settings are one shape, checked on the one frontend.

The key and the fields live in depthdriver/studio/item_view.json.
The SPA carries the only copy since the cutover (issue #2477) retired
the legacy page; this test fails when the SPA's copy leaves that
shape (issue #969).
"""
import json
import re
import unittest

from tests.helpers import REPO

SPEC = REPO / "depthdriver" / "studio" / "item_view.json"
SPA_UI = REPO / "depthdriver" / "studio" / "app" / "src" / "smoke" / "ui.tsx"
SPA_SMOKE = REPO / "depthdriver" / "studio" / "app" / "src" / "surfaces" / "Smoke.tsx"
def _js_bool(value: bool) -> str:
    return "true" if value else "false"


class ItemViewSettings(unittest.TestCase):
    def test_the_frontend_matches_the_one_shape(self):
        spec = json.loads(SPEC.read_text(encoding="utf-8"))
        fields = spec["fields"]
        defaults = spec["defaults"]
        key = spec["key"]
        self.assertEqual(list(defaults), fields)

        ui = SPA_UI.read_text(encoding="utf-8")
        iface = re.search(r"export interface ItemViewSettings \{([^}]+)\}", ui)
        self.assertIsNotNone(iface, "the SPA type is missing")
        body = iface.group(1)
        got = re.findall(r"^\s*(\w+)\s*:", body, re.M)
        self.assertEqual(got, fields)
        self.assertIn(" | ".join(f'"{name}"' for name in spec["layout"]), body)

        smoke = SPA_SMOKE.read_text(encoding="utf-8")
        self.assertIn(f'const ITEM_VIEW_KEY = "{key}"', smoke)
        base = (
            '{ layout: "%s", refs: %s, equalSize: %s }'
            % (defaults["layout"], _js_bool(defaults["refs"]), _js_bool(defaults["equalSize"]))
        )
        self.assertIn(base, smoke)



if __name__ == "__main__":
    unittest.main()

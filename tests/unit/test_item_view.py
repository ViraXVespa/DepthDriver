"""The Smoke item-view settings are one shape, checked on both frontends.

The key and the fields live in depthdriver/studio/item_view.json.
The SPA type and the legacy page each still carry their own copy,
and this test fails when either copy leaves that shape (issue #969).
"""
import json
import re
import unittest

from tests.helpers import REPO

SPEC = REPO / "depthdriver" / "studio" / "item_view.json"
SPA_UI = REPO / "depthdriver" / "studio" / "app" / "src" / "smoke" / "ui.tsx"
SPA_SMOKE = REPO / "depthdriver" / "studio" / "app" / "src" / "surfaces" / "Smoke.tsx"
WEB = REPO / "depthdriver" / "studio" / "web" / "js" / "views_smoke.js"


def _js_bool(value: bool) -> str:
    return "true" if value else "false"


class ItemViewSettings(unittest.TestCase):
    def test_both_frontends_match_the_one_shape(self):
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

        web = WEB.read_text(encoding="utf-8")
        self.assertIn(f'const ITEM_VIEW_KEY = "{key}"', web)
        self.assertIn(f'let itemLayout = "{defaults["layout"]}"', web)
        self.assertIn(f'let itemRefs = {_js_bool(defaults["refs"])}', web)
        self.assertIn(f'let itemEqualSize = {_js_bool(defaults["equalSize"])}', web)
        for name in spec["layout"]:
            self.assertIn(f'saved.layout === "{name}"', web)
        save = re.search(r"function saveItemView\(\) \{.*?\n\}", web, re.S)
        self.assertIsNotNone(save, "the legacy page does not save the item view")
        saved = re.findall(r"(\w+)\s*:", save.group(0))
        self.assertEqual([name for name in saved if name in fields], fields)


if __name__ == "__main__":
    unittest.main()

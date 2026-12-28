"""The end-to-end programs share one screen scan (issue #977): the phone
walks and the served-demo click-through judge their screens through the
one scan module, and this test proves both programs read it."""
import unittest

from depthdriver import shipcatalog as catalog
from depthdriver.core import chain
from tests.helpers import REPO
from tests import screen_scan


class ScreenScan(unittest.TestCase):
    def test_one_scan_serves_both_suites(self):
        for name in ("e2e.py", "pages_demo.py"):
            text = (REPO / "tests" / "e2e" / name).read_text(encoding="utf-8")
            self.assertIn("from tests.screen_scan import", text, name)
            self.assertNotIn("PLAIN_ID_WORDS", text, name)
            self.assertNotIn("TECH = re.compile", text, name)

    def test_plain_words_stay_out_and_a_real_id_is_caught(self):
        for word in screen_scan.PLAIN_ID_WORDS:
            self.assertIsNone(screen_scan.TECH_IDS.search(f"the {word} stands"), word)
        leaked = (set(catalog.actions()) | set(chain.kinds())) - screen_scan.PLAIN_ID_WORDS
        self.assertTrue(leaked)
        sample = sorted(leaked)[0]
        self.assertIsNotNone(screen_scan.TECH_IDS.search(f"the {sample} stands"))
        self.assertEqual(screen_scan.TECH.findall("saved card.png and a null"), [".png", "null"])


if __name__ == "__main__":
    unittest.main()

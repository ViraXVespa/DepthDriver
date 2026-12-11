"""Every schema file carries the file-URL $id the rest of the set uses."""
import json
import unittest

from tests.helpers import REPO


class SchemaIds(unittest.TestCase):
    def test_every_schema_carries_the_file_url_id(self):
        folder = REPO / "schemas"
        files = sorted(folder.glob("*.json"))
        self.assertGreaterEqual(len(files), 4)
        for path in files:
            doc = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(
                doc.get("$id"),
                "https://github.com/ViraXVespa/DepthDriver/schemas/" + path.name,
                path.name)

    def test_a_glyph_set_still_declares_its_own_schema(self):
        doc = json.loads((REPO / "schemas" / "glyphs.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["properties"]["schema"]["const"], "dd.glyphs/1")


if __name__ == "__main__":
    unittest.main()

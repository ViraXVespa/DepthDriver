"""Every schema file carries the file-URL $id the rest of the set uses."""
import hashlib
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

    def test_the_one_line_schemas_are_pretty_and_unchanged(self):
        """Eight schemas used to be one line (issue #963). They now
        use the same indent as the rest of the set, and a canonical
        hash of the parsed document pins that the pretty-print did
        not change the schema."""
        pinned = {
            "benchmarks.schema.json": "a44e7939ad95f80045b0fafec05b748b3694d21994da6a34c8d133cc74d0d975",
            "dataset.schema.json": "712d31b5cebe81d27a05e0bc387e65a7dddf00297fa7372d7a5aa7fdb60966b7",
            "glyphs.schema.json": "09616b86167b04b6a915d8f70ad3981cb00915fe44a4675a35c32d0383abfade",
            "golden.schema.json": "f8c74f9ab4cb3d8d9226c0006ce3f64d5da416b2d2aee7187423419b7eaa69f0",
            "progression.schema.json": "4b059f01a3ae379274086f30c56022e0cd82fb0093e35928e4576efe8bd9a68f",
            "ref-families.schema.json": "6cb28c9185ac1b8f0a9b0a629fd161adb5b1863f6c80588a430c560404ba83f9",
            "scenario.schema.json": "013e2454405d0e7b6f5da9923d27692160e37a26935e31b78f1c00aa58b8965d",
            "sizes.schema.json": "f0fd8998d5408d2521daea50e247f54cead4e7e8d8e9e4a8cb1ca76e66692654",
        }
        for name, expect in pinned.items():
            text = (REPO / "schemas" / name).read_text(encoding="utf-8")
            self.assertGreater(text.count("\n"), 1, name)
            doc = json.loads(text)
            self.assertEqual(text, json.dumps(doc, indent=2, ensure_ascii=False) + "\n", name)
            canon = hashlib.sha256(json.dumps(
                doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
            ).encode("utf-8")).hexdigest()
            self.assertEqual(canon, expect, name)


if __name__ == "__main__":
    unittest.main()

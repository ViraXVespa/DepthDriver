"""The provenance header copied across the schema set agrees in
every copy (the one agreement this file still proves; the $id
convention, the glyph const and the one-line schemas' hash pins
retired with the census cuts, issue #2621)."""
import json
import unittest

from tests.helpers import REPO


class SchemaIds(unittest.TestCase):
    def test_the_provenance_header_agrees_in_every_copy(self):
        """The {at, by, machine, profile} header is copied into five
        documents across four schemas (the validator's $ref walks one
        document, so the set cannot share a single definition). The
        copies must stay identical: smoke's entry once forbade the
        profile: null its four twins allow (issue #1411)."""
        folder = REPO / "schemas"

        def load(name):
            return json.loads((folder / name).read_text(encoding="utf-8"))

        def header(node):
            props = node["properties"]
            return {key: props[key] for key in ("at", "by", "machine", "profile")}

        smoke = load("smoke.schema.json")
        copies = [
            header(smoke["$defs"]["entry"]),
            header(smoke["$defs"]["generation"]),
            header(load("benchmarks.schema.json")["$defs"]["batch"]),
            header(load("sizes.schema.json")["$defs"]["batch"]),
            header(load("golden.schema.json")["properties"]["captured"]),
        ]
        for copy_ in copies[1:]:
            self.assertEqual(copy_, copies[0])


if __name__ == "__main__":
    unittest.main()

"""Cross-file schema parity: definitions two schemas share must stay identical.

Several schemas carry copies of one definition (the condition grammar in
progression and data-export, ref_rules in subject and type, ...). The
validator's $ref is file-internal only (depthdriver/config/schema.py), so
there is no cross-file reference mechanism: the copies are aligned
textually and this file is the pin that fails CI when they drift apart
again. Each section names the issue that aligned its pair.
"""
import unittest

from depthdriver.config.schema import schema


class ConditionGrammarParity(unittest.TestCase):
    """#1407: the condition grammar (history/node/picked + conditions +
    flags) is one grammar in progression.schema.json and
    data-export.schema.json."""

    def setUp(self):
        self.progression = schema("progression")
        self.export = schema("data-export")

    def test_defs_are_identical(self):
        for name in ("history", "node", "picked"):
            self.assertEqual(self.progression["$defs"][name],
                             self.export["$defs"][name], name)

    def test_conditions_are_identical(self):
        self.assertEqual(self.progression["properties"]["conditions"],
                         self.export["properties"]["conditions"])

    def test_flags_are_identical(self):
        self.assertEqual(self.progression["properties"]["flags"],
                         self.export["properties"]["flags"])


class RefRulesParity(unittest.TestCase):
    """#1408: the ref_rules item shape is one definition in
    subject.schema.json (refs.ref_rules) and type.schema.json
    (ref_rules)."""

    def test_ref_rules_items_are_identical(self):
        subject = schema("subject")["properties"]["refs"]["properties"]["ref_rules"]
        type_ = schema("type")["properties"]["ref_rules"]
        self.assertEqual(subject["items"], type_["items"])


class RelationsParity(unittest.TestCase):
    """#1412: the relation definition is one definition in
    relations.schema.json and data-export.schema.json (relations
    items)."""

    def test_relations_items_are_identical(self):
        relations = schema("relations")["properties"]["relations"]["items"]
        export = schema("data-export")["properties"]["relations"]["items"]
        self.assertEqual(relations, export)
class LoraParity(unittest.TestCase):
    """#1409: the LoRA entry shape lives once in config.schema.json's
    $defs (both config sites $ref it) and once in style.schema.json's
    loras; the two files' copies are pinned identical."""

    def test_config_defs_match_style_loras(self):
        self.assertEqual(schema("config")["$defs"]["loras"],
                         schema("style")["properties"]["loras"])

    def test_both_config_sites_ref_the_defs(self):
        style = schema("config")["properties"]["style"]["properties"]
        self.assertEqual(style["loras"], {"$ref": "#/$defs/loras"})
        types = style["types"]["additionalProperties"]["properties"]
        self.assertEqual(types["loras"], {"$ref": "#/$defs/loras"})


if __name__ == "__main__":
    unittest.main()

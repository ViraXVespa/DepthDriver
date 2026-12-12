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


class FieldAlignmentParity(unittest.TestCase):
    """#1414: draw_scale, version, and canvas_px/source_px are one
    field each declared in several schemas. draw_scale is
    {integer, minimum 1} in type, subject, and export (the exporter
    emits the record's int — store.py builds it with int(...));
    version carries the same pattern in scenario, style, and
    glyphs; canvas_px/source_px carry the same floor in config's
    export block and style's sizes (see the PR for the shipped-pack
    inventory behind the floor of 8)."""

    def test_draw_scale_is_identical_in_type_subject_and_export(self):
        want = {"type": "integer", "minimum": 1}
        for name in ("type", "subject", "export"):
            self.assertEqual(schema(name)["properties"]["draw_scale"], want, name)

    def test_version_is_identical_in_scenario_style_and_glyphs(self):
        versions = [schema(name)["properties"]["version"]
                    for name in ("scenario", "style", "glyphs")]
        self.assertEqual(versions[0], versions[1])
        self.assertEqual(versions[1], versions[2])
        self.assertEqual(versions[0]["pattern"], r"^[0-9]+(\.[0-9]+)*$")

    def test_canvas_and_source_px_match_between_config_and_style(self):
        config = schema("config")["properties"]["export"]["properties"]
        style = schema("style")["properties"]["sizes"]["properties"]
        for field in ("canvas_px", "source_px"):
            self.assertEqual(config[field], style[field], field)
            self.assertEqual(config[field], {"type": "integer", "minimum": 8}, field)


if __name__ == "__main__":
    unittest.main()

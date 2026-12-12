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
class BenchSizesParity(unittest.TestCase):
    """#1410: benchmarks and sizes are one store design written twice.
    The shared sub-definitions are identical; the divergences are the
    writers' own shapes (bench/runner.py emits setups as a map of task
    records; sizes/runner.py emits setups as a name map and puts task
    records under results, beside pairs) and are allowlisted here —
    the only sanctioned differences, so any new drift fails CI."""

    SHARED_BATCH = ("at", "by", "fingerprint", "id", "machine", "profile", "seeds")
    SIZES_RUN_EXTRA = {"draw_quality", "seam"}

    def setUp(self):
        self.bench = schema("benchmarks")["$defs"]
        self.sizes = schema("sizes")["$defs"]

    def test_task_is_identical(self):
        self.assertEqual(self.bench["task"], self.sizes["task"])

    def test_run_shared_properties_are_identical(self):
        bench, sizes = self.bench["run"], self.sizes["run"]
        self.assertEqual(set(sizes["properties"]) - set(bench["properties"]),
                         self.SIZES_RUN_EXTRA)
        self.assertEqual(set(bench["properties"]) - set(sizes["properties"]), set())
        for name, definition in bench["properties"].items():
            self.assertEqual(definition, sizes["properties"][name], name)
        self.assertEqual(bench["required"], sizes["required"])
        for key in bench:
            if key != "properties":
                self.assertEqual(bench[key], sizes[key], key)

    def test_batch_shared_properties_are_identical(self):
        bench, sizes = self.bench["batch"], self.sizes["batch"]
        for name in self.SHARED_BATCH:
            self.assertEqual(bench["properties"][name],
                             sizes["properties"][name], name)

    def test_batch_divergences_are_exactly_the_allowlist(self):
        bench, sizes = self.bench["batch"], self.sizes["batch"]
        # Only-in-sizes properties: pairs and results. setups is the
        # one shared name carrying a different shape per store.
        self.assertEqual(set(sizes["properties"]) - set(bench["properties"]),
                         {"pairs", "results"})
        self.assertEqual(set(bench["properties"]) - set(sizes["properties"]), set())
        self.assertEqual(bench["properties"]["setups"],
                         {"type": "object",
                          "additionalProperties": {"type": "object",
                                                   "additionalProperties": {"$ref": "#/$defs/task"}}})
        self.assertEqual(sizes["properties"]["setups"],
                         {"type": "object",
                          "additionalProperties": {"type": "string"}})
        self.assertEqual(bench["required"],
                         ["id", "at", "fingerprint", "seeds", "setups"])
        self.assertEqual(sizes["required"],
                         ["id", "at", "fingerprint", "seeds", "pairs", "results"])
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

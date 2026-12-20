"""The shard partition the test-verdict job names (issue #2478).

The aggregate context's summary is only as honest as the partition it
prints: these tests pin that the printed shards cover the selection
exactly once, that the always-run set stands whole in shard 0 (the
partition's own law), and that a shard holding nothing is printed as
holding nothing — the zero-module shard named, not rounded up.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import affected_tests  # noqa: E402
import ci_shard_verdict  # noqa: E402


class PartitionLinesTests(unittest.TestCase):
    def lines_for(self, modules):
        return ci_shard_verdict.partition_lines(set(modules), count=4)

    def test_partition_covers_the_selection_exactly_once(self):
        modules = {f"tests.unit.test_m{i}" for i in range(23)}
        lines = self.lines_for(modules)
        self.assertEqual(len(lines), 4)
        named = []
        for line in lines:
            named += [name.strip() for name in line.split("— ", 1)[1].split(", ")
                      if name.strip() != "(none)"]
        self.assertEqual(sorted(named), sorted(modules))

    def test_always_run_stands_whole_in_shard_zero(self):
        modules = set(affected_tests.ALWAYS_RUN) | {"tests.unit.test_extra"}
        lines = self.lines_for(modules)
        for name in affected_tests.ALWAYS_RUN:
            self.assertIn(name, lines[0])
        for line in lines[1:]:
            for name in affected_tests.ALWAYS_RUN:
                self.assertNotIn(name, line)

    def test_an_empty_shard_is_named_as_empty(self):
        lines = self.lines_for({"tests.unit.test_only"})
        self.assertIn("1 modules", lines[0])
        for line in lines[1:]:
            self.assertIn("0 modules — (none)", line)


if __name__ == "__main__":
    unittest.main()

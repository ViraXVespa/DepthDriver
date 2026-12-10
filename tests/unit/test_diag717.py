"""TEMPORARY diagnostic for PR #807 — removed before the PR is ready.

Dumps the action:proportion fingerprint part by part so a CI/local
difference names the part that moved."""
import hashlib
import json
import unittest

from depthdriver.smoke import cases as cases_mod
from depthdriver.smoke import judgeid


def _h(value):
    return hashlib.sha256(json.dumps(
        value, sort_keys=True, separators=(",", ":"), default=str,
    ).encode()).hexdigest()[:16]


class Diag717(unittest.TestCase):
    def test_proportion_parts(self):
        by_id = {c.id: c for c in cases_mod.derive_cases()}
        case = by_id["action:proportion"]
        lines = [f"fingerprint {case.fingerprint}"]
        for name in sorted(case.parts):
            lines.append(f"part {name} {_h(case.parts[name])}")
        lines.append(f"check identity {judgeid.machine_identity('check')}")
        for key, text in sorted(judgeid.machine_sources("check").items()):
            lines.append(f"unit {key} {_h(text)}")
        self.assertEqual(case.fingerprint, "a3419053f24faf55",
                         "\n".join(lines))


if __name__ == "__main__":
    unittest.main()

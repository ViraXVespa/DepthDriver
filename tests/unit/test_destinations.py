"""The chrome's destination list matches the router it points at (issue #938).

destinations.ts is hand-kept. An app path the router does not serve
sends a person to a page that is not there. Since the cutover
(issue #2477) the app is the only frontend — every destination is an
in-app route and the router serves exactly the map's addresses plus
the drill-down routes the surfaces own (subjects, steps, jobs, the
creation flow), which the map does not list. This check fails when
either side moves without the other.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

import depthdriver.studio

# Importing the package is how a studio-tree change selects this test
# (tools/affected_tests.py follows imports). The files under check are
# TypeScript, which that selector cannot import.
_STUDIO = Path(depthdriver.studio.__file__).parent
_DEST = _STUDIO / "app" / "src" / "shell" / "destinations.ts"
_ROUTER = _STUDIO / "app" / "src" / "router.tsx"

# Routes the surfaces own below the map's destinations: a subject and
# its steps, one job, the creation flow and its scenario door, and the
# picture queue. The map never lists them; the router must serve them.
_DRILL = {
    "/subject/$subjectId",
    "/subject/$subjectId/step/$stepId",
    "/jobs/$jobId",
    "/new",
    "/new/$type",
    "/scenarios",
    "/picture",
}


def _blocks(text: str) -> list[tuple[str, str | None]]:
    """Destination objects: (key, app path)."""
    found = []
    for block in re.findall(r"\{[^{}]*\}", text):
        key = re.search(r'key:\s*"([^"]+)"', block)
        if not key:
            continue
        app = re.search(r'appPath:\s*"([^"]*)"', block)
        found.append((key.group(1), app.group(1) if app else None))
    return found


def _spa_paths(text: str) -> list[str]:
    return re.findall(r'^\s*path:\s*"([^"]*)"', text, re.M)


class Destinations(unittest.TestCase):
    def test_the_list_matches_the_router(self):
        dest = _DEST.read_text(encoding="utf-8")
        router = _ROUTER.read_text(encoding="utf-8")
        rows = _blocks(dest)
        self.assertGreaterEqual(len(rows), 2, "the map lost its destinations")

        keys = [key for key, _ in rows]
        self.assertEqual(len(keys), len(set(keys)), "two destinations share a key")

        apps = []
        for key, app in rows:
            self.assertIsNotNone(app, f"{key} has no in-app route")
            self.assertTrue(app.startswith("/"), key)
            apps.append(app)

        self.assertEqual(sorted(apps), sorted(set(apps)))
        spa = _spa_paths(router)
        self.assertEqual(len(spa), len(set(spa)), "the router serves a path twice")
        self.assertEqual(sorted(set(spa) - set(apps)), sorted(_DRILL),
                         "the router serves addresses beyond the map and its drill-downs")
        self.assertEqual(sorted(set(apps) - set(spa)), [],
                         "the map names addresses the router does not serve")

    def test_no_destination_points_out_of_the_app(self):
        dest = _DEST.read_text(encoding="utf-8")
        self.assertNotIn("oldHref", dest,
                         "a destination points at the retired legacy studio")


if __name__ == "__main__":
    unittest.main()

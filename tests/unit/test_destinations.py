"""The chrome's destination list matches the routers it points at (issue #938).

destinations.ts is hand-kept. An app path the new router does not
serve, or an old-studio address the hash router does not serve, sends
a person to a page that is not there. This check fails when either
side moves without the other.
"""
from __future__ import annotations

import importlib.util
import re
import unittest
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import depthdriver.studio

from tests.helpers import REPO

# Importing the package is how a studio-tree change selects this test
# (tools/affected_tests.py follows imports). The files under check are
# TypeScript and JavaScript, which that selector cannot import.
_STUDIO = Path(depthdriver.studio.__file__).parent
_DEST = _STUDIO / "app" / "src" / "shell" / "destinations.ts"
_ROUTER = _STUDIO / "app" / "src" / "router.tsx"
_LEGACY = _STUDIO / "web" / "js"


def _blocks(text: str) -> list[tuple[str, str | None, str | None]]:
    """Destination objects: (key, app path or None, old address or None)."""
    found = []
    for block in re.findall(r"\{[^{}]*\}", text):
        key = re.search(r'key:\s*"([^"]+)"', block)
        if not key:
            continue
        app = re.search(r'appPath:\s*"([^"]*)"', block)
        old = re.search(r'oldHref:\s*"([^"]*)"', block)
        found.append((
            key.group(1),
            app.group(1) if app else None,
            old.group(1) if old else None,
        ))
    return found


def _spa_paths(text: str) -> list[str]:
    return re.findall(r'^\s*path:\s*"([^"]*)"', text, re.M)


def _legacy_patterns(text: str) -> list[re.Pattern[str]]:
    raw = re.findall(r"\[/(\^.*?\$)/", text)
    return [re.compile(p.replace(r"\/", "/")) for p in raw]


class Destinations(unittest.TestCase):
    def test_the_list_matches_both_routers(self):
        dest = _DEST.read_text(encoding="utf-8")
        router = _ROUTER.read_text(encoding="utf-8")
        legacy_router = (_LEGACY / "app.js").read_text(encoding="utf-8")
        legacy_js = "\n".join(
            path.read_text(encoding="utf-8") for path in sorted(_LEGACY.glob("*.js")))
        patterns = _legacy_patterns(legacy_router)
        self.assertGreaterEqual(len(patterns), 8, "the hash router lost its table")
        rows = _blocks(dest)
        self.assertGreaterEqual(len(rows), 2, "the map lost its destinations")

        keys = [key for key, _, _ in rows]
        self.assertEqual(len(keys), len(set(keys)), "two destinations share a key")

        apps = []
        for key, app, old in rows:
            self.assertTrue(
                (app is None) ^ (old is None),
                f"{key} needs one address: the new page or the old studio")
            if app is not None:
                self.assertTrue(app.startswith("/"), key)
                apps.append(app)
                continue
            # "/#/build?show=setups" — drop the "/#" the href uses to
            # reach the hash router, then the rest is that router's path.
            self.assertTrue(old.startswith("/#/"), key)
            parts = urlsplit(old[2:])
            self.assertFalse(parts.fragment, key)
            self.assertTrue(
                any(p.search(parts.path) for p in patterns),
                f"{key} points at {parts.path}, which the hash router does not serve")
            for qkey, value in parse_qsl(parts.query):
                self.assertRegex(
                    legacy_js,
                    rf'query\.{re.escape(qkey)}\s*===\s*"{re.escape(value)}"',
                    f"{key} names {qkey}={value}, which no page reads")

        self.assertEqual(sorted(apps), sorted(set(apps)))
        spa = _spa_paths(router)
        self.assertEqual(sorted(apps), sorted(spa))
        self.assertEqual(len(spa), len(set(spa)))

    def test_a_studio_change_selects_this_check(self):
        spec = importlib.util.spec_from_file_location(
            "affected_tests", REPO / "tools" / "affected_tests.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for name in (
            "depthdriver/studio/app/src/shell/destinations.ts",
            "depthdriver/studio/app/src/router.tsx",
            "depthdriver/studio/web/js/app.js",
        ):
            got = module.select_tests([name])
            self.assertIn("tests.unit.test_destinations", got, name)


if __name__ == "__main__":
    unittest.main()

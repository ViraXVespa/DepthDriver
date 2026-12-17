"""Machine-author names stay the one string review.py owns (issue #929).

The studio compares a note's author against these names to tell a
machine's flag from a person's. The names are served from the API —
the smoke payload carries them from review.py, the single source —
and this suite holds that serving. The pages' own consumption of the
served names is issue #2300; the regex scan of the frontend sources
that used to stand here was retired under issue #1861 (the sweep's
LOOSEN: serve the names from the API and drop the scan).
"""
from __future__ import annotations

import unittest

import depthdriver.smoke.review as review

from tests.helpers import cleanup, fresh_game


class AuthorNames(unittest.TestCase):
    def test_the_review_names_are_two_distinct_authors(self):
        # The source of truth's own facts: both machine authors exist
        # and are not each other — a name emptied or merged into the
        # other would count a machine note as a person's, or hide one.
        self.assertTrue(review.AUTHOR)
        self.assertTrue(review.CORROBORATION_AUTHOR)
        self.assertNotEqual(review.AUTHOR, review.CORROBORATION_AUTHOR)

    def test_the_api_serves_the_review_names(self):
        # The smoke payload is the surface the pages read; the names it
        # carries are review.py's, read at payload build. The case
        # derivation is stubbed at its seam (the mixin caches it per
        # backend; its own suites own it) — this test's subject is the
        # payload's author field, not the derived cases.
        from depthdriver.config.load import load_game
        from depthdriver.studio.sim import SimBackend

        root = fresh_game()
        try:
            backend = SimBackend(load_game(root))
            backend._smoke_cases = lambda: []
            payload = backend.smoke()
        finally:
            cleanup(root)
        self.assertEqual(
            payload["machine_authors"],
            {"vl_flag": review.AUTHOR,
             "corroboration": review.CORROBORATION_AUTHOR})


if __name__ == "__main__":
    unittest.main()

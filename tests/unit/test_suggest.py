import unittest

from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from depthdriver.data import add_link, get, set_field, tag_pool
from depthdriver.data.suggest import clean_tags, fake_ask, ollama_ask, suggest_tags, tag_context
from depthdriver.studio.server import make_api
from tests.helpers import cleanup, fresh_game


class SuggestTags(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.store.create("lore", "The Fall", "the-fall")
        set_field(self.store, "lore", "the-fall", "lore.lore",
                  "Ash covered the city, grey and still.")
        set_field(self.store, "hero", "hero", "tags", ["brave"])

    def tearDown(self):
        cleanup(self.root)

    def test_fake_suggestions_are_deterministic_and_write_nothing(self):
        first = suggest_tags(self.store, "lore", "the-fall", fake_ask)
        second = suggest_tags(self.store, "lore", "the-fall", fake_ask)
        self.assertEqual(first, second)
        self.assertEqual(first["suggestions"],
                         ["fall", "ash", "covered", "city", "grey", "still"])
        self.assertEqual(get(self.store, "lore", "the-fall")["facets"]["tags"], [])

    def test_suggestions_skip_tags_the_subject_already_has(self):
        set_field(self.store, "lore", "the-fall", "tags", ["ash", "grey city"])
        out = suggest_tags(self.store, "lore", "the-fall", fake_ask)
        self.assertNotIn("ash", out["suggestions"])
        self.assertEqual(out["tags"], ["ash", "grey city"])

    def test_context_reads_linked_subjects(self):
        set_field(self.store, "lore", "the-fall", "tags", ["ash"])
        add_link(self.store, "lore", "the-fall", "describes", "hero/hero")
        ctx = tag_context(self.store, "lore", "the-fall")
        self.assertEqual(ctx["linked"], [{"name": "Hero", "tags": ["brave"]}])
        out = suggest_tags(self.store, "lore", "the-fall", fake_ask)
        self.assertIn("hero", out["suggestions"])
        self.assertIn("brave", out["suggestions"])

    def test_clean_tags_trims_dedupes_and_caps(self):
        got = clean_tags([" Ash ", "ash", "", "grey city", 3, "x" * 41] +
                         [f"tag{i}" for i in range(20)], ["grey city"])
        self.assertEqual(got[0], "Ash")
        self.assertEqual(len(got), 8)
        self.assertNotIn("grey city", got)

    def test_accepted_tags_land_as_normal_tags_and_join_the_pool(self):
        out = suggest_tags(self.store, "lore", "the-fall", fake_ask)
        picked = out["suggestions"][:2]
        set_field(self.store, "lore", "the-fall", "tags", picked)
        self.assertEqual(get(self.store, "lore", "the-fall")["facets"]["tags"], picked)
        self.assertEqual([t["tag"] for t in tag_pool(self.store, "lore", "the-fall")["tags"]],
                         picked)

    def test_ollama_ask_refuses_in_plain_words_without_a_server(self):
        ask = ollama_ask({"ollama": {"url": "http://127.0.0.1:1"}})
        with self.assertRaisesRegex(ValueError, "no local model answered"):
            ask(tag_context(self.store, "lore", "the-fall"))

    def test_studio_api_serves_practice_suggestions(self):
        api = make_api(self.game, True)
        backend = api.b
        backend.store.create("lore", "The Fall", "the-fall")
        set_field(backend.store, "lore", "the-fall", "lore.lore",
                  "Ash covered the city, grey and still.")
        code, payload = api.handle("GET", "/api/studio/data/lore/the-fall/tag-suggestions", {})
        self.assertEqual(code, 200, payload)
        self.assertEqual(payload["suggestions"],
                         ["fall", "ash", "covered", "city", "grey", "still"])
        # Asking saved nothing.
        self.assertEqual(get(backend.store, "lore", "the-fall")["facets"]["tags"], [])


if __name__ == "__main__":
    unittest.main()

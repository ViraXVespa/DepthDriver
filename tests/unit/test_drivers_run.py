"""Style compose, picking and filling a workflow for a subject step (dry, no ComfyUI), the finishes, `dd run`."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from tests.helpers import LoadedGameCase, REPO, RootCase, fresh_game

from depthdriver.cli.main import main
from depthdriver.comfy import workflows as W
from depthdriver.config.load import load_game
from depthdriver.drivers import finish
from depthdriver.drivers import run as R
from depthdriver.style.compose import compose, duplicated_entries


class Base(LoadedGameCase):
    pass


class Choose(Base):
    """Issue #1022: asking the run for the animation step's own kind —
    "clip", what the step makes — failed with "no workflow None for
    clip", naming the empty pick instead of the problem. The refusal
    now names the translation, and the packet composes under it."""

    def test_a_clip_ask_names_the_video_workflow_kind(self):
        with self.assertRaises(R.RunError) as caught:
            R.choose(self.game, "clip")
        words = str(caught.exception)
        self.assertNotIn("None", words)
        self.assertIn("not a workflow kind", words)
        self.assertIn("'video'", words)

    def test_a_sound_ask_names_the_audio_workflow_kind(self):
        with self.assertRaisesRegex(R.RunError, "'audio'"):
            R.choose(self.game, "sound")

    def test_an_unknown_kind_names_the_workflow_kinds(self):
        with self.assertRaises(R.RunError) as caught:
            R.choose(self.game, "bogus")
        words = str(caught.exception)
        self.assertIn("not a workflow kind", words)
        self.assertIn("still", words)

    def test_the_clip_packet_composes_under_the_named_kind(self):
        w = R.choose(self.game, "video")
        self.assertEqual(w["id"], "wan2.2-ti2v-5b")

    def test_a_plan_for_the_animation_step_in_clip_words_refuses_plainly(self):
        with self.assertRaises(R.RunError) as caught:
            R.plan(self.game, "clip", type_id="hero", step="animation")
        self.assertIn("'video'", str(caught.exception))


class ChooseLeftOut(Base):
    """Issue #1775: a run of a kind the active profile leaves out
    refuses with the profile's own reason, instead of queueing the
    catalog's first workflow of the kind — the over-budget setup the
    profile was written to exclude."""

    def test_a_left_out_kind_refuses_with_the_profiles_reason(self):
        with self.assertRaises(R.LeftOutError) as caught:
            R.choose(self.game, "review", host={"gpu": {"profile": "12gb"}})
        words = str(caught.exception)
        self.assertIn("your 12gb hardware profile leaves review out", words)
        self.assertIn("12,502 MiB", words)
        self.assertIsInstance(caught.exception, R.RunError)
        self.assertEqual(caught.exception.kind, "review")
        self.assertEqual(caught.exception.profile["id"], "12gb")

    def test_a_game_pin_overrides_the_left_out(self):
        self.game.config["models"] = {"review": "qwen3-vl-int8"}
        w = R.choose(self.game, "review", host={"gpu": {"profile": "12gb"}})
        self.assertEqual(w["id"], "qwen3-vl-int8")

    def test_an_unmentioned_kind_still_chooses_the_catalog_workflow(self):
        w = R.choose(self.game, "inpaint", host={"gpu": {"profile": "12gb"}})
        self.assertEqual(w["id"], "proportion-fix")


class Compose(Base):
    def test_order_and_dedupe(self):
        c = compose(self.game, "coin", "art", fields={"look": "Gold, worn edge."}, adjust="Brighter.")
        self.assertTrue(c["prompt"].endswith("One coin, centered. Gold, worn edge. Brighter."))
        self.assertTrue(c["prompt"].startswith(self.game.style_for("coin")["prompt"]))
        self.assertIn("extra coins", c["negative"])

    def test_write_my_own_keeps_the_style_lock(self):
        c = compose(self.game, "coin", "art", prompt="A square coin.")
        self.assertIn("A square coin.", c["prompt"])
        self.assertNotIn("One coin, centered.", c["prompt"])
        self.assertIn(self.game.style_for("coin")["prompt"], c["prompt"])

    def test_recipe_lock_false_stands_the_ask_without_the_style_layer(self):
        # A recipe may declare `lock: false`: its ask is the whole
        # composition — a frame-filling material ask the lock's subject
        # demand contradicts word for word (issue #628). The style layer
        # stands down: no lock prompt in front, no lock negative ahead of
        # the recipe's own, no lock reference pictures. The palette and
        # LoRAs are the game's look machinery, not subject words, and
        # still apply — the split the run driver's solo makes.
        self.game.config["style"]["refs"] = ["look.png"]
        self.game.config["style"]["apply_refs_to"] = ["still"]
        locked = compose(self.game, "coin", "art", fields={"look": "Gold, worn edge."},
                         adjust="Brighter.")
        self.assertTrue(locked["prompt"].startswith(self.game.style_for("coin")["prompt"]))
        self.assertTrue(locked["refs"])
        self.game.recipes["coin/art"] = dict(self.game.recipes["coin/art"], lock=False)
        c = compose(self.game, "coin", "art", fields={"look": "Gold, worn edge."},
                    adjust="Brighter.")
        self.assertEqual(c["prompt"], "One coin, centered. Gold, worn edge. Brighter.")
        self.assertEqual(c["negative"], "extra coins")
        self.assertEqual(c["refs"], [])
        self.assertEqual([lora["name"] for lora in c["loras"]],
                         ["tiny-test-style.safetensors"])

    def test_lock_refs_seed_picture_kinds_by_default(self):
        # Issue #1816: with no [style].apply_refs_to declared, the lock's
        # reference pictures seed a picture run — the project's look
        # carries from one run to the next without hand-seeding. A
        # declared list still governs, naming the kinds instead.
        self.game.config["style"]["refs"] = ["look.png"]
        self.game.config["style"].pop("apply_refs_to", None)
        c = compose(self.game, "coin", "art", fields={"look": "Gold, worn edge."})
        self.assertTrue(c["refs"])
        self.game.config["style"]["apply_refs_to"] = ["edit"]
        c = compose(self.game, "coin", "art", fields={"look": "Gold, worn edge."})
        self.assertEqual(c["refs"], [])

    def test_a_looks_named_view_stands_down_the_recipes_view(self):
        # Issue #2493: the enemy description recipe stages "front view" (a
        # design sheet) while a pest's look names the side view its sprite
        # delivery needs; the packet carried both and a hand resolved the
        # contradiction. When the subject's own words name a view, the
        # recipe's view phrase stands down, the subject's view rides in its
        # own words, and the swap stands on the scoped record — never silent.
        self.game.recipes["coin/art"] = dict(
            self.game.recipes["coin/art"],
            prompt="The full design of this creature, front view, full body.")
        c = compose(self.game, "coin", "art",
                    fields={"look": "Side view facing left. Gold, worn edge."})
        self.assertNotIn("front view", c["prompt"])
        self.assertIn("The full design of this creature, full body.", c["prompt"])
        self.assertIn("Side view facing left.", c["prompt"])
        self.assertEqual(c["scoped"], {"view": {"recipe": "front view", "subject": "side view"}})

    def test_a_recipes_view_stands_when_the_look_names_none_or_the_same(self):
        # No contradiction, no stand-down: a look that names no view keeps
        # the recipe's staging whole, a look naming the recipe's own view
        # keeps it too, and a caller's own prompt is the caller's ask, not
        # the recipe's staging, and stands either way (issue #2493).
        self.game.recipes["coin/art"] = dict(
            self.game.recipes["coin/art"],
            prompt="The full design of this creature, front view, full body.")
        plain = compose(self.game, "coin", "art", fields={"look": "Gold, worn edge."})
        self.assertIn("front view", plain["prompt"])
        self.assertNotIn("scoped", plain)
        same = compose(self.game, "coin", "art",
                       fields={"look": "Front view, full design. Gold, worn edge."})
        self.assertIn("front view", same["prompt"])
        self.assertNotIn("scoped", same)
        own = compose(self.game, "coin", "art", prompt="My own ask, front view.",
                      fields={"look": "Side view facing left."})
        self.assertIn("front view", own["prompt"])
        self.assertNotIn("scoped", own)

    def test_subject_framing_full_stands_down_the_type_layer_and_recipe_prompt(self):
        # A subject whose ask fills the whole frame declares `framing: full`
        # in its step's record (issue #2390): the type layer's staging and
        # the recipe's prompt stand down, the game's style words stay, and
        # the subject's own words carry the ask. The declaration is data —
        # the word "full" itself never rides into the prompt as a caller's
        # word, though the step declares no framing field.
        self.game.config["style"]["types"]["coin"] = {
            "mode": "extend", "prompt": "One prop, centered, plain background."}
        plain = compose(self.game, "coin", "art", fields={"look": "Gold, worn edge."})
        self.assertIn("One prop, centered, plain background.", plain["prompt"])
        self.assertIn("One coin, centered.", plain["prompt"])
        self.assertNotIn("scoped", plain)
        c = compose(self.game, "coin", "art",
                    fields={"look": "Gold, worn edge.", "framing": "full"})
        self.assertEqual(c["prompt"], "Tiny test sprite. Gold, worn edge.")
        self.assertEqual(c["negative"], plain["negative"])
        self.assertEqual(c["scoped"], {"framing": "full",
                                       "stood_down": ["type style", "recipe prompt"]})

    def test_subject_framing_plate_composes_exactly_as_no_declaration(self):
        # `plate` is the standing composition stated explicitly: the whole
        # result, key for key, is the undeclared subject's.
        fields = {"look": "Gold, worn edge."}
        plain = compose(self.game, "coin", "art", fields=fields)
        plated = compose(self.game, "coin", "art", fields={**fields, "framing": "plate"})
        self.assertEqual(plated, plain)

    def test_subject_negative_drop_removes_named_entries_and_records_the_absent(self):
        # The views rows' declared-drop form at subject grain (issue #2390):
        # a wordmark subject drops the negative entries its ask contradicts
        # and keeps the rest of the avoid-list; a name that matches nothing
        # is recorded as absent, never swallowed.
        self.game.config["style"]["negative"] = ""
        self.game.recipes["coin/art"] = dict(
            self.game.recipes["coin/art"],
            negative="extra subject, text, letters, blurry")
        c = compose(self.game, "coin", "art",
                    fields={"look": "The word HOARD in carved letters.",
                            "negative_drop": ["text", "letters", "smoke"]})
        self.assertEqual(c["negative"], "extra subject, blurry")
        self.assertEqual(c["scoped"], {"negative_dropped": ["text", "letters"],
                                       "negative_drop_absent": ["smoke"]})

    def test_composed_negative_dedupes_entries_across_the_tiers(self):
        # Issue #2574, half one: the lock negative and the recipe negative
        # are joined whole, so an entry both carry — or one tier repeats —
        # rides into the packet twice and buries the terms that matter.
        # Composition dedupes at entry grain: first occurrence wins, in
        # its own words and place, matched whole and case-insensitively —
        # the entry grammar the negative_drop form already judges by.
        self.game.config["style"]["negative"] = "text, blurry, Text"
        self.game.recipes["coin/art"] = dict(
            self.game.recipes["coin/art"], negative="extra coins, blurry, text")
        c = compose(self.game, "coin", "art", fields={"look": "Gold, worn edge."})
        self.assertEqual(c["negative"], "text, blurry, extra coins")

    def test_cross_register_recipe_terms_are_named_in_the_packet(self):
        # Issue #2574, half two: a recipe negative carried over from
        # another register's declaration argues against a register the
        # scene's lock never uses, and nothing said so (the drive's F6:
        # "pixel art" in a cinematic film scene's negative). The packet
        # now names each such entry with the register it belongs to.
        # The terms themselves stand — the naming is the cure, the way
        # the lock's own cross-register avoids stand on purpose.
        self.game.recipes["coin/art"] = dict(
            self.game.recipes["coin/art"],
            negative="extra coins, pixel art, dark outline")
        c = compose(self.game, "coin", "art", fields={"look": "Gold, worn edge."})
        self.assertEqual(c["cross_register"],
                         [{"entry": "pixel art", "register": "Pixel art"},
                          {"entry": "dark outline", "register": "Pixel art"}])

    def test_a_register_the_lock_itself_speaks_is_not_named(self):
        # The lock's own words claim the term (a flat-finish lock argues
        # against pixel art on purpose): a recipe repeating it is the
        # lock's register speaking, deduped like any other entry and
        # named as nothing.
        self.game.config["style"]["negative"] = "pixel art, text"
        self.game.recipes["coin/art"] = dict(
            self.game.recipes["coin/art"], negative="extra coins, pixel art")
        c = compose(self.game, "coin", "art", fields={"look": "Gold, worn edge."})
        self.assertEqual(c["negative"], "pixel art, text, extra coins")
        self.assertNotIn("cross_register", c)

    def test_the_locks_own_pack_is_not_named_against_itself(self):
        # A game on the flat-finish pack: a recipe term naming that very
        # register is the lock's own vocabulary, not a carry-over — its
        # label stands in no lock word, so only the used-pack exclusion
        # holds it back — while another register's term the lock never
        # speaks still names.
        text = (self.root / "depthdriver.toml").read_text()
        (self.root / "depthdriver.toml").write_text(text.replace(
            '[style]\nprompt = "Tiny test sprite."',
            '[style]\npack = "flat-finish@1"\nprompt = "Tiny test sprite."'))
        game = load_game(self.root)
        game.recipes["coin/art"] = dict(
            game.recipes["coin/art"],
            negative="flat finish, dark outline, extra coins")
        c = compose(game, "coin", "art", fields={"look": "Gold, worn edge."})
        self.assertEqual(c["cross_register"],
                         [{"entry": "dark outline", "register": "Pixel art"}])

    def test_a_clean_composition_carries_no_cross_register_record(self):
        c = compose(self.game, "coin", "art", fields={"look": "Gold, worn edge."})
        self.assertNotIn("cross_register", c)

    def test_recipe_lock_false_dedupes_but_names_nothing(self):
        # With the style layer stood down there is no lock in the packet
        # for a term to be cross against: the recipe's negative dedupes
        # and stands as its author's own.
        self.game.recipes["coin/art"] = dict(
            self.game.recipes["coin/art"], lock=False,
            negative="extra coins, pixel art, extra coins")
        c = compose(self.game, "coin", "art", fields={"look": "Gold, worn edge."})
        self.assertEqual(c["negative"], "extra coins, pixel art")
        self.assertNotIn("cross_register", c)

    def test_framing_full_under_recipe_lock_false_stands_the_recipe_prompt_down(self):
        # The two declarations compose (issue #2390): `lock: false` already
        # stands the whole style layer down, so the subject's framing adds
        # only the recipe prompt's stand-down, and the record says exactly
        # that — no type style is claimed stood down twice.
        self.game.recipes["coin/art"] = dict(self.game.recipes["coin/art"], lock=False)
        c = compose(self.game, "coin", "art",
                    fields={"look": "Gold, worn edge.", "framing": "full"})
        self.assertEqual(c["prompt"], "Gold, worn edge.")
        self.assertEqual(c["scoped"], {"framing": "full", "stood_down": ["recipe prompt"]})

    POOL = [{"tag": "shiny", "from": "coin/gold", "name": "Gold", "rel": None},
            {"tag": "brave", "from": "hero/hero", "name": "Hero", "rel": "carried_by"},
            {"tag": "green", "from": "slime/green-slime", "name": "Green Slime", "rel": "carried_by"}]

    def test_tag_names_expand_from_the_pool(self):
        c = compose(self.game, "coin", "art", prompt="A coin. {tags}",
                    negative="none of {tags: carried_by}", tags_pool=self.POOL)
        self.assertIn("A coin. shiny, brave, green", c["prompt"])
        self.assertIn("none of brave, green", c["negative"])

    def test_tag_names_empty_pool_and_other_braces_left_alone(self):
        c = compose(self.game, "coin", "art", prompt="A {canvas_px} coin. {tags} {tags: carried_by}",
                    tags_pool=[])
        self.assertIn("A {canvas_px} coin.", c["prompt"])
        self.assertNotIn("{tags", c["prompt"])

    def test_tag_name_with_an_unknown_relation_is_refused(self):
        with self.assertRaisesRegex(ValueError, "no relation with that name"):
            compose(self.game, "coin", "art", prompt="A coin. {tags: worn_by}",
                    tags_pool=self.POOL, known_rels={"carried_by", "dropped_by"})

    def test_tag_names_without_a_pool_expand_to_nothing(self):
        c = compose(self.game, "coin", "art", prompt="A coin. {tags}")
        self.assertIn("A coin.", c["prompt"])
        self.assertNotIn("{tags}", c["prompt"])

    def test_caller_words_beyond_the_record_still_speak(self):
        # The fields dict is not always the record alone: a caller may add
        # its own words for this run under a key the step does not declare
        # (the studio's building-view runs add the view's `shows` text so),
        # and those are the caller's to speak. What the #1020 rule silences
        # is the record's own declared data fields — see the template
        # tests below for a choice stored as a string staying unspoken.
        c = compose(self.game, "coin", "art",
                    fields={"look": "Gold, worn edge.", "shows": "A vault under the mint."})
        self.assertIn("Gold, worn edge.", c["prompt"])
        self.assertIn("A vault under the mint.", c["prompt"])

    def test_undeclared_step_keeps_the_string_fallback(self):
        # A step no type declares (the review driver's synthetic step is
        # one) has no declared prose to read, so compose keeps the standing
        # fallback: every string field speaks.
        c = compose(self.game, "coin", "no-such-step", fields={"look": "Gold, worn edge."})
        self.assertIn("Gold, worn edge.", c["prompt"])


class Duplicated(Base):
    """Issue #2777: a composed packet's text can carry the same material
    twice inside one string, and until this check only a reader's eye
    caught it — Attempt 5's leg-1 packets all carried the same eight-term
    block twice in one negative, composed after #2574's entry-grain
    dedupe landed, so the accretion enters downstream of composition.
    The check reads a string on the same entry grammar and names what
    repeats: a term standing more than once, and a block of terms
    repeating as a block. It counts and names only — the packet's text
    is never judged, repaired or rewritten by it."""

    SPECIMEN = ("game sprite, icon, screenshot, text, letters, watermark, border, "
                "frame pixel art, game sprite, flat magenta background, icon, "
                "screenshot, text, letters, watermark, border, frame")

    def test_the_attempt_5_specimen_is_named(self):
        found = duplicated_entries(self.SPECIMEN)
        self.assertEqual(found["terms"],
                         [{"entry": entry, "count": 2} for entry in
                          ("game sprite", "icon", "screenshot", "text", "letters",
                           "watermark", "border")])
        self.assertEqual(found["blocks"],
                         [{"entries": ["icon", "screenshot", "text", "letters",
                                       "watermark", "border"], "count": 2}])

    def test_a_repeated_block_is_named_as_a_block(self):
        found = duplicated_entries("a, b, c, a, b, d")
        self.assertEqual(found["blocks"], [{"entries": ["a", "b"], "count": 2}])
        self.assertEqual([t["entry"] for t in found["terms"]], ["a", "b"])

    def test_matching_is_whole_entry_and_case_insensitive(self):
        self.assertEqual(duplicated_entries("Text, blurry, text, texture"),
                         {"terms": [{"entry": "Text", "count": 2}]})

    def test_a_clean_string_names_nothing(self):
        self.assertEqual(duplicated_entries("text, blurry, extra coins"), {})
        self.assertEqual(duplicated_entries(""), {})

    def test_a_composed_packet_carries_the_record(self):
        # The record stands on the packet the way cross_register stands:
        # the repeated material is named, the text itself untouched.
        c = compose(self.game, "coin", "art",
                    fields={"look": "Gold, shiny and bright, shiny and bright"})
        self.assertEqual(c["duplicated"],
                         {"prompt": {"terms": [{"entry": "shiny and bright", "count": 2}]}})
        self.assertIn("shiny and bright, shiny and bright", c["prompt"])

    def test_a_clean_composition_carries_no_duplicated_record(self):
        c = compose(self.game, "coin", "art", fields={"look": "Gold, worn edge."})
        self.assertNotIn("duplicated", c)


TEMPLATE = REPO / "depthdriver" / "templates" / "project"


class TemplateCompose(RootCase):
    """The shipped starter game, where the #1020 stress test landed: the
    npc animation step's packet, composed from the template's own types,
    style and recipes."""

    def setUp(self):
        self.root = fresh_game(TEMPLATE)
        cfg = self.root / "depthdriver.toml"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace("{name}", "Compose"),
                       encoding="utf-8")
        self.game = load_game(self.root)

    def test_animation_prompt_has_no_directions_enum_and_carries_the_recipe(self):
        # Before the fix this packet ended in a bare "1" — the animation
        # data's directions choice, spoken as prose — and carried no
        # recipe words at all: the step shipped without a recipe, so a
        # generator invented the scenery the portrait recipe refuses.
        c = compose(self.game, "npc", "animation",
                    fields={"clips": ["idle", "talk"], "directions": "1"})
        self.assertNotIn(" 1", c["prompt"])
        self.assertIn("standing in a neutral pose", c["prompt"])
        self.assertTrue(c["prompt"].endswith(
            "One subject, flat magenta background, even light, no border."))
        self.assertIn("scenery", c["negative"])

    def test_details_step_speaks_its_summary_not_its_role_choice(self):
        # The same leak on another step: details declares summary (long),
        # role (choice) and stationary (bool). Only the summary is prose.
        c = compose(self.game, "npc", "details",
                    fields={"summary": "A quiet guild clerk.", "role": "quest giver",
                            "stationary": True})
        self.assertIn("A quiet guild clerk.", c["prompt"])
        self.assertNotIn("quest giver", c["prompt"])

    def test_a_declared_prose_field_for_a_setting_is_spoken(self):
        # The character animation step declares a long field, "Prompt for
        # every clip", beside its directions choice: the prose field is
        # the spoken one, the choice stays data.
        c = compose(self.game, "character", "animation",
                    fields={"clips": ["idle"], "directions": "8",
                            "direction": "Idle sway, slow and calm."})
        self.assertIn("Idle sway, slow and calm.", c["prompt"])
        self.assertNotIn(" 8", c["prompt"])

    def test_portrait_packet_is_what_it_was(self):
        # The portrait step's defaults held in the stress test; its
        # packet is unchanged (its one field is a multi — never spoken).
        c = compose(self.game, "npc", "portrait", fields={"expressions": ["neutral"]})
        self.assertTrue(c["prompt"].endswith(
            "Head and shoulders of this person, facing forward. "
            "One subject, flat magenta background, even light, no border."))


class Plan(Base):
    def test_still_has_no_pictures_and_a_seed(self):
        p = R.plan(self.game, "still", type_id="coin", step="art", seed=7)
        self.assertEqual(p.workflow["id"], "klein-base-4b")
        self.assertFalse(W.by_class(p.api, "LoadImage"))
        # Wherever the graph family keeps them (a KSampler/DD:seed "seed", or Flux's
        # RandomNoise "noise_seed"; a "prompt" input, or CLIPTextEncode "text"), the
        # seed and the composed prompt landed. Klein has no encode "resolution" —
        # that was Qwen's alone.
        seed_in = W.by_title(p.api, "DD:seed")[1]["inputs"]
        self.assertEqual(next(seed_in[k] for k in ("seed", "noise_seed") if k in seed_in), 7)
        texts = [n["inputs"][k] for n in p.api.values() for k in ("prompt", "text")
                 if k in n["inputs"]]
        self.assertTrue(any("One coin, centered." in t for t in texts))

    def test_edit_takes_pictures_in_order(self):
        p = R.plan(self.game, "edit", type_id="coin", step="art", images=[Path("a.png"), Path("b.png")], seed=1)
        self.assertEqual([n["inputs"]["image"] for _i, n in W.by_class(p.api, "LoadImage")], ["a.png", "b.png"])
        self.assertEqual([x.name for x in p.uploads], ["a.png", "b.png"])

    def test_solo_prompt_stands_alone(self):
        # A task instruction about the given picture (the cutout completion) must
        # reach the model as written: the recipe's identity words would contradict
        # it, the way review's checklist and segment's part name already stand alone.
        ask = "Show only the lid of this coin, complete and whole."
        p = R.plan(self.game, "edit", type_id="coin", step="art", images=[Path("a.png")],
                   prompt=ask, seed=1, solo=True)
        self.assertEqual(p.composed["prompt"], ask)
        self.assertEqual(p.composed["negative"], "")
        self.assertEqual(p.composed["refs"], [])
        texts = [n["inputs"][k] for n in p.api.values() for k in ("prompt", "text")
                 if k in n["inputs"] and isinstance(n["inputs"][k], str)]
        self.assertIn(ask, texts)
        # Without solo, the same ask rides inside the composition as usual: the
        # style lock in front of it, not the ask alone.
        p2 = R.plan(self.game, "edit", type_id="coin", step="art", images=[Path("a.png")],
                    prompt=ask, seed=1)
        self.assertNotEqual(p2.composed["prompt"], ask)
        self.assertTrue(p2.composed["prompt"].endswith(ask))

    def test_inpaint_without_solo_keeps_the_lock(self):
        # Solo is the caller's declaration, not the kind's: a production
        # inpaint run whose ask is composed (not a complete instruction
        # standing on its own) does not pass it, so its ask rides inside
        # the composition as usual — the style lock in front of it. Only
        # the smoke case declares solo, in its definition (issue #624).
        ask = ("Fill the masked centre with the plain green background, matching "
               "the rest of the picture. Keep the red square exactly as it is, "
               "and add nothing new.")
        p = R.plan(self.game, "inpaint", type_id="coin", step="art",
                   workflow="proportion-fix", images=[Path("a.png")], mask=Path("m.png"),
                   prompt=ask, seed=1)
        self.assertNotEqual(p.composed["prompt"], ask)
        self.assertTrue(p.composed["prompt"].endswith(ask))
        self.assertTrue(p.composed["prompt"].startswith(self.game.style_for("coin")["prompt"]))

    def test_frames_without_solo_keeps_the_lock(self):
        # Solo is the caller's declaration, not the kind's: a production
        # frames run (the strip draw the flatanim path composes) does not
        # pass it, so its ask rides inside the composition as usual — the
        # style lock in front of it. Only the frames-2d smoke case
        # declares solo, in its definition (issue #627).
        ask = ("A standing figure facing the camera, full body, drawn as one "
               "horizontal strip of 4 animation frames of the same subject, "
               "side by side in order.")
        p = R.plan(self.game, "frames", type_id="coin", step="art",
                   workflow="frames-2d", images=[Path("a.png")], prompt=ask, seed=1)
        self.assertNotEqual(p.composed["prompt"], ask)
        self.assertTrue(p.composed["prompt"].endswith(ask))
        self.assertTrue(p.composed["prompt"].startswith(self.game.style_for("coin")["prompt"]))

    def test_solo_keeps_a_negative_the_caller_named(self):
        # A caller's own avoid list is part of its ask (the smoke repaint
        # edits carry theirs, written out beside their prompt), so solo
        # drops the lock's and recipe's negatives but not a named one.
        p = R.plan(self.game, "edit", type_id="coin", step="art", images=[Path("a.png")],
                   prompt="Change the blue circle to a yellow circle.",
                   negative="extra subject, collage", seed=1, solo=True)
        self.assertEqual(p.composed["prompt"], "Change the blue circle to a yellow circle.")
        self.assertEqual(p.composed["negative"], "extra subject, collage")

    def test_plan_expands_tag_names_from_the_subjects_pool(self):
        from depthdriver.core.store import Layout, Store
        from depthdriver.data import add_link, set_field

        recipe = self.root / "depthdriver/recipes/coin/art.yaml"
        recipe.write_text("schema: dd.recipe/1\nrole: isolated\n"
                          "prompt: \"One coin, centered. {tags} Worn by: {tags: carried_by}\"\n"
                          "negative: extra coins\nmodel: null\n", encoding="utf-8")
        game = load_game(self.root)
        store = Store(game, Layout.real(game))
        store.create("hero", "Hero", "hero")
        store.create("coin", "Gold", "gold")
        set_field(store, "coin", "gold", "tags", ["shiny"])
        set_field(store, "hero", "hero", "tags", ["brave"])
        add_link(store, "hero", "hero", "carries", "coin/gold")
        p = R.plan(game, "still", type_id="coin", step="art", subject="gold", seed=7, store=store)
        self.assertIn("One coin, centered. shiny, brave Worn by: brave", p.composed["prompt"])
        # No store: a type-level run has no pool, and the names expand to nothing.
        p = R.plan(game, "still", type_id="coin", step="art", seed=7)
        self.assertIn("One coin, centered. Worn by:", p.composed["prompt"])
        self.assertNotIn("{tags", p.composed["prompt"])

    def test_a_voiceless_picture_step_speaks_the_subjects_lore_description(self):
        # Issue #2391: the area overview step declares no field for the
        # place itself, and the place's description stands in the lore
        # facet no caller hands compose — so its packet composed with no
        # subject words at all, and three backdrops differed only by
        # seed. The floor: a picture run whose own words stand empty
        # speaks the subject's lore description as its own words.
        from depthdriver.core.store import Layout, Store
        from depthdriver.data import set_field

        store = Store(self.game, Layout.real(self.game))
        store.create("coin", "Gold", "gold")
        set_field(store, "coin", "gold", "lore.description",
                  "A gold coin struck with the creek valley's crest.")
        p = R.plan(self.game, "still", type_id="coin", step="art", subject="gold",
                   fields={}, seed=7, store=store)
        self.assertIn("A gold coin struck with the creek valley's crest.",
                      p.composed["prompt"])

    def test_a_step_with_its_own_words_composes_as_before(self):
        # The floor is a floor, not a rewrite: a step carrying its own
        # words gains nothing — the lore description does not ride
        # along beside them (issue #2391's statement).
        from depthdriver.core.store import Layout, Store
        from depthdriver.data import set_field

        store = Store(self.game, Layout.real(self.game))
        store.create("coin", "Gold", "gold")
        set_field(store, "coin", "gold", "lore.description",
                  "A gold coin struck with the creek valley's crest.")
        p = R.plan(self.game, "still", type_id="coin", step="art", subject="gold",
                   fields={"look": "One coin, centered on a plain field."},
                   seed=7, store=store)
        self.assertIn("One coin, centered on a plain field.", p.composed["prompt"])
        self.assertNotIn("creek valley's crest", p.composed["prompt"])

    def test_no_store_and_no_description_keep_the_silence(self):
        # No store, no subject record to read; a subject with no
        # description written has nothing to speak. Both compose
        # exactly as before the floor (issue #2391).
        from depthdriver.core.store import Layout, Store

        p = R.plan(self.game, "still", type_id="coin", step="art", subject="gold",
                   fields={}, seed=7)
        self.assertNotIn("lore.description", p.composed["prompt"])
        store = Store(self.game, Layout.real(self.game))
        store.create("coin", "Gold", "gold")
        p = R.plan(self.game, "still", type_id="coin", step="art", subject="gold",
                   fields={}, seed=7, store=store)
        self.assertIn("One coin, centered.", p.composed["prompt"])

    def test_missing_workflow_is_not_set_up_yet(self):
        # Every shipped workflow is saved now, so the not-saved refusal is exercised
        # with the shared workflows folder pointed at an empty one: a workflow whose
        # file is not on disk is not set up yet, and the plan refuses before queueing.
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(R, "shared", lambda name: Path(tmp)):
                with self.assertRaisesRegex(R.RunError, "not set up yet"):
                    R.plan(self.game, "video", type_id="coin", step="art")

    def test_explicit_workflow_and_mesh(self):
        p = R.plan(self.game, "refine", type_id="coin", step="art", images=[Path("s.png")], mesh=Path("m.glb"),
                   workflow="hi3d-int8", passes=("512",), seed=3)
        self.assertEqual(W.by_title(p.api, "DD:mesh")[1]["inputs"]["model_file"], "m.glb")
        self.assertEqual(len(W.by_class(p.api, "Hi3DRefineStage")), 1)

    def test_protected_subject_refuses(self):
        self.game.config.setdefault("protect", []).append({"subject": "locked", "actions": ["edit"]})
        with self.assertRaisesRegex(R.RunError, "protected"):
            R.plan(self.game, "edit", type_id="coin", step="art", subject="locked")

    def test_audio_seconds(self):
        p = R.plan(self.game, "audio", type_id="coin", step="art", seconds=1.5, seed=2)
        secs = [n["inputs"].get("seconds") or n["inputs"].get("seconds_total") for n in p.api.values()
                if "seconds" in n["inputs"] or "seconds_total" in n["inputs"]]
        self.assertEqual(secs, [1.5, 1.5])
        # The length that reached the workflow is recorded in `used`, so a
        # run's recorded request carries its duration (#610: an audio run
        # with no recorded seconds was how a cue stretched to the graph's
        # saved default went unseen).
        self.assertEqual(p.used.get("seconds"), 1.5)

    def test_audio_ask_travels_alone(self):
        # A sound's description is the whole ask: the style lock and the subject's
        # look are picture words, so neither they nor the lock's avoid-list reach
        # the sound model (the review ask travels alone the same way).
        p = R.plan(self.game, "audio", type_id="coin", step="art",
                   adjust="A short wooden door creak, then a soft thud.", seed=2)
        self.assertEqual(p.composed["prompt"], "A short wooden door creak, then a soft thud.")
        self.assertEqual(p.composed["negative"], "")
        texts = [n["inputs"].get("text") for n in p.api.values() if n["class_type"] == "CLIPTextEncode"]
        self.assertIn("A short wooden door creak, then a soft thud.", texts)

    def test_settings_reach_a_still_workflow(self):
        p = R.plan(self.game, "still", type_id="coin", step="art",
                   settings={"seed": 11, "steps": 9, "strength": 0.5, "width": 96, "height": 96})
        # Klein's Flux graph keeps the seed on RandomNoise and the steps on the
        # scheduler; wherever they live, the settings landed.
        inputs = [n["inputs"] for n in p.api.values()]
        seed = next(i[k] for i in inputs for k in ("seed", "noise_seed") if k in i)
        steps = next(i["steps"] for i in inputs if "steps" in i)
        self.assertEqual((seed, steps), (11, 9))
        # A still run denoises from an empty latent, so it takes no strength:
        # no denoise input anywhere, and strength is not recorded as used.
        self.assertFalse(any("denoise" in i for i in inputs))
        self.assertNotIn("strength", p.used)
        # The run size reaches the graph (the latent and the scheduler both carry it).
        self.assertIn((96, 96), [(i["width"], i["height"]) for i in inputs
                                 if "width" in i and "height" in i])

    def test_settings_strength_reaches_an_edit_workflow(self):
        # Pinned to a workflow that takes a strength: the default edit (Klein) is a
        # reference-latent graph with no denoise input, so strength has nowhere to go.
        p = R.plan(self.game, "edit", type_id="coin", step="art", images=[Path("a.png")], seed=1,
                   workflow="sdxl-edit", settings={"steps": 5, "strength": 0.6})
        sampler = W.by_class(p.api, "KSampler")[0][1]
        self.assertEqual((sampler["inputs"]["steps"], sampler["inputs"]["denoise"]), (5, 0.6))

    def test_settings_denoise_reaches_the_img2img_guide_redraw(self):
        # Issue #1308: denoise is a declared setting in its own right,
        # and the img2img guide-redraw's sampler takes it as
        # DD:denoise — the sampler starts from the guide's own
        # encode, not an empty latent.
        p = R.plan(self.game, "frames", type_id="coin", step="art", images=[Path("a.png")], seed=1,
                   workflow="guide-redraw-img2img", prompt="A figure.",
                   settings={"denoise": 0.65})
        sampler = W.by_class(p.api, "KSampler")[0][1]
        self.assertEqual(sampler["inputs"]["denoise"], 0.65)
        self.assertEqual(p.used["denoise"], 0.65)
        self.assertEqual(len(W.by_class(p.api, "VAEEncode")), 1)
        self.assertFalse(W.by_class(p.api, "EmptySD3LatentImage"))

    def test_settings_denoise_is_dropped_by_the_shipped_guide_redraw(self):
        # The shipped guide-redraw takes no DD:denoise: the setting
        # is dropped, never faked — the sampler keeps its saved 1.0
        # and denoise is not recorded as used.
        p = R.plan(self.game, "frames", type_id="coin", step="art", images=[Path("a.png")], seed=1,
                   workflow="guide-redraw", prompt="A figure.",
                   settings={"denoise": 0.65})
        sampler = W.by_class(p.api, "KSampler")[0][1]
        self.assertEqual(sampler["inputs"]["denoise"], 1.0)
        self.assertNotIn("denoise", p.used)

    def test_settings_width_height_override_size_per_side(self):
        p = R.plan(self.game, "tile", type_id="coin", step="art", workflow="tile-seamless",
                   size=(64, 64), settings={"width": 96})
        scale = W.by_title(p.api, "Scale")[1]["inputs"]
        self.assertEqual((scale["width"], scale["height"]), (96, 64))
        p = R.plan(self.game, "tile", type_id="coin", step="art", workflow="tile-seamless",
                   settings={"width": 96, "height": 48})
        scale = W.by_title(p.api, "Scale")[1]["inputs"]
        self.assertEqual((scale["width"], scale["height"]), (96, 48))

    def test_settings_seed_overrides_the_random_seed(self):
        def seed_of(api):
            inputs = W.by_title(api, "DD:seed")[1]["inputs"]
            return next(inputs[k] for k in ("seed", "noise_seed") if k in inputs)

        a = R.plan(self.game, "still", type_id="coin", step="art", settings={"seed": 42})
        b = R.plan(self.game, "still", type_id="coin", step="art", settings={"seed": 42})
        self.assertEqual(seed_of(a.api), 42)
        self.assertEqual(seed_of(b.api), 42)
        explicit = R.plan(self.game, "still", type_id="coin", step="art", seed=7, settings={"seed": 42})
        self.assertEqual(seed_of(explicit.api), 7)

    def test_plan_records_the_settings_it_actually_used(self):
        p = R.plan(self.game, "still", type_id="coin", step="art",
                   settings={"seed": 11, "steps": 9, "strength": 0.5, "width": 96, "height": 96})
        # The still workflow takes a seed, steps and a size, but no strength: only what reached it
        # is recorded — and since issue #2745 the lock's LoRA reaches the Klein still too.
        self.assertEqual(p.used, {"seed": 11, "steps": 9, "width": 96, "height": 96,
                                  "lora": "tiny-test-style.safetensors", "lora_strength": 0.7})
        e = R.plan(self.game, "edit", type_id="coin", step="art", images=[Path("a.png")], seed=1,
                   workflow="sdxl-edit", settings={"steps": 5, "strength": 0.6})
        self.assertEqual(e.used, {"seed": 1, "steps": 5, "strength": 0.6})

    def test_plan_records_a_rolled_seed(self):
        a = R.plan(self.game, "still", type_id="coin", step="art")
        b = R.plan(self.game, "still", type_id="coin", step="art")
        self.assertIsInstance(a.used["seed"], int)
        self.assertIsInstance(b.used["seed"], int)
        self.assertNotEqual(a.used["seed"], b.used["seed"])

    def test_lock_lora_reaches_a_workflow_that_takes_one(self):
        p = R.plan(self.game, "edit", type_id="coin", step="art", images=[Path("a.png")], seed=1,
                   workflow="krea2-turbo-edit")
        node = W.by_class(p.api, "LoraLoaderModelOnly")[0][1]
        self.assertEqual(node["inputs"]["lora_name"], "tiny-test-style.safetensors")
        self.assertEqual(node["inputs"]["strength_model"], 0.7)
        self.assertEqual(p.used["lora"], "tiny-test-style.safetensors")
        self.assertEqual(p.used["lora_strength"], 0.7)

    def test_lock_lora_is_dropped_by_a_workflow_that_takes_none(self):
        p = R.plan(self.game, "still", type_id="coin", step="art", workflow="qwen-int8", seed=1)
        self.assertFalse(W.by_class(p.api, "LoraLoaderModelOnly"))
        self.assertNotIn("lora", p.used)

    def test_lock_lora_reaches_klein(self):
        # Issue #2745: the Klein still takes DD:lora — the lock's LoRA
        # reaches its loader, between the model loader and the guider.
        # The loader takes the name and strength as its own settings
        # (DD:lora, DD:lora_strength in its dd_inputs), the
        # krea2-turbo-edit form: lora_name takes the server's file-list
        # type, so the value stands as a set value on the node — a
        # STRING link feeding it is refused by the server whole
        # (issue #2751).
        p = R.plan(self.game, "still", type_id="coin", step="art", seed=1)
        self.assertEqual(p.workflow["id"], "klein-base-4b")
        loader_id, loader = W.by_class(p.api, "LoraLoaderModelOnly")[0]
        self.assertEqual(loader["inputs"]["model"], ["1", 0])
        self.assertEqual(loader["inputs"]["lora_name"], "tiny-test-style.safetensors")
        self.assertEqual(loader["inputs"]["strength_model"], 0.7)
        guider = W.by_class(p.api, "CFGGuider")[0][1]
        self.assertEqual(guider["inputs"]["model"], [loader_id, 0])
        self.assertEqual(p.used["lora"], "tiny-test-style.safetensors")
        self.assertEqual(p.used["lora_strength"], 0.7)
        self.assertEqual(p.sent["lora"], "tiny-test-style.safetensors")

    def test_no_lock_splices_kleins_loader_out(self):
        # The saved default is no LoRA: the loader's name stands empty,
        # so the fill splices the loader out and the model passes
        # through — the graph that stood before the slot (issue #2751:
        # an empty name stands in no file list the server holds, and a
        # loader left standing on one refuses the whole prompt).
        self.game.config["style"] = {k: v for k, v in self.game.config["style"].items() if k != "loras"}
        p = R.plan(self.game, "still", type_id="coin", step="art", seed=1)
        self.assertFalse(W.by_class(p.api, "LoraLoaderModelOnly"))
        guider = W.by_class(p.api, "CFGGuider")[0][1]
        self.assertEqual(guider["inputs"]["model"], ["1", 0])
        self.assertNotIn("lora", p.used)
        self.assertNotIn("lora", p.sent)

    def test_subject_lora_reaches_klein(self):
        # The acceptance's shape (issues #1013, #2745): a subject with a
        # registered LoRA plans a Klein still whose sent values show it,
        # the subject's entry heading the lock's.
        from depthdriver.core.store import Layout, Store

        store = Store(self.game, Layout.real(self.game))
        store.create("coin", "Gold", "gold")
        doc = store.load("gold")
        doc["lora"] = {"name": "gold-lora.safetensors", "strength": 1.0, "trigger": "gold"}
        store.save(doc, propagate=False)
        p = R.plan(self.game, "still", type_id="coin", step="art", subject="gold",
                   seed=7, store=store)
        loader = W.by_class(p.api, "LoraLoaderModelOnly")[0][1]
        self.assertEqual(loader["inputs"]["lora_name"], "gold-lora.safetensors")
        self.assertEqual(loader["inputs"]["strength_model"], 1.0)
        self.assertEqual(p.used["lora"], "gold-lora.safetensors")
        self.assertEqual(p.sent["lora"], "gold-lora.safetensors")
        self.assertEqual(p.sent["lora_strength"], 1.0)

    def test_no_lock_leaves_the_workflow_default(self):
        self.game.config["style"] = {k: v for k, v in self.game.config["style"].items() if k != "loras"}
        p = R.plan(self.game, "edit", type_id="coin", step="art", images=[Path("a.png")], seed=1,
                   workflow="krea2-turbo-edit")
        node = W.by_class(p.api, "LoraLoaderModelOnly")[0][1]
        self.assertEqual(node["inputs"]["lora_name"], "krea2_style_reference.safetensors")
        self.assertEqual(node["inputs"]["strength_model"], 1.0)
        self.assertNotIn("lora", p.used)

    def test_only_the_first_lock_lora_reaches(self):
        self.game.config["style"]["loras"] = [{"name": "first.safetensors", "strength": 0.3},
                                              {"name": "second.safetensors", "strength": 0.9}]
        p = R.plan(self.game, "edit", type_id="coin", step="art", images=[Path("a.png")], seed=1,
                   workflow="krea2-turbo-edit")
        # The used record carries width/height too: no size was asked
        # for, so the run went at Krea's native pool (#667) and the
        # record says so.
        self.assertEqual(p.used, {"seed": 1, "lora": "first.safetensors", "lora_strength": 0.3,
                                  "width": 1024, "height": 1024})

    def test_too_many_pictures_is_plain_words(self):
        # klein-base-4b was a pure text-to-picture graph when this test
        # was written, so one picture was already too many. The
        # multi-reference rewiring gave it three picture slots: one
        # picture plans fine now, and the plain-words refusal stands at
        # one past the slots instead.
        p = R.plan(self.game, "multi-ref-still", type_id="coin", step="art", images=[Path("a.png")],
                   workflow="klein-base-4b", seed=1)
        self.assertEqual([u.name for u in p.uploads], ["a.png"])
        with self.assertRaisesRegex(R.RunError, "takes 3 picture"):
            R.plan(self.game, "multi-ref-still", type_id="coin", step="art",
                   images=[Path(n) for n in ("a.png", "b.png", "c.png", "d.png")],
                   workflow="klein-base-4b", seed=1)

    def test_mask_is_accepted_but_not_uploaded_without_a_mask_slot(self):
        p = R.plan(self.game, "still", type_id="coin", step="art", mask=Path("m.png"), seed=1)
        self.assertEqual(p.uploads, [])

    def test_wang_tile_plan_fills_both_materials_and_the_mask(self):
        p = R.plan(self.game, "wang-tile", type_id="coin", step="art", workflow="wang-masked-edit",
                   images=[Path("grass.png"), Path("stone.png")], mask=Path("mask-03.png"), seed=7,
                   adjust="Where the mask is white the material is stone.")
        self.assertEqual(p.workflow["id"], "wang-masked-edit")
        self.assertEqual([u.name for u in p.uploads], ["grass.png", "stone.png", "mask-03.png"])
        loaders = {n["inputs"]["image"] for _nid, n in W.by_class(p.api, "LoadImage")}
        self.assertEqual(loaders, {"grass.png", "stone.png"})
        mask_loader = W.by_class(p.api, "LoadImageMask")[0][1]
        self.assertEqual(mask_loader["inputs"]["image"], "mask-03.png")
        self.assertEqual(len(W.by_class(p.api, "SetLatentNoiseMask")), 1)
        prompt = W.by_title(p.api, "DD:prompt")[1]["inputs"]["prompt"]
        self.assertIn("stone", prompt)

    def test_wang_mask_holds_in_the_filled_graph(self):
        """#608: the noise mask must sit on a latent that holds the placed
        materials — the Qwen encoder's own latent is empty, so a mask on it
        held nothing and the sampler redrew the whole tile. The filled graph
        VAE-encodes the two materials composited through the mask, samples
        that at the saved 0.8, and composites the decode back over the first
        material through the same mask before saving."""
        p = R.plan(self.game, "wang-tile", type_id="coin", step="art", workflow="wang-masked-edit",
                   images=[Path("grass.png"), Path("stone.png")], mask=Path("mask-03.png"), seed=7)
        api = p.api
        noise_mask = W.by_class(api, "SetLatentNoiseMask")[0][1]
        encode_id = noise_mask["inputs"]["samples"][0]
        encode = api[encode_id]
        self.assertEqual(encode["class_type"], "VAEEncode")
        placed_id = encode["inputs"]["pixels"][0]
        placed = api[placed_id]
        self.assertEqual(placed["class_type"], "ImageCompositeMasked")
        by_image = {n["inputs"]["image"]: nid for nid, n in W.by_class(api, "LoadImage")}
        self.assertEqual(placed["inputs"]["destination"], [by_image["grass.png"], 0])
        self.assertEqual(placed["inputs"]["source"], [by_image["stone.png"], 0])
        mask_id = W.by_class(api, "LoadImageMask")[0][0]
        self.assertEqual(placed["inputs"]["mask"], [mask_id, 0])
        self.assertEqual(noise_mask["inputs"]["mask"], [mask_id, 0])
        sampler = W.by_class(api, "KSampler")[0][1]
        self.assertEqual(sampler["inputs"]["denoise"], 0.8)
        save = W.by_class(api, "SaveImage")[0][1]
        final = api[save["inputs"]["images"][0]]
        self.assertEqual(final["class_type"], "ImageCompositeMasked")
        self.assertEqual(final["inputs"]["destination"], [by_image["grass.png"], 0])
        decode_id = W.by_class(api, "VAEDecode")[0][0]
        self.assertEqual(final["inputs"]["source"], [decode_id, 0])
        self.assertEqual(final["inputs"]["mask"], [mask_id, 0])

    def test_proportion_fix_mask_holds_in_the_filled_graph(self):
        """#608, the inpaint sibling: the noise mask sits on the VAE encoding
        of the source picture (not the Qwen encoder's empty latent), and the
        save reads the decode composited back over the source through the
        mask, so unmasked pixels reach the saved picture unchanged.

        Round 2: the encoding is NOT of the raw source. Live proof showed
        this Qwen path preserves whatever latent it is fed in the masked
        region even at denoise 1.0, so the covered content survived the
        fill (~2% changed). The graph therefore erases the covered region
        to flat neutral grey BEFORE the encode — a solid EmptyImage at the
        source's own size composited in through the same mask — so the
        sampler latent carries no covered content to preserve (the
        coordinator's flat-fill probe replaced 92% of the covered content,
        against ~1% for the untouched-source latent).

        Round 3: the pre-fill alone was not enough either — live proof of
        round 2 replaced only 9.1% of the covered content. The covered
        content is anchored twice: once in the fed latent, and again in
        the positive encode's reference image, and with that reference
        present the model reconstructs the covered region instead of
        changing it. The positive encode therefore takes NO reference
        image: the picture still reaches the sampler through its
        pre-filled latent, so the encode's second, semantic copy is the
        one that goes away (probe D — pre-fill plus reference dropped —
        replaced 91.7%, over the 90% bar)."""
        p = R.plan(self.game, "inpaint", type_id="coin", step="art", workflow="proportion-fix",
                   images=[Path("card.png")], mask=Path("mask.png"), seed=7,
                   prompt="Fill the masked centre with the plain green background.")
        api = p.api
        noise_mask = W.by_class(api, "SetLatentNoiseMask")[0][1]
        encode = api[noise_mask["inputs"]["samples"][0]]
        self.assertEqual(encode["class_type"], "VAEEncode")
        image_id = W.by_title(api, "DD:image")[0]
        mask_id = W.by_class(api, "LoadImageMask")[0][0]
        # The encode is fed by the pre-fill composite, never the raw source.
        prefill_id, prefill = W.by_title(api, "Erase the covered content before encoding")
        self.assertEqual(encode["inputs"]["pixels"], [prefill_id, 0])
        self.assertEqual(prefill["class_type"], "ImageCompositeMasked")
        self.assertEqual(prefill["inputs"]["destination"], [image_id, 0])
        self.assertEqual(prefill["inputs"]["mask"], [mask_id, 0])
        # The fill it composites in is a flat neutral grey at the source's
        # own size: an EmptyImage (0x808080) sized by GetImageSize(DD:image).
        fill = api[prefill["inputs"]["source"][0]]
        self.assertEqual(fill["class_type"], "EmptyImage")
        self.assertEqual(fill["inputs"]["color"], 0x808080)
        self.assertEqual(fill["inputs"]["batch_size"], 1)
        size_id = fill["inputs"]["width"][0]
        self.assertEqual(api[size_id]["class_type"], "GetImageSize")
        self.assertEqual(api[size_id]["inputs"]["image"], [image_id, 0])
        self.assertEqual(fill["inputs"]["width"], [size_id, 0])
        self.assertEqual(fill["inputs"]["height"], [size_id, 1])
        self.assertEqual(noise_mask["inputs"]["mask"], [mask_id, 0])
        # Round 3: the positive encode (DD:prompt, the sampler's positive)
        # carries no image input at all — in particular no images.image_1
        # linked from the DD:image loader. The latent path above still
        # starts from that same image (through the pre-fill composite), so
        # the picture reaches the sampler only through its latent.
        sampler = W.by_class(api, "KSampler")[0][1]
        positive_id, positive = W.by_title(api, "DD:prompt")
        self.assertEqual(sampler["inputs"]["positive"], [positive_id, 0])
        self.assertEqual(positive["class_type"], "TextEncodeQwenImage21")
        self.assertFalse([k for k in positive["inputs"] if k.startswith("images.")],
                         f"positive encode still takes a reference image: {positive['inputs']}")
        self.assertNotIn([image_id, 0], list(positive["inputs"].values()))
        # Denoise stays at the saved 1.0 — the anchoring was the latent's
        # content, not the strength.
        self.assertEqual(sampler["inputs"]["denoise"], 1.0)
        # Exactly two composites: the pre-fill and the decode-side one.
        self.assertEqual(len(W.by_class(api, "ImageCompositeMasked")), 2)
        save = W.by_class(api, "SaveImage")[0][1]
        final = api[save["inputs"]["images"][0]]
        self.assertEqual(final["class_type"], "ImageCompositeMasked")
        self.assertEqual(final["inputs"]["destination"], [image_id, 0])
        decode_id = W.by_class(api, "VAEDecode")[0][0]
        self.assertEqual(final["inputs"]["source"], [decode_id, 0])
        self.assertEqual(final["inputs"]["mask"], [mask_id, 0])

    def test_unmasked_qwen_edit_keeps_the_encoder_latent(self):
        """The masked-edit fix stays in its family: the unmasked Qwen edit
        graph still samples the encoder's latent directly, with no VAE
        encode, no noise mask and no composite."""
        p = R.plan(self.game, "edit", type_id="coin", step="art", workflow="qwen-int8-edit",
                   images=[Path("card.png")], seed=7)
        self.assertFalse(W.by_class(p.api, "SetLatentNoiseMask"))
        self.assertFalse(W.by_class(p.api, "VAEEncode"))
        self.assertFalse(W.by_class(p.api, "ImageCompositeMasked"))
        sampler = W.by_class(p.api, "KSampler")[0][1]
        latent_from = p.api[sampler["inputs"]["latent_image"][0]]
        self.assertEqual(latent_from["class_type"], "TextEncodeQwenImage21")

    def test_unknown_setting_is_plain_words(self):
        with self.assertRaisesRegex(R.RunError, "unknown setting cfg"):
            R.plan(self.game, "still", type_id="coin", step="art", settings={"cfg": 7})

    def test_cli_dry_run(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = main(["run", "still", "--game", str(self.root), "--type", "coin", "--step", "art", "--seed", "4",
                       "--set", "DD:seed.steps=8", "--dry-run"])
        self.assertEqual(rc, 0)
        doc = json.loads(out.getvalue())
        # The --set landed on the seed node's steps widget, wherever the graph
        # family keeps the seed (KSampler "seed", or Flux's RandomNoise "noise_seed").
        seed_node = next(n for n in doc["api"].values()
                         if n["inputs"].get("seed") == 4 or n["inputs"].get("noise_seed") == 4)
        self.assertEqual(seed_node["inputs"]["steps"], 8)

    def test_cli_dry_run_steps_and_strength(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = main(["run", "edit", "--game", str(self.root), "--type", "coin", "--step", "art",
                       "--image", "a.png", "--seed", "1", "--steps", "9", "--strength", "0.6",
                       "--workflow", "sdxl-edit", "--dry-run"])
        self.assertEqual(rc, 0)
        doc = json.loads(out.getvalue())
        sampler = [n for n in doc["api"].values() if n["class_type"] == "KSampler"][0]
        self.assertEqual((sampler["inputs"]["steps"], sampler["inputs"]["denoise"]), (9, 0.6))


class SentProof(Base):
    """The plan proves its fill: `sent` is read back out of the filled workflow,
    and a fill that does not hold the prepared values refuses the run."""

    def test_plan_records_what_was_sent(self):
        p = R.plan(self.game, "still", type_id="coin", step="art", seed=7)
        self.assertEqual(p.sent["prompt"], p.composed["prompt"])
        self.assertEqual(p.sent["negative"], p.composed["negative"])
        self.assertEqual(p.sent["seed"], 7)
        self.assertEqual(p.sent["save"], "dd/coin-art")

    def _doctored_workflows(self, doctor) -> Path:
        """A workflows folder holding one doctored copy of the still workflow's file."""
        from depthdriver import shared as shared_mod

        w = R.choose(self.game, "still")
        doc = json.loads((shared_mod("workflows") / w["file"]).read_text(encoding="utf-8"))
        doctor(doc)
        tmp = Path(tempfile.mkdtemp())
        out = tmp / w["file"]
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(doc), encoding="utf-8")
        return tmp

    def test_a_fill_that_silently_replaces_the_prompt_fails(self):
        # The planted defect: a fill that hands the model the workflow's own
        # words instead of the ones the run prepared — the guide-redraw shape.
        real = W.to_api

        def tampered(ui, values=None, **kw):
            api = real(ui, values, **kw)
            for node in api.values():
                for key, value in list(node["inputs"].items()):
                    if isinstance(value, str) and values and value == values.get("prompt"):
                        node["inputs"][key] = "front view, flat magenta background"
            return api

        from unittest import mock

        with mock.patch.object(W, "to_api", tampered):
            with self.assertRaisesRegex(R.RunError, "DD:prompt reached the model changed"):
                R.plan(self.game, "still", type_id="coin", step="art", seed=7)

    def test_a_prompt_node_switched_off_in_the_file_fails(self):
        def mute(doc):
            for node in doc["nodes"]:
                if "DD:prompt" in ((node.get("properties") or {}).get("dd_inputs") or {}):
                    node["mode"] = 2

        from unittest import mock

        tmp = self._doctored_workflows(mute)
        with mock.patch.object(R, "shared", lambda name: tmp):
            with self.assertRaisesRegex(R.RunError, "DD:prompt never reached the model"):
                R.plan(self.game, "still", type_id="coin", step="art", seed=7)

    def test_a_workflow_that_takes_no_prompt_refuses(self):
        def unclaim(doc):
            for node in doc["nodes"]:
                props = node.get("properties") or {}
                if "DD:prompt" in (props.get("dd_inputs") or {}):
                    del props["dd_inputs"]["DD:prompt"]

        from unittest import mock

        tmp = self._doctored_workflows(unclaim)
        with mock.patch.object(R, "shared", lambda name: tmp):
            with self.assertRaisesRegex(R.RunError, "cannot take this run's prompt"):
                R.plan(self.game, "still", type_id="coin", step="art", seed=7)


class SizeWarning(Base):
    def test_sdxl_at_a_quarter_of_its_pool_warns_and_still_runs_at_that_size(self):
        p = R.plan(self.game, "still", type_id="coin", step="art", workflow="sdxl",
                   size=(512, 512), seed=1)
        self.assertEqual(len(p.warnings), 1)
        self.assertIn("1024x1024", p.warnings[0])
        self.assertIn("512x512", p.warnings[0])
        latent = W.by_class(p.api, "EmptyLatentImage")[0][1]["inputs"]
        self.assertEqual((latent["width"], latent["height"]), (512, 512))  # warned, not blocked

    def test_sdxl_at_768_is_over_half_the_pool_and_silent(self):
        p = R.plan(self.game, "still", type_id="coin", step="art", workflow="sdxl",
                   size=(768, 768), seed=1)
        self.assertEqual(p.warnings, [])

    def test_exactly_half_the_pool_is_silent_and_just_under_warns(self):
        half = R.plan(self.game, "still", type_id="coin", step="art", workflow="sdxl",
                      size=(1024, 512), seed=1)
        self.assertEqual(half.warnings, [])
        under = R.plan(self.game, "still", type_id="coin", step="art", workflow="sdxl",
                       size=(1024, 511), seed=1)
        self.assertEqual(len(under.warnings), 1)

    def test_a_settings_size_warns_too(self):
        p = R.plan(self.game, "still", type_id="coin", step="art", workflow="sdxl",
                   settings={"width": 512, "height": 512}, seed=1)
        self.assertEqual(len(p.warnings), 1)

    def test_sd15_at_its_home_size_is_silent_and_below_it_warns(self):
        home = R.plan(self.game, "still", type_id="coin", step="art", workflow="sd15",
                      size=(512, 512), seed=1)
        self.assertEqual(home.warnings, [])
        below = R.plan(self.game, "still", type_id="coin", step="art", workflow="sd15",
                       size=(256, 256), seed=1)
        self.assertEqual(len(below.warnings), 1)
        self.assertIn("512x512", below.warnings[0])

    def test_a_model_with_no_recorded_pool_never_warns(self):
        # tile-seamless records no pool, so even a small asked size
        # has nothing to be far below (zimage-turbo served here until
        # #667 recorded its pool).
        p = R.plan(self.game, "tile", type_id="coin", step="art", workflow="tile-seamless",
                   size=(128, 128), seed=1)
        self.assertEqual((p.used["width"], p.used["height"]), (128, 128))  # the size did reach it
        self.assertEqual(p.warnings, [])

    def test_no_size_requested_is_silent(self):
        p = R.plan(self.game, "still", type_id="coin", step="art", workflow="sdxl", seed=1)
        self.assertEqual(p.warnings, [])

    def test_a_size_the_workflow_does_not_take_is_dropped_not_warned_about(self):
        p = R.plan(self.game, "edit", type_id="coin", step="art", workflow="sdxl-edit",
                   images=[Path("a.png")], size=(512, 512), seed=1)
        self.assertEqual(p.warnings, [])

    def test_one_sided_size_has_no_total_to_compare(self):
        self.assertIsNone(R.size_warning({"label": "X", "native_px": 1024}, {"width": 128}))
        self.assertIsNone(R.size_warning({"label": "X"}, {"width": 128, "height": 128}))

    def test_cli_dry_run_shows_the_warning_and_keeps_its_json_clean(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = main(["run", "still", "--game", str(self.root), "--type", "coin", "--step", "art",
                       "--workflow", "sdxl", "--size", "512x512", "--seed", "4", "--dry-run"])
        self.assertEqual(rc, 0)
        json.loads(out.getvalue())  # stdout is still the filled prompt alone
        self.assertIn("1024x1024", err.getvalue())
        self.assertIn("512x512", err.getvalue())


class DefaultSize(Base):
    """Issue #616: no size asked for must mean the model's native pool, not
    the workflow file's saved placeholder latent. The generate action asks
    for no size; on Klein (saved latent 256x256, pool 1024) that drew a
    blank biome material, twice, while Klein's sized workflow case painted."""

    def test_klein_with_no_size_asked_runs_at_its_native_pool(self):
        p = R.plan(self.game, "still", type_id="coin", step="art", workflow="klein-base-4b", seed=1)
        self.assertEqual((p.used["width"], p.used["height"]), (1024, 1024))
        latent = W.by_class(p.api, "EmptyFlux2LatentImage")[0][1]["inputs"]
        self.assertEqual((latent["width"], latent["height"]), (1024, 1024))
        self.assertEqual(p.warnings, [])

    def test_klein_edit_with_no_size_asked_runs_at_its_native_pool(self):
        p = R.plan(self.game, "edit", type_id="coin", step="art", workflow="klein-base-4b-edit",
                   images=[Path("a.png")], seed=1)
        self.assertEqual((p.used["width"], p.used["height"]), (1024, 1024))

    def test_an_asked_for_small_size_still_runs_small_and_now_warns_on_klein(self):
        # Warn-don't-block stands for an explicit ask; recording Klein's pool
        # is what makes the warning able to fire for it at all.
        p = R.plan(self.game, "still", type_id="coin", step="art", workflow="klein-base-4b",
                   size=(256, 256), seed=1)
        self.assertEqual((p.used["width"], p.used["height"]), (256, 256))
        self.assertEqual(len(p.warnings), 1)
        self.assertIn("1024x1024", p.warnings[0])

    def test_a_model_with_no_recorded_pool_keeps_its_saved_size(self):
        # tile-seamless records no pool (its size is the caller's tile
        # size, declared per run), so no default engages for it.
        p = R.plan(self.game, "tile", type_id="coin", step="art", workflow="tile-seamless", seed=1)
        self.assertNotIn("width", p.used)
        self.assertNotIn("height", p.used)
        self.assertEqual(p.warnings, [])

    def test_a_one_sided_settings_size_is_not_completed_by_the_default(self):
        p = R.plan(self.game, "still", type_id="coin", step="art", workflow="klein-base-4b",
                   settings={"width": 512}, seed=1)
        self.assertEqual(p.used["width"], 512)
        self.assertNotIn("height", p.used)


class EditPictureSize(Base):
    """Issue #694: an edit run with no size asked for takes its size from
    the picture it was given — the run redraws that picture, so the pool
    default resampled the result away from what was edited (a 256x256
    card came back at 512x512). A size asked for still wins, and the
    picture's size draws no pool warning: it was not asked for, it was
    given.

    The zimage-turbo-edit row's form of that rule changed with issue
    #2763's adoption of Qwen-Image-Edit-2511: the row declares no size
    inputs at all, so the plan fills no width or height for it — the
    picture's size governs inside the graph, where the
    FluxKontextImageScale output is both the encoders' reference and
    the VAEEncode the sampler's latent comes from. The protection
    stands in that form: no pool, no placeholder and no asked size can
    resample the edit away from its picture, because no size reaches
    the graph from outside it. The grain-floor test the latent form
    carried retired with the latent derivation it pinned — the scale
    node's sizing is the model's own, not the plan's."""

    def _picture(self, size: tuple[int, int]) -> Path:
        path = self.root / f"given-{size[0]}x{size[1]}.png"
        Image.new("RGB", size, (24, 120, 60)).save(path)
        return path

    def test_zimage_edit_with_no_size_asked_takes_its_pictures_size(self):
        # The adopted form (issue #2763, see the class note): the plan
        # fills no size for this row — its graph takes the picture's
        # size itself, the scaled picture feeding the sampler's latent.
        given = self._picture((512, 256))
        p = R.plan(self.game, "edit", type_id="coin", step="art", workflow="zimage-turbo-edit",
                   images=[given], seed=1)
        self.assertNotIn("width", p.used)
        self.assertNotIn("height", p.used)
        load_id = W.by_class(p.api, "LoadImage")[0][0]
        scale_id, scale = W.by_class(p.api, "FluxKontextImageScale")[0]
        self.assertEqual(scale["inputs"]["image"], [load_id, 0])
        sampler = W.by_class(p.api, "KSampler")[0][1]
        latent = p.api[sampler["inputs"]["latent_image"][0]]
        self.assertEqual(latent["class_type"], "VAEEncode")
        self.assertEqual(latent["inputs"]["pixels"], [scale_id, 0])
        self.assertEqual(p.warnings, [])

    def test_an_asked_for_size_has_no_slot_on_the_qwen_edit_row(self):
        # The row declares no size inputs, so an asked size cannot win
        # over the picture the way it wins on a latent-sized row: the
        # plan records no size for it, and the graph's picture path
        # stands exactly as the unasked plan's does.
        given = self._picture((512, 256))
        p = R.plan(self.game, "edit", type_id="coin", step="art", workflow="zimage-turbo-edit",
                   images=[given], size=(384, 384), seed=1)
        self.assertNotIn("width", p.used)
        self.assertNotIn("height", p.used)
        self.assertEqual(p.warnings, [])
        sampler = W.by_class(p.api, "KSampler")[0][1]
        latent = p.api[sampler["inputs"]["latent_image"][0]]
        self.assertEqual(latent["class_type"], "VAEEncode")

    def test_a_still_with_a_reference_picture_keeps_the_pool_default(self):
        # A still's picture is a reference, not the thing being redrawn:
        # the picture-size rule is the edit kind's alone.
        given = self._picture((512, 256))
        p = R.plan(self.game, "still", type_id="coin", step="art", workflow="klein-base-4b",
                   images=[given], seed=1)
        self.assertEqual((p.used["width"], p.used["height"]), (1024, 1024))


class Cancel(Base):
    def test_cancelled_reaches_the_wait_and_saves_nothing(self):
        from depthdriver.comfy.client import ComfyCancelled

        class FakeClient:
            def __init__(self):
                self.seen_cancelled = None
                self.saved = False

            def upload(self, path):
                return Path(path).name

            def queue(self, graph):
                return "p1"

            def wait(self, prompt_id, timeout=1200, cancelled=None):
                self.seen_cancelled = cancelled
                if cancelled is not None and cancelled():
                    raise ComfyCancelled("Cancelled")
                return {}

            def save_all(self, item, folder, keys=("images",)):
                self.saved = True
                return []

        fake = FakeClient()
        with self.assertRaises(ComfyCancelled):
            R.run(self.game, "still", client=fake, type_id="coin", step="art", seed=1,
                  cancelled=lambda: True)
        self.assertIsNotNone(fake.seen_cancelled, "run() never passed its cancelled callback to the wait")
        self.assertTrue(fake.seen_cancelled())
        self.assertFalse(fake.saved, "a cancelled run saved its output")


class Finish(unittest.TestCase):
    def test_pixel(self):
        im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
        for x in range(64, 192):
            for y in range(64, 192):
                im.putpixel((x, y), (200, 40 + x // 8, 30, 255 if x < 180 else 100))
        out = finish.pixel(im, 128, colors=4)
        self.assertEqual(out.size, (128, 128))
        self.assertTrue(set(out.getchannel("A").tobytes()) <= {0, 255})
        with self.assertRaises(ValueError):
            finish.pixel(Image.new("RGBA", (200, 200)), 128)

    def test_strip(self):
        sheet, spec = finish.strip([Image.new("RGBA", (8, 8), (i, 0, 0, 255)) for i in range(3)])
        self.assertEqual(sheet.size, (24, 8))
        self.assertEqual(spec, {"count": 3, "columns": 3, "w": 8, "h": 8, "origin": [0, 0]})


class PlanRefs(Base):
    """Issue #766: plan() assembles a run's references from the subject's
    pool — the pick, the game default (identity), the style lock's floor —
    and the plan records what it fed, who chose it, and what was dropped."""

    def setUp(self):
        super().setUp()
        from depthdriver.core.store import Layout, Store
        from depthdriver.data import add_ref

        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("coin", "Gold", "gold")
        scratch = self.root.parent / "pool-pics"
        scratch.mkdir(exist_ok=True)

        def pic(name, body):
            path = scratch / name
            path.write_bytes(body)
            return path

        add_ref(self.store, "coin", "gold", pic("front.png", b"f"), "identity", "front")
        add_ref(self.store, "coin", "gold", pic("side.png", b"s"), "identity", "side")
        add_ref(self.store, "coin", "gold", pic("grin.png", b"g"), "detail", "face")
        (self.game.content / "look.png").write_bytes(b"style")
        self.game.config["style"]["refs"] = ["look.png"]
        self.game.config["style"]["apply_refs_to"] = ["multi-ref-still", "edit", "frames"]

    def plan(self, kind="still", **kw):
        return R.plan(self.game, kind, type_id="coin", step="art", subject="gold",
                      store=self.store, seed=7, **kw)

    def test_a_still_feeds_identity_then_style_and_records_who_chose(self):
        p = self.plan()
        self.assertEqual([x.name for x in p.uploads], ["front.png", "side.png", "look.png"])
        self.assertEqual([(r["name"], r["chose"]) for r in p.refs_used],
                         [("front.png", "default"), ("side.png", "default"), ("look.png", "style")])
        self.assertEqual(p.refs_used[0]["family"], "identity")
        self.assertEqual(p.refs_used[0]["slot"], "front")
        self.assertTrue(p.refs_used[0]["path"].endswith("pool/front.png"))
        self.assertEqual(p.refs_used[2]["path"], "look.png")
        self.assertEqual(p.refs_dropped, [])

    def test_the_pick_leads_and_the_style_floor_is_what_gives(self):
        p = self.plan(pick=["grin.png"])
        self.assertEqual([x.name for x in p.uploads], ["grin.png", "front.png", "side.png"])
        self.assertEqual(p.refs_used[0]["chose"], "pick")
        self.assertEqual([(r["name"], r["chose"]) for r in p.refs_dropped], [("look.png", "style")])
        self.assertTrue(any(w.startswith("Not fed: look.png") for w in p.warnings))

    def test_an_edit_keeps_its_picture_and_records_the_refs_it_could_not_feed(self):
        p = self.plan("edit", workflow="zimage-turbo-edit", images=[Path("target.png")])
        self.assertEqual([x.name for x in p.uploads], ["target.png"])
        self.assertEqual(p.refs_used, [])
        self.assertEqual([r["name"] for r in p.refs_dropped],
                         ["front.png", "side.png", "look.png"])
        self.assertTrue(any(w.startswith("Not fed:") for w in p.warnings))

    def test_no_working_pictures_and_identity_alone_over_the_slots_refuses(self):
        with self.assertRaisesRegex(R.RunError, "reference picture"):
            self.plan("edit", workflow="zimage-turbo-edit")

    def test_solo_stands_the_whole_assembly_down(self):
        p = self.plan(prompt="Show only the lid.", solo=True)
        self.assertEqual(p.refs_used, [])
        self.assertEqual([x.name for x in p.uploads], [])
        with self.assertRaisesRegex(R.RunError, "stands without reference pictures"):
            self.plan(prompt="Show only the lid.", solo=True, pick=["front.png"])

    def test_a_lock_false_recipe_stands_the_whole_assembly_down(self):
        self.game.recipes["coin/art"] = dict(self.game.recipes["coin/art"], lock=False)
        p = self.plan()
        self.assertEqual(p.refs_used, [])
        self.assertEqual([x.name for x in p.uploads], [])

    def test_a_pick_with_no_subject_record_refuses(self):
        with self.assertRaisesRegex(R.RunError, "no subject record to pick from"):
            R.plan(self.game, "still", type_id="coin", step="art", seed=7, pick=["front.png"])

    def test_a_pick_for_a_kind_that_takes_no_reference_pictures_refuses(self):
        with self.assertRaisesRegex(R.RunError, "takes no reference pictures"):
            self.plan("audio", seconds=1.5, pick=["front.png"])

    def test_a_true_still_workflow_feeds_a_picked_reference(self):
        # qwen-int8's kind is still, and it has picture slots. The subject's
        # pool is fed, and a pick leads, instead of the run pretending the
        # workflow takes no reference pictures.
        fed = self.plan(workflow="qwen-int8")
        self.assertIn("front.png", [r["name"] for r in fed.refs_used])
        picked = self.plan(workflow="qwen-int8", pick=["grin.png"])
        self.assertEqual(picked.refs_used[0]["name"], "grin.png")
        self.assertEqual(picked.refs_used[0]["chose"], "pick")

    def test_without_a_store_the_style_refs_are_recorded_and_a_drop_still_names(self):
        p = R.plan(self.game, "still", type_id="coin", step="art", seed=7)
        self.assertEqual([(r["name"], r["chose"]) for r in p.refs_used], [("look.png", "style")])
        p = R.plan(self.game, "still", type_id="coin", step="art", seed=7, drop=["look.png"])
        self.assertEqual(p.refs_used, [])
        self.assertEqual([r["name"] for r in p.refs_dropped], ["look.png"])
        self.assertTrue(any("left out of this run on request" in w for w in p.warnings))
        with self.assertRaisesRegex(R.RunError, "nothing to leave out"):
            R.plan(self.game, "still", type_id="coin", step="art", seed=7, drop=["nope.png"])


class PlanAssociations(PlanRefs):
    """Issue #769: a run planned through a brick step that declares refs is
    fed them by association — the autoconfigure, end to end. The brick's
    step names the identity front; the picture the game default would have
    fed anyway is credited to the brick, and the record names it."""

    BRICK = """schema: dd.bricks/1
id: paperdoll
version: 1.0.0
label: Paperdoll
steps:
- id: art
  label: Art
  refs: {families: [identity/front]}
  fields:
  - {key: look, label: Look, kind: long}
"""

    def setUp(self):
        super().setUp()
        from depthdriver.core.store import Layout, Store

        brick_dir = self.root / "depthdriver" / "bricks" / "paperdoll"
        brick_dir.mkdir(parents=True)
        (brick_dir / "brick.yaml").write_text(self.BRICK, encoding="utf-8")
        path = self.root / "depthdriver" / "types" / "coin.yaml"
        path.write_text(path.read_text(encoding="utf-8")
                        + "- include: paperdoll@1\n  as: doll\n", encoding="utf-8")
        self.game = load_game(self.root)
        # PlanRefs' style setup was in-memory on the old game object.
        self.game.config["style"]["refs"] = ["look.png"]
        self.game.config["style"]["apply_refs_to"] = ["multi-ref-still", "edit", "frames"]
        self.store = Store(self.game, Layout.real(self.game))

    def test_a_run_through_the_brick_step_is_fed_by_association(self):
        p = R.plan(self.game, "still", type_id="coin", step="doll.art", subject="gold",
                   store=self.store, seed=7)
        self.assertEqual([(r["name"], r["chose"]) for r in p.refs_used],
                         [("front.png", "association"), ("side.png", "default"),
                          ("look.png", "style")])
        self.assertEqual(p.refs_used[0]["via"], "brick:paperdoll/art")
        self.assertEqual([x.name for x in p.uploads], ["front.png", "side.png", "look.png"])
        self.assertEqual(p.refs_dropped, [])

    def test_the_types_own_step_stays_unassociated(self):
        p = self.plan()
        self.assertEqual([(r["name"], r["chose"]) for r in p.refs_used],
                         [("front.png", "default"), ("side.png", "default"),
                          ("look.png", "style")])


class PackSetupPlan(LoadedGameCase):
    """Issue #1820 at the plan: the active pack's declared setup drives
    the pick down the ladder, heads the LoRA stack, fills its presets —
    and names, in the plan's warnings, whatever it cannot apply."""

    PACK = """schema: dd.style/1
id: setup-pack
label: Setup pack
prompt: Setup pack look.
setup:
  still:
    workflow: qwen-int8
    loras:
      - {name: pack-c.safetensors, strength: 0.5}
    settings: {steps: 12, cfg: 5}
  edit:
    workflow: krea2-turbo-edit
    loras:
      - {name: pack-a.safetensors, strength: 0.6}
      - {name: pack-b.safetensors, strength: 0.5}
"""

    def setUp(self):
        super().setUp()
        folder = self.root / "depthdriver" / "styles" / "setup-pack"
        folder.mkdir(parents=True)
        (folder / "style.yaml").write_text(self.PACK, encoding="utf-8")
        from depthdriver.config.load import set_style_pack

        set_style_pack(self.root, "setup-pack")
        self.game = load_game(self.root)

    def _recipe(self, text: str) -> None:
        path = self.root / "depthdriver" / "recipes" / "coin" / "packstep.yaml"
        path.write_text(text, encoding="utf-8")
        self.game = load_game(self.root)

    def test_the_pack_setup_workflow_is_the_still_pick(self):
        # The profile's still pick is klein-base-4b (see Plan's LoRA
        # tests); the pack's declared word stands over it.
        p = R.plan(self.game, "still", type_id="coin", step="art", seed=1)
        self.assertEqual(p.workflow["id"], "qwen-int8")

    def test_the_game_models_pick_stands_over_the_pack(self):
        cfg = self.root / "depthdriver.toml"
        cfg.write_text(cfg.read_text(encoding="utf-8") + '\n[models]\nstill = "klein-base-4b"\n',
                       encoding="utf-8")
        self.game = load_game(self.root)
        p = R.plan(self.game, "still", type_id="coin", step="art", seed=1)
        self.assertEqual(p.workflow["id"], "klein-base-4b")

    def test_an_unmarked_recipe_model_loses_to_the_pack(self):
        self._recipe("schema: dd.recipe/1\nprompt: One coin, centered.\nmodel: qwen-bf16\n")
        p = R.plan(self.game, "still", type_id="coin", step="packstep", seed=1)
        self.assertEqual(p.workflow["id"], "qwen-int8")

    def test_a_marked_recipe_model_is_a_deliberate_override(self):
        self._recipe("schema: dd.recipe/1\nprompt: One coin, centered.\n"
                     "model: qwen-bf16\nmodel_override: true\n")
        p = R.plan(self.game, "still", type_id="coin", step="packstep", seed=1)
        self.assertEqual(p.workflow["id"], "qwen-bf16")

    def test_the_pack_stack_heads_the_lock_and_the_overflow_is_named(self):
        p = R.plan(self.game, "edit", type_id="coin", step="art",
                   images=[Path("a.png")], seed=1)
        self.assertEqual(p.workflow["id"], "krea2-turbo-edit")
        node = W.by_class(p.api, "LoraLoaderModelOnly")[0][1]
        self.assertEqual(node["inputs"]["lora_name"], "pack-a.safetensors")
        self.assertEqual(p.used["lora"], "pack-a.safetensors")
        self.assertEqual(p.used["lora_strength"], 0.6)
        named = " ".join(p.warnings)
        self.assertIn("pack-b.safetensors", named)
        self.assertIn("not applied", named)
        # The lock's own LoRA beyond the slot keeps the standing
        # silence — the naming is the pack's declared stack alone.
        self.assertNotIn("tiny-test-style.safetensors", named)

    def test_pack_presets_fill_and_the_callers_word_wins(self):
        p = R.plan(self.game, "still", type_id="coin", step="art", seed=1)
        self.assertEqual(p.used["steps"], 12)
        own = R.plan(self.game, "still", type_id="coin", step="art", seed=1,
                     settings={"steps": 3})
        self.assertEqual(own.used["steps"], 3)

    def test_a_preset_the_workflow_does_not_take_is_named(self):
        p = R.plan(self.game, "still", type_id="coin", step="art", seed=1)
        self.assertTrue(any("cfg" in w and "does not take" in w for w in p.warnings))

    def test_a_pack_lora_with_no_slot_is_named_not_dropped(self):
        # qwen-int8 takes no LoRA, and the pack's setup for still
        # declares one: the plan names it, in plain words.
        p = R.plan(self.game, "still", type_id="coin", step="art", seed=1)
        self.assertTrue(any("pack-c.safetensors" in w and "takes no LoRA" in w
                            for w in p.warnings))


if __name__ == "__main__":
    unittest.main()

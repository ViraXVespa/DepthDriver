"""Picture review driver (drivers/review.py) with a fake ask; no model runs."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from depthdriver.drivers import review as R

DOC = {
    "schema": "dd.checks/1",
    "fix_library": {"one_thing": {"add": "Exactly one subject.", "negative": "extra subject"},
                    "magenta": {"add": "A flat magenta background.", "negative": "scenery"}},
    "optional": {"isolated": [{"id": "feet", "fail_if": "The feet are blocks.", "region": "feet"}]},
    "roles": {"isolated": {"flow": "prompt", "checks": [{"id": "one_thing", "fail_if": "More than one subject."},
                                                         {"id": "magenta", "fail_if": "The background is not flat magenta."}]},
              "mesh": {"flow": "rebuild", "checks": [{"id": "one_thing", "fail_if": "x"}]}},
}


def reply(ids_pass: dict) -> str:
    return json.dumps({"verdict": "pass", "checks": [{"id": k, "pass": v, "reason": "r"} for k, v in ids_pass.items()]})


class AskerCancel(unittest.TestCase):
    """The cancel seam in comfy_asker: the callback rides into the wait, a cancel raises
    ComfyCancelled at once (never retried like a failed ask), and a plain failure still retries."""

    def setUp(self):
        from tests.helpers import fresh_game

        from depthdriver.config.load import load_game

        self.root = fresh_game()
        self.game = load_game(self.root)
        self.pic = Path(self.game.wip) / "still.png"
        self.pic.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (8, 8), (255, 0, 255)).save(self.pic)
        self.waits = []
        self.cleared = []

    def tearDown(self):
        from tests.helpers import cleanup

        cleanup(self.root)

    def fake_client(self, behaviour):
        test = self

        class Client:
            def upload(self, path):
                return Path(path).name

            def queue(self, graph):
                return "prompt-1"

            def wait(self, prompt_id, timeout, cancelled=None):
                test.waits.append(cancelled)
                return behaviour(cancelled)

            def clear_outputs(self, item):
                test.cleared.append(item)
                return {"folder": None, "named": 0, "cleared": 0, "bytes": 0, "left": []}

        return Client()

    def ask_with(self, client, **kw):
        from types import SimpleNamespace
        from unittest import mock

        plan = SimpleNamespace(api={"1": {"class_type": "SaveText", "inputs": {}, "_meta": {"title": "DD:save"}}})
        with mock.patch("depthdriver.drivers.run.plan", return_value=plan):
            ask = R.comfy_asker(self.game, client=client, **kw)
            return ask(self.pic, "check it")

    def test_cancel_reaches_the_wait_and_is_not_retried(self):
        from depthdriver.comfy.client import ComfyCancelled

        def behaviour(cancelled):
            if cancelled and cancelled():
                raise ComfyCancelled("Cancelled")
            raise AssertionError("the wait ran without the cancel landing")

        with self.assertRaises(ComfyCancelled):
            self.ask_with(self.fake_client(behaviour), cancelled=lambda: True)
        self.assertEqual(len(self.waits), 1, "a cancelled ask was retried")
        self.assertIsNotNone(self.waits[0], "comfy_asker never passed its callback to the wait")

    def test_no_cancel_returns_the_reply(self):
        def behaviour(cancelled):
            return {"outputs": {"1": {"text": ['{"checks": []}']}}}

        got = self.ask_with(self.fake_client(behaviour), cancelled=lambda: False)
        self.assertEqual(json.loads(got)["checks"], [])
        self.assertEqual(len(self.waits), 1)
        self.assertEqual(len(self.cleared), 1,
                         "a landed ask clears its own server-side outputs (issue #2916)")

    def test_a_plain_failure_still_retries(self):
        calls = {"n": 0}

        def behaviour(cancelled):
            calls["n"] += 1
            if calls["n"] == 1:
                raise ValueError("boom")
            return {"outputs": {"1": {"text": ['{"checks": []}']}}}

        got = self.ask_with(self.fake_client(behaviour), cancelled=lambda: False)
        self.assertEqual(json.loads(got)["checks"], [])
        self.assertEqual(calls["n"], 2)


class SpecCancel(unittest.TestCase):
    """A cancel raised by the ask reaches the caller as ComfyCancelled, never as an
    'unusable reply' failure: ComfyCancelled is a ValueError subclass, so the review
    loop's reply handling must let it through. Live-found by the PR #124 cancel
    spot-checks (issue #258): cancelled tune and review jobs ended as errors whose
    message was a check 'reply unusable: Cancelled'."""

    def test_review_image_propagates_a_cancel(self):
        from depthdriver.comfy.client import ComfyCancelled

        def ask(pic, text):
            raise ComfyCancelled("Cancelled")

        with tempfile.TemporaryDirectory() as tmp:
            pic = Path(tmp) / "p.png"
            Image.new("RGB", (8, 8)).save(pic)
            with self.assertRaises(ComfyCancelled):
                R.review_image(DOC, pic, "isolated", ask, log=lambda _m: None)

    def test_describe_propagates_a_cancel(self):
        from depthdriver.comfy.client import ComfyCancelled

        def ask(pic, text):
            raise ComfyCancelled("Cancelled")

        with tempfile.TemporaryDirectory() as tmp:
            pic = Path(tmp) / "p.png"
            Image.new("RGB", (8, 8)).save(pic)
            with self.assertRaises(ComfyCancelled):
                R.describe(ask, pic)


class Parse(unittest.TestCase):
    def test_parse_fails_closed(self):
        self.assertEqual(R.parse_review(reply({"a": True, "b": False}), ["a", "b"])["failed"], ["b"])
        with self.assertRaises(ValueError):
            R.parse_review(reply({"a": True}), ["a", "b"])
        with self.assertRaises(ValueError):
            R.parse_review(reply({"a": True, "z": True}), ["a"])
        self.assertEqual(R.kept_checks(json.dumps({"checks": [{"id": "/no_think", "pass": True}, {"id": "a", "pass": True}]}), ["a"])["a"]["pass"], True)

    def test_decorated_check_id_is_straightened(self):
        # The live model answered "background_magenta" for the magenta check
        # (found by the Batch 1 live smoke): the row is kept under the asked id,
        # with the model's own verdict and reason.
        text = json.dumps({"checks": [{"id": "background_magenta", "pass": False, "reason": "purple, not magenta"},
                                       {"id": "one_thing", "pass": True, "reason": ""}]})
        got = R.kept_checks(text, ["one_thing", "magenta"])
        self.assertEqual(got["magenta"], {"id": "magenta", "pass": False, "reason": "purple, not magenta"})
        # An ambiguous decoration (two missing checks are parts of it) still refuses.
        with self.assertRaises(ValueError):
            R.kept_checks(json.dumps({"checks": [{"id": "no_text_or_border", "pass": True}]}),
                          ["no_text", "no_border"])
        # A decoration of a check that was also answered plainly still refuses.
        with self.assertRaises(ValueError):
            R.kept_checks(json.dumps({"checks": [{"id": "magenta", "pass": True},
                                                  {"id": "background_magenta", "pass": True}]}), ["magenta"])

    def test_decorated_two_word_check_ids_are_straightened(self):
        # Issue #1870: the same decoration on a two-word id (no_text_visible,
        # check_one_thing) used to fail the whole review closed, because the
        # repair only matched one-word ids against a stray's single parts.
        expected = ["one_thing", "magenta", "no_text"]
        text = json.dumps({"checks": [{"id": "one_thing", "pass": True, "reason": ""},
                                      {"id": "magenta", "pass": True, "reason": ""},
                                      {"id": "no_text_visible", "pass": False, "reason": "a watermark"}]})
        got = R.kept_checks(text, expected)
        self.assertEqual(got["no_text"], {"id": "no_text", "pass": False, "reason": "a watermark"})
        text = json.dumps({"checks": [{"id": "check_one_thing", "pass": False, "reason": "two subjects"},
                                      {"id": "magenta", "pass": True, "reason": ""},
                                      {"id": "no_text", "pass": True, "reason": ""}]})
        got = R.kept_checks(text, expected)
        self.assertEqual(got["one_thing"], {"id": "one_thing", "pass": False, "reason": "two subjects"})
        # A stray whose words hold two missing checks as whole runs is still
        # ambiguous and refuses (the exactly-one-candidate rule is unchanged).
        with self.assertRaises(ValueError):
            R.kept_checks(json.dumps({"checks": [{"id": "background_no_magenta", "pass": True}]}),
                          ["magenta", "no_magenta"])

    def test_every_starter_check_id_is_reachable_by_the_repair(self):
        # The starter checklist's ids, by name. Seven of the fourteen carry an
        # underscore and were unreachable before #1870; every one must now
        # straighten from a decorated answer, prefix or suffix alike, with the
        # model's own verdict and reason kept.
        from depthdriver import yamlio
        from depthdriver.config.load import DEFAULT_CHECKS

        starter = ["attachment", "connected", "facing", "fills", "magenta", "no_border",
                   "no_crowd", "no_magenta", "no_object", "no_text", "one_thing", "place",
                   "scale", "top_down"]
        doc = yamlio.load(DEFAULT_CHECKS) or {}
        self.assertEqual(sorted((doc.get("fix_library") or {}).keys()), starter)
        for target in starter:
            for stray in (f"check_{target}", f"{target}_visible"):
                rows = [{"id": cid, "pass": True, "reason": ""} for cid in starter if cid != target]
                rows.append({"id": stray, "pass": False, "reason": f"model said {target}"})
                with self.subTest(target=target, stray=stray):
                    got = R.kept_checks(json.dumps({"checks": rows}), starter)
                    self.assertEqual(set(got), set(starter))
                    self.assertEqual(got[target], {"id": target, "pass": False,
                                                   "reason": f"model said {target}"})

    def test_json_in_thinking_trace(self):
        self.assertEqual(json.loads(R.reply_text("", 'thinking... {"checks": []} done'))["checks"], [])

    def test_clauses(self):
        rows = R.clauses_from("A red fox. Required and clearly visible: x.", "dog, , cat")
        self.assertEqual([r["kind"] for r in rows], ["present", "absent", "absent"])
        self.assertTrue(R.clause_checks(rows)[1]["fail_if"].startswith("This is visible"))

    def test_spec_and_optional(self):
        self.assertEqual(len(R.spec_for(DOC, "isolated", ["feet"])["checks"]), 3)
        with self.assertRaises(ValueError):
            R.spec_for(DOC, "isolated", ["nope"])
        with self.assertRaises(ValueError):
            R.role_spec(DOC, "unknown")


class Plan(unittest.TestCase):
    def test_correction_plan(self):
        spec = R.role_spec(DOC, "isolated")
        plan = R.correction_plan(DOC, spec, ["magenta"])
        self.assertEqual(plan["action"], "prompt")
        self.assertEqual(plan["negatives"], ["scenery"])
        self.assertEqual(R.correction_plan(DOC, spec, ["mystery"])["action"], "hold")
        self.assertEqual(R.correction_plan(DOC, R.role_spec(DOC, "mesh"), ["one_thing"])["action"], "rebuild")
        p, n = R.patch_prompt("A fox.", "dog", plan["adds"], plan["negatives"])
        self.assertEqual((p, n), ("A fox. A flat magenta background.", "dog, scenery"))
        self.assertEqual(R.patch_prompt(p, n, plan["adds"], plan["negatives"]), (p, n))


class PromptRepair(unittest.TestCase):
    """Issue #1884: a repair is present only as a whole tag or as whole words."""

    def test_a_shorter_tag_inside_a_longer_one_is_still_added(self):
        adds = ["add a helmet"]
        negatives = ["blur", "limb"]
        prompt, negative = R.patch_prompt(
            "a knight in red armour", "blurry, extra limbs", adds, negatives)
        self.assertEqual(prompt, "a knight in red armour add a helmet")
        self.assertEqual(negative, "blurry, extra limbs, blur, limb")
        self.assertEqual(R.patch_prompt(prompt, negative, adds, negatives), (prompt, negative))

    def test_a_word_inside_a_longer_word_is_still_added(self):
        adds = ["a hat"]
        prompt, negative = R.patch_prompt("a knight with a hatchet", "", adds, [])
        self.assertEqual((prompt, negative), ("a knight with a hatchet a hat", ""))
        self.assertEqual(R.patch_prompt(prompt, negative, adds, []), (prompt, negative))

    def test_an_exact_line_or_tag_already_there_is_left_once(self):
        prompt = "a knight in red armour add a helmet"
        negative = "blurry, extra limbs, blur, limb"
        self.assertEqual(
            R.patch_prompt(prompt, negative, ["add a helmet"], ["blur", "limb"]),
            (prompt, negative))
        # Case does not make a whole word or a whole tag look new.
        self.assertEqual(
            R.patch_prompt("Add a helmet", "Blur", ["add a helmet"], ["blur"]),
            ("Add a helmet", "Blur"))
        # A joined repair is the tags it names. Present tags, in any spacing, stay put.
        joined = "scenery, white background, gradient background"
        held = "blurry, scenery, white  background, Gradient Background"
        self.assertEqual(R.patch_prompt("A fox.", held, ["A fox."], [joined]), ("A fox.", held))


class Loop(unittest.TestCase):
    def test_one_check_per_ask_and_region_crop(self):
        asked = []

        def ask(pic, text):
            cid = [line.split(":")[0][2:] for line in text.splitlines() if line.startswith("- ")][0]
            asked.append((Path(pic).name, cid))
            return reply({cid: cid != "magenta"})

        with tempfile.TemporaryDirectory() as tmp:
            pic = Path(tmp) / "hero.png"
            im = Image.new("RGBA", (64, 128), (0, 0, 0, 0))
            for y in range(10, 120):
                for x in range(24, 40):
                    im.putpixel((x, y), (200, 180, 160, 255))
            im.save(pic)
            before = pic.read_bytes()
            got = R.review_image(DOC, pic, "isolated", ask, extra=["feet"], prompt="A fox.", log=lambda _m: None)
            self.assertEqual(got["failed"], ["magenta"])
            self.assertEqual(got["verdict"], "fail")
            self.assertEqual(len(asked), 4)  # 3 role checks + 1 prompt clause
            self.assertIn(("hero-feet.png", "feet"), asked)
            self.assertEqual(pic.read_bytes(), before)

    def test_split_when_reply_misses_ids(self):
        calls = []

        def ask(pic, text):
            ids = [line.split(":")[0][2:] for line in text.splitlines() if line.startswith("- ")]
            calls.append(ids)
            return reply({ids[0]: True})

        with tempfile.TemporaryDirectory() as tmp:
            pic = Path(tmp) / "p.png"
            Image.new("RGB", (8, 8)).save(pic)
            out = R._review_spec(ask, pic, {"checks": [{"id": "a", "fail_if": "x"}, {"id": "b", "fail_if": "y"}]}, "t", lambda _m: None)
        self.assertEqual(out["verdict"], "pass")
        self.assertEqual(calls[0], ["a", "b"])


class Unjudged(unittest.TestCase):
    """Issue #279: a reply that never covers an asked check — the live runs
    omitted `attachment`, then `no_text`, and the whole job died on it. The
    check is now recorded as not judged: never a pass, never a failure,
    never fatal. Only the ask returning no reply at all still raises."""

    def ask_for(self, answers):
        """answers maps a check id to its ask's reply; a list is consumed in order."""
        calls = []

        def ask(pic, text):
            cid = [line.split(":")[0][2:] for line in text.splitlines() if line.startswith("- ")][0]
            calls.append(cid)
            got = answers[cid]
            return got.pop(0) if isinstance(got, list) else got

        return ask, calls

    def picture(self, tmp):
        pic = Path(tmp) / "p.png"
        Image.new("RGB", (8, 8)).save(pic)
        return pic

    def test_the_issue_shape_a_single_check_omitted(self):
        spec = {"checks": [{"id": "attachment", "fail_if": "The held item is not attached."}]}
        with tempfile.TemporaryDirectory() as tmp:
            out = R._review_spec(lambda _p, _t: reply({}), self.picture(tmp), spec,
                                 "check attachment", lambda _m: None)
        self.assertEqual(out["unjudged"], ["attachment"])
        self.assertEqual(out["failed"], [])
        self.assertEqual(out["checks"], [])
        self.assertEqual(out["verdict"], "fail")

    def test_omitted_check_is_unjudged_not_fatal(self):
        ask, calls = self.ask_for({"one_thing": reply({"one_thing": True}),
                                   "magenta": reply({})})
        with tempfile.TemporaryDirectory() as tmp:
            got = R.review_image(DOC, self.picture(tmp), "isolated", ask, log=lambda _m: None)
        self.assertEqual(got["unjudged"], ["magenta"])
        self.assertEqual(got["failed"], [])
        self.assertEqual(got["verdict"], "fail")  # fail-closed: not judged is not a pass
        self.assertEqual([c["id"] for c in got["checks"]], ["one_thing"])
        self.assertEqual(calls.count("magenta"), 2)  # asked once more before giving up on it

    def test_garbled_label_is_unjudged(self):
        # The reply answers under a label that cannot be read as the asked id
        # (a decoration the straightening cannot map, not a near miss).
        ask, calls = self.ask_for({"one_thing": reply({"one_thing": True}),
                                   "magenta": reply({"magneta": True})})
        with tempfile.TemporaryDirectory() as tmp:
            got = R.review_image(DOC, self.picture(tmp), "isolated", ask, log=lambda _m: None)
        self.assertEqual(got["unjudged"], ["magenta"])
        self.assertEqual(got["failed"], [])
        self.assertEqual(calls.count("magenta"), 2)

    def test_a_garbled_first_reply_is_rescued_by_the_retry(self):
        ask, calls = self.ask_for({"one_thing": reply({"one_thing": True}),
                                   "magenta": ["I cannot make out the background.",
                                               reply({"magenta": False})]})
        with tempfile.TemporaryDirectory() as tmp:
            got = R.review_image(DOC, self.picture(tmp), "isolated", ask, log=lambda _m: None)
        self.assertEqual(got["failed"], ["magenta"])  # the retry's verdict is a real, judged failure
        self.assertNotIn("unjudged", got)
        self.assertEqual(calls.count("magenta"), 2)

    def test_complete_reply_carries_no_unjudged(self):
        ask, _calls = self.ask_for({"one_thing": reply({"one_thing": True}),
                                    "magenta": reply({"magenta": True})})
        with tempfile.TemporaryDirectory() as tmp:
            got = R.review_image(DOC, self.picture(tmp), "isolated", ask, log=lambda _m: None)
        self.assertEqual(got["verdict"], "pass")
        self.assertNotIn("unjudged", got)

    def test_no_reply_text_still_raises(self):
        def ask(pic, text):
            raise ValueError("review returned no review text")

        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                R.review_image(DOC, self.picture(tmp), "isolated", ask, log=lambda _m: None)


class ChecklistContract(unittest.TestCase):
    """The J5 fix batch (issues #2149, #2150, #2151, #2152): the reply
    contract charges only what its settler reads, in one text for both
    forms; the facing check charges against a stated direction or
    stands aside; the isolated scale check names the frame."""

    FACING_DOC = {
        "schema": "dd.checks/1",
        "fix_library": {},
        "roles": {"isolated": {"flow": "prompt", "checks": [
            {"id": "one_thing", "fail_if": "More than one subject."},
            {"id": "facing", "fail_if": "The subject faces the wrong way for this view, "
                                       "or which way it faces cannot be told."}]}},
    }

    def picture(self, tmp):
        pic = Path(tmp) / "p.png"
        Image.new("RGB", (8, 8)).save(pic)
        return pic

    def recording_ask(self, asked):
        def ask(pic, text):
            cid = [line.split(":")[0][2:] for line in text.splitlines() if line.startswith("- ")][0]
            asked.append((cid, text))
            return reply({cid: True})

        return ask

    def test_both_forms_charge_one_contract_and_no_verdict(self):
        one = R.prompt_for({"checks": [{"id": "a", "fail_if": "x"}]})
        two = R.prompt_for({"checks": [{"id": "a", "fail_if": "x"}, {"id": "b", "fail_if": "y"}]})
        for text in (one, two):
            self.assertNotIn('"verdict"', text)  # #2149: charged by neither form, read by no settler
            self.assertIn("set pass to false and say what you cannot see", text)  # #2152
            self.assertIn("Reply with one JSON object and no markdown.", text)
        self.assertIn("Answer this one check. Judge only this check.", one)
        self.assertIn("Include every check id exactly once.", two)
        self.assertIn("Judge only the checks listed below.", two)

    def test_a_verdict_field_in_a_reply_is_ignored_either_way(self):
        # #2149: the settler recomputes from the per-check values, so a
        # reply that still carries the old field settles on its checks.
        def raw(verdict, a_pass):
            doc = {"checks": [{"id": "a", "pass": a_pass, "reason": "r"}]}
            if verdict is not None:
                doc["verdict"] = verdict
            return json.dumps(doc)

        self.assertEqual(R.parse_review(raw("pass", False), ["a"])["verdict"], "fail")
        self.assertEqual(R.parse_review(raw("fail", True), ["a"])["verdict"], "pass")
        self.assertEqual(R.parse_review(raw(None, True), ["a"])["verdict"], "pass")

    def test_facing_names_the_stated_direction(self):
        asked = []
        with tempfile.TemporaryDirectory() as tmp:
            got = R.review_image(self.FACING_DOC, self.picture(tmp), "isolated",
                                 self.recording_ask(asked), facing="facing the camera",
                                 log=lambda _m: None)
        facing_asks = [text for cid, text in asked if cid == "facing"]
        self.assertEqual(len(facing_asks), 1)
        self.assertIn("The subject is not facing the camera", facing_asks[0])
        self.assertNotIn("abstained", got)
        self.assertEqual(got["verdict"], "pass")

    def test_facing_stands_aside_without_a_direction(self):
        asked = []
        with tempfile.TemporaryDirectory() as tmp:
            got = R.review_image(self.FACING_DOC, self.picture(tmp), "isolated",
                                 self.recording_ask(asked), log=lambda _m: None)
        self.assertEqual([cid for cid, _text in asked], ["one_thing"])  # never asked
        self.assertEqual(got["abstained"], [{"id": "facing",
                                             "reason": "no direction was stated for this view"}])
        self.assertNotIn("facing", [row["id"] for row in got["checks"]])
        self.assertNotIn("unjudged", got)  # abstained is not unjudged: no hold, no fail
        self.assertEqual(got["verdict"], "pass")

    def test_direction_words_for_the_cardinal_views(self):
        from depthdriver.drivers import views

        self.assertEqual(views.direction_for("front"), "facing the camera")
        self.assertEqual(views.direction_for("left"), "in profile, facing left")
        self.assertEqual(views.direction_for("right"), "in profile, facing right")
        self.assertEqual(views.direction_for("back"), "facing away from the camera")
        self.assertIsNone(views.direction_for("three-quarter"))
        self.assertIsNone(views.direction_for(None))

    def test_isolated_scale_names_the_frame(self):
        from depthdriver import yamlio
        from depthdriver.config.load import DEFAULT_CHECKS

        doc = yamlio.load(DEFAULT_CHECKS)
        isolated = {row["id"]: row["fail_if"] for row in doc["roles"]["isolated"]["checks"]}
        place = {row["id"]: row["fail_if"] for row in doc["roles"]["place"]["checks"]}
        self.assertIn("in the frame", isolated["scale"])  # #2151: the referent the picture carries
        self.assertNotIn("things around it", isolated["scale"])
        self.assertIn("next to each other", place["scale"])  # the place instance was already coherent


if __name__ == "__main__":
    unittest.main()


class Workflow(unittest.TestCase):
    def test_review_plan_sends_the_ask_alone(self):
        from tests.helpers import cleanup, fresh_game
        from depthdriver.config.load import load_game
        from depthdriver.comfy import workflows as W
        from depthdriver.drivers import run

        root = fresh_game()
        try:
            game = load_game(root)
            p = run.plan(game, "review", type_id="review", step="review", images=[Path("x.png")], prompt="ASK",
                         set_widgets={"Crop": {"width": 40, "height": 30, "x": 0, "y": 0}})
            gen = [n for _i, n in W.by_class(p.api, "TextGenerateV2")][0]
            self.assertEqual(gen["inputs"]["prompt"], "ASK")
            crop = [n for _i, n in W.by_class(p.api, "ImageCrop")][0]
            self.assertEqual((crop["inputs"]["width"], crop["inputs"]["height"]), (40, 30))
        finally:
            cleanup(root)


class Describe(unittest.TestCase):
    def test_reference_reply(self):
        got = R.read_reference_reply('noise {"x": 1} {"description": "A fox.", "body": ["four legs"], "traits": []} tail')
        self.assertEqual(got["description"], "A fox.")
        with self.assertRaises(ValueError):
            R.read_reference_reply('{"description": ""}')
        answers = iter(["", '{"description": "A cat.", "body": [], "traits": ["stripes"]}'])
        self.assertEqual(R.describe(lambda _p, _t: next(answers), Path("x.png"))["traits"], ["stripes"])
        # The parser settles the charged name only (issue #2134): a reply
        # keyed with the uncharged "mannequin" name settles no body notes.
        got = R.read_reference_reply('{"description": "A doll.", "mannequin": ["four legs"], "traits": []}')
        self.assertEqual(got["body"], [])

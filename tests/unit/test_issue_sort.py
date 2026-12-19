"""tools/issue_sort.py with a fake GitHub: the form's answers become labels
(the desk label, and awaiting-verdict for a gated birth — buildable writes
no state label, being a derivation), the desk default is applied and named
as a default, the address suggestion is posted as a suggestion (never the
record), and a repeat pass changes nothing."""
import importlib.util
import unittest

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location("issue_sort", REPO / "tools" / "issue_sort.py")
sorter_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sorter_mod)

route_spec = importlib.util.spec_from_file_location("route", REPO / "tools" / "route.py")
route_mod = importlib.util.module_from_spec(route_spec)
route_spec.loader.exec_module(route_mod)

ROWS = {"smoke": "Smoke", "studio": "Studio", "repo-tooling": "Repo tooling",
        "bench": "Bench", "imaging": "Imaging", "catalog": "Catalog",
        "setup": "Setup", "style": "Style", "comfyui-client": "ComfyUI client"}
DOORS = {"benchmarks": ["Bench", "Smoke"], "studio-rebuild": ["Studio", "Smoke"],
         "checklist-coverage": ["Smoke", "Drivers"], "bricks": ["Catalog"]}
DOORLESS = {"Repo tooling", "Setup"}
JOBS = {"benchmarks": ["suites"], "studio-rebuild": ["screens"],
        "checklist-coverage": ["identity"]}
OWNERS = {"depthdriver/smoke/watch.py": ["Smoke"],
          "depthdriver/studio/backend.py": ["Studio"],
          "tools/claims.py": ["Repo tooling"]}

BOT = {"type": "Bot", "login": "github-actions[bot]"}


def tables():
    return sorter_mod.Tables(route_mod, ROWS, DOORS, DOORLESS,
                             lambda path: OWNERS.get(path, []), JOBS)


def form_body(state="buildable", desk="hq", row="Imaging", gpu=False, gate="none"):
    tick = "X" if gpu else " "
    return (f"### What happened\n\nIt broke.\n\n"
            f"### Predicted row\n\n{row}\n\n"
            f"### GPU\n\n- [{tick}] This work needs the GPU / laptop queue — "
            f"apply the `needs:gpu` label.\n\n"
            f"### State at birth\n\n{state}\n\n"
            f"### Gate\n\n{gate}\n\n"
            f"### Owner desk\n\n{desk}\n")


class FakeGh:
    """The sorter's client shape, in memory; every call lands in `calls`."""

    def __init__(self):
        self.issues = {}
        self.calls = []

    def add_issue(self, n, labels=(), body="", comments=()):
        self.issues[n] = {"number": n, "title": f"issue {n}",
                          "labels": list(labels), "body": body,
                          "comments": list(comments)}

    def open_issues(self):
        return sorted(self.issues)

    def issue(self, n):
        return self.issues[n]

    def add_label(self, n, label):
        self.calls.append(("add_label", n, label))
        if label not in self.issues[n]["labels"]:
            self.issues[n]["labels"].append(label)

    def comment(self, n, body):
        self.calls.append(("comment", n, body))
        self.issues[n]["comments"].append({"body": body, "user": BOT})

    def comments_on(self, n):
        return [c[2] for c in self.calls if c[0] == "comment" and c[1] == n]


def make_sorter(gh):
    return sorter_mod.Sorter(gh, sorter_mod.parse_config(""), tables())


class FormFiled(unittest.TestCase):
    def test_dropdowns_become_labels_and_gpu_tick_is_copied(self):
        gh = FakeGh()
        gh.add_issue(1, labels=["bug"], body=form_body(gpu=True))
        verdict = make_sorter(gh).sort_issue(gh.issue(1))
        self.assertEqual(verdict, "sorted")
        # A buildable birth writes no state label: buildable is derived.
        self.assertEqual(gh.issue(1)["labels"],
                         ["bug", "desk:hq", "needs:gpu"])
        text = gh.comments_on(1)[0]
        self.assertIn("state=buildable", text)  # the marker carries the derived state
        self.assertIn("`desk:hq` — from the form's Owner desk answer", text)
        self.assertIn("`needs:gpu` — from the form's GPU tick", text)

    def test_unticked_gpu_applies_no_label(self):
        gh = FakeGh()
        gh.add_issue(1, labels=["bug"], body=form_body(gpu=False))
        make_sorter(gh).sort_issue(gh.issue(1))
        self.assertNotIn("needs:gpu", gh.issue(1)["labels"])

    def test_address_comes_from_the_birth_field_with_its_door(self):
        gh = FakeGh()
        gh.add_issue(1, labels=["bug"], body=form_body(row="Smoke"))
        make_sorter(gh).sort_issue(gh.issue(1))
        text = gh.comments_on(1)[0]
        self.assertIn("**Suggested address: benchmarks, checklist-coverage, studio-rebuild**", text)
        self.assertIn("the system is Smoke (`row:smoke`)", text)
        self.assertIn("the issue's own Predicted address record", text)
        self.assertIn("address=multi-door", text)
        self.assertIn("a suggestion, not the record", text)

    def test_gated_without_a_named_gate_is_named_unexamined(self):
        gh = FakeGh()
        gh.add_issue(1, labels=["bug"], body=form_body(state="gated", gate="none"))
        make_sorter(gh).sort_issue(gh.issue(1))
        # A gated birth takes the consolidated spelling: awaiting-verdict.
        self.assertIn("awaiting-verdict", gh.issue(1)["labels"])
        text = gh.comments_on(1)[0]
        self.assertIn("`awaiting-verdict` — from the form's State at birth answer", text)
        self.assertIn("unexamined issue, not a gated one", text)

    def test_gated_with_a_named_gate_warns_nothing(self):
        gh = FakeGh()
        gh.add_issue(1, labels=["bug"],
                     body=form_body(state="gated", gate="the Author's ruling on the palette"))
        make_sorter(gh).sort_issue(gh.issue(1))
        self.assertNotIn("unexamined", gh.comments_on(1)[0])


class UnsortedArrivals(unittest.TestCase):
    def test_cli_filing_gets_the_desk_default_and_no_state_label(self):
        gh = FakeGh()
        gh.add_issue(2, body="The watcher stalls in depthdriver/smoke/watch.py again.")
        verdict = make_sorter(gh).sort_issue(gh.issue(2))
        self.assertEqual(verdict, "sorted")
        # No state label is applied or defaulted: the state derives buildable.
        self.assertEqual(gh.issue(2)["labels"], ["desk:pool"])
        text = gh.comments_on(2)[0]
        self.assertNotIn("no form supplied a state", text)
        self.assertIn("the standing default — no form supplied a desk", text)
        self.assertIn("**Suggested address: benchmarks, checklist-coverage, studio-rebuild**", text)
        self.assertIn("the files the body names (`depthdriver/smoke/watch.py`)", text)

    def test_community_template_default_row(self):
        gh = FakeGh()
        gh.add_issue(3, labels=["benchmark"], body="Ran the suite on a 4070.")
        make_sorter(gh).sort_issue(gh.issue(3))
        text = gh.comments_on(3)[0]
        self.assertIn("**Suggested address: benchmarks**", text)
        self.assertIn("the system is Bench (`row:bench`)", text)
        self.assertIn("the `benchmark` template's standing default", text)
        self.assertIn("address=benchmarks", text)

    def test_files_in_two_systems_name_both_as_candidates(self):
        gh = FakeGh()
        gh.add_issue(4, body="Touches depthdriver/smoke/watch.py and tools/claims.py.")
        make_sorter(gh).sort_issue(gh.issue(4))
        text = gh.comments_on(4)[0]
        self.assertIn("**Suggested address: one of", text)
        self.assertIn("Smoke", text)
        self.assertIn("Repo tooling", text)
        self.assertIn("address=multi", text)

    def test_nothing_settles_an_address(self):
        gh = FakeGh()
        gh.add_issue(5, body="Something feels off about the whole thing.")
        make_sorter(gh).sort_issue(gh.issue(5))
        self.assertIn("No address could be suggested", gh.comments_on(5)[0])

    def test_programme_exception_is_named_not_rowed(self):
        gh = FakeGh()
        gh.add_issue(6, body="Predicted row: programme\n\nThe closing programme.")
        make_sorter(gh).sort_issue(gh.issue(6))
        text = gh.comments_on(6)[0]
        self.assertIn("**programme** exception", text)
        self.assertNotIn("**Suggested address:", text)

    def test_doorless_system_names_no_door(self):
        gh = FakeGh()
        gh.add_issue(7, body="Predicted row: Repo tooling\n\nA tools fix.")
        make_sorter(gh).sort_issue(gh.issue(7))
        text = gh.comments_on(7)[0]
        self.assertIn("**Suggested system: Repo tooling** (`row:repo-tooling`)", text)
        self.assertIn("it has no door — the system stands in routes.yaml's doorless list", text)


class StandingState(unittest.TestCase):
    def test_repeat_pass_changes_nothing(self):
        gh = FakeGh()
        gh.add_issue(1, labels=["bug"], body=form_body(gpu=True))
        sorter = make_sorter(gh)
        sorter.sort_issue(gh.issue(1))
        calls_after_first = list(gh.calls)
        self.assertEqual(sorter.sort_issue(gh.issue(1)), "sorted")
        self.assertEqual(gh.calls, calls_after_first)

    def test_claim_labels_are_never_fought(self):
        gh = FakeGh()
        gh.add_issue(8, labels=["claimed", "desk:cutter"],
                     body=form_body(state="buildable", desk="pool"))
        make_sorter(gh).sort_issue(gh.issue(8))
        self.assertEqual([c for c in gh.calls if c[0] == "add_label"], [])
        self.assertIn("state=claimed", gh.comments_on(8)[0])

    def test_a_standing_state_label_is_never_fought_by_a_gated_answer(self):
        gh = FakeGh()
        gh.add_issue(9, labels=["blocked"],
                     body=form_body(state="gated", gate="the Author's ruling"))
        make_sorter(gh).sort_issue(gh.issue(9))
        self.assertNotIn("awaiting-verdict", gh.issue(9)["labels"])
        self.assertIn("state=blocked", gh.comments_on(9)[0])

    def test_a_removed_label_is_refilled_and_named(self):
        gh = FakeGh()
        gh.add_issue(1, labels=["bug"], body=form_body())
        sorter = make_sorter(gh)
        sorter.sort_issue(gh.issue(1))
        gh.issue(1)["labels"].remove("desk:hq")
        self.assertEqual(sorter.sort_issue(gh.issue(1)), "refill")
        self.assertIn("desk:hq", gh.issue(1)["labels"])
        self.assertIn("dd-issue-sort:refill", gh.comments_on(1)[1])

    def test_dry_run_changes_nothing(self):
        gh = FakeGh()
        gh.add_issue(1, body="depthdriver/smoke/watch.py")
        make_sorter(gh).sort_issue(gh.issue(1), dry_run=True)
        self.assertEqual(gh.calls, [])
        self.assertEqual(gh.issue(1)["labels"], [])

    def test_sweep_sorts_the_misses_and_leaves_the_sorted(self):
        gh = FakeGh()
        gh.add_issue(1, labels=["bug"], body=form_body())
        gh.add_issue(2, body="depthdriver/smoke/watch.py")
        sorter = make_sorter(gh)
        sorter.sort_issue(gh.issue(1))
        out = dict(sorter.sweep())
        self.assertEqual(out[1], "sorted")
        self.assertEqual(out[2], "sorted")
        self.assertEqual(len(gh.comments_on(1)), 1)
        self.assertEqual(len(gh.comments_on(2)), 1)


class Pieces(unittest.TestCase):
    def test_form_fields_reads_sections_and_no_response(self):
        body = "### State at birth\n\ngated\n\n### Gate\n\n_No response_\n"
        fields = sorter_mod.form_fields(body)
        self.assertEqual(fields["State at birth"], "gated")
        self.assertEqual(fields["Gate"], "")

    def test_gpu_tick_reads_the_checkbox(self):
        self.assertTrue(sorter_mod.gpu_ticked(
            {"GPU": "- [X] This work needs the GPU"}))
        self.assertFalse(sorter_mod.gpu_ticked(
            {"GPU": "- [ ] This work needs the GPU"}))
        self.assertFalse(sorter_mod.gpu_ticked({}))

    def test_named_paths_keeps_only_slash_carrying_code_paths(self):
        body = "see `depthdriver/smoke/watch.py`, watch.py and docs/NOTES.md"
        self.assertEqual(sorter_mod.named_paths(body),
                         ["depthdriver/smoke/watch.py"])

    def test_config_defaults_and_template_rows(self):
        cfg = sorter_mod.parse_config("")
        self.assertNotIn("default_state", cfg)  # retired: no state default stands
        self.assertEqual(cfg["default_desk"], "pool")
        self.assertEqual(cfg["template_rows"]["style-pack"], "Style")
        cfg = sorter_mod.parse_config(
            "default_state: standing\ntemplate_rows:\n  workflow: ComfyUI client\n")
        self.assertNotIn("default_state", cfg)  # a retired key in an old file is inert
        self.assertEqual(cfg["template_rows"]["workflow"], "ComfyUI client")

    def test_config_refuses_a_desk_that_is_not_a_desk(self):
        with self.assertRaises(ValueError):
            sorter_mod.parse_config("default_desk: nobody\n")

    def test_real_settings_file_parses(self):
        cfg = sorter_mod.load_config()
        self.assertEqual(cfg["template_rows"]["benchmark"], "Bench")
        self.assertEqual(cfg["template_rows"]["brick"], "Catalog")


if __name__ == "__main__":
    unittest.main()

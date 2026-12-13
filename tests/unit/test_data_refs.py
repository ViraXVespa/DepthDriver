"""Reference pools: the record block, the families, the verbs, the tree, the sweep.

The minigame's types (hero, slime, coin, lore) are not starter types, so the
shipped plan for them is the two `all` families — identity and detail. The
expressions family is exercised through a game file, which is also how the
two-tier family loading is tested.
"""
import unittest
from pathlib import Path
from unittest import mock

from depthdriver import clip
from depthdriver.config.load import load_game
from depthdriver.config.schema import validate as validate_schema
from depthdriver.data.refs import DERIVED_FRAME_CAP, SOURCES
from depthdriver.core.check import run_check
from depthdriver.core.store import Layout, Store
from depthdriver.data import (add_ref, add_ref_rule, add_signature, all_associations,
                              approve_fill, assemble_refs,
                              association_feed, association_words, associations_for_run,
                              brick_ref_declaration, facet_ref_note, families_with_origin,
                              fill_picture_path, fill_targets, game_families,
                              identity_entries, image_field_problems, ingest_cell_catalog,
                              lift_facet_refs, load_families, place_ref, read_cell_catalog,
                              record_fill,
                              ref_pool_notes, ref_primary_notes,
                              ref_sets, ref_pool_problems, ref_tree, remove_family,
                              remove_ref, remove_ref_rule, remove_signature, rule_feed,
                              rule_words, run_pool,
                              seed_ref, set_family, set_field, set_ref_rules,
                              subject_ref_rules, subject_signatures, type_ref_rules,
                              validate_family,
                              validate_ref_declaration, validate_rule,
                              workflow_ref_declaration)
from tests.helpers import GameCase, REPO

PIC = b"a picture, honestly"


class RefsBase(GameCase):
    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.outside = self.root.parent / "outside"
        self.outside.mkdir()

    def pic(self, name: str, body: bytes = PIC) -> Path:
        path = self.outside / name
        path.write_bytes(body)
        return path

    def pool(self):
        return self.store.load("hero")["refs"]["pool"]

    def fake_frames(self, count=3):
        """A stand-in for video_ingest.extract_frames, in the sampler's
        own shape: writes real PNG frames into the output folder and
        returns its rows, recording the files it was called on — so
        derivation (the cache, the cap, the provenance) is judged
        without ffmpeg in the loop. Returns (patcher, calls)."""
        from PIL import Image
        calls = []

        def extract(src, out_dir, **_controls):
            calls.append(Path(src))
            out_dir = Path(out_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
            rows = []
            for i in range(count):
                name = f"frame-{i + 1:04d}.png"
                Image.new("RGB", (8, 8), (200, 30, 30)).save(out_dir / name)
                rows.append({"n": i + 1, "t": float(i), "file": name,
                             "why": "first" if i == 0 else "diff", "diff": None})
            return rows

        return mock.patch("depthdriver.video_ingest.extract_frames", extract), calls


class RecordShape(RefsBase):
    def test_new_records_start_with_an_empty_pool(self):
        refs = self.store.load("hero")["refs"]
        self.assertEqual(refs, {"pool": [], "ref_rules": [], "slots": [], "sample": None,
                                "fills": [], "design_changes": []})

    def test_a_record_written_before_refs_heals_on_load(self):
        doc = self.store.load("hero")
        del doc["refs"]
        self.store.save(doc, propagate=False)
        self.assertEqual(self.store.load("hero")["refs"]["pool"], [])

    def test_a_pool_entry_without_a_path_is_refused(self):
        doc = self.store.load("hero")
        doc["refs"]["pool"] = [{"family": "identity"}]
        with self.assertRaisesRegex(ValueError, "needs a path"):
            self.store.save(doc, propagate=False)


class Families(RefsBase):
    def test_the_shipped_plan_for_a_made_up_type_is_identity_and_detail(self):
        tree = ref_tree(self.store, "hero", "hero")
        self.assertEqual([f["id"] for f in tree["families"]], ["identity", "detail"])

    def test_a_game_family_plans_for_its_own_types(self):
        (self.game.content).mkdir(exist_ok=True)
        (self.game.content / "ref-families.yaml").write_text(
            "schema: dd.ref-families/1\nfamilies:\n"
            "- id: moods\n  label: Moods\n  types: [hero]\n"
            "  slots:\n  - {id: calm, label: Calm, words: 'calm'}\n", encoding="utf-8")
        tree = ref_tree(self.store, "hero", "hero")
        self.assertEqual([f["id"] for f in tree["families"]], ["identity", "detail", "moods"])

    def test_a_game_family_replaces_a_shipped_one_whole(self):
        (self.game.content).mkdir(exist_ok=True)
        (self.game.content / "ref-families.yaml").write_text(
            "schema: dd.ref-families/1\nfamilies:\n"
            "- id: identity\n  label: Looks\n  types: all\n"
            "  slots:\n  - {id: main, label: Main view, core: true, words: 'the main view'}\n",
            encoding="utf-8")
        fam = [f for f in load_families(self.game)["families"] if f["id"] == "identity"][0]
        self.assertEqual(fam["label"], "Looks")
        self.assertEqual([s["id"] for s in fam["slots"]], ["main"])

    def test_a_game_family_naming_an_unknown_type_is_refused(self):
        (self.game.content).mkdir(exist_ok=True)
        (self.game.content / "ref-families.yaml").write_text(
            "schema: dd.ref-families/1\nfamilies:\n"
            "- id: moods\n  label: Moods\n  types: [dragon]\n"
            "  slots:\n  - {id: calm, label: Calm}\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "unknown type 'dragon'"):
            load_families(self.game)


class Verbs(RefsBase):
    def test_external_source_records_art_made_outside(self):
        """Issue #1216: art made by a generator outside DepthDriver has
        its own source value, and the subject schema lists the same set."""
        import json
        doc = add_ref(self.store, "hero", "hero", self.pic("sheet.png"), source_kind="external")
        self.assertEqual(doc["refs"]["pool"][0]["source"], "external")
        schema = json.loads((REPO / "schemas" / "subject.schema.json").read_text(encoding="utf-8"))
        enum = schema["properties"]["refs"]["properties"]["pool"]["items"]["properties"]["source"]["enum"]
        self.assertEqual(enum, list(SOURCES))

    def test_add_copies_the_picture_into_the_pool_folder(self):
        doc = add_ref(self.store, "hero", "hero", self.pic("sheet.png"))
        entry = doc["refs"]["pool"][0]
        self.assertEqual(entry["path"], "subjects/hero/hero/pool/sheet.png")
        self.assertEqual(entry["source"], "provided")
        self.assertEqual((self.game.content / entry["path"]).read_bytes(), PIC)

    def test_add_a_picture_already_in_the_subject_folder_names_it_in_place(self):
        folder = self.game.content / "subjects" / "hero" / "hero"
        folder.mkdir(parents=True)
        kept = folder / "face.png"
        kept.write_bytes(PIC)
        doc = add_ref(self.store, "hero", "hero", kept, source_kind="kept")
        self.assertEqual(doc["refs"]["pool"][0]["path"], "subjects/hero/hero/face.png")
        self.assertFalse((folder / "pool").exists())

    def test_adding_the_same_picture_twice_changes_nothing(self):
        add_ref(self.store, "hero", "hero", self.pic("sheet.png"), "identity", "front")
        add_ref(self.store, "hero", "hero", self.pic("sheet.png"), "identity", "front")
        self.assertEqual(len(self.pool()), 1)

    def test_adding_a_pooled_picture_at_a_new_place_refuses_and_points_at_place(self):
        add_ref(self.store, "hero", "hero", self.pic("sheet.png"), "identity", "front")
        with self.assertRaisesRegex(ValueError, "place it instead"):
            add_ref(self.store, "hero", "hero", self.pic("sheet.png"))

    def test_two_different_pictures_with_one_name_both_land(self):
        add_ref(self.store, "hero", "hero", self.pic("sheet.png", b"one"))
        add_ref(self.store, "hero", "hero", self.pic("sheet.png", b"two"))
        self.assertEqual([e["path"] for e in self.pool()],
                         ["subjects/hero/hero/pool/sheet.png",
                          "subjects/hero/hero/pool/sheet-2.png"])

    def test_replace_overwrites_the_same_basename(self):
        """Issue #1212: a correction can write new bytes over the pool
        file of the same name. Without replace, the old file stays and
        the new bytes land beside it."""
        add_ref(self.store, "hero", "hero", self.pic("sheet.png", b"one"))
        doc = add_ref(self.store, "hero", "hero", self.pic("sheet.png", b"two"), replace=True)
        self.assertEqual([e["path"] for e in doc["refs"]["pool"]],
                         ["subjects/hero/hero/pool/sheet.png"])
        self.assertEqual((self.game.content / "subjects/hero/hero/pool/sheet.png").read_bytes(), b"two")
        self.assertFalse((self.game.content / "subjects/hero/hero/pool/sheet-2.png").exists())

    def test_replace_refuses_to_move_a_picture_that_sits_elsewhere(self):
        add_ref(self.store, "hero", "hero", self.pic("sheet.png", b"one"), "identity", "front")
        with self.assertRaisesRegex(ValueError, "place it instead"):
            add_ref(self.store, "hero", "hero", self.pic("sheet.png", b"two"), replace=True)
        self.assertEqual((self.game.content / "subjects/hero/hero/pool/sheet.png").read_bytes(), b"one")
        self.assertFalse((self.game.content / "subjects/hero/hero/pool/sheet-2.png").exists())

    def test_add_refuses_what_is_not_a_picture(self):
        with self.assertRaisesRegex(ValueError, "references are pictures"):
            add_ref(self.store, "hero", "hero", self.pic("notes.txt"))

    def test_add_refuses_a_missing_file(self):
        with self.assertRaisesRegex(ValueError, "no picture at"):
            add_ref(self.store, "hero", "hero", self.outside / "gone.png")

    def test_placement_must_be_a_real_slot_of_the_plan(self):
        with self.assertRaisesRegex(ValueError, "does not plan for a hero"):
            add_ref(self.store, "hero", "hero", self.pic("a.png"), "expressions", "happy")
        with self.assertRaisesRegex(ValueError, "has no slot 'top'"):
            add_ref(self.store, "hero", "hero", self.pic("a.png"), "identity", "top")
        with self.assertRaisesRegex(ValueError, "no reference family 'moods'"):
            add_ref(self.store, "hero", "hero", self.pic("a.png"), "moods", "calm")

    def test_place_moves_an_entry_and_back(self):
        add_ref(self.store, "hero", "hero", self.pic("sheet.png"))
        place_ref(self.store, "hero", "hero", "sheet.png", "identity", "side")
        entry = self.pool()[0]
        self.assertEqual((entry["family"], entry["slot"]), ("identity", "side"))
        place_ref(self.store, "hero", "hero", "subjects/hero/hero/pool/sheet.png")
        self.assertNotIn("family", self.pool()[0])

    def test_place_refuses_a_name_the_pool_does_not_hold(self):
        with self.assertRaisesRegex(ValueError, "no ref 'nope.png'"):
            place_ref(self.store, "hero", "hero", "nope.png", "identity", "front")

    def test_remove_takes_a_pool_copy_with_it_but_keeps_subject_art(self):
        add_ref(self.store, "hero", "hero", self.pic("sheet.png"))
        copied = self.game.content / "subjects/hero/hero/pool/sheet.png"
        self.assertTrue(copied.is_file())
        remove_ref(self.store, "hero", "hero", "sheet.png")
        self.assertEqual(self.pool(), [])
        self.assertFalse(copied.exists())
        folder = self.game.content / "subjects" / "hero" / "hero"
        kept = folder / "face.png"
        kept.write_bytes(PIC)
        add_ref(self.store, "hero", "hero", kept, source_kind="kept")
        remove_ref(self.store, "hero", "hero", "face.png")
        self.assertTrue(kept.is_file())

    def test_seed_names_the_sample_and_files_it_under_identity(self):
        add_ref(self.store, "hero", "hero", self.pic("sheet.png"))
        doc = seed_ref(self.store, "hero", "hero", "sheet.png")
        self.assertEqual(doc["refs"]["sample"], "subjects/hero/hero/pool/sheet.png")
        entry = doc["refs"]["pool"][0]
        self.assertEqual((entry["family"], entry["slot"]), ("identity", "front"))

    def test_seed_keeps_a_placed_samples_place_and_removing_it_clears_the_sample(self):
        add_ref(self.store, "hero", "hero", self.pic("sheet.png"), "identity", "side")
        doc = seed_ref(self.store, "hero", "hero", "sheet.png")
        self.assertEqual(doc["refs"]["pool"][0]["slot"], "side")
        doc = remove_ref(self.store, "hero", "hero", "sheet.png")
        self.assertIsNone(doc["refs"]["sample"])


class VideoPool(RefsBase):
    """Issue #1213: pools accepted pictures only, so a subject's motion
    references — an idle loop, a walk cycle — had no pool home: the
    file sat loose in the subject folder, unregistered, invisible to
    the needs map. A video now files like a picture (copied into the
    pool folder, or named where it sits in the subject's folder),
    carries kind: video on its entry, can be slotted and surfaces in
    the tree. A run is fed pictures, so at this stage run_pool leaves
    the video itself out the way it leaves out a superseded picture.

    Stage 1 of the fix (Vira's ruling: "Fix it properly — build the
    consumption path, then test the benefit.") repairs the two harms
    the remedy test demonstrated, replayed below as the A2 and A3
    arms: a video in a slot filled it in the tree while the step
    needing it still read blocked (false fill), and a video seated
    over identity pictures superseded them, recorded a design change
    and stamped the pool stale (supersession damage). Now a video
    fills nothing — the tree's states and gap counts are computed on
    current pictures only — and a video seating supersedes nothing.

    Stage 2 (the VideoConsumption class below) builds the consumption
    path itself: run_pool expands a current video into derived
    frames. Two tests here change their run-read assertions with it —
    the A3 replay and the never-fed test — because a working path
    *adds* the video's frames to a run; what stage 1 pinned, and
    what still holds, is that the seating costs the pictures
    nothing."""

    def vid(self, name: str, body: bytes = b"a video, honestly") -> Path:
        return self.pic(name, body)

    def test_a_video_files_into_the_pool_like_a_picture(self):
        doc = add_ref(self.store, "hero", "hero", self.vid("idle.mp4"))
        entry = doc["refs"]["pool"][-1]
        self.assertTrue(entry["path"].endswith("pool/idle.mp4"), entry)
        self.assertEqual(entry["kind"], "video")
        self.assertTrue((self.game.content / entry["path"]).is_file(), entry["path"])

    def test_a_video_in_the_subject_folder_is_named_where_it_sits(self):
        from depthdriver.data import subject_folder
        folder = subject_folder(self.store, "hero", "hero")
        folder.mkdir(parents=True, exist_ok=True)
        sitting = folder / "ikael-idle.mp4"
        sitting.write_bytes(b"a video, honestly")
        doc = add_ref(self.store, "hero", "hero", sitting)
        entry = doc["refs"]["pool"][-1]
        self.assertTrue(entry["path"].endswith("hero/ikael-idle.mp4"), entry)
        self.assertNotIn("pool/", entry["path"])
        self.assertEqual(entry["kind"], "video")

    def slot(self, tree, family, slot):
        fam = next(f for f in tree["families"] if f["id"] == family)
        return next(s for s in fam["slots"] if s["id"] == slot)

    def test_a_video_can_be_slotted_and_the_tree_shows_it(self):
        add_ref(self.store, "hero", "hero", self.vid("idle.mp4"), "identity", "front")
        tree = ref_tree(self.store, "hero", "hero")
        front = self.slot(tree, "identity", "front")
        # The video is in the slot's entries, visible in the tree —
        # but it fills nothing: front is a core slot and still a gap.
        self.assertEqual([e["kind"] for e in front["entries"]], ["video"])
        self.assertEqual(front["state"], "gap")
        self.assertEqual(tree["pool"][-1]["kind"], "video")

    def test_a2_a_video_in_an_empty_core_slot_fills_nothing(self):
        # Remedy-test arm A2, replayed: the MP4 placed in the empty
        # core slot reported the slot filled and the core-gap count
        # dropped to zero, while the step needing the clip still read
        # blocked. After the fix the gap count does not move.
        before = ref_tree(self.store, "hero", "hero")
        add_ref(self.store, "hero", "hero", self.vid("idle.mp4"), "identity", "front")
        after = ref_tree(self.store, "hero", "hero")
        self.assertEqual(self.slot(after, "identity", "front")["state"], "gap")
        self.assertEqual(after["counts"]["gaps"], before["counts"]["gaps"])
        self.assertEqual(after["counts"]["filled"], before["counts"]["filled"])

    def test_a3_a_video_seated_over_identity_pictures_supersedes_nothing(self):
        # Remedy-test arm A3, replayed: the MP4 seated in the occupied
        # identity/front slot superseded both front pictures, recorded
        # a design change and stamped the remaining refs stale, so
        # every later run lost the front identity references. After
        # the fix the seating changes nothing a run can see.
        add_ref(self.store, "hero", "hero", self.pic("front.png"), "identity", "front")
        add_ref(self.store, "hero", "hero", self.pic("side.png"), "identity", "side")
        fed_before = [e["name"] for e in run_pool(self.store, "hero", "hero")]
        doc = add_ref(self.store, "hero", "hero", self.vid("idle.mp4"),
                      "identity", "front")
        pool = {e["path"].rsplit("/", 1)[-1]: e for e in doc["refs"]["pool"]}
        self.assertNotIn("superseded", pool["front.png"])
        self.assertNotIn("superseded", pool["idle.mp4"])
        self.assertEqual(doc["refs"]["design_changes"], [])
        self.assertFalse(any("predates_design" in e for e in pool.values()), pool)
        patcher, _calls = self.fake_frames()
        with patcher:
            fed_after = run_pool(self.store, "hero", "hero")
        # Stage 2: the run now also gains the video's derived frames —
        # the seating's harm is gone, not the video's presence: both
        # pictures are still fed, in their order, the frames added.
        self.assertEqual([e["name"] for e in fed_after if not e.get("derived_from")],
                         fed_before)
        self.assertTrue(any(e.get("derived_from") for e in fed_after), fed_after)
        tree = ref_tree(self.store, "hero", "hero")
        self.assertEqual(self.slot(tree, "identity", "front")["state"], "filled")

    def test_a_video_seating_supersedes_no_earlier_video_either(self):
        add_ref(self.store, "hero", "hero", self.vid("idle.mp4"), "identity", "front")
        doc = add_ref(self.store, "hero", "hero", self.vid("walk.mp4"),
                      "identity", "front")
        videos = [e for e in doc["refs"]["pool"] if e.get("kind") == "video"]
        self.assertEqual(len(videos), 2)
        self.assertFalse(any("superseded" in e for e in videos), videos)

    def test_a_video_beside_a_picture_is_not_a_doubled_slot_problem(self):
        # The pool check counts current pictures per slot: a current
        # video beside the slot's picture is the record's shape since
        # the supersession guard, not two fillings.
        add_ref(self.store, "hero", "hero", self.pic("front.png"), "identity", "front")
        add_ref(self.store, "hero", "hero", self.vid("idle.mp4"), "identity", "front")
        problems = ref_pool_problems(self.store)
        self.assertFalse(any("more than one current" in p for p in problems),
                         problems)

    def test_a_video_itself_is_never_fed_only_its_frames(self):
        # Stage 2's reading of this stage-1 test: the .mp4 itself is
        # never a run row — a run is fed pictures — but its derived
        # frames are, in its pool place, and the identity layer reads
        # them like the slot's own pictures.
        add_ref(self.store, "hero", "hero", self.pic("sheet.png"))
        add_ref(self.store, "hero", "hero", self.vid("idle.mp4"), "identity", "front")
        patcher, _calls = self.fake_frames()
        with patcher:
            fed = run_pool(self.store, "hero", "hero")
            identity = identity_entries(self.store, "hero", "hero")
        self.assertFalse(any(e["path"].endswith(".mp4") for e in fed), fed)
        self.assertEqual([e["name"] for e in fed if not e.get("derived_from")],
                         ["sheet.png"])
        frames = [e for e in fed if e.get("derived_from")]
        self.assertEqual(len(frames), 3)
        self.assertEqual(identity, frames)

    def test_an_unnamed_video_in_the_pool_folder_is_named_by_the_sweep(self):
        add_ref(self.store, "hero", "hero", self.pic("sheet.png"))
        from depthdriver.data import subject_folder
        pool_dir = subject_folder(self.store, "hero", "hero") / "pool"
        (pool_dir / "stray.mp4").write_bytes(b"a video, honestly")
        notes = ref_pool_notes(self.store)
        self.assertTrue(any("stray.mp4" in p for p in notes), notes)

    def test_a_file_that_is_no_reference_is_still_refused(self):
        with self.assertRaisesRegex(ValueError, "pictures or videos"):
            add_ref(self.store, "hero", "hero", self.pic("notes.txt"))


class VideoConsumption(RefsBase):
    """Issue #1213, stage 2 of the fix: the consumption path. A run is
    fed pictures, so a pooled video reaches one as frames extracted
    from it — run_pool expands each current video entry into derived
    frame rows in the video's own pool place, carrying derived_from
    and at as their provenance. The remedy test's arms are the
    before-state these tests answer: A1 (filed loose) and A2 (seated
    in a slot) left the packet byte-identical to baseline, and A4 (a
    run picking the video by name) refused. Derivation is judged
    with a stand-in sampler (fake_frames) except the last test,
    which runs the real extractor over a real clip."""

    def vid(self, name: str, body: bytes = b"a video, honestly") -> Path:
        return self.pic(name, body)

    def frames_of(self, rows):
        return [e for e in rows if e.get("derived_from")]

    def test_frames_stand_in_the_videos_pool_place_with_provenance(self):
        add_ref(self.store, "hero", "hero", self.pic("sheet.png"))
        doc = add_ref(self.store, "hero", "hero", self.vid("idle.mp4"),
                      "identity", "front", source_kind="kept")
        add_ref(self.store, "hero", "hero", self.pic("side.png"), "identity", "side")
        video_path = doc["refs"]["pool"][1]["path"]
        patcher, calls = self.fake_frames()
        with patcher:
            fed = run_pool(self.store, "hero", "hero")
        self.assertEqual(len(calls), 1)
        # Pool order: the loose picture, then the video's frames where
        # the video sits, then the side picture. The video itself is
        # never a row.
        self.assertEqual([e["name"] for e in fed if not e.get("derived_from")],
                         ["sheet.png", "side.png"])
        self.assertEqual(fed[0]["name"], "sheet.png")
        self.assertEqual(fed[-1]["name"], "side.png")
        frames = self.frames_of(fed)
        self.assertEqual(len(frames), 3)
        self.assertEqual([f["name"] for f in frames],
                         ["frame-0001.png", "frame-0002.png", "frame-0003.png"])
        for frame in frames:
            self.assertEqual(frame["derived_from"], video_path)
            self.assertEqual((frame["family"], frame["slot"]), ("identity", "front"))
            self.assertEqual(frame["source"], "kept")
            self.assertTrue(frame["exists"])
            self.assertTrue(frame["file"].is_file())
            self.assertIn("/pool/frames/", frame["path"])
        # The first frame is the video's first moment, and each frame
        # names its moment in the citation shape.
        self.assertEqual([f["at"] for f in frames], ["00:00", "00:01", "00:02"])

    def test_the_derived_set_is_capped(self):
        add_ref(self.store, "hero", "hero", self.vid("idle.mp4"), "identity", "front")
        patcher, _calls = self.fake_frames(count=7)
        with patcher:
            fed = run_pool(self.store, "hero", "hero")
        frames = self.frames_of(fed)
        self.assertEqual(len(frames), DERIVED_FRAME_CAP)
        self.assertEqual([f["at"] for f in frames],
                         ["00:00", "00:01", "00:02", "00:03"])

    def test_the_packet_gains_the_frames_and_only_the_frames(self):
        add_ref(self.store, "hero", "hero", self.pic("front.png"), "identity", "front")
        add_ref(self.store, "hero", "hero", self.pic("side.png"), "identity", "side")
        baseline = assemble_refs(self.store, "hero", "hero", [])
        doc = add_ref(self.store, "hero", "hero", self.vid("idle.mp4"),
                      "identity", "front")
        video_path = doc["refs"]["pool"][-1]["path"]
        patcher, _calls = self.fake_frames()
        with patcher:
            packet = assemble_refs(self.store, "hero", "hero", [])
        base_paths = [e["path"] for e in baseline["fed"]]
        fed_paths = [e["path"] for e in packet["fed"]]
        self.assertNotEqual(fed_paths, base_paths)
        gained = [p for p in fed_paths if p not in base_paths]
        self.assertEqual(len(gained), 3)
        self.assertTrue(all("/pool/frames/" in p for p in gained), gained)
        # Nothing the baseline fed is lost, and the gained rows carry
        # their provenance into the packet.
        self.assertTrue(all(p in fed_paths for p in base_paths))
        for entry in packet["fed"]:
            if entry["path"] in gained:
                self.assertEqual(entry["derived_from"], video_path)
                self.assertIn("at", entry)

    def test_frames_count_against_the_room(self):
        add_ref(self.store, "hero", "hero", self.vid("idle.mp4"), "identity", "front")
        patcher, _calls = self.fake_frames()
        with patcher:
            packet = assemble_refs(self.store, "hero", "hero", [], room=2)
        self.assertEqual([e["name"] for e in packet["fed"]],
                         ["frame-0001.png", "frame-0002.png"])
        self.assertEqual([e["name"] for e in packet["dropped"]], ["frame-0003.png"])
        self.assertTrue(any("frame-0003.png" in w for w in packet["warnings"]),
                        packet["warnings"])

    def test_a4_the_pick_resolves_a_named_video_to_its_frames(self):
        # Remedy-test arm A4, replayed: a run picking the video by
        # name refused — "no ref 'ikael-idle.mp4' in ikael's pool" —
        # because the pick resolved against a pool the video was
        # excluded from. Now the name resolves to the frames.
        add_ref(self.store, "hero", "hero", self.pic("sheet.png"))
        doc = add_ref(self.store, "hero", "hero", self.vid("idle.mp4"))
        video_path = doc["refs"]["pool"][-1]["path"]
        patcher, _calls = self.fake_frames()
        with patcher:
            by_name = assemble_refs(self.store, "hero", "hero", [], pick=["idle.mp4"])
            by_path = assemble_refs(self.store, "hero", "hero", [], pick=[video_path])
        for packet in (by_name, by_path):
            frames = self.frames_of(packet["fed"])
            self.assertEqual(len(frames), 3)
            self.assertTrue(all(e["chose"] == "pick" for e in frames), packet["fed"])
            self.assertEqual([e["name"] for e in packet["fed"]
                              if not e.get("derived_from")], [])
            with self.assertRaisesRegex(ValueError, "no ref 'nope.mp4'"):
                assemble_refs(self.store, "hero", "hero", [], pick=["nope.mp4"])

    def test_a_drop_naming_a_video_drops_its_frames(self):
        add_ref(self.store, "hero", "hero", self.vid("idle.mp4"), "identity", "front")
        patcher, _calls = self.fake_frames()
        with patcher:
            packet = assemble_refs(self.store, "hero", "hero", [], drop=["idle.mp4"])
            self.assertEqual(packet["fed"], [])
            with self.assertRaisesRegex(ValueError, "named both"):
                assemble_refs(self.store, "hero", "hero", [],
                              pick=["idle.mp4"], drop=["idle.mp4"])

    def test_a_picked_video_trims_to_a_one_slot_room(self):
        # Issue #1585, the headline case: the animation step's workflow
        # takes exactly one reference picture, and the pick of the idle
        # video — its derived frames plus the identity core — refused
        # outright on the no-working-pictures path, so the one step the
        # clip exists for could not consume it at all. The pick now
        # trims the way default selection does: the default gives up
        # first, then the frames' tail, every drop named, and the run
        # leads with the surviving frame, provenance and all.
        add_ref(self.store, "hero", "hero", self.pic("front.png", b"front"),
                "identity", "front")
        add_ref(self.store, "hero", "hero", self.pic("side.png", b"side"),
                "identity", "side")
        doc = add_ref(self.store, "hero", "hero", self.vid("idle.mp4"))
        video_path = doc["refs"]["pool"][-1]["path"]
        patcher, _calls = self.fake_frames(count=2)
        with patcher:
            packet = assemble_refs(self.store, "hero", "hero", [],
                                   pick=["idle.mp4"], room=1, refuse_overflow=True)
        fed = packet["fed"]
        self.assertEqual([e["name"] for e in fed], ["frame-0001.png"])
        self.assertEqual(fed[0]["chose"], "pick")
        self.assertEqual(fed[0]["derived_from"], video_path)
        self.assertEqual(sorted(e["name"] for e in packet["dropped"]),
                         ["frame-0002.png", "front.png", "side.png"])
        self.assertTrue(any("frame-0002.png" in w for w in packet["warnings"]),
                        packet["warnings"])

    def test_a_picked_video_trims_in_pool_order_at_three_slots(self):
        # The issue's multi-slot shape: two frames plus a three-picture
        # identity core is five against three slots. The trim gives up
        # the default from the bottom before it touches the pick, so
        # both frames stand in pool order and the identity's front
        # still leads what is left of the core.
        add_ref(self.store, "hero", "hero", self.pic("front.png", b"front"),
                "identity", "front")
        add_ref(self.store, "hero", "hero", self.pic("side.png", b"side"),
                "identity", "side")
        add_ref(self.store, "hero", "hero", self.pic("back.png", b"back"),
                "identity", "back")
        add_ref(self.store, "hero", "hero", self.vid("idle.mp4"))
        patcher, _calls = self.fake_frames(count=2)
        with patcher:
            packet = assemble_refs(self.store, "hero", "hero", [],
                                   pick=["idle.mp4"], room=3, refuse_overflow=True)
        self.assertEqual([e["name"] for e in packet["fed"]],
                         ["frame-0001.png", "frame-0002.png", "front.png"])
        self.assertEqual(sorted(e["name"] for e in packet["dropped"]),
                         ["back.png", "side.png"])

    def test_a_drop_names_one_frame_of_a_picked_video(self):
        # Issue #1585, shape A: the escape hatch learns frames. A drop
        # naming one derived frame of a picked video wins for exactly
        # that frame — before the fix it refused as both-ways, because
        # the frame matched the pick it arrived through. Dropping both
        # frames leaves the pick contributing nothing, with no refusal.
        add_ref(self.store, "hero", "hero", self.pic("front.png", b"front"),
                "identity", "front")
        add_ref(self.store, "hero", "hero", self.vid("idle.mp4"))
        patcher, _calls = self.fake_frames(count=2)
        with patcher:
            packet = assemble_refs(self.store, "hero", "hero", [],
                                   pick=["idle.mp4"], drop=["frame-0002.png"],
                                   room=3, refuse_overflow=True)
            both = assemble_refs(self.store, "hero", "hero", [],
                                 pick=["idle.mp4"],
                                 drop=["frame-0001.png", "frame-0002.png"],
                                 room=3, refuse_overflow=True)
        self.assertEqual([e["name"] for e in packet["fed"]],
                         ["frame-0001.png", "front.png"])
        self.assertEqual([e["name"] for e in both["fed"]], ["front.png"])

    def test_pictures_named_one_by_one_still_refuse_beside_a_video_pick(self):
        # The refusal B leaves standing: pictures the caller named one
        # by one, beside the video, that alone outnumber the room must
        # lead as named — no fitting of the expansion can put them
        # there, so the run refuses and names them.
        add_ref(self.store, "hero", "hero", self.pic("grin.png", b"grin"))
        add_ref(self.store, "hero", "hero", self.pic("loose.png", b"loose"))
        add_ref(self.store, "hero", "hero", self.vid("idle.mp4"))
        patcher, _calls = self.fake_frames(count=2)
        with patcher:
            with self.assertRaisesRegex(ValueError, "named one by one"):
                assemble_refs(self.store, "hero", "hero", [],
                              pick=["idle.mp4", "grin.png", "loose.png"],
                              room=1, refuse_overflow=True)

    def test_a_named_picture_survives_a_picked_videos_frames(self):
        # Issue #1702: the trim walked the pick layer from the back, so
        # a picture the caller named one by one, sitting after a picked
        # video in the pick's order, was dropped before the video's
        # derived frames — the caller's own words gave way to an
        # expansion the system chose. The frames' tail now gives way
        # first: the derived frames (the sampler offers five;
        # derivation caps them at four) plus the named picture against
        # three slots feeds the first two frames and the picture, and
        # names the two dropped frames.
        add_ref(self.store, "hero", "hero", self.pic("grin.png", b"grin"))
        add_ref(self.store, "hero", "hero", self.vid("idle.mp4"))
        patcher, _calls = self.fake_frames(count=5)
        with patcher:
            packet = assemble_refs(self.store, "hero", "hero", [],
                                   pick=["idle.mp4", "grin.png"],
                                   room=3, refuse_overflow=True)
        self.assertEqual([e["name"] for e in packet["fed"]],
                         ["frame-0001.png", "frame-0002.png", "grin.png"])
        self.assertEqual([e["name"] for e in packet["dropped"]],
                         ["frame-0003.png", "frame-0004.png"])
        for name in ("frame-0003.png", "frame-0004.png"):
            self.assertTrue(any(name in w for w in packet["warnings"]),
                            packet["warnings"])

    def test_a_named_picture_survives_regardless_of_pick_order(self):
        # The same assembly with the picture named first: the survivors
        # are the picture and the frames' head either way — the pick's
        # order never decides whether a named picture stands.
        add_ref(self.store, "hero", "hero", self.pic("grin.png", b"grin"))
        add_ref(self.store, "hero", "hero", self.vid("idle.mp4"))
        patcher, _calls = self.fake_frames(count=5)
        with patcher:
            packet = assemble_refs(self.store, "hero", "hero", [],
                                   pick=["grin.png", "idle.mp4"],
                                   room=3, refuse_overflow=True)
        self.assertEqual([e["name"] for e in packet["fed"]],
                         ["grin.png", "frame-0001.png", "frame-0002.png"])
        self.assertEqual([e["name"] for e in packet["dropped"]],
                         ["frame-0003.png", "frame-0004.png"])

    def test_a_named_picture_survives_on_the_plain_trim_too(self):
        # The non-refusing trim shares the order: the default still
        # gives up before every pick entry, and inside the pick the
        # frames' tail goes before the named picture.
        add_ref(self.store, "hero", "hero", self.pic("front.png", b"front"),
                "identity", "front")
        add_ref(self.store, "hero", "hero", self.pic("grin.png", b"grin"))
        add_ref(self.store, "hero", "hero", self.vid("idle.mp4"))
        patcher, _calls = self.fake_frames(count=5)
        with patcher:
            packet = assemble_refs(self.store, "hero", "hero", [],
                                   pick=["idle.mp4", "grin.png"], room=3)
        self.assertEqual([e["name"] for e in packet["fed"]],
                         ["frame-0001.png", "frame-0002.png", "grin.png"])
        self.assertEqual(sorted(e["name"] for e in packet["dropped"]),
                         ["frame-0003.png", "frame-0004.png", "front.png"])

    def test_a_superseded_video_derives_nothing(self):
        add_ref(self.store, "hero", "hero", self.vid("idle.mp4"), "identity", "front")
        doc = add_ref(self.store, "hero", "hero", self.pic("front.png"),
                      "identity", "front")
        video = next(e for e in doc["refs"]["pool"] if e.get("kind") == "video")
        self.assertIn("superseded", video)
        patcher, calls = self.fake_frames()
        with patcher:
            fed = run_pool(self.store, "hero", "hero")
        self.assertEqual(calls, [])
        self.assertEqual([e["name"] for e in fed], ["front.png"])

    def test_a_missing_video_derives_nothing_and_is_named(self):
        doc = add_ref(self.store, "hero", "hero", self.vid("idle.mp4"),
                      "identity", "front")
        video_path = doc["refs"]["pool"][-1]["path"]
        (self.game.content / video_path).unlink()
        fed = run_pool(self.store, "hero", "hero")
        # The video stays in the read as itself, not there — no frames.
        self.assertEqual(len(fed), 1)
        self.assertEqual(fed[0]["path"], video_path)
        self.assertFalse(fed[0]["exists"])
        self.assertNotIn("derived_from", fed[0])
        packet = assemble_refs(self.store, "hero", "hero", [])
        self.assertEqual(packet["fed"], [])
        self.assertTrue(any("idle.mp4" in w and "not there" in w
                            for w in packet["warnings"]), packet["warnings"])
        with self.assertRaisesRegex(ValueError, "names a file that is not there"):
            assemble_refs(self.store, "hero", "hero", [], pick=["idle.mp4"])

    def test_an_unreadable_video_refuses_the_read_in_plain_words(self):
        add_ref(self.store, "hero", "hero", self.vid("idle.mp4"), "identity", "front")
        with self.assertRaisesRegex(ValueError, "could not be read for the frames"):
            run_pool(self.store, "hero", "hero")

    def test_the_cache_is_reused_and_a_byte_replacement_rederives(self):
        from depthdriver.data import subject_folder
        doc = add_ref(self.store, "hero", "hero", self.vid("idle.mp4"))
        video_path = doc["refs"]["pool"][-1]["path"]
        patcher, calls = self.fake_frames()
        with patcher:
            first = run_pool(self.store, "hero", "hero")
            second = run_pool(self.store, "hero", "hero")
            self.assertEqual(len(calls), 1)
            self.assertEqual([e["path"] for e in first], [e["path"] for e in second])
            # The cached frames are the pool folder's own machinery:
            # the sweep that names unnamed pool files stays silent.
            notes = ref_pool_notes(self.store)
            self.assertFalse(any("frame-" in n for n in notes), notes)
            pool_copy = self.game.content / video_path
            pool_copy.write_bytes(b"a different, longer video, honestly")
            third = run_pool(self.store, "hero", "hero")
        self.assertEqual(len(calls), 2)
        self.assertNotEqual([e["path"] for e in third], [e["path"] for e in first])
        frames_root = subject_folder(self.store, "hero", "hero") / "pool" / "frames"
        self.assertEqual(len([d for d in frames_root.iterdir() if d.is_dir()]), 2)

    def test_removing_a_video_drops_its_frame_cache(self):
        from depthdriver.data import subject_folder
        add_ref(self.store, "hero", "hero", self.vid("idle.mp4"))
        patcher, _calls = self.fake_frames()
        with patcher:
            run_pool(self.store, "hero", "hero")
        frames_root = subject_folder(self.store, "hero", "hero") / "pool" / "frames"
        self.assertTrue(any(d.is_dir() for d in frames_root.iterdir()))
        remove_ref(self.store, "hero", "hero", "idle.mp4")
        self.assertEqual([d for d in frames_root.iterdir() if d.is_dir()], [])

    def test_a2_a_video_in_a_core_slot_feeds_its_step_but_fills_nothing(self):
        # Remedy-test arm A2, replayed against the working path: the
        # video sits in the empty core slot actions/idle. The tree
        # still reports the gap (stage 1: derivation is a run read,
        # not a fill), and a Situation naming the slot now feeds the
        # run the video's frames — before the fix it fed nothing and
        # the step read blocked on a slot the tree called filled.
        (self.game.content).mkdir(exist_ok=True)
        (self.game.content / "ref-families.yaml").write_text(
            "schema: dd.ref-families/1\nfamilies:\n"
            "- id: actions\n  label: Actions\n  types: [hero]\n"
            "  slots:\n  - {id: idle, label: Idle, core: true, words: 'standing idle'}\n",
            encoding="utf-8")
        before = ref_tree(self.store, "hero", "hero")
        add_ref(self.store, "hero", "hero", self.vid("idle.mp4"), "actions", "idle")
        tree = ref_tree(self.store, "hero", "hero")
        actions = next(f for f in tree["families"] if f["id"] == "actions")
        self.assertEqual(actions["slots"][0]["state"], "gap")
        self.assertEqual(tree["counts"]["gaps"], before["counts"]["gaps"])
        self.assertEqual(tree["counts"]["filled"], before["counts"]["filled"])
        patcher, _calls = self.fake_frames()
        with patcher:
            feed = rule_feed(self.store, "hero", "hero",
                             {"when": {"step": "portrait"}, "use": ["actions/idle"]})
        self.assertEqual(feed["empty"], [])
        self.assertEqual(len(feed["fed"]), 3)
        self.assertTrue(all(e.get("derived_from") for e in feed["fed"]), feed)
        self.assertTrue(all((e["family"], e["slot"]) == ("actions", "idle")
                            for e in feed["fed"]), feed)


@unittest.skipUnless(clip.have_ffmpeg(), "ffmpeg not installed")
class VideoConsumptionRealClip(RefsBase):
    """The real extractor over a real clip: two solid segments (red,
    then blue, two seconds each), so the sampler's controls have a
    known change at a known time — the first frame, then the cut."""

    def make_clip(self, path: Path) -> Path:
        args = []
        for colour in ("red", "blue"):
            args += ["-f", "lavfi", "-i",
                     f"color=c={colour}:size=160x90:rate=12:duration=2"]
        args += ["-filter_complex", "[0][1]concat=n=2:v=1:a=0",
                 "-pix_fmt", "yuv420p", "-c:v", "libx264", str(path)]
        clip.run(args)
        return path

    def test_a_real_video_derives_real_frames(self):
        from PIL import Image
        clip_file = self.make_clip(self.outside / "idle.mp4")
        add_ref(self.store, "hero", "hero", clip_file, "identity", "front")
        fed = run_pool(self.store, "hero", "hero")
        frames = [e for e in fed if e.get("derived_from")]
        self.assertEqual([f["name"] for f in frames],
                         ["frame-0001.png", "frame-0002.png"])
        self.assertEqual([f["at"] for f in frames], ["00:00", "00:02"])
        with Image.open(frames[0]["file"]) as im:
            r, _g, b = im.convert("RGB").getpixel((5, 5))
        self.assertGreater(r, 150)
        self.assertLess(b, 100)
        with Image.open(frames[1]["file"]) as im:
            r, _g, b = im.convert("RGB").getpixel((5, 5))
        self.assertGreater(b, 150)
        self.assertLess(r, 100)
        # And the packet a run is fed carries them, provenance and all.
        packet = assemble_refs(self.store, "hero", "hero", [])
        gained = [e for e in packet["fed"] if e.get("derived_from")]
        self.assertEqual(len(gained), 2)
        self.assertTrue(all(e["derived_from"].endswith("pool/idle.mp4")
                            for e in gained), gained)


class Tree(RefsBase):
    def test_slot_states_come_from_the_plan_and_the_pool(self):
        add_ref(self.store, "hero", "hero", self.pic("front.png"), "identity", "front")
        add_ref(self.store, "hero", "hero", self.pic("loose.png"))
        tree = ref_tree(self.store, "hero", "hero")
        identity = tree["families"][0]
        states = {s["id"]: s["state"] for s in identity["slots"]}
        self.assertEqual(states, {"front": "filled", "side": "gap", "back": "proposed",
                                  "three-quarter": "proposed"})
        self.assertEqual([e["path"] for e in tree["loose"]],
                         ["subjects/hero/hero/pool/loose.png"])
        self.assertEqual(tree["counts"], {"pool": 2, "filled": 1, "gaps": 1, "proposed": 7,
                                          "awaiting": 0, "stale": 0})

    def test_an_entry_says_whether_its_file_is_there(self):
        add_ref(self.store, "hero", "hero", self.pic("front.png"), "identity", "front")
        (self.game.content / "subjects/hero/hero/pool/front.png").unlink()
        tree = ref_tree(self.store, "hero", "hero")
        self.assertFalse(tree["pool"][0]["exists"])


class Sweep(RefsBase):
    def test_a_missing_pool_file_is_a_problem(self):
        add_ref(self.store, "hero", "hero", self.pic("front.png"), "identity", "front")
        (self.game.content / "subjects/hero/hero/pool/front.png").unlink()
        problems = ref_pool_problems(self.store)
        self.assertEqual(len(problems), 1)
        self.assertIn("names a file that is not there", problems[0])

    def test_an_unnamed_picture_in_the_pool_folder_is_a_note(self):
        pool_dir = self.game.content / "subjects" / "hero" / "hero" / "pool"
        pool_dir.mkdir(parents=True)
        (pool_dir / "stray.png").write_bytes(PIC)
        notes = ref_pool_notes(self.store)
        self.assertEqual(len(notes), 1)
        self.assertIn("no ref names it", notes[0])

    def test_check_reports_the_pool_sweep(self):
        add_ref(self.store, "hero", "hero", self.pic("front.png"), "identity", "front")
        (self.game.content / "subjects/hero/hero/pool/front.png").unlink()
        texts = [e["text"] for e in run_check(self.game)["entries"] if e["kind"] == "problem"]
        self.assertTrue(any("ref subjects/hero/hero/pool/front.png" in t for t in texts), texts)

    def test_a_pool_only_subject_is_flagged_for_no_primary(self):
        add_ref(self.store, "hero", "hero", self.pic("crop-a.png"))
        add_ref(self.store, "hero", "hero", self.pic("crop-b.png"))
        notes = ref_primary_notes(self.store)
        self.assertEqual(len(notes), 1)
        self.assertIn("hero/hero", notes[0])
        self.assertIn("no primary (identity) reference", notes[0])

    def test_a_designated_primary_is_not_flagged(self):
        add_ref(self.store, "hero", "hero", self.pic("front.png"), "identity", "front")
        add_ref(self.store, "hero", "hero", self.pic("crop.png"))
        self.assertEqual(ref_primary_notes(self.store), [])

    def test_a_subject_with_no_refs_is_not_flagged(self):
        self.assertEqual(ref_primary_notes(self.store), [])

    def test_a_type_the_identity_family_does_not_plan_for_is_not_flagged(self):
        (self.game.content).mkdir(exist_ok=True)
        (self.game.content / "ref-families.yaml").write_text(
            "schema: dd.ref-families/1\nfamilies:\n"
            "- id: identity\n  label: Identity\n  types: [hero]\n"
            "  slots:\n  - {id: front, label: Front, core: true, words: 'the front'}\n",
            encoding="utf-8")
        self.store.create("slime", "Slime", "slime")
        add_ref(self.store, "slime", "slime", self.pic("blob.png"))
        add_ref(self.store, "hero", "hero", self.pic("crop.png"))
        notes = ref_primary_notes(self.store)
        self.assertEqual(len(notes), 1)
        self.assertIn("hero/hero", notes[0])

    def test_check_reports_the_primary_note(self):
        add_ref(self.store, "hero", "hero", self.pic("crop.png"))
        texts = [e["text"] for e in run_check(self.game)["entries"] if e["kind"] == "note"]
        self.assertTrue(any("no primary (identity) reference" in t for t in texts), texts)


def run(*argv):
    import io
    from contextlib import redirect_stdout

    from depthdriver.cli.main import main
    out = io.StringIO()
    with redirect_stdout(out):
        code = main(list(argv))
    return code, out.getvalue()


class Cli(RefsBase):
    def test_the_whole_hand_flow_from_the_command_line(self):
        pic = self.pic("sheet.png")
        code, out = run("data", "refs-add", "--game", str(self.root), "hero/hero", str(pic),
                        "--family", "identity", "--slot", "front")
        self.assertEqual(code, 0, out)
        self.assertIn("subjects/hero/hero/pool/sheet.png", out)
        code, out = run("data", "refs-seed", "--game", str(self.root), "hero/hero", "sheet.png")
        self.assertEqual(code, 0, out)
        code, out = run("data", "refs", "--game", str(self.root), "hero/hero")
        self.assertEqual(code, 0, out)
        self.assertIn("Front: sheet.png", out)
        self.assertIn("Side: gap", out)
        code, out = run("data", "refs-place", "--game", str(self.root), "hero/hero", "sheet.png")
        self.assertEqual(code, 0, out)
        self.assertIn("loose pool", out)
        code, out = run("data", "refs-remove", "--game", str(self.root), "hero/hero", "sheet.png")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.pool(), [])

    def test_replace_from_the_command_line_overwrites_the_named_file(self):
        first = self.pic("sheet.png", b"one")
        self.assertEqual(run("data", "refs-add", "--game", str(self.root), "hero/hero", str(first))[0], 0)
        code, out = run("data", "refs-add", "--game", str(self.root), "hero/hero",
                        str(self.pic("sheet.png", b"two")), "--replace")
        self.assertEqual(code, 0, out)
        self.assertIn("replaced subjects/hero/hero/pool/sheet.png", out)
        self.assertNotIn("sheet-2", out)
        self.assertEqual((self.game.content / "subjects/hero/hero/pool/sheet.png").read_bytes(), b"two")

    def test_a_refusal_prints_plain_words_and_exits_1(self):
        code, out = run("data", "refs-add", "--game", str(self.root), "hero/hero",
                        str(self.outside / "gone.png"))
        self.assertEqual(code, 1)
        self.assertIn("no picture at", out)


class Mcp(RefsBase):
    def call(self, name, args=None, write=False):
        import io
        import json

        from depthdriver.mcp.server import serve
        from depthdriver.studio.backend import Backend
        from tests.helpers import mcp_route

        name, args = mcp_route(name, args)
        req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": name, "arguments": args or {}}}
        out = io.StringIO()
        serve(Backend(self.game), write=write, inp=io.StringIO(json.dumps(req) + "\n"), out=out)
        row = json.loads(out.getvalue().splitlines()[0])
        content = row["result"]["content"]
        if row["result"].get("isError"):
            return {"isError": True, "text": content[0]["text"]}
        return json.loads(content[0]["text"])

    def test_refs_reads_the_tree_and_writes_need_write_mode(self):
        tree = self.call("refs", {"type": "hero", "id": "hero"})
        self.assertEqual([f["id"] for f in tree["families"]], ["identity", "detail"])
        refused = self.call("refs_add", {"type": "hero", "id": "hero",
                                         "file": str(self.pic("sheet.png"))})
        self.assertTrue(refused.get("isError"), refused)
        self.assertEqual(self.pool(), [])
        doc = self.call("refs_add", {"type": "hero", "id": "hero",
                                     "file": str(self.pic("sheet.png")),
                                     "family": "identity", "slot": "front"}, write=True)
        self.assertEqual(doc["refs"]["pool"][0]["path"], "subjects/hero/hero/pool/sheet.png")
        doc = self.call("refs_seed", {"type": "hero", "id": "hero", "name": "sheet.png"}, write=True)
        self.assertEqual(doc["refs"]["sample"], "subjects/hero/hero/pool/sheet.png")
        doc = self.call("refs_remove", {"type": "hero", "id": "hero", "name": "sheet.png"}, write=True)
        self.assertEqual(doc["refs"]["pool"], [])

    def test_replace_overwrites_through_the_tool(self):
        self.call("refs_add", {"type": "hero", "id": "hero",
                               "file": str(self.pic("sheet.png", b"one"))}, write=True)
        doc = self.call("refs_add", {"type": "hero", "id": "hero",
                                     "file": str(self.pic("sheet.png", b"two")),
                                     "replace": True}, write=True)
        self.assertEqual([e["path"] for e in doc["refs"]["pool"]],
                         ["subjects/hero/hero/pool/sheet.png"])
        self.assertEqual((self.game.content / "subjects/hero/hero/pool/sheet.png").read_bytes(), b"two")


class Studio(RefsBase):
    def backend(self):
        from depthdriver.studio.backend import Backend
        return Backend(self.game)

    def test_the_subject_payload_carries_the_tree(self):
        payload = self.backend().show("hero")
        self.assertEqual([f["id"] for f in payload["refs"]["families"]], ["identity", "detail"])
        self.assertEqual(payload["refs"]["counts"]["pool"], 0)

    def test_an_upload_joins_the_pool_placed_and_the_scratch_is_gone(self):
        import base64

        b = self.backend()
        body = {"filename": "sheet.png", "data": base64.b64encode(PIC).decode(),
                "family": "identity", "slot": "front"}
        payload = b.refs_add_upload("hero", body)
        identity = payload["refs"]["families"][0]
        front = identity["slots"][0]
        self.assertEqual(front["state"], "filled")
        entry = front["entries"][0]
        self.assertEqual(entry["source"], "provided")
        self.assertTrue(entry["file"].endswith("subjects/hero/hero/pool/sheet.png"))
        self.assertFalse((b.wip() / "ref-upload" / "hero" / "sheet.png").exists())

    def test_a_kept_picture_is_offered_and_joins_where_it_sits(self):
        folder = self.game.content / "subjects" / "hero" / "hero"
        folder.mkdir(parents=True)
        (folder / "face.png").write_bytes(PIC)
        b = self.backend()
        payload = b.show("hero")
        self.assertEqual([a["name"] for a in payload["refs"]["addable"]], ["face.png"])
        payload = b.refs_add_kept("hero", {"path": payload["refs"]["addable"][0]["path"]})
        self.assertEqual(payload["refs"]["pool"][0]["source"], "kept")
        self.assertEqual(payload["refs"]["addable"], [])

    def test_seed_place_remove_through_the_backend(self):
        import base64

        b = self.backend()
        b.refs_add_upload("hero", {"filename": "sheet.png",
                                   "data": base64.b64encode(PIC).decode()})
        payload = b.refs_seed("hero", {"name": "sheet.png"})
        self.assertEqual(payload["refs"]["sample"], "subjects/hero/hero/pool/sheet.png")
        payload = b.refs_place("hero", {"name": "sheet.png"})
        self.assertEqual(payload["refs"]["loose"][0]["path"],
                         "subjects/hero/hero/pool/sheet.png")
        payload = b.refs_remove("hero", {"name": "sheet.png"})
        self.assertEqual(payload["refs"]["pool"], [])
        self.assertIsNone(payload["refs"]["sample"])

    def test_practice_mode_display_paths_point_at_the_simulated_folder(self):
        import base64

        from depthdriver.studio.sim import SimBackend
        sim = SimBackend(self.game)
        sim.store.create("hero", "Hero", "hero")
        payload = sim.refs_add_upload("hero", {"filename": "sheet.png",
                                               "data": base64.b64encode(PIC).decode(),
                                               "family": "identity", "slot": "front"})
        entry = payload["refs"]["families"][0]["slots"][0]["entries"][0]
        self.assertTrue(entry["exists"])
        self.assertIn("_sim", entry["file"])
        self.assertTrue((self.root / entry["file"]).is_file())

    def test_the_routes_answer(self):
        import base64

        from depthdriver.studio.server import make_api
        api = make_api(self.game, False)
        status, payload = api.handle("POST", "/api/studio/subjects/hero/refs/upload",
                                     {"filename": "sheet.png",
                                      "data": base64.b64encode(PIC).decode(),
                                      "family": "identity", "slot": "front"})
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["refs"]["counts"]["filled"], 1)
        status, payload = api.handle("POST", "/api/studio/subjects/hero/refs/place",
                                     {"name": "sheet.png", "family": "expressions", "slot": "happy"})
        self.assertEqual(status, 400)
        self.assertIn("does not plan for a hero", payload["error"])


class Assembly(RefsBase):
    """Slice 2: the layers a run is fed from, and what the assembly refuses."""

    def seed_pool(self):
        add_ref(self.store, "hero", "hero", self.pic("front.png", b"front"), "identity", "front")
        add_ref(self.store, "hero", "hero", self.pic("side.png", b"side"), "identity", "side")
        add_ref(self.store, "hero", "hero", self.pic("grin.png", b"grin"), "detail", "face")
        add_ref(self.store, "hero", "hero", self.pic("loose.png", b"loose"))

    def style(self, name="look.png"):
        path = self.store.lay.subjects.parent / "styles" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"style")
        return path

    def fed_names(self, out):
        return [(e["name"], e["chose"]) for e in out["fed"]]

    def test_the_default_is_the_identity_entries_in_plan_order(self):
        self.seed_pool()
        out = assemble_refs(self.store, "hero", "hero", [])
        self.assertEqual(self.fed_names(out), [("front.png", "default"), ("side.png", "default")])
        self.assertEqual(out["dropped"], [])
        self.assertEqual([e["name"] for e in identity_entries(self.store, "hero", "hero")],
                         ["front.png", "side.png"])
        self.assertEqual([e["name"] for e in run_pool(self.store, "hero", "hero")],
                         ["front.png", "side.png", "grin.png", "loose.png"])

    def test_the_pick_leads_and_the_style_lock_is_the_floor(self):
        self.seed_pool()
        out = assemble_refs(self.store, "hero", "hero", [self.style()], pick=["grin.png"])
        self.assertEqual(self.fed_names(out), [("grin.png", "pick"), ("front.png", "default"),
                                               ("side.png", "default"), ("look.png", "style")])
        style = out["fed"][-1]
        self.assertEqual(style["path"], "styles/look.png")
        self.assertIsNone(style["family"])

    def test_a_picture_named_by_two_layers_is_fed_once_to_the_higher(self):
        self.seed_pool()
        front_file = run_pool(self.store, "hero", "hero")[0]["file"]
        out = assemble_refs(self.store, "hero", "hero", [front_file])
        self.assertEqual(self.fed_names(out), [("front.png", "default"), ("side.png", "default")])
        out = assemble_refs(self.store, "hero", "hero", [], pick=["front.png"])
        self.assertEqual(self.fed_names(out), [("front.png", "pick"), ("side.png", "default")])

    def test_a_drop_leaves_a_ref_out_of_this_assembly_only(self):
        self.seed_pool()
        out = assemble_refs(self.store, "hero", "hero", [self.style()],
                            drop=["side.png", "look.png"])
        self.assertEqual(self.fed_names(out), [("front.png", "default")])
        # The pool underneath is untouched: the next assembly feeds them again.
        out = assemble_refs(self.store, "hero", "hero", [self.style()])
        self.assertEqual(len(out["fed"]), 3)

    def test_trimming_drops_from_the_bottom_and_names_every_drop(self):
        self.seed_pool()
        out = assemble_refs(self.store, "hero", "hero", [self.style()],
                            pick=["grin.png"], room=2)
        self.assertEqual(self.fed_names(out), [("grin.png", "pick"), ("front.png", "default")])
        self.assertEqual([e["name"] for e in out["dropped"]], ["side.png", "look.png"])
        self.assertEqual(out["warnings"], [
            "side.png was left out of this run — the workflow takes 2 reference picture(s)",
            "look.png was left out of this run — the workflow takes 2 reference picture(s)",
        ])

    def test_the_refusal_when_pick_and_identity_alone_outnumber_the_room(self):
        self.seed_pool()
        with self.assertRaisesRegex(ValueError, "takes 1 reference picture"):
            assemble_refs(self.store, "hero", "hero", [self.style()],
                          pick=["grin.png"], room=1, refuse_overflow=True)

    def test_no_refusal_without_the_flag_the_overflow_just_trims(self):
        self.seed_pool()
        out = assemble_refs(self.store, "hero", "hero", [], room=1)
        self.assertEqual(self.fed_names(out), [("front.png", "default")])
        self.assertEqual([e["name"] for e in out["dropped"]], ["side.png"])

    def test_a_pick_naming_no_pool_entry_refuses(self):
        self.seed_pool()
        with self.assertRaisesRegex(ValueError, "no ref 'nope.png' in hero's pool"):
            assemble_refs(self.store, "hero", "hero", [], pick=["nope.png"])

    def test_a_pick_whose_file_is_not_there_refuses(self):
        self.seed_pool()
        run_pool(self.store, "hero", "hero")[0]["file"].unlink()
        with self.assertRaisesRegex(ValueError, "would be fed a hole"):
            assemble_refs(self.store, "hero", "hero", [], pick=["front.png"])

    def test_a_missing_default_file_is_skipped_with_a_warning(self):
        self.seed_pool()
        run_pool(self.store, "hero", "hero")[1]["file"].unlink()
        out = assemble_refs(self.store, "hero", "hero", [])
        self.assertEqual(self.fed_names(out), [("front.png", "default")])
        self.assertEqual(len(out["warnings"]), 1)
        self.assertIn("side.png", out["warnings"][0])

    def test_a_name_in_both_the_pick_and_the_drop_refuses(self):
        self.seed_pool()
        with self.assertRaisesRegex(ValueError, "named both to use and to leave out"):
            assemble_refs(self.store, "hero", "hero", [], pick=["front.png"], drop=["front.png"])

    def test_a_drop_naming_nothing_the_run_would_be_fed_refuses(self):
        self.seed_pool()
        with self.assertRaisesRegex(ValueError, "nothing to leave out"):
            assemble_refs(self.store, "hero", "hero", [], drop=["loose.png"])

    def test_a_bogus_name_beside_a_real_drop_name_refuses(self):
        self.seed_pool()
        with self.assertRaisesRegex(ValueError, "no ref 'bogus.png'"):
            assemble_refs(self.store, "hero", "hero", [], drop=["front.png", "bogus.png"])


class RulesBase(Assembly):
    """Slice 3 fixture: hero gains an expressions family through a game file
    (the way the Families tests exercise the two-tier loading), with one
    expression in the pool."""

    def seed_rules_pool(self):
        (self.game.content).mkdir(exist_ok=True)
        (self.game.content / "ref-families.yaml").write_text(
            "schema: dd.ref-families/1\nfamilies:\n"
            "- id: expressions\n  label: Expressions\n  types: [hero]\n"
            "  slots:\n  - {id: happy, label: Happy, words: 'a happy face'}\n"
            "  - {id: grin, label: Grin, words: 'a wide grin'}\n", encoding="utf-8")
        self.seed_pool()
        add_ref(self.store, "hero", "hero", self.pic("happy.png", b"happy"),
                "expressions", "happy")

    def with_type_rule(self, rule_yaml: str):
        """Give the hero type a Situation of its own, in its declaration."""
        path = self.game.content / "types" / "hero.yaml"
        path.write_text(path.read_text(encoding="utf-8") + "\n" + rule_yaml, encoding="utf-8")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))


class Rules(RulesBase):
    def test_a_rule_reads_in_words(self):
        self.seed_rules_pool()
        self.assertEqual(
            rule_words(self.game, "hero", {"when": {"step": "body"},
                                           "use": ["expressions", "identity"]}),
            "When the run is the body step, use Expressions, then Identity.")
        self.assertEqual(
            rule_words(self.game, "hero", {"when": {"kind": "edit"},
                                           "use": ["expressions/happy"]}),
            "When the run makes changing pictures, use Expressions — Happy.")
        words = rule_words(self.game, "hero", {"when": {"workflow": "klein-base-4b"},
                                               "use": ["detail"]})
        self.assertTrue(words.startswith("When the run uses the "), words)
        self.assertTrue(words.endswith(", use Detail."), words)

    def test_validation_refuses_in_plain_words(self):
        self.seed_rules_pool()
        cases = [
            (None, "a Situation is an object with a when and a use"),
            ({"when": {}, "use": ["identity"]}, "a Situation needs a when"),
            ({"when": {"step": "body"}, "use": []}, "a Situation needs a use"),
            ({"when": {"mood": "happy"}, "use": ["identity"]}, "not 'mood'"),
            ({"when": {"step": "dance"}, "use": ["identity"]}, "no step 'dance'"),
            ({"when": {"kind": "smell"}, "use": ["identity"]}, "no kind of run is called 'smell'"),
            ({"when": {"workflow": "nope"}, "use": ["identity"]}, "no workflow is called 'nope'"),
            ({"when": {"step": "body"}, "use": ["moods"]}, "no reference family 'moods'"),
            ({"when": {"step": "body"}, "use": ["identity/dance"]}, "no slot 'dance'"),
            ({"when": {"step": "body"}, "use": ["identity/front/x"]}, "has no slot 'front/x'"),
        ]
        for rule, words in cases:
            with self.subTest(rule=rule):
                with self.assertRaisesRegex(ValueError, words):
                    validate_rule(self.game, "hero", rule)

    def test_the_verbs_write_read_and_remove(self):
        self.seed_rules_pool()
        rule = {"when": {"step": "body"}, "use": ["expressions", "identity"]}
        add_ref_rule(self.store, "hero", "hero", rule)
        self.assertEqual(subject_ref_rules(self.store, "hero", "hero"),
                         [{"when": {"step": "body"}, "use": ["expressions", "identity"]}])
        with self.assertRaisesRegex(ValueError, "already in the list"):
            add_ref_rule(self.store, "hero", "hero", rule)
        with self.assertRaisesRegex(ValueError, "no Situation number 2"):
            remove_ref_rule(self.store, "hero", "hero", 2)
        remove_ref_rule(self.store, "hero", "hero", 1)
        self.assertEqual(subject_ref_rules(self.store, "hero", "hero"), [])
        set_ref_rules(self.store, "hero", "hero", [rule])
        self.assertEqual(len(subject_ref_rules(self.store, "hero", "hero")), 1)

    def test_a_malformed_rule_on_a_record_is_refused_at_save(self):
        doc = self.store.load("hero")
        doc["refs"]["ref_rules"] = [{"when": "body", "use": ["identity"]}]
        with self.assertRaisesRegex(ValueError, "each Situation"):
            self.store.save(doc)

    def test_rule_feed_names_what_a_rule_would_feed(self):
        self.seed_rules_pool()
        feed = rule_feed(self.store, "hero", "hero",
                         {"when": {"step": "body"}, "use": ["expressions", "detail"]})
        self.assertEqual([e["name"] for e in feed["fed"]], ["happy.png", "grin.png"])
        feed = rule_feed(self.store, "hero", "hero",
                         {"when": {"step": "body"}, "use": ["expressions/grin"]})
        self.assertEqual(feed["fed"], [])
        self.assertEqual(feed["empty"], ["expressions/grin"])


class RuleAssembly(RulesBase):
    BODY = {"step": "body", "kind": "multi-ref-still", "workflow": "klein-base-4b"}

    def test_a_matching_subject_rule_feeds_before_the_default(self):
        self.seed_rules_pool()
        add_ref_rule(self.store, "hero", "hero",
                     {"when": {"step": "body"}, "use": ["expressions"]})
        out = assemble_refs(self.store, "hero", "hero", [], situation=self.BODY)
        self.assertEqual(self.fed_names(out), [("happy.png", "rule"), ("front.png", "default"),
                                               ("side.png", "default")])
        self.assertEqual(out["fed"][0]["via"], "subject")

    def test_a_rule_for_another_step_is_silent(self):
        self.seed_rules_pool()
        add_ref_rule(self.store, "hero", "hero",
                     {"when": {"step": "body"}, "use": ["expressions"]})
        out = assemble_refs(self.store, "hero", "hero", [],
                            situation={"step": "details", "kind": "edit", "workflow": "x"})
        self.assertEqual(self.fed_names(out), [("front.png", "default"), ("side.png", "default")])
        out = assemble_refs(self.store, "hero", "hero", [])
        self.assertEqual(self.fed_names(out), [("front.png", "default"), ("side.png", "default")])

    def test_a_kind_rule_matches_on_the_workflows_kind(self):
        self.seed_rules_pool()
        add_ref_rule(self.store, "hero", "hero",
                     {"when": {"kind": "edit"}, "use": ["expressions"]})
        out = assemble_refs(self.store, "hero", "hero", [],
                            situation={"step": "details", "kind": "edit", "workflow": "x"})
        self.assertEqual(out["fed"][0]["name"], "happy.png")
        out = assemble_refs(self.store, "hero", "hero", [], situation=self.BODY)
        self.assertEqual(out["fed"][0]["name"], "front.png")

    def test_the_type_rule_speaks_after_the_subjects_own(self):
        self.seed_rules_pool()
        self.with_type_rule("ref_rules:\n- when: {step: body}\n  use: [detail]\n")
        self.assertEqual(type_ref_rules(self.game, "hero"),
                         [{"when": {"step": "body"}, "use": ["detail"]}])
        add_ref_rule(self.store, "hero", "hero",
                     {"when": {"step": "body"}, "use": ["expressions"]})
        out = assemble_refs(self.store, "hero", "hero", [], situation=self.BODY)
        self.assertEqual(self.fed_names(out),
                         [("happy.png", "rule"), ("grin.png", "rule"),
                          ("front.png", "default"), ("side.png", "default")])
        self.assertEqual([e.get("via") for e in out["fed"]], ["subject", "type", None, None])

    def test_the_pick_still_leads_the_rules(self):
        self.seed_rules_pool()
        add_ref_rule(self.store, "hero", "hero",
                     {"when": {"step": "body"}, "use": ["expressions"]})
        out = assemble_refs(self.store, "hero", "hero", [], pick=["loose.png"],
                            situation=self.BODY)
        self.assertEqual(self.fed_names(out), [("loose.png", "pick"), ("happy.png", "rule"),
                                               ("front.png", "default"), ("side.png", "default")])

    def test_a_family_named_by_a_rule_and_the_default_is_fed_once_to_the_rule(self):
        self.seed_rules_pool()
        add_ref_rule(self.store, "hero", "hero",
                     {"when": {"step": "body"}, "use": ["identity"]})
        out = assemble_refs(self.store, "hero", "hero", [], situation=self.BODY)
        self.assertEqual(self.fed_names(out), [("front.png", "rule"), ("side.png", "rule")])

    def test_trimming_takes_the_type_rule_before_the_subjects(self):
        self.seed_rules_pool()
        self.with_type_rule("ref_rules:\n- when: {step: body}\n  use: [detail]\n")
        add_ref_rule(self.store, "hero", "hero",
                     {"when": {"step": "body"}, "use": ["expressions"]})
        out = assemble_refs(self.store, "hero", "hero", [self.style()], pick=["loose.png"],
                            room=3, situation=self.BODY)
        # Trimming drains from the bottom: the style floor, then the whole
        # default, before the type's Situation is touched.
        self.assertEqual(self.fed_names(out), [("loose.png", "pick"), ("happy.png", "rule"),
                                               ("grin.png", "rule")])
        self.assertEqual([e["name"] for e in out["dropped"]],
                         ["front.png", "side.png", "look.png"])

    def test_a_drop_leaves_a_rule_fed_ref_out(self):
        self.seed_rules_pool()
        add_ref_rule(self.store, "hero", "hero",
                     {"when": {"step": "body"}, "use": ["expressions"]})
        out = assemble_refs(self.store, "hero", "hero", [], drop=["happy.png"],
                            situation=self.BODY)
        self.assertEqual(self.fed_names(out), [("front.png", "default"), ("side.png", "default")])

    def test_a_rule_entry_whose_file_is_not_there_is_skipped_with_a_warning(self):
        self.seed_rules_pool()
        add_ref_rule(self.store, "hero", "hero",
                     {"when": {"step": "body"}, "use": ["expressions"]})
        run_pool(self.store, "hero", "hero")[-1]["file"].unlink()
        out = assemble_refs(self.store, "hero", "hero", [], situation=self.BODY)
        self.assertEqual(self.fed_names(out), [("front.png", "default"), ("side.png", "default")])
        self.assertTrue(any("happy.png" in w for w in out["warnings"]), out["warnings"])


class RulesCli(RulesBase):
    def test_rules_from_the_command_line(self):
        self.seed_rules_pool()
        code, out = run("data", "refs-rule-add", "--game", str(self.root), "hero/hero",
                        "--step", "body", "--use", "expressions,identity")
        self.assertEqual(code, 0, out)
        self.assertIn("When the run is the body step, use Expressions, then Identity.", out)
        code, out = run("data", "refs-rules", "--game", str(self.root), "hero/hero")
        self.assertEqual(code, 0, out)
        self.assertIn("would feed: happy.png, front.png, side.png", out)
        code, out = run("data", "refs-rule-remove", "--game", str(self.root), "hero/hero", "1")
        self.assertEqual(code, 0, out)
        code, out = run("data", "refs-rule-remove", "--game", str(self.root), "hero/hero", "1")
        self.assertEqual(code, 1)
        self.assertIn("no Situation number 1", out)


class RulesMcp(Mcp):
    def test_refs_rules_round_trip(self):
        add_ref(self.store, "hero", "hero", self.pic("front.png", b"front"), "identity", "front")
        args = {"type": "hero", "id": "hero",
                "when": {"step": "body"}, "use": ["identity"]}
        refused = self.call("refs_rule_add", args)
        self.assertTrue(refused.get("isError"), refused)
        self.call("refs_rule_add", args, write=True)
        out = self.call("refs_rules", {"type": "hero", "id": "hero"})
        self.assertEqual(out["subject"][0]["words"],
                         "When the run is the body step, use Identity.")
        self.assertEqual(out["subject"][0]["would_feed"], ["front.png"])
        self.assertEqual(out["type"], [])
        doc = self.call("refs_rule_remove", {"type": "hero", "id": "hero", "number": 1},
                        write=True)
        self.assertEqual(doc["refs"]["ref_rules"], [])


class RulesStudio(RulesBase):
    def test_the_payload_save_and_preview(self):
        from depthdriver.studio import ref_rules as studio_rules
        from depthdriver.studio.backend import ApiError, Backend

        self.seed_rules_pool()
        b = Backend(self.game)
        payload = b.show("hero")
        sit = payload["refs"]["situations"]
        self.assertEqual(sit["subject"], [])
        self.assertIn("body", [s["id"] for s in sit["steps"]])
        self.assertIn("edit", [k["id"] for k in sit["kinds"]])
        self.assertTrue(sit["workflows"])

        rule = {"when": {"step": "body"}, "use": ["expressions", "identity"]}
        preview = studio_rules.preview_rule(b, "hero", {"rule": rule})
        self.assertEqual(preview["words"],
                         "When the run is the body step, use Expressions, then Identity.")
        self.assertEqual(preview["lines"][0], "Would feed: happy.png, front.png, side.png.")
        bad = studio_rules.preview_rule(b, "hero", {"rule": {"when": {"step": "body"},
                                                             "use": ["expressions/grin"]}})
        self.assertIn("nothing yet", bad["lines"][0])
        self.assertIn("Expressions — Grin holds no picture yet", bad["lines"][1])
        refused = studio_rules.preview_rule(b, "hero", {"rule": {"when": {"step": "dance"},
                                                                 "use": ["identity"]}})
        self.assertIn("no step 'dance'", refused["error"])

        payload = studio_rules.save_rules(b, "hero", {"rules": [rule]})
        shown = payload["refs"]["situations"]["subject"]
        self.assertEqual(len(shown), 1)
        self.assertEqual(shown[0]["fed"], ["happy.png", "front.png", "side.png"])
        with self.assertRaises(ApiError):
            studio_rules.save_rules(b, "hero", {"rules": [rule, rule]})

    def test_the_rule_routes_answer(self):
        from depthdriver.studio.server import make_api

        self.seed_rules_pool()
        api = make_api(self.game, False)
        status, payload = api.handle("POST", "/api/studio/subjects/hero/refs/rules/preview",
                                     {"rule": {"when": {"step": "body"}, "use": ["expressions"]}})
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["words"], "When the run is the body step, use Expressions.")
        status, payload = api.handle("POST", "/api/studio/subjects/hero/refs/rules",
                                     {"rules": [{"when": {"step": "body"}, "use": ["expressions"]}]})
        self.assertEqual(status, 200, payload)
        self.assertEqual(len(payload["refs"]["situations"]["subject"]), 1)


class AssociationsBase(Assembly):
    """Slice 5 fixture: the Assembly pool, shared pictures in the game's
    content, and a game brick (whole-brick and per-step declarations) that
    the hero type includes — the machinery an association rides."""

    BRICK = """schema: dd.bricks/1
id: paperdoll
version: 1.0.0
label: Paperdoll
refs: {families: [detail]}
steps:
- id: body
  label: Body
  refs: {families: [identity/front]}
  fields:
  - {key: shape, label: Shape, kind: text}
"""

    def seed_shared(self):
        shared = self.game.content / "shared"
        shared.mkdir(parents=True, exist_ok=True)
        (shared / "sheet.png").write_bytes(b"sheet")
        (shared / "coat.png").write_bytes(b"coat")
        return shared

    def with_brick(self, brick: str | None = None):
        brick_dir = self.root / "depthdriver" / "bricks" / "paperdoll"
        brick_dir.mkdir(parents=True, exist_ok=True)
        (brick_dir / "brick.yaml").write_text(
            brick if brick is not None else self.BRICK, encoding="utf-8")
        path = self.game.content / "types" / "hero.yaml"
        text = path.read_text(encoding="utf-8")
        if "include: paperdoll" not in text:
            path.write_text(text + "- include: paperdoll@1\n  as: doll\n",
                            encoding="utf-8")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))

    def assoc(self, decl, via="workflow:fake", name="the Fake workflow"):
        return {"decl": decl, "via": via, "name": name}


class Associations(AssociationsBase):
    def test_declaration_validation_refuses_in_plain_words(self):
        v = validate_ref_declaration
        with self.assertRaisesRegex(ValueError, "no reference family 'nope'"):
            v(self.game, {"families": ["nope"]})
        with self.assertRaisesRegex(ValueError, "has no slot 'nope'"):
            v(self.game, {"families": ["identity/nope"]})
        with self.assertRaisesRegex(ValueError, "absolute path"):
            v(self.game, {"files": ["/elsewhere/sheet.png"]})
        with self.assertRaisesRegex(ValueError, "not a picture"):
            v(self.game, {"files": ["shared/notes.txt"]})
        with self.assertRaisesRegex(ValueError, "names nothing"):
            v(self.game, {})
        with self.assertRaisesRegex(ValueError, "not 'bogus'"):
            v(self.game, {"bogus": ["identity"]})
        good = {"families": ["identity/front"], "files": ["shared/sheet.png"],
                "sets": ["winter"]}
        self.assertEqual(v(self.game, good), good)

    def test_ref_sets_read_the_game_config(self):
        self.game.config["refs"] = {"sets": {"winter": ["shared/coat.png"],
                                             "broken": "not-a-list"}}
        self.assertEqual(ref_sets(self.game), {"winter": ["shared/coat.png"]})
        self.assertEqual(ref_sets(load_game(self.root)), {})

    def test_a_workflow_association_feeds_between_the_pick_and_the_default(self):
        self.seed_pool()
        out = assemble_refs(self.store, "hero", "hero", [],
                            pick=["loose.png"],
                            associations=[self.assoc({"families": ["detail"]})])
        self.assertEqual(self.fed_names(out),
                         [("loose.png", "pick"), ("grin.png", "association"),
                          ("front.png", "default"), ("side.png", "default")])
        self.assertEqual(out["fed"][1]["via"], "workflow:fake")

    def test_a_files_association_feeds_the_shared_picture(self):
        self.seed_pool()
        self.seed_shared()
        out = assemble_refs(self.store, "hero", "hero", [],
                            associations=[self.assoc({"files": ["shared/sheet.png"]})])
        self.assertEqual(self.fed_names(out),
                         [("sheet.png", "association"), ("front.png", "default"),
                          ("side.png", "default")])
        fed = out["fed"][0]
        self.assertEqual(fed["path"], "shared/sheet.png")
        self.assertIsNone(fed["family"])

    def test_a_set_association_expands_and_an_unknown_set_warns(self):
        self.seed_pool()
        self.seed_shared()
        self.game.config["refs"] = {"sets": {"winter": ["shared/coat.png"]}}
        out = assemble_refs(self.store, "hero", "hero", [],
                            associations=[self.assoc({"sets": ["winter"]})])
        self.assertEqual(out["fed"][0]["name"], "coat.png")
        self.assertEqual(out["fed"][0]["chose"], "association")
        out = assemble_refs(self.store, "hero", "hero", [],
                            associations=[self.assoc({"sets": ["summer"]})])
        self.assertEqual(self.fed_names(out), [("front.png", "default"), ("side.png", "default")])
        self.assertTrue(any("the summer set, which the game does not have" in w
                            for w in out["warnings"]))

    def test_a_missing_shared_file_is_skipped_with_a_warning(self):
        self.seed_pool()
        out = assemble_refs(self.store, "hero", "hero", [],
                            associations=[self.assoc({"files": ["shared/gone.png"]})])
        self.assertEqual(self.fed_names(out), [("front.png", "default"), ("side.png", "default")])
        self.assertTrue(any("shared/gone.png" in w and "not fed" in w for w in out["warnings"]))

    def test_an_association_ref_can_be_left_out_of_one_run(self):
        self.seed_pool()
        self.seed_shared()
        assoc = self.assoc({"families": ["detail"], "files": ["shared/sheet.png"]})
        out = assemble_refs(self.store, "hero", "hero", [], associations=[assoc],
                            drop=["grin.png", "sheet.png"])
        self.assertEqual(self.fed_names(out), [("front.png", "default"), ("side.png", "default")])
        out = assemble_refs(self.store, "hero", "hero", [], associations=[assoc])
        self.assertEqual(len(out["fed"]), 4)

    def test_trimming_gives_up_the_default_then_associations_then_never_the_pick(self):
        self.seed_pool()
        out = assemble_refs(self.store, "hero", "hero", [self.style()],
                            pick=["loose.png"],
                            associations=[self.assoc({"families": ["detail"]})], room=1)
        self.assertEqual(self.fed_names(out), [("loose.png", "pick")])
        self.assertEqual([e["name"] for e in out["dropped"]],
                         ["grin.png", "front.png", "side.png", "look.png"])

    def test_the_declaration_readers(self):
        self.with_brick()
        self.assertEqual(brick_ref_declaration(self.game, "paperdoll"),
                         {"families": ["detail"]})
        self.assertEqual(brick_ref_declaration(self.game, "paperdoll", "body"),
                         {"families": ["identity/front"]})
        with self.assertRaisesRegex(ValueError, "has no step 'nope'"):
            brick_ref_declaration(self.game, "paperdoll", "nope")
        self.assertIsNone(workflow_ref_declaration(self.game, "qwen-int8"))
        with self.assertRaisesRegex(ValueError, "no workflow is called"):
            workflow_ref_declaration(self.game, "nope")

    def test_associations_for_run_speaks_step_then_brick_then_workflow(self):
        self.with_brick()
        wf = {"id": "fake", "label": "Fake", "refs": {"files": ["shared/sheet.png"]}}
        assocs = associations_for_run(self.game, "hero", "doll.body", wf)
        self.assertEqual([a["via"] for a in assocs],
                         ["brick:paperdoll/body", "brick:paperdoll", "workflow:fake"])
        self.assertEqual(assocs[0]["decl"], {"families": ["identity/front"]})
        self.assertEqual(assocs[1]["decl"], {"families": ["detail"]})
        plain = associations_for_run(self.game, "hero", "body", wf)
        self.assertEqual([a["via"] for a in plain], ["workflow:fake"])
        self.assertEqual(associations_for_run(self.game, "hero", "body", None), [])

    def test_association_words_and_feed(self):
        self.seed_pool()
        self.seed_shared()
        assoc = self.assoc({"families": ["identity/front"], "files": ["shared/sheet.png"]},
                           via="brick:paperdoll/body", name="the Paperdoll brick's Body step")
        self.assertEqual(association_words(self.game, "hero", assoc),
                         "The Paperdoll brick's Body step brings Identity — Front, "
                         "then sheet.png.")
        feed = association_feed(self.store, "hero", "hero", assoc)
        self.assertEqual([e["name"] for e in feed["fed"]], ["front.png", "sheet.png"])
        self.assertEqual(feed["empty"], [])
        self.assertEqual(feed["missing"], [])
        gone = association_feed(self.store, "hero", "hero",
                                self.assoc({"files": ["shared/gone.png"]}))
        self.assertEqual(gone["missing"], ["shared/gone.png"])

    def test_all_associations_surveys_workflows_and_bricks(self):
        self.with_brick()
        rows = all_associations(self.game)
        vias = [a["via"] for a, refusal in rows if refusal is None]
        self.assertIn("brick:paperdoll", vias)
        self.assertIn("brick:paperdoll/body", vias)
        broken = self.BRICK.replace("[detail]", "[nope]")
        self.with_brick(broken)
        rows = all_associations(self.game)
        refusals = [r for a, r in rows if r and a["via"] == "brick:paperdoll"]
        self.assertEqual(len(refusals), 1)
        self.assertIn("no reference family 'nope'", refusals[0])


class AssociationsCli(AssociationsBase):
    def test_associations_from_the_command_line(self):
        self.seed_pool()
        self.with_brick()
        code, out = run("data", "refs-associations", "--game", str(self.root))
        self.assertEqual(code, 0, out)
        self.assertIn("The Paperdoll brick brings Detail.", out)
        self.assertIn("The Paperdoll brick's Body step brings Identity — Front.", out)
        code, out = run("data", "refs-associations", "--game", str(self.root),
                        "--brick", "paperdoll", "--subject", "hero/hero")
        self.assertEqual(code, 0, out)
        self.assertIn("would feed: grin.png", out)
        code, out = run("data", "refs-associations", "--game", str(self.root),
                        "--workflow", "qwen-int8")
        self.assertEqual(code, 0, out)
        self.assertIn("declares no refs", out)

    def test_a_broken_declaration_refuses_on_a_single_read(self):
        self.with_brick(self.BRICK.replace("[detail]", "[nope]"))
        code, out = run("data", "refs-associations", "--game", str(self.root),
                        "--brick", "paperdoll")
        self.assertEqual(code, 1)
        self.assertIn("no reference family 'nope'", out)


class AssociationsMcp(Mcp):
    def test_refs_associations_round_trip(self):
        add_ref(self.store, "hero", "hero", self.pic("grin.png", b"grin"), "detail", "face")
        brick_dir = self.root / "depthdriver" / "bricks" / "paperdoll"
        brick_dir.mkdir(parents=True)
        (brick_dir / "brick.yaml").write_text(AssociationsBase.BRICK, encoding="utf-8")
        out = self.call("refs_associations", {"brick": "paperdoll",
                                              "type": "hero", "id": "hero"})
        self.assertEqual(len(out["associations"]), 1)
        self.assertEqual(out["associations"][0]["words"], "The Paperdoll brick brings Detail.")
        self.assertEqual(out["associations"][0]["would_feed"], ["grin.png"])
        listing = self.call("refs_associations", {})
        vias = [row["via"] for row in listing["associations"]]
        self.assertIn("brick:paperdoll", vias)
        self.assertIn("brick:paperdoll/body", vias)


class AssociationsStudio(AssociationsBase):
    def test_the_preflight_card_labels_what_the_workflow_brings(self):
        from depthdriver.core import catalog
        from depthdriver.studio import run_refs
        from depthdriver.studio.backend import Backend

        self.seed_pool()
        b = Backend(self.game)
        doc = b._load("hero")
        w = dict(catalog.workflow("klein-base-4b"), refs={"families": ["detail"]})
        out = run_refs.run_refs(b, doc, "body", w, [], [], 0)
        self.assertIsNotNone(out)
        fed = {e["name"]: e for e in out["fed"]}
        self.assertEqual(fed["grin.png"]["chose"], "association")
        self.assertEqual(fed["grin.png"]["via"], "workflow:klein-base-4b")
        self.assertEqual(fed["front.png"]["chose"], "default")


class FamilyDeclarations(RefsBase):
    MOODS = {"id": "moods", "label": "Moods", "types": ["hero"],
             "slots": [{"id": "calm", "label": "Calm", "core": True,
                        "words": "a calm face"}]}

    def test_set_family_writes_the_game_file_and_plans(self):
        saved = set_family(self.game, self.MOODS)
        self.assertEqual(saved["origin"], "game")
        self.assertTrue((self.game.content / "ref-families.yaml").is_file())
        self.assertEqual([f["id"] for f in game_families(self.game)], ["moods"])
        origins = {f["id"]: f["origin"] for f in families_with_origin(self.game)}
        self.assertEqual(origins["moods"], "game")
        self.assertEqual(origins["identity"], "shipped")
        tree = ref_tree(self.store, "hero", "hero")
        self.assertIn("moods", [f["id"] for f in tree["families"]])

    def test_families_with_origin_validates_each_file_once(self):
        # Issue #1422: families_with_origin used to read the game's file
        # through game_families AND load_families in one call, so the
        # game's ref-families.yaml was schema-validated twice. One read
        # is one pass per file.
        from unittest import mock

        from depthdriver.data import refs as refs_mod

        set_family(self.game, self.MOODS)
        real = refs_mod.validate_schema
        calls = []

        def counting(doc, name, where=""):
            calls.append(where)
            return real(doc, name, where)

        with mock.patch.object(refs_mod, "validate_schema", counting):
            origins = {f["id"]: f["origin"] for f in families_with_origin(self.game)}
        self.assertEqual(origins["moods"], "game")
        self.assertEqual(origins["identity"], "shipped")
        self.assertEqual(calls.count("ref-families.yaml"), 1)
        self.assertEqual(calls.count("the shipped reference families"), 1)

    def test_set_family_normalises_the_declaration(self):
        saved = set_family(self.game, {"id": "moods", "label": "Moods", "types": ["hero"],
                                       "slots": [{"id": "calm", "label": "Calm",
                                                  "core": False, "words": ""}]})
        self.assertEqual(saved["slots"], [{"id": "calm", "label": "Calm"}])

    def test_replacing_a_shipped_family_and_removing_restores_it(self):
        saved = set_family(self.game, {"id": "identity", "label": "Looks", "types": "all",
                                       "slots": [{"id": "main", "label": "Main view",
                                                  "core": True}]})
        self.assertEqual(saved["origin"], "game-replaces")
        fam = [f for f in load_families(self.game)["families"] if f["id"] == "identity"][0]
        self.assertEqual(fam["label"], "Looks")
        removed = remove_family(self.game, "identity")
        self.assertEqual(removed, {"id": "identity", "restored": True})
        origins = {f["id"]: f["origin"] for f in families_with_origin(self.game)}
        self.assertEqual(origins["identity"], "shipped")

    def test_removing_a_game_family(self):
        set_family(self.game, self.MOODS)
        removed = remove_family(self.game, "moods")
        self.assertEqual(removed, {"id": "moods", "restored": False})
        self.assertNotIn("moods", [f["id"] for f in families_with_origin(self.game)])

    def test_a_shipped_family_cannot_be_removed_only_replaced(self):
        with self.assertRaisesRegex(ValueError, "ships with DepthDriver"):
            remove_family(self.game, "identity")
        with self.assertRaisesRegex(ValueError, "no reference family 'nope'"):
            remove_family(self.game, "nope")

    def test_a_family_is_refused_in_plain_words(self):
        with self.assertRaisesRegex(ValueError, "unknown type 'dragon'"):
            validate_family(self.game, {"id": "moods", "label": "Moods", "types": ["dragon"],
                                        "slots": [{"id": "calm", "label": "Calm"}]})
        with self.assertRaisesRegex(ValueError, "lists slot 'calm' twice"):
            set_family(self.game, {"id": "moods", "label": "Moods", "types": ["hero"],
                                   "slots": [{"id": "calm", "label": "Calm"},
                                             {"id": "calm", "label": "Calm again"}]})
        self.assertFalse((self.game.content / "ref-families.yaml").is_file())


class FamilyDeclarationsCli(RefsBase):
    def test_families_from_the_command_line(self):
        import json

        fam_file = self.outside / "moods.yaml"
        fam_file.write_text("id: moods\nlabel: Moods\ntypes: [hero]\n"
                            "slots:\n- {id: calm, label: Calm, core: true}\n",
                            encoding="utf-8")
        code, out = run("data", "refs-family-set", "--game", str(self.root), str(fam_file))
        self.assertEqual(code, 0, out)
        self.assertIn("declared the moods family", out)
        code, out = run("data", "refs-families", "--game", str(self.root), "--json")
        self.assertEqual(code, 0, out)
        origins = {f["id"]: f["origin"] for f in json.loads(out)}
        self.assertEqual(origins["moods"], "game")
        code, out = run("data", "refs-families", "--game", str(self.root))
        self.assertEqual(code, 0, out)
        self.assertIn("Moods (moods) — declared by this game", out)
        code, out = run("data", "refs-family-remove", "--game", str(self.root), "moods")
        self.assertEqual(code, 0, out)
        self.assertIn("removed the moods family", out)

    def test_lift_from_the_command_line(self):
        import json

        (self.root / "refs").mkdir()
        (self.root / "refs" / "hero.png").write_bytes(b"hero")
        doc = self.store.load("hero")
        doc.setdefault("facets", {})["refs"] = {"primary": "PRIMARY: refs/hero.png",
                                                "pool": ""}
        self.store.save(doc, propagate=False)
        code, out = run("data", "refs-lift-facet", "--game", str(self.root),
                        "hero/hero", "--json")
        self.assertEqual(code, 0, out)
        report = json.loads(out)
        self.assertEqual(report["sample"], "subjects/hero/hero/pool/hero.png")
        code, out = run("data", "refs-lift-facet", "--game", str(self.root), "hero/hero")
        self.assertEqual(code, 0, out)
        self.assertIn("already there", out)


class CellCatalog(RefsBase):
    """Bulk ingest from a harvested cell catalog (issue #1246): the cells
    file through add_ref, the report names what landed, what was already
    there and what was refused, and the pools are read back — the
    report's word is never the only evidence."""

    HEADER = "cell_id,character,origin,panel,pose,file_path\n"

    def setUp(self):
        super().setUp()
        self.store.create("hero", "Hero Two", "hero-2")
        self.cells = self.root.parent / "cells"
        self.cells.mkdir()

    def cell(self, name: str, body: bytes) -> Path:
        path = self.cells / name
        path.write_bytes(body)
        return path

    def catalog(self, text: str, name: str = "catalog.csv") -> Path:
        path = self.cells / name
        path.write_text(text, encoding="utf-8")
        return path

    def pool_of(self, subject_id: str):
        return self.store.load(subject_id)["refs"]["pool"]

    def test_every_cell_lands_in_its_own_subjects_pool_with_its_provenance(self):
        self.cell("hero-a.png", b"hero a")
        self.cell("hero-b.png", b"hero b")
        self.cell("hero2-a.png", b"hero two a")
        catalog = self.catalog(
            self.HEADER
            + "hero/cell-1,hero,harvest-a,1,standing,hero-a.png\n"
            + "hero/cell-2,hero,harvest-a,2,sitting,hero-b.png\n"
            + "hero-2/cell-1,hero-2,harvest-b,1,looming,hero2-a.png\n")
        report = ingest_cell_catalog(self.store, "hero",
                                     read_cell_catalog(catalog), catalog.parent)
        self.assertEqual(report["refused"], [])
        self.assertEqual(report["already"], [])
        self.assertEqual(len(report["landed"]), 3)
        hero_pool, other_pool = self.pool_of("hero"), self.pool_of("hero-2")
        self.assertEqual(len(hero_pool), 2)
        self.assertEqual(len(other_pool), 1)
        by_from = {e["from"]: e for e in hero_pool}
        self.assertEqual(by_from["hero/cell-1, harvest-a, 1, standing"]["source"],
                         "external")
        self.assertTrue(by_from["hero/cell-1, harvest-a, 1, standing"]["path"]
                        .endswith("pool/hero-a.png"))
        self.assertEqual(other_pool[0]["from"], "hero-2/cell-1, harvest-b, 1, looming")
        landed_paths = {row["path"] for row in report["landed"]}
        self.assertEqual(landed_paths,
                         {e["path"] for e in hero_pool + other_pool})

    def test_refusals_are_named_and_the_good_cells_still_land(self):
        self.cell("hero-a.png", b"hero a")
        catalog = self.catalog(
            self.HEADER
            + "hero/cell-1,hero,harvest-a,1,standing,hero-a.png\n"
            + "hero/cell-1,hero,harvest-a,1,standing,hero-a.png\n"
            + "ghost/cell-1,ghost,harvest-a,1,standing,hero-a.png\n"
            + "hero/cell-9,hero,harvest-a,9,missing,not-there.png\n"
            + "hero/cell-x,,harvest-a,1,standing,hero-a.png\n")
        report = ingest_cell_catalog(self.store, "hero",
                                     read_cell_catalog(catalog), catalog.parent)
        self.assertEqual(len(report["landed"]), 1)
        self.assertEqual(len(report["already"]), 1)
        self.assertEqual(report["already"][0]["cell"], "hero/cell-1")
        refused = {row["cell"]: row["why"] for row in report["refused"]}
        self.assertEqual(refused["ghost/cell-1"], "no subject ghost")
        self.assertEqual(refused["hero/cell-9"], "no picture at not-there.png")
        self.assertEqual(refused["hero/cell-x"], "the catalog row names no subject")
        self.assertEqual(len(self.pool_of("hero")), 1)

    def test_a_rerun_reports_already_and_files_nothing_twice(self):
        self.cell("hero-a.png", b"hero a")
        catalog = self.catalog(
            self.HEADER + "hero/cell-1,hero,harvest-a,1,standing,hero-a.png\n")
        rows = read_cell_catalog(catalog)
        first = ingest_cell_catalog(self.store, "hero", rows, catalog.parent)
        second = ingest_cell_catalog(self.store, "hero", rows, catalog.parent)
        self.assertEqual(len(first["landed"]), 1)
        self.assertEqual(second["landed"], [])
        self.assertEqual(len(second["already"]), 1)
        self.assertEqual(len(self.pool_of("hero")), 1)

    def test_an_explicit_provenance_column_is_carried_verbatim(self):
        self.cell("hero-a.png", b"hero a")
        catalog = self.catalog(
            "subject,cell,provenance\nhero,hero-a.png,from the spring harvest\n")
        report = ingest_cell_catalog(self.store, "hero",
                                     read_cell_catalog(catalog), catalog.parent)
        self.assertEqual(len(report["landed"]), 1)
        self.assertEqual(self.pool_of("hero")[0]["from"], "from the spring harvest")

    def test_a_file_that_is_not_a_catalog_is_refused_by_the_reader(self):
        with self.assertRaisesRegex(ValueError, "no catalog at"):
            read_cell_catalog(self.cells / "absent.csv")
        not_a_catalog = self.catalog("name,age\nhero,3\n", name="people.csv")
        with self.assertRaisesRegex(ValueError, "does not read as a cell catalog"):
            read_cell_catalog(not_a_catalog)

    def test_ingest_from_the_command_line(self):
        import json

        self.cell("hero-a.png", b"hero a")
        catalog = self.catalog(
            self.HEADER + "hero/cell-1,hero,harvest-a,1,standing,hero-a.png\n")
        code, out = run("data", "refs-ingest", "--game", str(self.root),
                        "hero", str(catalog), "--json")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(json.loads(out)["landed"]), 1)
        code, out = run("data", "refs-ingest", "--game", str(self.root),
                        "hero", str(catalog))
        self.assertEqual(code, 0, out)
        self.assertIn("already there", out)
        self.assertIn("0 filed, 1 already there, 0 refused", out)


class CellCatalogMcp(Mcp):
    def test_refs_ingest_round_trip(self):
        cells = self.root.parent / "cells"
        cells.mkdir(exist_ok=True)
        (cells / "hero-a.png").write_bytes(b"hero a")
        catalog = cells / "catalog.csv"
        catalog.write_text("cell_id,character,file_path\n"
                           "hero/cell-1,hero,hero-a.png\n", encoding="utf-8")
        refused = self.call("refs_ingest", {"type": "hero", "catalog": str(catalog)})
        self.assertTrue(refused.get("isError"), refused)
        self.assertEqual(self.pool(), [])
        report = self.call("refs_ingest", {"type": "hero", "catalog": str(catalog)},
                           write=True)
        self.assertEqual(len(report["landed"]), 1)
        self.assertEqual(len(self.pool()), 1)
        self.assertEqual(self.pool()[0]["source"], "external")


class FamilyDeclarationsMcp(Mcp):
    def test_families_round_trip(self):
        refused = self.call("refs_family_set", {"family": FamilyDeclarations.MOODS})
        self.assertTrue(refused.get("isError"), refused)
        saved = self.call("refs_family_set", {"family": FamilyDeclarations.MOODS}, write=True)
        self.assertEqual(saved["origin"], "game")
        listing = self.call("refs_families", {})
        origins = {f["id"]: f["origin"] for f in listing["families"]}
        self.assertEqual(origins["moods"], "game")
        removed = self.call("refs_family_remove", {"family": "moods"}, write=True)
        self.assertEqual(removed, {"id": "moods", "restored": False})

    def test_lift_facet_round_trip(self):
        (self.root / "refs").mkdir()
        (self.root / "refs" / "hero.png").write_bytes(b"hero")
        doc = self.store.load("hero")
        doc.setdefault("facets", {})["refs"] = {"primary": "refs/hero.png", "pool": ""}
        self.store.save(doc, propagate=False)
        refused = self.call("refs_lift_facet", {"type": "hero", "id": "hero"})
        self.assertTrue(refused.get("isError"), refused)
        report = self.call("refs_lift_facet", {"type": "hero", "id": "hero"}, write=True)
        self.assertEqual(report["sample"], "subjects/hero/hero/pool/hero.png")


class FamilyDeclarationsStudio(RefsBase):
    def test_the_payload_carries_the_editor_and_the_note(self):
        from depthdriver.studio.backend import Backend

        payload = Backend(self.game).show("hero")
        origins = {f["id"]: f["origin"]
                   for f in payload["refs"]["families_editor"]["families"]}
        self.assertEqual(origins["identity"], "shipped")
        self.assertIsNone(payload["refs"]["facet_note"])
        doc = self.store.load("hero")
        doc.setdefault("facets", {})["refs"] = {"primary": "PRIMARY: refs/hero.png",
                                                "pool": ""}
        self.store.save(doc, propagate=False)
        payload = Backend(self.game).show("hero")
        self.assertIn("refs/hero.png", payload["refs"]["facet_note"]["primary"])

    def test_the_family_routes_answer(self):
        from depthdriver.studio.server import make_api

        api = make_api(self.game, False)
        status, payload = api.handle("GET", "/api/studio/refs/families", {})
        self.assertEqual(status, 200, payload)
        status, payload = api.handle("POST", "/api/studio/refs/families",
                                     {"family": FamilyDeclarations.MOODS})
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["saved"]["origin"], "game")
        status, payload = api.handle("POST", "/api/studio/refs/families",
                                     {"family": {"id": "moods", "label": "Moods",
                                                 "types": ["dragon"],
                                                 "slots": [{"id": "calm", "label": "Calm"}]}})
        self.assertEqual(status, 400)
        self.assertIn("unknown type 'dragon'", payload["error"])
        status, payload = api.handle("POST", "/api/studio/refs/families/remove",
                                     {"family": "moods"})
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["removed"], {"id": "moods", "restored": False})

    def test_the_lift_route_answers_with_the_report(self):
        from depthdriver.studio.server import make_api

        (self.root / "refs").mkdir()
        (self.root / "refs" / "hero.png").write_bytes(b"hero")
        doc = self.store.load("hero")
        doc.setdefault("facets", {})["refs"] = {"primary": "refs/hero.png", "pool": ""}
        self.store.save(doc, propagate=False)
        api = make_api(self.game, False)
        status, payload = api.handle("POST", "/api/studio/subjects/hero/refs/lift", {})
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["report"]["sample"],
                         "subjects/hero/hero/pool/hero.png")


class FacetLift(RefsBase):
    def game_pic(self, rel: str, body: bytes) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        return path

    def write_note(self, primary: str, pool: str = ""):
        doc = self.store.load("hero")
        doc.setdefault("facets", {})["refs"] = {"primary": primary, "pool": pool}
        self.store.save(doc, propagate=False)

    def test_the_primary_becomes_the_sample_and_the_pool_lifts_loose(self):
        self.game_pic("refs/hero.png", b"hero")
        self.game_pic("refs/pools/hero/a.png", b"a")
        self.game_pic("refs/pools/hero/b.png", b"b")
        self.write_note("PRIMARY REFERENCE: refs/hero.png — the one.",
                        "POOL: refs/pools/hero/ (2 stills)")
        self.assertIsNotNone(facet_ref_note(self.store, "hero", "hero"))
        report = lift_facet_refs(self.store, "hero", "hero")
        self.assertEqual(len(report["lifted"]), 3, report)
        self.assertEqual(report["sample"], "subjects/hero/hero/pool/hero.png")
        pool = self.pool()
        self.assertEqual(len(pool), 3)
        sample = [e for e in pool if e["path"] == report["sample"]][0]
        self.assertEqual((sample["family"], sample["slot"]), ("identity", "front"))
        loose = [e for e in pool if not e.get("family")]
        self.assertEqual(len(loose), 2)

    def test_an_in_folder_copy_wins_over_the_outside_original(self):
        self.game_pic("refs/dup.png", b"same")
        folder = self.game.content / "subjects" / "hero" / "hero"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "dup.png").write_bytes(b"same")
        self.write_note("refs/dup.png, ingested at depthdriver/subjects/hero/hero/dup.png")
        report = lift_facet_refs(self.store, "hero", "hero")
        self.assertEqual(report["sample"], "subjects/hero/hero/dup.png")
        self.assertEqual(len(self.pool()), 1)
        self.assertEqual(len(report["already"]), 1, report)

    def test_a_note_naming_no_pictures_reports_and_writes_nothing(self):
        (self.root / "refs" / "empty").mkdir(parents=True)
        (self.root / "refs" / "empty" / "README.md").write_text("none", encoding="utf-8")
        self.write_note("refs/empty/ and refs/gone.png")
        report = lift_facet_refs(self.store, "hero", "hero")
        self.assertEqual(report["lifted"], [])
        whys = " ".join(row["why"] for row in report["skipped"])
        self.assertIn("holds no pictures", whys)
        self.assertIn("names nothing on disk", whys)
        self.assertIn("nothing to lift", report["note"])
        self.assertEqual(self.pool(), [])

    def test_no_note_is_a_report_not_a_refusal(self):
        report = lift_facet_refs(self.store, "hero", "hero")
        self.assertIn("no hand-written references note", report["note"])
        self.assertEqual(report["lifted"], [])

    def test_lifting_twice_lifts_nothing_twice(self):
        self.game_pic("refs/hero.png", b"hero")
        self.game_pic("refs/pools/hero/a.png", b"a")
        self.write_note("refs/hero.png", "refs/pools/hero/")
        first = lift_facet_refs(self.store, "hero", "hero")
        self.assertEqual(len(first["lifted"]), 2, first)
        second = lift_facet_refs(self.store, "hero", "hero")
        self.assertEqual(second["lifted"], [])
        self.assertEqual(len(second["already"]), 2, second)
        self.assertEqual(len(self.pool()), 2)


class ImageFields(GameCase):
    def setUp(self):
        super().setUp()
        hero_type = self.root / "depthdriver" / "types" / "hero.yaml"
        text = hero_type.read_text(encoding="utf-8")
        text = text.replace("\n- id: dialog\n",
                            "\n- id: art\n  label: Art\n  fields:\n"
                            "  - {key: icon, label: Icon, kind: image}\n"
                            "  - key: badge\n    label: Badge\n    kind: group\n"
                            "    fields:\n    - {key: mark, label: Mark, kind: image}\n"
                            "- id: dialog\n")
        hero_type.write_text(text, encoding="utf-8")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")

    def test_an_image_value_must_name_a_picture_in_the_game(self):
        set_field(self.store, "hero", "hero", "art.icon", "subjects/hero/hero/icon.png")
        with self.assertRaisesRegex(ValueError, "not a path on this machine"):
            set_field(self.store, "hero", "hero", "art.icon", "/tmp/icon.png")
        with self.assertRaisesRegex(ValueError, "picture file"):
            set_field(self.store, "hero", "hero", "art.icon", "subjects/hero/hero/notes.txt")
        with self.assertRaisesRegex(ValueError, "picture file"):
            set_field(self.store, "hero", "hero", "art.icon", "")

    def test_check_names_a_missing_picture_and_clears_when_it_lands(self):
        set_field(self.store, "hero", "hero", "art.icon", "subjects/hero/hero/icon.png")
        set_field(self.store, "hero", "hero", "art.badge",
                  {"mark": "subjects/hero/hero/mark.png"})
        problems = image_field_problems(self.store)
        self.assertTrue(any("art.icon names subjects/hero/hero/icon.png" in p
                            for p in problems), problems)
        self.assertTrue(any("art.badge.mark names subjects/hero/hero/mark.png" in p
                            for p in problems), problems)
        folder = self.game.content / "subjects" / "hero" / "hero"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "icon.png").write_bytes(b"icon")
        (folder / "mark.png").write_bytes(b"mark")
        self.assertEqual(image_field_problems(self.store), [])
        texts = [e["text"] for e in run_check(self.game)["entries"] if e["kind"] == "problem"]
        self.assertFalse(any("a picture that is not there" in t for t in texts), texts)


class DesignChanges(RefsBase):
    """Issue #1100: a design change on an established subject propagates.

    The fixture sequence mirrors the issue's own test case in shape: an
    established subject with its identity views and a detail picture
    filed and its sample seeded; then the design moves — the prose is
    rewritten, a new front is filed into the occupied identity slot, a
    new detail picture (the badge) is filed, and the sample is reseeded
    to the new front.
    """

    def established(self):
        add_ref(self.store, "hero", "hero", self.pic("front.png", b"front v1"),
                "identity", "front")
        add_ref(self.store, "hero", "hero", self.pic("side.png", b"side"),
                "identity", "side")
        add_ref(self.store, "hero", "hero", self.pic("back.png", b"back"),
                "identity", "back")
        add_ref(self.store, "hero", "hero", self.pic("face.png", b"face"),
                "detail", "face")
        seed_ref(self.store, "hero", "hero", "front.png")

    def entry(self, name):
        return next(e for e in self.pool() if Path(e["path"]).name == name)

    def changes(self):
        return self.store.load("hero")["refs"]["design_changes"]

    def slot(self, tree, family, slot):
        fam = next(f for f in tree["families"] if f["id"] == family)
        return next(s for s in fam["slots"] if s["id"] == slot)

    def test_establishing_a_subject_records_no_design_change(self):
        self.established()
        self.assertEqual(self.changes(), [])
        doc = self.store.load("hero")
        self.assertEqual(doc["dirty"], {"hard": [], "soft": []})
        self.assertFalse(any("predates_design" in e for e in self.pool()))

    def test_filing_into_an_occupied_slot_supersedes_the_occupant(self):
        self.established()
        add_ref(self.store, "hero", "hero", self.pic("front-2.png", b"front v2"),
                "identity", "front")
        old, new = self.entry("front.png"), self.entry("front-2.png")
        self.assertIn("superseded", old)
        self.assertEqual(old["superseded"]["replaced_by"], new["path"])
        self.assertTrue(old["superseded"]["at"])
        self.assertNotIn("superseded", new)
        tree = ref_tree(self.store, "hero", "hero")
        front = self.slot(tree, "identity", "front")
        self.assertEqual(front["state"], "filled")
        self.assertEqual([Path(e["path"]).name for e in front["entries"]],
                         ["front.png", "front-2.png"])
        fed = [Path(e["path"]).name for e in run_pool(self.store, "hero", "hero")]
        self.assertIn("front-2.png", fed)
        self.assertNotIn("front.png", fed,
                         "a superseded picture is history, never fed to a run")

    def test_the_emblem_change_stamps_every_other_ref(self):
        self.established()
        before = ref_tree(self.store, "hero", "hero")
        self.assertEqual(before["counts"]["stale"], 0)
        # The hub's walk, in its order: prose, the new front, the badge,
        # the reseed.
        set_field(self.store, "hero", "hero", "lore.description",
                  "A guild clerk; a round pin badge now sits on her jacket.")
        add_ref(self.store, "hero", "hero", self.pic("front-2.png", b"front v2"),
                "identity", "front")
        add_ref(self.store, "hero", "hero", self.pic("badge.png", b"badge"),
                "detail", "marking")
        seed_ref(self.store, "hero", "hero", "front-2.png")

        changes = self.changes()
        self.assertEqual([c["what"] for c in changes], ["prose", "refs"])
        self.assertEqual(changes[0]["detail"], "lore.description was rewritten")
        stamp = changes[-1]["at"]
        for name in ("side.png", "back.png", "face.png"):
            self.assertEqual(self.entry(name)["predates_design"], stamp, name)
        for name in ("front-2.png", "badge.png"):
            self.assertNotIn("predates_design", self.entry(name), name)
        self.assertIn("superseded", self.entry("front.png"))
        doc = self.store.load("hero")
        self.assertEqual(doc["refs"]["sample"], self.entry("front-2.png")["path"])
        flags = [f for f in doc["dirty"]["soft"] if f["reason"] == "design changed"]
        self.assertEqual(len(flags), 1, "one flag, refreshed — not one per change")
        self.assertEqual(flags[0]["at"], stamp)
        self.assertEqual(flags[0]["source"], "hero")
        tree = ref_tree(self.store, "hero", "hero")
        self.assertEqual(tree["counts"]["stale"], 3)
        side = self.slot(tree, "identity", "side")
        self.assertEqual(side["stale"],
                         [{"path": self.entry("side.png")["path"], "since": stamp}])
        self.assertEqual(self.slot(tree, "identity", "front")["stale"], [])

    def test_prose_in_either_home_records_a_design_change(self):
        self.established()
        set_field(self.store, "hero", "hero", "sections.body.shape",
                  "Tall, in a long coat with a pinned badge.")
        self.assertEqual([c["detail"] for c in self.changes()],
                         ["sections.body.shape was rewritten"])
        stamp = self.changes()[-1]["at"]
        self.assertTrue(all(e.get("predates_design") == stamp for e in self.pool()))
        # The same words again change nothing, and a non-design field
        # (the tags list) is not design prose.
        set_field(self.store, "hero", "hero", "sections.body.shape",
                  "Tall, in a long coat with a pinned badge.")
        set_field(self.store, "hero", "hero", "tags", ["clerk"])
        self.assertEqual(len(self.changes()), 1)

    def test_stale_slots_are_offered_for_filling_again(self):
        self.established()
        set_field(self.store, "hero", "hero", "lore.description", "A new silhouette.")
        targets, _ = fill_targets(self.store, "hero", "hero")
        offered = {(t["family"], t["slot"]) for t in targets}
        for slot in ("front", "side", "back"):
            self.assertIn(("identity", slot), offered,
                          "a prose change leaves every identity view stale")
        side = next(t for t in targets if t["slot"] == "side")
        self.assertIn("predates the design change", side["consumer"])
        self.assertNotIn(("detail", "face"), offered,
                         "no Situation names the detail family, so the sweep "
                         "does not offer it — naming it does")
        named, skipped = fill_targets(self.store, "hero", "hero", only=["detail/face"])
        self.assertEqual([(t["family"], t["slot"]) for t in named],
                         [("detail", "face")])
        self.assertEqual(skipped, [])

    def test_a_slot_left_with_only_a_superseded_entry_is_a_gap(self):
        self.established()
        add_ref(self.store, "hero", "hero", self.pic("front-2.png", b"front v2"),
                "identity", "front")
        remove_ref(self.store, "hero", "hero", "front-2.png")
        tree = ref_tree(self.store, "hero", "hero")
        self.assertEqual(self.slot(tree, "identity", "front")["state"], "gap")
        fed = [e for e in identity_entries(self.store, "hero", "hero")
               if e["slot"] == "front"]
        self.assertEqual(fed, [])

    def test_seeding_a_superseded_picture_is_refused(self):
        self.established()
        add_ref(self.store, "hero", "hero", self.pic("front-2.png", b"front v2"),
                "identity", "front")
        with self.assertRaisesRegex(ValueError, "was superseded by"):
            seed_ref(self.store, "hero", "hero", "front.png")

    def test_replacing_an_identity_refs_bytes_is_a_design_change(self):
        add_ref(self.store, "hero", "hero", self.pic("front.png", b"one"),
                "identity", "front")
        add_ref(self.store, "hero", "hero", self.pic("side.png", b"side"),
                "identity", "side")
        add_ref(self.store, "hero", "hero", self.pic("front.png", b"two"),
                "identity", "front", replace=True)
        self.assertEqual([c["what"] for c in self.changes()], ["refs"])
        self.assertIn("replaced", self.changes()[0]["detail"])
        stamp = self.changes()[0]["at"]
        self.assertEqual(self.entry("side.png")["predates_design"], stamp)
        self.assertNotIn("predates_design", self.entry("front.png"))

    def test_placing_into_an_occupied_slot_supersedes_too(self):
        self.established()
        add_ref(self.store, "hero", "hero", self.pic("alt.png", b"alt"))
        place_ref(self.store, "hero", "hero", "alt.png", "identity", "front")
        self.assertIn("superseded", self.entry("front.png"))
        self.assertEqual(self.entry("front.png")["superseded"]["replaced_by"],
                         self.entry("alt.png")["path"])
        self.assertEqual([c["what"] for c in self.changes()], ["refs"])

    def test_approving_a_fill_into_an_occupied_slot_supersedes(self):
        self.established()

        def propose(family, slot):
            record_path, dest = fill_picture_path(self.store, "hero", "hero",
                                                  family, slot)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(PIC)
            record_fill(self.store, "hero", "hero",
                        {"family": family, "slot": slot, "state": "proposed",
                         "path": record_path})

        propose("detail", "face")
        approve_fill(self.store, "hero", "hero", "detail/face")
        self.assertIn("superseded", self.entry("face.png"))
        self.assertEqual(self.changes(), [], "a detail fill is no design change")
        propose("identity", "side")
        approve_fill(self.store, "hero", "hero", "identity/side")
        self.assertIn("superseded", self.entry("side.png"))
        self.assertEqual([c["what"] for c in self.changes()], ["refs"])
        stamp = self.changes()[-1]["at"]
        self.assertEqual(self.entry("back.png")["predates_design"], stamp)

    def test_the_sweep_names_a_doubled_current_slot(self):
        doc = self.store.load("hero")
        doc["refs"]["pool"] = [
            {"path": "subjects/hero/hero/pool/a.png", "family": "identity",
             "slot": "front", "source": "provided"},
            {"path": "subjects/hero/hero/pool/b.png", "family": "identity",
             "slot": "front", "source": "provided"},
        ]
        self.store.save(doc, propagate=False)
        problems = ref_pool_problems(self.store)
        self.assertTrue(any("identity/front holds more than one current ref" in p
                            for p in problems), problems)


class RefRulesSubjectSchema(unittest.TestCase):
    """#1408: a subject record's refs.ref_rules, through the real
    validate() entry. The item shape is the twin of a type
    declaration's ref_rules (parity pinned in test_schema_parity.py).
    A `when: {}` rule was accepted while the validator never enforced
    minProperties; #1268's fix landed that enforcement, and the case
    below pins the refused behaviour now."""

    RULE = {"when": {"kind": "look"}, "use": ["hero"]}

    def doc(self, rules):
        return {"schema": "dd.subject/1", "id": "hero", "type": "hero",
                "name": "Hero", "links": [],
                "dirty": {"hard": [], "soft": []}, "sections": {},
                "refs": {"ref_rules": rules}}

    def test_a_valid_rule_is_accepted(self):
        self.assertEqual(validate_schema(self.doc([self.RULE]), "subject"), [])

    def test_an_empty_use_is_refused(self):
        bad = {"when": {"kind": "look"}, "use": []}
        self.assertTrue(validate_schema(self.doc([bad]), "subject"))

    def test_a_when_with_an_unknown_key_is_refused(self):
        bad = {"when": {"kind": "look", "zzz": 1}, "use": ["hero"]}
        self.assertTrue(validate_schema(self.doc([bad]), "subject"))

    def test_a_rule_missing_use_is_refused(self):
        self.assertTrue(validate_schema(self.doc([{"when": {"kind": "look"}}]), "subject"))

    def test_an_empty_when_is_refused(self):
        doc = self.doc([{"when": {}, "use": ["hero"]}])
        problems = validate_schema(doc, "subject")
        self.assertTrue(any("needs at least 1" in p for p in problems), problems)


class SubjectDrawScaleSchema(unittest.TestCase):
    """#1414: draw_scale is an integer with minimum 1 in the type
    schema, the subject schema, and the export schema (parity
    pinned in test_schema_parity.py). The subject copy carried no
    floor, so draw_scale: 0 validated against the record's own
    schema. #1247 adds the one other value the field may hold in
    all three: "exempt", the per-subject scale exemption."""

    def doc(self, draw_scale):
        return {"schema": "dd.subject/1", "id": "hero", "type": "hero",
                "name": "Hero", "links": [], "draw_scale": draw_scale,
                "dirty": {"hard": [], "soft": []}, "sections": {}}

    def test_a_valid_draw_scale_is_accepted(self):
        self.assertEqual(validate_schema(self.doc(2), "subject"), [])

    def test_the_exemption_is_accepted(self):
        self.assertEqual(validate_schema(self.doc("exempt"), "subject"), [])

    def test_a_zero_draw_scale_is_refused(self):
        self.assertTrue(validate_schema(self.doc(0), "subject"))

    def test_a_fractional_draw_scale_is_refused(self):
        self.assertTrue(validate_schema(self.doc(1.5), "subject"))

    def test_another_word_is_refused(self):
        self.assertTrue(validate_schema(self.doc("large"), "subject"))
class SubjectLinkSchema(unittest.TestCase):
    """#1413: a stored link's rel and id are strings, the same types the
    export schema already requires. Qualifier keys stay allowed."""

    def doc(self, link):
        return {"schema": "dd.subject/1", "id": "hero", "type": "hero",
                "name": "Hero", "links": [link],
                "dirty": {"hard": [], "soft": []}, "sections": {}}

    def test_a_string_link_keeps_its_qualifiers(self):
        self.assertEqual(validate_schema(self.doc({
            "rel": "drops", "id": "sword", "from_kind": True,
        }), "subject"), [])

    def test_a_mistyped_rel_or_id_is_refused(self):
        problems = validate_schema(self.doc({"rel": 3, "id": "sword"}), "subject")
        self.assertTrue(any("rel" in p and "string" in p for p in problems), problems)
        problems = validate_schema(self.doc({"rel": "drops", "id": {"no": 1}}), "subject")
        self.assertTrue(any("id" in p and "string" in p for p in problems), problems)

    def test_rel_and_id_match_the_export_types(self):
        from depthdriver.config.schema import schema

        source = schema("subject")["properties"]["links"]["items"]["properties"]
        exported = (schema("data-export")["properties"]["subjects"]["items"]
                    ["properties"]["links"]["items"]["properties"])
        self.assertEqual(source["rel"], exported["rel"])
        self.assertEqual(source["id"], exported["id"])


class SignaturesBase(RefsBase):
    """#1215 fixture: hero gains an expressions family through a game
    file — a core slot (neutral) and one ordinary slot (happy) — the
    closed core the signatures stand beside."""

    def seed_expressions(self):
        (self.game.content).mkdir(exist_ok=True)
        (self.game.content / "ref-families.yaml").write_text(
            "schema: dd.ref-families/1\nfamilies:\n"
            "- id: expressions\n  label: Expressions\n  types: [hero]\n"
            "  slots:\n  - {id: neutral, label: Neutral, core: true}\n"
            "  - {id: happy, label: Happy}\n", encoding="utf-8")

    def expressions_family(self, tree=None):
        tree = tree or ref_tree(self.store, "hero", "hero")
        return next(f for f in tree["families"] if f["id"] == "expressions")

    def slot_row(self, slot_id, tree=None):
        return next(s for s in self.expressions_family(tree)["slots"]
                    if s["id"] == slot_id)


class Signatures(SignaturesBase):
    """#1215, under Vira's ruling: "Core enum plus free-form signatures."
    The expressions family's slots stay the closed core, checked as
    before; a subject's declared signatures are free-form by design and
    file, show and feed like any other slot of that subject's."""

    def test_declaring_records_the_signature_on_the_record(self):
        self.seed_expressions()
        doc = add_signature(self.store, "hero", "hero", "work-mode",
                            label="Work Mode", words="a robotic explainer face")
        self.assertEqual(doc["refs"]["slots"],
                         [{"family": "expressions", "id": "work-mode",
                           "label": "Work Mode", "words": "a robotic explainer face"}])
        self.assertEqual([s["id"] for s in subject_signatures(doc)], ["work-mode"])

    def test_a_signature_name_is_free_form(self):
        self.seed_expressions()
        add_signature(self.store, "hero", "hero", "kek-laugh")
        doc = add_signature(self.store, "hero", "hero", "aside-voices-stacked")
        self.assertEqual([s["id"] for s in subject_signatures(doc)],
                         ["kek-laugh", "aside-voices-stacked"])

    def test_the_core_names_stay_the_familys(self):
        self.seed_expressions()
        for core in ("neutral", "happy"):
            with self.subTest(core=core):
                with self.assertRaisesRegex(ValueError, "already one of the "
                                            "expressions family's own slots"):
                    add_signature(self.store, "hero", "hero", core)

    def test_a_repeat_and_a_malformed_name_refuse(self):
        self.seed_expressions()
        add_signature(self.store, "hero", "hero", "work-mode")
        with self.assertRaisesRegex(ValueError, "already declared"):
            add_signature(self.store, "hero", "hero", "work-mode")
        with self.assertRaisesRegex(ValueError, "a signature's name is a word like"):
            add_signature(self.store, "hero", "hero", "Work Mode")
        with self.assertRaisesRegex(ValueError, "a signature's name is a word like"):
            add_signature(self.store, "hero", "hero", "")

    def test_filing_into_a_declared_signature(self):
        self.seed_expressions()
        add_signature(self.store, "hero", "hero", "work-mode", label="Work Mode")
        doc = add_ref(self.store, "hero", "hero", self.pic("work.png"),
                      "expressions", "work-mode")
        entry = doc["refs"]["pool"][-1]
        self.assertEqual((entry["family"], entry["slot"]), ("expressions", "work-mode"))
        add_ref(self.store, "hero", "hero", self.pic("loose.png"))
        place_ref(self.store, "hero", "hero", "loose.png", "expressions", "work-mode")
        row = self.slot_row("work-mode")
        self.assertEqual(row["state"], "filled")
        self.assertTrue(row["signature"])

    def test_filing_into_an_undeclared_name_still_refuses(self):
        self.seed_expressions()
        with self.assertRaisesRegex(ValueError, "has no slot 'smug'"):
            add_ref(self.store, "hero", "hero", self.pic("smug.png"),
                    "expressions", "smug")
        add_ref(self.store, "hero", "hero", self.pic("loose.png"))
        with self.assertRaisesRegex(ValueError, "has no slot 'smug'"):
            place_ref(self.store, "hero", "hero", "loose.png", "expressions", "smug")

    def test_an_empty_signature_is_proposed_never_a_gap(self):
        self.seed_expressions()
        before = ref_tree(self.store, "hero", "hero")["counts"]["gaps"]
        add_signature(self.store, "hero", "hero", "work-mode")
        tree = ref_tree(self.store, "hero", "hero")
        self.assertEqual(self.slot_row("neutral", tree)["state"], "gap")
        row = self.slot_row("work-mode", tree)
        self.assertEqual(row["state"], "proposed")
        self.assertTrue(row["signature"])
        # Declaring a signature adds no gap: the count is what the core
        # slots alone owed before the declaration.
        self.assertEqual(tree["counts"]["gaps"], before)

    def test_a_situation_names_a_signature_and_is_fed_from_it(self):
        self.seed_expressions()
        add_signature(self.store, "hero", "hero", "work-mode")
        add_ref(self.store, "hero", "hero", self.pic("work.png"),
                "expressions", "work-mode")
        rule = {"when": {"step": "body"}, "use": ["expressions/work-mode"]}
        add_ref_rule(self.store, "hero", "hero", rule)
        feed = rule_feed(self.store, "hero", "hero", rule)
        self.assertEqual([e["name"] for e in feed["fed"]], ["work.png"])
        out = assemble_refs(self.store, "hero", "hero", [],
                            situation={"step": "body", "kind": "multi-ref-still",
                                       "workflow": "klein-base-4b"})
        fed = {e["name"]: e.get("via") for e in out["fed"]}
        self.assertEqual(fed.get("work.png"), "subject")

    def test_the_type_level_check_stays_core_only(self):
        # A type's rules are judged with no subject in hand, so a
        # signature name refuses there even when the subject has
        # declared it — the split the ruling names, pinned.
        self.seed_expressions()
        add_signature(self.store, "hero", "hero", "work-mode")
        rule = {"when": {"step": "body"}, "use": ["expressions/work-mode"]}
        with self.assertRaisesRegex(ValueError, "has no slot 'work-mode'"):
            validate_rule(self.game, "hero", rule)
        add_ref_rule(self.store, "hero", "hero", rule)  # the subject's own: accepted

    def test_the_family_whole_includes_the_signatures(self):
        self.seed_expressions()
        add_ref(self.store, "hero", "hero", self.pic("happy.png"), "expressions", "happy")
        add_signature(self.store, "hero", "hero", "work-mode")
        add_ref(self.store, "hero", "hero", self.pic("work.png"),
                "expressions", "work-mode")
        feed = rule_feed(self.store, "hero", "hero",
                         {"when": {"step": "body"}, "use": ["expressions"]})
        self.assertEqual([e["name"] for e in feed["fed"]], ["happy.png", "work.png"])

    def test_removing_a_signature_strands_its_pictures_loose(self):
        self.seed_expressions()
        add_signature(self.store, "hero", "hero", "work-mode")
        add_ref(self.store, "hero", "hero", self.pic("work.png"),
                "expressions", "work-mode")
        doc = remove_signature(self.store, "hero", "hero", "work-mode")
        self.assertEqual(subject_signatures(doc), [])
        tree = ref_tree(self.store, "hero", "hero")
        self.assertEqual([s["id"] for s in self.expressions_family(tree)["slots"]],
                         ["neutral", "happy"])
        self.assertEqual([Path(e["path"]).name for e in tree["loose"]], ["work.png"])
        with self.assertRaisesRegex(ValueError, "has no signature 'work-mode'"):
            remove_signature(self.store, "hero", "hero", "work-mode")

    def test_a_fill_lands_in_a_signature_slot(self):
        self.seed_expressions()
        add_signature(self.store, "hero", "hero", "work-mode")
        record_path, dest = fill_picture_path(self.store, "hero", "hero",
                                              "expressions", "work-mode")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(PIC)
        record_fill(self.store, "hero", "hero",
                    {"family": "expressions", "slot": "work-mode",
                     "state": "proposed", "path": record_path})
        doc = approve_fill(self.store, "hero", "hero", "expressions/work-mode")
        entry = doc["refs"]["pool"][-1]
        self.assertEqual((entry["family"], entry["slot"]),
                         ("expressions", "work-mode"))
        with self.assertRaisesRegex(ValueError, "has no slot 'smug'"):
            record_fill(self.store, "hero", "hero",
                        {"family": "expressions", "slot": "smug",
                         "state": "proposed", "path": record_path})


class SignaturesCli(SignaturesBase):
    def test_signatures_from_the_command_line(self):
        self.seed_expressions()
        code, out = run("data", "refs-signature-add", "--game", str(self.root),
                        "hero/hero", "work-mode", "--label", "Work Mode")
        self.assertEqual(code, 0, out)
        self.assertIn("work-mode", out)
        code, out = run("data", "refs-add", "--game", str(self.root), "hero/hero",
                        str(self.pic("work.png")),
                        "--family", "expressions", "--slot", "work-mode")
        self.assertEqual(code, 0, out)
        code, out = run("data", "refs", "--game", str(self.root), "hero/hero")
        self.assertEqual(code, 0, out)
        self.assertIn("Work Mode (signature): work.png", out)
        code, out = run("data", "refs-signature-add", "--game", str(self.root),
                        "hero/hero", "happy")
        self.assertEqual(code, 1)
        self.assertIn("already one of the expressions family's own slots", out)
        code, out = run("data", "refs-signature-remove", "--game", str(self.root),
                        "hero/hero", "work-mode")
        self.assertEqual(code, 0, out)
        self.assertIn("removed the signature expression 'work-mode'", out)


class SignaturesMcp(SignaturesBase, Mcp):
    def test_signatures_round_trip(self):
        self.seed_expressions()
        refused = self.call("refs_signature_add",
                            {"type": "hero", "id": "hero", "name": "work-mode"})
        self.assertTrue(refused.get("isError"), refused)
        saved = self.call("refs_signature_add",
                          {"type": "hero", "id": "hero", "name": "work-mode",
                           "label": "Work Mode"}, write=True)
        self.assertEqual(saved["refs"]["slots"],
                         [{"family": "expressions", "id": "work-mode",
                           "label": "Work Mode"}])
        tree = self.call("refs", {"type": "hero", "id": "hero"})
        family = next(f for f in tree["families"] if f["id"] == "expressions")
        row = next(s for s in family["slots"] if s["id"] == "work-mode")
        self.assertEqual(row["state"], "proposed")
        self.assertTrue(row["signature"])
        removed = self.call("refs_signature_remove",
                            {"type": "hero", "id": "hero", "name": "work-mode"},
                            write=True)
        self.assertEqual(removed["refs"]["slots"], [])


class SignatureSlotsSchema(unittest.TestCase):
    """#1215: refs.slots entries are the subject's signature
    declarations — the expressions family only, a slot-shaped name,
    nothing else riding on an entry."""

    def doc(self, slots):
        return {"schema": "dd.subject/1", "id": "hero", "type": "hero",
                "name": "Hero", "links": [],
                "dirty": {"hard": [], "soft": []}, "sections": {},
                "refs": {"slots": slots}}

    def test_a_signature_entry_is_accepted(self):
        self.assertEqual(validate_schema(self.doc(
            [{"family": "expressions", "id": "work-mode", "label": "Work Mode",
              "words": "a robotic explainer face"}]), "subject"), [])
        self.assertEqual(validate_schema(self.doc(
            [{"family": "expressions", "id": "kek-laugh"}]), "subject"), [])

    def test_another_familys_entry_is_refused(self):
        self.assertTrue(validate_schema(self.doc(
            [{"family": "identity", "id": "extra-front"}]), "subject"))

    def test_a_malformed_name_is_refused(self):
        self.assertTrue(validate_schema(self.doc(
            [{"family": "expressions", "id": "Work Mode"}]), "subject"))

    def test_an_entry_carrying_more_is_refused(self):
        self.assertTrue(validate_schema(self.doc(
            [{"family": "expressions", "id": "work-mode", "core": True}]), "subject"))


if __name__ == "__main__":
    unittest.main()

import importlib.util
import unittest
from pathlib import Path

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location("vram_check", REPO / "tools" / "vram_check.py")
vc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vc)

from depthdriver.smoke import vram as smoke_vram  # noqa: E402

NUMBERS = {
    "qwen-int8": 8024,
    "qwen-bf16": None,
    "klein-base-4b": 8940,
    "qwen3-vl-int8": 12502,
    "hunyuan-2.0-mv": 10240,
    "hi3d-int8": 11267,
    "direct3d-v3-1536": 8889,
    "sdxl": 7942,
}
TABLE = vc._alias_table(NUMBERS)


def problems(line: str) -> list[str]:
    return vc.check_line(line, NUMBERS, TABLE)


class VramGuardFigures(unittest.TestCase):
    def test_mib_figure_must_match_exactly(self):
        self.assertEqual(problems("Qwen3-VL measured 12,502 MiB: fits, tight."), [])
        bad = problems("Qwen3-VL measured 12,233 MiB.")
        self.assertEqual(len(bad), 1)
        self.assertIn("disagrees with the catalog", bad[0])

    def test_the_drift_that_happened(self):
        # The pre-int8 Direct3D figure sat in two profiles after the catalog moved on.
        bad = problems("Direct3D-V3 (12,233 MiB) is on the edge.")
        self.assertEqual(len(bad), 1)
        self.assertIn("direct3d-v3-1536 is 8,889 MiB", bad[0])
        self.assertEqual(problems("Direct3D-V3 (8,889 MiB, int8 route) also fits."), [])

    def test_gb_figure_either_reading_within_tolerance(self):
        self.assertEqual(problems("Klein 4B: its measured peak of 8.73 GB is over this card."), [])
        # 12,502 MiB has been written as 12.5 GB (the /1000 reading).
        self.assertEqual(problems("review (Qwen3-VL is 12.5 GB), video"), [])
        bad = problems("Klein 4B peaked at 6.5 GB.")
        self.assertEqual(len(bad), 1)

    def test_range_compares_its_top_end(self):
        self.assertEqual(problems("Hunyuan3D 2.0 multi-view / turbo | *est. 8-10 GB*"), [])
        bad = problems("Flux 2 Klein base 4B fp8 | *est. 6-8 GB*")
        self.assertEqual(len(bad), 1)
        self.assertIn("klein-base-4b is 8,940 MiB", bad[0])

    def test_figure_pairs_with_the_nearest_name_before_it(self):
        line = "Hi3D measured 11,267 MiB for the chain. Direct3D-V3 (8,889 MiB, int8 route) also fits."
        self.assertEqual(problems(line), [])
        swapped = "Hi3D measured 8,889 MiB for the chain. Direct3D-V3 (11,267 MiB) also fits."
        self.assertEqual(len(problems(swapped)), 2)

    def test_mib_figure_without_a_named_setup_fails(self):
        bad = problems("Left out: the smallest refine chain peaked at 11,267 MiB.")
        self.assertEqual(len(bad), 1)
        self.assertIn("names no setup", bad[0])

    def test_figure_for_a_setup_with_no_catalog_number_fails(self):
        bad = problems("Qwen Image bf16 peaked at 19,500 MiB.")
        self.assertEqual(len(bad), 1)
        self.assertIn("no peak for it", bad[0])

    def test_card_sizes_and_unnamed_ranges_are_not_peak_claims(self):
        self.assertEqual(problems("16 GB of VRAM is the official baseline."), [])
        self.assertEqual(problems("| Blender EEVEE render | *est. 1-2 GB* | Yes |"), [])
        self.assertEqual(problems("Qwen Image bf16 still/edit | *est. over 16 GB of weights*"), [])


class VramGuardRealFiles(unittest.TestCase):
    def test_aliases_name_real_catalog_rows(self):
        numbers = vc.catalog_numbers()
        for wid in vc.ALIASES:
            self.assertIn(wid, numbers)

    def test_the_shipped_files_agree_with_the_catalog(self):
        numbers = vc.catalog_numbers()
        table = vc._alias_table(numbers)
        files = sorted((REPO / "profiles").glob("*.toml")) + [REPO / "docs" / "VRAM.md"]
        found: list[str] = []
        for path in files:
            found += vc.check_file(path, numbers, table)
        self.assertEqual(found, [])


class VramSyncFigures(unittest.TestCase):
    """The write (issue #2110): restated MiB figures are rendered from the
    catalog, prose readings are not."""

    def test_sync_rewrites_a_stale_mib_figure(self):
        line, n = vc.sync_line("Qwen3-VL measured 12,233 MiB: fits, tight.", NUMBERS, TABLE)
        self.assertEqual((line, n), ("Qwen3-VL measured 12,502 MiB: fits, tight.", 1))
        self.assertEqual(problems(line), [])  # the synced line passes the check

    def test_sync_pairs_each_figure_with_its_own_setup(self):
        line = "Hi3D measured 8,889 MiB for the chain. Direct3D-V3 (11,267 MiB) also fits."
        synced, n = vc.sync_line(line, NUMBERS, TABLE)
        self.assertEqual(n, 2)
        self.assertEqual(synced,
                         "Hi3D measured 11,267 MiB for the chain. Direct3D-V3 (8,889 MiB) also fits.")

    def test_sync_leaves_agreeing_figures_and_prose_readings(self):
        for line in (
            "Qwen3-VL measured 12,502 MiB: fits, tight.",
            "Klein 4B: its measured peak of 8.73 GB is over this card.",  # a GB reading is prose
            "review (Qwen3-VL is 12.5 GB), video",  # the decimal reading stands as written
            "Hunyuan3D 2.0 multi-view / turbo | *est. 8-10 GB*",  # a range's bottom end has no source
            "| Blender EEVEE render | *est. 1-2 GB* | Yes |",  # no catalog setup at all
        ):
            self.assertEqual(vc.sync_line(line, NUMBERS, TABLE), (line, 0))

    def test_sync_cannot_invent_a_number(self):
        line = "Qwen Image bf16 peaked at 19,500 MiB."  # qwen-bf16 carries no number in NUMBERS
        self.assertEqual(vc.sync_line(line, NUMBERS, TABLE), (line, 0))
        self.assertEqual(len(problems(line)), 1)  # the check names what the write left


PROFILE16 = {"vram_gb": 16}
ROWS = {wid: {"id": wid, "vram_mib": n, "vram_est_mib": None} for wid, n in NUMBERS.items()}


def fits_problems(lines: list[str]) -> list[str]:
    return vc.check_fits(lines, NUMBERS, TABLE, PROFILE16, ROWS)


class VramFitsCells(unittest.TestCase):
    """The VRAM.md table's Fits cells judge against the 16 GB profile's own
    fit computation (depthdriver.core.profiles.fit)."""

    def test_cells_that_match_the_fit_pass(self):
        self.assertEqual(fits_problems([
            "| Flux 2 Klein base 4B fp8 | 8,940 MiB | Yes |",
            "| Qwen3-VL 8B int8 review | 12,502 MiB | Yes, tight |",
        ]), [])

    def test_a_stale_cell_fails_and_the_write_repairs_it(self):
        row = "| Flux 2 Klein base 4B fp8 | 8,940 MiB | Yes, tight | a note |"
        found = fits_problems([row])
        self.assertEqual(len(found), 1)
        self.assertIn("'Yes'", found[0])
        synced, changed = vc.sync_fits_cell(row, NUMBERS, TABLE, PROFILE16, ROWS)
        self.assertTrue(changed)
        self.assertEqual(synced, "| Flux 2 Klein base 4B fp8 | 8,940 MiB | Yes | a note |")
        self.assertEqual(fits_problems([synced]), [])

    def test_a_peak_over_the_card_expects_no(self):
        numbers = dict(NUMBERS, sdxl=17408)
        table = vc._alias_table(numbers)
        rows = {wid: {"id": wid, "vram_mib": n, "vram_est_mib": None}
                for wid, n in numbers.items()}
        row = "| Stable Diffusion XL still/edit | 17,408 MiB | Yes, tight |"
        found = vc.check_fits([row], numbers, table, PROFILE16, rows)
        self.assertEqual(len(found), 1)
        self.assertIn("'No'", found[0])

    def test_the_judgement_reads_the_profile_not_a_constant(self):
        profile = {"vram_gb": 16, "tight_above_mib": 8000}  # Klein's 8,940 is tight here
        row = "| Flux 2 Klein base 4B fp8 | 8,940 MiB | Yes |"
        found = vc.check_fits([row], NUMBERS, TABLE, profile, ROWS)
        self.assertEqual(len(found), 1)
        self.assertIn("'Yes, tight'", found[0])

    def test_lines_that_are_not_catalog_rows_are_not_judged(self):
        self.assertEqual(fits_problems([
            "| Blender EEVEE render | *est. 1-2 GB* | Yes |",  # no catalog peak
            "| Peak | Shown as |",  # the fit-rules table names no setup
            "Qwen3-VL measured 12,502 MiB in prose, not a table row.",
            "| Qwen Image bf16 still | — | Yes |",  # no number in the catalog
        ]), [])


class VramSyncRealFiles(unittest.TestCase):
    def test_the_shipped_table_fits_cells_agree(self):
        numbers = vc.catalog_numbers()
        table = vc._alias_table(numbers)
        lines = (REPO / "docs" / "VRAM.md").read_text(encoding="utf-8").splitlines()
        self.assertEqual(
            vc.check_fits(lines, numbers, table, vc.baseline_profile(), vc.catalog_rows()), [])

    def test_the_write_reproduces_the_shipped_files(self):
        # Regeneration is the standing surface: syncing the shipped files
        # against the shipped catalog changes nothing, byte for byte.
        numbers = vc.catalog_numbers()
        table = vc._alias_table(numbers)
        profile = vc.baseline_profile()
        rows = vc.catalog_rows()
        for path in vc.restating_files():
            text = path.read_text(encoding="utf-8")
            synced, figures, cells = vc.sync_text(
                text, numbers, table, profile, rows, fits=path.name == "VRAM.md")
            self.assertEqual((synced, figures, cells), (text, 0, 0), path.name)

    def test_a_catalog_move_makes_the_shipped_files_stale_until_the_write(self):
        numbers = vc.catalog_numbers()
        numbers["klein-base-4b"] = 9000  # a new measurement lands in the catalog
        table = vc._alias_table(numbers)
        found: list[str] = []
        for path in vc.restating_files():
            found += vc.check_file(path, numbers, table)
        self.assertTrue(found)  # the check catches the un-regenerated restatements
        text = (REPO / "profiles" / "16gb.toml").read_text(encoding="utf-8")
        synced, figures, _cells = vc.sync_text(
            text, numbers, table, vc.baseline_profile(), vc.catalog_rows(), fits=False)
        self.assertGreaterEqual(figures, 2)
        self.assertIn("9,000 MiB", synced)
        moved = next(line for line in synced.splitlines() if "9,000 MiB" in line)
        self.assertEqual(vc.check_line(moved, numbers, table), [])


class SmokeVramReport(unittest.TestCase):
    CATALOG = [
        {"id": "klein-base-4b", "vram_mib": 8940, "vram_est_mib": None},
        {"id": "hunyuan-2.0-mv", "vram_mib": None, "vram_est_mib": 10240},
        {"id": "qwen-bf16", "vram_mib": None, "vram_est_mib": None},
        {"id": "wan2.2-ti2v-5b", "vram_mib": 13809, "vram_est_mib": None},
    ]
    LEDGER = {"schema": "dd.smoke/1", "cases": {
        "workflow:klein-base-4b": {"vram_mib": 9059, "at": "2026-12-07T05:00:00-06:00", "machine": "test-pc"},
        "workflow:hunyuan-2.0-mv": {"vram_mib": 11000, "at": "2026-12-07T06:00:00-06:00", "machine": "test-pc"},
        "workflow:wan2.2-ti2v-5b": {"vram_mib": 13809, "at": "2026-12-07T07:00:00-06:00", "machine": "test-pc"},
        "action:tile": {"vram_mib": 8982, "at": "2026-12-07T08:00:00-06:00", "machine": "test-pc"},
    }}

    def test_rows_compare_catalog_and_ledger(self):
        rows = {r["id"]: r for r in smoke_vram.rows(self.CATALOG, self.LEDGER)}
        klein = rows["klein-base-4b"]
        self.assertEqual((klein["catalog_mib"], klein["catalog_kind"]), (8940, "measured"))
        self.assertEqual((klein["measured_mib"], klein["measured_at"], klein["machine"]),
                         (9059, "2026-12-07", "test-pc"))
        self.assertTrue(klein["differs"])
        hunyuan = rows["hunyuan-2.0-mv"]
        self.assertEqual((hunyuan["catalog_mib"], hunyuan["catalog_kind"]), (10240, "estimate"))
        self.assertTrue(hunyuan["differs"])  # a measurement exists; the estimate should be replaced
        wan = rows["wan2.2-ti2v-5b"]
        self.assertFalse(wan["differs"])
        bf16 = rows["qwen-bf16"]
        self.assertEqual((bf16["catalog_mib"], bf16["measured_mib"], bf16["differs"]), (None, None, False))

    def test_rows_tolerate_an_empty_ledger(self):
        rows = smoke_vram.rows(self.CATALOG, {"schema": "dd.smoke/1", "cases": {}})
        self.assertTrue(all(r["measured_mib"] is None and not r["differs"] for r in rows))

    def test_render_is_plain_and_read_only(self):
        text = smoke_vram.render_text(smoke_vram.rows(self.CATALOG, self.LEDGER))
        self.assertIn("klein-base-4b", text)
        self.assertIn("8,940 MiB (measured)", text)
        self.assertIn("9,059 MiB", text)
        self.assertIn("<- differs", text)
        self.assertIn("never writes it", text)
        self.assertNotIn("8,982", text)  # the action case's peak is credited to no workflow


if __name__ == "__main__":
    unittest.main()

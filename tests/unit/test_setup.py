from tests.helpers import TempDirCase
"""``dd setup``: hardware poll, the ±2 GB profile rule, download plans, gated
files, and the host-file writer. Everything is faked — no GPU, no network,
no real downloads (the fake fetch writes sparse files of the recorded size).
"""
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock
from urllib.error import URLError

from depthdriver.cli.main import main
from depthdriver.config.host import load_host, update_host
from depthdriver import shipcatalog as catalog
from depthdriver import hwprofiles as profiles
from depthdriver.setup import cli, core


def _runner(stdout):
    class R:
        pass
    r = R()
    r.stdout = stdout
    return lambda *a, **k: r


class DownloadsAsk(TempDirCase):
    """The missing-files ask (issue #1820): the host file's [setup]
    downloads setting governs — ask by default, with the Author's
    three choices; "stop asking" writes "always" into the host file.
    The license-link ask beside it has the same shape."""

    ROW = {"file": "model.safetensors", "state": "missing",
           "source": {"repo": "x/y", "path": "model.safetensors"}, "dest": None}

    def _host_file(self, downloads="ask", license_links="ask"):
        path = Path(self.td.name) / "host.toml"
        path.write_text(f'[setup]\ndownloads = "{downloads}"\nlicense_links = "{license_links}"\n',
                        encoding="utf-8")
        return path

    def _host(self, downloads="ask"):
        return {"setup": {"downloads": downloads, "license_links": "ask"}}

    def test_always_never_asks(self):
        with mock.patch.object(cli, "_ask", side_effect=AssertionError("asked")):
            self.assertTrue(cli._ask_downloads([self.ROW], self._host("always"), None))

    def test_yes_downloads_and_keeps_asking(self):
        host_file = self._host_file()
        with mock.patch.object(cli, "_ask", return_value="y"):
            self.assertTrue(cli._ask_downloads([self.ROW], self._host(), host_file,
                                               can_ask=True))
        self.assertIn('downloads = "ask"', host_file.read_text(encoding="utf-8"))

    def test_stop_asking_flips_the_setting(self):
        host_file = self._host_file()
        with mock.patch.object(cli, "_ask", return_value="a"):
            self.assertTrue(cli._ask_downloads([self.ROW], self._host(), host_file,
                                               can_ask=True))
        self.assertIn('downloads = "always"', host_file.read_text(encoding="utf-8"))

    def test_no_terminal_downloads_unasked(self):
        # A run nobody can answer (a script, a pipe) is never asked —
        # it keeps the standing behaviour and downloads.
        with mock.patch.object(cli, "_ask", side_effect=AssertionError("asked")):
            self.assertTrue(cli._ask_downloads([self.ROW], self._host(), None,
                                               can_ask=False))

    def test_no_downloads_nothing_and_the_rows_wait(self):
        with mock.patch.object(cli, "_ask", return_value="n"), \
                mock.patch.object(core, "fetch", side_effect=AssertionError("fetched")), \
                mock.patch.object(cli, "_can_ask", return_value=True):
            outcome = cli._download_rows([dict(self.ROW, dest=Path(self.td.name) / "m.bin")],
                                         Path(self.td.name), host=self._host(),
                                         host_file=self._host_file())
        self.assertEqual([r["file"] for r in outcome["waiting"]], ["model.safetensors"])
        self.assertEqual(outcome["downloaded"], [])

    def test_the_license_link_ask_opens_only_on_a_yes(self):
        opened = []
        with mock.patch.object(cli, "_ask", return_value="n"), \
                mock.patch("webbrowser.open", opened.append):
            cli._open_license_link("https://example.test/license", self._host(), None,
                                   can_ask=True)
        self.assertEqual(opened, [])
        with mock.patch.object(cli, "_ask", return_value="y"), \
                mock.patch("webbrowser.open", opened.append):
            cli._open_license_link("https://example.test/license", self._host(), None,
                                   can_ask=True)
        self.assertEqual(opened, ["https://example.test/license"])

    def test_the_license_link_stop_asking_flips_its_setting(self):
        host_file = self._host_file()
        with mock.patch.object(cli, "_ask", return_value="a"), \
                mock.patch("webbrowser.open", lambda url: None):
            cli._open_license_link("https://example.test/license", self._host(), host_file,
                                   can_ask=True)
        self.assertIn('license_links = "always"', host_file.read_text(encoding="utf-8"))


class PollGpu(unittest.TestCase):
    def test_parses_nvidia_smi(self):
        with mock.patch.object(core.shutil, "which", return_value="/usr/bin/nvidia-smi"):
            gpu = core.poll_gpu(runner=_runner("NVIDIA GeForce RTX 3080 Laptop GPU, 16384 MiB\n"))
        self.assertEqual(gpu["name"], "NVIDIA GeForce RTX 3080 Laptop GPU")
        self.assertEqual(gpu["vram_mib"], 16384)
        self.assertEqual(gpu["vram_gb"], 16.0)

    def test_no_smi_no_gpu(self):
        with mock.patch.object(core.shutil, "which", return_value=None):
            self.assertIsNone(core.poll_gpu())

    def test_a_single_card_has_no_others(self):
        with mock.patch.object(core.shutil, "which", return_value="/usr/bin/nvidia-smi"):
            gpu = core.poll_gpu(runner=_runner("NVIDIA GeForce RTX 3080 Laptop GPU, 16384 MiB\n"))
        self.assertEqual(gpu["others"], [])

    def test_multiple_cards_profile_for_the_largest_and_name_the_rest(self):
        # #1362: nvidia-smi answers one line per card. A small display card
        # listed first must not win over the larger compute card — and the
        # smaller card is named in `others`, not silently dropped.
        out = ("NVIDIA GeForce GTX 1650, 4096 MiB\n"
               "NVIDIA GeForce RTX 4090, 24576 MiB\n")
        with mock.patch.object(core.shutil, "which", return_value="/usr/bin/nvidia-smi"):
            gpu = core.poll_gpu(runner=_runner(out))
        self.assertEqual(gpu["name"], "NVIDIA GeForce RTX 4090")
        self.assertEqual(gpu["vram_mib"], 24576)
        self.assertEqual(gpu["vram_gb"], 24.0)
        self.assertEqual([o["name"] for o in gpu["others"]], ["NVIDIA GeForce GTX 1650"])
        self.assertEqual(gpu["others"][0]["vram_mib"], 4096)

    def test_multiple_cards_largest_first_still_names_the_rest(self):
        out = ("NVIDIA GeForce RTX 4090, 24576 MiB\n"
               "NVIDIA GeForce GTX 1650, 4096 MiB\n")
        with mock.patch.object(core.shutil, "which", return_value="/usr/bin/nvidia-smi"):
            gpu = core.poll_gpu(runner=_runner(out))
        self.assertEqual(gpu["name"], "NVIDIA GeForce RTX 4090")
        self.assertEqual([o["name"] for o in gpu["others"]], ["NVIDIA GeForce GTX 1650"])

    def test_equal_cards_take_the_first_and_name_the_other(self):
        out = "Card A, 16384 MiB\nCard B, 16384 MiB\n"
        with mock.patch.object(core.shutil, "which", return_value="/usr/bin/nvidia-smi"):
            gpu = core.poll_gpu(runner=_runner(out))
        self.assertEqual(gpu["name"], "Card A")
        self.assertEqual([o["name"] for o in gpu["others"]], ["Card B"])


def _stats_opener(doc):
    body = json.dumps(doc).encode()
    return lambda url, timeout=None: io.BytesIO(body)


def _dispatch_runner(outputs):
    """A subprocess.run stand-in answering from a {tool name: stdout} table,
    keyed on the program name at the end of argv[0]'s path."""
    def run(argv, **k):
        r = type("R", (), {})()
        r.stdout = outputs.get(Path(argv[0]).name, "")
        return r
    return run


def _which_for(*tools):
    return lambda name: f"/usr/bin/{name}" if name in tools else None


# Recorded /system_stats replies, one per vendor (issue #1950's evidence
# standard: detection is proven against the reply each vendor's ComfyUI
# actually gives, never against a live machine).
NVIDIA_STATS = {"system": {"comfyui_version": "0.48.0"},
                "devices": [{"name": "cuda:0 NVIDIA GeForce RTX 3080 Laptop GPU : cudaMallocAsync",
                             "type": "cuda", "index": 0,
                             "vram_total": 17179869184, "vram_free": 15032385536}]}
AMD_STATS = {"devices": [{"name": "cuda:0 AMD Radeon RX 7900 XTX : native",
                          "type": "cuda", "index": 0,
                          "vram_total": 25753026560, "vram_free": 24000000000}]}
APPLE_STATS = {"devices": [{"name": "mps", "type": "mps", "index": 0,
                            "vram_total": 17179869184, "vram_free": 9000000000}]}
CPU_STATS = {"devices": [{"name": "cpu", "type": "cpu", "index": 0,
                          "vram_total": 34359738368, "vram_free": 17000000000}]}

ROCM_OUT = ("============================ ROCm System Management Interface ============================\n"
            "=================================== Product Info ===================================\n"
            "GPU[0] : Card Series: Radeon RX 7900 XTX\n"
            "GPU[0] : Card Model: 0x744c\n"
            "GPU[0] : Card Vendor: Advanced Micro Devices, Inc. [AMD/ATI]\n"
            "================================== Memory Usage ====================================\n"
            "GPU[0] : VRAM Total Memory (B): 25753026560\n"
            "GPU[0] : VRAM Total Used Memory (B): 1048576\n")

PROFILER_M2 = json.dumps({"SPDisplaysDataType": [
    {"_name": "spdisplays_text", "sppci_model": "Apple M2",
     "spdisplays_vendor": "Apple (0x106b)", "spdisplays_metal": "spdisplays_supported"}]})
PROFILER_RADEON = json.dumps({"SPDisplaysDataType": [
    {"_name": "spdisplays_text", "sppci_model": "Radeon Pro 560",
     "spdisplays_vram": "4 GB", "spdisplays_vendor": "AMD (0x1002)"}]})


class PollGpuVendors(unittest.TestCase):
    """Issue #1950: the poll reads any vendor's GPU — ComfyUI's
    /system_stats first (recorded replies per vendor), the vendor tools
    when ComfyUI is not running — and never an NVIDIA-shaped default."""

    def test_comfy_stats_nvidia(self):
        with mock.patch("shutil.which", return_value=None):
            gpu = core.poll_gpu(opener=_stats_opener(NVIDIA_STATS), comfy_url="http://comfy.invalid")
        self.assertEqual(gpu["name"], "NVIDIA GeForce RTX 3080 Laptop GPU")
        self.assertEqual(gpu["vendor"], "nvidia")
        self.assertEqual(gpu["vram_mib"], 16384)
        self.assertEqual(gpu["vram_gb"], 16.0)
        self.assertFalse(gpu["unified"])
        self.assertEqual(gpu["others"], [])

    def test_comfy_stats_amd(self):
        with mock.patch("shutil.which", return_value=None):
            gpu = core.poll_gpu(opener=_stats_opener(AMD_STATS), comfy_url="http://comfy.invalid")
        self.assertEqual(gpu["name"], "AMD Radeon RX 7900 XTX")
        self.assertEqual(gpu["vendor"], "amd")
        self.assertEqual(gpu["vram_mib"], 24560)

    def test_comfy_stats_apple_silicon_is_unified(self):
        with mock.patch("shutil.which", return_value=None):
            gpu = core.poll_gpu(opener=_stats_opener(APPLE_STATS), comfy_url="http://comfy.invalid")
        self.assertEqual(gpu["vendor"], "apple")
        self.assertTrue(gpu["unified"])
        self.assertEqual(gpu["vram_mib"], 16384)
        self.assertEqual(gpu["name"], "Apple silicon GPU")

    def test_comfy_stats_picks_the_largest_device_and_names_the_rest(self):
        doc = {"devices": [
            {"name": "cuda:0 NVIDIA GeForce GTX 1650", "type": "cuda", "index": 0,
             "vram_total": 4294967296, "vram_free": 1},
            {"name": "cuda:1 NVIDIA GeForce RTX 4090", "type": "cuda", "index": 1,
             "vram_total": 25769803776, "vram_free": 1}]}
        with mock.patch("shutil.which", return_value=None):
            gpu = core.poll_gpu(opener=_stats_opener(doc), comfy_url="http://comfy.invalid")
        self.assertEqual(gpu["name"], "NVIDIA GeForce RTX 4090")
        self.assertEqual([o["name"] for o in gpu["others"]], ["NVIDIA GeForce GTX 1650"])

    def test_comfy_cpu_only_device_is_not_a_gpu(self):
        # A CPU-only ComfyUI answers with a cpu device whose "VRAM" is
        # the machine's RAM — profiling for it would be a lie, so the
        # poll falls through to the vendor tools.
        runner = _dispatch_runner({"nvidia-smi": "NVIDIA GeForce RTX 3080 Laptop GPU, 16384 MiB\n"})
        with mock.patch("shutil.which", side_effect=_which_for("nvidia-smi")):
            gpu = core.poll_gpu(runner=runner, opener=_stats_opener(CPU_STATS),
                                comfy_url="http://comfy.invalid")
        self.assertEqual(gpu["vendor"], "nvidia")
        self.assertEqual(gpu["vram_mib"], 16384)

    def test_comfy_not_answering_falls_back_to_the_vendor_tools(self):
        def opener(url, timeout=None):
            raise URLError("nothing listening")
        runner = _dispatch_runner({"nvidia-smi": "NVIDIA GeForce RTX 3080 Laptop GPU, 16384 MiB\n"})
        with mock.patch("shutil.which", side_effect=_which_for("nvidia-smi")):
            gpu = core.poll_gpu(runner=runner, opener=opener, comfy_url="http://comfy.invalid")
        self.assertEqual(gpu["vendor"], "nvidia")

    def test_rocm_smi_fallback_reads_an_amd_card(self):
        runner = _dispatch_runner({"rocm-smi": ROCM_OUT})
        with mock.patch("shutil.which", side_effect=_which_for("rocm-smi")):
            gpu = core.poll_gpu(runner=runner)
        self.assertEqual(gpu["name"], "Radeon RX 7900 XTX")
        self.assertEqual(gpu["vendor"], "amd")
        self.assertEqual(gpu["vram_mib"], 24560)

    def test_system_profiler_fallback_reads_apple_silicon(self):
        answer = _dispatch_runner({"system_profiler": PROFILER_M2, "sysctl": "17179869184\n"})

        def runner(argv, **k):
            # macOS's sysctl knows only the full key (#3009).
            if Path(argv[0]).name == "sysctl" and argv[1:] != ["-n", "hw.memsize"]:
                return type("R", (), {"stdout": ""})()
            return answer(argv, **k)
        with mock.patch("shutil.which", side_effect=_which_for("system_profiler", "sysctl")):
            gpu = core.poll_gpu(runner=runner)
        self.assertEqual(gpu["name"], "Apple M2")
        self.assertEqual(gpu["vendor"], "apple")
        self.assertTrue(gpu["unified"])
        self.assertEqual(gpu["vram_mib"], 16384)

    def test_system_profiler_reads_a_discrete_cards_own_vram(self):
        runner = _dispatch_runner({"system_profiler": PROFILER_RADEON})
        with mock.patch("shutil.which", side_effect=_which_for("system_profiler")):
            gpu = core.poll_gpu(runner=runner)
        self.assertEqual(gpu["name"], "Radeon Pro 560")
        self.assertEqual(gpu["vendor"], "amd")
        self.assertFalse(gpu["unified"])
        self.assertEqual(gpu["vram_mib"], 4096)

    def test_no_answer_anywhere_is_none(self):
        with mock.patch("shutil.which", return_value=None):
            self.assertIsNone(core.poll_gpu(opener=_stats_opener(CPU_STATS),
                                            comfy_url="http://comfy.invalid"))


class MeasuredNote(unittest.TestCase):
    REF = {"id": "16gb", "measured_on": ["NVIDIA GeForce RTX 3080 Laptop GPU"]}

    def test_another_vendor_hears_the_profile_was_never_measured_on_it(self):
        note = core.measured_note(self.REF, {"name": "AMD Radeon RX 7900 XTX", "vendor": "amd"})
        self.assertIn("NVIDIA GeForce RTX 3080 Laptop GPU", note)
        self.assertIn("never on a card like yours", note)
        note = core.measured_note(self.REF, {"name": "Apple M2", "vendor": "apple"})
        self.assertIn("never on a card like yours", note)

    def test_the_measured_vendor_hears_no_note(self):
        gpu = {"name": "NVIDIA GeForce RTX 4090", "vendor": "nvidia"}
        self.assertIsNone(core.measured_note(self.REF, gpu))

    def test_an_unmeasured_profile_owes_no_note(self):
        gpu = {"name": "AMD Radeon RX 7900 XTX", "vendor": "amd"}
        self.assertIsNone(core.measured_note({"id": "12gb"}, gpu))
        self.assertIsNone(core.measured_note(self.REF, None))


class Assess(unittest.TestCase):
    def test_reference_card_takes_the_tested_profile(self):
        v = core.assess(16.0)
        self.assertEqual(v["auto"]["id"], "16gb")
        self.assertFalse(v["below_all"])

    def test_within_2gb_of_tested_still_auto(self):
        self.assertEqual(core.assess(15.0)["auto"]["id"], "16gb")
        self.assertEqual(core.assess(14.0)["auto"]["id"], "16gb")

    def test_12gb_card_gets_untested_offers_not_a_silent_pick(self):
        v = core.assess(12.0)
        self.assertIsNone(v["auto"])
        self.assertEqual([p["id"] for p in v["near_untested"]], ["12gb"])
        self.assertEqual(v["highest"]["id"], "24gb")
        self.assertFalse(v["below_all"])

    def test_big_card_with_nothing_near_gets_the_highest_tier(self):
        v = core.assess(20.0)
        self.assertIsNone(v["auto"])
        self.assertEqual(v["near_untested"], [])
        self.assertEqual(v["highest"]["id"], "24gb")

    def test_tiny_card_is_below_everything(self):
        v = core.assess(4.0)
        self.assertTrue(v["below_all"])
        self.assertIsNone(v["auto"])


def _planted_profile(pid, label, vram_gb, status):
    return {"id": pid, "label": label, "vram_gb": vram_gb, "status": status}


class ChooseProfileInteractive(unittest.TestCase):
    """The interactive picker's Enter offer names the profile it takes
    (issue #1845): the number, the label and the id, exactly as the printed
    list presents that profile — never a bare "the tested fit" when the
    person answering cannot tell which profile that is."""

    def _pick(self, vram_gb, answers, allp=None):
        prompts = []

        def fake_ask(prompt):
            prompts.append(prompt)
            return answers.pop(0) if answers else ""

        out = io.StringIO()
        patches = [mock.patch.object(cli, "_ask", fake_ask)]
        if allp is not None:
            patches.append(mock.patch.object(profiles, "all_profiles", return_value=allp))
        for p in patches:
            p.start()
        try:
            with redirect_stdout(out):
                picked = cli._choose_profile({"vram_gb": vram_gb}, Path("host.toml"), True)
        finally:
            for p in patches:
                p.stop()
        return picked, prompts, out.getvalue()

    def test_enter_offer_names_the_tested_fit_and_enter_takes_it(self):
        picked, prompts, listing = self._pick(16.0, [""])
        self.assertEqual(picked["id"], "16gb")
        self.assertEqual(len(prompts), 1)
        prompt = prompts[0]
        # The number named is the picked profile's own row in the list above.
        row = next(line for line in listing.splitlines() if "(16gb," in line)
        number = row.strip().split(".", 1)[0]
        self.assertIn(f"Enter for the tested fit: {number} = 16 GB GPU (baseline) (16gb)", prompt)

    def test_the_named_profile_is_the_one_the_fit_test_picked(self):
        # Two tested profiles stand within the ±2 GB rule of a 16 GB card;
        # the fit test picks the exact one (16 GB), which stands second in
        # the list. The offer must name that one, at its own number.
        allp = {
            "bigref": _planted_profile("bigref", "18 GB GPU (planted)", 18, "reference"),
            "exactref": _planted_profile("exactref", "16 GB GPU (planted)", 16, "reference"),
            "small": _planted_profile("small", "8 GB GPU (planted)", 8, "community"),
        }
        picked, prompts, _ = self._pick(16.0, [""], allp)
        self.assertEqual(picked["id"], "exactref")
        self.assertIn("Enter for the tested fit: 2 = 16 GB GPU (planted) (exactref)", prompts[0])
        self.assertNotIn("1 = 18 GB GPU (planted)", prompts[0])

    def test_typing_the_named_number_takes_the_same_profile(self):
        allp = {
            "bigref": _planted_profile("bigref", "18 GB GPU (planted)", 18, "reference"),
            "exactref": _planted_profile("exactref", "16 GB GPU (planted)", 16, "reference"),
        }
        picked, _, _ = self._pick(16.0, ["2"], allp)
        self.assertEqual(picked["id"], "exactref")
        picked, _, _ = self._pick(16.0, ["1"], allp)
        self.assertEqual(picked["id"], "bigref")

    def test_no_tested_fit_keeps_the_plain_prompt(self):
        # A 12 GB card has no tested fit: the offer is the pre-#1845 wording,
        # with no Enter clause at all.
        _, prompts, _ = self._pick(12.0, ["1"])
        self.assertEqual(prompts[0], "Which profile? [number] ")


class PlanFiles(TempDirCase):
    def setUp(self):
        super().setUp()
        self.models = Path(self.td.name) / "models"
        self.models.mkdir()

    def test_wrong_size_is_named_not_overwritten(self):
        vae = self.models / "vae"
        vae.mkdir()
        (vae / "flux2-vae.safetensors").write_bytes(b"tiny")
        rows = {r["file"]: r for r in core.plan_files(["klein-base-4b"], self.models)}
        self.assertEqual(rows["flux2-vae.safetensors"]["state"], "wrong-size")

    def test_a_file_in_the_wrong_folder_reads_missing(self):
        # Issue #1745: presence for a file whose source names a folder
        # is judged at its dest. A copy in another folder is one the
        # loader never reads, so the row reads "missing" and setup
        # fetches the file to its recorded home; at the dest the same
        # file reads "ready" when its size matches, "wrong-size" when
        # it does not.
        src = {"repo": "Example/Repo", "path": "checkpoints/f.safetensors",
               "folder": "checkpoints", "size": 3, "license": "MIT",
               "page": "https://example.invalid", "gated": False}
        fake = {"w": {"id": "w", "models": {"files": ["f.safetensors"],
                                            "download": {"f.safetensors": src}}}}
        with mock.patch.object(core.catalog, "workflow",
                               side_effect=lambda wid: fake.get(wid)):
            wrong = self.models / "diffusion_models"
            wrong.mkdir()
            (wrong / "f.safetensors").write_bytes(b"abc")
            rows = {r["file"]: r for r in core.plan_files(["w"], self.models)}
            self.assertEqual(rows["f.safetensors"]["state"], "missing")
            self.assertEqual(rows["f.safetensors"]["dest"],
                             self.models / "checkpoints" / "f.safetensors")
            right = self.models / "checkpoints"
            right.mkdir()
            (right / "f.safetensors").write_bytes(b"abc")
            rows = {r["file"]: r for r in core.plan_files(["w"], self.models)}
            self.assertEqual(rows["f.safetensors"]["state"], "ready")
            (right / "f.safetensors").write_bytes(b"abcd")
            rows = {r["file"]: r for r in core.plan_files(["w"], self.models)}
            self.assertEqual(rows["f.safetensors"]["state"], "wrong-size")

    def test_a_file_with_no_recorded_folder_matches_by_name_anywhere(self):
        # The fallback the folder judgement keeps: no download entry,
        # no recorded folder — the base-name match anywhere still counts.
        fake = {"w": {"id": "w", "models": {"files": ["f.safetensors"]}}}
        with mock.patch.object(core.catalog, "workflow",
                               side_effect=lambda wid: fake.get(wid)):
            sub = self.models / "anywhere"
            sub.mkdir()
            (sub / "f.safetensors").write_bytes(b"abc")
            rows = {r["file"]: r for r in core.plan_files(["w"], self.models)}
            self.assertEqual(rows["f.safetensors"]["state"], "ready")

    def test_unrecorded_source_is_none_not_guessed(self):
        rows = {r["file"]: r for r in core.plan_files(["sdxl"], self.models)}
        self.assertIsNone(rows["sd_xl_base_1.0.safetensors"]["source"])

    def test_recorded_source_beats_an_unrecorded_one_in_either_order(self):
        # #1360: a workflow that records no source for a file never
        # overrides one that does — a source-less listing never flips a
        # downloadable file to "get it by hand", in either plan order.
        # Pinned on a stubbed catalog so the resolver behaviour is tested
        # as core's own, whatever the shipped catalog records (since
        # #1480 every workflow listing these files records the source).
        src = {"repo": "Example/Repo", "path": "vae/f.safetensors", "folder": "vae",
               "size": 3, "license": "MIT", "page": "https://example.invalid",
               "gated": False}
        fake = {
            "bare": {"id": "bare", "models": {"files": ["f.safetensors"]}},
            "recorded": {"id": "recorded",
                         "models": {"files": ["f.safetensors"],
                                    "download": {"f.safetensors": src}}},
        }
        with mock.patch.object(core.catalog, "workflow",
                               side_effect=lambda wid: fake.get(wid)):
            for ids in (["bare", "recorded"], ["recorded", "bare"]):
                rows = {r["file"]: r for r in core.plan_files(ids, self.models)}
                row = rows["f.safetensors"]
                self.assertEqual(row["source"], src, ids)
                self.assertEqual(row["dest"], self.models / "vae" / "f.safetensors")
                self.assertEqual(row["source_conflicts"], [])

    def test_shared_qwen_files_resolve_identically_in_either_order(self):
        # The three Qwen Image files are listed by qwen-int8, tile-seamless
        # and wang-masked-edit, all recording the identical source (#1480
        # recorded the entries on the two tile workflows; before that,
        # this pair was #1360's recorded-vs-unrecorded case). In either
        # plan order the one source governs, with no conflict named.
        for ids in (["tile-seamless", "qwen-int8"], ["qwen-int8", "tile-seamless"]):
            rows = {r["file"]: r for r in core.plan_files(ids, self.models)}
            row = rows["qwen_image_2.1_vae_bf16.safetensors"]
            self.assertIsNotNone(row["source"], ids)
            self.assertEqual(row["source"]["repo"], "Comfy-Org/Qwen-Image-2.1")
            self.assertEqual(row["dest"], self.models / "vae" / "qwen_image_2.1_vae_bf16.safetensors")
            self.assertEqual(row["source_conflicts"], [])

    def test_tile_workflows_carry_the_qwen_sources_themselves(self):
        # #1480: a plan whose only listing of the three Qwen Image files
        # is tile-seamless or wang-masked-edit (e.g. a Studio download
        # set picked by hand) still plans them as downloadable — each
        # file's source the identical entry qwen-int8 records, so the
        # copies cannot drift into a #1360-style conflict unnoticed.
        ref = {r["file"]: r["source"]
               for r in core.plan_files(["qwen-int8"], self.models)}
        self.assertEqual(len(ref), 3)
        for wid in ("tile-seamless", "wang-masked-edit"):
            rows = {r["file"]: r for r in core.plan_files([wid], self.models)}
            self.assertEqual(set(rows), set(ref), wid)
            for fname, row in rows.items():
                self.assertEqual(row["source"], ref[fname], (wid, fname))
                self.assertEqual(row["dest"],
                                 self.models / ref[fname]["folder"] / fname)
                self.assertEqual(row["source_conflicts"], [])

    def test_agreeing_sources_are_not_a_conflict(self):
        # qwen-int8 and qwen-int8-edit record identical download entries for
        # the shared files: one source, recorded twice — not a conflict.
        rows = {r["file"]: r for r in core.plan_files(["qwen-int8", "qwen-int8-edit"], self.models)}
        row = rows["qwen_image_2.1_vae_bf16.safetensors"]
        self.assertEqual(row["source"]["repo"], "Comfy-Org/Qwen-Image-2.1")
        self.assertEqual(row["source_conflicts"], [])
        self.assertEqual(set(row["workflows"]), {"qwen-int8", "qwen-int8-edit"})

    def test_qwen3vl_encoder_agrees_across_vl_and_image_workflows(self):
        # #1498: qwen3vl_8b_int8_convrot.safetensors is one file published
        # in two repos — Comfy-Org hosts the identical blob (same sha256,
        # same size) at the same path in Qwen3-VL and in Qwen-Image-2.1,
        # which republishes the encoder so the image workflows fetch
        # everything from one repo. The catalog records that one source —
        # Comfy-Org/Qwen-Image-2.1, as the seven Qwen Image workflows
        # already did — on every workflow listing the file, qwen3-vl-int8
        # included, so a plan mixing the two names no source conflict.
        for ids in (["qwen3-vl-int8", "qwen-int8"], ["qwen-int8", "qwen3-vl-int8"]):
            rows = {r["file"]: r for r in core.plan_files(ids, self.models)}
            row = rows["qwen3vl_8b_int8_convrot.safetensors"]
            self.assertEqual(row["source"]["repo"], "Comfy-Org/Qwen-Image-2.1", ids)
            self.assertEqual(row["source"]["page"],
                             "https://huggingface.co/Comfy-Org/Qwen-Image-2.1", ids)
            self.assertEqual(row["source_conflicts"], [], ids)
            self.assertEqual(set(row["workflows"]), {"qwen3-vl-int8", "qwen-int8"}, ids)

    def test_one_publication_is_never_recorded_from_two_repos(self):
        # #1498, the catalog-wide rule the case above is one instance of:
        # two recorded sources for one file that agree on path, size,
        # license and gated describe the same publication — they may not
        # name different repos (or pages), or every plan mixing their
        # workflows reports a source conflict over the same bytes.
        # Genuinely different publications (flux2-vae: another path,
        # license and gate) stay a real, nameable choice.
        recorded = {}
        for w in catalog.workflows():
            sources = (w.get("models") or {}).get("download") or {}
            for fname, src in sources.items():
                entries = recorded.setdefault(fname, [])
                if src not in entries:
                    entries.append(src)
        for fname, entries in sorted(recorded.items()):
            for a in entries:
                for b in entries:
                    same_publication = all(
                        a.get(k) == b.get(k)
                        for k in ("path", "size", "license", "gated"))
                    if same_publication:
                        self.assertEqual(a["repo"], b["repo"], fname)
                        self.assertEqual(a["page"], b["page"], fname)

    def test_differing_sources_are_a_named_conflict(self):
        # #1360: flux2-vae.safetensors is recorded from two repos under two
        # licenses — Comfy-Org/Flux-2-Klein-4B (Apache-2.0, not gated) by the
        # Klein workflows, black-forest-labs/flux-3-image-klein-comfy (FLUX
        # Kommunity License, gated) by the Flux 3 ones. The row names both,
        # with the workflows that recorded each; the first in plan order
        # governs, in either order.
        for ids, governing in ((["klein-base-4b", "flux3-klein"], "Comfy-Org/Flux-2-Klein-4B"),
                               (["flux3-klein", "klein-base-4b"], "black-forest-labs/flux-3-image-klein-comfy")):
            rows = {r["file"]: r for r in core.plan_files(ids, self.models)}
            row = rows["flux2-vae.safetensors"]
            self.assertEqual(row["source"]["repo"], governing, ids)
            by_repo = {e["source"]["repo"]: e for e in row["source_conflicts"]}
            self.assertEqual(set(by_repo), {"Comfy-Org/Flux-2-Klein-4B",
                                            "black-forest-labs/flux-3-image-klein-comfy"})
            self.assertEqual(by_repo["Comfy-Org/Flux-2-Klein-4B"]["workflows"], ["klein-base-4b"])
            self.assertEqual(by_repo["black-forest-labs/flux-3-image-klein-comfy"]["workflows"], ["flux3-klein"])
            self.assertFalse(by_repo["Comfy-Org/Flux-2-Klein-4B"]["source"]["gated"])
            self.assertTrue(by_repo["black-forest-labs/flux-3-image-klein-comfy"]["source"]["gated"])


class SourceConflictNote(unittest.TestCase):
    def test_the_cli_note_names_both_sources_and_the_governing_rule(self):
        from depthdriver.setup import cli
        with tempfile.TemporaryDirectory() as tmp:
            rows = core.plan_files(["klein-base-4b", "flux3-klein"], Path(tmp))
            out = io.StringIO()
            with redirect_stdout(out):
                cli._print_source_conflicts(rows)
        text = out.getvalue()
        self.assertIn("flux2-vae.safetensors", text)
        self.assertIn("Comfy-Org/Flux-2-Klein-4B", text)
        self.assertIn("black-forest-labs/flux-3-image-klein-comfy", text)
        self.assertIn("Apache-2.0", text)
        self.assertIn("FLUX Kommunity License", text)
        self.assertIn("Setup uses the first source listed", text)

    def test_no_conflict_prints_no_note(self):
        from depthdriver.setup import cli
        with tempfile.TemporaryDirectory() as tmp:
            rows = core.plan_files(["klein-base-4b"], Path(tmp))
            out = io.StringIO()
            with redirect_stdout(out):
                cli._print_source_conflicts(rows)
        self.assertEqual(out.getvalue(), "")


class Fetch(unittest.TestCase):
    def test_fetch_writes_and_checks_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "diffusion_models" / "x.safetensors"
            source = {"repo": "a/b", "path": "x.safetensors", "size": 5}
            opener = lambda req, timeout=None: io.BytesIO(b"12345")
            core.fetch(source, dest, opener=opener)
            self.assertEqual(dest.read_bytes(), b"12345")
            self.assertFalse(Path(str(dest) + ".part").exists())

    def test_fetch_rejects_a_short_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "x.safetensors"
            source = {"repo": "a/b", "path": "x.safetensors", "size": 9}
            opener = lambda req, timeout=None: io.BytesIO(b"123")
            with self.assertRaises(Exception):
                core.fetch(source, dest, opener=opener)
            self.assertFalse(dest.exists())


class UpdateHost(unittest.TestCase):
    def test_sets_values_and_keeps_the_rest(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "host.toml"
            update_host(path, {("gpu", "profile"): "12gb"})
            host = load_host({"DD_HOST_FILE": str(path)})
            self.assertEqual(host["gpu"]["profile"], "12gb")
            text = path.read_text(encoding="utf-8")
            self.assertIn("# DepthDriver host file", text)  # template comments survive
            update_host(path, {("telemetry", "enabled"): True, ("gpu", "vram_gb"): 12})
            host = load_host({"DD_HOST_FILE": str(path)})
            self.assertTrue(host["telemetry"]["enabled"])
            self.assertEqual(host["gpu"]["vram_gb"], 12)
            self.assertEqual(host["gpu"]["profile"], "12gb")


def _fake_fetch(source, dest, token=None):
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "wb") as fh:
        fh.truncate(int(source["size"]))
    return dest


class SetupCli(unittest.TestCase):
    def run_setup(self, argv, gpu_gb, answers=(), comfy_root=True, preplace=(), gpu_others=(),
                  machine_code=0, doctor_code=0, in_game=False):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        models = root / "models"
        models.mkdir()
        for name in preplace:
            p = models / name
            with open(p, "wb") as fh:
                fh.truncate(1)
        host = root / "host.toml"
        # as_posix: a Windows temp path's backslashes are not legal TOML.
        host.write_text(f'[comfy]\nroot = "{root.as_posix()}"\n' if comfy_root else "", encoding="utf-8")
        if in_game:
            (root / "depthdriver.toml").write_text("", encoding="utf-8")
        out = io.StringIO()
        fetches = []
        self.doctor_calls = {"machine": 0, "full": 0}
        def fake_machine():
            self.doctor_calls["machine"] += 1
            return machine_code
        def fake_doctor(args):
            self.doctor_calls["full"] += 1
            return doctor_code
        def fetch(source, dest, token=None):
            fetches.append(dest.name)
            return _fake_fetch(source, dest, token)
        # Setup finishes with the doctor's checks: the full doctor when
        # find_game can see a game, the machine half alone outside one
        # (issue #1361). Both are faked here and record their calls; run
        # from the temp dir, which has a depthdriver.toml only when the
        # test plants one, so the exit code is the downloads' and the
        # faked check's own.
        old = os.getcwd()
        os.chdir(root)
        try:
            with mock.patch.dict("os.environ", {"DD_HOST_FILE": str(host), "DD_GAME": ""}), \
                 mock.patch.object(core, "poll_gpu", return_value={"name": "Fake", "vram_mib": int(gpu_gb * 1024), "vram_gb": float(gpu_gb),
                                                                   "others": [{"name": n, "vram_mib": int(g * 1024), "vram_gb": float(g)} for n, g in gpu_others]}), \
                 mock.patch.object(core, "fetch", side_effect=fetch), \
                 mock.patch.object(core, "comfy_up", return_value=True), \
                 mock.patch("depthdriver.setup.doctor.doctor_machine", side_effect=fake_machine), \
                 mock.patch("depthdriver.setup.doctor.cmd_doctor", side_effect=fake_doctor), \
                 mock.patch("builtins.input", side_effect=list(answers)) as ask:
                with redirect_stdout(out):
                    code = main(["setup", *argv])
        finally:
            os.chdir(old)
        return code, out.getvalue(), host, fetches

    def test_16gb_auto_flow_downloads_everything(self):
        code, out, host, fetches = self.run_setup([], 16)
        self.assertIn("A tested profile covers your card", out)
        self.assertIn("flux-2-klein-base-4b-fp8.safetensors", fetches)
        # #542 closed the last gaps in this profile (hi3d + stable-audio):
        # every file has a recorded source, so nothing is left manual.
        for name in ("hi3d_v1_int8.safetensors", "dinov2-large.safetensors",
                     "clip-vit-large-patch14.safetensors", "stable_audio_3.safetensors"):
            self.assertIn(name, fetches)
        self.assertNotIn("no download source is recorded", out)
        self.assertEqual(code, 0, out)
        self.assertEqual(load_host({"DD_HOST_FILE": str(host)})["gpu"]["profile"], "16gb")

    def test_setup_outside_a_game_still_runs_the_machine_check(self):
        # Issue #1361: outside a game folder the doctor never ran, yet
        # setup could exit 0 — "downloaded and checked" with nothing
        # checked. A failing machine half must now carry the exit code.
        code, out, host, fetches = self.run_setup([], 16, machine_code=1)
        self.assertEqual(self.doctor_calls, {"machine": 1, "full": 0})
        self.assertIn("machine half of the check", out)
        self.assertEqual(code, 1, out)

    def test_setup_outside_a_game_clean_machine_check_keeps_zero(self):
        code, out, host, fetches = self.run_setup([], 16, machine_code=0)
        self.assertEqual(self.doctor_calls, {"machine": 1, "full": 0})
        self.assertEqual(code, 0, out)

    def test_setup_inside_a_game_runs_the_full_doctor(self):
        code, out, host, fetches = self.run_setup([], 16, doctor_code=1, in_game=True)
        self.assertEqual(self.doctor_calls, {"machine": 0, "full": 1})
        self.assertEqual(code, 1, out)

    def test_16gb_with_everything_present_is_zero(self):
        names = set()
        for wid in core.profile_workflows(core.profiles.all_profiles()["16gb"]):
            w = catalog.workflow(wid)
            names.update((w.get("models") or {}).get("files") or [])
        # preplace only the unrecorded ones; the rest arrive through the fake fetch
        unrecorded = [n for n in names
                      if not any((catalog.workflow(w).get("models") or {}).get("download", {}).get(n)
                                 for w in core.profile_workflows(core.profiles.all_profiles()["16gb"]))]
        code, out, host, fetches = self.run_setup([], 16, preplace=unrecorded)
        self.assertEqual(code, 0, out)

    def test_12gb_flow_offers_and_telemetry_only_on_yes(self):
        code, out, host, fetches = self.run_setup([], 12, answers=["1", "y"])
        self.assertIn("No tested profile covers a card within 2 GB of yours", out)
        self.assertIn("untested 12 GB GPU", out)
        host_doc = load_host({"DD_HOST_FILE": str(host)})
        self.assertEqual(host_doc["gpu"]["profile"], "12gb")
        self.assertTrue(host_doc["telemetry"]["enabled"])

    def test_12gb_telemetry_no_leaves_it_off(self):
        code, out, host, fetches = self.run_setup([], 12, answers=["1", "n"])
        self.assertIn("Telemetry stays off", out)
        self.assertFalse(load_host({"DD_HOST_FILE": str(host)})["telemetry"]["enabled"])

    def test_tiny_card_is_sent_to_the_studio_route(self):
        code, out, host, fetches = self.run_setup([], 4)
        self.assertEqual(code, 1)
        self.assertIn("Studio", out)
        self.assertEqual(fetches, [])

    def test_a_second_card_is_named_not_silently_ignored(self):
        # #1362: the poll profiled for the 16 GB card and saw a second,
        # smaller card. Setup says so in the open, and the host file still
        # records the card that was profiled for.
        code, out, host, fetches = self.run_setup([], 16, gpu_others=(("Little Display Card", 4),))
        self.assertEqual(code, 0, out)
        self.assertIn("Little Display Card", out)
        self.assertIn("also in this machine", out)
        self.assertEqual(load_host({"DD_HOST_FILE": str(host)})["gpu"]["vram_gb"], 16)

    def test_no_gpu_message_names_the_supported_vendors(self):
        # Issue #1950's evidence standard: when no supported GPU
        # answers, setup's refusal names the supported vendors in
        # plain words — it no longer speaks as if NVIDIA were the
        # only hardware there is.
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        host = Path(tmp.name) / "host.toml"
        out = io.StringIO()
        with mock.patch.dict("os.environ", {"DD_HOST_FILE": str(host), "DD_GAME": ""}), \
             mock.patch.object(core, "poll_gpu", return_value=None):
            with redirect_stdout(out):
                code = main(["setup"])
        self.assertEqual(code, 1)
        text = out.getvalue()
        self.assertIn("No supported GPU answered", text)
        for vendor in ("NVIDIA", "AMD", "Apple"):
            self.assertIn(vendor, text)

    def test_an_amd_card_on_the_measured_profile_hears_the_note(self):
        # The 16 GB profile was measured on NVIDIA hardware; an AMD
        # card it covers by size is told so in the open, not silently
        # profiled as if it were the measured machine.
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "models").mkdir()
        host = root / "host.toml"
        host.write_text(f'[comfy]\nroot = "{root.as_posix()}"\n', encoding="utf-8")
        out = io.StringIO()
        # A 16 GB AMD card: the tested profile covers it by size, and
        # the measurement note is the only thing standing between it
        # and a silent NVIDIA-shaped default.
        gpu = {"name": "AMD Radeon RX 7900 XT", "vram_mib": 16384, "vram_gb": 16.0,
               "vendor": "amd", "unified": False, "others": []}
        old = os.getcwd()
        os.chdir(root)
        try:
            with mock.patch.dict("os.environ", {"DD_HOST_FILE": str(host), "DD_GAME": ""}), \
                 mock.patch.object(core, "poll_gpu", return_value=gpu), \
                 mock.patch.object(core, "fetch", side_effect=_fake_fetch), \
                 mock.patch.object(core, "comfy_up", return_value=True), \
                 mock.patch("depthdriver.setup.doctor.doctor_machine", return_value=0):
                with redirect_stdout(out):
                    code = main(["setup"])
        finally:
            os.chdir(old)
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn("never on a card like yours (AMD Radeon RX 7900 XT)", out.getvalue())

    def test_missing_comfyui_is_plain_and_installs_nothing(self):
        code, out, host, fetches = self.run_setup([], 16, comfy_root=False)
        self.assertEqual(code, 1)
        self.assertIn("install it first", out)
        self.assertEqual(fetches, [])

    def test_interactive_gated_files_wait_for_the_users_own_yes(self):
        ids = [w["id"] for w in catalog.workflows() if (w.get("models") or {}).get("files")]
        krea = str(ids.index("krea2-turbo") + 1)
        code, out, host, fetches = self.run_setup(["--interactive"], 16, answers=["3", krea, "n"])
        self.assertIn("License: Krea 2 Community License", out)
        self.assertIn("never accepts a license for you", out)
        self.assertEqual(fetches, [])
        code, out, host, fetches = self.run_setup(["--interactive"], 16, answers=["3", krea, "y"])
        self.assertEqual(set(fetches), {"krea2_turbo_fp8_scaled.safetensors", "qwen3vl_4b_fp8_scaled.safetensors", "qwen_image_vae.safetensors"})
        self.assertEqual(code, 0, out)

    def test_zero_and_negative_picks_download_nothing(self):
        for answer in ("0", "-1", "1,-2"):
            code, out, host, fetches = self.run_setup(["--interactive"], 16, answers=["3", answer])
            self.assertEqual(fetches, [], answer)
            self.assertIn("That list does not parse", out)
            self.assertEqual(code, 1, answer)


if __name__ == "__main__":
    unittest.main()

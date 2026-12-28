"""GPU discovery for setup, the doctor and the Studio's Hardware page —
vendor-neutral since issue #1950 (Vira's 2026-12-13 ruling: AMD and
Apple machines are in scope alongside NVIDIA).

One card dict per GPU: {name, vram_mib, vram_gb, vendor, unified}.
`vendor` is "nvidia", "amd", "apple", "intel" or "unknown"; `unified`
marks memory the CPU and GPU share (Apple silicon), where the figure
is the machine's memory, not a card's own.

The sources, in the order they are tried — the first that answers
governs, and every source's cards go through the same biggest-card
rule (core.poll_gpu):

1. ComfyUI's `/system_stats`, when its URL is known: it reports the
   devices of any vendor, and it is the read the comfy client already
   makes for VRAM. A CPU "device" is not a GPU and never profiles.
2. `nvidia-smi` (NVIDIA's own tool, the pre-#1950 read).
3. `rocm-smi` (AMD's tool, on ROCm machines).
4. The macOS system report (`system_profiler`), with `sysctl` naming
   the unified memory Apple silicon's GPU shares.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from urllib.request import urlopen

SUPPORTED_VENDORS = ("NVIDIA", "AMD", "Apple")


def vendor_of(name: str, device_type: str = "") -> str:
    """The vendor a device name (or ComfyUI device type) belongs to.
    MPS is Apple's: ComfyUI names the type, not the silicon."""
    low = f"{name} {device_type}".lower()
    if device_type == "mps" or "apple" in low:
        return "apple"
    if "nvidia" in low or "geforce" in low or "quadro" in low or "tesla" in low:
        return "nvidia"
    if "amd" in low or "radeon" in low:
        return "amd"
    if "intel" in low or device_type == "xpu":
        return "intel"
    return "unknown"


def _card(name: str, vram_mib: int, vendor: str, unified: bool = False) -> dict:
    return {"name": name, "vram_mib": int(vram_mib), "vram_gb": vram_mib / 1024,
            "vendor": vendor, "unified": unified}


# ---- ComfyUI /system_stats ---------------------------------------------------------

def comfy_cards(url: str, opener=urlopen) -> list[dict]:
    """The GPUs ComfyUI's /system_stats names, from any vendor."""
    try:
        with opener(url.rstrip("/") + "/system_stats", timeout=5) as resp:
            stats = json.loads(resp.read())
    except Exception:
        return []
    devices = stats.get("devices") if isinstance(stats, dict) else None
    if not isinstance(devices, list):
        return []
    cards = []
    for dev in devices:
        if not isinstance(dev, dict):
            continue
        dtype = str(dev.get("type") or "")
        if dtype == "cpu":
            continue
        total = dev.get("vram_total")
        if not isinstance(total, int) or total <= 0:
            continue
        raw = str(dev.get("name") or "").strip()
        name = re.sub(r"^\S+:\d+\s+", "", raw)  # "cuda:0 NVIDIA ..." → "NVIDIA ..."
        name = name.split(" : ")[0].strip() or raw
        vendor = vendor_of(name, dtype)
        if vendor == "apple" and name.lower() in ("", "mps"):
            name = "Apple silicon GPU"
        cards.append(_card(name, total // (1024 * 1024), vendor, unified=dtype == "mps"))
    return cards


# ---- vendor tools ------------------------------------------------------------------

def nvidia_cards(runner=subprocess.run) -> list[dict]:
    """nvidia-smi's cards, one line each (the read setup always made)."""
    smi = shutil.which("nvidia-smi")
    if not smi:
        return []
    try:
        out = runner([smi, "--query-gpu=name,memory.total", "--format=csv,noheader"],
                     capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return []
    cards = []
    for line in out.splitlines():
        name, _, mem = line.rpartition(",")
        try:
            mib = int(mem.strip().split()[0])
        except (ValueError, IndexError):
            continue
        name = name.strip()
        vendor = vendor_of(name)
        cards.append(_card(name, mib, vendor if vendor != "unknown" else "nvidia"))
    return cards


_ROCM_SERIES = re.compile(r"GPU\[(\d+)\]\s*:\s*Card Series:\s*(.+?)\s*$", re.M | re.I)
_ROCM_VRAM = re.compile(r"GPU\[(\d+)\]\s*:\s*VRAM Total Memory \(B\):\s*(\d+)", re.M)


def amd_cards(runner=subprocess.run) -> list[dict]:
    """rocm-smi's cards: product names and VRAM totals, paired by GPU index."""
    smi = shutil.which("rocm-smi")
    if not smi:
        return []
    try:
        out = runner([smi, "--showproductname", "--showmeminfo", "vram"],
                     capture_output=True, text=True, timeout=5).stdout or ""
    except (OSError, subprocess.SubprocessError):
        return []
    names = {int(i): n.strip() for i, n in _ROCM_SERIES.findall(out)}
    cards = []
    for idx, total in _ROCM_VRAM.findall(out):
        i = int(idx)
        cards.append(_card(names.get(i) or "AMD GPU", int(total) // (1024 * 1024), "amd"))
    return cards


def apple_cards(runner=subprocess.run) -> list[dict]:
    """The macOS system report's GPUs. A discrete card names its own VRAM;
    Apple silicon names none — its GPU shares the machine's memory, which
    sysctl reports."""
    prof = shutil.which("system_profiler")
    if not prof:
        return []
    try:
        out = runner([prof, "SPDisplaysDataType", "-json"],
                     capture_output=True, text=True, timeout=5).stdout or ""
        items = json.loads(out).get("SPDisplaysDataType") or []
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    cards = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get("sppci_model") or "").strip()
        if not name:
            continue
        mib = None
        m = re.match(r"([\d.]+)\s*GB", str(item.get("spdisplays_vram") or ""))
        if m:
            mib = int(float(m.group(1)) * 1024)
        if mib is None:
            sysctl = shutil.which("sysctl")
            if not sysctl:
                continue
            try:
                mem = runner([sysctl, "-n", "hw.memsize"],
                             capture_output=True, text=True, timeout=5).stdout.strip()
                mib = int(mem) // (1024 * 1024)
            except (OSError, subprocess.SubprocessError, ValueError):
                continue
        vendor = vendor_of(name)
        cards.append(_card(name, mib, vendor, unified=vendor == "apple"))
    if not cards and not items:
        cards = _headless_apple(runner)
    return cards


def _headless_apple(runner) -> list[dict]:
    """An Apple silicon machine whose system report lists no display — a
    macOS virtual machine (issue #3035). Its GPU is the chip's own, so
    sysctl's chip name and memory name the card."""
    sysctl = shutil.which("sysctl")
    if not sysctl:
        return []
    try:
        chip = runner([sysctl, "-n", "machdep.cpu.brand_string"],
                      capture_output=True, text=True, timeout=5).stdout.strip()
        if not chip.startswith("Apple"):
            return []
        mem = runner([sysctl, "-n", "hw.memsize"], capture_output=True, text=True, timeout=5).stdout.strip()
        return [_card(chip, int(mem) // (1024 * 1024), "apple", unified=True)]
    except (OSError, subprocess.SubprocessError, ValueError, AttributeError):
        return []


def driver_version(runner=subprocess.run) -> str | None:
    """The GPU driver version the vendor's own tool states, or None
    when no vendor tool answers. A run record names the stack it ran
    against (issue #2828), and the driver is the one member
    ComfyUI's /system_stats never states — so the record reads it
    from the machine the run stands on, through the same vendor
    tools discovery reads."""
    smi = shutil.which("nvidia-smi")
    if smi:
        try:
            out = runner([smi, "--query-gpu=driver_version", "--format=csv,noheader"],
                         capture_output=True, text=True, timeout=5).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            out = ""
        if out:
            return out.splitlines()[0].strip() or None
    smi = shutil.which("rocm-smi")
    if smi:
        try:
            out = runner([smi, "--showdriverversion"],
                         capture_output=True, text=True, timeout=5).stdout or ""
        except (OSError, subprocess.SubprocessError):
            out = ""
        m = re.search(r"Driver Version:\s*(\S+)", out)
        if m:
            return m.group(1)
    return None


def poll(runner=subprocess.run, opener=urlopen, comfy_url: str | None = None) -> dict | None:
    """The card to profile for, or None when no supported GPU answers.

    Whichever source answers, the #1362 rule picks the card: the one with
    the most memory (the first such card when several tie), with `others`
    naming every other card the source saw, so no card is silently
    dropped. ComfyUI is read first when its URL is known; the vendor
    tools are the fallback for when it is not running.
    """
    sources = []
    if comfy_url:
        sources.append(lambda: comfy_cards(comfy_url, opener))
    sources += [lambda: nvidia_cards(runner), lambda: amd_cards(runner),
                lambda: apple_cards(runner)]
    for source in sources:
        cards = source()
        if not cards:
            continue
        top = max(range(len(cards)), key=lambda i: cards[i]["vram_mib"])
        card = dict(cards[top])
        card["others"] = [c for i, c in enumerate(cards) if i != top]
        return card
    return None

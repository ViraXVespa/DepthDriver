"""``dd sizes``: run a size batch over the candidate draw/make pairs, or
print the latest batch as Q34's decision table.

A local tool, not a CI job — run it when the studio and the card are idle.
See docs/SIZES.md for the design. Exit codes: 0 = the batch ran (or the
report printed), 1 = a run in the batch failed outright or ComfyUI
stayed busy, 2 = usage trouble or ComfyUI unreachable.
"""
from __future__ import annotations

from . import report as report_mod
from . import runner, store as store_mod, suite


def _parse_seeds(text: str | None) -> tuple[int, ...] | None:
    if not text:
        return suite.SEEDS
    try:
        seeds = tuple(int(p) for p in text.split(",") if p.strip())
    except ValueError:
        return None
    return seeds or None


def _parse_asks(text: str | None) -> tuple[str, ...] | None:
    if not text:
        return suite.ASK_IDS
    asks = tuple(p.strip() for p in text.split(",") if p.strip())
    if not asks or any(t not in suite.ASK_IDS for t in asks):
        return None
    return asks


def cmd_sizes(a) -> int:
    if a.list_:
        pairs = suite.load_pairs()
        for p in pairs:
            print(f"  pair {p.name:<9} draw {p.draw}, make {p.make}")
        for ask in suite.ASKS:
            print(f"  ask  {ask.id:<9} {ask.label} (the profile's {ask.kind} pick)")
        from depthdriver.config.host import load_host

        try:
            setups = runner.resolve_setups(load_host())
            for kind, wid in setups.items():
                print(f"  setup {kind:<6} {wid}")
        except Exception as exc:  # noqa: BLE001 — a listing, not a run
            print(f"  setups: not resolved ({exc})")
        return 0
    if a.report:
        try:
            doc = store_mod.load()
        except ValueError as exc:
            print(exc)
            return 2
        batch = store_mod.latest(doc)
        if batch is None:
            print("No size batch has been recorded on this machine yet — `dd sizes` runs one.")
            return 0
        print(report_mod.render_text(batch))
        return 0
    seeds = _parse_seeds(a.seeds)
    if seeds is None:
        print("--seeds wants a comma list of integers, e.g. --seeds 101,202,303")
        return 2
    asks = _parse_asks(a.asks)
    if asks is None:
        print(f"--asks wants a comma list from: {', '.join(suite.ASK_IDS)}")
        return 2
    from depthdriver.comfy.client import Client
    from depthdriver.config.host import load_host

    host = load_host()
    client = Client.from_host(host, None)
    if client.queue_depth() is None:
        print("ComfyUI did not answer — is it running? (The URL comes from the host file, or DD_COMFY_URL.)")
        return 2
    try:
        batch = runner.run_batch(a.pairs or None, list(asks), seeds, client=client,
                                 wait_s=0 if a.no_wait else a.wait)
    except runner.SizesError as exc:
        print(f"sizes: {exc}")
        return 2
    except ValueError as exc:
        # A store that will not load raises ValueError from record(), after
        # the batch has run. That is bad input, exit 2, not a traceback.
        print(exc)
        return 2
    print(f"\nSize batch {batch['id']} recorded: {store_mod.store_path()}")
    print(report_mod.render_text(batch))
    # Exit 1 covers both halves of the word above: a run that failed
    # outright, and a run that was never made (verdict "error", #1349).
    failed = any(r.get("verdict") in ("fail", "error")
                 for pair in batch["results"].values() for t in pair.values()
                 for r in t["runs"])
    return 1 if failed else 0


def add_parser(sub) -> None:
    s = sub.add_parser("sizes", help="size-configuration tests for Q34: run the fixed asks at each candidate draw/make pair with fixed seeds and score them, or print the latest batch's decision table")
    s.add_argument("pairs", nargs="*", help="pair names as draw/make (e.g. 512/1024); default: every pair in depthdriver/catalog/sizes.yaml")
    s.add_argument("--asks", help="comma list of asks to run: figure, item, tile (default: all)")
    s.add_argument("--seeds", help="comma list of seeds, one run per seed (default: the suite's fixed set)")
    s.add_argument("--report", action="store_true", help="print the latest batch as Q34's decision table; run nothing")
    s.add_argument("--list", dest="list_", action="store_true", help="list the pairs, the asks and the setups they use; run nothing")
    s.add_argument("--wait", type=float, default=900, help="seconds to wait for a busy ComfyUI queue before skipping a run (default 900)")
    s.add_argument("--no-wait", action="store_true", help="do not wait for a busy ComfyUI queue; a busy run is recorded as not made")
    s.set_defaults(fn=cmd_sizes)

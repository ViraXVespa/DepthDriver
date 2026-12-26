"""The host stack a generation run ran against, assembled at run
time for the run's record (issue #2828; the server-build half is
issue #1754's).

A record that names only model names cannot answer the drift
question — was the mover host drift since the run? — so the ledger
entry carries the whole stack beside the ask: the ComfyUI version
and the torch build the server states, the GPU driver the machine
states, the packs the server loaded, and each declared pack's
standing revision read from the host's custom_nodes beside the
registry's pin, with every divergence between pin and standing
named on the record itself — so a reader trusting the run's
output meets the divergence on the same record, first.

A member no source states records None: unknown, never guessed.
The pack revisions record None whole when the installed state was
not read (the host file names no ComfyUI root): not read is a
stated absence, not an empty set.
"""
from __future__ import annotations

from pathlib import Path

from depthdriver.nodes import core as nodes_core
from depthdriver.nodes.registry import run_command
from depthdriver.setup import gpu as gpu_mod


def _custom_nodes(host: dict) -> Path | None:
    """The host's ComfyUI custom_nodes/ folder, as the nodes surface
    derives it: the host file's [comfy] root, or None when it names
    none — the installed state then reads as not read."""
    root = (host.get("comfy") or {}).get("root")
    return Path(root).expanduser() / "custom_nodes" if root else None


def _own_rev(folder: Path, row: dict, runner) -> str | None:
    """A pack folder's own git revision: the HEAD the status read
    found, trusted only when the folder is its own checkout — a
    folder standing inside another repo (the ComfyUI install's own
    tree) would otherwise read that repo's HEAD as its own."""
    rev = row.get("rev")
    if rev is None:
        return None
    code, out = runner(["git", "-C", str(folder), "rev-parse",
                        "--show-toplevel"])
    if code != 0 or not out.strip():
        return None
    top = Path(out.strip().splitlines()[0])
    try:
        return rev if top.resolve() == folder.resolve() else None
    except OSError:
        return rev if str(top) == str(folder) else None


def _remote_key(url: str | None) -> str:
    return (url or "").strip().rstrip("/").removesuffix(".git").lower()


def pack_revisions(host: dict, *, runner=run_command,
                   installed_fn=nodes_core.installed_packs,
                   registry: dict | None = None
                   ) -> tuple[dict | None, list[dict]]:
    """({declared pack: standing revision or None}, [divergences]),
    or (None, []) when the installed state was not read on this
    machine. A pack is found by its folder's name, or by its repo's
    remote where the folder stands under another name. A divergence
    names the pack, the registry's pin and the standing revision."""
    custom = _custom_nodes(host)
    if custom is None:
        return None, []
    registry = nodes_core.load_registry() if registry is None else registry
    installed = installed_fn(custom, runner)
    by_remote: dict[str, tuple[Path, dict]] = {}
    for folder_name, row in installed.items():
        key = _remote_key(row.get("remote"))
        if key:
            by_remote.setdefault(key, (custom / folder_name, row))
    revs: dict[str, str | None] = {}
    divergences: list[dict] = []
    for name, entry in sorted(registry.items()):
        found = None
        if name in installed:
            found = (custom / name, installed[name])
        elif _remote_key(entry.get("repo")) in by_remote:
            found = by_remote[_remote_key(entry.get("repo"))]
        rev = _own_rev(found[0], found[1], runner) if found else None
        revs[name] = rev
        pin = entry.get("rev")
        if pin is not None and rev is not None and rev != pin:
            divergences.append({"pack": name, "declared": pin,
                                "standing": rev})
    return revs, divergences


def host_stack(client, host: dict, *, runner=run_command,
               driver_fn=gpu_mod.driver_version) -> dict:
    """The run record's server block: the stack the run ran
    against, read once at run time. Members a source does not
    state record None; the pack revisions record None whole when
    the installed state was not read on this machine."""
    torch_fn = getattr(client, "torch_version", None)
    revs, divergences = pack_revisions(host, runner=runner)
    return {
        "comfyui": client.server_version(),
        "torch": torch_fn() if torch_fn else None,
        "driver": driver_fn(),
        "packs": client.node_packs(),
        "pack_revs": revs,
        "pack_divergences": divergences,
    }

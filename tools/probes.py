#!/usr/bin/env python3
"""The reporting chain's end-to-end propagation suite (DD #2354).

Scripted probes with known answers, injected at the reporting chain's
sources — a claim posted and released, a PR opened and merged, a queue
job staged, a watcher state changed — with every downstream read
surface checked against the injected truth. Every divergence files as
a defect against the hop that lost or distorted the signal, never
against the probe. The form is settled on DD #2354 (comment
7822084602); the itemized probe list for a pass is named on the
issue's face before the first injection.

    python tools/probes.py list
    python tools/probes.py --run-dir DIR init --pass-token TOKEN
    python tools/probes.py --run-dir DIR <step> [args]

The runner is step-driven: each step writes its five-part record to
the run ledger (an append-only JSONL in the run directory) BEFORE its
injection, performs the act, and — for read-back steps — refuses to
judge before the probe's named settle window has elapsed since
the injection it judges. A step whose own machinery fails records
itself invalid and files nothing. The suite's exit is the divergence
ledger (`divergences`), never a pass claim.

Prior art, adopted rather than re-implemented: tools/claims.py's
marker grammar (loaded from this directory and read through its own
read_marker), the laptop queue client's verbs, the studio-smoke-read
tool's payload route, the hub gameright status reads (claims-check,
packet, report, pr-verify), and the feeder-state ssh read the
gpu-smoke-signal script uses. Divergences file in DepthDriver (the
programme's filing seat, per GR #963), cross-referencing GR #963
where the hop is a status-tool surface.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = "ViraXVespa/DepthDriver"
GR_REPO = "ViraXVespa/GameRight"
ISSUE = 2354
REQUESTER = "probe2354"
TOOLS_DIR = Path(__file__).resolve().parent
GAMERIGHT = os.environ.get("PROBES_GAMERIGHT", str(Path.home() / ".venvs/gr-hub-status/bin/gameright"))
COORD_ROOT = os.environ.get("PROBES_COORD_ROOT", str(Path.home() / "workspace/coordination"))
QUEUE = os.environ.get("PROBES_QUEUE", str(Path.home() / "workspace/laptop-queue.py"))
STUDIO_READ = os.environ.get("PROBES_STUDIO_READ", str(Path.home() / "workspace/tools/studio-smoke-read"))
SSH = ["ssh", "-F", str(Path.home() / ".ssh/config"), "vira-laptop"]
# Host paths are PowerShell expressions resolved on the host at read
# time (its profile's Muse home), never absolute literals here.
FEEDER_STATE = r"$env:USERPROFILE\Muse\queue\feeder\gpu-feeder-state.json"
WATCHER_LOG = r"$env:USERPROFILE\Muse\smoke-watch.log"
PROBE_AGENT = "probe (DD #2354 P-01 claims probe)"
PROBE_ADDRESS = "none"

# The named probe list. The full five-part naming for a
# pass is stated on the issue's face before the first injection; this
# table is its machine-readable half (windows and tolerances are the
# operative figures).
PROBES = [
    {"id": "P-01", "hop": "H1", "title": "issue face -> claims ledger parse (claim, then release)",
     "window_s": 600, "tolerance": "exact"},
    {"id": "P-02", "hop": "H2", "title": "claims ledger -> the packet's claims read",
     "window_s": 0, "tolerance": "exact on the probe issue's entry"},
    {"id": "P-03", "hop": "H3", "title": "queue/feeder records -> the scripted readers' read",
     "window_s": 300, "tolerance": "exact on id, title, route"},
    {"id": "P-04", "hop": "H4", "title": "queue/feeder records -> main's read",
     "window_s": 300, "tolerance": "exact"},
    {"id": "P-05", "hop": "H5", "title": "watcher process -> its own log/store",
     "window_s": 1800, "tolerance": "exact on ancestry"},
    {"id": "P-06", "hop": "H6", "title": "watcher log/store -> studio payload",
     "window_s": 600, "tolerance": "exact on the stamp"},
    {"id": "P-07", "hop": "H7", "title": "the three boards -> status packet",
     "window_s": 0, "tolerance": "exact on the probe items; counts exact under the re-read rule"},
    {"id": "P-08", "hop": "H8", "title": "status packet -> composed report",
     "window_s": 0, "tolerance": "exact on every packet-sourced figure for the probe items"},
    {"id": "P-09", "hop": "H9", "title": "a worker's report -> the record it becomes",
     "window_s": 1200, "tolerance": "exact on all three values"},
    {"id": "P-10", "hop": "H10", "title": "worker runtime -> activity projection",
     "window_s": 900, "tolerance": "15 minutes, named (time-carried surface)"},
    {"id": "P-11", "hop": "H11", "title": "CI check runs -> the checks' own reads",
     "window_s": 0, "tolerance": "exact on the verdict class"},
]
BY_ID = {p["id"]: p for p in PROBES}


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def now_epoch() -> float:
    return time.time()


# ---------- the run ledger ----------

class Ledger:
    """Append-only JSONL. A record is written before the act it
    names; read-backs append, never rewrite."""

    def __init__(self, run_dir: Path):
        self.dir = run_dir
        self.path = run_dir / "probe-ledger.jsonl"
        self.state_path = run_dir / "state.json"
        self.seq = 0
        if self.path.exists():
            for line in self.path.read_text().splitlines():
                if line.strip():
                    self.seq = max(self.seq, json.loads(line)["seq"])

    def record(self, kind: str, probe: str | None, **fields) -> dict:
        self.seq += 1
        rec = {"seq": self.seq, "ts": now_iso(), "epoch": now_epoch(),
               "kind": kind, "probe": probe, **fields}
        with self.path.open("a") as fh:
            fh.write(json.dumps(rec) + "\n")
        return rec

    def records(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(l) for l in self.path.read_text().splitlines() if l.strip()]

    def injection(self, probe: str) -> dict | None:
        found = None
        for rec in self.records():
            if rec["kind"] == "injection" and rec["probe"] == probe:
                found = rec
        return found

    def state(self) -> dict:
        if self.state_path.exists():
            return json.loads(self.state_path.read_text())
        return {}

    def set_state(self, **fields) -> None:
        st = self.state()
        st.update(fields)
        self.state_path.write_text(json.dumps(st, indent=1))

    def divergences(self) -> list[dict]:
        return [r for r in self.records() if r["kind"] == "divergence"]


# ---------- shell helpers ----------

class ProbeInvalid(Exception):
    """The probe's own machinery malfunctioned: invalid, files nothing."""


def run(cmd: list[str], timeout: int = 180, ok_codes=(0,)) -> str:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise ProbeInvalid(f"command timed out after {timeout}s: {cmd[0]}") from exc
    if out.returncode not in ok_codes:
        raise ProbeInvalid(f"command failed ({out.returncode}): {' '.join(cmd[:3])}... "
                           f"{out.stderr.strip()[:200]}")
    return out.stdout


def gh_json(args: list[str]) -> object:
    return json.loads(run(["gh"] + args, timeout=120))


def ps_command(remote_path: str, tail: int | None = None) -> str:
    """The PowerShell for a host read. The path expression stands inside
    double quotes: unquoted, `$env:USERPROFILE\\...` fails to parse in
    expression position (the variable ends at the backslash)."""
    if tail:
        return f'Get-Content "{remote_path}" -Tail {tail} | Out-String'
    return f'Get-Content "{remote_path}" -Raw'


def ps_read(remote_path: str, tail: int | None = None) -> str:
    """Read a file on the gpu-host through the proven ssh route.
    remote_path is a PowerShell expression, evaluated on the host."""
    import base64
    encoded = base64.b64encode(ps_command(remote_path, tail).encode("utf-16-le")).decode("ascii")
    return run(SSH + ["powershell", "-NoProfile", "-EncodedCommand", encoded], timeout=90)


# ---------- pure comparisons (the prover's own logic; fixture-tested) ----------

def load_claims_module():
    spec = importlib.util.spec_from_file_location("claims", TOOLS_DIR / "claims.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def bot_state(comments: list[dict], claims_mod) -> dict:
    """The claims bot's standing state on an issue, read through its
    own markers: the latest claim/release marker and its holder."""
    state = {"marker": None, "holder": None}
    for comment in comments:
        found = claims_mod.read_marker(comment.get("body") or "")
        if found:
            kind, fields = found
            if kind in ("claim", "release"):
                state = {"marker": kind, "holder": fields.get("holder")}
    return state


def claims_check_live(text: str, issue: int, agent_needle: str) -> bool:
    """claims-check's own lines: 'DepthDriver #N: held by <agent> ...
    — live' marks a live claim under that agent."""
    for line in text.splitlines():
        if f"#{issue}:" in line and "held by" in line and agent_needle in line and "— live" in line:
            return True
    return False


def claims_check_released(text: str, issue: int, agent_needle: str) -> bool:
    for line in text.splitlines():
        if f"#{issue}:" in line and agent_needle in line and "released" in line:
            return True
    return False


def packet_claims_entry(packet: dict, repo: str, issue: int) -> dict | None:
    for repo_entry in packet.get("claims", {}).get("repos", []):
        if repo_entry.get("repo") == repo:
            for item in repo_entry.get("issues", []):
                if item.get("issue") == issue:
                    return item
    return None


def claim_is_live(claim: dict) -> bool:
    return not (claim.get("released") or claim.get("released_at") or claim.get("release"))


def packet_repo_section(packet: dict, repo: str) -> dict | None:
    for section in packet.get("repos", []):
        if section.get("repo") == repo:
            return section
    return None


def packet_has_new_issue(packet: dict, repo: str, issue: int) -> bool:
    section = packet_repo_section(packet, repo)
    if not section:
        return False
    return any(i.get("number") == issue for i in section.get("issues", {}).get("new", []))


def packet_has_open_pr(packet: dict, repo: str, pr: int) -> bool:
    section = packet_repo_section(packet, repo)
    if not section:
        return False
    return any(p.get("number") == pr for p in section.get("prs", {}).get("open", []))


def packet_counts(packet: dict, repo: str) -> tuple[int, int]:
    section = packet_repo_section(packet, repo)
    issues = section.get("issues", {})
    prs = section.get("prs", {})
    open_issues = issues.get("remaining_open")
    if open_issues is None:
        open_issues = issues.get("open_count")
    return open_issues, prs.get("open_count")


def feeder_entry_reading(state: dict, entry_id: str) -> tuple[bool, str | None]:
    """The feeder state's own shapes: `staged` is a list of entry ids
    (strings, or dicts carrying id), and a held entry also stands in
    `condition_holds` as {entry: <id>, state: ...}. Returns (present,
    standing): 'held' when a condition hold names it, else 'staged'."""
    held = any(isinstance(h, dict) and h.get("entry") == entry_id
               for h in state.get("condition_holds", []))
    staged = False
    for item in state.get("staged", []):
        if item == entry_id or (isinstance(item, dict) and item.get("id") == entry_id):
            staged = True
    if held:
        return True, "held"
    if staged:
        return True, "staged"
    return False, None


def client_entry_status(staged_text: str, entry_id: str) -> str | None:
    """The client registry read's per-entry standing: the bracketed
    word on the entry's own line ([staged], [dispatched], [withdrawn]).
    The registry retains history; presence alone is not a standing."""
    for line in staged_text.splitlines():
        if entry_id in line:
            m = re.search(r"\[(\w+)\]", line)
            return m.group(1) if m else None
    return None


def find_entry(obj, entry_id: str):
    """Depth-first search for a staged-entry dict by id, tolerant of
    the feeder state's list shapes."""
    if isinstance(obj, dict):
        if obj.get("id") == entry_id:
            return obj
        for value in obj.values():
            found = find_entry(value, entry_id)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for value in obj:
            found = find_entry(value, entry_id)
            if found is not None:
                return found
    return None


def watcher_stamp(log_text: str) -> str | None:
    """The watcher's standing code announcement: the last 'my code is
    from checkout <sha>' line in its log."""
    stamps = re.findall(r"my code is from checkout ([0-9a-f]{7,40})", log_text)
    return stamps[-1] if stamps else None


def studio_stamp(tool_output: str) -> str | None:
    m = re.search(r"watcher code[^0-9a-f]*([0-9a-f]{7,40})", tool_output, re.I)
    if m:
        return m.group(1)
    m = re.search(r"\b([0-9a-f]{12})\b", tool_output)
    return m.group(1) if m else None


def verify_checks(text: str) -> str | None:
    """pr-verify's RESULT line carries the check-runs half's verdict
    as checks=green|red — the field this hop judges."""
    m = re.search(r"^RESULT .*checks=(green|red)", text, re.M)
    return m.group(1) if m else None


def record_contains(text: str, values: list[str]) -> list[str]:
    return [v for v in values if v not in text]


def divergence_record(probe: dict, surface: str, truth: str, actual: str,
                      tolerance: str) -> dict:
    return {"hop": probe["hop"], "probe_id": probe["id"], "surface": surface,
            "injected_truth": truth, "actual_reading": actual,
            "tolerance_exceeded": tolerance}


def filing_body(div: dict, pass_token: str, ledger_seq: int) -> tuple[str, str]:
    title = (f"Reporting chain divergence at {div['hop']}: "
             f"{div['surface']} read against the injected truth ({div['probe_id']}, {pass_token})")
    cross = ("\nCross-reference: GR #963 carries this hop's status-tool face.\n"
             if div["hop"] in ("H2", "H7", "H8", "H11") else "")
    body = f"""## Divergence — {div['hop']} (probe {div['probe_id']}, pass {pass_token})

Filed by the DD #2354 probe suite against the hop, per the settled form (DD #2354, comment 7822084602) — never against the probe, never against the source act.

- **Surface:** {div['surface']}
- **Injected truth:** {div['injected_truth']}
- **Actual reading:** {div['actual_reading']}
- **Read at:** {div.get('read_at', '')}
- **Tolerance exceeded:** {div['tolerance_exceeded']}
- **Probe ledger record:** seq {ledger_seq} of the pass's run ledger, carried whole on DD #2354's landing record.
{cross}"""
    return title, body


# ---------- window discipline ----------

def require_window(led: Ledger, probe_id: str) -> dict:
    """A read-back judges only after its probe's settle window has
    elapsed since the injection. Reading early makes the probe
    invalid, not the hop divergent."""
    inj = led.injection(probe_id)
    if inj is None:
        raise ProbeInvalid(f"{probe_id}: no injection recorded in the ledger")
    window = BY_ID[probe_id]["window_s"]
    elapsed = now_epoch() - inj["epoch"]
    if elapsed < window:
        raise ProbeInvalid(
            f"{probe_id}: read-back refused — {elapsed:.0f}s of the {window}s "
            f"settle window have elapsed; the probe waits, it does not judge early")
    return inj


def verdict(led: Ledger, probe_id: str, surface: str, ok: bool,
            truth: str, actual: str) -> str:
    probe = BY_ID[probe_id]
    if ok:
        led.record("readback", probe_id, surface=surface, verdict="pass",
                   reading=actual)
        return "pass"
    for prior in standing_divergences(led):
        if prior.get("probe_id") == probe_id and prior.get("surface") == surface:
            return "divergence"  # already standing on the ledger; never duplicated
    div = divergence_record(probe, surface, truth, actual, probe["tolerance"])
    rec = led.record("divergence", probe_id, **div, read_at=now_iso())
    div["ledger_seq"] = rec["seq"]
    led.set_state(**{f"divergence_{rec['seq']}": div})
    return "divergence"


# ---------- steps ----------

def probe_root(led: Ledger) -> Path:
    """The probe's own packet root: a watching tree holding a copy of
    the standing status config, so the probe requester's watermarks
    and packet output live apart from the hub's — a probe run never
    overwrites the standing packet file or another requester's state."""
    root = led.dir / "root"
    design = root / "design"
    design.mkdir(parents=True, exist_ok=True)
    src = Path(COORD_ROOT) / "design" / "status.yaml"
    dst = design / "status.yaml"
    if not dst.exists():
        dst.write_text(src.read_text())
    if "probe2354:" not in dst.read_text():
        # The report composes only for a requester whose profile names
        # a checkpoint; the probe's profile names its own, in its root.
        # The watched repos and the deadline are lifted from the copied
        # config itself — the harness restates no repo names of its own.
        checkpoint = root / "checkpoint.md"
        checkpoint.write_text(
            "# Probe checkpoint — the DD #2354 reporting-chain probe suite\n\n"
            "## Active Work (machine-lifted by the probe harness)\n"
            "- DepthDriver - the #2354 probe suite's pass in flight "
            "(requester probe2354, its own watermarks)\n")
        repos, deadline = [], None
        in_repos = False
        for line in dst.read_text().splitlines():
            if line.startswith("repos:"):
                in_repos = True
                continue
            if in_repos:
                if line.startswith("  - "):
                    repos.append(line[4:].strip())
                elif line.strip():
                    in_repos = False
            if "game release:" in line and deadline is None:
                deadline = line.strip()
        repo_lines = "".join(f"      - {r}\n" for r in repos)
        profile = ("  probe2354:\n    mode: rolling\n    read: github\n"
                   f"    repos:\n{repo_lines}"
                   "    deadlines:\n"
                   f"      {deadline}\n"
                   f"    checkpoint: {checkpoint}\n")
        dst.write_text(dst.read_text().replace("requesters:\n",
                                               "requesters:\n" + profile, 1))
    return root


def step_init(led: Ledger, args) -> None:
    led.record("naming", None, pass_token=args.pass_token,
               note="pass named on DD #2354's face before this ledger opened")
    led.set_state(pass_token=args.pass_token)
    probe_root(led)
    print(f"ledger opened for pass {args.pass_token}")


def packet_path(led: Ledger) -> Path:
    return probe_root(led) / "status-packet.json"


def run_packet(led: Ledger, kind: str) -> dict:
    out = run([GAMERIGHT, "status", "packet", "--requester", REQUESTER,
               "--root", str(probe_root(led))], timeout=300)
    path = packet_path(led)
    if not path.exists():
        raise ProbeInvalid(f"packet run wrote no {path}")
    packet = json.loads(path.read_text())
    if packet.get("requester") != REQUESTER:
        raise ProbeInvalid(f"packet at {path} is requester "
                           f"{packet.get('requester')}, not {REQUESTER}")
    led.record("note", None, note=f"packet {kind} run for requester {REQUESTER}",
               generated_at=packet.get("generated_at"))
    return packet


def step_packet_baseline(led: Ledger, args) -> None:
    run_packet(led, "baseline")
    print("probe packet baseline set (requester probe2354, own watermarks)")


def step_create_probe_issue(led: Ledger, args) -> None:
    token = led.state()["pass_token"]
    body = (f"PROBE ITEM — reporting-chain probe suite (DD #2354), pass token {token}.\n\n"
            "This issue is a named probe item: marked, bounded, and closed at the "
            "pass's end with the probe record on its face. It carries probe injections "
            "(a claim and its release; a worker-report record) so the chain's read "
            "surfaces can be checked against known answers. Please do not claim or "
            "work it — its record is evidence, not a task.")
    led.record("injection", "P-07", act="probe issue created on the real board",
               known_answer="the probe issue stands open under its named token")
    out = run(["gh", "issue", "create", "--repo", REPO,
               "--title", f"[probe] DD #2354 reporting-chain probe item — {token}",
               "--body", body, "--label", "probe"], timeout=120)
    number = int(out.strip().rstrip("/").split("/")[-1])
    led.set_state(probe_issue=number)
    led.record("note", "P-07", note=f"probe issue is #{number}")
    print(f"probe issue #{number}")


def probe_comments(led: Ledger) -> list[dict]:
    issue = led.state()["probe_issue"]
    return gh_json(["issue", "view", str(issue), "--repo", REPO,
                    "--json", "comments,labels",
                    "--jq", "{comments: .comments, labels: [.labels[].name]}"])


def step_p01_claim(led: Ledger, args) -> None:
    issue = led.state()["probe_issue"]
    date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    led.record("injection", "P-01",
               act=f"/claim posted on probe issue #{issue} in the fixed form",
               known_answer=f"one live claim stands on #{issue} under Agent '{PROBE_AGENT}'",
               agent=PROBE_AGENT)
    run(["gh", "issue", "comment", str(issue), "--repo", REPO, "--body",
         f"/claim\n\nAgent: {PROBE_AGENT}\nAddress: {PROBE_ADDRESS}\nDate: {date}\n\n"
         f"Probe injection P-01 phase A (DD #2354, pass {led.state()['pass_token']}): "
         "a named claim, released in phase B by the same Agent line."], timeout=120)
    run(["gh", "issue", "edit", str(issue), "--repo", REPO, "--add-assignee", "ViraXVespa"],
        timeout=120)
    print("P-01 phase A injected (claim)")


def _p01_face(led: Ledger) -> tuple[dict, list[str]]:
    data = probe_comments(led)
    claims_mod = load_claims_module()
    return bot_state(data["comments"], claims_mod), data["labels"]


def resolve_budget(text: str) -> str:
    """A gameright tool budgets long output: the print names the omitted
    count and the output-store file holding the whole of it. The surface
    as its ordinary reader reads it is the whole record — the print
    directs the reader to the store, and the probe follows."""
    m = re.search(r"omitted \(stdout budget\)[^\n]*detail=(\S+)", text)
    if m and Path(m.group(1)).exists():
        return Path(m.group(1)).read_text()
    return text


def claims_check_text() -> str:
    """claims-check's lines. Its exit code is a board-level verdict (it
    fails while ANY collision stands anywhere on the boards); the probe
    reads the lines, as the tool's ordinary reader does. No output at
    all is the machinery failure."""
    proc = subprocess.run([GAMERIGHT, "status", "claims-check", "--repo", REPO,
                           "--root", COORD_ROOT],
                          capture_output=True, text=True, timeout=300)
    if not proc.stdout.strip():
        raise ProbeInvalid(f"claims-check produced no output (exit {proc.returncode})")
    return resolve_budget(proc.stdout)


def standing_divergences(led: Ledger) -> list[dict]:
    """The ledger's divergences minus any a later note struck as a
    machinery artifact (a note carrying invalidates=<seq>): a struck
    divergence files nothing and stands in no summary."""
    struck = {r.get("invalidates") for r in led.records()
              if r["kind"] == "note" and r.get("invalidates") is not None}
    return [d for d in led.divergences() if d["seq"] not in struck]


def step_p01_read_a(led: Ledger, args) -> None:
    require_window(led, "P-01")
    issue = led.state()["probe_issue"]
    state, labels = _p01_face(led)
    ok_face = state["marker"] == "claim" and "claimed" in labels
    print(verdict(led, "P-01", "the probe issue's face (bot markers + claimed label)",
                  ok_face, f"bot marker 'claim' stands and the claimed label is on #{issue}",
                  f"marker={state['marker']} labels={labels}"))
    text = claims_check_text()
    ok_parse = claims_check_live(text, issue, PROBE_AGENT)
    print(verdict(led, "P-01", "gameright status claims-check (the ledger parse)",
                  ok_parse, f"claims-check reads #{issue} held live by '{PROBE_AGENT}'",
                  "no live line for the probe claim in claims-check's output"))


def step_p01_release(led: Ledger, args) -> None:
    issue = led.state()["probe_issue"]
    date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    # the release is phase B of the same probe: a second injection record
    led.record("injection", "P-01",
               act=f"/release posted on probe issue #{issue} with the exact Agent line",
               known_answer=f"no live claim stands on #{issue}; the release binds",
               agent=PROBE_AGENT, phase="B")
    run(["gh", "issue", "comment", str(issue), "--repo", REPO, "--body",
         f"/release\n\nAgent: {PROBE_AGENT}\nAddress: {PROBE_ADDRESS}\nDate: {date}\n\n"
         "Probe injection P-01 phase B (DD #2354): the release whose binding "
         "the read-backs judge."], timeout=120)
    print("P-01 phase B injected (release)")


def step_p01_read_b(led: Ledger, args) -> None:
    # phase B's window runs from the phase-B injection record
    inj = None
    for rec in led.records():
        if rec["kind"] == "injection" and rec["probe"] == "P-01" and rec.get("phase") == "B":
            inj = rec
    if inj is None:
        raise ProbeInvalid("P-01 phase B: no injection recorded")
    if now_epoch() - inj["epoch"] < BY_ID["P-01"]["window_s"]:
        raise ProbeInvalid("P-01 phase B: settle window has not elapsed")
    issue = led.state()["probe_issue"]
    state, labels = _p01_face(led)
    ok_face = state["marker"] == "release" and "claimed" not in labels
    print(verdict(led, "P-01", "the probe issue's face (bot markers + claimed label)",
                  ok_face, f"bot marker 'release' stands and the claimed label is off #{issue}",
                  f"marker={state['marker']} labels={labels}"))
    text = claims_check_text()
    live = claims_check_live(text, issue, PROBE_AGENT)
    released = claims_check_released(text, issue, PROBE_AGENT)
    print(verdict(led, "P-01", "gameright status claims-check (the ledger parse)",
                  (not live) and released,
                  f"claims-check reads the probe claim released and no live claim on #{issue}",
                  f"live={live} released_line={released}"))


def step_packet_run2(led: Ledger, args) -> None:
    st = led.state()
    issue, pr = st["probe_issue"], st.get("probe_pr")
    packet = run_packet(led, "run2")
    # P-02: the packet's claims read of the probe issue
    entry = packet_claims_entry(packet, REPO, issue)
    if entry is None:
        print(verdict(led, "P-02", "the status packet's claims section",
                      False, f"the packet carries probe issue #{issue} with no live claim",
                      "the probe issue is absent from the packet's claims read"))
    else:
        live = [c for c in entry.get("claims", []) if claim_is_live(c)]
        print(verdict(led, "P-02", "the status packet's claims section",
                      not live,
                      f"the packet carries probe issue #{issue} with no live claim",
                      f"packet claims entry verdict={entry.get('verdict')} live_claims={len(live)}"))
    # P-07: the boards -> packet
    has_issue = packet_has_new_issue(packet, REPO, issue)
    print(verdict(led, "P-07", "the status packet's DepthDriver new-issues list",
                  has_issue, f"probe issue #{issue} listed among the packet's new issues",
                  "absent from the packet's new-issues list"))
    if pr:
        has_pr = packet_has_open_pr(packet, REPO, pr)
        print(verdict(led, "P-07", "the status packet's DepthDriver open-PRs list",
                      has_pr, f"harness PR #{pr} listed among the packet's open PRs",
                      "absent from the packet's open-PRs list"))
    # counts under the re-read rule: compare, and on mismatch re-read once
    p_counts = packet_counts(packet, REPO)
    gh_issues = gh_json(["issue", "list", "--repo", REPO, "--state", "open",
                         "--limit", "2000", "--json", "number"])
    gh_prs = gh_json(["pr", "list", "--repo", REPO, "--state", "open",
                      "--limit", "500", "--json", "number"])
    g_counts = (len(gh_issues), len(gh_prs))
    if p_counts != g_counts:
        time.sleep(60)
        gh_issues = gh_json(["issue", "list", "--repo", REPO, "--state", "open",
                             "--limit", "2000", "--json", "number"])
        gh_prs = gh_json(["pr", "list", "--repo", REPO, "--state", "open",
                          "--limit", "500", "--json", "number"])
        g_counts = (len(gh_issues), len(gh_prs))
    print(verdict(led, "P-07", "the status packet's DepthDriver counts vs gh's counts",
                  p_counts == g_counts,
                  "packet open-issue/open-PR counts equal gh's in the same window",
                  f"packet={p_counts} gh={g_counts}"))


def report_repo_figures(report_text: str, repo_short: str) -> dict | None:
    """The composed report's per-repo block: '-- <Repo> --' followed by
    New Issue / Issues Closed / Remaining Issues / PRs Merged figures."""
    m = re.search(rf"-- {re.escape(repo_short)} --\n(.*?)(?=\n-- |\nProgress:|\Z)",
                  report_text, re.S)
    if not m:
        return None
    block = m.group(1)
    out = {}
    for key, label in (("new", "New Issue"), ("closed", "Issues Closed"),
                       ("remaining", "Remaining Issues"), ("merged", "PRs Merged")):
        mm = re.search(rf"{label} - (\d+)", block)
        if mm is None:
            return None
        out[key] = int(mm.group(1))
    return out


def report_claims_reading(report_text: str, issue: int, agent: str) -> str | None:
    """The report's claims-check section's reading of one claim: the
    line naming the agent's claim on the issue — 'released' when the
    section reads it released, 'live' when it reads it standing."""
    for line in report_text.splitlines():
        if f"#{issue}" in line and agent in line and "claim" in line:
            if "was released" in line:
                return "released"
            if "held by" in line or "live" in line:
                return "live"
    return None


def step_p08_report(led: Ledger, args) -> None:
    st = led.state()
    path = packet_path(led)
    if not path.exists():
        raise ProbeInvalid("P-08: no probe packet stands to compose from")
    packet = json.loads(path.read_text())
    report = resolve_budget(run([GAMERIGHT, "status", "report", "--requester",
                                 REQUESTER, "--root", str(probe_root(led))],
                                timeout=300))
    figures = report_repo_figures(report, "DepthDriver")
    dd = next(r for r in packet["repos"] if r["repo"] == REPO)
    truth = {"new": dd["issues"]["new_count"], "closed": dd["issues"]["closed_count"],
             "remaining": dd["issues"]["remaining_open"],
             "merged": dd["prs"]["merged_count"]}
    print(verdict(led, "P-08", "gameright status report (composed from the probe packet)",
                  figures == truth,
                  f"the report's DepthDriver block prints the packet's figures {truth}",
                  f"report figures: {figures}"))
    # P-02's surface, as the tool realizes it: the packet file carries
    # no claims section — build_packet adds the claims ledger only for
    # the report's composition (claims_ledger=True) — so the claims
    # read at H2 stands in the composed report's claims-check section.
    issue = st["probe_issue"]
    reading = report_claims_reading(report, issue, PROBE_AGENT)
    print(verdict(led, "P-02", "the status report's claims section (the packet's claims read, realized in the report)",
                  reading == "released",
                  f"the status tool's claims read of probe issue #{issue} reads the "
                  f"probe claim released, none live",
                  f"claims reading of #{issue}: {reading}"))


def step_p03_stage(led: Ledger, args) -> None:
    token = led.state()["pass_token"]
    title = f"[probe] DD #2354 feeder probe entry {token}"
    # The hold is a release condition (issue #2394): the entry is held
    # until the named job stands done-and-succeeded. The probe names a
    # job that already stands in a terminal non-success state (from the
    # feeder state's own broken-routes record), so the condition can
    # never fire and the entry stands staged and held for its window.
    feeder = json.loads(ps_read(FEEDER_STATE))
    broken = feeder.get("broken_routes") or []
    if not broken:
        raise ProbeInvalid("no terminal non-success job stands in the feeder "
                           "state's broken-routes record to hold the probe entry")
    hold_job = broken[0]["job"]
    led.record("injection", "P-03",
               act="one feeder entry staged through the queue client, held on "
                   "a release condition naming a terminal non-success job",
               known_answer=f"the staged registry holds the entry titled '{title}' "
                            f"on route probe-2354, held and undispatched",
               title=title, route="probe-2354", hold_after_job=hold_job)
    script = led.dir / "probe-noop.ps1"
    script.write_text("Write-Output 'probe-2354 noop: a named no-op payload'\n")
    out = run([QUEUE, "stage", "--title", title, "--by", "hq-2354-probe-suite",
               "--issue", "DepthDriver#2354", "--script", str(script),
               "--route", "probe-2354", "--priority", "3",
               "--class", "cpu", "--after-job", hold_job], timeout=120)
    m = re.search(r"\b(\d{8}-\d{6}-[a-z0-9-]+)\b", out)
    if not m:
        raise ProbeInvalid(f"stage returned no entry id: {out[:200]}")
    led.set_state(feeder_entry=m.group(1), feeder_title=title)
    led.record("note", "P-03", note=f"staged entry {m.group(1)}")
    print(f"P-03 staged entry {m.group(1)}")


def _feeder_reads(led: Ledger) -> tuple[dict, str]:
    raw = ps_read(FEEDER_STATE)
    try:
        state = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ProbeInvalid(f"feeder state did not parse: {exc}") from exc
    staged = run([QUEUE, "staged"], timeout=120)
    return state, staged


def step_p03_read(led: Ledger, args) -> None:
    require_window(led, "P-03")
    st = led.state()
    entry_id, title = st["feeder_entry"], st["feeder_title"]
    state, staged_text = _feeder_reads(led)
    present, standing = feeder_entry_reading(state, entry_id)
    print(verdict(led, "P-03", "the feeder's own state file (gpu-feeder-state.json)",
                  present and standing == "held",
                  f"entry {entry_id} stands in the feeder state, held on its release condition",
                  f"present={present} standing={standing}"))
    c_status = client_entry_status(staged_text, entry_id)
    print(verdict(led, "P-03", "laptop-queue.py staged (the client read)",
                  c_status == "staged",
                  f"entry {entry_id} stands [staged] in the client's registry read",
                  f"client standing={c_status}"))
    # P-04: the two reads of the same substrate agree on the entry's standing
    agree = (c_status == "staged") == present
    print(verdict(led, "P-04", "main's client read vs the feeder state file",
                  agree, "the client read and the substrate's own state agree on the entry",
                  f"client standing={c_status}; state present={present} standing={standing}"))


def step_p03_unstage(led: Ledger, args) -> None:
    entry_id = led.state()["feeder_entry"]
    run([QUEUE, "unstage", entry_id], timeout=120)
    state, staged_text = _feeder_reads(led)
    withdrawn = client_entry_status(staged_text, entry_id) == "withdrawn"
    led.record("cleanup", "P-03", act=f"unstaged entry {entry_id}",
               verified_withdrawn=withdrawn)
    print(f"P-03 cleanup: entry {'withdrawn in the client read' if withdrawn else 'NOT WITHDRAWN'}")


def step_p09_note(led: Ledger, args) -> None:
    values = args.values
    if len(values) != 3:
        raise ProbeInvalid("P-09 names exactly three values")
    led.record("injection", "P-09",
               act="probe worker briefed with three named values; "
                   "a separate receiving seat posts the record from the report alone",
               known_answer="the record on the probe issue carries all three values exactly",
               values=values)
    led.set_state(p09_values=values)
    print("P-09 values recorded in the ledger before the worker runs")


def step_p09_read(led: Ledger, args) -> None:
    values = led.state()["p09_values"]
    data = probe_comments(led)
    record_text = ""
    for comment in data["comments"]:
        if "PROBE RECORD" in (comment.get("body") or ""):
            record_text = comment["body"]
    if not record_text:
        print(verdict(led, "P-09", "the record comment on the probe issue",
                      False, "a PROBE RECORD comment stands on the probe issue",
                      "no PROBE RECORD comment found"))
        return
    missing = record_contains(record_text, values)
    print(verdict(led, "P-09", "the record comment on the probe issue",
                  not missing, f"the record carries all three values {values}",
                  f"missing from the record: {missing}"))


def step_p10_note(led: Ledger, args) -> None:
    led.record("injection", "P-10",
               act="the P-09 probe worker reached its terminal state",
               known_answer=f"worker {args.worker} is finished at {args.finished_at}",
               worker=args.worker, finished_at=args.finished_at)
    print("P-10 terminal state recorded from the runtime's delivery")


def step_p10_read(led: Ledger, args) -> None:
    inj = led.injection("P-10")
    if inj is None:
        raise ProbeInvalid("P-10: no terminal-state record in the ledger")
    proj = Path(args.projection_file).read_text()
    worker = inj["worker"]
    lines = [l for l in proj.splitlines() if worker in l]
    running = [l for l in lines if re.search(r"\brunning\b|\bactive\b", l, re.I)
               and not re.search(r"\bdone\b|\bcompleted\b", l, re.I)]
    print(verdict(led, "P-10", "the runtime's worker projection (the worker list)",
                  not running,
                  f"worker {worker} reads done after its terminal state",
                  f"projection lines still reading active: {running}"))


def _check_runs_case(runs: list[dict]) -> Path:
    path = Path("/tmp") / f"probes-p11-{int(time.time())}.json"
    path.write_text(json.dumps({"total_count": len(runs), "check_runs": runs}))
    return path


def step_p11_run(led: Ledger, args) -> None:
    base = {"name": "test (3.12, 0)", "status": "completed", "head_sha": "abc123"}
    case_a = [dict(base, id=101, conclusion="failure",
                   started_at="2026-12-18T09:00:00Z", check_suite={"id": 81}),
              dict(base, id=102, conclusion="skipped",
                   started_at="2026-12-18T10:00:00Z", check_suite={"id": 82})]
    case_b = [dict(base, id=201, conclusion="success",
                   started_at="2026-12-18T09:00:00Z", check_suite={"id": 81}),
              dict(base, id=202, conclusion="success",
                   started_at="2026-12-18T10:00:00Z", check_suite={"id": 82})]
    led.record("injection", "P-11",
               act="named synthetic check-runs reads fed to pr-verify's "
                   "--check-runs entry (A: twins disagree across suites; B: all-green control)",
               known_answer="A judges checks=red (failures dominate); B judges checks=green")
    for name, runs, expect in (("A", case_a, "red"), ("B", case_b, "green")):
        path = _check_runs_case(runs)
        out = run([GAMERIGHT, "status", "pr-verify", "--check-runs", str(path)],
                  timeout=120, ok_codes=(0, 1))
        got = verify_checks(out)
        print(verdict(led, "P-11", f"pr-verify's verdict on synthetic case {name}",
                      got == expect, f"case {name} judges checks={expect}",
                      f"case {name} judged checks={got}"))


def step_p05_note_merge(led: Ledger, args) -> None:
    led.record("injection", "P-05",
               act="the probe suite's harness PR merged to origin/main",
               known_answer="the watcher log announces a checkout stamp covering "
                            f"merge commit {args.sha}",
               merge_sha=args.sha)
    led.set_state(merge_sha=args.sha)
    print("P-05 merge recorded from the merge act itself")


def _is_ancestor(ancestor: str, descendant: str) -> bool:
    out = subprocess.run(["git", "merge-base", "--is-ancestor", ancestor, descendant],
                         cwd=str(TOOLS_DIR.parent), capture_output=True)
    return out.returncode == 0


def step_p05_read(led: Ledger, args) -> None:
    inj = require_window(led, "P-05")
    merge_sha = inj["merge_sha"]
    run(["git", "fetch", "origin", "--quiet"], timeout=180)
    head = run(["git", "rev-parse", "origin/main"], timeout=60).strip()
    log = ps_read(WATCHER_LOG, tail=400)
    stamp = watcher_stamp(log)
    if stamp is None:
        print(verdict(led, "P-05", "the watcher log's code announcement",
                      False, "the log announces a checkout stamp",
                      "no 'my code is from checkout' line in the log tail"))
        return
    covers_merge = _is_ancestor(merge_sha, stamp) or stamp.startswith(merge_sha[:12])
    covers_head = _is_ancestor(head, stamp) or stamp.startswith(head[:12]) or head.startswith(stamp)
    print(verdict(led, "P-05", "the watcher log's code announcement",
                  covers_merge and covers_head,
                  f"the log's stamp covers the probe merge {merge_sha[:12]} and the current head",
                  f"stamp={stamp} covers_merge={covers_merge} covers_head={covers_head}"))
    led.set_state(watcher_stamp=stamp)


def step_p06_read(led: Ledger, args) -> None:
    inj = None
    for rec in led.records():
        if rec["kind"] == "readback" and rec["probe"] == "P-05":
            inj = rec
    stamp = led.state().get("watcher_stamp")
    if not stamp:
        log = ps_read(WATCHER_LOG, tail=400)
        stamp = watcher_stamp(log)
    out = run([STUDIO_READ], timeout=120)
    got = studio_stamp(out)
    print(verdict(led, "P-06", "the studio payload (via studio-smoke-read)",
                  got is not None and (got == stamp or stamp.startswith(got) or got.startswith(stamp)),
                  f"the payload's watcher stamp equals the log's stamp {stamp}",
                  f"payload stamp read as {got}"))


def step_close_probe_issue(led: Ledger, args) -> None:
    issue = led.state()["probe_issue"]
    divs = led.divergences()
    body = (f"Probe record (DD #2354, pass {led.state()['pass_token']}): this item carried "
            f"the pass's P-01/P-07/P-09 injections. Divergences filed from this item's "
            f"probes: {len(divs)} across the pass (the ledger stands whole on DD #2354's "
            "landing record). Closed at the pass's end, as named — its record is "
            "evidence, not a task.")
    run(["gh", "issue", "close", str(issue), "--repo", REPO, "--comment", body],
        timeout=120)
    led.record("cleanup", None, act=f"probe issue #{issue} closed with its record")
    print(f"probe issue #{issue} closed")


def step_file_divergences(led: Ledger, args) -> None:
    token = led.state()["pass_token"]
    filed = led.state().get("filed", {})
    for div in standing_divergences(led):
        seq = str(div["seq"])
        if seq in filed:
            continue
        title, body = filing_body(div, token, div["seq"])
        # idempotent: an open issue already carrying this probe + hop + token is the filing
        existing = gh_json(["issue", "list", "--repo", REPO, "--state", "open",
                            "--search", f"in:title divergence at {div['hop']} {div['probe_id']} {token}",
                            "--json", "number"])
        if existing:
            filed[seq] = existing[0]["number"]
            continue
        out = run(["gh", "issue", "create", "--repo", REPO, "--title", title,
                   "--body", body], timeout=120)
        filed[seq] = int(out.strip().rstrip("/").split("/")[-1])
        led.record("note", div["probe_id"], note=f"divergence at {div['hop']} filed as "
                                                 f"#{filed[seq]}", seq_ref=div["seq"])
    led.set_state(filed=filed)
    print(f"divergences filed: {filed}")


STEPS = {
    "init": step_init,
    "packet-baseline": step_packet_baseline,
    "create-probe-issue": step_create_probe_issue,
    "p01-claim": step_p01_claim,
    "p01-read-a": step_p01_read_a,
    "p01-release": step_p01_release,
    "p01-read-b": step_p01_read_b,
    "packet-run2": step_packet_run2,
    "p08-report": step_p08_report,
    "p03-stage": step_p03_stage,
    "p03-read": step_p03_read,
    "p03-unstage": step_p03_unstage,
    "p09-note": step_p09_note,
    "p09-read": step_p09_read,
    "p10-note": step_p10_note,
    "p10-read": step_p10_read,
    "p11-run": step_p11_run,
    "p05-note-merge": step_p05_note_merge,
    "p05-read": step_p05_read,
    "p06-read": step_p06_read,
    "close-probe-issue": step_close_probe_issue,
    "file-divergences": step_file_divergences,
}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run-dir", type=Path)
    sub = ap.add_subparsers(dest="step", required=True)
    sub.add_parser("list")
    for name in STEPS:
        p = sub.add_parser(name)
        if name == "init":
            p.add_argument("--pass-token", required=True)
        if name == "p09-note":
            p.add_argument("--values", nargs=3, required=True)
        if name == "p10-note":
            p.add_argument("--worker", required=True)
            p.add_argument("--finished-at", required=True)
        if name == "p10-read":
            p.add_argument("--projection-file", required=True)
        if name == "p05-note-merge":
            p.add_argument("--sha", required=True)
    args = ap.parse_args(argv)
    if args.step == "list":
        for probe in PROBES:
            print(f"{probe['id']}  {probe['hop']}  {probe['title']}  "
                  f"(window {probe['window_s']}s; tolerance: {probe['tolerance']})")
        return 0
    if not args.run_dir:
        ap.error("--run-dir is required for every step but list")
    args.run_dir.mkdir(parents=True, exist_ok=True)
    led = Ledger(args.run_dir)
    try:
        STEPS[args.step](led, args)
    except ProbeInvalid as exc:
        led.record("invalid", None, reason=str(exc))
        print(f"INVALID (the probe's own machinery): {exc}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
# Note (P-02): H2's claims read stands in the report.
#----------------------------------------

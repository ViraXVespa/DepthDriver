bump: patch
ship: yes
kind: fixed

`dd check` no longer reports a broken progression condition twice, and no longer drops the data-export staleness verdict while one is broken (issue #1897). The condition refused the export itself — the export's progression half validates conditions as it gathers them — so the refusal escaped as a second printing of the problem `progression_problems` had already named, and the "has not been exported" / "is out of date" comparison never ran. The export sweep now compares against the export as authored, its conditions carried unvalidated, so the staleness verdict stands beside the condition's one report. And every store sweep in `dd check` now runs under its own guard: a sweep that refuses contributes its refusal once — never a second printing of a problem already standing — and the sweeps after it still run, where one shared guard let a single refusal skip the rest. The MCP `check` tool shares the same composition and answers the same way.

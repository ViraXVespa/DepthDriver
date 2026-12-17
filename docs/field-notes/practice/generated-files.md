# Generated files and staleness

Status: current
Read when: generated files, staleness, fingerprints, seeded data

## Generated files are regenerated, never edited

Several files in this repo are outputs: the roadmap (from the catalogs, by `dd build-list`), the
CLI table, the MCP tool inventory, the Pages demo snapshot, the changelog assembly. Editing one
by hand makes a copy that drifts from its source the next time anyone regenerates — and the
release check will refuse it anyway. Change the source, run the generator, commit both. The same
discipline covers seeded and demo data: it is built by a tool from the fixtures, not maintained
by hand.

## Generated output must not depend on the machine that built it

The demo snapshot once embedded the generating machine's local date, inside a rendered string no
scrub pass could reach. Regenerated in one timezone it read stale to a checker in another, and
"current" depended on where the builder sat. Seeded data is pinned to fixed values, and a
snapshot must come out byte-identical on any machine, in any timezone — if a generator reads the
wall clock or the locale, that is a bug in the generator, not a fact about the snapshot.

## A fingerprint covers what a case tests — nothing else

The smoke ledger's rule is stated in [docs/SMOKE.md](../../SMOKE.md): a case goes stale exactly when
what it tests changed. The lesson that bought the rule: a fingerprint once hashed a case's whole
declaration, including its skip note. A measurement change removed a skip that measurement had
just proven false — and instantly reclassified the fresh passes as stale, because an
administrative field had moved. Rewording the skip would have done the same.

So: fields that change what a run does or what it is judged against belong in a fingerprint;
fields that merely describe, label, or excuse do not. When a result reads stale and nothing real
changed, suspect the fingerprint before suspecting the work — the diagnosis is a component-by-
component comparison of what the fingerprint covers against what actually changed.

## The derived-state inventory (sweep of 2026-12-08, issue #349)

Every checked-in artifact that copies, generates, or stamps a fact owned somewhere else, and
what keeps it honest. Adding a new derived artifact? Add its row here and its guard in the same
change — an unguarded copy is tomorrow's stale fact.

| Artifact | Source | Regeneration | Guard / verdict |
|---|---|---|---|
| the root `ROADMAP.md`, the README progress block, `roadmap-badge.json` | `design/roadmap.yaml` | `gameright doc roadmap render` (GameRight tooling) | `gameright doc roadmap check` via the check_pr roadmap step (tools/roadmap_check.py); replaced the retired spec.yaml → `docs/ROADMAP.md` row in issue #588 |
| a game's `depthdriver/BUILD.md` (the fixture game's is checked in) | the workflow catalog + the game's store and config | `dd build-list --game <dir>`; fixture-input pushes to main are carried by `.github/workflows/build-list.yml`, which runs that regeneration for the fixture game and commits the list | the game_list check in check_pr fails a stale list and names the command (the same `--check` steps, incl. on a fresh `dd init`); the workflow commits only the list under its own token (no runs on push, #2164), and leaves the list itself out of its paths. When the regeneration changes anything besides the list, the job fails and commits nothing, so the new output is reviewed in a pull request |
| `demo/` (the Pages snapshot) | the studio in practice mode over the fixture game | `python tools/build_pages_demo.py --out demo` | release_check rebuilds and compares; the seeded mark's stamp is pinned to the fixed demo time (#342) so the build is byte-identical in any timezone; kept in the tree by decision (docs/decisions.md, 2026-12-12, issue #957): Pages serves the repo from the main branch root, so the committed tree is the deployment |
| `docs/CLI.md` command table | the argparse parser (`depthdriver/cli/`) | `python tools/cli_doc.py --write`; parser-input pushes to main are carried by `.github/workflows/cli-table.yml`, which runs it and commits the table | the cli_doc check in check_pr fails a stale table and names the command; it commits only `docs/CLI.md` under its own token (no runs on push, #2164), and does not list the table in its paths. When the write also changes `depthdriver/cli/main.py`'s docstring, the job fails and commits nothing, so the code change is reviewed in a pull request |
| `design/mcp-server.md` tool inventory | the MCP registry (`depthdriver/mcp/`, `depthdriver/imaging/cli.py`), composed by `tools/mcp_registry.py` | `python tools/mcp_doc.py --write`; registry-input pushes to main are carried by `.github/workflows/mcp-inventory.yml`, which runs it and commits the table | the mcp_doc check in check_pr fails a stale table and names the command; it commits only the table under its own token (no runs on push, #2164), and does not list the table in its paths |
| `docs/INDEX.md` what-it-does index | the CLI parser, the feature tour (`docs/FEATURES.md`), and the MCP registry, composed by `tools/index_doc.py` | `python tools/index_doc.py --write`; source pushes to main are carried by `.github/workflows/index-doc.yml`, which runs it and commits the page | the index_doc check in check_pr fails a stale page and names the command; it commits only the page under its own token (no runs on push, #2164), and does not list the page in its paths. When the write changes anything besides the page, the job commits nothing and fails, leaving the new output to a pull request |
| `showcase/index.html` showcase page | the feature tour (`docs/FEATURES.md`), README.md's failure-honesty words, and the style-pack sources, composed by `tools/build_showcase.py` | `python tools/build_showcase.py --write`; source pushes to main are carried by `.github/workflows/showcase-page.yml`, which runs it and commits the page | the showcase check in check_pr fails a stale page; the workflow commits only the page under its own token (no runs on push, #2164), and does not list the page in its paths. When the write changes anything besides the page, the job commits nothing and fails, leaving the new output to a pull request. The builder is invoked as a black box; the carry does not edit it |
| `workflows/api/*.json` | the saved UI-format workflows | `python -m depthdriver.comfy.variants`; source pushes to main are carried by `.github/workflows/workflow-variants.yml`, which runs that regeneration and commits the variants | `dd check` (workflow_variant_problems) runs in check_pr; failures name the command; the workflow commits only the variants under its own token (no runs on push, #2164), and takes the variants tree out of its paths with a negative pattern. When the regeneration changes anything besides the variants, the job fails and commits nothing, so the new output is reviewed in a pull request |
| `depthdriver/golden/archive.json` | live runs of the fixed flows on the reference PC | `dd golden --capture` (through the laptop queue) | unit tests pin the suite fingerprint's currency and replay practice mode against the archive's shapes |
| the smoke fingerprint pins (the baseline and `PRE_*` views in `TerritoryCaseTests`) | the per-move records in `tests/unit/smoke_fingerprints/` | derived at test import by the fold in `test_smoke.py`; recording a move appends one record file and never edits a landed one (issue #1239) | the fold's chain check (a record written against the wrong base refuses in plain words, naming the file and the case) + the pin test against the live derivation |
| `pyproject.toml` `[tool.setuptools] packages` | the packages on disk | by hand, in the same change as the new package | release_check (stale_packages) |
| VRAM figures in the hardware profiles and `docs/VRAM.md` | `vram_mib` / `vram_est_mib` in `workflows/catalog.yaml` | edit the catalog, then `python tools/vram_check.py --write` rewrites the restated figures and the VRAM.md table's Fits cells | `tools/vram_check.py` in check_pr |
| hardware profiles' workflow picks | the workflow catalog | by hand | `dd profiles --check` in check_pr |
| `docs/MODELS.md` license rows | the families in `workflows/catalog.yaml` | by hand, with the family | docs_check (a family with no alias there fails too) |
| starter-type counts in prose | `depthdriver/templates/game/` type files | by hand | docs_check |
| `docs/WORKFLOWS.md` title table | the inputs the catalog declares per workflow | by hand | docs_check (added by this sweep — the table had already lost `DD:lora` / `DD:lora_strength`) |
| `docs/TELEMETRY.md` event list | the `telemetry.report(...)` call sites | by hand | docs_check (added by this sweep — the `test` kind was sent but unlisted) |
| `requirements.txt` | `pyproject.toml` `[project].dependencies` | edit both lists together (optional groups stay in pyproject only) | release_check, same packages in the same order (issue #933) |
| the minigame fixture's `depthdriver/style/checks.yaml` | the shipped template `depthdriver/templates/game/depthdriver/style/checks.yaml` | copy the template when the checklist changes | docs_check, byte-identical (issue #976) |
| workflow MarkdownNotes | — (they must never carry run status) | — | docs_check's status-phrase guard |
| field-notes `routes.yaml` + README index | the note files on disk | by hand | docs_check, three-way agreement |
| `tests/fixtures/export-golden/` | the data exporter | refresh deliberately when the format changes (the procedure is in test_export_contract.py's docstring) | unit tests compare a full minigame export against the golden tree, timestamps aside |
| the Godot testbed's `sample/export/` set | the sample's own record | by hand, as one set | test_godot_testbed cross-checks index, data, and per-subject files |
| the golden archive's `captured` block | the capturing PC | — | provenance, recorded-not-compared by design (docs/GOLDEN.md): a stamp that is evidence, not a fact other files copy |
| README screenshots, `docs/media/` | the studio over a made-up game | `python tools/readme_shots.py` | manual: a rendered picture has no machine-independent byte form, so no byte check can guard it; release_check bounds size and place. Retake when the studio's look changes |
| `tools/denylist.sha256` | words that must never be published | hashed by hand | exempt by design: the words themselves cannot live in the repo |
| `docs/SIZES.md` measurements | the sizes suite's recorded runs | — | a decision record for a settled question (Q34): history, not a live copy |
| `docs/FEATURES.md` states, `docs/ARCHITECTURE.md` map, `docs/CONFIG.md` schema prose | — | by hand | manual: judgement prose with no deterministic source; FEATURES defers milestone state to the generated roadmap, and the config schemas are enforced by the validators at `dd check` time |

The sweep's three seed instances, for the record: the smoke fingerprint hashing a declaration's
`skip` field (fixed #340; the derive-don't-pin battery #351 and `dd smoke --why` #390 followed),
the demo snapshot's local date (fixed #342), and the roadmap count pins in tests (fixed #350 by
deriving the expectations from the spec).

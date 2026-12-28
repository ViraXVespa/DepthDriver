# Command reference

Every `dd` command, one line each. The table is generated from the command parser
(`python tools/cli_doc.py --render`) and rendered at the publish where the marker below
stands; the PR checks fail when the table cannot render from the parser, so what the
published page shows is what the installed `dd` actually offers. The quick start in the README shows
the first five. Subcommands (`dd data …`, `dd smoke …`, `dd img …`) are listed by each
command's own `--help`; the bigger ones have feature docs too
([STORAGE.md](STORAGE.md) for `dd data`, [SMOKE.md](SMOKE.md) for `dd smoke`, [SETUP.md](SETUP.md)
and [macos-setup.md](macos-setup.md) for `dd setup`).

`dd` is the entry point: the installed `dd` command, or `python dd.py` from a checkout
(`python tools/depthdriver/dd.py` when DepthDriver is a submodule of the game). When `dd`
is not on PATH — usual on Windows, where the installer puts `dd.exe` in a Scripts folder —
`python -m depthdriver` is that same entry, and it runs from the game's own folder. The
game's content tree is also named `depthdriver/` and is not this package; the entry point
loads the installed package anyway (issue #1867). The same goes for a
`python -m depthdriver.<module>` form run from that folder, such as
`python -m depthdriver.comfy.variants`.

<!-- generated-table:begin -->
The command table renders here at the publish, generated from the command parser by
`tools/cli_doc.py --render` — the committed file carries this pointer, not the table.
<!-- generated-table:end -->

Flags worth knowing: `dd studio --simulate` is practice mode; `dd studio --status`
reads the studio's liveness (answering? its checkout? its last recorded exit?)
and starts nothing; `dd build-list --check`
and `dd profiles --check` validate without writing (CI runs both). The `dd img`
OpenCV checks need `pip install "depthdriver[cv]"`, and its `ocr` needs the Tesseract
program. The studio's server is an extra too: `dd studio` needs
`pip install "depthdriver[studio]"`, and names that install itself when
the extra is missing.

Config reference: [CONFIG.md](CONFIG.md). Architecture: [ARCHITECTURE.md](ARCHITECTURE.md).

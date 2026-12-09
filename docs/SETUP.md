# Setting up a machine (`dd setup`)

DepthDriver never ships model weights, and ComfyUI is a separate program.
`dd setup` does everything between "I cloned the repo" and "the models my
card needs are on disk": it polls your hardware, picks the hardware profile
that fits it, downloads that profile's model files from their recorded
sources, and finishes with a plain-words report of what is ready, what is
missing, and why.

```
dd setup                # the default flow
dd setup --interactive  # pick the profile and the model setups yourself
```

You need ComfyUI installed first (https://www.comfy.org or the ComfyUI
project page) and its folder in your host file (`[comfy] root`, see
[CONFIG.md](CONFIG.md#host-file-this-machine-only)) — setup never installs
ComfyUI or any other program for you. When ComfyUI or its models folder
cannot be found, setup says so in plain words and stops; nothing is
downloaded to a guessed location.

## The default flow

1. **Poll.** Setup reads your card with `nvidia-smi` (the same read
   `dd doctor` makes): model and total video memory.
2. **Pick.** The verified (actually tested) hardware profile whose size is
   within 2 GB of your card is taken automatically, and written to the host
   file (`[gpu] profile`, with your card's size recorded beside it).
3. **Download.** Every model file the profile's picks need is fetched from
   the source the workflow catalog records for it (a Hugging Face repo and
   path, the ComfyUI models subfolder it belongs in, and its exact size).
   A file that is already on disk with the recorded size is skipped, so
   re-running setup resumes where a stopped run left off. A file that is
   present at a different size is named, never overwritten.
4. **Report.** Setup re-checks every file, prints ready / missing with the
   reason for each miss, and runs `dd doctor` when it is standing in a game.

## When no tested profile covers your card

Profiles other than the 16 GB reference are community recommendations:
plausible picks, never run on that card size. If no tested profile is
within 2 GB of your card, setup says so plainly and offers a choice —
nothing is taken silently:

- an **untested profile within 2 GB** of your card, or
- the **highest tier profile available**.

Either untested pick comes with a question: would you like to **enable
telemetry and benchmark the setup** (`dd bench`) to support development?
Your runs are how an untested profile becomes a tested one. Telemetry is
anonymous numbers only and off by default ([TELEMETRY.md](TELEMETRY.md));
setup writes it on only when you answer yes.

If your card is **smaller than every shipped profile** (beyond 2 GB of the
smallest), setup does not force a pick: the route is a new hardware profile
built around your card, in the Studio's hardware profile setup.

## License-gated models

Some models carry a license you must accept or check yourself before use
([MODELS.md](MODELS.md)). The catalog records those files as gated, with
the license name and the page where the acceptance happens. Setup flags
them **before** any download: it names the license, gives the exact page,
and downloads only after you confirm the acceptance was your own act —
DepthDriver never accepts a license for you. If a gated download is
refused by Hugging Face (the acceptance is not in place, or the file needs
you signed in), set `HF_TOKEN` to your own Hugging Face token and re-run;
finished files are skipped, so the run resumes. The token is sent only to
Hugging Face and never stored.

## The Studio's Hardware page

The same setup, as a page: the studio's **Hardware** page shows this PC
and its card, what the ±2 GB rule honestly offers it, every profile with
its picks and how they fit, and every model setup with its files — which
are here, which are missing, and which are license-gated (flagged with
their license and its page wherever they appear). It is where a card
below every shipped profile builds a new one: the form asks for the card
size, the pick for each kind of work, and a line on why — a built profile
is untested (community) by construction, is saved in the profiles folder
in the shipped shape, validated by the same checks `dd profiles --check`
runs, and is then picked up by `dd profiles`, `dd setup` and the studio
like any other. Taking a profile up writes the host file's `[gpu]`
profile. Downloads from the page follow the same license rule as the
terminal: a gated setup's sheet names each license and waits for your
own "I accepted this license myself" per license before anything
downloads — and the server refuses a download that skips the
confirmation, so the gate is not just the page's manners.

## Picking your own (`--interactive`)

`dd setup --interactive` lists the hardware profiles and then every model
setup that has files, and lets you choose which setups to install instead
of taking a profile's picks wholesale. The same download, license and
report rules apply to whatever you pick.

## Files with no recorded source

A download source is only recorded when it has been verified against the
publisher's own listing — never guessed. A file without one is reported by
name as a manual download ("get it by hand from docs/MODELS.md"), in the
open, instead of setup fetching from an invented address. The current gaps
are tracked on the issue board (the Hi3D int8 chain and the Stable Audio 3
checkpoint, #542).

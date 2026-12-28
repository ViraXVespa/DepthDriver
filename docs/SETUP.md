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
dd setup --profile ID   # use the profile you name
```

You need ComfyUI installed first (https://www.comfy.org or the ComfyUI
project page) and its folder in your host file (`[comfy] root`, see
[CONFIG.md](CONFIG.md#host-file-this-machine-only)) — setup never installs
ComfyUI or any other program for you. When ComfyUI or its models folder
cannot be found, setup says so in plain words and stops; nothing is
downloaded to a guessed location.

The exception is a profile that carries its own ComfyUI. `dd setup --profile macos-6gb`
installs and starts the ComfyUI that profile was measured with, and
`bash tools/setup_macos.sh` does that and installs DepthDriver in one step.
See [macos-setup.md](macos-setup.md).

One install note: the studio this flow ends at is served by the
`[studio]` extra. A repo clone installed from requirements.txt or the
dev setup already carries it; a bare package install
(`pip install depthdriver`) does not — add it with
`pip install "depthdriver[studio]"`. `dd studio` names the extra
itself when it is missing.

## The default flow

1. **Poll.** Setup reads your GPU — model and total memory — the same
   read `dd doctor` makes. DepthDriver supports NVIDIA, AMD and Apple
   GPUs: when ComfyUI is running, the card is read from ComfyUI, which
   reports any vendor's device; when it is not, setup asks the vendor's
   own tool (`nvidia-smi`, `rocm-smi`, or the macOS system report).
   On Apple silicon the figure is the machine's unified memory, shared
   between the CPU and the GPU. A macOS virtual machine that lists no
   display is read from its chip name and memory. When no supported GPU answers, setup
   says so and names the supported vendors.
2. **Pick.** The verified (actually tested) hardware profile whose size is
   within 2 GB of your card is taken automatically, and written to the host
   file (`[gpu] profile`, with your card's size recorded beside it).
   A profile measured for your card's vendor and memory size, such as
   `macos-6gb` on a 10 GB Apple machine, is taken ahead of that rule.
3. **Download.** Every model file the profile's picks need is fetched from
   the source the workflow catalog records for it (a Hugging Face repo and
   path, or a GitHub release asset, the ComfyUI models subfolder it belongs in, and its exact size).
   A file that is already on disk with the recorded size is skipped, so
   re-running setup resumes where a stopped run left off. A file that is
   present at a different size is named, never overwritten.
4. **Report.** Setup re-checks every file, prints ready / missing with the
   reason for each miss, and runs `dd doctor` when it is standing in a game.

## When the project declares what it uses

A project can declare what it uses in its `[uses]` table (see
[CONFIG.md](CONFIG.md#what-the-project-uses-uses)). When setup runs inside
such a project, the download plan narrows to it: setup fetches the profile's
picks only for the kinds the project uses and runs on this machine. A kind
the project turns off (`bodies = "2d"` leaves out the mesh and refine
setups; `video = false` leaves out the video setup), or routes to an agent
(`media = "agent"`, or a `mixed` route that sends that kind's assets to the
agent), is named on its own line — "not downloading the mesh setup: the
project uses no 3D bodies" — and never fetched. Run outside a project, or in
a project with no `[uses]` table, setup downloads the profile's picks whole,
as it always has.

A project's style pack can declare its own local setup (a `setup` per kind
in the pack: the workflow, its LoRA stack, its presets — see
[the design record](../design/style-packs.md)). Run inside such a project,
setup plans those workflows' files beside the profile's picks, and reads
the pack's declared LoRAs for presence in the models folder's `loras`: no
download source is recorded for a pack's LoRAs, so a missing one is named
as a manual download, in the open.

Missing files are shown and asked about before they download, under the
host file's `[setup]` setting (see [CONFIG.md](CONFIG.md#host-file-this-machine-only)):
download, download and stop asking, or not now — "stop asking" writes
`downloads = "always"` into the host file. The same three choices govern
opening a license link in your browser (`license_links`). The asks
stand only at a terminal, where a person can answer them; a run without
one is never asked and downloads unasked, as setup always has, and
`always` is what silences the ask at a terminal.

`dd doctor` scopes the same way, so the two agree: the model files it
judges are the used kinds' files, a kind the profile leaves out on purpose
reads as a note with the profile's reason, and a missing Blender is a fix
only for a project that uses 3D bodies or the 3D rig — for a 2D project it
is a note, not a fix.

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

## Measured on this hardware — or not

Every profile records the hardware its picks were measured on (its
`measured_on` line). The 16 GB baseline was measured on an NVIDIA GeForce
RTX 3080 Laptop GPU and `macos-6gb` on a virtualized Apple M5 Pro; the
other community profiles have been measured nowhere yet. If setup picks a profile that was measured on another vendor's
hardware — an AMD or Apple machine taking the NVIDIA-measured baseline
because its size fits — it says so in the open: the picks rest on the
catalog's measured peaks, which depend on the model far more than on the
card, but no run has measured that profile on your hardware yet.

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

# Telemetry (opt-in, anonymous)

DepthDriver can share anonymous usage numbers to feed the community
hardware recommendations: which model setups ran, how much VRAM they
peaked at, how long they took, how many turns a tune needed, and whether
things passed. It is **off by default** and stays off until you turn it on
yourself.

## Turning it on (and off)

In your host file (`dd doctor` shows where it lives), set:

```toml
[telemetry]
enabled = true
```

Turning it off is the same line back to `false`. Nothing is collected or
sent while it is off — the switch is checked before every report.

## What is sent

Three event kinds carry usage numbers:

- `model_run` — one per ComfyUI run, whoever started it (studio job, CLI
  run, tune edit, mesh build, smoke case): the workflow id (the model
  setup that ran), its kind, seconds taken, peak VRAM in MiB, pass/fail,
  and `hw`, a hardware hash.
- `tune_run` — one per finished tune: how many turns it took and whether
  it passed.
- `bench_result` — one per setup per task when a benchmark batch
  finishes (`dd bench`): the setup, the task, the batch's seed set and
  suite fingerprint, and the task's scores — accuracy, median seconds,
  peak VRAM, consistency and style-adherence numbers where the task
  produces them, tune turns or the stop word for the tune task — plus
  `hw`. A batch's scores only: never its prompts, pictures or kept
  artifacts.
- `test` — no usage numbers: the one clearly-marked report
  `dd telemetry test` sends when you run it, so a report can be watched
  end to end before any real one is trusted.

The hardware hash is a hash of the hardware *class* — GPU model name plus
total VRAM — so identical cards hash identically on every machine. It
groups reports by hardware for the recommendations; it is not a machine
identity, and no serial numbers, names, prompts, pictures, file paths or
game content are ever in a report. The collector stores no IP address or
user agent either; a report is exactly `{event, app_version, props}`.

## Readable before it is sent

Reports are not posted the moment they happen. Each one is appended, as
the exact JSON body that will be posted, to a spool file beside your host
file (`telemetry-spool.jsonl`). Sending drains the spool in the
background, oldest first. The spool is never trimmed or capped: a
spooled report waits there until it is sent or you clear it — nothing
already spooled is discarded silently.

```sh
dd telemetry            # status: on/off, endpoint, how many reports wait
dd telemetry preview    # print the waiting reports, verbatim
dd telemetry send       # post them now
dd telemetry clear      # drop them, unsent
dd telemetry test       # send one clearly-marked test report, end to end
```

Sending is fire-and-forget: a 3-second timeout per report, and the first
failure stops the send and keeps the rest for later. A dead or slow
endpoint never blocks, delays or errors the work that made the report.

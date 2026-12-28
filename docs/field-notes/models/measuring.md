# Measuring honestly

Status: current
Read when: VRAM figures, hardware profiles, memory ceilings

## Measure the process, not the card

A whole-card memory reading counts everything on the card — including the desktop itself, which
held roughly 5 GB on the reference machine. Early tune work read whole-card figures, concluded a
job had gigabytes of headroom it did not have, and tuned against a floor that was not the job's.
Peaks in the catalog are **process-scoped**: what the generation process itself held at its
highest point during the run, sampled while it ran.

## A peak is a peak

Record the highest figure the run reaches, not the figure at the end, not a typical figure, and
when several runs differ, the highest of them. Krea 2 Turbo's three edit runs peaked between
13.83 and 14.11 GB; the catalog carries the highest. A profile promises a card can hold the worst
run, not the average one.

## Measured beats estimated — and says which it is

An estimated figure once claimed a model's weights alone were over 16 GB. Measured, the full-size
build's transformer is about 13.25 GiB, and with its text encoder on the CPU the whole setup runs
on the 16 GB card at a measured peak just under it. The catalog keeps the distinction visible:
`vram_mib` is measured, `vram_est_mib` is a guess awaiting a run, and
[docs/VRAM.md](../../VRAM.md) restates them under a check that fails on disagreement.

Ceilings derived from measurements inherit their honesty: the tune ceiling was set from measured
peaks, so a suggested size never promises memory the card does not have.

## On Apple Metal, measure the process yourself

ComfyUI's `/system_stats` on Metal reports the whole machine's memory, so a peak read from it is not
the job's. The `macos-6gb` peaks were sampled from the ComfyUI process's own memory footprint and are
recorded as `mps_mib` in the catalog. Metal also keeps a large cache unless it is capped, so a peak
means little without the launch settings it was measured under ([macos-setup.md](../../macos-setup.md)).

## When a live result contradicts the catalog, re-measure

Do not argue with a live run from the catalog, and do not edit the catalog from one surprised
glance either. Re-run the measurement the way this page describes; the new peak replaces the old
one, with its date. The catalog is a record of measurements, not a position to defend.

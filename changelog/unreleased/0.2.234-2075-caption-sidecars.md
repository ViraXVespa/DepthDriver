bump: minor
ship: yes
kind: added

`dd clip caption` exports its cue list as caption sidecars (issue #2075). `--sidecar srt` / `--sidecar vtt` (repeatable) writes the same cues the burn-in renders as a `.srt` / `.vtt` file beside the output — one cue source, both artefacts, so the burned-in text and the platform-readable captions can never drift apart; a cue end of 0 resolves to the clip's length, the way the burn-in reads it. `--sidecar-only` writes only the sidecars, with no burned-in video. In Python, `edit.caption(..., sidecars=("srt", "vtt"))` and `edit.write_sidecars(cues, out, formats, dur)` carry the same forms; a cue whose resolved end stands at or before its start, and an unknown format, are refused by name.

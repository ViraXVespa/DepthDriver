# How DepthDriver Works — Clip, Video & Audio

Clip is where DepthDriver's stills become moving, sounding work: video assembly and export, audio brought in and made readable, and dialogue held as records. Story scenes — the units a film is built from — are authored as records in the subject store, so a scene is data the pipeline works on, not a file someone keeps track of by hand.

## Features

- **Video assembly and export** — clips are assembled and exported through the clip pipeline (`depthdriver/clip/`, `depthdriver/video_*.py`).
- **Audio ingest, transcription, and diarization** — audio comes in and is made into records a caller can work with (`depthdriver/audio_*.py`).
- **Dialogue records** — dialogue is held as structured records (`depthdriver/dialog.py`), with its choices designed in design/dialogue-choices.md.
- **Story scenes as store records** — scenes are authored as records, carrying their place in the store alongside the subjects they use.

## How it interacts with the other systems

Clip consumes [subject records](subject-store.md) — the characters and material a scene is built from — and the [imaging toolkit's](imaging.md) operations. Its CLI face is `dd clip`, one of the [CLI's](cli.md) named families. The scenes it assembles are the store records described above, so what a film is made of stays in the same place as everything else the pipeline knows.

**Deeper:** [design/story-scenes.md](../../design/story-scenes.md) · [design/dialogue-choices.md](../../design/dialogue-choices.md)

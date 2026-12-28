bump: minor
ship: yes
kind: added

A one-step macOS setup (issue #3035). The new `macos-6gb` hardware profile runs DepthDriver on a 10 GB macOS cloud machine with a 6 GB budget for ComfyUI: SSD-1B for pictures and edits, Stable Diffusion 1.5 for pictures that follow a reference, SCUNet, Stable Audio 3 and SAM 3.1. `bash tools/setup_macos.sh` installs DepthDriver, the pinned ComfyUI, its node packs and the models, and starts ComfyUI. `dd setup --profile` takes a named profile. The `dd_mps` pack works around a Metal linear-layer fault and holds ComfyUI under the Metal memory cap. The catalog records Metal peaks as `mps_mib` and can download a model from a GitHub release. The doctor no longer reports a workflow's note node as a missing node. Five helper models that fit the budget and have no workflow kind yet (BiRefNet v2, Depth Anything 3, MoGe 2, Real-ESRGAN and SDPose) are kept as rerunnable candidate cases in `tools/candidates/`.

# dd_mps

Apple Metal fixes for ComfyUI, installed by `dd setup --profile macos-6gb`.

This pack adds no nodes. When ComfyUI starts on Metal it checks whether a biased linear layer
computes correctly, and works around it when it does not. When `PYTORCH_MPS_HIGH_WATERMARK_RATIO`
caps Metal's memory, it also tells ComfyUI about that cap.

See [docs/macos-setup.md](../../docs/macos-setup.md).

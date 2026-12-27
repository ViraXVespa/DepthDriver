bump: patch
kind: fixed
ship: yes

- Apple silicon GPU detection reads unified memory from `hw.memsize`, the key macOS's sysctl knows, so the GPU is found when ComfyUI is not running (DD #3009).
- `tools/env_check.py` finds Playwright's Chromium in the macOS cache, `~/Library/Caches/ms-playwright` (DD #3010).
- The studio no longer waits on hostname lookups before it starts. Those names are resolved in the background, and only a request under a name the studio does not already know waits for the answer, so the Host header boundary is unchanged (DD #3011).

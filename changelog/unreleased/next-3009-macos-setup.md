bump: patch
kind: fixed
ship: yes

- Apple silicon GPU detection reads unified memory from `hw.memsize`, the key macOS's sysctl knows, so the GPU is found when ComfyUI is not running (DD #3009).
- `tools/env_check.py` finds Playwright's Chromium in the macOS cache, `~/Library/Caches/ms-playwright` (DD #3010).
- The studio no longer waits on hostname lookups before it starts. Those names are resolved in the background. A request under a name the studio does not already know waits up to 2 seconds from when the lookup began and is refused if the name is still unknown, so the Host header boundary stays closed (DD #3011).

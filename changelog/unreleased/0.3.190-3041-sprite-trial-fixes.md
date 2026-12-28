bump: minor
ship: yes
kind: fixed

Fixes from making animated character sprites on `macos-6gb`. A run's outputs no longer overwrite an earlier run's pictures in the same folder (issue #3041). The Studio's jobs and the drivers pick their workflows from the machine's hardware profile, `dd keyset` refuses when that profile leaves frames out, and a hidden action says why it is hidden (issue #3042). The MCP server can finish and reopen a subject's steps and approve or reject its pictures (issue #3043). The cutout rig asks SAM 3.1 for each part in a short phrase, refuses parts found in the same area, and skips completion on a plain repaint workflow (issue #3046). A bypassed step no longer blocks sending a subject to the project (issue #3048). SSD-1B still runs get shorter, subject-first starter prompts (issue #3050).

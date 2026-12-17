bump: minor
ship: yes
kind: added

The Studio's server dependencies are a `[studio]` extra (issue #1782): FastAPI, uvicorn and websockets leave the core dependency list in pyproject.toml, so `pip install .` no longer installs a server for a CLI-only or agent-only install, and `pip install "depthdriver[studio]"` installs the serving shell. `dd studio` without the extra exits cleanly with a plain message naming that install — no traceback — while `dd studio --status` and every other command keep working without it. requirements.txt keeps the extra's lines beside the core list (it is the repo's own environment list: CI and the repo venv install from it and both run the studio), and the release check's dependency guard now judges the pair as core-plus-studio, so the two lists still cannot drift. The doctor names the extra beside the other optional extras, and the install instructions (README, SETUP, CLI, AGENT-START, TRIAL, CONTRIBUTING) name it where they lead to the studio.

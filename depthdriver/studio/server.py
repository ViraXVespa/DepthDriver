"""Studio serving plumbing: the pieces every studio runner shares.

The studio itself is served by the FastAPI shell (fastapi_server.py) —
the serving migration (#712) completed at the #756 cutover, which
retired the hand-rolled stdlib handler that used to serve from this
module. What lives here now is what the shell, the CLI, the MCP server
and the smoke/golden runners all build on:

- WEB_DIR / APP_DIST_DIR: the phone page's files and the SPA's
  committed bundle.
- MAX_BODY and COOKIE: the request body cap and the PIN cookie's name.
  With a PIN set (host file [studio].pin, DD_STUDIO_PIN or --pin),
  every /api/studio/ call needs the cookie that
  POST /api/studio/login {"pin": ...} sets; without it the API answers
  401 {"pin_required": true}. The static page itself stays open so it
  can show the PIN box.
- simulate_on: practice mode's switch (--simulate or DD_SIMULATE=1
  swaps in a separate store, with fake long jobs).
- make_api: the Api over the real or practice backend, with its jobs
  registry.
"""
from __future__ import annotations

import mimetypes
import os
from pathlib import Path

from depthdriver.config.load import Game
from depthdriver.core.jobs import Registry

from .api import Api
from .backend import Backend
from .sim import SimBackend

WEB_DIR = Path(__file__).resolve().parent / "web"
# The SPA's committed build output (issue #714; step 0 is #757), served
# by the FastAPI shell under /app/.
APP_DIST_DIR = Path(__file__).resolve().parent / "app" / "dist"
MAX_BODY = 40 * 1024 * 1024
COOKIE = "dd_pin"
SIM_ENVS = ("DD_SIMULATE", "WDB_PIPELINE_SIMULATE")  # old name kept as an alias until the switch (M9). release-check: allow

mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("model/gltf-binary", ".glb")
mimetypes.add_type("application/manifest+json", ".webmanifest")


def simulate_on(env: dict | None = None) -> bool:
    env = os.environ if env is None else env
    return any(str(env.get(k, "")).strip().lower() in ("1", "true", "yes", "on") for k in SIM_ENVS)


def make_api(game: Game, simulate: bool) -> Api:
    backend = SimBackend(game) if simulate else Backend(game)
    registry = Registry(backend.layout.wip / "_studio" / "jobs.json")
    return Api(backend, registry)

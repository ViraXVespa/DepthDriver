"""The node-pack surface as one import: the registry
(`nodes.registry`), the three-way status read (`nodes.status`) and
the pinned install (`nodes.install`).

Three sources name a pack, and `dd nodes status` puts them side by
side: what each workflow's catalog entry declares, what the shared
registry (nodes/packs.yaml) pins, and what is installed under the
host's ComfyUI `custom_nodes/` — every disagreement between the
three named on the report's face. `dd nodes install` clones the
pinned revs after printing its plan and asking: never unpinned,
never silent.
"""
from __future__ import annotations

from depthdriver.nodes.install import plan_install, render_plan, run_install
from depthdriver.nodes.registry import (NodesError, declared_packs, load_registry,
                                        registry_path, registry_problems)
from depthdriver.nodes.status import installed_packs, render_status, status_rows

__all__ = [
    "NodesError", "declared_packs", "installed_packs", "load_registry",
    "plan_install", "registry_path", "registry_problems", "render_plan",
    "render_status", "run_install", "status_rows",
]

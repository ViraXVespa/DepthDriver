"""DepthDriver: a local-AI game asset and content pipeline with a phone-friendly studio.

Generic only. Each game keeps its own config (depthdriver.toml), subject types, recipes, style lock,
subjects, outputs and test status. Anything that makes pixels, meshes, audio or video is a saved
ComfyUI workflow; Python only fills its inputs, queues it and post-processes the result.
"""
from pathlib import Path

NAME = "DepthDriver"
__version__ = "0.2.0"
MILESTONE = "M2"
PKG_DIR = Path(__file__).resolve().parent
REPO_DIR = PKG_DIR.parent
CONFIG_NAME = "depthdriver.toml"


def shared(name: str) -> Path:
    """A top-level repo folder (schemas, workflows, profiles). A wheel install carries them inside the package."""
    repo = REPO_DIR / name
    return repo if (REPO_DIR / "dd.py").is_file() and repo.is_dir() else PKG_DIR / name

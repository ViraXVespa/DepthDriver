"""DepthDriver: a local-AI game asset and content pipeline with a phone-friendly studio.

Generic only. Each game keeps its own config (depthdriver.toml), subject types, recipes, style lock,
subjects, outputs and test status. Anything that makes pixels, meshes, audio or video is a saved
ComfyUI workflow; Python only fills its inputs, queues it and post-processes the result.
"""
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _package_version
from pathlib import Path

NAME = "DepthDriver"
PKG_DIR = Path(__file__).resolve().parent
REPO_DIR = PKG_DIR.parent
CONFIG_NAME = "depthdriver.toml"


def _read_version() -> str:
    """The package version, from its one source: the installed package
    metadata, which packaging reads from pyproject.toml. A source checkout
    that was never installed falls back to that same project file — the
    version is never restated as a literal here, so the two cannot drift."""
    try:
        return _package_version("depthdriver")
    except PackageNotFoundError:
        import tomllib

        with open(REPO_DIR / "pyproject.toml", "rb") as fh:
            return str(tomllib.load(fh)["project"]["version"])


__version__ = _read_version()


def shared(name: str) -> Path:
    """A top-level repo folder (schemas, workflows, profiles). A wheel install carries them inside the package."""
    repo = REPO_DIR / name
    return repo if (REPO_DIR / "dd.py").is_file() and repo.is_dir() else PKG_DIR / name

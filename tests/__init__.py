# DepthDriver
import os
import tempfile

# macOS reaches its temp folder through a symlink (/var -> /private/var).
# Tests compare temp paths with the resolved paths the code returns, so
# the temp folder is resolved once here for this process and its children
# (issue #3032).
if os.name == "posix":
    _temp = tempfile.gettempdir()
    _real = os.path.realpath(_temp)
    if _real != _temp:
        tempfile.tempdir = _real
        os.environ["TMPDIR"] = _real

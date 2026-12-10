"""The studio's substrate: the code this process serves, named.

R4 — substrate identity as a startup invariant. A long-lived process
must be able to say what it is running: the smoke watch announces its
checkout when it starts and records it in its lock (#833), and the
smoke figures carry the stamp of the code that computed them. The
studio is the other long-lived process, and this is its stamp: the
checkout the serving code came from, the interpreter it runs under,
and the DepthDriver version — captured once, when the studio is
built, printed in `dd studio`'s startup output, and carried on the
shell's /info read beside a fresh probe of the checkout as it stands
now.

The studio cannot reload itself when a deploy fast-forwards its
checkout under it (the watch restarts itself between cases; a serving
process cannot swap its own code mid-flight), so the honest minimum
is naming the divergence: the /info read says in words that the
checkout has moved since the studio started, names both stamps, and
says a restart serves the new code. A checkout that cannot be read is
named as unreadable — never read as a match (the probe's rule, #833:
None is honest ignorance).
"""
from __future__ import annotations

import sys

import depthdriver

_UNSET = object()  # the interpreter seam's "not handed in" marker


def _probe() -> str | None:
    """The checkout stamp of the running code, through the smoke
    watch's probe (#833) — imported here, not at module level, the
    way the smoke coverage read imports it: the watch's module pulls
    in the smoke package, and this module is imported when the studio
    is built."""
    from depthdriver.smoke.watch import checkout_head

    return checkout_head()


class Substrate:
    """The stamp a studio process starts with.

    `stamp` is the tests' seam — a callable returning a checkout sha
    or None, like the watch's own; production leaves it None and the
    probe reads git. `interpreter` and `version` are the same kind of
    seam: left unset they are this process's own interpreter and the
    package's version; the Pages demo build pins both to None
    explicitly, so its committed snapshot carries no build machine's
    paths — nor its installed version, which is the machine's install
    state, not the tree's (a stale install reports the old version,
    and the snapshot built under it goes stale in CI, whose install
    is fresh). All three are read once, here: the stamp is what the
    process STARTED on, and view() re-probes for the checkout as it
    stands now."""

    def __init__(self, *, stamp=None, interpreter: str | None = _UNSET,
                 version: str | None = _UNSET) -> None:
        self._stamp = stamp if stamp is not None else _probe
        self.checkout: str | None = self._stamp()
        self.interpreter = sys.executable if interpreter is _UNSET else interpreter
        self.version = depthdriver.__version__ if version is _UNSET else version

    def startup_line(self) -> str:
        """The one line `dd studio` prints at startup, where an
        operator (or an agent) actually looks."""
        if self.checkout is None:
            where = ("checkout unreadable (the running code did not come "
                     "from a git checkout I can read)")
        else:
            where = f"checkout {self.checkout[:12]}"
        return (f"studio substrate: DepthDriver {self.version} · {where} · "
                f"python {self.interpreter}")

    def view(self) -> dict:
        """The /info read: the startup stamp, the checkout as it
        stands now, and the divergence named in words when the two
        differ. `diverged` is None when either stamp is unreadable —
        the studio cannot tell, and says so rather than guessing."""
        now = self._stamp()
        if self.checkout is None or now is None:
            diverged = None
            words = ("the checkout cannot be read, so this studio cannot "
                     "tell whether the checkout has moved under it")
        elif now != self.checkout:
            diverged = True
            words = (f"the checkout has moved since this studio started: "
                     f"it serves code from checkout {self.checkout[:12]}, "
                     f"and the checkout is now {now[:12]} — restart the "
                     f"studio to serve the new code")
        else:
            diverged = False
            words = f"serving the checkout it started on ({self.checkout[:12]})"
        return {
            "checkout": self.checkout,
            "interpreter": self.interpreter,
            "version": self.version,
            "checkout_now": now,
            "diverged": diverged,
            "words": words,
        }

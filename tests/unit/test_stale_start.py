"""The stale-start probe is required on every watch (issue #936).

A launcher that forgot `remote_stamp` used to build a resident watch
that silently skipped the refusal. The argument has no default — a
construction that omits it fails at call time — and the one
production construction (the smoke watch command) is exercised here
at its seam and seen to pass the real probe. An AST scan of all
production code for Watcher(...) calls stood here until issue #1861:
with no default to fall back on, the scan only added upkeep.
"""
from __future__ import annotations

import inspect
import signal
import unittest
from types import SimpleNamespace
from unittest import mock

from depthdriver.smoke import watch as watch_mod


class StaleStartWiring(unittest.TestCase):
    def test_omitting_the_probe_is_refused(self):
        with self.assertRaises(TypeError):
            watch_mod.Watcher(object())

    def test_the_probe_argument_has_no_default(self):
        param = inspect.signature(watch_mod.Watcher.__init__).parameters["remote_stamp"]
        self.assertIs(param.default, inspect.Parameter.empty)

    def test_the_watch_command_wires_the_real_probe(self):
        # Run the production construction with its machinery mocked at
        # the seams (the lock, the ComfyUI client, the watcher itself)
        # and read what the command actually hands the watcher: the
        # behaviour, judged where the wiring happens.
        from depthdriver.smoke import cli as smoke_cli

        captured = {}

        class CapturingWatcher:
            def __init__(self, client, **kwargs):
                captured.update(kwargs)

            def run(self):
                return {}

        lock = mock.Mock()
        lock.acquire.return_value = None
        client = mock.Mock()
        client.queue_depth.return_value = 1
        args = SimpleNamespace(idle_seconds=0, confirm_seconds=0,
                               settle_seconds=0, review_timeout_seconds=0)
        with mock.patch.object(watch_mod, "WatchLock", return_value=lock), \
                mock.patch.object(watch_mod, "Watcher", CapturingWatcher), \
                mock.patch("depthdriver.comfy.client.Client") as client_cls, \
                mock.patch("depthdriver.config.host.load_host", return_value=object()), \
                mock.patch.object(signal, "signal", lambda *a, **k: None):
            client_cls.from_host.return_value = client
            self.assertEqual(smoke_cli._cmd_watch(args), 0)
        self.assertIs(captured["remote_stamp"], watch_mod.checkout_remote_head)


if __name__ == "__main__":
    unittest.main()

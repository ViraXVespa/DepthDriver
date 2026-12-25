"""`dd mcp`: start the MCP server for agents (docs/design/mcp-server.md).

Local only: standard input/output, no network socket. Read-only unless
started with `--write`.
"""
from __future__ import annotations

import argparse
import contextvars
import io
import sys
from contextlib import contextmanager

from depthdriver import NAME
from depthdriver.config.find import find_game
from depthdriver.config.load import load_game
from depthdriver.mcp.server import serve, serve_refusal
from depthdriver.studio.backend import Backend

# The argv of the parse in progress. parse_args does not keep it, and a
# test passes its own list rather than sys.argv, so the startup-failure
# path cannot recover "this was `dd mcp`" without it (issue #2572).
_ARGV: contextvars.ContextVar[list[str] | None] = contextvars.ContextVar(
    "dd_parsing_argv", default=None)

# Flags of `dd mcp` itself. Placed before the command word, argparse
# rejects them at the top level and the message never says where they go.
_MCP_FLAGS = ("--project", "--game", "--write", "--simulate", "--by")


def client_on_stdio(stream=None) -> bool:
    """True when a caller is on the protocol stream, not a terminal.

    A terminal has no client waiting on stdout (issue #2061): exit at
    once. A stream with no isatty is treated as a client, the same as
    a pipe.
    """
    stream = sys.stdin if stream is None else stream
    try:
        interactive = stream.isatty()
    except (AttributeError, ValueError):
        interactive = False
    return not interactive


def report_startup_failure(message: str, *, inp=None, out=None, err=None) -> int:
    """Say why the MCP server cannot start, where the caller can read it.

    The reason goes to standard error for a person, and — when a client
    is on the protocol stream — travels in band as well, before the
    process exits (issues #2061, #2572). A client that only reads the
    stream otherwise sees a closed pipe and no words. Returns 1 after
    the stream has been answered, or at once on a terminal.
    """
    err = sys.stderr if err is None else err
    print(message, file=err, flush=True)
    if client_on_stdio(inp):
        serve_refusal(message, inp=inp, out=out)
    return 1


def _words(exc: BaseException) -> str:
    text = str(exc).strip()
    return text or exc.__class__.__name__


def _startup_exit(exc: SystemExit) -> int:
    """A session that exits while starting still owes its reason in band.

    A string status is the reason. A non-zero code with no words is said
    as an exit during startup. A clean exit (status 0 or none) is left
    to propagate: nothing failed.
    """
    if isinstance(exc.code, str) and exc.code.strip():
        report_startup_failure(exc.code)
        return 1
    code = exc.code
    if isinstance(code, int) and code != 0:
        report_startup_failure(f"{NAME}: the session exited while starting ({code})")
        return code
    raise exc


@contextmanager
def bound_argv(argv: list[str] | None):
    """Publish the argv being parsed for the startup-failure path."""
    words = list(sys.argv[1:] if argv is None else argv)
    token = _ARGV.set(words)
    try:
        yield words
    finally:
        _ARGV.reset(token)


def _command_of(argv: list[str]) -> str | None:
    """The command word in argv, flags and their values ignored.

    The first token that is a registered dd command wins, so
    `--project DIR mcp` is still the mcp command and `data find mcp`
    is not.
    """
    names = StartupParser.commands
    for token in argv:
        if token in names:
            return token
    return None


def _misplaced_mcp_flags(argv: list[str]) -> list[str]:
    """mcp flags that sit before the command word, in the order given."""
    found: list[str] = []
    for token in argv:
        if token == "mcp":
            break
        name = token.split("=", 1)[0]
        if name in _MCP_FLAGS and name not in found:
            found.append(name)
    return found


def _failure_text(parser: argparse.ArgumentParser, message: str, argv: list[str]) -> str:
    """The words argparse would print, plus where a misplaced mcp flag goes."""
    buf = io.StringIO()
    parser.print_usage(buf)
    text = buf.getvalue().rstrip() + "\n" + f"{parser.prog}: error: {message}"
    flags = _misplaced_mcp_flags(argv)
    if flags and _command_of(argv) == "mcp":
        listed = ", ".join(flags)
        verb = "is a flag" if len(flags) == 1 else "are flags"
        goes = "goes" if len(flags) == 1 else "go"
        text += (f"\n{listed} {verb} of dd mcp and {goes} after the command, "
                 "not before it: dd mcp --project DIR --write")
    return text


class StartupParser(argparse.ArgumentParser):
    """The dd parser. An MCP session that fails parsing speaks the reason
    on the protocol stream before the pipe closes (issue #2572). Every
    other command keeps argparse's own error and exit."""

    commands: set[str] = set()

    def error(self, message: str):  # noqa: D102 - argparse hook
        argv = _ARGV.get()
        if argv is not None and _command_of(argv) == "mcp" and client_on_stdio():
            report_startup_failure(_failure_text(self, message, argv))
            self.exit(2)
        super().error(message)


def _cmd_mcp(args) -> int:
    root, _how = find_game(getattr(args, "game", None))
    game = load_game(root)
    # The studio server stack is imported here, not at module level:
    # every other dd command paid for it on startup though only this
    # one can ask for practice mode (issue #1214).
    from depthdriver.studio.server import simulate_on

    if args.simulate or simulate_on():
        from depthdriver.studio.sim import SimBackend

        backend = SimBackend(game)
    else:
        backend = Backend(game)
    return serve(backend, write=args.write, by=args.by)


def cmd_mcp(args) -> int:
    """Start the server. Any death before it is serving is said in band.

    A missing game (issue #2061), an argument the command does not
    accept, a session that exits while starting, and any other failure
    whose words would otherwise stay on standard error or vanish as the
    pipe closes (issue #2572). Argument errors are caught earlier, in
    the parser, because they exit before this function runs.
    """
    try:
        return _cmd_mcp(args)
    except SystemExit as exc:
        return _startup_exit(exc)
    except Exception as exc:
        return report_startup_failure(f"{NAME}: {_words(exc)}")


def add_parser(sub) -> None:
    s = sub.add_parser("mcp", help="MCP server for agents: the whole system over one local stdio connection "
                                    "(read-only unless --write)")
    s.add_argument("--project", "--game", dest="game", help="the project folder (default: this folder or its parents)")
    s.add_argument("--write", action="store_true", help="allow writes (default: read-only)")
    s.add_argument("--simulate", action="store_true",
                   help="practice mode: separate store, fake jobs, no GPU (also DD_SIMULATE=1)")
    s.add_argument("--by", help="who writes are signed as (default: [me] name in the host file)")
    s.set_defaults(fn=cmd_mcp)

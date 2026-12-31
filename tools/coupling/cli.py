# GENERATED from the coupled gameright tree — written by tools/coupling.py setup, refreshed by advance; never edit this copy. The tool's one home is the gameright tree (DD #3183).
from __future__ import annotations
import argparse
from .gitops import DECLARATION, declaration, repo_root
from .partners import cmd_advance
from .setup import cmd_path, cmd_setup, cmd_status


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="The coupled-partner tool (protocol/coupling.md).")
    sub = ap.add_subparsers(dest="verb", required=True)
    sub.add_parser("advance", help="fast-forward each partner to its "
                                   "origin main (the hooks' verb; "
                                   "always exits 0)")
    sp = sub.add_parser("setup", help="the one-time per-clone setup")
    sp.add_argument("--partner", default=None,
                    help="run setup for this declared partner only "
                         "(default: every declared partner); the "
                         "--partner-path binds to this partner, so a "
                         "pass speaks only about the tree it tried")
    sp.add_argument("--partner-path", default=None,
                    help="where the partner checkout lives "
                         "(default: git config, else the declared sibling)")
    sp.add_argument("--no-config", action="store_true",
                    help="skip this clone's git config (the CI form)")
    pp = sub.add_parser("path", help="print a consumed partner's "
                                     "path set, one line, for a "
                                     "consumer's import path (GR #2924)")
    pp.add_argument("--partner", default=None,
                    help="the consumed partner whose path set to "
                         "print (required where more than one "
                         "consumed partner is declared)")
    pp.add_argument("--partner-path", default=None,
                    help="where the partner checkout lives "
                         "(default: git config, else the declared sibling)")
    sub.add_parser("status", help="name each partner's state")
    args = ap.parse_args(argv)
    root = repo_root()
    partners = declaration(root)
    if not partners:
        print("coupling: no partners declared in coupling.toml")
        return 0 if args.verb == "advance" else 1
    if args.verb == "advance":
        return cmd_advance(root, partners)
    if args.verb == "setup":
        if args.partner is not None:
            partners = [p for p in partners
                        if p.get("name") == args.partner]
            if not partners:
                print(f"coupling: no partner named {args.partner} "
                      f"is declared in {DECLARATION}")
                return 1
        return cmd_setup(root, partners, args)
    if args.verb == "path":
        return cmd_path(root, partners, args)
    return cmd_status(root, partners)

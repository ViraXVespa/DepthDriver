bump: patch
ship: no

docs/TOOLS.md's Clips section tells the truth about `dd clip` again (issue #1927): a source's audio is
carried through every tool (the section no longer says clips are written without sound, stale since
#1083), the tool table gains rows for audiocheck, continuity, sigscan and seqextract, the join row
records the manifest's per-part audio disposition and audio account, and the Python list names every
tool's edit function. tools/docs_check.py gains a guard holding the section's table, Python list and
sound claim to the clip registry in depthdriver/clip/cli.py, so the copies cannot drift silently again.

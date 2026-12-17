bump: patch
ship: yes
kind: fixed

GPU queue staging now refuses an entry that cannot run (issue #2310). A staged entry once carried the issue ref itself as a `dd` entry's only argument — no dd command at all — and the feeder dispatched it blind; it died in 1.2 s on the house's scarcest channel. The feeder's dispatch now judges content, not just shape: a dd entry with no arguments, non-string arguments, or a first argument that is not a real dd subcommand is skipped and named in the registry and the feeder log, as is an entry carrying blank command text. The subcommand set is derived live from the CLI's own parser — never a copied list — and a set that cannot be read skips dd entries rather than passing them silently, leaving command and script entries unaffected. The staging half of the same contract lives in the workspace client (`laptop-queue.py stage`, with `stage --preflight`): the malformed payload refuses at the stage command, before any upload or registry write.

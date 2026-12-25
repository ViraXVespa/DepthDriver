bump: patch
ship: no
kind: changed

The check runner's unit phase speaks in its new output form
(issue #2619). A module's captured output is no longer streamed
into the log: the per-test passing narration (`test_x ... ok`,
line after line) is not the record, and a passing module stands
as one measurement line — its name, test count and duration, as
before. When a module fails, the phase prints its bounded
failure account before those measurement lines: every failing
test's header and deciding lines (the last traceback frame and
the exception line; a long traceback elides its middle with the
count named, and no block exceeds thirteen lines), so a red CI
log read from its head yields what failed within its opening
lines instead of past halfway through thousands of lines of
passing narration. The run's closing summary names the failing
tests and their assertions under the unit step's line, not only
the module. A module that dies without a failure block (an
interpreter crash) contributes its output's tail to the account
under its own header. Green runs carry counts per module and
the run's identity, and no per-test narration at all.

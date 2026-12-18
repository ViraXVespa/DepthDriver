bump: patch
ship: no
kind: changed

The baseline machinery's accounting word is renamed to the
plain noun it always named (issue #2401, the banned-word
scrub 1/5): the per-change files under
design/baseline-growth.d/ are growth records, and the
machinery says so — parse_growth_records and
GROWTH_RECORD_DIR in tools/baseline_growth.py, the pawl's
group reads in tools/baseline_pawl.py, their tests, and the
baseline-growth workflow's comments. No behaviour changes:
no JSON field name ever carried the word, so the renamed
parser reads the standing growth-record files unchanged,
and the rendered ledger is byte-for-byte what it was.
Landed records' reason prose stands as history; new
records write the new vocabulary.

"""The VL review follow-up: after generation, a vision-language model
reviews the picture results, and the failures get flagged.

The checkers judge what they know how to measure — dimensions,
saturation, seams, guide overlap. They cannot say whether a picture
actually did the work it was asked to do; that gap is exactly what a
person's flags on passing results keep finding (a melted edit card, a
tile that is not a tile). So a smoke sweep has a second phase: for each
case whose kept results include pictures, the review model — the
catalog's review workflow, through the same asker the review driver
uses; no new model integration — is sent the result picture(s) plus
whatever reference media the run was given, with a fixed prompt (the
template below; its wording began as Vira's and stands as a working
baseline since her ruling on issue #1886): the scenario the case
tests, the verbatim prompt that was sent to the model, the reference
attachments named where there are any, and three Yes/No questions.
Did the test perform the requested work? Does the result look
correct? Is the image clear of generation artifacts? A No needs an
explanation, and each distinct defect is named once, however many
questions it answers No to.

The review is a layer over the machine verdict, never a replacement:
the ledger entry keeps the checkers' verdict and gains a `review`
record — the three answers, the explanation, the raw reply the
answers were read from, the reviewing workflow and model, the time,
and the fingerprint of the run it judged, so a re-run makes the old
review stale like everything else (a fresh entry simply carries no
review until the step runs again). The raw reply stands whole
beside the parsed explanation on purpose: a reply that fails to
parse leaves only a fragment in the explanation, and the fragment
cannot carry a diagnosis of the reply's own form — the tuning line
that iterates on reply form reads the full text (issue #2340). A reply that
states a final answer is read by it — the labelled statement is the
verdict, not the Yes/No words its deliberation used on the way, and
the stored explanation is only what follows the statement, where the
prompt's reply contract puts a No's reasons. A reply that
cannot be parsed into three answers is recorded as `unparseable` —
the review failed to judge — never silently as a pass; the one
exception is a reply that opens with a bare overall "No.": that is a
failed review on its face (a flag needs any No, and an overall No is
one), recorded as a fail with the answers left unread rather than
invented. A bare overall Yes is not taken as a pass — passing is
earned in the asked form, three answers. A pass is earned one step
further (issue #684): the reply contract asks for
no explanation of a Yes, so a pass normally carries none — but when
a pass does carry an explanation, the explanation must be an account
of what was shown. One that repeats the review prompt's own words, or
that names nothing the result was asked to show and no place in the
frame, is hollow: the record shows the model answering about the ask
rather than the result, so the review records as `unparseable` with
the hollow text kept as the evidence and a `hollow` line saying why —
never as a clean pass. A parsed pass is not re-asked over this (a
parsed verdict never is); the validation reads the reply that was
given, once. The validation covers the still, video and audio
review passes alike (issue #923); the mesh path is the one
exception — its review path is being rebuilt separately
(issue #791), and mesh passes are not validated this way. A reply
that yields no answers at all is asked once more before it is
recorded as failed to judge, with a note that the first reply
could not be read (issue
#709: the mesh reviews answered all three questions in prose
sentences and recorded as "couldn't judge"); the record of a review
that needed the second ask carries `asks: 2`.

A No that stands as a verdict (the gate below) also adds a flagged
note to the case in the smoke-notes store, authored "VL review" so
it is distinct from a person's flags and from agents', carrying the
answers and the explanation. It lands in the same triage flow as a
person's flag and leaves the same way. One flag per standing failed
review: re-reviewing the same run adds no second note.

Mesh cases carry the discipline in its first form, and that form is
the point of issue #791: a mesh review's No is a *suspicion*, not a flag. The
recorded mesh readings (#709/#718) show the reviewer manufacturing
defect claims about sound meshes — a detached arm on a one-piece
body, a missing head on a headed one — so between the review record
and the flag path sits corroboration (mesh/corroborate.py): the
fail's explanation is decomposed into claims, each claim is settled
against the judged mesh itself, and a flagged note is written only
when at least one claim is corroborated — authored "Mesh
corroboration", its text the claim plus the measurement that backs
it. A second, deterministic suspicion source runs on every mesh
review, pass or fail: the reference-relative structural profile,
which may author a flag on its own for the gross classes (a declared
part missing or duplicated, a gross occupancy break) — the cleanly
missing head neither the machine gates nor a silent reviewer can be
trusted to catch. Every suspicion, corroborated or not, is recorded
on the review record with its measurements: the unverified ones are
the audit trail and the reviewer-reliability evidence (presented in
the queue by #800), and a machine-failed case gains no flag from
corroboration — its fail already stands on the machine verdict.

The other judges' measured properties are replaced, not arbitrated
(issue #1236 built the court; issue #2357 gives its settlements
standing). Between the review record and the flag, smoke/arbitrate.py
settles a failed review's measurable claims against the measurements
standing in the case's own entry — the guide overlap a redraw was
judged on, the noise a denoise was judged on, the seam score, the
mask's coverage and placement, the figure read, the picture judge's
blank/flat/colour gates — each at the judge's own lines. For those
properties the measure is the recorded verdict: every review record
carries the entry's measured verdicts per property, and a claim the
measure disposes of — refuted by it, or corroborated where the
machine judge already failed the case at the same lines — carries
no verdict weight.

What no measure settles is gated, under the mesh discipline (issue
#2356): the flag derives from the settlement, and it stands only
when at least one arbitrable claim settles corroborated and stands
undisposed — the measure backing the claim on an entry the machine
judge passed, where no machine verdict already carries the fail.
What no measure settles — the residue (the content axes, quality,
detail beyond the measured reads) — and a claim the entry carries
no reading for record on the review record as unsettled, labelled
with their outcomes and reasons, and move no state: no flag, no
verdict. The two rules are one, by the Author's ruling of
2026-12-17 ("measures where they settle, no flag on unsettleable
residue"), which composes issues #2356 and #2357 and reverses
issue #2357's first-landed sentence that a flag could stand on
the residue. Every claim, settled or not, rides on the review
record with its measurements — the unsettled ones are the audit
trail, as a mesh review's uncorroborated suspicions are — and a
flag that does stand carries the settled claims' measurements
beside them. The flag text stands — replacement and the gate
change a flag's standing, never its words — because the reviewer's
prose is also the audit trail of what the reviewer said, and a
person settling the flag reads both the claim and the number
against it.

The envelope is certified before any of that: the review prompt
must carry the run's recorded prompt whole (issue #1236, the
ledger's entry-37 leg). A review assembled on a truncated ask
would judge a different ask than the run was given — the recorded
flags called elements extraneous that the prompt's own closing
sentence asked for — so review_entry checks the assembled prompt
against the prompt on record before asking, and a shortfall is an
envelope defect: the review records as one that could not run,
naming the defect, and the case stays owed. A review that does
judge a run that sent a prompt carries `prompt_whole` on its
record.

Scheduling treats reviews as the lowest-priority owed work: a case is
review-owed when its freshest run is fresh, judged, has its prompt on
record, kept the result its judge produced (a picture, a mesh, a
video, a sound), and carries no review of that run.
The programmatic picture operations are not generation results — their
checkers judge exactly — and are skipped as plainly as ever.
In the watch, generation is worked through first and reviews only run
when nothing is owed there; a manual `dd smoke` reviews what it just
generated, and `dd smoke --review` runs only this step.

The shipped review workflow takes one picture per ask, so the step
composes a run's results and references into one numbered sheet —
the model sees everything at once, and the prompt's attachment
numbers are the sheet's panel numbers, results first. The one
exception is the animation family (issue #877): the animate case's
per-facing strips and the sheet case's packed sheet are wide, short
pictures, and the grid composition fitted each strip into a square
cell at a quarter of its width, captioned only "RESULT" — the
reviewer was shown frames too small to judge and never told which
strip was which facing. Those panels are stacked at their native
width instead, each under a caption naming what it is, with the
frames numbered beneath a strip whose frames are square cells; and
their prompt slot says what actually produced the result (a Blender
render, a packing — no prompt was sent and no model ran), where the
no-prompt stand-in spoke of a workflow fed reference media.

Results that are not pictures reach the model as pictures made of
them (the smoke media module): a mesh as clay renders from five sides, a
video as frames sampled by difference across the clip, a sound as a
drawing of itself — waveform over spectrogram. Each medium's
scenario says what the sheet shows and what success looks like in
it, and each case's notProven carries the limit in plain words: the
clay shows shape, not surface; sampled frames span the movement
without showing the motion between them; the drawn sound shows
gross faults — silence, clipping, a stub — and cannot say whether
the sound matches what was asked, because the model cannot listen.
"""
from __future__ import annotations

import math
import re
import shutil
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from depthdriver import shipcatalog as catalog
from depthdriver.drivers import proportion, turnaround
from depthdriver.mesh import corroborate as corroborate_mod

from . import arbitrate as arbitrate_mod
from . import artifacts as artifacts_mod
from . import cases as cases_mod
from . import fixtures as fixtures_mod
from . import ledger as ledger_mod
from . import media as media_mod
from . import notes as notes_mod
from . import verdicts as verdicts_mod

# The author the review step's flags carry in the notes store: not the
# person, not an agent — the model that reviewed the result.
AUTHOR = "VL review"

# The author a corroborated mesh flag carries: not the model — the
# measurement step that settled its claim against the mesh itself.
CORROBORATION_AUTHOR = "Mesh corroboration"

QUESTIONS = ("Did the test successfully perform the requested work?",
             "Does the result look correct — does it show what the scenario and the prompt asked for?",
             "Is the image clear of generation artifacts — distorted or melted shapes, extra or missing parts, garbled text, or visible seams?")
# The mesh judge's questions: the same first two, and a third whose
# catalogue carries only what a clay sheet can be charged with.
# "Extra or missing parts" is the part inventory's own ground on the
# mesh path — completeness is the second question's standard there —
# so charging it again in the third question drew a second No for
# one defect (issue #2047). "Garbled text" can only fault the review
# sheet's own captions and number badges: a clay result carries no
# text of its own, so the charge asks about the apparatus, not the
# result (issue #2048).
QUESTIONS_MESH = (QUESTIONS[0], QUESTIONS[1],
                  "Is the image clear of generation artifacts — distorted or melted shapes, or visible seams?")
ANSWER_KEYS = ("performed", "looks_correct", "clear")
OUTCOMES = ("pass", "fail", "unparseable")

# The review path's own version: the prompt, the reply contract, the
# parse, and the validations that decide what a reply means, taken
# together. Every review record carries the version that judged it
# (the record's "contract"), and a fix to any of that machinery bumps
# the number. The bump is the signal a failed-to-judge record waits
# for (issue #812): a review that could not judge — an unparseable
# reply, a hollow pass — settles a case's owedness only while the
# contract that failed is still the current one; once the contract
# moves, the case is owed a review the new path can judge. Genuine
# verdicts (pass, fail) are untouched by the version: they judged,
# and a new contract does not un-judge them. Records written before
# the version existed carry no "contract" and read as version 0 —
# older than any current contract, which is the truth.
# Version 2 (issue #877): the animation cases' asks changed (native-
# width labelled strips, an honest prompt slot) and the flag text's
# shape changed (evidence first, the answers compact) — a review
# that failed to judge under version 1 is owed a fresh ask.
# Version 3 (issue #923): the hollow-pass validation covers the
# video and audio review passes as well as the stills — a media
# review that failed to judge under version 2 is owed a fresh ask
# under the validated path. Mesh reviews are untouched: their path
# is still #791's, and their records move only when that lands.
# Version 4 (issue #1886): the template's prose was edited under the
# Author's ruling that her words are a baseline, not a lock — the
# third question asks about generation artifacts instead of any
# error or model failure (it overlapped the correctness question,
# so one defect drew an explanation per No it caused), the second
# question names its standard, and the explanation asks for each
# distinct defect once. The reply contract's shape is unchanged —
# a review that failed to judge under version 3 is owed a fresh ask.
# Version 5 (issues #2008–#2012, the mesh prompt-assembly floors):
# a mesh review's prompt carries the part-inventory charge below
# (the second question's standard for mesh cases, an instruction
# to enumerate rather than another prose adjective); the clay
# note states the positive test for a missing part and the views'
# shared framing; the clay panel set gains the right-side view and
# is drawn in one shared frame; and corroboration's occupancy-break
# leg runs on the workflow mesh cases that declare no structure.
# A mesh review that failed to judge under version 4 is owed a
# fresh ask under the new words and panels.
# Version 6 (issues #2045–#2048, the shared mesh-prompt defects
# the logical-prompting read found in every mesh prompt): the
# inventory charge counts each part kind against the reference
# figure's own count instead of demanding every part "exactly
# once" — a rule that read literally failed every sound body,
# whose ears, arms, hands, legs and feet are present twice — and
# its part list is corroborate.PARTS whole, calves included,
# where a hand-kept list had omitted the one settleable part no
# charge named. The charge is assembled per case from the same
# declared-parts derivation the corroboration path settles
# against, so it names which parts a check settles for this case
# and which rest on the reviewer's count alone, instead of one
# fixed text pretending a uniform enforcement no family has; and
# it no longer declares the second question answered by the
# inventory alone — the scenario's form-and-proportions leg
# stands beside the completeness leg the inventory settles. A
# mesh review's third question also drops two catalogue items
# the mesh path cannot charge: "extra or missing parts", which
# is the inventory's own ground there and drew a second No for
# one defect, and "garbled text", which on a clay sheet can only
# fault the sheet's own captions and number badges. A mesh
# review that failed to judge under version 5 is owed a fresh
# ask under the new words.
# Version 7 (issues #2051–#2052, the mesh prompt read's second
# batch): a promptless action run's slot no longer falls to the
# workflow-worded stand-in, which called a body or edit run a
# workflow taking no prompt — _promptless_words names the action
# that ran and what it was fed, the run's recorded inputs. The
# same batch names a body or edit run's setup-made references by
# what they are to the action — the subject's approved picture,
# the built body an edit refined a copy of — instead of the queue
# mechanics that produced them; those words ride in the run's
# recorded inputs rather than in this file. A review that failed
# to judge under version 6 is owed a fresh ask under the new
# words.
# Version 8 (issue #2176): the inventory charge gains a proportion
# leg where declared parts stand with their bands — the charge
# asks the size question its settlement sentence has always
# promised to settle, in the corroboration vocabulary's own size
# words, and a declared part reading clearly off-size becomes a
# charged ground for the second question's No. Until this version
# the charge asked only for a count, so a proportion defect no
# reviewer was asked to name could never be raised, let alone
# settled — the #2042 known-answer aggregate measured it: both
# proportion entries uncaught, the good side clean. A mesh
# review that failed to judge under version 7 is owed a fresh
# ask under the new words.
# Version 9 (issue #2146): a promptless-declared action run's slot
# presents the case's purpose as its charge, in the prompt's
# place — the standing words said the action ran without a
# prompt and what it was fed, but carried no charge, so the case
# read as asking nothing (the Author's flag on action:preview-run:
# "This doesn't ask it to do anything."). A promptless-declared
# case that declares no purpose names that absence as the case's
# defect instead of standing blank. An action that takes a prompt
# keeps the standing words for a run that recorded none. A
# review that failed to judge under version 8 is owed a fresh ask
# under the new words.
# Version 10 (issue #2176): the inventory charge's proportion leg
# is no longer keyed on the declared bands — it is charged
# wherever declared parts stand, in both presentation variants,
# and it names a drastically diminished part as off-size rather
# than absent. The version 8 wording asked the size question
# only where bands stood behind the parts; the #2176 diagnosis
# then measured a subject whose charge never asked (its
# enrolment declared the parts without the bands reaching the
# charge) raising no proportion claim at all — the break
# surfaced misclassified as missing parts — while the bands
# shapes' settlement sentence had promised the asking all
# along. The bands now decide only what the settlement sentence
# may promise, and that sentence names each shape's settlement
# exactly. A mesh review that failed to judge under version 9
# is owed a fresh ask under the new words.
# Version 11 (issue #2340): a mask-judged case's assembled prompt
# carries the mask charge — what a segmentation result is (the
# named part's region, filled white on a black ground, in the
# input picture's own frame) and what correct means for one (the
# white region covering that region exactly, however plain it
# looks). Until this version the prompt carried the scenario's
# coverage sentence and nothing about the form a mask takes, so
# a reviewer could judge a correct mask as a wrong picture: the
# corpus v2 pilot's sam3-segment readings faulted a white disc
# for not being the head it covered, on a case whose own
# placement measurements read exact. A review that failed to
# judge under version 10 is owed a fresh ask under the new words.
# Version 12 (issue #2340): the mask charge's form, its content
# unchanged. The version-11 charge cured the manufacture it was
# written against — the mask-charge pilot's G1 readings found no
# defects to report — but the reply's form collapsed on exactly
# the charged case: all three readings unparseable, their
# surviving fragment the prompt's own words echoed ahead of the
# no-defects sentence. The charge as written carried a
# verdict-shaped sentence — a complete judgement in declarative
# form, quotable whole — and the reply quoted the prompt instead
# of judging. The charge now carries the same definition with no
# verdict-shaped sentence in it: no sentence of the charge itself
# pronounces a result correct. The exactness standard stands
# where it always stood, in the case's own scenario. A review
# that failed to judge under version 11 is owed a fresh ask
# under the new words.
# Version 13 (issue #2340): the reply contract's closing form.
# The quoted Final Answer line carried the ordering instruction
# as a tail inside the form — "— your three answers, in the
# order the questions were asked" — and a reply in the form
# copied the line whole, so the contract's own words landed at
# the head of the parsed explanation, where the hollow check
# reads a run of the prompt's fixed words as the ask talking and
# voids the pass. The all-Yes reply's shape stood governed only
# by a prohibition ("do not explain a Yes"), and the reviewer
# closed with a no-defects sentence instead — speech the hollow
# check holds to account on its second leg, naming nothing the
# picture was asked to show. Either utterance voided a sound
# pass: the charge-form pilot failed on parse (6/9) on exactly
# this shape, and the standing store carries fourteen
# hollow-unparseable reviews with the same closing block, on
# cases with no charge at all. The closing block now prescribes
# the all-Yes reply's whole shape, as it already prescribed the
# answer line's: the ordering instruction stands outside the
# quoted form, the quoted line carries no tail, and when all
# three answers are Yes the Final Answer line is the whole
# reply — the silence the contract always asked for, stated as
# the reply's shape instead of as a prohibition. The parse side
# is unchanged: the tail-drop and the hollow check stand as they
# were, their teeth kept for replies the prompt no longer
# manufactures. A review that failed to judge under version 12
# is owed a fresh ask under the new words.
CONTRACT_VERSION = 13

# The review prompt. The scenario and the verbatim prompt are filled
# per case; the reference section appears only when the run was given
# reference media. The questions began as the Author's own words;
# her ruling on issue #1886 made them a working baseline rather than
# a lock, and they were edited there so the three answers do not
# overlap — the third question asks about generation artifacts, not
# any error whatever, so one defect no longer draws an explanation
# for every question it fails. The closing lines are the reply
# contract (issue #559): without one the model
# deliberated at length — reciting the scenario, the prompt and each
# question on the way to its verdict — and the parser stored that
# recitation as the flag's explanation, burying the actual defect.
# The contract asks for the labelled final answer first, then a short
# defect-first explanation per No, and /no_think, the same mark the
# production review driver appends to its asks.
TEMPLATE = "\n".join([
    "The attached image(s) is the result of a structured content generation test in which we were testing the following scenario:",
    "{scenario}",
    "",
    "The following prompt was sent to the model:",
    "{prompt}",
    "{references}",
    "Your job is to review the test results and answer the following Yes/No questions:",
    "{questions}",
    "",
    "If you answered No to any of those questions, include an explanation of why you answered No — name each distinct defect once, even when it is the reason for more than one No.",
    "",
    "Reply in exactly this form — your three answers, in the order the questions were asked:",
    "Final Answer: <Yes or No>, <Yes or No>, <Yes or No>.",
    "If all three answers are Yes, that line is the whole reply: nothing follows it.",
    "Then, for each question you answered No, one or two sentences naming the specific defect, where it appears (the panel number, or the region of the sheet), and what was expected instead. Name each distinct defect once, even when it answers No to more than one question.",
    "Do not restate the scenario, the prompt, or the questions.",
    "/no_think",
])

# What fills the prompt slot for a run that sent no text prompt (a
# denoise workflow takes none): the honest fact, in the prompt's place.
NO_PROMPT = ("No text prompt was sent for this run — the workflow takes no prompt. "
             "It was fed the attached reference media and its saved settings.")

# ---- the mask charge (issue #2340) ------------------------------------------------
#
# The scenario for a mask-judged case names the standard in coverage
# words — a mask covering exactly the named part, and nothing else —
# but nothing in the assembled prompt says what a mask rendering IS:
# a white region on a black ground, in the input picture's own frame,
# the named part's region filled. A reviewer left to guess the form
# judges the mask as a picture of the part, and a correct mask fails
# for not resembling what it covers: the corpus v2 pilot's
# sam3-segment readings (issue #2340) faulted a white disc for not
# being the head of the figure — "a completely different shape",
# "does not align with the head's position or form" — on a case
# whose own placement measurements read exact (head_iou 1.0,
# containment 1.0, head coverage 1.0). So a mask-judged case's
# assembled prompt carries this charge after the scenario
# (assemble_prompt), the same place the mesh judge's inventory
# charge rides: the form stated, and the standard the questions
# judge the mask against. The charge names no case and no part —
# it is the mask judge's standing words, as the inventory charge is
# the mesh judge's.
#
# The charge's own form is deliberate (issue #2340, contract 12):
# it defines and it instructs, and it delivers no verdict — no
# sentence of it pronounces a result correct. The version-11
# wording carried such a sentence ("A mask that covers that
# region exactly is a correct result…"), and the pilot that cured
# the manufacture failed on parse on exactly the charged case:
# the reply echoed the prompt's words instead of answering in
# form. What the verdict-shaped sentence carried that was
# definition — a mask carries nothing of the part's appearance,
# and a round part's mask is a plain disc — stands in the
# definition, where it describes the form instead of judging it.

_MASK_CHARGE = ("This case's result is a segmentation mask: a white region on a "
                "black ground, drawn in the same frame as the picture it was cut "
                "from. The white region is the named part's region, filled — a "
                "mask does not depict the part; it covers the part's place in "
                "the picture, and it carries nothing of the part's appearance: "
                "a round part's mask is a plain disc. Judge the white region "
                "against the named part's region in the reference picture: its "
                "place, its size and its shape.")

# ---- the mesh part inventory (issue #2008; rebuilt by #2045–#2046) ------------------
#
# The three questions never asked the reviewer to count parts:
# completeness rode on the scenario's prose and one item in the third
# question's artifact catalogue, so a reviewer could answer all three
# Yes without ever looking for a head — and on the #718 record one
# did, four times out of four, over a body with its head removed. For
# a mesh-judged case the assembled prompt therefore carries this
# charge after the scenario (assemble_prompt): the part inventory
# the second question's completeness leg names, as an instruction to
# enumerate.
#
# The charge is built from the one definition both sides read. Its
# part list is the corroboration vocabulary itself
# (mesh/corroborate.py's PARTS — every part a settling check can
# name, in that vocabulary's own order), so a part the court can
# settle cannot stand uncharged: the first wording's hand-kept list
# omitted the calf, which every action case declares and the checks
# settle, while charging six parts those same cases settle never
# (#2046). Its counting rule is the checks' own, reference-relative:
# a part kind is missing when the reference shows it and no panel of
# the body does, and duplicated when the body carries more copies
# than the reference shows — the comparison check_missing_part and
# check_duplicated_part settle. The first wording demanded each part
# "present on the body exactly once", which read literally fails
# every sound body — ears, arms, hands, legs and feet are present
# twice on a correct one — while the clay note in the same prompt
# teaches that appearing more than once is not duplication (#2045).
# And the charge is assembled per case from the same declared-parts
# derivation the corroboration path settles against
# (_mesh_expectations): it names the parts this case declares — the
# ones a check settles — and says plainly that the rest rest on the
# reviewer's count, instead of one fixed text pretending a uniform
# enforcement no family has (#2046).

# The parts a body plan may simply not have: the reference figure
# decides whether they are charged at all. Every other part in the
# vocabulary is charged unconditionally.
_INVENTORY_WHERE_SHOWN = tuple(part for part in corroborate_mod.PARTS
                               if part in ("wing", "tail"))
_INVENTORY_PARTS = tuple(part for part in corroborate_mod.PARTS
                         if part not in _INVENTORY_WHERE_SHOWN)


def _part_plural(part: str) -> str:
    words = corroborate_mod.PARTS[part]["words"]
    return words[1] if len(words) > 1 else words[0] + "s"


def _listing(parts: list[str]) -> str:
    if len(parts) == 1:
        return parts[0]
    return ", ".join(parts[:-1]) + f" and {parts[-1]}"


def _proportion_leg(named: str, *, reference: bool) -> str:
    """The proportion leg of the inventory charge (issue #2176): the
    instruction that asks the size question. It is charged wherever
    declared parts stand — with or without declared bands — in the
    court's own size vocabulary (corroborate's _SIZE_HIGH /
    _SIZE_LOW), so a defect named in the instructed form classifies
    to the proportion claim that settles it. The first wording
    charged it only where bands stood, keying the asking on the
    settlement's strongest instrument; the #2176 diagnosis then
    measured a subject whose charge never asked — its enrolment
    declared the parts without the bands reaching the charge —
    and the break surfaced misclassified as missing parts, the
    proportion claim never raised at all. The asking is therefore
    not keyed on the bands: what the bands change is only what the
    settlement sentence may promise, and that sentence names each
    shape's settlement exactly. "thin" is deliberately not
    instructed: it names the thinness class, a different claim
    with its own check, and the charge keeps the two vocabularies
    separate. With a reference the comparison's term is the
    reference figure; without one it is the figure's own frame —
    the gates leg settles a proportion claim against the mesh's
    own declared bands, so the question stands without a
    reference to compare against. A part that is present but
    drastically diminished is named in the size words too: the
    diagnosis's subject had its break read as missing parts
    because a part at a fraction of its size reads as absent
    until the charge says otherwise."""
    if reference:
        terms = "the reference figure"
        frame = ""
    else:
        terms = "the figure's own frame"
        frame = (" — the head against the shoulders and the body it "
                 "sits on, each part against the whole it belongs to")
    return (f" Then compare the size of each declared part against "
            f"{terms}{frame}: {named}. Name any of those parts that "
            f"reads off-size for the figure — too wide, thick, big, "
            f"large, oversized, broad or long, or too narrow, small "
            f"or short — and name the direction it is off in. A "
            f"declared part that reads clearly off-size against "
            f"{terms} makes the answer to the second question No. "
            f"A part that is there but reads drastically diminished "
            f"against {terms} — a fraction of the size it should "
            f"be — is off-size, not absent: name it too narrow, "
            f"small or short rather than missing.")


def _inventory_charge(declared_parts: list[str], *, bands: bool = True,
                      reference: bool = True) -> str:
    """The part-inventory charge: what the reviewer is asked to count,
    and which of its claims the settlement then settles. The charge
    must name the settlement that will actually run (issue #2157):
    `bands` says whether proportion bands stand behind the declared
    parts (without them a proportion claim settles only where a check
    reads the mesh against the reference — the head's width step),
    and `reference` says whether a reference figure is presented at
    all (without one there is nothing to count against, and no check
    reads an absence, so a missing claim can never settle). Wherever
    declared parts stand, the charge also carries the proportion
    leg: the size question asked in the court's vocabulary, so a
    proportion defect is solicited under its own
    class in every enrolment shape — the bands decide only what
    the settlement sentence may promise (the declared bands, a
    reference reading, or a recorded suspicion standing unsettled),
    and that sentence names the shape's settlement exactly (issue
    #2176). The production call passes neither: its cases declare
    their measures with their bands and present a reference, and
    its text is the standing one."""
    listing = _listing([_part_plural(part) for part in _INVENTORY_PARTS])
    extra = " or ".join(_part_plural(part) for part in _INVENTORY_WHERE_SHOWN)
    if not reference:
        text = (f"For this mesh result, the second question's standard has two legs: "
                f"the scenario's — the body is one coherent solid body, its form and "
                f"proportions even and sound — and the part inventory below, which "
                f"informs the completeness leg. This entry enrols no reference "
                f"picture, so there is no reference figure to count against: before "
                f"answering the second question, count the body's parts one kind at "
                f"a time: {listing} — and {extra} where the body itself shows them. "
                f"For each kind, name the count the body shows in your explanation. "
                f"Count copies on the body, not sightings in the panels: a part that "
                f"appears in several panels is one part seen more than once, as the "
                f"note above says, never a duplicate for being seen again. A part "
                f"that no panel of the body shows at all may be missing, and a copy "
                f"beyond the count that part is declared to carry is a duplicate: "
                f"either makes the answer to the second question No.")
        if declared_parts and bands:
            named = _listing([_part_plural(part) for part in declared_parts])
            text += _proportion_leg(named, reference=False)
            text += (f" This entry declares measures for {named}: a proportion "
                     f"claim about those parts is settled against the mesh itself, "
                     f"against the declared bands, and a duplicated claim about them "
                     f"against the count each part is declared to carry. A missing "
                     f"claim about them is not settled — no check reads an absence "
                     f"without the reference figure — so it stands as a recorded "
                     f"suspicion. For the other parts in the list, no check settles a "
                     f"claim of any kind: they stand as recorded suspicions too.")
        elif declared_parts:
            named = _listing([_part_plural(part) for part in declared_parts])
            text += _proportion_leg(named, reference=False)
            text += (f" This entry enrols declared structure for {named}: a "
                     f"duplicated claim about those parts is settled against the "
                     f"count each part is declared to carry. A missing or proportion "
                     f"claim about them is not settled — no check reads an absence "
                     f"without the reference figure, and no measure or reference "
                     f"reading settles a proportion without declared bands — so "
                     f"they stand as recorded suspicions, named in the words above "
                     f"so the record carries them under their own class. For the "
                     f"other parts in the list, no check settles a claim of any kind.")
        else:
            text += (f" This entry declares no part structure, so no check settles "
                     f"a claim about any part in the list: every claim stands as a "
                     f"recorded suspicion.")
        return text
    text = (f"For this mesh result, the second question's standard has two legs: "
            f"the scenario's — the body matches the subject in the reference, the "
            f"same overall form and proportions — and the part inventory below, "
            f"which settles the completeness leg. Before answering the second "
            f"question, count the body's parts against the reference figure, one "
            f"kind at a time: {listing} — and {extra} where the reference figure "
            f"has them. For each kind, the body must carry the count the "
            f"reference figure shows — no fewer and no more: a kind the "
            f"reference shows that no panel of the body shows at all is "
            f"missing, and a copy on the body beyond the reference's count is "
            f"a duplicate. Count copies on the body, not sightings in the "
            f"panels: a part that appears in several panels is one part seen "
            f"more than once, as the note above says, never a duplicate for "
            f"being seen again. A missing or duplicated part makes the answer "
            f"to the second question No.")
    if declared_parts and bands:
        named = _listing([_part_plural(part) for part in declared_parts])
        text += _proportion_leg(named, reference=True)
        text += (f" This case declares measures for {named}: a missing or "
                 f"duplicated claim about those parts is settled against the "
                 f"mesh itself, and their proportions against the declared "
                 f"bands. The case declares no measure for the other parts in "
                 f"the list, so no check settles a claim about them — your "
                 f"count against the reference figure is the only record they "
                 f"get.")
    elif declared_parts:
        named = _listing([_part_plural(part) for part in declared_parts])
        text += _proportion_leg(named, reference=True)
        text += (f" This entry enrols declared structure for {named}: a missing or "
                 f"duplicated claim about those parts is settled against the mesh "
                 f"itself. It enrols no proportion bands for them, so a proportion "
                 f"claim settles only where a check reads the mesh against the "
                 f"reference — the head's width against the reference's step — and "
                 f"otherwise stands as a recorded suspicion the measurements do not "
                 f"settle. The entry enrols no structure for the other parts in the "
                 f"list, so no check settles a claim about them — your count against "
                 f"the reference figure is the only record they get.")
    else:
        text += (f" This case declares no part measures, so no missing or "
                 f"duplicated claim is settled against the mesh itself: your "
                 f"count against the reference figure is the record for every "
                 f"part, and the claims stand as recorded suspicions the "
                 f"measurements do not settle.")
    return text


# ---- what a run made and what it was given -------------------------------------------

def result_images(entry: dict, ledger_file: Path | None = None) -> list[Path]:
    """The kept pictures a run's verdict was based on, in kept order.
    A reference whose file a person removed by hand simply drops out."""
    out: list[Path] = []
    for ref in entry.get("artifacts") or []:
        if ref.get("kind") != "image":
            continue
        path = artifacts_mod.locate(ref, ledger_file)
        if path is not None:
            out.append(path)
    return out


def _role_sentence(role: str) -> str:
    """A recorded input's role ("The test card") as the prompt's words
    for it: lower-cased into the attachment line, with its full stop."""
    words = (role or "reference picture").strip()
    if words[:1].isupper() and not words.startswith(("I ", "A ")):
        words = words[:1].lower() + words[1:]
    return words if words.endswith(".") else words + "."


def _fixture_words(name: str, kind: str | None) -> str:
    """What one fixture was to a run, in plain words — the same words
    the recorded inputs carry, for entries recorded before inputs were
    kept. The fixtures are drawn by code, identically every time, so
    rebuilding them shows what the run was actually sent."""
    if name.startswith("card"):
        return "The test card"
    if name == "guide":
        return "The guide it had to follow"
    if name == "mask":
        return "The mask"
    if name == "grass":
        return "The first material"
    if name == "stone":
        return "The second material"
    if name.startswith("view_"):
        return f"The {name[5:]} view"
    if name == "silhouette":
        return {"video": "The first frame"}.get(kind or "", "The picture it started from")
    return name.replace("_", " ")


def reference_images(case, entry: dict, *, ledger_file: Path | None = None,
                     fixture_paths: dict | None = None) -> list[tuple[Path, str]]:
    """The reference media a run was given, as (file, description) pairs:
    the result pictures come first on the sheet, so these are the
    attachments after them. The run's own recorded inputs win (kept
    copies, each with its role); an entry recorded before inputs were
    kept falls back to the case's fixtures for workflow cases — the
    fixtures are deterministic, so the rebuilt files are what was sent.
    Meshes and other non-pictures are never attached: a picture ask
    cannot show them. Action cases without recorded inputs have no
    reconstructible references and get none."""
    out: list[tuple[Path, str]] = []
    for ref in entry.get("inputs") or []:
        if ref.get("kind") != "image":
            continue
        path = artifacts_mod.locate(ref, ledger_file)
        if path is not None:
            out.append((path, _role_sentence(str(ref.get("role") or ref.get("name") or "reference picture"))))
    if out or case.kind != "workflow" or fixture_paths is None:
        return out
    spec = case.run
    names = list(spec.get("pictures") or [])
    if spec.get("mask"):
        names.append(spec["mask"])
    for name in names:
        path = fixture_paths.get(name)
        if path is not None and Path(path).is_file():
            out.append((Path(path), _role_sentence(_fixture_words(name, spec.get("driver_kind")))))
    return out


# ---- the contact sheet -----------------------------------------------------------------

def _badge_font(size: int):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # an older Pillow: the default font at its own size
        return ImageFont.load_default()


def build_sheet(panels: list[Path], out: Path, *, cell: int = 512,
                captions: list[str] | None = None) -> Path:
    """Compose the panels into one numbered sheet: results first, then
    references, in the order given — panel numbers are the prompt's
    attachment numbers. Each picture is flattened onto white (a guide's
    transparency must read the way a person would see it) and fitted
    into its cell; the number sits in a dark badge at its corner, and a
    caption band under each panel says what the panel IS — RESULT, or
    REFERENCE and what of. The captions are load-bearing, not decoration:
    without them a reviewing model can mistake the reference card for
    the result and judge the wrong picture (seen live: an edit case's
    review described the card it was given as the run's output)."""
    flats: list[Image.Image] = []
    for panel in panels:
        with Image.open(panel) as im:
            rgba = im.convert("RGBA")
        flat = Image.alpha_composite(Image.new("RGBA", rgba.size, (255, 255, 255, 255)), rgba).convert("RGB")
        flat.thumbnail((cell, cell))
        flats.append(flat)
    count = len(flats)
    cols = math.ceil(math.sqrt(count))
    rows = math.ceil(count / cols)
    band = 40 if captions else 0
    sheet = Image.new("RGB", (cols * cell, rows * (cell + band)), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    font = _badge_font(26)
    caption_font = _badge_font(22)
    for i, flat in enumerate(flats):
        x0, y0 = (i % cols) * cell, (i // cols) * (cell + band)
        sheet.paste(flat, (x0 + (cell - flat.width) // 2, y0 + (cell - flat.height) // 2))
        label = str(i + 1)
        width = 30 + 14 * len(label)
        draw.rounded_rectangle([x0 + 10, y0 + 10, x0 + width, y0 + 52], radius=8, fill=(20, 20, 20))
        draw.text((x0 + 10 + width / 2, y0 + 31), label, fill=(255, 255, 255), font=font, anchor="mm")
        if captions:
            draw.text((x0 + cell / 2, y0 + cell + band / 2), f"{label} · {captions[i]}",
                      fill=(20, 20, 20), font=caption_font, anchor="mm")
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out


# ---- the animation family's sheet: wide strips, stacked whole ---------------------------

def _strip_facing(path: Path) -> str | None:
    """The facing a kept per-facing strip shows, from its file name
    (<facing>-sheet.png, the animate driver's naming), in display
    words ("down-left"); None when the file is not one."""
    stem = path.stem
    if not stem.endswith("-sheet"):
        return None
    token = stem[: -len("-sheet")]
    if token not in turnaround.FACINGS:
        return None
    return token.replace("_", "-")


def _panel_words(path: Path, *, result: bool, desc: str = "") -> str:
    """What one animation-family panel IS, in plain words — the words
    its caption carries and the prompt's panel list speaks. A facing
    strip names its facing; the sheet action's packed sheet
    (<subject>-sheet-<clip>.png) names its clip; anything else falls
    back to the recorded reference description, or to "the result"."""
    facing = _strip_facing(path)
    if facing is not None:
        words = f"the {facing} facing's strip of frames, in order left to right"
        return words if result else f"{words}, from the setup animate run"
    if "-sheet-" in path.stem:
        clip = path.stem.rsplit("-sheet-", 1)[1]
        return f"the packed sheet of the '{clip}' clip's frames, in order left to right"
    if result:
        return "the result"
    return desc.rstrip(".") or "a reference"


def _result_caption(path: Path) -> str:
    """A picture result's caption on its review sheet: the plain
    RESULT for most, and for the animation family's strips and packed
    sheet the words that say which one it is — an unlabelled strip
    cannot be judged per facing, and a defect in it cannot be named."""
    if _strip_facing(path) is not None or "-sheet-" in path.stem:
        return f"RESULT — {_panel_words(path, result=True)}"
    return "RESULT"


# The widest a strip panel is shown at: the strips and sheets the
# animation family makes are a game canvas per frame (1024 wide at
# the starter canvas), so the cap binds only a much larger canvas,
# and even then a frame stays wide enough to read.
_STRIP_CAP = 1600


def build_strip_sheet(panels: list[Path], out: Path, *, captions: list[str] | None = None) -> Path:
    """Compose wide, short panels — the animate case's per-facing
    strips, the sheet case's packed sheet and the strips it was
    packed from — into one sheet by stacking them at their native
    width, one above another (issue #877). The grid composition
    (build_sheet) fits every panel into a square cell: a 1024×128
    strip landed at 512×64, its frames at a quarter of the size the
    run produced, too small to judge a walk. Here each panel keeps
    its size (past the cap, it shrinks to the cap), carries the same
    number badge and caption band the grid sheet gives, and — when
    the panel is a single row of square frames, as a strip or a
    packed sheet is — its frames are numbered beneath it, so a
    defect can be named by facing and frame, not just felt."""
    flats: list[Image.Image] = []
    for panel in panels:
        with Image.open(panel) as im:
            rgba = im.convert("RGBA")
        flat = Image.alpha_composite(Image.new("RGBA", rgba.size, (255, 255, 255, 255)), rgba).convert("RGB")
        if flat.width > _STRIP_CAP:
            flat.thumbnail((_STRIP_CAP, flat.height))
        flats.append(flat)
    width = max(f.width for f in flats)
    band = 40 if captions else 0
    numrow = 30
    blocks: list[tuple[Image.Image, int]] = []
    height = 0
    for flat in flats:
        frames = flat.width // flat.height if flat.height else 0
        numbered = flat.height >= 40 and flat.width % flat.height == 0 and 2 <= frames <= 24
        block = flat.height + (numrow if numbered else 0) + band
        blocks.append((flat, frames if numbered else 0))
        height += block
    sheet = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    font = _badge_font(26)
    caption_font = _badge_font(22)
    number_font = _badge_font(20)
    y = 0
    for i, (flat, frames) in enumerate(blocks):
        x0 = (width - flat.width) // 2
        sheet.paste(flat, (x0, y))
        label = str(i + 1)
        badge_w = 30 + 14 * len(label)
        draw.rounded_rectangle([x0 + 10, y + 10, x0 + badge_w, y + 52], radius=8, fill=(20, 20, 20))
        draw.text((x0 + 10 + badge_w / 2, y + 31), label, fill=(255, 255, 255), font=font, anchor="mm")
        y += flat.height
        if frames:
            cell = flat.width // frames
            for n in range(frames):
                draw.text((x0 + cell * n + cell / 2, y + numrow / 2), str(n + 1),
                          fill=(90, 90, 90), font=number_font, anchor="mm")
            y += numrow
        if captions:
            draw.text((width / 2, y + band / 2), f"{label} · {captions[i]}",
                      fill=(20, 20, 20), font=caption_font, anchor="mm")
            y += band
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out


# ---- the prompt -------------------------------------------------------------------------

def _declared_promptless(action: str) -> bool:
    """Whether the action's declared shape is promptless: its catalog
    declaration carries `prompt: false` — the action takes no text
    prompt by design, as distinct from an action that takes one whose
    run happened to record none."""
    spec = catalog.actions().get(action) or {}
    return spec.get("prompt") is False


def _promptless_words(case, entry: dict, panel_words: list[str]) -> str | None:
    """What fills the prompt slot for an action case that sent no
    text prompt. For the animation cases (issue #877) no generation
    model ran, so the slot says what DID produce the result — the
    recorded action and its clip, and which panel is which — instead
    of the no-prompt stand-in, which speaks of a workflow taking no
    prompt and of reference media these runs never had (the animate
    run is fed nothing at all). For every other action (issue
    #2052) the stand-in's words misdescribe the run in the same way
    — a body or edit run is not a workflow run — so the slot names
    the action that ran and what it was fed, the run's recorded
    inputs, in the same honest shape. An action whose declared
    shape is promptless (issue #2146) carries its charge in the
    slot instead: the case's purpose, presented as the charge in
    the prompt's place — the words that said only that the action
    ran without a prompt left the case reading as asking nothing,
    which was the Author's flag on action:preview-run. A
    promptless-declared case that declares no purpose names that
    absence as the case's defect, never a blank slot. Returns None
    for non-action cases, which keep the stand-in: for a workflow
    it is the truth."""
    if case.kind != "action":
        return None
    request = entry.get("request") or {}
    action = request.get("action") or (case.run or {}).get("action")
    if action not in ("animate", "sheet"):
        if not action:
            return None
        fed = any((ref.get("kind") in (None, "image"))
                  for ref in entry.get("inputs") or [])
        if fed:
            worked = ("It was fed the attached reference media "
                      "and its saved settings.")
        else:
            worked = ("It was fed no reference media — it worked "
                      "from its subject and its saved settings.")
        if _declared_promptless(action):
            purpose = (case.purpose or "").strip()
            if purpose:
                return (f"No text prompt was sent for this run — the {action} "
                        f"action takes no prompt, by its declared shape. The "
                        f"charge in the prompt's place is the case's purpose: "
                        f"{purpose} {worked}")
            return (f"No text prompt was sent for this run — the {action} "
                    f"action takes no prompt, by its declared shape, and the "
                    f"case declares no purpose to stand in the prompt's place: "
                    f"nothing states what this run was for, and that absence "
                    f"is a defect in the case, not a charge a review can "
                    f"judge against. {worked}")
        return (f"No text prompt was sent for this run — the {action} "
                f"action ran without one. {worked}")
    if action == "animate":
        clip = (request.get("args") or {}).get("clip") or "the clip"
        head = (f"No text prompt was sent for this run — the animate action takes no prompt, "
                f"and no model was fed reference media. Blender rendered the '{clip}' clip "
                f"of the block mannequin: one strip of frames per facing, finished to the "
                f"game canvas, each strip's frames in order left to right and numbered "
                f"beneath the strip in the attached picture.")
    else:
        clip = None
        for setup in request.get("setups") or []:
            if setup.get("action") == "animate":
                clip = (setup.get("args") or {}).get("clip")
        if not clip:
            for setup in case.run.get("setup") or []:
                if setup.get("run") == "animate":
                    clip = (setup.get("args") or {}).get("clip")
        clip = clip or "the approved clip"
        head = (f"No text prompt was sent for this run — the sheet action takes no prompt, "
                f"and no model ran. It packed the frames of the approved '{clip}' clip — "
                f"the down facing's frames, rendered by the setup animate run — into one "
                f"sheet for the game, in order; the packed sheet's frames are numbered "
                f"beneath it in the attached picture.")
    panels = " ".join(f"Panel {i + 1} is {words}." for i, words in enumerate(panel_words))
    return f"{head} {panels}".strip()


def assemble_prompt(case, entry: dict, references: list[tuple[Path, str]],
                    *, result_count: int, panel_words: list[str] | None = None,
                    declared_parts: list[str] | None = None,
                    declared_bands: bool | None = None,
                    reference_present: bool | None = None) -> str:
    """The review template, filled for one run: the case's scenario, the
    run's recorded prompt verbatim, and — only when the run was given
    reference media — the section naming each reference attachment.
    A mesh-judged case's scenario slot carries the part-inventory
    charge after the scenario (issue #2008): the completeness leg of
    the standard the second question judges the body against, stated
    as an enumeration, assembled from the parts this case declares
    (issues #2045–#2046); and its third question is the mesh set
    (QUESTIONS_MESH), whose catalogue omits the two items the mesh
    path cannot charge (issues #2047–#2048).
    A mask-judged case's scenario slot carries the mask charge after
    the scenario (issue #2340): what a segmentation result is — the
    named part's region, filled white on a black ground, in the
    input picture's own frame — and what correct means for one, the
    standard the questions judge the mask against.
    The three charge overrides exist for a presenter whose settlement
    runs on a declaration other than the case's own — the mesh set
    (tools/meshset) settles each entry on the enrolment's declared
    parts and bands and presents the enrolment's references, so its
    charge must name the enrolment's facts or it promises a
    settlement the reading does not run (issue #2157). Production
    passes none of them: the charge derives from the case and a
    reference is presented, exactly as before."""
    scenario = case.scenario or cases_mod.GENERIC_SCENARIO
    if case.judge == "mesh":
        case_gates, case_declared = _mesh_expectations(case)
        declared = case_declared if declared_parts is None else declared_parts
        bands = (case_gates is not None) if declared_bands is None else declared_bands
        reference = True if reference_present is None else reference_present
        scenario = scenario + "\n\n" + _inventory_charge(
            declared, bands=bands, reference=reference)
    if case.judge == "mask":
        scenario = scenario + "\n\n" + _MASK_CHARGE
    prompt = ((entry.get("request") or {}).get("prompt")
              or _promptless_words(case, entry, panel_words or [])
              or NO_PROMPT)
    section = ""
    if references and not panel_words:
        # A case whose prompt already names every panel (the
        # animation family, above) gets no second naming here: the
        # section would repeat the panel list in vaguer words — for
        # the sheet case, the same recorded role eight times over.
        lines = [f"Attachment {result_count + i + 1}: {desc} (a reference, not a result)"
                 for i, (_path, desc) in enumerate(references)]
        section = ("\nThe additional attached media is what was sent to the model for reference:\n"
                   + "\n".join(lines) + "\n")
    questions = QUESTIONS_MESH if case.judge == "mesh" else QUESTIONS
    return TEMPLATE.format(scenario=scenario, prompt=prompt, references=section,
                           questions="\n".join(questions))


# ---- the envelope: the prompt, whole --------------------------------------------------------

class EnvelopeDefect(ValueError):
    """The assembled review prompt does not carry the run's recorded
    prompt whole: the review would judge a different ask than the
    run was given. Raised by review_entry before any ask; the phase
    records it as a review that could not run (record_review_error),
    so the case stays owed and no verdict stands on the truncated
    ask (issue #1236)."""


def envelope_problems(case, entry: dict, prompt_text: str) -> list[str]:
    """The assembled review prompt against the prompt on record: the
    run's prompt must appear in the envelope whole, verbatim — the
    template carries it in its own slot, and anything that cuts it
    (a template change, a slot filled from a shortened record) makes
    the review a judgement of a different ask than the run was
    given. A run that sent no prompt has nothing to carry: the
    stand-in text is the honest fill, and the check passes."""
    sent = (entry.get("request") or {}).get("prompt")
    if not sent:
        return []
    if sent in prompt_text:
        return []
    return [f"the review envelope does not carry the run's prompt whole: the prompt on "
            f"record is {len(sent)} characters and does not appear complete in the "
            f"{len(prompt_text)}-character review prompt — a verdict reached on a "
            f"truncated ask is an envelope defect, not a judgement of this run"]


# ---- the reply ----------------------------------------------------------------------------

_LINE_ANSWER = re.compile(r"^\s*(?:\d+\s*[.)]\s*|[-*•]\s*)?\**\s*(yes|no)\b", re.IGNORECASE)
_ANY_ANSWER = re.compile(r"\b(yes|no)\b", re.IGNORECASE)
_FINAL_LABEL = re.compile(r"\bfinal\s+answers?\b", re.IGNORECASE)


# The reply contract's own tail: the words the Final Answer line
# carries after the third answer. A reply in the contract's shape
# echoes the line whole, and the parse takes the explanation from
# what follows the answers — so the tail landed at the head of the
# recorded explanation, the review's own boilerplate standing where
# the model's observations should lead (issue #1693: explanations
# on current reviews open with "your three answers, in the order
# the questions were asked."). It is the contract's words, never an
# observation, so the record drops it from the explanation's head.
_CONTRACT_TAIL = "your three answers, in the order the questions were asked"


def _drop_contract_tail(explanation: str) -> str:
    """An explanation with the reply contract's echoed tail removed
    from its head, when that is how it opens. Only the head is
    touched: the words anywhere else are the model's own."""
    text = (explanation or "").strip()
    if text.lower().startswith(_CONTRACT_TAIL):
        text = text[len(_CONTRACT_TAIL):].lstrip("—–-:.) ").strip()
    return text


def _final_answer(text: str) -> tuple[list[bool] | None, int, int] | None:
    """The reply's own final-answer statement: (answers, start, end),
    where start/end span the statement in the text. A reasoning reply
    deliberates in prose — using Yes and No as ordinary words as it
    goes — and then states its verdict under a 'Final Answer' label;
    that statement is the verdict, wherever the deliberation wandered.
    The LAST label wins: it is the conclusion the reply ends on. The
    answers are the first three Yes/No words after the label, taken
    from its own line and, when that line runs short, the lines right
    after it — never past a line carrying no answer, so the scan
    cannot wander into later prose. Returns None when the reply labels
    no final answer at all, and (None, start, end) when it labels one
    that does not carry three readable answers."""
    matches = list(_FINAL_LABEL.finditer(text))
    if not matches:
        return None
    match = matches[-1]
    found: list[bool] = []
    end = match.end()
    offset = match.end()
    for i, line in enumerate(text[match.end():].splitlines(keepends=True)):
        tokens = [(m.end(), m.group(1).lower() == "yes") for m in _ANY_ANSWER.finditer(line)]
        if not tokens:
            if found or i > 0:
                break
            offset += len(line)
            continue
        for token_end, value in tokens:
            found.append(value)
            end = offset + token_end
            if len(found) == 3:
                break
        if len(found) == 3:
            break
        offset += len(line)
    if len(found) < 3:
        return None, match.start(), end
    return found, match.start(), end


def parse_reply(text: str | None) -> tuple[dict | None, str]:
    """A VL reply as (answers, explanation). A reply that states a
    final answer is read by it: the labelled statement is
    authoritative, and a labelled statement that does not carry three
    readable answers is a failure to judge — the parser does not fall
    back to guessing from the deliberation prose, whose Yes/No words
    are ordinary words, not answers (a review was recorded No on
    exactly that guess while its own final answer read Yes, Yes,
    Yes). Without a final-answer statement, the answers are the first
    three Yes/No answers in the reply, in the questions' order —
    taken from answer-shaped lines first (a numbered or bulleted
    Yes/No, or a line starting with one), and only then from bare
    Yes/No words in the text, because an explanation can contain the
    words too. The explanation is what follows the third answer (for
    a final-answer statement: only what follows the statement, where
    the reply contract puts a No's reasons — the deliberation before
    the label is not harvested; an old-shape reply that explains only
    in its earlier prose falls back to that prose, and a No with
    nothing else anywhere stands on the whole reply). Fewer than
    three answers is (None, the reply): the review failed to judge,
    which the caller records as its own state."""
    text = (text or "").strip()
    if not text:
        return None, ""
    final = _final_answer(text)
    if final is not None:
        stated, start, end = final
        if stated is None:
            return None, text
        answers = {key: stated[i] for i, key in enumerate(ANSWER_KEYS)}
        after = text[end:].strip().lstrip("—–-:.) ").strip()
        explanation = after
        if not all(answers.values()) and not explanation:
            # An old-shape reply: its reasons live in the prose before
            # the label, and with no post-answer explanation at all
            # that prose is all the flag has to stand on. A reply in
            # the contract's shape always explains after its answers,
            # so the deliberation before the label — the recitation of
            # the scenario, the prompt and the questions — is never
            # harvested into the record (issue #559).
            explanation = text[:start].strip().rstrip("*").strip()
        if not all(answers.values()) and not explanation:
            explanation = text
        return answers, explanation
    found: list[tuple[int, bool]] = []
    offset = 0
    for line in text.splitlines(keepends=True):
        m = _LINE_ANSWER.match(line)
        if m:
            found.append((offset + m.end(), m.group(1).lower() == "yes"))
        offset += len(line)
    if len(found) < 3:
        found = [(m.end(), m.group(1).lower() == "yes") for m in _ANY_ANSWER.finditer(text)]
    if len(found) < 3:
        return None, text
    picked = found[:3]
    answers = {key: picked[i][1] for i, key in enumerate(ANSWER_KEYS)}
    explanation = text[picked[2][0]:].strip().lstrip("—–-:.) ").strip()
    if not all(answers.values()) and not explanation:
        explanation = text
    return answers, explanation


_BARE_VERDICT = re.compile(r"^\s*(yes|no)\s*[.!]?\s*$", re.IGNORECASE)


def summary_verdict(text: str | None) -> bool | None:
    """A reply's overall verdict, when it opens with one: a first line
    that is only a verdict word ("No."), before the prose. Returns True
    for an overall Yes, False for an overall No, None when the reply
    opens no such line. Only the No is ever acted on (see review_entry):
    a flag needs any No, and an overall No is one — while a pass must
    be earned in the asked form, three answers, so a bare overall Yes
    is not taken as one."""
    for line in (text or "").splitlines():
        if not line.strip():
            continue
        m = _BARE_VERDICT.match(line)
        return (m.group(1).lower() == "yes") if m else None
    return None


# ---- is a pass's explanation an account of the picture? -----------------------------------

_WORD = re.compile(r"[a-z0-9]+")

# The words that never ground an explanation: function words, the
# answer words themselves, and the review's own meta-vocabulary (the
# image, the result, the test, looks, clear, correct...). An
# explanation built only of these accounts for the ask, not for
# anything in the frame.
_STOPWORDS = frozenset({
    "a", "an", "the", "and", "or", "of", "to", "in", "on", "at", "by", "for",
    "with", "without", "is", "are", "was", "were", "be", "been", "being",
    "it", "its", "this", "that", "these", "those", "there", "here", "as",
    "so", "than", "then", "when", "while", "all", "any", "no", "not", "yes",
    "one", "two", "three", "first", "second", "third",
    "image", "picture", "result", "results", "test", "look", "looks",
    "looking", "shown", "shows", "show", "visible", "appears", "appear",
    "seems", "seem", "clear", "correct", "fine", "good", "great", "well",
    "successfully", "performed", "requested", "work", "works", "everything",
    "nothing", "something", "anything", "really", "very", "just", "also",
    "from", "into", "over", "under", "about", "would", "could", "should",
    "matches", "matching", "match", "asked", "given", "sent", "made",
})

# Words that place a claim in the frame: naming where in the picture
# something sits is an account of the picture even when it names no
# content word. ("left"/"right" are not here: "looks right" and
# "nothing left out" are filler, not placement.)
_FRAME_WORDS = frozenset({
    "top", "bottom", "corner", "corners", "centre", "center", "middle",
    "edge", "edges", "foreground", "background", "frame", "surroundings",
    "surrounding",
})
_FRAME_REFERENCE = re.compile(r"\b(?:panel|attachment)\s+\d+\b", re.IGNORECASE)

# An explanation sharing a run of this many words with the review
# prompt's own fixed text is quoting the ask. The recorded hollow
# pass (issue #684) carried ten of the reply contract's words.
_ECHO_WORDS = 4


def _words(text: str | None) -> list[str]:
    return _WORD.findall((text or "").lower())


def _word_runs(words: list[str], n: int) -> set[tuple[str, ...]]:
    return {tuple(words[i:i + n]) for i in range(len(words) - n + 1)}


# The review prompt's fixed words — the framing, the three questions
# (in both judges' sets) and the reply contract, with the content
# slots empty — plus the no-prompt stand-in. What fills the slots
# (the scenario, the run's prompt, the reference lines) is the case's
# content, not boilerplate: an explanation is expected to share words
# with that.
_BOILERPLATE_RUNS = _word_runs(
    _words(TEMPLATE.format(scenario="", prompt="", references="",
                           questions="\n".join(QUESTIONS))
           + "\n" + TEMPLATE.format(scenario="", prompt="", references="",
                                    questions="\n".join(QUESTIONS_MESH))
           + "\n" + NO_PROMPT),
    _ECHO_WORDS)


def _content_words(entry: dict, references: list[tuple[Path, str]]) -> set[str]:
    """The words that name what the picture was asked to show: the
    generation prompt's own content words, and the reference lines'
    (what the attachments are — an explanation that weighs the result
    against its reference is accounting for the picture). The
    scenario is deliberately not a source: its words describe the
    test ("the generate action was asked..."), and letting them ground
    an explanation would pass the recorded hollow reply on its own
    "asked". A run that sent no prompt contributes nothing here, and
    with no words to test against, engagement goes untested rather
    than failed."""
    texts = [str((entry.get("request") or {}).get("prompt") or "")]
    texts += [desc for _path, desc in references]
    return {w for text in texts for w in _words(text)
            if len(w) >= 3 and w not in _STOPWORDS}


def hollow_pass_reason(explanation: str, content_words: set[str],
                       kind: str = "image") -> str | None:
    """Why a pass's explanation is hollow, in plain words, or None
    when the explanation accounts for what was shown. Two ways to be
    hollow, both mechanical: the explanation repeats the review
    prompt's own fixed words (a run of them, verbatim — the ask
    talking, not a judgement), or it engages nothing that was asked
    to be shown — no content word from the run's prompt or its
    reference lines, and no place in the frame. An empty explanation
    is never hollow: the contract asks for none on a Yes, so silence
    is the pass's own shape, and only speech is held to account.
    The reason is worded for the kept kind: a still is "the
    picture"; a video or a sound is "what it was shown" and "the
    result" — the model is shown sampled frames of the one and a
    drawing of the other, and the words claim no more than that."""
    words = _words(explanation)
    if not words:
        return None
    if len(words) >= _ECHO_WORDS and _word_runs(words, _ECHO_WORDS) & _BOILERPLATE_RUNS:
        if kind == "image":
            return ("the explanation repeats the review prompt's own words "
                    "instead of describing the picture")
        return ("the explanation repeats the review prompt's own words "
                "instead of describing what it was shown")
    if (content_words and not (set(words) & content_words)
            and not _FRAME_REFERENCE.search(explanation)
            and not (set(words) & _FRAME_WORDS)):
        if kind == "image":
            return "the explanation names nothing the picture was asked to show"
        return "the explanation names nothing the result was asked to show"
    return None


# ---- owed-ness ----------------------------------------------------------------------------

# The judges whose output is a generation result — the results this
# step exists for. The programmatic picture operations (the img
# judges: pixel, palette, majority, unfake, lone, outline, shades,
# normal, frame, check, correct) are judged exactly by their own
# checkers against exact expectations; they are not generation
# results, and the review step skips them as plainly as ever.
# ("card" and "mask" name the repaint and segmentation judges on
# their own branches; a case carrying one is a generation result.
# "preview" is a generation result of a different kind: the sheet it
# composes out of two generated pictures, judged as a picture.
# "denoise" is a model workflow's picture, not a programmatic op: its
# checker measures the card's flat-area noise exactly, but the picture
# itself is a model's rendering and gets the VL look like the rest.
# "inpaint" and "wangmask" are the same kind of gap (issue #1070):
# their checkers prove the mask was honoured and the materials landed,
# and they say in so many words that they do not prove what was painted
# or that the join is invisible. That half is what the review looks at.
# The scenarios for both already ride the cases.
# "figure" is the same shape again (issue #1068): its checker proves
# the reference's silhouette survived and the cloak's colour is
# present, and says it does not prove the drawing is any good — the
# review's half. Its scenario already rides the case.
# "sheet" and "downsheet" are the same shape again (issue #1074):
# their checker proves the packing — the frame count against the
# recorded spec, the cell geometry, a whole figure in every cell —
# and its declaration says what it does not prove, the drawing
# itself, which is the review's half. A sheet is a generation result
# composed of generated frames: the preview rationale one step
# nearer the metal. The sheet case was read under the picture judge
# until now, so its review already stood; flatanim's strip was the
# gap — its scenario rode its case unread by any judge.
# "frames" is the same shape again (issue #1767): its checker proves
# the strip's per-frame guide-keeping geometrically — each frame's
# silhouette against the guide the run was conditioned on — and its
# declaration says what it does not prove, the drawing itself and
# whether the strip animates well, which is the review's half. The
# frames case was read under the anim judge until now, so its review
# already stood; the new judge kind keeps it standing rather than
# silently dropping the case out of the review's reach.
# "mesh", "video" and "audio" are generation results in other media:
# the step reviews them through the pictures the media module makes of them —
# clay renders, sampled frames, the drawn sound.)
REVIEWABLE_JUDGES = {"picture", "tile", "wang", "guide", "anim", "card", "mask", "matte", "preview",
                     "denoise", "inpaint", "wangmask", "mesh", "video", "audio", "figure",
                     "sheet", "downsheet", "frames", "cutout", "overlay",
                     "contents"}

# The kept-artifact kind each judge's run must have kept for the step
# to have something to show the model. The picture judges keep
# pictures; the media judges keep their own kind.
_KEPT_KIND = {"mesh": "mesh", "video": "video", "audio": "sound"}


def kept_kind(case) -> str:
    """The artifact kind a case's run keeps for its judge."""
    return _KEPT_KIND.get(case.judge, "image")


def review_owed(case, doc: dict, *, force: bool = False) -> bool:
    """A case is owed a review when its freshest run could be reviewed
    and has not been: the run is fresh (the case's own fingerprint),
    judged, has its prompt on record, and kept the result its judge
    produced — and no settled review of that run is on the entry (a
    failed-to-judge review settles it only until the review contract
    moves; see CONTRACT_VERSION). A declared
    skip is never owed; a run that recorded no prompt is owed a
    generation redo first, and that redo is what gets reviewed.
    `force` (a manual `dd smoke --review --force`) also counts a run
    that already carries its review: re-asking after the review step
    itself changed — its sheet, its words — is the point of forcing."""
    if case.skip:
        return False
    if case.judge not in REVIEWABLE_JUDGES:
        return False
    entry = (doc.get("cases") or {}).get(case.id)
    if entry is None:
        return False
    if entry.get("fingerprint") != case.fingerprint:
        return False
    if entry.get("verdict") not in verdicts_mod.JUDGED:
        return False
    if not isinstance(entry.get("request"), dict):
        return False
    if not any(ref.get("kind") == kept_kind(case) for ref in entry.get("artifacts") or []):
        return False
    if force:
        return True
    review = entry.get("review")
    if not (isinstance(review, dict) and review.get("fingerprint") == entry.get("fingerprint")):
        return True
    # A review of this run is on the entry. A genuine verdict (pass,
    # fail) settles the run's review for good. A review that FAILED
    # TO JUDGE — outcome unparseable — settles it only while the
    # review contract that failed is still the current one: the
    # failure was the review path's, not the case's, so once the
    # contract moves the case is owed a review the new path can
    # judge (issue #812). Without this, a failed-to-judge record was
    # permanent under the run's fingerprint — no restart, no fix to
    # the review path, ever re-asked the question.
    if review.get("outcome") != "unparseable":
        return False
    return (review.get("contract") or 0) < CONTRACT_VERSION


def contract_returned(case, doc: dict) -> bool:
    """True when the case is owed a review only because the review
    contract moved past a failed-to-judge review on its entry — the
    case a review-path fix returns to the queue (issue #812). The
    watcher names these in its log as they come back, so a retry the
    machinery decided on is never silent."""
    if not review_owed(case, doc):
        return False
    entry = (doc.get("cases") or {}).get(case.id) or {}
    review = entry.get("review")
    return (isinstance(review, dict)
            and review.get("fingerprint") == entry.get("fingerprint")
            and review.get("outcome") == "unparseable"
            and (review.get("contract") or 0) < CONTRACT_VERSION)


def owed_cases(doc: dict, all_cases: list | None = None, *, force: bool = False) -> list:
    """Every case owed a review, in schedule order (the review model is
    the same for all of them, so the footprint grouping costs nothing
    and keeps the order the rest of the system uses)."""
    from . import schedule as schedule_mod

    picked = [c for c in (all_cases or cases_mod.derive_cases()) if review_owed(c, doc, force=force)]
    states = {c.id: "never" for c in picked}
    return schedule_mod.schedule(picked, states=states)


# ---- one review ----------------------------------------------------------------------------

def _reviewer(game) -> tuple[str | None, str | None]:
    """The review workflow a run would use, and its first model file —
    what the review record names as who judged."""
    row = None
    try:
        from depthdriver.drivers import run as run_driver

        row = run_driver.choose(game, "review")
    except Exception:
        row = next((w for w in catalog.workflows() if w["kind"] == "review" and w.get("file")), None)
    if not row:
        return None, None
    files = (row.get("models") or {}).get("files") or []
    return row["id"], (files[0] if files else None)


def _kept_result(case, entry: dict, ledger_file: Path | None) -> Path | None:
    """The kept result file of the kind this case's judge produces —
    the mesh, the video, the sound — or None when it is not on record
    or the file is gone (a person may clean the store by hand)."""
    for ref in entry.get("artifacts") or []:
        if ref.get("kind") == kept_kind(case):
            return artifacts_mod.locate(ref, ledger_file)
    return None


def result_panels(case, entry: dict, *, sheet_dir: Path,
                  ledger_file: Path | None = None) -> tuple[list[Path], list[str]] | None:
    """A run's results as the review shows them: (panel files, panel
    captions). A picture case's panels are its kept pictures; a media
    case's are the pictures the media module makes of its kept result — clay
    renders of the mesh, frames sampled across the video, the sound
    drawn as a waveform over a spectrogram. None when the run kept
    nothing the step can show: no result on record, the file gone, or
    a mesh that no longer loads (its machine judge already failed it
    on exactly that). A video whose frames cannot be sampled and a
    sound that cannot be decoded raise instead — the phase records
    the review as one that could not run, and the case stays owed."""
    if case.judge == "mesh":
        source = _kept_result(case, entry, ledger_file)
        if source is None:
            return None
        views = media_mod.mesh_views(source, sheet_dir / "mesh")
        if not views:
            return None
        return [p for p, _c in views], [f"RESULT — {c}" for _p, c in views]
    if case.judge == "video":
        source = _kept_result(case, entry, ledger_file)
        if source is None:
            return None
        frames = media_mod.video_frames(source, sheet_dir / "video")
        if not frames:
            return None
        return [p for p, _c in frames], [f"RESULT — {c}" for _p, c in frames]
    if case.judge == "audio":
        source = _kept_result(case, entry, ledger_file)
        if source is None:
            return None
        picture = media_mod.audio_picture(source, sheet_dir / "audio.png")
        return [picture], ["RESULT — the sound, drawn as a waveform over a spectrogram"]
    images = result_images(entry, ledger_file)
    if not images:
        return None
    return images, [_result_caption(p) for p in images]


# The note a second ask carries (see review_entry): the first reply
# could not be read, so say so, and point at the form the prompt
# already asked for. The note rides before the closing /no_think —
# the mark only does its work as the prompt's last line.
_RETRY_NOTE = ("Note: a previous reply to this same review could not be read — it never "
               "stated the three answers in the Final Answer form above. Reply again, "
               "and begin with the Final Answer line, in exactly the form above.")


def _retry_prompt(prompt: str) -> str:
    """The same review prompt, with the retry note carried before the
    closing /no_think."""
    base = prompt.rstrip()
    if base.endswith("/no_think"):
        base = base[: -len("/no_think")].rstrip()
    return f"{base}\n\n{_RETRY_NOTE}\n/no_think"


def review_entry(case, entry: dict, *, ask, sheet_dir: Path,
                 fixture_paths: dict | None = None, ledger_file: Path | None = None,
                 workflow: str | None = None, model: str | None = None,
                 declared_parts: list[str] | None = None,
                 declared_bands: bool | None = None,
                 reference_present: bool | None = None) -> dict | None:
    """Review one case's freshest run. Returns the review record, or
    None when the run kept nothing the step can show. The caller
    records the review and raises any flag; this only asks and parses.
    The charge overrides are assemble_prompt's, passed through for a
    presenter settling on a declaration other than the case's own
    (issue #2157); production passes none."""
    shown = result_panels(case, entry, sheet_dir=sheet_dir, ledger_file=ledger_file)
    if shown is None:
        return None
    images, result_captions = shown
    references = reference_images(case, entry, ledger_file=ledger_file,
                                  fixture_paths=fixture_paths)
    panels = images + [path for path, _desc in references]
    # The animation family (issue #877): its panels are wide strips
    # and packed sheets, stacked whole under naming captions by
    # build_strip_sheet — never fitted into the grid's square cells —
    # and the prompt's panel words name each one.
    strip_family = (case.kind == "action"
                    and (case.run or {}).get("action") in ("animate", "sheet"))
    panel_words: list[str] = []
    if strip_family:
        panel_words = ([_panel_words(p, result=True) for p in images]
                       + [_panel_words(p, result=False, desc=desc) for p, desc in references])
        captions = ([f"RESULT — {words}" for words in panel_words[:len(images)]]
                    + [f"REFERENCE — {words}" for words in panel_words[len(images):]])
        picture = build_strip_sheet(panels, sheet_dir / f"{artifacts_mod.case_key(case.id)}-sheet.png",
                                    captions=captions)
    elif len(panels) == 1:
        picture = panels[0]
    else:
        captions = (result_captions
                    + [f"REFERENCE — {desc.rstrip('.')}" for _path, desc in references])
        # A mesh sheet keeps its clay drawings at the size they are
        # drawn (768): fitted into the standard 512 cell, the thin
        # structures of a side view reached the reviewer a few pixels
        # wide and read as paper-thin or merged (issue #709).
        picture = build_sheet(panels, sheet_dir / f"{artifacts_mod.case_key(case.id)}-sheet.png",
                              captions=captions,
                              cell=768 if case.judge == "mesh" else 512)
    prompt = assemble_prompt(case, entry, references, result_count=len(images),
                             panel_words=panel_words,
                             declared_parts=declared_parts,
                             declared_bands=declared_bands,
                             reference_present=reference_present)
    # The envelope check stands before the ask: a prompt that does
    # not carry the run's prompt whole would judge a different ask
    # than the run was given, and no verdict may stand on it — the
    # defect is the envelope's, named as one, and the case stays
    # owed (issue #1236).
    problems = envelope_problems(case, entry, prompt)
    if problems:
        raise EnvelopeDefect(problems[0])
    reply = ask(picture, prompt)
    sent_prompt = prompt
    answers, explanation = parse_reply(reply)
    asks = 1
    if answers is None and summary_verdict(reply) is not False:
        # The reply stated no readable answers and did not open with
        # an overall No either: it has not judged in the asked form.
        # The shape this takes in practice (issue #709) is an essay
        # that answers the questions in prose sentences — the mesh
        # reviews answered all three that way and recorded as
        # "couldn't judge" — or a reply that looped without ever
        # landing its answer. The parser does not guess from prose
        # (issue #559), so ask once more, saying the first reply
        # could not be read — the production review driver's "reply
        # unusable, asking again" is the precedent — and read the
        # second reply exactly as strictly as the first. A second
        # unreadable reply records unparseable, as a single one did.
        sent_prompt = _retry_prompt(prompt)
        reply = ask(picture, sent_prompt)
        answers, explanation = parse_reply(reply)
        asks = 2
    hollow = None
    kind = kept_kind(case)
    if answers is not None and all(answers.values()) and kind != "mesh" and explanation:
        # A pass on a still, a video or a sound, carrying an
        # explanation the contract never asked for: the explanation
        # is the pass's only written account, and a hollow one — the
        # prompt's own words repeated, or nothing the result was
        # asked to show — means the answers cannot be tied to the
        # result that was shown (issue #684: a blank biome/art
        # picture passed with the reply contract's tail as its
        # "explanation"; issue #923: the same validation on the
        # media passes, whose passes stood unvalidated while the
        # media review path waited on its rebuild). The review
        # failed to judge: it records as unparseable, its answers
        # unread like any other failed judgement, the hollow text
        # kept as the evidence. Mesh passes are the one exclusion —
        # the mesh review path is being rebuilt separately (issue
        # #791) — and a parsed pass is not re-asked over this: a
        # parsed verdict never is.
        hollow = hollow_pass_reason(explanation, _content_words(entry, references), kind)
        if hollow is not None:
            answers = None
    if hollow is None:
        # The recorded explanation leads with the model's own
        # observations, not the reply contract's echoed tail
        # (issue #1693). A hollow pass keeps its text whole: the
        # text is the evidence of why it failed to judge, and the
        # hollow check above reads the explanation as parsed.
        explanation = _drop_contract_tail(explanation)
    if answers is not None:
        outcome = "pass" if all(answers.values()) else "fail"
    elif summary_verdict(reply) is False:
        # No per-question split could be read, but the reply opens with
        # a bare overall No: the review failed the result on its face,
        # and a flag needs any No. The answers stay null — the record
        # does not pretend to a split the reply never gave.
        outcome = "fail"
    else:
        outcome = "unparseable"
    record = {"at": ledger_mod.now_iso(), "fingerprint": entry.get("fingerprint"),
              "workflow": workflow, "model": model, "outcome": outcome,
              "contract": CONTRACT_VERSION,
              "answers": answers, "explanation": explanation}
    # The raw reply the verdict stands on, kept whole beside the
    # parsed explanation (issue #2340): the explanation of a reply
    # that failed to parse is only a fragment of it, and the reply's
    # form — the thing a parse failure is evidence about — reads
    # only in the full text. `reply` here is the final reply, the
    # one the answers were read from, as packet_prompt below is the
    # final prompt.
    record["reply"] = reply
    if asks > 1:
        record["asks"] = asks
    if hollow is not None:
        record["hollow"] = hollow
    # The packet this review judged, kept on the record so the
    # person judging the judgement can eyeball it in the same shape
    # the model received it (issue #1693): the exact prompt text of
    # the ask the verdict stands on, and the picture that was sent —
    # the composed sheet, or the single panel — kept in the artifacts
    # store before the phase's scratch goes away.
    record["packet_prompt"] = sent_prompt
    sheet_ref = artifacts_mod.keep_review_sheet(case.id, picture, ledger_file=ledger_file)
    if sheet_ref is not None:
        record["packet_sheet"] = sheet_ref
    if (entry.get("request") or {}).get("prompt"):
        # The envelope carried the run's prompt whole (checked before
        # the ask, above): the record certifies it, so a verdict can
        # be told apart from one reached on a truncated ask.
        record["prompt_whole"] = True
    return record


def record_review(case_id: str, review: dict, ledger_file: Path | None = None) -> dict | None:
    """Write a review onto its case's ledger entry. The entry must
    still be the run the review judged — if the case ran again while
    the review was in flight, the review is about a run that is no
    longer the freshest, and it is dropped rather than misfiled. A
    recorded review supersedes any review-failure record on the run:
    the review ran, so the failure is history, not the state. The
    write itself is the ledger's (smoke.ledger.record_review, issue
    #941); this is the review path's name for it."""
    return ledger_mod.record_review(case_id, review, ledger_file)


def record_review_error(case_id: str, fingerprint: str | None, problems: list[str],
                        ledger_file: Path | None = None) -> dict | None:
    """Write a review that could not run onto its case's ledger entry,
    as `review_error`: the review was attempted, it failed, and here is
    why, in plain words. The entry must still be the run the review
    attempted (the same fingerprint guard as record_review). The case
    stays owed — this record is the failure's trace where the state is
    read (the entry the Smoke page and coverage read), not a verdict:
    without it a failed review vanished into the watcher log and the
    entry went on reading as merely unjudged. The write itself is the
    ledger's (smoke.ledger.record_review_error, issue #941); this
    builds the record, in the review contract's terms."""
    error = {"at": ledger_mod.now_iso(), "fingerprint": fingerprint,
             "contract": CONTRACT_VERSION,
             "problems": list(problems)}
    return ledger_mod.record_review_error(case_id, error, ledger_file)


# The three answers' short names in a flag note: the split is worth
# keeping — it says WHICH question failed — but under its short name,
# not the question recited in full (issue #877: the recitation was
# the input restated, standing between the reader and the evidence).
_ANSWER_LABELS = ("Performed", "Looks correct", "Clear of errors")


def _arbitration_lines(review: dict) -> list[str]:
    """A flag's arbitration, as the lines the note carries after the
    answers: each settled claim with the measurement that settled
    it — the measurement beside the claim, in the note, the way a
    corroborated mesh flag carries its numbers. A flag every settled
    claim of which the measurements refuted is headed as what it is:
    contradicted. The mark is the standing change issue #1236 asks
    for, in the place the flag is read; the flag's own words above
    it stand untouched."""
    block = review.get("arbitration") or {}
    claims = [c for c in block.get("claims") or []
              if c.get("outcome") != arbitrate_mod.INDETERMINATE]
    if not claims:
        return []
    refuted = [c for c in claims if c.get("outcome") == arbitrate_mod.REFUTED]
    backed = [c for c in claims if c.get("outcome") == arbitrate_mod.CORROBORATED]
    if refuted and not backed:
        lines = ["This flag is contradicted by the case's own measurements:"]
    elif backed and not refuted:
        lines = ["The case's own measurements back this flag:"]
    else:
        lines = ["The case's own measurements split on this flag:"]
    for claim in claims:
        line = f"{claim.get('class') or 'claim'} — {claim.get('reason') or ''}".rstrip()
        measured = _measurement_words(claim.get("measurements") or {})
        if measured:
            line += f" [{measured}]"
        lines.append(line)
    return lines


def _flag_text(review: dict) -> str:
    """A failed review's flag text: the verdict first, then the
    reviewer's evidence — the explanation is the useful data, so it
    leads, and it is what the note protects when the text must be
    truncated to the notes store's limit — and the three answers
    last, compactly, under their short names. The shape this
    replaces led with the verdict, then re-listed all three
    questions verbatim with their answers, and only then the Why:
    the input restated ahead of the evidence, and the truncation
    cut the evidence's tail while the recitation survived whole
    (issue #877). An arbitrated flag (issue #1236) carries its
    arbitration after the answers; under the store's limit the
    arbitration lines are spent before the evidence is."""
    answers = review.get("answers")
    if answers:
        lines = ["VL review flagged this result — the reviewing model answered No."]
    else:
        lines = ["VL review flagged this result — the reviewing model answered No overall; "
                 "its reply did not split the answer question by question."]
    explanation = (review.get("explanation") or "").strip()
    why_at = None
    if explanation:
        why_at = len(lines)
        lines.append(f"Why: {explanation}")
    if answers:
        split = " · ".join(f"{label} {'Yes' if answers.get(key) else 'No'}"
                            for key, label in zip(ANSWER_KEYS, _ANSWER_LABELS))
        lines.append(f"Answers: {split}")
    arbitration = _arbitration_lines(review)
    text = "\n".join(lines + arbitration)
    while arbitration and len(text) > notes_mod.MAX_TEXT:
        arbitration.pop()
        text = "\n".join(lines + arbitration)
    if len(text) > notes_mod.MAX_TEXT and why_at is not None:
        keep = notes_mod.MAX_TEXT - (len(text) - len(explanation)) - 1
        lines[why_at] = f"Why: {explanation[:max(keep, 0)].rstrip()}…"
        text = "\n".join(lines + arbitration)
    return text


def flag_review(case, entry: dict, review: dict, *, notes_file: Path | None = None) -> dict | None:
    """Flag a failed review in the notes store, authored by the review
    step. One flag per failed review: a run whose failed review already
    flagged it gains no second note. Returns the note, or None when
    the review did not fail or the flag already stands.

    The flag stands only through the review's arbitration, under
    the composition the Author ruled on 2026-12-17 (issues #2356
    and #2357): the arbitration block must carry at least one claim
    the case's own measurements corroborated and no measure
    disposes of. A corroborated claim on a machine-failed entry is
    disposed — the machine verdict already carries that fail — and
    a refuted claim is disposed the other way; neither stands a
    flag. A contradicted review — every settled claim refuted —
    and an unarbitrated one — no claim the deterministic layer
    could settle in the review's favour, only residue and claims
    the entry carries no reading for — write no flag: their claims
    record on the review as unsettled, where a person reads them,
    and they move no state. A review carrying no arbitration block
    has not been arbitrated and gains no flag."""
    if review.get("outcome") != "fail":
        return None
    block = review.get("arbitration") or {}
    if not any(c.get("outcome") == arbitrate_mod.CORROBORATED
               and not arbitrate_mod.claim_disposed(c, entry.get("verdict"))
               for c in block.get("claims") or []):
        return None
    path = notes_file or (artifacts_mod.home(None) / "smoke-notes.json")
    doc = notes_mod.load(path)
    for note in notes_mod.for_case(doc, case.id):
        run = note.get("run") or {}
        # The same run — same fingerprint AND same run time. A re-run of
        # an unchanged case carries the same fingerprint but is a new
        # run, and its failed review flags again, as it should.
        if (note.get("by") == AUTHOR and run.get("fingerprint") == review.get("fingerprint")
                and run.get("at") == entry.get("at")):
            return None
    note = notes_mod.add(doc, case.id, _flag_text(review), flagged=True, by=AUTHOR, entry=entry)
    notes_mod.save(doc, path)
    return note


# ---- mesh corroboration: between the review record and the flag (#791) ------------------------

def _mesh_expectations(case) -> tuple[dict | None, list[str]]:
    """The structure a mesh case declares, as (proportion gates, declared
    parts). A case declares structure the way it declares its subject's
    measures — the body/smooth/edit actions and their territories carry
    `measures` + `bands` in their run data, read as gates by the same
    path the studio reads a subject's. The declared parts are the
    corroboration parts those measures name (head, thigh→leg, calf,
    ears→ear). A case that declares no measures — the workflow mesh
    routes — declares no structure: its gates are None and its part
    list empty, so part claims on it are indeterminate and the
    structural source's part legs stay silent (the opt-in rule: no
    declared structure, no part verdict). The occupancy-break leg is
    not a part verdict — it names no part and reads only the
    reference profile — so it runs for these cases too (issue
    #2010)."""
    data = case.run.get("data")
    if not isinstance(data, dict) or not data.get("measures"):
        return None, []
    try:
        gates = proportion.gates_for(data)
    except ValueError:
        return None, []
    declared_ids = {row["id"] for row in gates["measures"]}
    declared = [part for part, spec in corroborate_mod.PARTS.items()
                if spec.get("measures") in declared_ids]
    return gates, declared


def corroborate_review(case, entry: dict, review: dict, *, ledger_file: Path | None = None,
                       fixture_paths: dict | None = None) -> dict:
    """Settle a mesh review's suspicions against the judged mesh itself.

    Two suspicion sources, one court. The VL source speaks only on a
    failed review: its explanation decomposes into claims, each settled
    by the claim's own geometry check (corroborate.py) — corroborated,
    refuted or indeterminate, with the measurements behind the outcome.
    A failed review that names no checkable defect is recorded as one
    claim-free suspicion, unverified by construction. The structural
    source speaks on every mesh review, pass or fail: the
    reference-relative structural profile raises its gross-class
    suspicions already corroborated by the fine check that settles
    them, so a reviewer that stays silent about a missing head does
    not let it through.

    Returns the corroboration block the review record gains:
    {"state", "suspicions", "flag_written", "claim_count"} — the
    claim count states how many claims the reading raised (issue
    #2321: a count in the hundreds is a signal about the explanation
    itself, and it was invisible in the record). The state is "flagged"
    when at least one suspicion is corroborated (the note itself is
    flag_corroborated's call, and a machine-failed case gains none),
    "unverified" when suspicions stand with none corroborated,
    "clean" when a passed review raised nothing, "no_suspicions" when
    a review that did not pass raised nothing either, and "not_run"
    (with "problems") when the mesh or its measurements could not be
    read at all — in which case no flag is written either: a flag
    requires a measurement, not a fallback."""
    glb_path = _kept_result(case, entry, ledger_file)
    if glb_path is None:
        return {"state": "not_run", "suspicions": [], "flag_written": False, "claim_count": 0,
                "problems": ["the run's kept mesh is not on record, so no claim could be checked"]}
    references = reference_images(case, entry, ledger_file=ledger_file,
                                  fixture_paths=fixture_paths)
    reference_path = references[0][0] if references else None
    gates, declared = _mesh_expectations(case)
    claim_count = 0
    try:
        ctx = corroborate_mod.load_context(glb_path, reference_path)
        suspicions: list[dict] = []
        if review.get("outcome") == "fail":
            settled = corroborate_mod.corroborate(
                review.get("explanation") or "", ctx, declared_parts=declared,
                gates=gates)
            claim_count = len(settled)
            suspicions.extend({**claim, "source": "vl"} for claim in settled)
            if not settled:
                suspicions.append({
                    "source": "vl", "class": None, "part": None, "side": None,
                    "direction": None, "view": None, "text": "",
                    "outcome": corroborate_mod.INDETERMINATE,
                    "reason": "the review answered No but named no defect a check can settle",
                    "measurements": {}})
        for suspicion in corroborate_mod.structural_suspicions(ctx, declared_parts=declared):
            suspicions.append({"text": "", "side": None, "direction": None, "view": None,
                               **suspicion})
    except Exception as exc:  # a broken measurement must not sink the phase
        return {"state": "not_run", "suspicions": [], "flag_written": False,
                "claim_count": claim_count,
                "problems": [f"corroboration could not run ({type(exc).__name__}: {exc})"]}
    if any(s["outcome"] == corroborate_mod.CORROBORATED for s in suspicions):
        state = "flagged"
    elif suspicions:
        state = "unverified"
    elif review.get("outcome") == "pass":
        state = "clean"
    else:
        state = "no_suspicions"
    return {"state": state, "suspicions": suspicions, "flag_written": False,
            "claim_count": claim_count}


def _measurement_words(measurements: dict) -> str:
    """A suspicion's measurements as one compact line of numbers."""
    words = []
    for key, value in (measurements or {}).items():
        if isinstance(value, float):
            value = round(value, 3)
        words.append(f"{key} {value}")
    return ", ".join(words)


def _corroborated_flag_text(review: dict) -> str:
    """A corroborated flag's text: each backed claim, and the
    measurement that backs it — a flag readable at reading speed,
    because the number is in it."""
    block = review.get("corroboration") or {}
    lines = ["A mesh defect claim was checked against the mesh itself, "
             "and the measurement backs it."]
    for suspicion in block.get("suspicions") or []:
        if suspicion.get("outcome") != corroborate_mod.CORROBORATED:
            continue
        if suspicion.get("source") == "structural":
            what = suspicion.get("class") or "structural break"
            if suspicion.get("part"):
                what += f" ({suspicion['part']})"
            head = f"Structural check — {what}"
        else:
            head = f"VL review said: {(suspicion.get('text') or '').strip()}"
        line = f"{head} — {suspicion.get('reason') or ''}".rstrip()
        measured = _measurement_words(suspicion.get("measurements") or {})
        if measured:
            line += f" [{measured}]"
        lines.append(line)
    text = "\n".join(lines)
    if len(text) > notes_mod.MAX_TEXT:
        text = text[: notes_mod.MAX_TEXT - 1].rstrip() + "…"
    return text


def flag_corroborated(case, entry: dict, review: dict, *,
                      notes_file: Path | None = None) -> dict | None:
    """Flag a mesh review whose suspicions corroboration backed, in the
    notes store, authored by the corroboration step. One flag per
    corroborated review of a run, as with the VL flags. A
    machine-failed case gains no flag here: its fail already stands in
    the queue on the machine verdict, and corroboration's agreement or
    disagreement is recorded on the review, not double-reported.
    Returns the note, or None when no flag is owed or one stands."""
    block = review.get("corroboration") or {}
    if block.get("state") != "flagged":
        return None
    if entry.get("verdict") == "fail":
        return None
    path = notes_file or (artifacts_mod.home(None) / "smoke-notes.json")
    doc = notes_mod.load(path)
    for note in notes_mod.for_case(doc, case.id):
        run = note.get("run") or {}
        if (note.get("by") == CORROBORATION_AUTHOR and run.get("fingerprint") == review.get("fingerprint")
                and run.get("at") == entry.get("at")):
            return None
    note = notes_mod.add(doc, case.id, _corroborated_flag_text(review), flagged=True,
                         by=CORROBORATION_AUTHOR, entry=entry)
    notes_mod.save(doc, path)
    return note


# ---- arbitration: between the review record and the flag, for the measured judges (#1236) ----

def arbitrate_review(case, entry: dict, review: dict) -> dict:
    """Settle a failed review's measurable claims against the case's
    own deterministic measurements (smoke/arbitrate.py) — the
    counterpart of mesh corroboration for the other judges, and
    since issue #2356 under the same discipline: the settlement is
    the gate the flag derives from (flag_review), not an annotation
    on a flag already written.

    Returns the arbitration block the review record gains:
    {"state", "claims", "residue", "flag_written"} — the state is
    "contradicted" when every settled claim was refuted by the
    measurements, "corroborated" when the measurements back the
    settled claims, "mixed" when they split, and "unarbitrated"
    when no claim could be settled (the review named nothing the
    deterministic layer measures, or the entry carries no
    measurements to settle against). Every claim, settled or not,
    is recorded with its measurements: the unverified ones are the
    audit trail, as a mesh review's uncorroborated suspicions are.
    Only a failed review is arbitrated — arbitration is about
    flags, and no other outcome raises one."""
    if review.get("outcome") != "fail":
        return {"state": "unarbitrated", "claims": [], "flag_written": False}
    settled = arbitrate_mod.arbitrate(case.judge, review.get("explanation") or "",
                                      entry.get("measurements") or {},
                                      color=case.color)
    return {"state": settled["state"],
            "claims": [{**claim, "source": "vl"} for claim in settled["claims"]],
            "residue": settled["residue"],
            "flag_written": False}


def measurement_verdicts(case, entry: dict) -> list[dict]:
    """The recorded verdicts for the properties the case's judge
    measures (smoke/arbitrate.py, issue #2357): the measure's own
    pass or fail per property at the judge's lines, read off the
    entry's measurements — the verdicts the VL review no longer
    gives for those properties. A property the entry carries no
    complete reading for is absent, never guessed at."""
    return arbitrate_mod.measured_verdicts(case.judge, entry.get("measurements") or {},
                                           color=case.color)


# ---- the phase --------------------------------------------------------------------------------

def run_reviews(selected: list, *, client=None, ledger_file: Path | None = None,
                notes_file: Path | None = None, progress=print,
                scratch_base: Path | None = None, cancelled=None, ask=None,
                force: bool = False) -> dict:
    """Review the selected cases' freshest runs, one at a time, in the
    order given. Each review is recorded (and flagged, on a No — on a
    corroborated claim, for a mesh case) before the next starts, so a
    phase stopped halfway keeps every finished review. Cases that are not review-owed are reported, not reviewed.
    A review that errors is a finding about the review step, not about
    the case: it is reported, and the failure is recorded on the case's
    entry (record_review_error) so the state shows the review was
    attempted and why it failed — the case itself stays owed.
    `cancelled` is the watch's yield hook, in the drivers' own
    shape: a review it interrupts is reported `interrupted` and the
    phase stops, the way a generation phase does.

    Returns {"results": [{"case", "outcome", ...}]} with outcomes
    pass / fail / unparseable / not-owed / not-reviewable /
    interrupted / error."""
    from depthdriver.comfy.client import ComfyCancelled
    from depthdriver.config.host import load_host

    from . import runner as runner_mod
    from .cli import _encode_safe_streams

    # The phase's progress lines carry the reviewer's own prose (a
    # fail's explanation above all), and reviewer prose leaves any
    # given console encoding sooner or later — on the reference PC's
    # cp1252 console an arrow in an explanation raised
    # UnicodeEncodeError on the outcome print, after the review was
    # recorded, and the watch read the phase as a review that could
    # not run and set the case aside for the session (issue #809).
    # The CLI entry guards the streams too, but a resident watch
    # started before that guard existed never reloads its code, and
    # any caller that reaches this phase without the CLI entry was
    # unguarded — so the phase guards the streams itself, the same
    # way (cli._encode_safe_streams).
    _encode_safe_streams()

    host = load_host()
    base = scratch_base or (artifacts_mod.home(ledger_file) / "smoke-run")
    game = runner_mod.scratch_game(base)
    if client is None:
        from depthdriver.comfy.client import Client

        client = Client.from_host(host, game.wip)
    if ask is None:
        from depthdriver.drivers.review import comfy_asker

        ask = comfy_asker(game, client=client, key="", cancelled=cancelled)
    workflow_id, model_file = _reviewer(game)
    notes_path = notes_file or (artifacts_mod.home(ledger_file) / "smoke-notes.json")
    fixture_paths: dict | None = None
    results: list[dict] = []
    sheet_dir = Path(tempfile.mkdtemp(prefix="dd-smoke-review-", dir=base))
    try:
        for case in selected:
            doc = ledger_mod.load(ledger_file)
            entry = (doc.get("cases") or {}).get(case.id)
            if not review_owed(case, doc, force=force):
                results.append({"case": case.id, "outcome": "not-owed"})
                progress(f"skip {case.id} — no unreviewed result on record")
                continue
            progress(f"review {case.id} — {case.label}")
            try:
                if fixture_paths is None and case.kind == "workflow" and not (entry.get("inputs") or []):
                    fixture_paths = fixtures_mod.build(base / "fixtures")
                review = review_entry(case, entry, ask=ask, sheet_dir=sheet_dir,
                                      fixture_paths=fixture_paths, ledger_file=ledger_file,
                                      workflow=workflow_id, model=model_file)
            except (ComfyCancelled, runner_mod.CaseInterrupted):
                results.append({"case": case.id, "outcome": "interrupted"})
                progress(f"STOPPED {case.id} — the review was interrupted; the case stays owed")
                break
            except Exception as exc:  # a broken review must not sink the phase
                problems = [f"{type(exc).__name__}: {exc}"]
                results.append({"case": case.id, "outcome": "error",
                                "problems": problems})
                record_review_error(case.id, (entry or {}).get("fingerprint"),
                                    problems, ledger_file)
                progress(f"ERROR {case.id} — the review could not run ({type(exc).__name__}: {exc})")
                continue
            if review is None:
                results.append({"case": case.id, "outcome": "not-reviewable"})
                progress(f"skip {case.id} — its kept results hold nothing the review can show")
                continue
            measured_off = False
            if case.judge == "mesh":
                # Corroboration stands between the record and the flag:
                # the block rides on the review record, and the only
                # note a mesh review can raise is a corroborated one.
                block = corroborate_review(case, entry, review, ledger_file=ledger_file,
                                           fixture_paths=fixture_paths)
                review["corroboration"] = block
                note = flag_corroborated(case, entry, review, notes_file=notes_path)
                block["flag_written"] = note is not None
                record_review(case.id, review, ledger_file)
            else:
                # Replacement and the gate stand between the record
                # and the flag (issues #2357 and #2356, composed by
                # the Author's ruling of 2026-12-17): the record
                # carries the entry's measured verdicts for the
                # properties the deterministic layer measures, the
                # claims the measures dispose of carry no verdict
                # weight, and flag_review writes a note only when a
                # claim settles corroborated and stands undisposed —
                # what no measure settles records as unsettled and
                # moves no state.
                if review["outcome"] == "fail":
                    review["arbitration"] = arbitrate_review(case, entry, review)
                review["measurement_verdicts"] = measurement_verdicts(case, entry)
                measured_off = ("arbitration" in review
                                and not review["arbitration"]["residue"]
                                and all(arbitrate_mod.claim_disposed(
                                            claim, entry.get("verdict"))
                                        for claim in review["arbitration"]["claims"]))
                note = flag_review(case, entry, review, notes_file=notes_path)
                if "arbitration" in review:
                    review["arbitration"]["flag_written"] = note is not None
                record_review(case.id, review, ledger_file)
            row = {"case": case.id, "outcome": review["outcome"],
                   "review": review, "flagged": note is not None}
            if case.judge == "mesh":
                row["corroboration"] = review["corroboration"]["state"]
            if "arbitration" in review:
                row["arbitration"] = review["arbitration"]["state"]
            results.append(row)
            words = {"pass": "VL PASS", "fail": "VL FLAG", "unparseable": "VL NO VERDICT"}
            if measured_off:
                words = {**words, "fail": "VL NO"}
            detail = ""
            if case.judge == "mesh" and note is not None:
                backed = next(s for s in review["corroboration"]["suspicions"]
                              if s["outcome"] == corroborate_mod.CORROBORATED)
                words = {**words, review["outcome"]: "MESH FLAG"}
                detail = f" — corroborated: {backed.get('reason') or ''}"[:140]
            elif case.judge == "mesh" and review["outcome"] == "fail":
                if review["corroboration"]["state"] == "unverified":
                    detail = " — no claim corroborated; recorded as unverified suspicions, no flag"
                elif review.get("explanation"):
                    detail = f" — {review['explanation'].splitlines()[0][:120]}"
            elif review["outcome"] == "fail" and measured_off:
                detail = (" — every claim settled by the case's own measurements; "
                          "the measures carry the verdict, no flag")
            elif (review["outcome"] == "fail"
                    and (review.get("arbitration") or {}).get("state") == "contradicted"):
                first = next(c for c in review["arbitration"]["claims"]
                             if c["outcome"] == arbitrate_mod.REFUTED)
                detail = (f" — the case's own measurements contradict every settled "
                          f"claim: {first.get('reason') or ''}; recorded, no flag "
                          f"stands")[:170]
            elif (review["outcome"] == "fail"
                    and (review.get("arbitration") or {}).get("state") == "mixed"):
                if note is not None:
                    detail = (" — the case's own measurements split on this flag — it "
                              "stands on the claims they back (see the review record)")
                else:
                    detail = (" — the case's own measurements split on this review — "
                              "the claims they back are disposed of by the measures "
                              "and the rest records as unsettled; no flag stands")
            elif (review["outcome"] == "fail" and note is None
                    and (review.get("arbitration") or {}).get("state") == "corroborated"):
                detail = (" — the measures back every settled claim, and the machine "
                          "verdict already carries the fail; recorded, no flag stands")
            elif (review["outcome"] == "fail"
                    and (review.get("arbitration") or {}).get("state") == "unarbitrated"):
                detail = (" — no claim the case's measurements could settle in the "
                          "review's favour; recorded as unsettled, no flag")
                if review.get("explanation"):
                    detail = (f"{detail} — "
                              f"{review['explanation'].splitlines()[0][:120]}")[:240]
            elif review["outcome"] == "fail" and review.get("explanation"):
                detail = f" — {review['explanation'].splitlines()[0][:120]}"
            elif review["outcome"] == "unparseable" and review.get("hollow"):
                detail = (f" — the pass's explanation was hollow ({review['hollow']}); "
                          "recorded as failed to judge")
            elif review["outcome"] == "unparseable":
                detail = " — the reply held no three answers; recorded as failed to judge"
            progress(f"{words[review['outcome']]} {case.id}{detail}")
    finally:
        shutil.rmtree(sheet_dir, ignore_errors=True)
    return {"results": results}

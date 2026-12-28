# Checklist coverage: articulation and identity

Status: current plan

Issue #2113. A tune loop can correct only what a check can name. Two
defect classes have no check, and a picture that carries either one
passes every standing check. This design names the checks and the
evidence they are decided from. It does not add them to a checklist
and it does not change the review. That build needs the GPU chain:
the review is a saved ComfyUI workflow.

## The gap

A role check is a `fail_if` sentence. The review
(`depthdriver/drivers/review.py`, workflow `qwen3-vl-int8`) is shown
one image and those sentences. The prompt tells it to fail a check it
is unsure of. A sentence the one image cannot decide will fail
pictures that are honest.

`attachment` asks whether a held item sits in the hand, whether a
part joins where it should, and whether the feet rest on the floor.
It does not ask what shape the hand itself is. No check asks whether
the subject in the picture is still the subject the reference
pictures carry.

## Evidence

Both classes are decided by comparing the picture under review with
the subject's reference pictures.

- A hand drawn as one undivided shape is a fail only when the
  references show separate digits, and the reverse is a fail only
  when the references show one undivided shape.
- A restyle is a fail only when the references show a different
  subject. The picture alone cannot say who the subject is.

The review workflow takes one image (`DD:image`). The build that
lands these checks shows the subject's reference pictures as further
images, and the prompt says which is which: the first image is the
one under review, and the rest are the references. A subject with no
reference pictures is not asked these two checks. The result records
each one on `notProven` as not asked. It does not pass and it does
not fail, and the tune loop derives no correction from it.

## Articulation

Id: `articulation`.

Fail if: a hand is one undivided shape where the references show
separate digits, or it shows separate digits where the references
show one undivided shape.

A paw the subject uses as a hand is a hand. Feet are not this check.
`attachment` still owns whether a held item sits in the hand.

The fix library entry a correction adds:

- add: Match the references' hands: separate digits where the
  references show them, and one undivided shape where the references
  show that.
- negative: mitten hand, fused digits, extra digits, missing digits

## Identity

Id: `identity`.

Fail if: the subject is not the one the references carry. A marking,
a head silhouette, or a carried colour the references agree on is
missing or contradicted.

Two references agreeing on a mark are enough to count it. One
reference is enough when it is the only one. Style, lighting, and
medium are not this check.

The fix library entry a correction adds:

- add: Keep the subject the references show: the same markings, the
  same head silhouette, and the same carried colours.
- negative: different character, lost markings, changed face

## Where the checks sit

On the roles whose picture is one subject: `isolated` and `ref-fill`.
Not on `fill`, `plan`, or `place`, which are not a picture of one
subject's body.

The build edits the shipped template
`depthdriver/templates/project/depthdriver/style/checks.yaml` and copies
it onto the minigame fixture. Those two files stay byte-identical,
which `docs_check` already holds.

## What a passing review did not prove

`REVIEW_NOT_PROVEN` in `depthdriver/notproven/__init__.py` says a passing
review did not establish whether the picture matches the pictures
around it. That line stays for views, frames, and neighbouring
subjects. When these two checks were not asked, the result adds one
line per check saying it was not asked because the subject had no
reference pictures. When they were asked, the result does not claim
they went unproven.

## What this change does not do

No edit to a checklist file. No new or changed workflow. No review
run. The build that follows is a saved workflow that accepts the
reference images, the driver that fills them from the subject's
reference pictures, and the two checks in the template. That build is
GPU work and is not this change.

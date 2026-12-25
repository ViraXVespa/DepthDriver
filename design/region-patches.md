# Region patches: declared-region edits for the agent route

Status: current plan
Read when: region patches: an agent-route edit that declares its region first — the patch format, its precondition, atomic apply and counted audit

## What this settles

An agent-route edit today is a regeneration or a chain of image
operations, and what actually moved is settled by looking afterwards.
That makes edit iteration the expensive, drift-prone act on the agent
route: the ask is small ("make the cloak red"), the blast radius is
the whole picture, and the review is archaeology over before/after
images.

This design makes the covered class of edits a **patch**: a small
record that declares the region it may touch *before* the edit, binds
itself to the state it read, applies atomically or not at all, and
reports a counted audit of what changed inside the region and what
changed outside it. The edit becomes a recorded act — stored,
diffed, reviewed and replayed as a document — instead of a side
effect to reconstruct.

Provenance: discovery issue #2091, the insight pass over
Chenamel/deterministic-pixel-art release 1.6 (concept-level, MIT;
nothing is borrowed but the contract ideas, in the house's own
words). The Author's conditional stands on that issue: utilizing the
pass's ideas in a DD build obliges a Special Thank You entry for
Chenamel/deterministic-pixel-art. This design and its prototype are
that utilization; the entry is owed at this build's landing and is
named on the issue, the list's home being a house record rather
than this repo.

## The contract

Five clauses, each mechanical, none a matter of reviewer attention:

1. **The region is declared before the edit, and the declaration
   binds.** A patch names exactly one region, in DD's own
   addressing: a `box` (x, y, w, h in pixels), a `cell` (column, row
   over a declared grid — the sheet case), or a `part` (a named
   part, resolved to its box by the calling surface). The applier
   validates the whole patch against the declaration and the canvas
   before anything is applied; an op that would write outside the
   declared region refuses the whole patch. Ops carry no region of
   their own — a second region named inside an op is an escape, and
   is refused as one.
2. **An expected-state precondition.** A patch may carry `expect`:
   a short hash of the declared region's pixels as the sender read
   them. If the asset moved underneath the sender, the apply fails
   as *stale* (error `stale-base`), naming the hash the region reads
   now — the edit names what it read, and a stale patch never lands
   as a wrong one.
3. **Atomic apply.** The patch is applied to a copy; the audit
   (clause 5) is computed; only a patch whose outside count is zero
   produces a picture. A refusal — bad region, stale base, an
   escaping op, a missing source colour — writes nothing, and an
   output file that already stands is left byte-for-byte as it was.
4. **Global effects are refused by name.** An operation whose
   effect is global — redefining a shared palette, a style, a lock —
   riding inside a region patch is refused (`global-effect`), naming
   the shared thing. An effect escaping the declaration is the
   patch's defect, never a side effect to discover later. A global
   change is its own change, declared as one.
5. **A counted audit.** Every application reports
   `changed_inside` and `changed_outside` pixel counts. Outside is
   zero by construction; the count is the proof of that, not a
   claim. A standalone verify judges any before/after pair against
   a declared region by the same counts, so the contract is
   checkable after the fact as well as enforced during.

And the record: a patch carries an `id`, its region, its
precondition and its ops; an application adds the audit counts.
That document is the edit — review, replay and the tune loop work
on it directly. Reverting one named patch out of a stack of landed
patches needs the state-set form (patches as individually
disableable state), which this design names as follow-on
work, not as part of the first slice.

## The transport: the grammar is the safety

A patch travels in one of two forms with one semantics:

- **The line form** — one line of `;`-separated directives in a
  uniform `op:key=value` shape, drawn from a deliberately small
  alphabet: letters, digits and `-._/=+:;,`. No quotes, no spaces,
  no shell metacharacters exist in the alphabet, so the line
  survives being typed through shells — PowerShell and POSIX — that
  mangle nested quoting. A line carrying a character outside the
  alphabet is refused with `shell-mangled`: the diagnosis names the
  character and the likely cause (the shell corrupted the quoting),
  and points at the structured form. Shell-safety is not a wrapper
  around the format; the format's grammar is the safety.
- **The structured form** — the same patch as JSON, arriving on
  stdin or from a file, and the form a stored record takes.
  Anything that needs characters outside the line alphabet rides
  it: a `stamp` op naming a source picture by path exists only in
  this form, because paths are exactly the content shells mangle.

## The covered class

The contract holds where an operation is a function of the pixels.
The first slice covers four deterministic ops inside the declared
region: `fill` (a flat colour), `swap` (a colour-word recolour, the
standing recolour machinery confined to the region), `copy` (pixels
from another region of the same picture), and `stamp` (a source
picture laid into the region, structured form only). Three more of
the same class stand admitted since (issue #2308): `erase` (the
region cleared to transparent), `mirror` (the region's pixels
flipped left-right), and `shift` (the region's pixels translated
by whole pixels inside the region — what is vacated clears, and
what would leave the region is cut at its edge).

Generative edits are not functions of the record, and no patch
format makes them so. They enter this design only as
*region-bounded* generative edits — the model works inside the
declared region, the outside pixels are held by construction, and
the audit count verifies the hold. That construction is follow-on
work; this design claims the contract for it, not the mechanism.

## Errors are part of the format

Every refusal is a named code, one plain sentence, and — where one
exists — the corrected form of what was sent: `stale-base` returns
the patch re-issued with the region's current hash; a region
outside the canvas names the canvas size; `shell-mangled` points at
the stdin route. The payload is written for the sending agent, so
the recovery is one turn by design, including for the weakest
driver on the surface.

## What stands, and what is named follow-on

Standing with this design: the format and its applier in the
Imaging row (`depthdriver/imaging/regionpatch.py`), the
`dd img patch` verb (apply, region-hash reading, verify), and the
adversarial test suite — the line form round-tripped through a
real shell byte-exact, menagerie content refused by name with
nothing executed, atomic rollback proven against a standing output
file. The verb also rides the MCP route with this landing: the MCP
server's `img` root serves every `dd img` operation, so `patch`
stands in its inventory (84 operations) with no MCP-side code —
the route was already the road; the edit's home is the Imaging
row, as the discovery named it.

Named follow-on, filed as its own issue at this landing:
bringing more of the non-generative edit class under the contract
as patch ops; resolving `part` addressing from the store's own
records instead of a caller-supplied map; the state-set form
(stacked patches, disable/revert one named patch); and the
region-bounded generative construction above. Of those, the first
two stand landed (issue #2308): the op list above carries them,
and `part` addressing resolves from the store's own records —
a subject record's parts section, a `parts` facet, a top-level
`parts` list, or a cutout record's parts, each entry a
{name, box} pair, read by `parts_from_record` in the applier —
beside the caller-supplied map, which keeps its form. The
state-set form stands landed too (issue #2308): a stack record
(schema `dd.patch-stack/1`) carries its patches in order, each
named by its id and individually enabled or disabled; rendering
applies the enabled patches in order under the standing
contract, each judged against the picture the patches before it
left, and disabling keeps a patch in the stack while reverting
takes it out. The generative construction stands as named
follow-on still.

## What does not transfer

The vendor's assets are palette-symbol grids; DD's are
continuous-tone generated assets. The symbol grammar, the per-pixel
operations and the *exactness* of the vendor's verification do not
carry over, and this design claims none of them: on DD's surfaces
the audit is a pixel count, as strong as the hold behind it. The
vendor's token-economy figures are its own measurements and are not
relied on anywhere here. What carries is the contract — declared
region, precondition, atomic apply, counted audit, a transport
whose grammar is its safety — over DD's addressing and DD's
non-generative edit class.

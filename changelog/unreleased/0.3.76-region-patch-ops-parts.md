bump: minor
ship: yes
kind: added

Region patches (issue #2308) gain three operations and a second
way to name a part. The new operations stand under the same
contract as the standing four — named, confined to the patch's
declared region, validated whole before anything is applied, and
counted in the audit: erase clears the region to transparent,
mirror flips the region's pixels left-right, and shift moves the
region's pixels by whole pixels inside the region, clearing what
is vacated and cutting what would leave the region at its edge.
And part= addressing now resolves from the store's own records
beside a caller-supplied map: a patch can name a subject's part
the way the rest of the tool records it — a subject record's
parts section, or a cutout record's parts list, each entry a
name and its box — so `dd img patch --parts` accepts a file in
either form.

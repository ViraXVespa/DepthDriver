bump: patch
kind: changed
ship: no

The GPU lane's board-list derivation (tools/gpu_board_list.py,
issue #2888) learns the deferred state: a card carrying the
deferred label reads not-ready on its own ground — set aside
until its condition exists, not queued, not waited on — and
the ruled state outranks the card's other grounds, so DD
#3/#4/#5 read deferred and DD #951 reads deferred with its
open blockers named in its ground. The lane standing the
derivation posts to DD #2758 names the four cards in their
ruled state.

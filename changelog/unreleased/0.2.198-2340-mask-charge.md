bump: patch
ship: no
kind: fixed

A mask-judged case's review prompt now carries the mask charge (issue #2340): what a segmentation result is — the named part's region, filled white on a black ground, in the input picture's own frame — and what correct means for one, judged on the white region's place, size and shape against the part's region in the reference. Until now the prompt carried the scenario's coverage sentence and nothing about the form a mask takes, so a reviewer could judge a correct mask as a wrong picture: the corpus v2 pilot's sam3-segment readings faulted a white disc for not being the head it covered, on a case whose own placement measurements read exact. The review contract moves to version 11, so reviews recorded under the old words that failed to judge are owed a fresh ask, and every reviewed case's fingerprint moves with the review's identity — the standings are re-earned under the review as it now stands.

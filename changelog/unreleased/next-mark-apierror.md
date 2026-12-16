bump: patch
ship: yes
kind: fixed

Marking a subject in the studio without a reason now answers the way it always meant to (issue #1840). The mark path named its error without importing it, so the "reason is required" refusal crashed inside itself and the client got a bare 500 Internal Server Error with no readable message. The import stands where every neighbouring method keeps it, the refusal answers 400 with its words, and a contract test exercises the mark endpoint's error paths — no reason, an unknown subject — beside the neighbouring step endpoints' own, so an error path that itself errors is caught by the suite rather than by the person using the page.

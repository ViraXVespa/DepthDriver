bump: patch
ship: yes
kind: changed

Claims now key on the address (issue #2472). The claim convention in design/issue-organization.md states the key in its own right: the normal claim is a batch claim over an address's buildable queue — "Claimed by <desk> as part of the door:<door> batch", or "door:<door>.<job>" where the record names a job — so two batches cannot hold the same address, and batch granularity follows the record's own naming. The claim form's `Row:` line becomes `Address:` (the door, or door.job where named; the derivation's exception words — programme, none, underdetermined — where no address stands), in the contributor protocol's claim format and first-hour steps and in the probe suite's claim and release injections; the release comment carries the same form with the claim's exact `Agent:` line. The claims bot is untouched — it never read the form's lines — and standing claim and release records keep the form they were posted with.

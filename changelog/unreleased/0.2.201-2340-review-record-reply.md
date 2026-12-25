bump: patch
ship: no
kind: fixed

The smoke review record now keeps the raw reply the verdict stands on, whole, beside the parsed explanation (issue #2340). Until now a reply that failed to parse left only a fragment in the stored explanation, and the fragment could not carry a diagnosis of the reply's own form: the mask-charge pilot's unparseable readings were read through a surviving fragment and the chain's hollowness read alone. The record now carries the evidence itself, so a parse failure is diagnosable from its full text.

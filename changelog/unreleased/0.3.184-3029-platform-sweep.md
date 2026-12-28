bump: minor
kind: added
ship: no

DepthDriver declares its platform sweep (DD #3029): `design/platform_cases.yaml` lists the cases `gameright prove platform` runs on demand on Linux, Windows and macOS. Eighteen expensive unit modules with no true catch in the firing record, among them the #2684 encoding test, move out of the per-PR selection and into that sweep.

bump: patch
kind: added
ship: yes

The meshset recreation path now reads the corpus v2 variant form (DD #945): a good-side variant entry — the base's head region scaled at the factor its source states, the form the corpus v2 harvest wrote — is a construction the recreation tooling derives from its source, so `recreate plan` reads it ready and `recreate build` rebuilds it over its base and verifies it as it lands. The set contract names the variant form beside the recipe form: a recreation block standing on a variant entry is the same contract break as one standing on a recipe construction.

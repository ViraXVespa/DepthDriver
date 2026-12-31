bump: patch
ship: no
kind: changed

DD #3200: the generated workflows pair stands re-rendered at the
current GameRight generator. GR #2924's no-install form moved the
coupled CI steps — the jobs now couple GameRight by path
(`tools/coupling.py path`, its path set on PYTHONPATH) in place of
the retired install steps, and report the coupled tree's version
and head — and the committed pair stood behind that render, so
every open PR's `generated` check read the workflows surface stale
(PR #3199's board carried the red for a diff with no workflow files
in it). The pair — `.github/workflows/gameright.yml` and
`.github/workflows/gameright-pr-sweep.yml` — is restated from the
settled render, the tree's declared deviations standing in effect;
no hand change stands in either file. An instance of DD #2790's
class; the class weighing stands untouched.

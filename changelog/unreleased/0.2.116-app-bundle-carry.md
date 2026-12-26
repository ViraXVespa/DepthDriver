bump: patch
kind: changed
ship: yes

The studio app bundle is machine-carried (issue #2107). An app change now lands its sources only: the PR-path bundle guard (tools/app_bundle_check.py, run by tools/check_pr.py) reads the change's shape instead of paying the full build on every app change — a change carrying the bundle together with anything beyond its own changelog entry is refused, naming the split; a sources-only change passes with the carry the landing owes printed on the run. The rebuilt bundle follows as its own carry pull request, the last step of the app change's landing, judged byte-exact against the build; the unscoped read keeps tools/build_app.py --check whole, and a read-only landed-read workflow (.github/workflows/app-bundle.yml) runs it on pushes to main, naming an owed carry in the open until the carry lands. The bundle stays committed (issue #1209) and byte-deterministic; only its carriage changes.

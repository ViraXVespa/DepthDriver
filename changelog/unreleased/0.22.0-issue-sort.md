bump: minor
ship: yes

Issue birth enforcement (issue #1901): the birth rule is now held by a
sorting step after filing, as the Author's 2026-12-13 rulings on that
issue settle it. The new issue sorter (tools/issue_sort.py, run by
.github/workflows/issue-sort.yml on each new issue and in an hourly
sweep) copies the form's State at birth / Owner desk answers into the
`state:`/`desk:` labels and the GPU tick into `needs:gpu`, applies the
standing defaults where no form supplied an axis and names them as
defaults, and posts the suggested row and door as a comment — a
suggestion, never the record — reading the row from the issue's own
record, a community template's standing default, or the files the body
names through GameRight's code-map parser. A `state:gated` with no gate
named in the body is named on the issue as unexamined. Blank issues are
off in the template chooser, and design/issue-organization.md records
the settlement: sorting after filing is a standing step split
mechanical/judgment, machine-guessed rows are suggestions until
confirmed, community templates are sorted on arrival under per-template
defaults, and the roadmap citation is added at plan intake, not at
filing.

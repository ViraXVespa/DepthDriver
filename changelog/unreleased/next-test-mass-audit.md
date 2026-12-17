bump: patch
ship: no
kind: changed

The test-mass audit (issue #2312) removes the six tests that pinned
the machine-carry workflows' YAML shape — the four single-test carry
files (cli_doc, buildlist, showcase, variants) and the carry classes
inside test_index_doc and test_mcp_doc. The workflows themselves are
unchanged and keep carrying their generated pages on main; what goes
is the proof of their wording — step names, exact run strings, commit
messages — which broke on any workflow refactor without any behaviour
changing. The generated pages' agreement with their sources, the
behaviour that reaches a reader, stays proved by the kept agreement
and drift tests in test_index_doc and test_mcp_doc and by the guards
job that runs those checks on every pull request.

bump: minor
ship: yes
kind: added

The test-selection tables and the suite record now answer to each other (issue #2368): tests/unit/test_affected_tests.py gains a SuiteMapAgreement pin set — itself in the always-run set, so it runs on every PR — checking that design/suite-map.md's unit section names exactly the tree's unit modules, that its guards section names the guards registry minus the prove umbrella's own checks plus release, that every always-run suite stands in the record, and that every path the tables name stands in the tree. The check's first catch lands with it: GUARD_INPUTS' dd_check entry named a scenarios/ directory that does not stand in this tree, and the dead pattern retires.

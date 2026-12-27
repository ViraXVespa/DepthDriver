bump: minor
ship: yes
kind: changed

The suite derives its smoke cases once per process (issue
#2853): case derivation re-reads the declarations, re-renders
the fixture material and re-hashes every workflow file, and
the suite's setUp methods paid it once per test — 294 tests
across ten classes in test_smoke alone, plus body sites that
derived again to select from the same population — for
definitions that cannot change inside a process. tests/helpers
gains derived_cases(): the first caller derives through
cases_mod.derive_cases() itself, and every caller gets a fresh
list of the same case objects. The setUp and read-only
selection sites across test_smoke, test_studio and test_meshset
take it; NotesTests also hands the cases its setUp derived
into its coverage() calls, ending the second derivation
inside each call. Sites whose subject is derivation itself —
a changed declaration, a patched catalog, the determinism
re-derivations — keep the direct call. No case is removed, no
verdict changes: every switched site receives the identical
definitions the direct call returned, and the loader counts
the suite's population the same before and after, 5,978.

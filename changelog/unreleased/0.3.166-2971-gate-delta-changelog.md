bump: patch
kind: fixed
ship: yes

The pre-PR gate's delta re-gate now judges the changelog entry against the change's own base diff instead of the union range since the last green marker. Entries the base landed in the interval — an assignment act numbering the pool — and the branch then merged up are no longer read as entries the change carries; the gate had refused a branch on main's own landed numbers and prescribed renaming them back, which would have un-assigned them.

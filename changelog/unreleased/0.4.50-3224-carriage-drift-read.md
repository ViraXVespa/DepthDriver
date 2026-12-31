bump: patch
kind: added
ship: yes

The pre-PR landing gate gains a store-carriage leg (issue #3224): when a branch's range touches the shipped starter template, the gate runs the standing type-drift read over each consuming store named in the new registry (design/carriage-stores.yaml — the isekai store the standing entry), measured against the branch's own template tree. A copy that has fallen behind is a miss naming the store and each missing declaration; a named store not standing on the machine is a named absence, never a silent skip — so a landing's carriage to a consuming store is verified in the landing's own course, not discovered by the consuming desk's next leg.

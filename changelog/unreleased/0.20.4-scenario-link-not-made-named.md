bump: patch
ship: yes

Scenario Apply no longer drops a link in silence (issue #1917).
When a scenario outline's link does not fit the game's relations —
the relation goes between other types than the ones the scenario
joins — Apply still creates both subjects, and the result now
carries the link it did not make as a named row in
`links_not_made`: which outline, which relation, which target,
and the reason in plain words ("this game's 'drops' goes from a
slime to a coin, not from a coin to a hero"). A link whose outline
was skipped is named the same way. The Apply preview
(`plan_apply`, the dry run) names the same rows before anything is
written, `dd scenarios apply` prints them, and the route card
(`dd scenarios show` / `find`) now prints the resolve report's
`problems`, which named the refusal all along but no surface
showed. Links that fit are made exactly as before.

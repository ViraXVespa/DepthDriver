bump: patch
ship: yes
kind: fixed

The generated pair stands regenerated against the current
GameRight generator, at live GameRight main d52c66b5. The
workflows file's classify job now installs the coupled
GameRight tree and runs the tool's own derivation
(gameright prove classify) in place of the inline copy it
carried. The committed file had fallen behind the generator's
render a second time — the #2782 regeneration rendered at an
earlier GameRight main, and the generator's output moved with
its main — so CI read the pair stale and the generated
context stood red on every pull request until this
regeneration landed (DD #2791).

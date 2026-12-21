bump: patch
ship: yes
kind: fixed

A proportion gate now refuses a null, a non-number, or a nan or inf bound in plain words that name the measure, instead of crashing the Studio as a 500 or quietly leaving the gate unable to fail (issue #1880). A band left blank stays unset. The same check covers a delta, and a minimum written above its maximum is refused.

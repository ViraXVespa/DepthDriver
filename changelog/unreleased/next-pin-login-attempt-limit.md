bump: patch
ship: yes

The studio PIN login now limits attempts (issue #1842): wrong PINs
are counted per client address, and past five failures each further
failure pauses login from that address for a wait that doubles per
failure — 30 seconds first, never more than 15 minutes. During a
pause the login refuses every attempt from the address, the right
PIN included, without comparing it, and the refusal names the wait;
a successful login clears the address's count. The pause is per
address, so a guesser on the network can never lock the owner's own
phone out.

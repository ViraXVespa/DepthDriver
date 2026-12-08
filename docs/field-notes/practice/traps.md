# Small sharp traps

Status: current
Read when: a check refusing something surprising, a client refused, odd data parsing

## The generic-only rule reaches comments

The release check refuses game-specific words anywhere in the repo — including test comments,
fixture names, and examples. A test that names a real game's character "just as an example" fails
the same as code that depends on one. Use invented names everywhere, comments included; the rule
exists so the tool can never quietly become one game's tool, and it has no "only a comment"
exception.

## An HTTP client must say who it is

A telemetry client once sent events with its HTTP library's default user agent, and the receiving
service's bot rules refused every request with a 403 that looked, from the client side, like the
service being down. Any client this project ships identifies itself properly
(`DepthDriver/<version>`). When a service refuses a well-formed request for no stated reason,
check what your client is calling itself before checking the service.

## YAML scalars are typed

In YAML data files, a bare `yes` is the boolean true, not the word "yes" — the same for `no`,
`on`, `off`, and numbers that were meant as names. A condition naming an option literally called
`yes` parsed as a boolean and was refused by the schema, correctly and confusingly. Quote scalars
that are words, especially in decision and option data where a game's author might name anything.

## A killed job can leave a trap behind

A background job that dies mid-run can leave its files in the "running" state, and a later sweep
may then re-execute it silently — which once made live numbers gathered mid-flight untrustworthy:
runs nobody had asked for were mixed into the evidence. When measurements look wrong, first
check that every run in the set was actually requested, and treat figures gathered while another
job was crashing as suspect until re-gathered cleanly.

bump: minor
ship: yes
kind: added

The export gains the delivery-target seam, and a surface an agent
can drive (issue #2313). A send (Store.send) now dispatches on
targets — data declaring a name, the subject types and sections it
reads, an output spec, a writer, and a check — and the project's
[export] targets list names the targets one send writes. Two targets
stand: godot (the subject export and index, exactly the documents of
the export contract) and plain-files (one folder per subject under
depthdriver/deliveries/ holding the standing copies of the subject's
approved pictures for the chosen areas, plus a manifest naming them;
the folder lands whole or not at all). A target whose writer or
check fails is named in plain words in the send's report, left out
of the subject's sent record, and removes nothing another target
wrote; the store subject records each send in a new `sent` list
beside `exported_at`. With no targets list, a send writes the Godot
export alone, as before. The unread [export] `target` key is
removed — from the template, from Game.export's defaults, and from
the config schema — not read, not aliased. New surfaces drive the
send from outside: `dd data export-send <type/id>...` and the MCP
`export_send` tool, so the contract-complete export tree is
reachable without the studio (the workaround Attempt 001 delivered
by hand is retired).

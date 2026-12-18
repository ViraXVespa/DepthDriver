bump: patch
ship: yes
kind: fixed

Files saved by ordinary Windows tools load again (issue #1855). A
game file carrying a byte-order mark — the UTF-8 mark Out-File
-Encoding utf8 and older Notepad write, the UTF-16 mark PowerShell's
`>` and Out-File write by default — is the same file: the game config
and the hardware profiles read through utf-8-sig, as the host file
already did, and every YAML read (yamlio) honours a leading UTF-8,
UTF-16 or UTF-32 mark, so a type file saved as UTF-16 loads as its
unmarked twin instead of crashing every command with a decode
traceback. The tolerance is the mark only, at the very start of the
file: a file in an encoding no mark explains is a problem in plain
words ("is not UTF-8 text (saved as UTF-16?) — save it as UTF-8 and
try again"), never a traceback and never a silently emptied game, and
a genuinely malformed file still refuses as it did. A surgical edit
to a marked config (a model pick, the style pack, style LoRAs) reads
the mark and writes plain UTF-8 back, retiring it, and the migration
scan reads the config with the same tolerance — another encoding
there is a warning that the file was not upgraded, not a traceback.

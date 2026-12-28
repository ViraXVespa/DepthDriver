bump: patch
kind: changed
ship: no

- The laptop queue's submit preflight now distinguishes declared read targets from staged inputs (DD #3018). A job's text declares the paths it merely reads in `# lq-reads: <path>` comment lines; the preflight names each declaration and its standing on the laptop and never refuses on a declared read's absence, while undeclared named paths stand as staged inputs exactly as before. The laptop-queue protocol carries the act for a refusal on a legitimate path: the refusal is named on the course's record and cured in the open by declaring — never by rewriting a path to hide it from the scanner.

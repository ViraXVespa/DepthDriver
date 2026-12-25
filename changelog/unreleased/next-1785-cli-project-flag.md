bump: minor
kind: changed
ship: yes

- The project flag's stated form is `--project`, with `DD_PROJECT` as the stated environment variable (DD #1785, piece 1 of the de-gaming rework): every `dd` command's `--game` flag gains `--project` beside it and the help reads "the project folder"; `find_game` reads `DD_PROJECT` before `DD_GAME`. `--game` and `DD_GAME` keep working as aliases under the compatibility approach. The CLI's own copy follows: `dd init` sets up a project, the doctor heads its game half "This project", and the parser's description no longer assumes game art.

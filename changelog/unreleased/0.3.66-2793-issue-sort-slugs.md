bump: patch
ship: no
kind: fixed

The issue sorter's event job passes again (issue #2793). Its settings (.github/issue-sort.yml) carried the template rows in the retired local form — the code-map system names (Bench, Catalog, Setup, Style, ComfyUI client) — but the carried sorter that replaced the local one (#2478) reads each template row's value as a row slug, so the job raised on the first value, 'Bench', and failed on every issue event. The five values now state the slugs of the same systems (bench, catalog, setup, style, comfyui-client), each verified against design/code-map.md's row set, and the settings' header comment states the form the values stand in.

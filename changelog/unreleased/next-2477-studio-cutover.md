bump: minor
ship: yes
kind: changed

The studio stands in one form: every surface — Home, Jobs, Build, the making loop, the judging loop, Coverage, Benchmarks, Hardware, Model setups and Feedback — now lives in the new app, and the old web studio tree is deleted. The serving shell serves the app alone; the root address redirects into it. One recorded exception rides this landing: the rebuilt app bundle travels in the same pull request as its sources, against the usual rule that the bundle lands alone afterwards — the cutover's sources cannot merge ahead of the bundle their own end-to-end suites serve, and the bundle cannot land ahead of sources that are not on the main line yet. The carriage judge carries the allowance, keyed to this landing and expiring with it, and the bundle it carries is proved to be exactly what this change's sources build.

# What is DepthDriver?

DepthDriver is an operations layer for AI media production, built to be driven by an agent. Its centre is a store of subjects: one record per subject, carrying that subject's features, style lock, and references, so a character or object stays the same subject across every image and video made from it. Around that store stand the surfaces an agent and a human work through — and a human stays in charge of what ships.

It exists because media generation on its own has no memory and no one accountable for the result. DepthDriver gives the work both: the subject record is the memory, and the human review is the accountability. Production runs by two routes. An agent can drive the pipeline with its own tools — that route is proved, in daily production. Or DepthDriver's local AI generates on the user's own GPU, through saved workflows — built in, with its results still arriving as proof rather than standing as the premise.

What stands in the repo: the subject store and its schema; an MCP server, the tool surface an agent calls directly; the `dd` command line, its sibling surface for humans and scripts; the Studio, a plain-words review surface where a human approves work; a deterministic imaging toolkit; the generation backends behind both routes; Smoke, the case-based verification system whose recorded verdicts are the proof behind the project's claims; video, audio, and mesh pipelines; export into game projects; a brand system; benchmarks; and health marks that record every model and workflow as Working, Broken, or Untested — the machinery behind the claim that it tells you what's broken.

DepthDriver is one of three sibling projects. It produces the content games and other media ship with, and it runs on the working discipline GameRight carries.

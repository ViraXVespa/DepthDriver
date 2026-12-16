bump: patch
ship: yes

The MCP server's list operations now all page the way the design contract (design/mcp-server.md) says: flags, conditions, refs_families, refs_rules, refs_associations, refs_fills, voice_rules, catalog_types, smoke_coverage, bench_report and status each take limit and offset and answer with the page beside its total, instead of returning whole dumps. Operations whose list is bounded by their own ask — one subject's own, or the account of the call's own act — are named as exemptions in the contract, and the MCP doc guard now holds the registry to the split: a list operation that is neither paged nor a named exemption fails the check.

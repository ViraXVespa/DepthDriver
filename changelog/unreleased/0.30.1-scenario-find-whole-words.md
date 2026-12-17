bump: patch
ship: yes
kind: fixed

Scenario find now matches the way design/scenarios.md §5.7 words it (issue #1912): as words. An `asks` phrase counts only when its words stand whole and in order in the request, so "hero and coin" no longer fires inside "superhero and coins"; and the label test compares content words only — a small filler set ("a", "the", "who", "of", "and" and their kin) is dropped from both sides before the shared-words count, so a label like "A hero who carries a coin" no longer matches any request that happens to contain "a" and "who". Ranking, the three-match cap and the no-match fallback to starting from a type are unchanged, on all three surfaces that share the function (`dd scenarios find`, the Studio's "Start from a scenario" card, MCP `find_scenarios`).

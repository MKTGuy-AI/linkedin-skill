# Ideal customer profile (template)

- filled: no

Who the company sells to. Read by `scripts/takes.py` (author tiers when ranking
posts, and the warm-lead filter) and offered to `linkedin-engager-analytics` as
its starting ICP, which it confirms with you before use. Until a title or keyword
is filled in below, nobody is tiered as a prospect and no warm leads are drafted.

Comma-separated lists. Matching is case-insensitive on whole words in a person's
title, company and headline.

- titles: [e.g. facilities manager, energy manager, building owner, hvac contractor]
- seniority: [e.g. director, vp, owner, head of]
- industries: [e.g. property management, healthcare, education, construction]
- keywords: [words in a headline that mark a fit, e.g. building performance]
- exclude: [e.g. student, recruiter, sales representative]

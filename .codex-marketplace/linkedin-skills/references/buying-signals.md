# Buying signals

Which posts are worth a comment *now*. A post that matches a company position is
an opportunity; a post that also shows someone deciding, evaluating or hurting is
a buying signal, and its value decays by the hour. The take finder
(`lib/positions.py`, `scripts/takes.py rank`) detects these signals in the post
text and ranks signal posts above plain topic matches while their window is open.
The groups and windows below are the ones the code uses (`SIGNALS` in
`lib/positions.py`); `tests/test_positions.py` fails if a signal named here is
missing there.

The windows follow the published signal-to-action timing that social-intent
monitoring playbooks use (LeadMagic `social-intent-monitoring`, 2026: a
recommendation request is worth answering within about 2 hours, a stated problem
within 12). They are starting points: tune them from the per-signal results in
`takes.py report --by signal`.

## The taxonomy

| Signal | What the post says | Window | Boost | Best response |
|---|---|---|---|---|
| `recommendation-request` | asks the network for a vendor, tool, contractor or approach: "any recommendations for", "who do you use for", "looking for a" | 2h | high | answer the question first, with the specific criteria a good choice meets (B8 thinking); name nobody's product, yours included |
| `evaluation` | comparing options, switching, replacing: "vs", "alternatives to", "switching from", "replacing our", "evaluating", "shortlist" | 24h | high | the one criterion people forget when comparing; a field fact from a position |
| `problem-statement` | names a pain in the company's territory: "struggling with", "keeps failing", "biggest headache", "can't figure out", "complaints about" | 12h | medium | T8 Position Bridge: the cause the company sees most often, with its proof |
| `initiative` | a project starting or a budget forming: "kicking off", "RFP", "planning our", "budgeting for", "next phase", "breaking ground" | 48h | medium | what goes wrong at that stage of such projects (B5 field note thinking) |
| `competitor` | names a competitor (from `--competitors`) | 48h | medium | never attack the competitor; add the criterion that matters, or stay out |
| `hiring` | hiring for a role that implies the need: "hiring a", "we're looking for a ... manager", "join our ... team" (paired with a position topic) | 5 days | low | congratulate the growth and add one thing the new hire will face; never pitch a hiring post |
| `growth-event` | funding, expansion, new site, acquisition, award: "raised", "Series", "expanding to", "new facility", "acquired" | 7 days | low | a reaction, or a short note about the next problem that growth brings |

The ranking score before boosts is 0.35 position fit + 0.15 freshness + 0.1
thread size + 0.3 author ICP tier + 0.1 reactions per hour: who is posting
weighs more than how well the words match.

Boosts: high +0.20, medium +0.12, low +0.06 to the ranking score while the post
is inside the window; a quarter of that once it is past. Several signals in one
post count once, the strongest.

## How signals change the action

- A signal post needs less topical fit to earn a comment (fit 0.25 instead of
  0.5): someone asking for a recommendation in the company's field is worth
  answering even when the words do not match a position exactly.
- A signal post whose window has closed is ranked like any other post, plus the
  small remainder of its boost.
- Sensitive posts are skipped before signals are read: a layoff post that also
  says "looking for" is still not an opportunity.

## Rules

- **Answer the post, not the pipeline.** A signal comment must be useful to the
  person who asked even if they never look at the commenter. No product names,
  no links, no "DM me".
- **One company voice per signal post.** If a colleague already commented on it
  (comment-log.md), the post is skipped for everyone else.
- **Signals are not a DM licence.** A buying signal makes a public, helpful
  comment the right move. A connection note or DM follows only if the person
  replies to that comment *and* fits the ICP (`linkedin-thread-monitor`, warm
  leads).
- **Competitor posts:** never criticise a competitor or their customer in a
  comment. If the only thing to say is "we do it better", stay out.

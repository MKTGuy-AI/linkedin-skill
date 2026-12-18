# B2B trust formulas

For a company (or an employee posting about their company) selling to other
businesses. The reader is not scrolling for entertainment: it is one member of
a buying committee deciding whether this company is safe to bet a budget,
a project or a reputation on. Reach still matters, but a post that wins
impressions and loses credibility is a net loss, and that committee remembers.

Used by `linkedin-post-writer` (B2B mode), `linkedin-content-planner` (B2B
edition) and `linkedin-comment-drafter --mode position`. The hook formulas in
`hook-formulas.md` (F1-F20) still apply; this file adds B1-B10 and says which F
formulas to use sparingly.

Contents
- Where figures may come from
- The buying committee
- B1-B10
- F formulas to use sparingly in B2B
- What to measure

## Where figures may come from

A figure in a B2B post must be one the company has already said in public:
its website, its own earlier posts, a published case study, a datasheet, a
press release. Not a figure from a sales deck, an internal dashboard, or memory.

- Keep the source with the figure: the URL (or post link) goes in the approval
  card next to the draft, so the author can check it in one click.
- Quote the figure the way the source states it, qualifiers included ("up to",
  "in field tests", "average across 1,200 homes"). Dropping "up to" turns a
  defensible claim into an indefensible one.
- Named customers, employees and practitioners appear only with their consent
  (published case, or the user confirms permission); otherwise describe them.
- No source on file: mark it `[SOURCE?]` in the draft, the same way the writer
  marks `[MY TAKE]`, and ask. Never round a number up or generalise a single
  case into "customers see".
- The position bank (**positions.md** in memory, built by
  `linkedin-comment-drafter --mode positions`) stores each proof with its source,
  so a draft can take both together.

## The buying committee

Every B2B post is written for one of these readers. Name it before drafting.

| Role | Asks | Wants to see | Formulas |
|---|---|---|---|
| Economic buyer (owner, GM, VP) | Is this worth the money and the risk? | outcomes in money and time, who else did it | B1, B4, B7 |
| Technical evaluator (engineer, specialist) | Does it actually work, and how? | method, test conditions, limits | B2, B3, B6 |
| Practitioner (installer, operator, end user) | Will it make my day easier or harder? | field reality, what goes wrong, how to avoid it | B5, B6, B9 |
| Procurement / risk (purchasing, compliance, ops) | What could go wrong, and who is accountable? | standards, warranties, process, track record | B3, B8 |
| Champion (the internal advocate) | Can I defend this choice to my boss? | a clear category view they can repeat | B10, B4 |

A healthy two weeks reaches every role at least once (see the planner's B2B
edition).

## B1-B10

Each: the skeleton, the role it serves, the proof it needs. Fill slots from the
Story Bank, the position bank or the company's public sources only.

### B1 — Outcome Ledger
Role: economic buyer. Proof: one outcome with its source.
```
[Customer type] in [place/segment] spent [amount/time] on [problem] last [period].
After [what changed], it was [figure] ([source qualifier]).
The part nobody budgets for: [second-order effect].
[Question a buyer would actually ask]
```

### B2 — Method in the Open
Role: technical evaluator. Proof: how a test or job is actually done.
```
How we [measure/verify/test] [thing], step by step:
1. [step with a number]
2. [step]
3. [where it can go wrong]
What this does not tell you: [honest limit].
```
The stated limit is the trust signal. Without it this is a brochure.

### B3 — Standard, Decoded
Role: technical evaluator, procurement. Proof: the standard's exact name and clause.
```
[Standard/code/certification] changed [what] in [year].
In plain terms: [one-sentence meaning].
What it means on a real [job/project]: [concrete consequence].
What it does not require: [common misreading].
```

### B4 — Before/After With the Messy Middle
Role: economic buyer, champion. Proof: a published case or post. Consent: the customer is named only if the published case names them or the user confirms permission on file; otherwise describe them ("a 40-unit property manager in Ohio").
```
Before: [specific situation, number].
After: [specific result, number, source].
The middle nobody shows: [the hard part, the delay, the surprise].
```
The messy middle is what separates a case from an ad.

### B5 — Field Note
Role: practitioner. Proof: a dated, specific observation.
```
On a [job type] in [place] on [day], we found [specific thing].
[Why it happens, one sentence.]
If you [do this job], check [specific spot] first.
```

### B6 — What We Got Wrong
Role: technical evaluator, practitioner. Proof: a real mistake and its fix.
```
We used to [practice]. It cost [specific consequence].
What changed our mind: [evidence].
What we do now: [practice]. Still unsolved: [open problem].
```
State the mistake flat (humanizer Pass 3): no "I'll be honest" frame.

### B7 — The Cost of Waiting
Role: economic buyer. Proof: a sourced figure on the cost of the problem.
```
Every [period] [problem] runs, it costs [figure] ([source]).
Most [buyers] wait until [trigger] to act.
By then [consequence]. The cheaper moment is [earlier trigger].
```
Do not manufacture urgency: no deadline that does not exist.

### B8 — Questions to Ask Any Vendor (including us)
Role: procurement, champion. Proof: none beyond domain knowledge.
```
Before you buy [category], ask any vendor:
1. [question that separates good from bad]
2. [question]
3. [question]
Our answers: [link in first comment / one line each].
```
Including your own company in "any vendor" is the point.

### B9 — Practitioner Spotlight
Role: practitioner, champion. Proof: a named person with their permission. Consent: ask the user to confirm the person agreed to be named and tagged; the approval card says "consent: confirmed by <user> on <date>". No confirmation, no name.
```
[Name], [role] at [company/crew], [specific thing they did].
Why it matters: [consequence for the customer].
What the rest of us can copy: [one practice].
```

### B10 — Category Point of View
Role: champion. Proof: one sourced figure or field pattern.
```
[Common belief in the category.]
What we see instead: [pattern, with one figure and its source].
Which means [implication for how buyers should decide].
Where this does not hold: [boundary].
```
This is the post the champion forwards. The boundary keeps it defensible.

## F formulas to use sparingly in B2B

These win reach by tension or bait. With a buying committee they can read as
manipulative, and screenshots outlive the post.

| Formula | Why it is risky in B2B | Use only when |
|---|---|---|
| F2 R.I.P. Category Obituary | declares a category dead, often the buyer's current choice | the company is genuinely replacing that category, with a sourced reason |
| F6 Comment-Gate Lead Magnet | "comment X and I'll DM you" reads as list-building | the post's stated goal is list-building, and the asset is real |
| F9 Curiosity-Gap Teaser | withholds the point; evaluators scroll past | never for a technical audience |
| F13 Bait-and-Switch Reversal | the switch can feel like a trick | the reversal is a real change in the company's practice |

F7 (Odd-Precision Money), F10 (Contrarian + Receipts), F17 (Controlled A/B),
F19 (Anecdote-Meets-Evidence) and F20 (Diverging Curves) suit B2B well; pair
them with a committee role.

## What to measure

Impressions are a weak signal for B2B. Log these with `scripts/outcomes.py`
(`--icp-engagers`, `--meetings`, `--leads`, `--profile-views`) and plan on
them (`outcomes.py report --metric icp_engagers`):

- **ICP engagers**: likers, commenters and resharers who fit the ICP
  (`linkedin-engager-analytics` with `types=("likers", "reshares")` and the
  user's ICP gives the count and the prospect list).
- **Meetings and leads** traced to a post or comment.
- **Profile views** in the 48h after.

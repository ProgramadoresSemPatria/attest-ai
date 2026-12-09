---
status: proposed
date: YYYY-MM-DD
type: software
---

# ADR NNNN: The decision as a short sentence

<!-- Copy this file to NNNN-kebab-case-title.md, take the next free number, and add one row to the index in
README.md. The title names the decision ("Candidate SQL runs in an in-memory DuckDB"), not the topic ("SQL").
`status` is `proposed` until the team agrees and the code follows it, then `accepted`; `superseded` when a later
ADR replaces it. Read README.md for the bar before writing one. `node scripts/verify-docs.ts` checks the shape. -->

## Context

What was observed, with evidence a reader can check: a file path, a BR or D-NN in docs/PRD.md, a measured number.
Name the obvious option and say why it fails here.

## Decision

In the imperative. Name the file, setting or table that carries the decision, so a reader can find it in the code.

## Alternatives

Optional; delete the section when there is none. Options that stay viable but are not chosen now. For each, say
what it offers, then the concrete trigger that would make us switch and what switching costs.

- **Name.** What it offers. Switch when (a measurable trigger); switching costs (a settings change, a migration).

## Rejected alternatives

At least one. Options ruled out. For each, say why it was tempting, honestly, then what rules it out here.

- **Name.** Why it was tempting. What rules it out here.

## Consequences

- What it costs, and what it makes harder later.
- How it fails: loudly or quietly, and in which direction (grants access or denies it, loses data or keeps it).
- For a quiet failure, how you would notice it (a metric, a log line, a test, a complaint).

<!-- When the decision is revisited, don't edit the sections above and don't write a new ADR. Append, as an H2
whose title ends at the closing parenthesis:

## Amendment (YYYY-MM-DD: what prompted it)

What changed and why. If the original claim was wrong, say so here; the reasoning above stays. H3 subsections
such as "### Rejected in this amendment" and "### Consequences of the amendment" are allowed.
-->

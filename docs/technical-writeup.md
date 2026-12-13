# Talent Market Scout — Technical write-up

The scout turns a role and location into an evidence-backed market brief. A recruiter can start in the dashboard or CLI, answer clarifying questions if needed, and export the same validated report as JSON and Markdown.

## Architecture

```text
Intake → Assess → Plan (optional approval) → Fetch → Filter → Check coverage
Assess → Clarify when needed → Reassess
Coverage shortfall → Broaden up to twice → Fetch
Coverage sufficient or retries used → Analyse → Rate → Write
```

I chose a typed LangGraph `StateGraph` because the pauses and search retry need explicit routing and durable state. `ScoutState` carries the request, answers, plan, raw results, filtered postings, evidence counts, and report. Gemini proposes the search and selects which title to query through a LangChain Adzuna tool. Python handles pagination, deduplication, and numerical aggregation. LangGraph `Send` runs bounded skill batches in parallel. Pydantic validates the report and checks that every insight’s evidence IDs resolve to postings in its source list. [Graph and state](../backend/app/agent/graph.py) · [Report schema](../backend/app/agent/brief_schema.py)

## Human in the loop

An ambiguous request routes to `interrupt()` with one to three questions. SQLite checkpoints preserve the state and pending node. The client sends `Command(resume=...)` with the same thread ID. The graph stores the answers and reassesses the full history. The optional plan approval uses a second interrupt before the jobs API is called. [Clarification and plan review](../backend/app/agent/graph.py)

## Failure modes

Title matching can miss relevant aliases. The brief reflects a sample of retained ads and snippets. Missing pay, incompatible currencies, and unknown pay periods reduce the usable salary sample. The outlook uses recent postings and named employers as a proxy for competition. Measuring candidate supply or time-to-hire needs separate data. The graph bounds search broadening to two retries, preserves partial results after provider failures, and flags missing skill batches. [Recovery rules](../README.md#failure-recovery)

## What I’d build next

I’d measure title-filter precision and recall against human-labelled samples, then add cross-source matching to reduce dependence on one job board. With licensed candidate and hiring data, I’d also test whether the outlook predicts real hiring difficulty.

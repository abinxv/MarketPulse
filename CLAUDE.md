# MarketPulse

AI research assistant over SEC filings, stock prices and news sentiment. It
retrieves evidence, computes numbers in code, and answers with chunk-level
citations. A 10-day learning and portfolio project; a research/education tool,
not investment advice.

Full plan, roadmap and learning approach: [docs/PLAN.md](docs/PLAN.md)

## Stack

Python 3.12, FastAPI, Postgres + pgvector, sentence-transformers, FinBERT,
Streamlit, Docker.

## Rules

- **"LLM reasons, code computes."** Numbers come from code, never from the LLM.
- Every claim cites a `chunk_id`.
- No causation claims (never say sentiment or news *caused* a price move).
- Type hints on all functions.
- pytest for logic.
- Claude writes all the code. At the end of each phase, hold a review: explain
  each module's purpose and key decisions, list known limitations, and give
  3–4 interview-style questions (see "Learning approach" in docs/PLAN.md).

## How to work

- Keep code simple, readable and well-structured. No over-engineering.
- Briefly explain key decisions; the user must be able to defend every line.
- Never build ahead of the current day's scope.
- Show a plan first and wait for "go" before writing files.
- Run code and tests, and fix failures, before saying something is done.

## Current status

Phase 1 done; Phase 2 next. See [docs/HANDOFF.md](docs/HANDOFF.md) for the phase plan,
setup steps, decisions and known limitations.

## Agent skills

### Issue tracker

Issues live in GitHub Issues on abinxv/MarketPulse (via `gh`). See `docs/agents/issue-tracker.md`.

### Triage labels

Default label vocabulary (needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` + `docs/adr/` at the repo root. See `docs/agents/domain.md`.
Day 0 done (Nov 15). Replanned Nov 24 to a 7-day plan (see "Revised roadmap"
in docs/PLAN.md). Nov 24 (Day 1: ingestion + schema) in progress on branch
`day1-ingestion`.

# MarketPulse handoff (2026-11-30)

Repo: `C:\Projects\MarketPulse`, branch `claude/quirky-cori-9s5osr` (pushed, at `4ec8d72`).
Read first: `CLAUDE.md`, `docs/PLAN.md`, `docs/HANDOFF.md` (setup, Phase 1 details, Phase 2 checklist).

## What happened this session

1. Ran `/setup-matt-pocock-skills`: already configured (GitHub Issues on abinxv/MarketPulse,
   default triage labels exist, single-context domain docs). Committed `docs/agents/` in `8536f3f`.
2. Explained the project to the user. Their goal: learn RAG + vector DBs, and have a
   strong AI/ML resume project. Internship applications start **Dec 1** (tomorrow).
3. **Learning split removed.** User decided Claude writes all code, including the core
   parts. `CLAUDE.md` and `docs/PLAN.md` ("Learning approach") and `docs/HANDOFF.md` updated in `4ec8d72`.
   Each phase still ends with a review: module purposes, key decisions, limitations,
   3–4 interview questions.
4. Presented the Phase 2 plan (below). **Waiting for the user's "go"**; no Phase 2 code written.

## Phase 2 plan as proposed (awaiting approval)

Steps: chunker (`app/ingestion/chunker.py`, token counts via the bge tokenizer, paragraph/
sentence boundaries, metadata kept) → `chunks` table in `app/db.py` (`vector(384)`,
`tsvector`, HNSW + GIN indexes) → new `app/ingestion/embed.py` (bge-small, batched,
idempotent; add `sentence-transformers` to requirements) → `app/ingestion/news.py`
(Finnhub company news into snapshot + `news` table, sentiment column empty until Phase 3)
→ tests → end-of-phase review, update CLAUDE.md status, commit, push.

Two recommendations put to the user:
1. **Chunk size ~450 tokens, ~60 overlap**, not the plan's 500–800: `bge-small-en-v1.5`
   truncates input at 512 tokens. If accepted, update the chunk size in `docs/PLAN.md`.
2. **Accept the cross-reference section-tagging limitation** (INTC, CVX, XOM, JPM, BAC)
   for now; text is still searchable, only section filtering misses it.

## Blockers / prerequisites

- **Docker Desktop won't start** (Postgres runs in it). Error: "initializing Inference
  manager ... remove %LOCALAPPDATA%\Docker\run\dockerInference: The file cannot be accessed
  by the system". Stale unix-socket reparse points in that folder (`dockerInference`,
  `userAnalyticsOtlpHttp.sock`); `Remove-Item` can't delete them. Try `cmd /c del`,
  `fsutil reparsepoint delete`, a reboot, or (ask first) disabling Docker Model Runner.
- **Uncommitted Phase 1 data viewer**: `ui/queries.py`, `ui/__init__.py`,
  `ui/streamlit_app.py`, `tests/test_queries.py`, `requirements.txt` (streamlit, plotly).
  After Docker works: load the snapshot (`python -m app.ingestion.load`), run pytest with
  `TEST_DATABASE_URL`, run `python -m streamlit run ui/streamlit_app.py`, check pages, commit.
- `abinotes.txt` is the user's personal notes file with uncommitted edits; don't commit it unless asked.
- **Finnhub key**: the old key was exposed in an earlier chat. User must generate a new one
  and put it in `.env` as `FINNHUB_API_KEY` (never in code).

## Suggested order for the next session

1. Get the user's answer on the two Phase 2 decisions (or "go").
2. Fix Docker → finish and commit the viewer.
3. Build Phase 2, following `CLAUDE.md` rules (type hints, pytest, commit per tested unit, push at end).

## Suggested skills

- `diagnosing-bugs`: for the Docker Desktop startup failure.
- `tdd`: for the chunker and news parsing (clear, testable logic).
- `codebase-design`: if the chunk/embed/load module boundaries need thought.
- `domain-modeling`: if terms (chunk, section, item, snapshot) need a `GLOSSARY.md`, or to record ADRs (chunk size, embedding model).
- `code-review`: before the end-of-phase review/push.
- `pr`: if the user wants a PR from this branch into `main`.

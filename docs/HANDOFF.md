# MarketPulse: Session Handoff

Give this file to a new Claude Code session (local or cloud) so it can continue
the project without the earlier chat. Read it together with `CLAUDE.md` and
`docs/PLAN.md`.

- **Last updated:** 2026-11-29
- **Branch:** `claude/quirky-cori-9s5osr` (all Phase 1 work is here, not on `main` yet)

---

## 1. Instructions for Claude (read first)

- **Current state:** Phase 1 is done, reviewed and pushed. **Next up: Phase 2.**
- **Claude writes all the code** (see "Learning approach" in `docs/PLAN.md`). At the end of each phase,
  hold a review: explain each module's purpose and key decisions, list known
  limitations, and give 3–4 "could you explain this in an interview?" questions.
- **Nothing gets cut.** The user said not to drop anything from the plan.
- **Data approach:** build on a **static snapshot** first (download once, then
  everything reads from disk). Real-time / scheduled refresh comes in Phase 7.
- **Keep the user updated** while building: what you're doing, why, and what
  they can learn from it.
- **Git:** commit after each working, tested unit. Push at the end of every
  session. Never commit `.env` or `data/`.
- **CLAUDE.md "Current status"** still says "Day 0". Update it to the current
  phase when you start working.

---

## 2. Set up on your laptop (one time)

Needs: Git, Python 3.12+, Docker Desktop (running).

Get the code:

```bash
git clone https://github.com/abinxv/MarketPulse.git
cd MarketPulse
git checkout claude/quirky-cori-9s5osr
```

If you already have the folder, run this instead:

```bash
git fetch origin && git checkout claude/quirky-cori-9s5osr && git pull
```

Create a virtual environment and install dependencies.

macOS / Linux:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Create `.env`: copy `.env.example` to `.env`, then set your real name and email.
SEC requires a contact in every request:

```
DATABASE_URL=postgresql://mp:mp@localhost:5433/marketpulse
SEC_USER_AGENT="Your Name your@email.com"
```

Start Postgres + pgvector, and create a throwaway test database:

```bash
docker compose up -d db
docker exec marketpulse-db psql -U mp -d marketpulse -c "CREATE DATABASE marketpulse_test;"
```

The DB is published on host port **5433**, not 5432: this laptop also runs a native
Windows Postgres (`postgresql-x64-19`) on 5432, which would answer instead of Docker.

**Windows: Docker Desktop won't start** ("The file cannot be accessed by the system"
on a `.sock` file or `dockerInference`): on this Windows build, leftover AF_UNIX
socket files can't be opened or deleted. Rename their folder aside and start Docker again:

```powershell
cmd /c ren "$env:LOCALAPPDATA\Docker\run" "run.old-$(Get-Date -Format yyyyMMddHHmm)"
cmd /c ren "$env:LOCALAPPDATA\docker-secrets-engine" "docker-secrets-engine.old-$(Get-Date -Format yyyyMMddHHmm)"
```

Download the snapshot (~2 min, ~380 MB into `data/raw/`), then load it:

```bash
python -m app.ingestion.snapshot
python -m app.ingestion.load
```

Run the tests (the DB test is skipped unless `TEST_DATABASE_URL` is set):

```bash
pytest
```

```bash
TEST_DATABASE_URL=postgresql://mp:mp@localhost:5433/marketpulse_test pytest
```

Run a single test:

```bash
pytest tests/test_sections.py::test_10k_keeps_body_not_table_of_contents
```

Expected after loading: 385 filings (40 10-K, 80 10-Q, 265 8-K), 21 price
series (20 tickers + SPY), 23 tests passing.

### Start Claude locally

- **Desktop app:** Claude Code → open the `MarketPulse` folder → new session.
- **Terminal:** run `claude` inside the `MarketPulse` folder.

Then say something like: *"Read docs/HANDOFF.md and start Phase 2."*

---

## 3. Phase plan (one phase per session)

| Phase | Goal | Main modules |
|---|---|---|
| **1 ✅** | Filings + prices for 20 tickers in Postgres | `db.py`, `edgar.py`, `sections.py`, `prices.py`, `snapshot.py`, `load.py` |
| **2 ← next** | Chunks, embeddings, full-text index, news | `chunker.py`, embeddings (`BAAI/bge-small-en-v1.5`) in pgvector, `tsvector` index, `news.py` |
| 3 | Sentiment: TF-IDF + LogReg baseline vs FinBERT on Financial PhraseBank (macro-F1); best model scores all news | `ml/sentiment.py` |
| 4 | Hybrid retrieval (vector + full-text, merged with RRF, filters for ticker/form/date); 50 eval questions; recall@5 | `retrieval/search.py`, `evals/questions.jsonl` |
| 5 | Cited answer generation + citation checker + citation-accuracy metric | `agent/verify.py` (pick the LLM provider here) |
| 6 | Agent loop + tools (`search_documents`, `compare_filings`, `get_prices`, `price_reaction`, `sentiment_summary`) | `agent/loop.py`, `agent/tools.py` |
| 7 | Freshness: live news tool, unexplained-move detector, scheduler, "data as of" | `search_live_news`, `find_unexplained_moves` |
| 8 | FastAPI (`/ask`, `/companies`, `/prices/{ticker}`) + Streamlit chat with Plotly price chart | `api/main.py`, `ui/streamlit_app.py` |
| 9 | CI with tests + evals, latency/token/cost logging, Docker, deploy, full eval run, README + diagram + demo | |

Project rules (from `CLAUDE.md`): the LLM reasons and code computes the numbers;
every claim cites a `chunk_id`; never claim news or sentiment *caused* a price move;
type hints everywhere; pytest for logic.

---

## 4. What Phase 1 built

The only network step is the snapshot. Everything after it reads from disk.

```
snapshot.py ──(SEC EDGAR, Yahoo)──> data/raw/  + manifest.json
load.py     ──(no network)──────> Postgres: companies, documents, sections, prices
```

| Module | Purpose |
|---|---|
| `app/ingestion/edgar.py` | SEC client. All requests go through `_get()` (User-Agent, ≤10 req/s, retries). Fetch and parse are separate so parsing is testable offline. Pages through older submissions for busy filers. |
| `app/ingestion/prices.py` | Daily prices via yfinance → one CSV per ticker. Keeps `close` and `adj_close` (use adjusted for returns). |
| `app/ingestion/sections.py` | HTML → clean text → split by "Item". Keys: 10-K `1A`, `7`; 10-Q `I-2` (MD&A), `II-1A` (Risk Factors); 8-K `2.02` etc. |
| `app/ingestion/snapshot.py` | Picks and downloads filings: latest 2× 10-K, 4× 10-Q, last 365 days of 8-K, filed on/before `AS_OF = 2026-11-27`. Prices from 2024-01-01. Writes `data/raw/manifest.json`. |
| `app/ingestion/load.py` | Loads the manifest into Postgres. Idempotent (upsert on `accession`; sections replaced per document). |
| `app/db.py` | Schema. `prices` has no FK to `companies` on purpose, so SPY (the benchmark) fits. |

Tickers: AAPL MSFT NVDA GOOGL AMZN META TSLA INTC JPM BAC GS JNJ PFE UNH XOM CVX
WMT KO DIS BA, plus SPY as the market benchmark.

### Section-splitting rules (learned from real filings)

1. Filings mention each item twice (table of contents, then body). **Keep the last occurrence.**
2. **Running page headers:** a bare label like "Item 7" followed by ≥3 *different*
   lines is a page header and is ignored (MSFT).
3. **Quoted cross-references:** if the next line continues a sentence (starts with a quote,
   punctuation or lowercase), it is not a heading (WMT).
4. **"Item" split from its number** across HTML elements is rejoined (KO).
5. **10-Qs start in Part I** even without a "PART I" line (INTC).
6. **XOM changed CIK** in 2026: `PREVIOUS_CIKS` reads both; filings listed under both are deduped by accession.

### Results

| | Risk Factors found | MD&A found | No sections |
|---|---|---|---|
| 10-K (40) | 40 | 40 | 0 |
| 10-Q (80) | 68 (other 12 genuinely have none: GS, JNJ, XOM) | 80 | 0 |
| 8-K (265) | – | – | 0 |

### Known limitations (candidates to fix later)

- **Cross-reference layouts** (INTC, CVX, XOM, JPM, BAC): the official Item 7
  heading just points elsewhere ("appears on pages 52–167"), and the real text
  lands under another item (JPM: Item 15). The text is in the DB but tagged with
  the wrong section.
- **8-K exhibits** (e.g. EX-99.1 earnings press releases) are not downloaded.
  Only the primary document is.

---

## 5. Data sources and keys

| Source | Used for | Key? |
|---|---|---|
| SEC EDGAR | Filing text | No key. Needs `SEC_USER_AGENT` with name + email. |
| Yahoo Finance (yfinance) | Daily prices | No key (unofficial; can rate-limit). |
| Finnhub | **Planned** for news (Phase 2) and live quotes/news (Phase 7) | Yes. Put it in `.env` as `FINNHUB_API_KEY`, never in code. |
| Alpha Vantage | Not used for now (only extra: ready-made sentiment scores) | Optional |

⚠️ The Finnhub and Alpha Vantage keys were pasted into a chat earlier.
**Regenerate both** before using them.

Neither Finnhub nor Alpha Vantage provides filing text, so SEC stays the source for filings.

---

## 6. Phase 2 checklist (next session)

- [ ] `chunker.py`: split each section into 500–800 token chunks with overlap;
      each chunk keeps `document_id`, `ticker`, `form`, `item`, `filed_at`, `url`.
- [ ] `chunks` table with a pgvector `embedding` column + `tsvector` full-text column and indexes.
- [ ] Embed chunks with `BAAI/bge-small-en-v1.5` (sentence-transformers).
- [ ] `news.py`: company news per ticker (Finnhub) into the snapshot + a `news` table.
- [ ] Tests for chunking (sizes, overlap, metadata) and news parsing.
- [ ] Decide how to handle the cross-reference-layout limitation (above) before chunking, or accept it.
- [ ] End-of-phase review + update `CLAUDE.md` status + commit + push.

# MarketPulse: Session Handoff

Give this file to a new Claude Code session (local or cloud) so it can continue
the project without the earlier chat. Read it together with `CLAUDE.md` and
`docs/PLAN.md`.

- **Last updated:** 2026-12-01
- **Branch:** `main` (solo project: work directly on `main`; the old
  `claude/quirky-cori-9s5osr` branch is merged)

---

## 1. Instructions for Claude (read first)

- **Current state:** Phases 1 and 2 are done. **Next up: Phase 3** (sentiment).
  Suggested order after that: 4 → 5 → 6 (the RAG core), then 7–9.
- **Claude writes all the code** (see "Learning approach" in `docs/PLAN.md`). At the end of each phase,
  hold a review: explain each module's purpose and key decisions, list known
  limitations, and give 3–4 "could you explain this in an interview?" questions.
- **Nothing gets cut.** The user said not to drop anything from the plan.
- **Data approach:** build on a **static snapshot** first (download once, then
  everything reads from disk). Real-time / scheduled refresh comes in Phase 7.
- **Keep the user updated** while building: what you're doing, why, and what
  they can learn from it.
- **Git:** commit after each working, tested unit. **Don't push: the user pushes.**
  End each session with the list of new commits. Never commit `.env` or `data/`.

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

Optional but much faster: use the GPU (NVIDIA) for embeddings. The default
`pip install` gives CPU-only PyTorch (embedding all chunks: ~2 h on CPU, ~7 min
on an RTX 3050). Swap in the CUDA build:

```bash
pip install --force-reinstall torch --index-url https://download.pytorch.org/whl/cu130
```

Download the snapshot, then load it and embed the chunks. Filings and prices
take ~2 min (~380 MB into `data/raw/`); news needs `FINNHUB_API_KEY` in `.env`
and takes ~1–1.5 h (Finnhub's free tier allows 60 calls/minute). The first
load and embed download the bge-small model (~130 MB).

```bash
python -m app.ingestion.snapshot              # or --news-only to add just news
python -m app.ingestion.load                  # documents, sections, chunks, prices, news
python -m app.ingestion.embed                 # embeddings for chunks that lack one
```

All three can be re-run safely: load skips unchanged sections, and embed only
fills missing vectors (an interrupted run resumes where it stopped).

Run the tests (DB tests are skipped unless `TEST_DATABASE_URL` is set):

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

Expected after loading: 385 filings (40 10-K, 80 10-Q, 265 8-K), 21,547 chunks
(all embedded), 21 price series (20 tickers + SPY), 249,697 news articles,
44 tests passing.

### Start Claude locally

- **Desktop app:** Claude Code → open the `MarketPulse` folder → new session.
- **Terminal:** run `claude` inside the `MarketPulse` folder.

Then say something like: *"Read docs/HANDOFF.md and start Phase 3."*

---

## 3. Phase plan (one phase per session)

| Phase | Goal | Main modules |
|---|---|---|
| **1 ✅** | Filings + prices for 20 tickers in Postgres | `db.py`, `edgar.py`, `sections.py`, `prices.py`, `snapshot.py`, `load.py` |
| **2 ✅** | Chunks, embeddings, full-text index, news | `chunker.py`, `embed.py` (`BAAI/bge-small-en-v1.5`) in pgvector, `tsvector` index, `news.py` |
| **3 ← next** | Sentiment: TF-IDF + LogReg baseline vs FinBERT on Financial PhraseBank (macro-F1); best model scores all news | `ml/sentiment.py` |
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

## 5. What Phase 2 built

```
snapshot.py ──(Finnhub)──> data/raw/news/<TICKER>.json
load.py     ──> chunks (text, tsvector) + news         (chunker.py does the splitting)
embed.py    ──> chunks.embedding  (bge-small, GPU if available)
```

| Module | Purpose |
|---|---|
| `app/ingestion/chunker.py` | Pure logic. Splits section text into sentences (paragraph breaks kept) and packs them into chunks of ≤450 bge tokens, repeating up to 60 tokens of whole sentences from the previous chunk. Too-long sentences are cut into word runs. The token counter is injected (tests use word counts). |
| `app/ingestion/embed.py` | Embeds chunks where `embedding IS NULL`, 256 per batch, committed per batch (resumable). The model reads a short header (`Company (TICKER) form, Item X: title`) + the chunk; only the chunk text is stored. Vectors are normalized. The encoder is injected (tests use a fake). |
| `app/ingestion/news.py` | Finnhub client. Key sent as a header. 7-day windows, halved while a call returns ≥200 articles (Finnhub silently caps a call at ~250). `parse_news` is pure: dedupes, converts to UTC, drops empty headlines. |
| `app/ingestion/load.py` | Now also: leaves unchanged sections alone (so chunks and embeddings survive a reload), chunks sections that have no chunks, upserts news without touching sentiment columns. |
| `app/db.py` | `chunks`: `vector(384)` + HNSW (`vector_cosine_ops`), generated `tsv` + GIN, `(ticker, form, filed_at)` index; ticker/form/item/filed_at are copied in so filtered search needs no joins. `news`: unique on `(ticker, finnhub_id)`, empty `sentiment` / `sentiment_score` for Phase 3. |

### Key decisions

- **450 / 60 tokens**, not the plan's 500–800: bge-small ignores everything past 512 tokens.
- **Token counts are exact** (checked on 500 random chunks): BERT tokenizers split on
  whitespace first, so summing per-sentence counts equals counting the whole chunk.
- **Cross-reference section tagging accepted** (see Phase 1 limitations): the text is
  still searchable; only section filters miss it.
- **Search queries must use bge's query prefix** in Phase 4:
  `"Represent this sentence for searching relevant passages: "`. Chunks are embedded without it.

### Results

- 21,547 chunks (10-K 10,778, 10-Q 10,061, 8-K 708), average ~410 tokens, max 450.
- 249,697 news articles for 20 tickers, 2025-12-06 to 2026-11-27 (news on 332–357 of 357
  days per ticker; NVDA alone has ~51k).
- Sanity check: a semantic search for "exposed to rising interest rates" returns
  AAPL and DIS Item 7A (Market Risk) chunks.

### Known limitations

- **Page-header noise** ("Table of Contents") inside some chunks.
- **Near-duplicate chunks** across years (this year's and last year's 10-K share text);
  Phase 4 retrieval may want to prefer the newest or dedupe.
- **Financial tables** become runs of short numeric lines; these chunks embed poorly.
- **Simple sentence splitter**: abbreviations like "U.S. Government" can cause a split.
- **Days with more than ~250 articles** for one ticker still lose some (can't split
  below a day): 22 NVDA days hit the cap; no other ticker does.
- **Re-chunking after changing chunk size** needs `TRUNCATE chunks` (load only chunks
  sections that have none), then a full re-embed.

---

## 6. Data sources and keys

| Source | Used for | Key? |
|---|---|---|
| SEC EDGAR | Filing text | No key. Needs `SEC_USER_AGENT` with name + email. |
| Yahoo Finance (yfinance) | Daily prices | No key (unofficial; can rate-limit). |
| Finnhub | Company news (Phase 2); live quotes/news later (Phase 7) | Yes. In `.env` as `FINNHUB_API_KEY`, never in code. Free tier: ~1 year of news, 60 calls/min, ≤~250 articles per call. |
| Alpha Vantage | Not used for now (only extra: ready-made sentiment scores) | Optional |

⚠️ The old Alpha Vantage key was pasted into a chat earlier: regenerate it before
using it. (The Finnhub key was replaced on 2026-12-01.)

Neither Finnhub nor Alpha Vantage provides filing text, so SEC stays the source for filings.

---

## 7. Phase 3 checklist (next session)

- [ ] Get Financial PhraseBank (labelled financial sentences); fixed train/test split.
- [ ] Baseline: TF-IDF + Logistic Regression; report macro-F1 on the test split.
- [ ] FinBERT (`ProsusAI/finbert`) on the same test split; compare macro-F1.
- [ ] Score every row in `news` (headline, maybe + summary) with the better model;
      fill `sentiment` and `sentiment_score` (GPU is available: CUDA PyTorch).
- [ ] Tests for the metric code and the scoring/DB update (fake model, like `embed.py`).
- [ ] End-of-phase review + update `CLAUDE.md` status + commit (the user pushes).

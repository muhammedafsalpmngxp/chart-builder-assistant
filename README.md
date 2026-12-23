# Al-Tasnim Intelligent SQL Chatbot

An **AI agentic orchestration platform** (LangGraph) that turns a natural-language question — or a
full KPI / report specification — about the Al-Tasnim drilling database (MS SQL) into a
**ready-to-run, read-only T-SQL script**. Every script is safety-checked, **test-run against the
database**, and independently verified against the request before it is returned —
over a terminal, an HTTP API, or a web chat UI ([frontend/](frontend/)).

**The answer is the SQL script itself** — not a worded summary of the rows, and not a chart. Copy it
into SSMS, a report, or a dashboard tile and run it there.

The LLM provider is configurable (`LLM_PROVIDER` in `.env`): **local** (Qwen3 via Ollama) or
**OpenAI**. **This deployment currently runs on OpenAI** — **every agent runs on
`OPENAI_MODEL`** (currently `gpt-6-luna`). `OPENAI_FAST_MODEL` is ignored. The "fast tier" flag
still exists, but only the Planner uses it, and the Planner is not used now.

## What you get: a SQL script

Ask a short question, or paste a full specification (role, source tables, parameters with
defaults, data-cleaning rules, population, flags with priorities, output columns, worked scenarios).
The assistant follows the specification **exactly** — it adds nothing and relaxes nothing — and
returns one script in a fixed house style:

```sql
-- <title of what the script returns>

DECLARE @start_date DATE = DATEFROMPARTS(YEAR(GETDATE()), 1, 1);   -- the request's parameters,
DECLARE @end_date   DATE = CAST(GETDATE() AS DATE);                -- with its stated defaults
DECLARE @mode       VARCHAR(10) = 'total';

SET NOCOUNT ON;

DROP TABLE IF EXISTS #Periods, #Pop;                               -- only for multi-step logic

SELECT ... INTO #Periods FROM [AlTasnimBI].[dbo].[fn_GetPeriods](CASE @mode ... END, @end_date, @mode) ...;
SELECT ... INTO #Pop     FROM [AlTasnimBI].[well].[well_master] wm ...;

SELECT p.period_label AS [Period], COUNT(...) AS [Result_Name]     -- ONE final, row-returning SELECT
FROM #Periods p LEFT JOIN #Pop w ON ...
GROUP BY p.seq, p.period_label
ORDER BY p.seq;
```

A simple question gets a small script — a title, `SET NOCOUNT ON;` and one `SELECT`:

```sql
-- Well Count

SET NOCOUNT ON;

SELECT COUNT(*) AS [Well_Count]
FROM [AlTasnimBI].[well].[well_master] wm;
```

Notes:
- **Every question runs the full pipeline.** There is no fast mode: the Verifier always checks the
  script rule by rule against the specification (operators, day counts, priorities, output columns,
  worked scenarios) and checks the test-run result is plausible (e.g. a cumulative series never
  decreases).
- A script that runs but could not be fully verified is still returned, headed by a
  `-- ⚠ NOT FULLY VERIFIED` comment.
- **Export** (Excel / Word) downloads the result of that same script.
- The prompts are general: nothing in the code is specific to one KPI. The mandatory script format
  (header and periods, clean dates, cluster / plant filter, KPI miss reason) is defined in
  [`backend/domain/chart.md`](backend/domain/chart.md); one full script in
  [`backend/domain/few_shots.md`](backend/domain/few_shots.md) shows the blocks working together.

## How it works — agents vs. nodes

A LangGraph state machine coordinates **11 steps**. **7 are LLM agents** (only 4 of them — Clarifier,
SQL Author, Verifier and, in a long chat, Memory — actually run today). **4 are deterministic code, with no AI involved** — the
start step, the safety check, the quick schema check and the database call always behave the same
way for the same input, on purpose. There is **no routing agent, small-talk agent or chart step**:
every message goes to the SQL Author, because the deliverable is always a SQL script. The one
exception is a request with more than one meaning: the **Clarifier** asks which one is meant first.
Set `CLARIFIER_AGENT=0` in `.env` to leave the Clarifier out.

**🤖 Agents (use the LLM)**

| Agent | Role |
|---|---|
| **Memory** | Keeps the current chat within `MEMORY_MAX_TOKENS` before any agent reads it (see [Working memory](#working-memory)). Code does the trimming; the LLM is called only when old turns leave the transcript, to update a short summary. If that call fails, the previous summary is kept |
| **Clarifier** | Reads every message first and works out what it could mean, using the business rules, the schema and [`backend/domain/clarify.md`](backend/domain/clarify.md) (notes on which words are settled here and which are not). When two or more meanings with different figures are left, it ends the turn with a question and choices it writes for that message; the user picks one or types their own. It judges the joined request again after every answer and keeps asking, one thing at a time (at most 4 in a row), until one meaning is left. It never asks about cluster, plant or dates: every script has filters for those. Otherwise the message passes through untouched. If the check itself fails, the message goes on as if it were clear |
| **Planner** | ReAct controller — kept in the graph but not used now (`multi_step` is always false: one script handles multi-step logic with #temp tables) |
| **SQL Author** | Writes one read-only T-SQL **script** in the house style, following the request or specification exactly (knows the schema, business rules, allowed functions, few-shots). A message that asks for no data (e.g. "hi") gets a one-line script returning a short prompt to describe the data needed |
| **Analysis** | Kept in the graph but not used now (`needs_analysis` is always false: every calculation is written into the script) |
| **Verifier** | Independent reviewer — checks the executed script against the request rule by rule and its test-run result for plausibility; a rejection sends one concrete fix back to the SQL Author |
| **Synthesizer** | Returns the executed script verbatim as the answer (no LLM call, so not a character can change). Only when no script could be produced does it write a short, honest message |

**⚙️ Nodes (pure code — no AI)**

| Node | Role |
|---|---|
| **Prepare** | First step of every turn: resets the per-turn state and marks a message as a follow-up whenever the chat has earlier turns (so "change the default to monthly" edits the previous script) |
| **Validator** | Hard read-only safety gate — allows only safe script statements (see [Safety](#safety)) and only allow-listed tables and functions; blocks writes/DDL/`EXEC`/`sp_`/`xp_`/`OPENROWSET`/`OPENQUERY`/control flow — ignoring any keyword that appears only inside a quoted string, since data is not a command |
| **Executor** | Test-runs the approved script read-only (skipping to its final result set), capped at `MAX_ROWS`, with a timeout |

Key loops — every one is bounded, so a turn always finishes:
- **Self-correction** — a query rejected by the Validator or failing in the database is fed back
  to the SQL Author and rewritten, up to `MAX_SQL_RETRIES`.
- **Verification retry** — separately, the Verifier can send the SQL Author back to rewrite a
  query whose *data* doesn't support answering the question, up to `VERIFY_RETRIES`. This budget
  is deliberately **separate**: sharing one counter let unrelated syntax errors earlier in a turn
  leave the Verifier with no rewrites available.
- **Repeat guard** — if the SQL Author re-emits a query already run this turn, the graph
  short-circuits straight to the answer. Identical SQL returns identical data, so re-validating,
  re-executing and re-verifying it cannot change the verdict — it only burned time (72s observed).
- **Multi-query (ReAct)** — the Planner can gather data across several queries (up to
  `MAX_QUERIES`) for multi-part questions.

**Rejected data is never silently discarded.** If verification fails and the retry budget is
spent, the retrieved rows are kept and the answer is written from them **with a mandatory caveat**
telling the user the figures could not be fully verified. `ChatResponse.verified` (and the `done`
SSE event) carry the same fact as a boolean, so a client can flag it without parsing prose.

The Verifier runs *before* the Synthesizer, not after. That's deliberate: it means a rejection can
trigger an actual fix (new SQL, new data), not just a reworded answer built on data that was
already wrong — which the Synthesizer would have no way to truly correct. The trade-off: nothing
independently re-checks the Synthesizer's finished wording afterward, so the Synthesizer runs
exactly **once**, as the last reasoning step before the answer goes out.

## Working memory

The agents remember the **current chat only**. A new chat starts empty, and nothing is carried from one
chat to another.

- **Short chat** — every turn is shown to the agents word for word, however many there are.
- **Past 80% of `MEMORY_MAX_TOKENS`** — older scripts shrink to their title; the newest two stay whole.
- **Still too long** — the oldest turns leave the transcript. Each becomes one line (what was asked →
  what came back), and an LLM call updates a short summary: active task, current state, constraints,
  decisions, open work. The last script and a clarification still going on always stay complete.

The summary is given to the agents as background: the current message always wins. A script that has left
the transcript cannot be edited any more, only written again. Token counts are estimated from the text
length. The code is in [`nodes/memory.py`](backend/app/graph/nodes/memory.py); the design follows the
working-memory layer of [QwenPaw](https://github.com/agentscope-ai/QwenPaw).

## The flow, start to finish

```
question
   │
   ▼
Prepare            (no LLM: reset turn state)
   │
   ▼
Memory             (long chat only: fold old scripts, summarise old turns)
   │
   ▼
Clarifier ──► more than one meaning? ──► asks the user, turn ends (the choice is the next message)
   │ clear
   ▼
SQL Author ──► Validator ─────────────────► Executor
   ▲              │                             │
   └────retry─────┴────────────retry────────────┘   (validation / DB error, up to MAX_SQL_RETRIES)
   │                                            │
   │                                   Verifier
   └──────retry (script doesn't implement ───────┤
          the request, up to VERIFY_RETRIES)  approved
                                                 │
                                                 ▼
                                Synthesizer → the executed script, verbatim
```

In plain words: the **Clarifier** first asks the user when a request could mean more than one thing.
A clear request goes on to the **SQL Author**, which writes one script. The
**Validator** checks it is read-only and uses only allowed tables and functions, and the
**Executor** test-runs it against the database. The **Verifier** then checks the
script against the request rule by rule (and its result for plausibility); if something is wrong,
that goes back to the **SQL Author** with one concrete fix. Finally the **Synthesizer** returns the exact script that was executed.
Every retry loop has a hard limit, so the turn always finishes. (The Planner and Analysis agents are
still in the graph's code but are never reached: one script holds all the logic.)

## Prerequisites

- **Python 3.10+**
- **An LLM provider** — set with `LLM_PROVIDER` in `.env`:
  - `openai` — **this deployment's current setting.** Needs `OPENAI_API_KEY`; no local model to
    install. `OPENAI_MODEL` is used by every agent; `OPENAI_FAST_MODEL` is ignored.
  - `local` — Qwen3 (or any pulled model) via **Ollama**, running locally:
    ```
    ollama pull qwen3.6:35b-a3b
    ollama list
    ```
- **Microsoft ODBC Driver 17 or 18 for SQL Server** installed.
- Network access to the SQL Server configured in `.env`.
- **Node 18+** — only for the web UI (`frontend/`). The backend and CLI do not need it.

## Setup

```bash
cd Al-Tasnim-chatbot/backend
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements.txt
# copy .env.example to .env and fill in DB + model settings (a .env is already provided).
```

> This installs the voice packages too (~183 MB). Voice stays **inactive** until you also install
> ffmpeg and run `python scripts/setup_voice.py` — see [Voice](#voice-optional-speak-a-question-hear-the-answer).
> Until then the mic simply never appears and nothing else is affected.

## Run

All backend commands run from the **`backend/`** directory.

```bash
python main.py
```

Type questions, e.g.:
- `which wells are completed?`
- `list the number of wells per project`
- `which live wells missed their expected rig-on date?`
- `predict which live wells may miss their completion date and give a risk score`

Commands: `reset` clears the conversation; `exit` / `quit` leaves.
Each answer shows the **SQL that was generated** and the response.

## HTTP API

The same agent graph, prompts, guards and DB layer are exposed over HTTP. The terminal CLI
(`python main.py`) still works unchanged.

```bash
cd backend
python serve.py                 # or: uvicorn app.api.main:app --port 8000
```

Interactive docs: **http://localhost:8000/docs**

### Endpoints

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/chat` | Ask a question. `{question, history?, memory?, include_sql?}` |
| `POST` | `/api/chat/stream` | Same, as Server-Sent Events (progress + final answer) |
| `POST` | `/api/export` | Download an answer's data as Excel or Word |
| `GET` | `/api/health` | Liveness (always 200 while serving) |
| `GET` | `/api/ready` | Readiness — DB reachable, schema loaded (503 if not) |
| `GET` | `/api/info` | Non-secret config: provider, model, database, limits |
| `GET` | `/api/voice/status` | Whether voice is available (503-free; never loads a model) |
| `POST` | `/api/voice/transcribe` | Speech → text. Raw audio body, returns `{text}` |
| `POST` | `/api/voice/synthesize` | Text → speech. `{text}` in, WAV bytes out |

> The three `/api/voice/*` routes exist only when the optional voice packages are installed —
> see [Voice](#voice-optional-speak-a-question-hear-the-answer). Without them they report
> unavailable and nothing else changes.

### Example

```bash
# one-off question
curl -X POST http://localhost:8000/api/chat   -H "Content-Type: application/json"   -d '{"question":"how many wells are there?"}'
```

The API is **stateless**. For a follow-up, the client replays the previous turns:

```json
{
  "question": "now list 5 of them",
  "history": [
    {"user": "how many wells are there?", "assistant": "There are 587 wells."}
  ],
  "memory": null
}
```

In a long chat the response carries a `memory` object. Keep it with the chat, send it back unchanged with
the next question, and leave the oldest `memory.turns` turns out of `history`: they are in the memory now.
A client that ignores it still works, but a long chat is then summarised again on every question.

`include_sql` defaults to **false** so end users never see SQL or raw rows; set it to `true`
for a developer/admin view.

### Export (download an answer's data)

Every chat response that retrieved data carries an **`export_token`** — an opaque, signed handle
for the query behind that answer. Post it to `/api/export` to download the data as a file:

```bash
curl -X POST http://localhost:8000/api/export \
  -H "Content-Type: application/json" \
  -d '{"token":"<export_token from the chat response>","format":"xlsx"}' \
  -OJ
```

| Field | Meaning |
|---|---|
| `token` | The `export_token` from that answer. Required. |
| `format` | `xlsx` \| `docx` (default `xlsx`) |
| `question` | Optional — used for the file name and document title |
| `answer` | Optional — embedded as a preamble in `docx`; ignored for `xlsx` |
| `verified` | Pass the response's `verified` flag; `false` stamps an "indicative" note in the file |

**The file contains every row — `MAX_ROWS` does NOT apply.** That deliberate difference is the
whole point: `MAX_ROWS` limits how many rows reach the *LLM prompt* (a token-cost control), which
is why a chat answer says *"showing the first 20 of 40"*. An export has no LLM in it, so it
re-reads the full result. Ask for 40 rows and the chat shows 20 while the file holds all 40.

`export_token` is `null` on any turn that ran no script — so a client can gate an Export button on its presence alone, with no route check. When the request had more than one meaning, `route` is `"clarify"` and `clarify` holds `{question, options: [{label, request}]}`; send the chosen option's `request` as the next `question` (`answer` has the same as text). It is
also sent regardless of `include_sql`, since the token is opaque and reveals no internals.

**Why a token instead of just posting SQL.** The chat pipeline only ever runs SQL its own SQL
Author wrote, against a schema that hides `EXCLUDED_TABLES` / `EXCLUDED_COLUMNS`. If this endpoint
took raw SQL, that guarantee would be gone — the SELECT-only validator blocks writes but does not
restrict *which* tables may be read, so a caller could pull a deliberately-hidden table. The token
is HMAC-signed with `EXPORT_SECRET`: a valid signature proves this server authored that exact SQL,
and anything forged or tampered with is refused with a `400`. Signing is stateless (no server-side
token store), so it works unchanged across multiple workers.

**The two formats differ by intent, not just extension:**

- **`xlsx`** — the data. Every row, up to `EXPORT_MAX_ROWS` and the `.xlsx` format's own
  1,048,576-row sheet limit. This is the format for "give me everything".
- **`docx`** — a readable document: the answer's narrative, then the data as a real Word table.
  Capped at 5,000 rows because it is a document format, not a data format.

Any cap that is hit is always disclosed in the file itself, never silently applied.

The Word narrative is the answer's **prose only**. The Synthesizer usually formats results as a
markdown table, and that table is deliberately stripped from the preamble — the document renders
the same rows properly as a Word table immediately below, so keeping both would print every
result twice (once as unreadable pipe-separated text). Headings, bullets and numbered lists are
converted to real Word styles, and the answer's "you can download this using the Export option"
line is dropped, since inside the downloaded file it has nothing to point at.

### Configuration

| Env var | Default | Meaning |
|---|---|---|
| `API_HOST` / `API_PORT` | `0.0.0.0` / `8000` | Bind address |
| `API_RELOAD` | `false` | Auto-reload (development only) |
| `API_KEY` | *(blank)* | Blank = open (local dev). Set it and every request must send `X-API-Key` |
| `CORS_ORIGINS` | `*` | Comma-separated allowed origins for a browser UI |
| `EXPORT_MAX_ROWS` | `1000000` | Upper bound on rows written to an export file. Independent of `MAX_ROWS` |
| `EXPORT_QUERY_TIMEOUT` | `600` | Seconds. Export re-reads the full result, so it does not inherit `QUERY_TIMEOUT` |
| `EXPORT_TOKEN_TTL` | `86400` | Seconds a download link stays valid (24h) |
| `EXPORT_SECRET` | *(blank)* | Signs export links. **Set this** — blank means a random per-process key, which breaks links on restart and fails entirely when `API_WORKERS > 1`. Generate: `python -c "import secrets; print(secrets.token_urlsafe(48))"` |

### Notes and limits

- **A turn takes ~20-50s** (the agent makes several sequential LLM calls). Use
  `/api/chat/stream` so the UI can show progress instead of appearing frozen.
- The graph is synchronous, so each turn runs in a **worker thread** - the event loop stays
  free and requests are handled concurrently.
- **Stateless** - no server-side session store, so you can run multiple workers or instances
  freely. The client owns the conversation and sends it in `history` and `memory` (see
  [Working memory](#working-memory)).
  Nothing is ever written to the analytics database, which stays read-only.
- Before exposing this beyond localhost: set `API_KEY`, restrict `CORS_ORIGINS`, put it behind
  TLS, and switch the database login to a **read-only** account.

## Web UI (dev-3.0)

A React + Vite front end in `frontend/`. It talks to the API only — no business logic lives in
the browser.

```bash
cd frontend
npm install
npm run dev            # http://localhost:5173
```

The Vite dev server proxies `/api` to `http://localhost:8000`, so **start the backend first** and
you never hit CORS in development. Run both at once (two terminals):

```bash
cd backend && python serve.py
cd frontend && npm run dev
```

An **Export** control appears under any answer whose script returned data, offering Excel and
Word. It downloads the **complete** result even
when the message itself shows a capped preview — see [Export](#export-download-an-answers-data).
When a result *is* capped, the answer says so and mentions the Export option; a complete answer
does not.

## Charts

**Removed from the pipeline.** The assistant's deliverable is the SQL script, so there is no chart
step and the API's `chart` field is always `null`. A request that mentions a chart or tile is
answered with the SQL that feeds it — a label column plus value columns, grouped and ordered. (The
frontend's chart renderer is still in `frontend/src/components/`, unused, and the `chart` field is
kept in the API response so existing clients keep working.)

## Voice (optional) — speak a question, hear the answer

Press the mic, ask out loud, and the answer is read back. **Voice is a wrapper, not a pipeline
change:** speech becomes text, that text goes through the *exact same* `/api/chat/stream` flow
(Prepare → Clarifier → SQL Author → Validator → Executor → Verifier → Synthesizer), and the finished
answer text is turned back into audio. Retrieval, SQL generation and answering are identical
whether the question was typed or spoken. A **typed** question is never spoken back.

```
🎤 → /api/voice/transcribe → text → the normal chat flow → answer → /api/voice/synthesize → 🔊
```

### Setup (one time)

The Python packages come with the normal install — `faster-whisper` and `piper-tts` are in
`requirements.txt` (~183 MB). Two things still cannot come from pip:

```bash
# 1. ffmpeg — decodes the browser's recording to 16 kHz mono WAV (a system tool, not pip)
winget install Gyan.FFmpeg        # Windows
# sudo apt-get install -y ffmpeg  # Debian/Ubuntu

# 2. the Piper voice file (~60 MB) + pre-fetch the speech model
#    run this FROM the backend/ folder
python scripts/setup_voice.py
```

> **Windows: open a NEW terminal after installing ffmpeg.** winget edits the PATH, and a shell
> that was already open keeps the old one — `ffmpeg -version` will still say "not recognized" and
> voice will report unavailable even though everything is installed correctly.

**Optional, NVIDIA GPU only** — CTranslate2 needs cuBLAS/cuDNN, which the driver alone does not
ship. These are ~2 GB, which is why they are not in `requirements.txt`:

```bash
pip install -r requirements-voice.txt     # nvidia-cublas-cu12 + nvidia-cudnn-cu12
```

Skipping them is safe: the code detects the missing CUDA runtime, **falls back to CPU by itself**
and logs one warning. Measured on an RTX 6000 Ada — **0.66 s** per utterance with them, **2.7 s**
without.

### Turning it off

Installing the packages does not force voice on. Until ffmpeg *and* the voice file are present,
`/api/voice/status` reports unavailable, the mic never renders, and every other endpoint behaves
exactly as before. `VOICE_ENABLED=0` does the same deliberately. Nothing in the chat pipeline is
aware voice exists either way, and no pinned version in `requirements.txt` moves.

### Models

| | Model | Size | Notes |
|---|---|---|---|
| Speech-to-Text | **faster-whisper** (CTranslate2) | 138 MB – 2.9 GB | Auto-downloads on first use |
| Text-to-Speech | **Piper** (voice set by `TTS_MODEL`) | ~60 MB each | Auto-downloads on first use |

### Changing the voice

Set `TTS_MODEL` in `.env` and restart the server — that is the whole procedure. If the voice is
not on disk yet it is downloaded automatically the first time it speaks (~60 MB, once).

| `TTS_MODEL` | Voice | Accent |
|---|---|---|
| `en_US-ryan-medium` *(default)* | male | US |
| `en_US-lessac-medium` | female | US |
| `en_GB-alan-medium` | male | British |
| `en_GB-cori-medium` | female | British |

```bash
# backend/.env
TTS_MODEL=en_GB-cori-medium
```

A name that is not in the list is rejected at `/api/voice/status` with the valid names listed,
rather than failing later with a missing-file path. To add another Piper voice, put its Hugging
Face path in `app/voice/voices.py` — that one catalogue is used by both the server and
`setup_voice.py`, so they can never disagree about which voices exist.

`python scripts/setup_voice.py` pre-downloads **all four**, so switching later needs only a
restart with no wait.

`STT_MODEL=auto` sizes the speech model from the hardware, so one build runs everywhere:

| Hardware | Model chosen |
|---|---|
| GPU ≥ 8 GB VRAM | `large-v3` |
| GPU ≥ 4 GB VRAM (e.g. RTX 3050 laptop) | `small` |
| No GPU | `base` |

Pin it explicitly with `STT_MODEL=small` if you prefer. faster-whisper was chosen over a
PyTorch-based ASR precisely because one code path serves GPU *and* CPU, its smaller sizes fit a
4 GB laptop card, and it installs 13 packages instead of ~70 (no torch).

To test in terminal use: curl http://localhost:8000/api/voice/status

### Requirements and limits

* **The microphone needs a secure page.** Browsers expose `getUserMedia` only over **HTTPS or on
  `localhost`**. Opening the app at `http://<lan-ip>:5173` silently disables the mic — everything
  else keeps working, and the UI says so rather than failing quietly. This is a browser rule, not
  something the code can bypass.
* **Domain vocabulary is hard for any general speech model.** Terms like `FLAF`, `PDO`, `WBS` and
  identifiers such as `3522-CSG0602-961922` are frequently misheard. Check the transcript that
  appears as your question before trusting an answer to a spoken query.
* Long answers are split at sentence/clause boundaries before synthesis — `en_US-ryan-medium` is a
  fast voice that slurs a single over-long utterance, and answers here are often long lists.

## Evaluate accuracy

A golden set of real questions lets you measure quality after any prompt/rule change:

```bash
python -m eval.run_eval
```

It prints the generated SQL, row counts, and a table-hit check per question. Edit
`eval/golden.jsonl` to add your own questions.

## Logging

Every request is logged (rotating) to **`logs/chatbot.log`**: question, route, each generated SQL
+ attempt, validation rejections, DB errors, row counts, and latency. Set verbosity with
`LOG_LEVEL` in `.env`.

### Live agent trace (console)

The API server also prints a colour-coded line per agent as the pipeline runs, so you can watch
the orchestration instead of only uvicorn's HTTP lines:

```
10:14:44 Startup       API startup: schema loaded (21448 chars)
10:14:44 Question      Q: how many wells are there?
10:14:54 SQL Author    SQL: SELECT COUNT(DISTINCT well_id) AS well_count FROM well.well_master
10:14:56 Executor      exec ok: 1 rows in 1.62s
10:15:01 Verifier      verify: ok
10:15:01 Done          API turn done in 16.87s
```

| Agent | Colour | | Agent | Colour |
|---|---|---|---|---|
| Question | bold white | | Executor | green (red on error) |
| Synthesizer | bright blue | | Analysis | blue |
| Planner | magenta | | Verifier | bright magenta |
| SQL Author | yellow | | Done | bold green |
| Validator | bold red | | | |

Controlled by **`LOG_CONSOLE`** — defaults to **on** for the API server and **off** for the CLI
(so the CLI keeps its clean panels). Set `LOG_CONSOLE=false` to silence it. The file log is
written either way.

### Langfuse tracing (optional, self-hosted)

The console trace and the per-turn token table are **live** views — they scroll past. Langfuse
adds the **historical** one: every turn stored as a searchable trace, with per-agent spans, the
exact prompt and reply, token counts, latency and computed cost, plus dashboards over time.

**Off by default.** Blank `LANGFUSE_PUBLIC_KEY` means no handler is attached, no network call is
made, and every code path is identical to before Langfuse existed — verified, not assumed. To
disable it later, blank the key and restart; there is nothing to revert.

| Env var | Meaning |
|---|---|
| `LANGFUSE_BASE_URL` | Your self-hosted instance, e.g. `http://localhost:3100` |
| `LANGFUSE_PUBLIC_KEY` | `pk-lf-…` from the Langfuse UI. **Blank = tracing off** |
| `LANGFUSE_SECRET_KEY` | `sk-lf-…` from the same screen |
| `LANGFUSE_TRACING_ENABLED` | Optional second switch honoured by the SDK; `false` disables tracing even with keys set |
| `LANGFUSE_SAMPLE_RATE` | Optional `0.0`–`1.0` if trace volume outgrows your disk |

#### Setting it up, step by step (assumes nothing — new Docker install is fine)

Langfuse is a separate service (Postgres + ClickHouse + Redis + MinIO + web + worker). It is
**not part of this repo** and is never pushed to it — you clone it fresh from its own official
GitHub project, run it with Docker Compose, and connect this chatbot to it with 3 lines in `.env`.
Nothing here is installed by hand; Docker downloads and runs all six containers for you.

**1. Prerequisites.** Docker Desktop, running (the whale icon in your system tray, not animating).
No Postgres/Redis/ClickHouse/S3 installs of your own — Langfuse brings its own, in containers.

**2. Clone Langfuse — in its own folder, next to this repo, not inside it:**
```bash
cd ..
git clone https://github.com/langfuse/langfuse.git
cd langfuse
```

**3. Generate secrets BEFORE starting anything.** The compose file ships with public, well-known
defaults (`mysecret`, `postgres`, `myredissecret`…) — leaving them is like leaving `admin/admin`.
Create a `.env` file in this `langfuse` folder (not this repo's `.env` — a separate one) with:

| Variable | Generate with |
|---|---|
| `NEXTAUTH_SECRET` | `openssl rand -base64 32` |
| `SALT` | `openssl rand -base64 32` |
| `ENCRYPTION_KEY` | `openssl rand -hex 32` (must be exactly 64 hex characters) |
| `POSTGRES_PASSWORD` | any long random string |
| `CLICKHOUSE_PASSWORD` | any long random string |
| `REDIS_AUTH` | any long random string |
| `MINIO_ROOT_PASSWORD` | any long random string |
| `LANGFUSE_S3_EVENT_UPLOAD_SECRET_ACCESS_KEY` | **same value as `MINIO_ROOT_PASSWORD`** |
| `LANGFUSE_S3_MEDIA_UPLOAD_SECRET_ACCESS_KEY` | **same value as `MINIO_ROOT_PASSWORD`** |
| `LANGFUSE_S3_BATCH_EXPORT_SECRET_ACCESS_KEY` | **same value as `MINIO_ROOT_PASSWORD`** |
| `DATABASE_URL` | `postgresql://postgres:<your POSTGRES_PASSWORD>@postgres:5432/postgres` |

⚠ **Two traps that fail silently, not loudly** — worth reading twice as a beginner:
- `DATABASE_URL` **embeds** the Postgres password as plain text inside the connection string. If
  you change `POSTGRES_PASSWORD` you must also update the password *inside* `DATABASE_URL`, or
  login to the database fails.
- All three `LANGFUSE_S3_*_SECRET_ACCESS_KEY` values must **exactly equal** `MINIO_ROOT_PASSWORD`.
  Miss this and the stack starts up looking healthy but silently fails to store trace events —
  no error, just an empty Traces page forever.

**4. Check for port conflicts before starting** (common if you already run other Docker projects):
```bash
netstat -ano | findstr ":3000 :6379 :9000"
```
If any of those are already in use, edit `docker-compose.yml` and change only the **host** side
of the port mapping (the number before the colon) — e.g. `3000:3000` → `3100:3000`. Never change
the number *after* the colon; that's how containers talk to each other internally. If you move
the UI's port, also add `NEXTAUTH_URL=http://localhost:<your port>` to `.env` — otherwise login
redirects silently break. (This exact situation happened on the machine this was built on: ports
3000/6379/9000 were already taken by other containers, remapped to 3100/6380/9010.)

**5. Start it:**
```bash
docker compose up -d
```
First run pulls ~6 images and can take a few minutes. Check progress with:
```bash
docker compose logs -f langfuse-web
```
Wait for it to log `Ready`.

**6. Open the UI in your browser** at whatever port you're using — e.g. `http://localhost:3000`
(or `:3100` if you remapped it). Sign up with your own email/password — this creates an account
**on your own instance only**, nothing external or shared. Then create an **Organization**, then
a **Project** inside it (name it anything, e.g. "Al-Tasnim Chatbot").

**7. Get your API keys.** Inside the project: **Settings → API Keys → Create new API key.** This
generates two values — copy both immediately, the secret key is shown only once:
- `pk-lf-…` → this is your `LANGFUSE_PUBLIC_KEY`
- `sk-lf-…` → this is your `LANGFUSE_SECRET_KEY`

**8. Connect the chatbot.** In **this repo's** `backend/.env` (not the langfuse folder's), set:
```
LANGFUSE_BASE_URL=http://localhost:3000    # or :3100 if you remapped the port
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
```
⚠ **If a blank `LANGFUSE_PUBLIC_KEY=` line already exists anywhere else in your `.env`, delete
it.** `.env` files load top-to-bottom and the *last* line for a given name wins — a leftover
blank line below your real key will silently override it with nothing, and tracing stays off with
no error at all. Keep exactly one line per variable. (This happened during the original setup and
took a moment to diagnose — the fix was consolidating to one definition per key.)

**9. Restart the chatbot backend** so it picks up the new `.env` values, then ask it a question.
Within a few seconds a trace should appear on the Langfuse **Tracing** page. If it doesn't, the
most likely cause is step 8's duplicate-key trap — check for a second definition of the same
variable name.

**10. Lock the front door.** Once your account exists, set `AUTH_DISABLE_SIGNUP=true` in the
Langfuse `.env` and run `docker compose up -d` again. Until you do this, **anyone who can reach
the UI port can register their own account and read every trace** — and traces from this pipeline
contain real business data (see the warning below).

> ⚠ **Traces contain the full prompt and reply of every LLM call** — for this pipeline that
> includes the schema, the business rules, and retrieved rows (employee names, phone numbers).
> Self-hosting keeps that on-premise, which is the point; still treat the Langfuse instance as
> holding production data, keep its ports bound to `127.0.0.1` (not `0.0.0.0`), and complete
> step 10 above before anyone else can reach it.

**Turning it off** at any time: blank `LANGFUSE_PUBLIC_KEY` in `backend/.env` and restart. No
code to revert — the app runs exactly as it did before Langfuse existed. This is verified
behaviour, not a claim: with the key blank, no network calls to Langfuse happen at all, and if you
stop the Langfuse containers entirely while the key IS set, the chatbot still answers normally
(tracing failures are caught and logged, never surfaced to a user).

**Where it hooks in** (3 files, all additive, all behind the blank-key switch):
`app/tracing.py` owns the enable decision; `runtime.py` adds the handler to the one `config` dict
that all three graph execution paths already share; `llm.py` names each span after the calling
agent using the label `_log_call` already derives, so a trace reads *sql_author → verifier* instead of
identical `ChatOpenAI` entries.

**Deploying this chatbot elsewhere?** The `langfuse` folder is never part of this repo and is
never pushed anywhere — each new server/person who wants tracing repeats steps 1–7 independently,
on their own machine, with their own fresh secrets and their own account (self-hosted Langfuse has
no shared/central login — each instance's accounts live only in that instance's own database).
Skipping Langfuse entirely (leaving the 3 keys blank) is a fully supported, zero-setup choice.

## Configuration (`.env`)

| Key | Meaning |
|-----|---------|
| `LLM_MODEL`, `OLLAMA_BASE_URL`, `OLLAMA_NUM_CTX` | Local model, Ollama endpoint, context window |
| `DB_SERVER`/`DB_PORT`/`DB_NAME`/`DB_USER`/`DB_PASSWORD` | Database connection |
| `DB_DRIVER` | Blank = auto-detect ODBC driver (18 → 17 → SQL Server) |
| `DB_ENCRYPT`, `DB_TRUST_CERT` | TLS options for the connection |
| `ALLOWED_SCHEMAS` | Schemas the bot may see/query (default `core,ref`) |
| `INCLUDED_TABLES` | Optional allow-list of exact `schema.table` names; when set, every other table is hidden and rejected |
| `INCLUDED_FUNCTIONS` | Database functions a script may call, as exact `schema.function` (e.g. `dbo.fn_GetPeriods`); anything else is rejected |
| `MAX_ROWS`, `QUERY_TIMEOUT`, `MAX_SQL_RETRIES` | Row cap, query timeout, SQL retry budget (Validator/Executor failures) |
| `MAX_QUERIES` | Planner's multi-query budget |
| `VERIFY_RETRIES` | How many times a Verifier rejection may send the SQL Author back — its own budget, separate from `MAX_SQL_RETRIES` |
| `MEMORY_MAX_TOKENS` | How much of the current chat the agents read word for word (default 6000, minimum 1000) — see [Working memory](#working-memory) |
| `CLARIFIER_AGENT` | `1` (default): the Clarifier asks when a request has more than one meaning. `0`: it is skipped, and an unclear request is answered with a guessed meaning. Restart after changing |
| `LLM_TIMEOUT`, `LLM_MAX_RETRIES` | Per-request LLM timeout and provider retry count — without a timeout a stalled call holds a worker thread and its DB connection indefinitely |
| `LOG_LEVEL` | `DEBUG` / `INFO` / `WARNING` |
| `VOICE_ENABLED` | `0` turns voice off completely — endpoints report unavailable, mic hidden |
| `STT_MODEL` | `auto` sizes the speech model from the hardware; or pin `tiny`/`base`/`small`/`medium`/`large-v3` |
| `TTS_MODEL` | Piper voice: `en_US-ryan-medium` (default), `en_US-lessac-medium`, `en_GB-alan-medium`, `en_GB-cori-medium`. Downloaded automatically on first use |
| `VOICE_DEVICE` | `auto` \| `cuda` \| `cpu`. `auto` uses the GPU when usable and falls back to CPU by itself |
| `PIPER_DATA_DIR` | Blank = `backend/models/piper` (what `scripts/setup_voice.py` fills) |

## Changing the database or schema

Database-specific knowledge is kept **out of the Python code** so a new database is a config +
text-file change, never a code change.

| Layer | Where it lives | Automatic? |
|---|---|---|
| Tables, columns, types, PKs, FKs, inferred joins, value hints | introspected live from the DB | ✅ automatic |
| Which schemas are in scope, connection | `.env` | edit |
| Business meaning (definitions, table grain, non-obvious joins) | `domain/business_rules.md` | edit |
| Business logic of specific charts (which wells count, which date) | `domain/chartbusiness.md` | edit |
| Mandatory script format (the blocks every script must contain) | `domain/chart.md` | edit |
| Which words are settled and which are not, so the Clarifier knows when to ask | `domain/clarify.md` | edit |
| Worked question → SQL examples | `domain/few_shots.md` | edit |
| Accuracy test set | `eval/golden.jsonl` | edit |

### Steps

**1. Point at the new database — `.env`**
```
DB_SERVER / DB_NAME / DB_USER / DB_PASSWORD
ALLOWED_SCHEMAS=well,project,ref,bridge,dsq    # the schemas that hold real domain data
```
Get the list of schemas with:
```sql
SELECT s.name, COUNT(t.object_id) FROM sys.schemas s
LEFT JOIN sys.tables t ON t.schema_id = s.schema_id
GROUP BY s.name HAVING COUNT(t.object_id) > 0 ORDER BY 2 DESC;
```
Exclude staging/system schemas (e.g. `landing`, `dbo`).

**2. Re-introspect**
```bash
python -m app.db.introspect
```
It clears `.cache/`, rebuilds from the live DB, and prints the table count and size. A suspiciously
small size means `ALLOWED_SCHEMAS` is wrong.

> **New tables and columns are picked up automatically.** On every start the app runs one cheap
> catalogue query and compares a fingerprint of the live structure (every schema.table.column and
> its type) against the one the cache was built from. If the data team adds, drops, renames or
> retypes anything — or you change `ALLOWED_SCHEMAS` — the cache rebuilds itself and logs
> `schema: the database structure changed since the cache was built - rebuilding`.
> The fingerprint check costs well under a second and reads no table data, so it is unaffected by
> how much data the database holds. If the check itself fails (DB hiccup), the app logs a warning
> and carries on with the cached schema rather than refusing to start.
>
> You still need the command above when you point at a **different database**, or when you want to
> refresh the **value hints** (real lookup values), which are not covered by the fingerprint.

**3. Update the domain files — only if the *structure* changed**
Edit `domain/business_rules.md` and `domain/few_shots.md`. Introspection sees structure but not
*meaning*, so these carry what it cannot infer, for example:
- **table grain** — `well.well_master` holds ~92k rows for only 587 wells (a weekly snapshot), so
  per-well answers must de-duplicate by `well_id`
- **non-obvious joins** — `well_master.project_id` is a GUID joining `project_mstr.AccountId`,
  not `project_mstr_id`
- **business definitions** — a "completed well" means `eng_completion_date IS NOT NULL`

Run every example in `few_shots.md` against the database before committing it — a wrong example
teaches the model to be wrong.

> If these files are missing the bot still runs: it falls back to the generic rules plus the live
> schema. **Deleting them is safer than leaving stale ones**, which actively mislead the model.

**4. Refresh the test set** — `eval/golden.jsonl`, then `python -m eval.run_eval`.

### Just refreshing the cache
If only data or a column changed, step 2 alone is enough (adding *rows* needs nothing).

## Safety

- The app **never modifies the database**. Every script is checked statement by statement, and
  only these are allowed:
  - `DECLARE @var ...;` and `SET @var = ...;`, `SET NOCOUNT ON|OFF;` (plus `DATEFIRST`,
    `DATEFORMAT`, `ANSI_WARNINGS`, `ARITHABORT`);
  - `SELECT ... INTO #local_temp` (never `##global` temp tables, never a real table);
  - `CREATE [CLUSTERED|NONCLUSTERED] INDEX ... ON #local_temp(...)` and
    `DROP TABLE IF EXISTS #local_temp, ...`;
  - exactly **one** row-returning `SELECT`, and it must be the **last** statement.
- Everything else is rejected: INSERT/UPDATE/DELETE/MERGE, CREATE TABLE/ALTER/DROP of real tables,
  `EXEC` and dynamic SQL, `sp_`/`xp_`, `GO`, `IF`/`WHILE`/`BEGIN`/transactions, `USE`, `DBCC`,
  `WAITFOR`, `OPENROWSET`/`OPENQUERY`/`OPENDATASOURCE`, and reads of `sys.sql_logins` /
  `sys.server_principals`. A missing `;` that would hide a second statement is caught too. String
  literals and comments are scrubbed before scanning, so `WHERE remarks = 'update required'` is
  never mistaken for a command.
- **Allow-lists**: only schemas in `ALLOWED_SCHEMAS`, only tables in `INCLUDED_TABLES` (when set),
  and only functions in `INCLUDED_FUNCTIONS` may be referenced. Unqualified table names,
  comma-joined tables, other databases (`[OtherDb].x.y`, `db..t`) and `[bracketed]` tricks are
  rejected. Only add a function after confirming which tables it reads: a function's body can read
  any table, so one that reads a table outside `INCLUDED_TABLES` would bypass that allow-list.
- Temp tables are local to the connection, which is opened per query and closed afterwards, so
  nothing a script creates outlives it.
- ⚠️ Use a dedicated **read-only (SELECT-only) SQL login** in `.env` — that is the real safety
  boundary. Ask the DBA to also restrict it to the allowed schemas/tables, so the database enforces
  the allow-list too, not only the app.
- Secret columns (password/token/credential) are excluded from what the LLM can see or query.

## Project structure

```
Al-Tasnim-chatbot/
├── backend/                          # Python — agents, API, database
│   ├── main.py                       # entry point (terminal CLI)
│   ├── serve.py                      # entry point (HTTP API / uvicorn)
│   ├── requirements.txt / .env / .env.example
│   ├── requirements-voice.txt        # OPTIONAL GPU extras for voice (~2 GB CUDA runtime)
│   ├── scripts/setup_voice.py        # one-time: ffmpeg check + download the Piper voice
│   ├── models/piper/                 # voice .onnx files (gitignored, ~60 MB)
│   ├── domain/                       # database-specific knowledge (edit when the DB changes)
│   │   ├── business_rules.md         #   definitions, table grain, non-obvious joins
│   │   ├── chartbusiness.md          #   business logic of specific charts (e.g. FLAF)
│   │   ├── chart.md                  #   mandatory script format (blocks every script contains)
│   │   ├── clarify.md                #   what users here mean: settled and unsettled words
│   │   └── few_shots.md              #   worked question -> SQL examples
│   ├── eval/  golden.jsonl  run_eval.py
│   └── app/
│       ├── config.py                 # settings from .env
│       ├── llm.py                    # provider + fast/main model tiers
│       ├── utils.py                  # strip <think>, extract SQL/JSON
│       ├── observability.py          # file logging + colour agent trace
│       ├── tracing.py                # optional Langfuse tracing (inert unless keys are set)
│       ├── api/  main.py  runtime.py  schemas.py    # FastAPI app, singletons, request/response models
│       │         export.py  export_formats.py       # signed download tokens + Excel/Word writers
│       ├── db/   connection.py  introspect.py       # read-only connection + schema/value-hint introspection
│       ├── voice/                    # OPTIONAL — delete this folder to remove voice entirely
│       │   ├── config.py             #   VOICE_* settings + hardware-based model sizing
│       │   ├── service.py            #   STT/TTS, lazy singletons, GPU->CPU fallback
│       │   └── routes.py             #   /api/voice/{status,transcribe,synthesize}
│       └── graph/
│           ├── state.py  prompts.py  build.py
│           └── nodes/  memory  clarifier  sql_author  validator  executor  verifier  synthesize
│                       planner  analysis   (kept, not reached)
└── frontend/                         # React + Vite + TypeScript + ECharts
    ├── package.json  vite.config.ts  tsconfig.json  index.html
    └── src/
        ├── App.tsx  main.tsx  types.ts  styles.css
        ├── chats.ts                  #   past chats, saved in this browser only (localStorage)
        ├── suggestions.ts            #   starter requests on the empty screen (edit for a new DB)
        ├── theme.ts  useReveal.ts  highlightSql.tsx  ssms.ts
        ├── api/client.ts             # POST /api/chat/stream + manual SSE parsing, POST /api/export
        ├── components/  Sidebar  MessageBubble  Composer  CodeBlock  ClarifyChoices  ExportMenu  Icons  SqlDrawer  Chart  KpiCard
        └── voice/                    # OPTIONAL — delete this folder to remove voice entirely
            ├── voiceApi.ts           #   fetch client for the three /api/voice endpoints
            ├── useVoiceRecorder.ts   #   MediaRecorder + live mic levels + transcription
            ├── useSpeaker.ts         #   WAV playback with a stop control
            ├── MicButton.tsx         #   renders nothing unless the backend has voice
            └── voice.css             #   imported by MicButton, so styles.css is untouched
```

> `types.ts` mirrors `backend/app/api/schemas.py` by hand — change one, change the other.

## Notes & open items

- Analysis/prediction is done by the **LLM** (no Python sandbox); exact counts/totals are pushed
  into SQL aggregates so the database computes them precisely.
- The **expected rig-on and rig-off dates are now confirmed** — `ex_rig_on_date` and
  `ex_rig_off_date` on `well_master` — and `pegged_date` is confirmed as the pegging-sheet date.
  With those, every milestone deadline (pegging sheet, FLAF, location and flowline construction,
  hook-up) is defined in `domain/business_rules.md`, so "missed the deadline" is computable rather
  than guessed. The deadlines themselves live only in that file — don't restate them here.
- **One definition is still open** and is deliberately marked undefined rather than guessed: what
  marks a well **"active" / "live"**. `well_master.status_id` is nullable and largely unpopulated
  and there is no `is_active` column, so status-based questions may return nothing. Answer it and
  it becomes a text edit in `domain/business_rules.md` — no code change.
- More agents per question means more LLM calls = slower on the local model; tune with
  `MAX_QUERIES` / `MAX_SQL_RETRIES`.

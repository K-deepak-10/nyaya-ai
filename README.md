# Nyaya AI — Indian Legal Information Assistant

Nyaya AI explains Indian law in simple **English and Tamil** and shows **exactly which passage of which Act (and which PDF page)** every answer is based on. It started as a research-internship project at NIT Tiruchirappalli.

> **Educational information only. Not legal advice.** The knowledge base is six documents, not the whole of Indian law. Always consult a qualified advocate about a real case.

## What it does

* Answers questions using **retrieval-augmented generation (RAG)** over six official texts: the Constitution of India, BNS 2023, BNSS 2023, BSA 2023, the Information Technology Act 2000 and the Consumer Protection Act 2019.
* Splits each PDF into **sections/articles** (not arbitrary 900-character windows) and keeps Act, section, chapter, PDF page, file hash and the "as on" date printed on the PDF.
* **Proves nothing was lost:** every document is cross-checked against its own table of contents (currently 100% for all six).
* Says so when it has nothing: a relevance gate marks each answer *strong*, *weak* or *none*; a "none" answer is never presented as grounded. Well-known laws that are **not** in the knowledge base (RTI, Hindu Marriage Act, Motor Vehicles Act, tax laws…) are named as missing.
* Flags **invented citations**: any "Section X / Article Y" in an answer that is not in the retrieved sources is shown to the user as unverified.
* Uses the new criminal-law names (BNS/BNSS/BSA) by default and explains the old IPC/CrPC/Evidence Act only as background.

## Architecture

```
React (Vite)  ──POST /api/chat──▶  FastAPI
                                     │ 1. validate input, rate-limit
                                     │ 2. (Tamil script? ask the LLM for an English search query)
                                     │ 3. BM25 search over knowledge_base/chunks.jsonl  ──▶ strong | weak | none
                                     │ 4. build prompt = rules + numbered SOURCES + question
                                     │ 5. Groq LLM
                                     │ 6. sanitise Markdown, drop bad [S#], flag unverified references
React ◀── answer + sources + status ─┘
```

```
nyaya-ai/
├─ render.yaml                  Render blueprint (backend)
├─ backend/
│  ├─ main.py                   `uvicorn main:app` entry point
│  ├─ app/
│  │  ├─ config.py              environment settings (no secrets in code; CORS rules)
│  │  ├─ pdf_validation.py      detects corrupted / scanned / empty PDFs
│  │  ├─ ingest.py              PDF → section-aware chunks + TOC verification
│  │  ├─ retrieval.py           BM25, explicit "Section 173" lookup, thesaurus, relevance gate
│  │  ├─ prompts.py             all model rules live here
│  │  ├─ postprocess.py         Markdown sanitiser, citation + reference checks
│  │  ├─ llm.py                 Groq wrapper, error translation
│  │  ├─ resources.py           helplines, official links, disclaimers
│  │  └─ main.py                FastAPI app factory and routes
│  ├─ data/                     the six PDFs (unchanged) + documents.json registry
│  ├─ knowledge_base/           generated: chunks.jsonl + manifest.json (committed)
│  └─ tests/                    pytest suite
├─ frontend/
│  ├─ vercel.json  .env.example
│  └─ src/  App.jsx  api.js  i18n.js  markdown.js  storage.js  components/  __tests__/
└─ e2e/                         Playwright browser tests + screenshots
```

## Run it locally (Windows PowerShell)

Requirements: Python 3.12 (tested on 3.12.3), Node.js 18+ and a free [Groq API key](https://console.groq.com/keys).

**1. Backend**

```powershell
cd backend
python -m venv .venv
# if PowerShell blocks activation:  Set-ExecutionPolicy -Scope Process Bypass
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
notepad .env            # paste your GROQ_API_KEY
python -m app.ingest --check     # confirms the knowledge base matches the PDFs
uvicorn main:app --reload --port 8000
```

Open <http://localhost:8000/api/health>. You want `"status": "ok"`. `"degraded"` means the knowledge base is fine but the AI service is not reachable (the `detail` field says why, e.g. `model_not_found`, `llm_misconfigured`).

**2. Frontend** (second terminal)

```powershell
cd frontend
npm install
copy .env.example .env          # VITE_API_URL=http://localhost:8000
npm run dev
```

Open <http://localhost:5173>.

## Environment variables (backend)

| Variable | Required | Meaning |
|---|---|---|
| `GROQ_API_KEY` | yes | Groq key. Server-side only; never sent to the browser. |
| `GROQ_MODEL` | no | Default `llama-3.3-70b-versatile`. `/api/health` reports `model_not_found` if the name is wrong. `openai/gpt-oss-*` models are supported (low reasoning effort). |
| `APP_ENV` | no | `development` (default) or `production`. Production **refuses to start** without `FRONTEND_ORIGINS`. |
| `FRONTEND_ORIGINS` | prod | Comma-separated exact origins allowed by CORS. `*` is rejected. |
| `CHAT_RATE_LIMIT_PER_MINUTE` | no | Per-IP limit, default 15. |
| `TRUST_PROXY` | no | `true` on Render so the limiter sees the real client IP. |
| `LLM_TIMEOUT_SECONDS`, `LLM_MAX_TOKENS` | no | Defaults 45 and 1800. |

Frontend: `VITE_API_URL` (not secret).

## API

| Method & path | Purpose |
|---|---|
| `GET /api/healthz` | Cheap liveness probe (used by Render). |
| `GET /api/health` | Honest status: `ok` / `degraded` / `unavailable`, knowledge-base readiness, AI reachability and whether the model exists. |
| `GET /api/sources` | Every document with status, page count, units parsed, TOC coverage, "as on" date. |
| `POST /api/search` `{query}` | Retrieval only (no AI). Useful for debugging. |
| `POST /api/chat` `{message, history[], language: "en"\|"ta"}` | Returns `answer`, `retrieval.status`, `sources[]` (with full passage text, page numbers, cited flag), `unverified_references[]`, `emergency`, `disclaimer`. |
| `GET /api/resources` | Helplines, official links, disclaimers. |
| `/api/docs` | Interactive OpenAPI documentation. |

Errors are `{"detail": {"code": "...", "message": "..."}}` and never contain stack traces, keys or provider messages. Limits: message 2000 characters, history 20 items × 4000 characters, body 64 KB.

## Knowledge base

All six PDFs are in `backend/data/` exactly as supplied (`.gitattributes` marks `*.pdf` binary so Git can never alter them).

```powershell
cd backend
python -m app.ingest            # rebuild only PDFs whose SHA-256 changed
python -m app.ingest --force    # rebuild everything (~30 s)
python -m app.ingest --check    # verify saved knowledge base vs PDFs; changes nothing
```

What ingestion guarantees:

* **Validation first.** Rejected with a specific reason: corrupted (the exact `U+FFFD` damage that ruined the original `law_data.pdf`), scanned/image-only (OCR needed), empty, not a PDF. Nothing is skipped silently; a PDF in `data/` that is missing from `documents.json` aborts the run.
* **Section-aware chunks** with deterministic ids (`bnss:section-173:1`) so reruns never duplicate. Long sections are split on paragraph boundaries and labelled "part 2/3".
* **Also indexed:** preambles/long titles (answers "what is the purpose of this Act?"), Part/Chapter outlines (answers "what are the fundamental rights?"), all 12 Schedules and the Appendices of the Constitution, and amendment footnotes (stored as `notes`, kept out of the statutory text).
* **Verified against each PDF's table of contents** (≥ 97% required, else the document is marked `incomplete`).

**Adding a document:** put the PDF in `backend/data/`, add an entry to `documents.json` (`file`, `doc_id`, `act`, `short`, `unit`, `aliases`), run `python -m app.ingest`, check the report, commit `knowledge_base/`. A new Act may need a heading-style tweak in `ingest.py`; the TOC check will tell you.

**Currency:** these are the texts as printed in the PDFs (BNS/BSA "as on 6 October 2025", IT Act "27 June 2025", Consumer Protection Act "1 September 2026", Constitution "10 September 2026"). The app shows that date next to every source. Law changes; replace the PDF and re-ingest to update.

## Retrieval (RAG) configuration

BM25 (`K1=1.4`, `B=0.75`) over title (×3) + text + chapter. Why not embeddings? Legal questions depend on exact terms, BM25 needs no model download (important for Render's small free instance) and is easy to explain. Extras in `retrieval.py`:

* "section 173 BNSS" / "Article 21" go straight to that provision.
* A readable **thesaurus** maps lay terms to statute vocabulary (FIR → "information in cognizable cases", cyber-crime → "computer related offences"…). Edit `EXPANSIONS`.
* Soft boosts when the question names an Act or an obvious topic (`TOPIC_HINTS`).
* **Relevance gate:** `STRONG_*` / `WEAK_*` thresholds at the bottom of the file.
* `NOT_IN_KB`: well-known laws that are outside the six documents, reported by name.

**Measured accuracy (be sceptical of anything higher):** on 15 questions written *before* looking at results, the right provision was top-1 for 9 and in the top 5 for 12 (80%). The three misses led to two general thesaurus rules (warrantless arrest, self-incrimination); those 15 are therefore no longer held-out. Known weak spots: "What is a digital signature?" ranks the certificate sections above the definition; "punishment for theft" lists §328 before §303. Embeddings or a re-ranker are the natural next step.

## Tests

```powershell
# backend (118 tests; ~40 s because it re-parses PDFs)
cd backend
pip install -r requirements-dev.txt
python -m pytest -q

# frontend unit tests + production build
cd ..\frontend
npm test
npm run build
```

**Browser end-to-end tests** (headless Chromium, desktop and 375 px phone): start the three processes, then run the script.

```powershell
pip install playwright ; playwright install chromium
cd backend ; python ..\e2e\stub_backend.py        # terminal 1: real app, Groq replaced by a test-only stand-in
cd frontend ; npm run dev                         # terminal 2
python e2e\run_e2e.py                             # terminal 3 → e2e\screenshots\
```

The stand-in LLM exists only in `e2e/` because automated tests cannot use a real API key. **The Groq path itself must be checked by you** (next section).

## Check the real AI works (2 minutes)

1. Start the backend with your key. `GET /api/health` → `"ai_service": {"reachable": true}`.
2. Ask in the UI: *"What is the procedure for registering an FIR?"* You should see a green "Based on the passages listed under Sources" banner, citation chips `S1`, `S2`, and BNSS §173 (PDF pp. 69–70) in Sources.
3. Ask *"What is the best pizza recipe?"* — a red "No relevant passage" banner and no sources.
4. Switch to தமிழ் and ask any question — the answer should be in Tamil.

## Deploy

**Backend → Render**

1. Push this repository to GitHub (check `.env` is **not** in it: `git status`).
2. Render → *New* → *Blueprint* → select the repo (uses `render.yaml`), or create a *Web Service* with root directory `backend`, build `pip install -r requirements.txt && python -m app.ingest`, start `uvicorn main:app --host 0.0.0.0 --port $PORT`, health check `/api/healthz`.
3. Environment: set `GROQ_API_KEY` (secret), `FRONTEND_ORIGINS` = your Vercel URL, keep `APP_ENV=production`, `TRUST_PROXY=true`.
4. Open `https://<service>.onrender.com/api/health`.

The free plan sleeps after inactivity (first request takes ~30–60 s) and has an ephemeral disk; that is fine because the knowledge base is committed and read-only. User chat history is stored in each visitor's browser, not on the server.

**Frontend → Vercel**

1. Import the repository, set **Root Directory** to `frontend` (Vite is auto-detected).
2. Add environment variable `VITE_API_URL=https://<service>.onrender.com`.
3. Deploy, then put the Vercel URL into Render's `FRONTEND_ORIGINS` (exact origin, no trailing slash) and redeploy the backend. For preview deployments add each preview origin, comma-separated.

## Security notes

* The Groq key exists only in the backend environment. The `.env` that was inside the ZIPs you uploaded contained a real key: **revoke it in the Groq console and create a new one** if that ZIP was ever shared or pushed.
* CORS allows only listed origins; no credentials/cookies are used. Input is validated and size-limited; roles in history are restricted to `user`/`assistant` (no injected `system` messages); control characters are stripped.
* Errors returned to users are generic; logs record metadata (status, counts, timing), never question text or keys.
* Answers are rendered with `react-markdown` **without** raw-HTML support, so model output cannot inject scripts.
* Rate limiting is in-memory and per instance. For several instances, use a shared store.

## Known limitations (honest list)

* The Groq call is **not** verified by the automated tests (no network route in the test environment); see "Check the real AI works".
* Tamil output quality depends on the model and has not been reviewed by a native speaker; Tamil UI strings should be reviewed too. Tamil-script questions need one extra AI call to build an English search query.
* Retrieval is keyword-based (see accuracy above). Conceptual questions the statutes do not define (e.g. "civil vs criminal case") get *weak* matches and are labelled as such.
* No OCR: scanned PDFs are detected and rejected, not read.
* Coverage is six documents. The IPC/CrPC/Evidence Act are not included, so "BNS vs IPC" is answered from BNS's repeal-and-savings text plus labelled general background.
* Helpline numbers in `resources.py` are well-known national numbers; verify them before a public launch.
* Voice input, text-to-speech, document upload/summarisation were deliberately **not** built: they add risk and effort without improving accuracy.

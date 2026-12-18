# Nyaya AI — Indian Legal Information Assistant

[![Live Demo](https://img.shields.io/badge/Live-Demo-brightgreen?style=for-the-badge)](https://nyaya-ai-4l7g.vercel.app/)

**Understand Indian law in simple English and Tamil, with traceable answers backed by actual legal provisions and PDF page references.**

Nyaya AI is a bilingual, Retrieval-Augmented Generation (RAG) application developed as part of a research internship at **NIT Tiruchirappalli**. It helps users understand selected Indian laws through natural-language questions and provides supporting statutory passages for transparency.

> **Disclaimer:** Nyaya AI provides educational information only, not legal advice. Its knowledge base covers six legal documents and does not represent the entirety of Indian law. Consult a qualified advocate for legal matters.

## Features

- **Bilingual interaction:** Ask questions and receive answers in English or Tamil.
- **Retrieval-Augmented Generation:** Uses BM25-based retrieval and Groq LLMs to generate answers grounded in legal documents.
- **Section-level retrieval:** Organizes legal content by sections, articles, chapters and schedules rather than arbitrary text windows.
- **Source citations:** Displays the relevant Act, section or article, supporting passage and original PDF page number.
- **Citation verification:** Flags legal references that cannot be verified against retrieved sources.
- **Relevance detection:** Classifies retrieval results as Strong, Weak or None to reduce unsupported answers.
- **Knowledge-base validation:** Checks extracted legal provisions against each document's table of contents.
- **Missing-law awareness:** Identifies commonly requested laws that are not included in the current knowledge base.
- **Security:** Server-side API key management, input validation, rate limiting and restricted CORS configuration.

## Supported Legal Documents

The current knowledge base contains six documents:

| Document | Coverage |
|---|---|
| Constitution of India | Articles, Parts and Schedules |
| Bharatiya Nyaya Sanhita, 2023 | BNS |
| Bharatiya Nagarik Suraksha Sanhita, 2023 | BNSS |
| Bharatiya Sakshya Adhiniyam, 2023 | BSA |
| Information Technology Act, 2000 | IT Act |
| Consumer Protection Act, 2019 | Consumer law |

The application retains the publication and amendment information printed in the source PDFs. These documents are not automatically updated when legislation changes.

## Technology Stack

| Component | Technologies |
|---|---|
| Frontend | React, Vite, JavaScript |
| Backend | Python, FastAPI |
| AI / LLM | Groq API, Llama models |
| Retrieval | BM25, custom legal thesaurus |
| PDF Processing | PyMuPDF, section-aware ingestion |
| Testing | Pytest, frontend unit tests, Playwright |
| Deployment | Vercel, Render |

## System Architecture

```text
             USER
               |
               v
       React + Vite Frontend
               |
          POST /api/chat
               |
               v
         FastAPI Backend
               |
       Input Validation
               |
               v
     Tamil Query Translation
       (when applicable)
               |
               v
       BM25 Legal Retrieval
               |
       Relevance Evaluation
        /       |       \
     Strong   Weak      None
        \       |       /
               |
               v
       Prompt Construction
               |
               v
           Groq LLM
               |
               v
      Response Processing
               |
      Citation Verification
               |
               v
       Answer + Sources
               |
               v
       React Frontend
```

## Project Structure

```text
nyaya-ai/
│
├── backend/
│   ├── main.py
│   ├── app/
│   │   ├── config.py
│   │   ├── ingest.py
│   │   ├── retrieval.py
│   │   ├── prompts.py
│   │   ├── postprocess.py
│   │   ├── llm.py
│   │   ├── pdf_validation.py
│   │   ├── resources.py
│   │   └── main.py
│   │
│   ├── data/
│   ├── knowledge_base/
│   ├── tests/
│   └── requirements.txt
│
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── App.jsx
│   │   ├── api.js
│   │   ├── i18n.js
│   │   ├── markdown.js
│   │   └── storage.js
│   ├── package.json
│   └── vercel.json
│
├── e2e/
├── render.yaml
└── README.md
```

## Getting Started

### Prerequisites

- Python 3.12
- Node.js 18 or later
- npm
- Groq API key

Get your API key from [Groq Console](https://console.groq.com/keys).

### 1. Clone the Repository

```bash
git clone https://github.com/YOUR_USERNAME/nyaya-ai.git
cd nyaya-ai
```

### 2. Backend Setup

```powershell
cd backend

python -m venv .venv

.venv\Scripts\Activate.ps1

pip install -r requirements.txt

copy .env.example .env
```

Add your Groq API key to `backend/.env`:

```env
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=llama-3.3-70b-versatile
APP_ENV=development
```

Verify the knowledge base:

```powershell
python -m app.ingest --check
```

Start the backend:

```powershell
uvicorn main:app --reload --port 8000
```

Backend: `http://localhost:8000`

API documentation: `http://localhost:8000/api/docs`

### 3. Frontend Setup

Open another terminal:

```powershell
cd frontend

npm install

copy .env.example .env
```

Configure the frontend `.env`:

```env
VITE_API_URL=http://localhost:8000
```

Start the frontend:

```powershell
npm run dev
```

Frontend: `http://localhost:5173`

## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/healthz` | Health check |
| GET | `/api/health` | Backend and AI service status |
| GET | `/api/sources` | Available legal documents and ingestion status |
| POST | `/api/search` | Search legal provisions without generating an answer |
| POST | `/api/chat` | Ask legal questions |
| GET | `/api/resources` | Legal resources and helplines |
| GET | `/api/docs` | Interactive API documentation |

### Chat Request Example

```json
{
  "message": "What is the procedure for registering an FIR?",
  "history": [],
  "language": "en"
}
```

Supported languages:

- `en` — English
- `ta` — Tamil

The chat response includes the generated answer, retrieval status, supporting sources, unverified references and disclaimer information.

## Knowledge Base and Retrieval

Nyaya AI uses a document-aware ingestion and retrieval pipeline.

**Document ingestion**
- Validates PDF integrity and extractable text.
- Extracts legal sections, articles, chapters and schedules.
- Preserves PDF page references and document metadata.
- Generates deterministic chunk identifiers.
- Verifies extracted content against document tables of contents.

**Retrieval**
- BM25 ranking for relevant legal passages.
- Direct lookup for references such as BNSS Section 173 and Constitution Article 21.
- Custom thesaurus for mapping everyday language to legal terminology.
- Topic-based retrieval improvements.
- Strong, Weak and None relevance classification.

**Answer verification**
- Uses retrieved passages as the basis for generation.
- Removes invalid source references.
- Flags unverified section and article references.
- Avoids presenting unsupported retrieval as verified legal information.

### Rebuilding the Knowledge Base

```powershell
cd backend

# Rebuild documents that have changed
python -m app.ingest

# Rebuild all documents
python -m app.ingest --force

# Verify existing knowledge base
python -m app.ingest --check
```

## Testing

Backend tests:

```powershell
cd backend

pip install -r requirements-dev.txt

python -m pytest -q
```

Frontend tests:

```powershell
cd frontend

npm test

npm run build
```

End-to-end tests use Playwright with a test-only LLM stand-in.

The project currently includes:
- 118 backend tests.
- Frontend unit tests.
- Production build verification.
- Desktop and mobile browser testing.

The real Groq integration requires a separate manual test using a valid API key.

## Evaluation

An initial retrieval evaluation used 15 manually prepared questions.

| Metric | Result |
|---|---:|
| Correct provision ranked first | 9/15 |
| Correct provision within top five | 12/15 |
| Initial top-five retrieval rate | 80% |
| TOC coverage reported | 100% across six documents |

The evaluation questions were subsequently used to improve retrieval rules, so these results should be treated as an initial development benchmark, not an independent final accuracy score.

## Deployment

**Backend — Render**

1. Push the repository to GitHub.
2. Create a Render Web Service or deploy using `render.yaml`.
3. Configure the backend build and start commands.
4. Set `GROQ_API_KEY` as a secret environment variable.
5. Set `APP_ENV=production`.
6. Configure `FRONTEND_ORIGINS` with your deployed frontend origin.
7. Set `TRUST_PROXY=true` when using Render's proxy.

**Frontend — Vercel**

1. Import the GitHub repository into Vercel.
2. Set the root directory to `frontend`.
3. Configure `VITE_API_URL` with the deployed backend URL.
4. Deploy the frontend.
5. Add the deployed Vercel origin to the backend's `FRONTEND_ORIGINS`.

## Security and Privacy

- Groq API keys remain on the backend.
- CORS is restricted to configured frontend origins.
- API requests have validation and size limits.
- Rate limiting helps control excessive requests.
- User chat history is stored in the browser rather than the backend.
- Markdown rendering does not allow raw HTML.
- Error responses avoid exposing API keys, stack traces or provider-specific details.

Never commit `.env` files or API credentials to GitHub.

## Current Limitations

- The knowledge base currently covers only six legal documents.
- Retrieval is keyword-based and may miss conceptually related provisions.
- Tamil response quality requires further native-speaker evaluation.
- Scanned PDFs requiring OCR are not supported.
- The real Groq integration requires manual verification.
- Legal documents must be updated and re-ingested to reflect subsequent amendments.
- The system is an educational assistant, not a replacement for professional legal advice.

## Future Enhancements

- Semantic search and embedding-based retrieval.
- Cross-encoder reranking for improved legal passage selection.
- Expanded coverage of Indian legislation.
- Improved Tamil translation and legal terminology.
- Independent evaluation using a larger legal question dataset.
- Automated legal document update and validation workflows.

## Acknowledgements

Developed as part of a research internship at **National Institute of Technology Tiruchirappalli (NIT Trichy)**.

**Project:** Nyaya AI — Indian Legal Information Assistant

**Developer:** Deepak Karthik

[GitHub](https://github.com/K-deepak-10)

---

*Nyaya AI — Making Indian legal information more accessible, understandable and transparent.*

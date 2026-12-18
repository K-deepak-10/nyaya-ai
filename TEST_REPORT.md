# Nyaya AI — Test Report

Environment: Linux sandbox, Python 3.12.3, Node 22, headless Chromium 159. Everything below was executed from a **freshly extracted copy of the delivered ZIP** (new virtualenv, `npm ci`). The sandbox has **no network route to Groq**, which limits what could be verified (see Groq row).

## Summary

| Test | Result | Evidence |
|---|---|---|
| Backend startup | **Pass** | Real `uvicorn main:app` started; `/api/healthz`, `/api/health`, `/api/search`, `/api/chat` exercised over HTTP with curl. Production mode without `FRONTEND_ORIGINS` correctly refuses to start. ~88 MB RAM with the full knowledge base loaded. |
| Frontend startup | **Pass** | Vite dev server served the app to 57 browser checks. |
| Production build | **Pass** | `vite build`: 1,838 modules, 351 kB JS (110 kB gzip), no errors. |
| PDF validation | **Pass** | 6/6 shipped PDFs valid (936 pages). Tests prove detection of: the exact `U+FFFD` corruption that destroyed the original `law_data.pdf`, scanned/image-only PDFs, empty files, non-PDFs, missing files. |
| Legal document ingestion | **Pass** | 6/6 documents → 2,419 chunks; **100% of each document's own table of contents matched** (500 Articles, 358 BNS, 531 BNSS, 170 BSA, 124 IT Act, 107 CPA sections). Re-runs are idempotent (byte-identical output), changed PDFs are re-processed without duplicate chunk ids, unregistered PDFs abort loudly. |
| Knowledge-base retrieval | **Partial** | 9/9 regression questions find the right provision; 10/10 out-of-scope questions correctly return "none"; on 15 questions written *before* looking at results: top-1 9/15, top-5 12/15 (80%). After the failures were studied, rules were added and those 15 are no longer held-out. Known misses are listed below. |
| Groq API integration | **Not tested (success path)** | Cannot reach Groq from the sandbox. **Verified instead:** the wrapper's parameters and error translation using the real SDK exception classes (stubbed client); the live failure path with an invalid key (real `APIConnectionError` → HTTP 503 `llm_unavailable`, `/api/health` → `degraded`, no key or provider text in responses or logs). **You must run the 2-minute check in the README.** |
| Chat functionality | **Pass with a stand-in LLM; not with Groq** | Full browser flow (send, loading, answer, follow-up with history, retry after failure, Tamil mode, emergency box) verified against the real backend with a test-only LLM in `e2e/`. |
| Citation accuracy | **Partial** | Verified: every source shows the right Act, section/article, PDF page(s), "as on" date and full passage (e.g. BNSS §173 pp. 69–70; BNS §103 p. 47; Art. 21 p. 42), pages and text spot-checked against the PDFs; citation chips open the real passage; invented `[S#]` markers are removed; Section/Article numbers not in the retrieved sources are flagged. **Not verified:** whether a real model uses `[S#]` faithfully. |
| Mobile responsiveness | **Pass (emulated)** | 375×667 touch-emulated Chromium: drawer opens/closes, no horizontal scroll, wide tables scroll in their own container, composer inside viewport, 40 px+ send button. Not tested on a physical phone. |
| Security checks | **Partial** | Pass: no key in ZIP/responses/logs; CORS exact-origin only (no wildcard, no credentials); production refuses unsafe config; input/size limits; `system`-role injection via history rejected; generic error messages; rate limiting; no raw-HTML rendering. Not done: dependency vulnerability scan, penetration test, multi-instance rate limiting. |

## Test counts

| Suite | Tests | Result |
|---|---|---|
| Backend `pytest` (PDF validation, ingestion, retrieval, post-processing, API, Groq wrapper) | 118 | all passed |
| Frontend `vitest` (Markdown repair, i18n parity EN/TA, storage) | 15 | all passed |
| Browser end-to-end (Playwright, desktop + mobile) | 57 | all passed |
| Mutation check: two behaviours deliberately broken | 9 tests failed as they should; all green after restoring | |

## The seven required questions (retrieval verified; model answer not)

"Correct source" means the top results from the final knowledge base. The model's wording could not be tested without Groq.

| # | Question | Status | Top sources | Verdict |
|---|---|---|---|---|
| 1 | Civil vs criminal case | weak | BNSS §260, §273, §411 | **Fail (retrieval).** The six Acts do not define the distinction, and the passages are only loosely related. The UI shows the amber "may only loosely match" banner and the prompt forces a labelled general explanation. |
| 2 | Procedure to register an FIR | strong | **BNSS §173** (pp. 69–70), §174 | **Pass.** Text confirmed to include oral/electronic information and signature of the informant. |
| 3 | BNS vs IPC | weak | **BNS §358 Repeal and savings**, BNSS §531 | **Pass for what the corpus holds.** §358(1) repeals the Indian Penal Code. The IPC itself is not in the knowledge base, so the comparison can only be partial and is labelled so. |
| 4 | Fundamental rights | strong | **Part III outline (Arts. 12–35)**, Arts. 30, 26 | **Pass.** Outline lists Arts. 14, 19, 21, 32. |
| 5 | Purpose of the BSA | strong | **BSA Preamble** (p. 10), BSA §1 | **Pass.** "An Act to consolidate and to provide for general rules and principles of evidence for fair trial." |
| 6 | Company refuses a refund | weak | CPA §39 (reliefs, incl. price refund), §107, §18, §2 | **Partial.** §39 is relevant; §35 (how to file a complaint) is not in the top 4 for this phrasing. |
| 7 | IT Act on cybercrime | strong | **IT Act Chapter XI outline**, §66F, §66D | **Pass.** |

## Known retrieval misses
* "What is a digital signature?" → certificate sections rank above the definition in §2.
* "Punishment for theft" → BNS §328 ranks above §303.
* Question 1 and Question 6 above.

These are the cases to try an embedding or re-ranking step on.

## Defects found and fixed during development (so you can see the process was real)
1. Footnote detector treated headings like "28. Entries in books…" as footnotes and deleted BSA §§28–33 (caught by the TOC cross-check).
2. Heading variants not handled: missing period (`person—Whoever`), `255.—Title`, amendment markers (`3*[239A.`, `4[72A. 5[Penalty]`), invisible private-use glyphs before Article 370.
3. Constitution Schedules 4–12 and Appendices were merged into earlier schedules.
4. Relevance gate gave "strong" to unrelated questions (divorce, stamp duty, RTI) and "none" to FIR / cybercrime / BNS-vs-IPC; fixed with expansion-aware coverage and an explicit not-in-knowledge-base law list.
5. Over-broad thesaurus rules (murder, arrest, "purpose") pushed the right section down.
6. Follow-up detection glued the previous topic onto complete questions.
7. A bad edit truncated `llm.py`; caught immediately by the test import.
8. Retry re-sent the failed question twice in history.
9. Two test-script race conditions (typing indicator mistaken for an answer; selector matched the Sources list).
10. Tamil text was letter-spaced (breaks joined letterforms); "+1" label unclear; PDF artefacts like "non -cognizable".

## Not built (deliberately)
Voice input, text-to-speech, document upload and summarisation, OCR. Each adds risk and effort without improving the accuracy of source-grounded answers; OCR is unnecessary for these six text-based PDFs (scanned files are detected and rejected with a clear message).

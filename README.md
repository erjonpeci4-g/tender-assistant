# Kosovo tender assistant

Ask about Kosovo public tenders in Albanian or English and get answers that cite the exact notice and page.

## 1. Target

- **Who it's for:** small and mid-sized Kosovo companies that bid on public tenders, such as IT, construction, cleaning and medical suppliers.
- **The person using it:** the owner or office manager who checks e-Prokurimi by hand.

## 2. Market

- e-Prokurimi publishes more than 1,000 notices a month, and the tender files are long PDFs in Albanian.
- The site's own search only matches words in the title. You can't ask "which IT tenders closing in the next two weeks need ISO 27001?"
- Tools like TenderNed or TED exist for EU tenders, but nothing works with Albanian documents.

## 3. Problem and depth

- **Hard parts:** Albanian text, scanned PDFs, tender files spread over several notice types (B05 contract notice, B52 signing, B58 decision), and values and deadlines buried in tables.
- **My depth:** I've built structured LLM output and tests for it at work, and I understand Kosovo procurement from inside the market.

## 4. Architecture

```
e-Prokurimi ──scraper──> notices (metadata) + PDFs
                              │
                     parse (pypdf, OCR fallback) → clean → chunk by section
                              │
          multilingual embeddings (bge-m3) + Postgres full-text
                              │
                    Postgres + pgvector  (one table per chunk, metadata filters)
                              │
   question → filters (date, value, type) → hybrid search → reranker → top chunks
                              │
                 LLM answer with citations (notice id + page)  ← guardrails
                              │
           eval set (100 questions) · LLM judge · Langfuse tracing · CI gate
```

## Status

- [x] Data source found: public notice list and notice pages, no login needed
- [x] Scraper: B05 contract notices, metadata and notice PDFs (`python scrape.py --limit N`)
- [ ] Full tender files ("Dosje tenderi" ZIPs)
- [x] PDF parsing and cleaning, chunked by form section with page numbers (`python chunk.py`)
- [x] bge-m3 embeddings via Ollama, stored in Postgres + pgvector (`docker compose up -d`, `python index.py`)
- [x] Hybrid search: vector + full-text, merged with reciprocal rank fusion
- [x] Reranker: the local model grades each candidate tender 0 to 3 (title + CPV code), with a JSON schema for the reply

## Results

Search test set: 11 questions in Albanian and English, the right tenders picked by hand (`python eval/retrieval.py`).

| | Precision | Recall | Time per question |
|---|---|---|---|
| Hybrid search only | 45% | 88% | 2 s |
| Hybrid search + reranker | **76%** | **91%** | 11 s |

What I learned: grading all 15 tenders in one prompt made the 4B model lose track of the numbers (precision 58%, recall 74%). Grading one tender at a time, four in parallel, fixed it. Giving it the CPV code stopped it mixing up *sigurim* (insurance) and *siguri* (security).
- [x] Answers with citations from Gemma 3 4B, running locally (`python ask.py "question"`)
- [x] Answer test set (100 questions), LLM judge, CI gate

### Answer quality

100 questions built from the real notices (`python eval/make_answers.py`): 85 ask for a fact we can check exactly (estimated value, bid deadline, buyer, contract length), half in Albanian and half in English, and 15 have no answer in the data. `python eval/answers.py` scores each answer three ways:

| | Score |
|---|---|
| Correct fact in the answer (or a refusal when there is none) | **93%** |
| Cites the right tender | **96%** |
| Every claim backed by the cited sources (LLM judge) | **100%** |
| Refuses the 15 questions with no answer | **100%** |

By kind: buyer 100%, value 92%, deadline 92%, contract length 80%. Albanian 94%, English 92%. About 30 s per question on a laptop GPU.

**CI** (`.github/workflows/ci.yml`) runs on every push: unit tests for the parsing and scoring, then `eval/gate.py`, which fails if the saved scores drop below 90% correct, 90% cited, 95% faithful, or if the search or answer code changed since the last eval run. The model runs locally, so the eval is run on my machine and CI checks the result is current.

Caveat: the judge is the same 4B model that writes the answers, so the faithfulness score is generous. A stronger judge is on the list.
- [ ] Guardrails and injection tests
- [ ] Web demo on erjon.me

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
- [ ] Reranker (the 4B model still lists loosely related tenders)
- [x] Answers with citations from Gemma 3 4B, running locally (`python ask.py "question"`)
- [ ] Eval set, judge, CI gate
- [ ] Guardrails and injection tests
- [ ] Web demo on erjon.me

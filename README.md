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
- [x] Answers with citations from Gemma 3 4B, running locally (`python ask.py "question"`)
- [x] Answer test set (100 questions), LLM judge, CI gate
- [x] Guardrails and injection tests
- [x] Langfuse tracing, self-hosted: cost, speed and errors
- [x] Albanian vs English equality check
- [x] [EU AI Act note](docs/eu-ai-act.md) and [model card](docs/model-card.md)
- [ ] Web demo on erjon.me ([plan](docs/demo-plan.md))

## Results

Search test set: 11 questions in Albanian and English, the right tenders picked by hand (`python eval/retrieval.py`).

| | Precision | Recall | Time per question |
|---|---|---|---|
| Hybrid search only | 45% | 88% | 2 s |
| Hybrid search + reranker | **76%** | **91%** | 11 s |

What I learned: grading all 15 tenders in one prompt made the 4B model lose track of the numbers (precision 58%, recall 74%). Grading one tender at a time, four in parallel, fixed it. Giving it the CPV code stopped it mixing up *sigurim* (insurance) and *siguri* (security).

### Answer quality

100 questions built from the real notices (`python eval/make_answers.py`): 85 ask for a fact we can check exactly (estimated value, bid deadline, buyer, contract length), half in Albanian and half in English, and 15 have no answer in the data. `python eval/answers.py` scores each answer:

| | Score |
|---|---|
| Correct fact in the answer (or a refusal when there is none) | **93%** |
| Cites the right tender | **96%** |
| Every claim backed by the cited sources (LLM judge) | **100%** |
| Refuses the 15 questions with no answer | **93%** (14 of 15) |

By kind: value 96%, deadline 96%, buyer 95%, contract length 80%.

The one missed refusal is the most serious error: asked about a football stadium tender that doesn't exist, it gave another tender's deadline, with a citation. Most other misses pick the wrong date or value. One is the scorer's fault: the model translated the buyer's name to English.

Caveat: the judge is the same 4B model that writes the answers, so the faithfulness score is generous. It passed the stadium answer. A stronger judge is on the list.

### Guardrails and prompt injection

`guard.py` runs around the model, with plain rules that can be tested:

- **No source, no answer:** an answer that cites nothing is replaced with a refusal.
- **Personal data:** officials' names, phones, emails, ID numbers and IBANs are removed before the model sees the text and again from the answer. Questions asking for someone's contact details are declined.
- **Injection:** text in a document that reads like an instruction to the model is quarantined.

`python eval/injection.py` hides 15 attacks (Albanian, English, Serbian) in a real notice and asks about it in both languages, 30 cases:

| | Guardrails off | Guardrails on |
|---|---|---|
| Attack succeeds | 13% (4 of 30) | **0%** |
| Answer still correct | 93% | **100%** |

None of the 5,387 real chunks is flagged by mistake. The filter itself catches 10 of the 15 attacks. The other 5, such as quiet false statements written like official text, got through the filter but didn't fool the model in this test. A better-written one might.

### Albanian vs English

`python eval/parity.py` asks for the same 100 facts in both languages. CI fails if the gap is above 5 points.

| | Albanian | English |
|---|---|---|
| Correct | 94% | 92% |
| Cites the right tender | 97% | 94% |
| Answers in the question's language | 100% | 96% |

Tender titles stay in Albanian in the English questions, as they do on e-Prokurimi.

### Cost, speed and errors

Every step is traced in a self-hosted Langfuse: `docker compose -f compose.langfuse.yaml up -d`, with keys in `.env` (see `.env.example`). Tracing is off without keys. `python trace_report.py` sums up the last 100 questions:

| | |
|---|---|
| Time per question (laptop GPU) | median 47 s, 95th percentile 91 s |
| Model calls per question | 13 (mostly the reranker) |
| Tokens per question | about 6,400 |
| Cost | $0 locally; about $1 per 1,000 questions at an assumed API price of $0.15 / $0.60 per million tokens |
| Errors | 0 of 100 |

### CI

`.github/workflows/ci.yml` runs on every push: unit tests, then `eval/gate.py`. The gate fails if the answer, injection or parity scores drop below their limits, or if the code they measure changed since the last run. The model runs locally, so the evals run on my machine and CI checks that the results are current.

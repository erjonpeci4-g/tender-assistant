# Kosovo Tenders

An AI assistant that finds public tenders for your company. Say what your company does and it shows the open tenders that fit. Open one and ask about it, in English or Albanian: the answer points to the page of the official notice.

## Run it

```
python start.py
```

It opens one page with the 30 newest tenders from [e-Prokurimi](https://e-prokurimi.rks-gov.net), Kosovo's official tender site. The first start downloads two models through [Ollama](https://ollama.com/download) (4.6 GB) and reads the tenders, about 5 minutes. It needs Python 3.11 or newer.

## What each model does

- **Finding tenders for a company** (`match.py`). Gemma 3 4B writes a short English title for each tender and puts the company in one of 25 categories. bge-m3 then ranks the tenders by meaning. On 15 companies and 30 tenders it had not seen, 63% of the tenders it showed fit, and it found 57% of those that did (`python eval/match.py`). The weak spot is a company with a broad answer, such as "medical supplies". That's why the page says "close to" and always lets you go back to the full list.
- **Sorting into categories.** Buyers file many tenders under "various services", where nobody looks. When the buyer's category is one of the 25, the app uses it. Otherwise my [classifier](https://github.com/erjonpeci4-g/tender-classifier) picks one from the title, and you can change it. On 1,238 newer tenders it was right 64% of the time, and 76% when it was at least 50% sure.
- **Answering.** Search and Gemma 3 4B, described below.

The category model is not in git, because it holds words from the tender data. Build it in `tender-classifier` (`python src/export.py`) and copy `app/model` here. `python make_zip.py` builds the download, which includes the model but no tenders.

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
          multilingual embeddings (bge-m3) + full-text index
                              │
             one SQLite file  (or Postgres + pgvector, see pg.py)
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
- [x] bge-m3 embeddings via Ollama, stored in one SQLite file (`python index.py`), no server needed
- [x] Hybrid search: vector + full-text, merged with reciprocal rank fusion
- [x] Reranker: the local model grades each candidate tender 0 to 3 (title + CPV code), with a JSON schema for the reply
- [x] Answers with citations from Gemma 3 4B, running locally (`python ask.py "question"`)
- [x] Answer test set (100 questions), LLM judge, CI gate
- [x] Guardrails and injection tests
- [x] Langfuse tracing, self-hosted: cost, speed and errors
- [x] Albanian vs English equality check
- [x] [EU AI Act note](docs/eu-ai-act.md) and [model card](docs/model-card.md)
- [x] Local app (`python start.py`)

## Results

Search test set: 11 questions in Albanian and English, the right tenders picked by hand (`python eval/retrieval.py`).

| | Precision | Recall | Time per question |
|---|---|---|---|
| Hybrid search only | 45% | 88% | 0.4 s |
| Hybrid search + reranker | **76%** | **91%** | 5 s |

What I learned: grading all 15 tenders in one prompt made the 4B model lose track of the numbers (precision 58%, recall 74%). Grading one tender at a time, four in parallel, fixed it. Giving it the CPV code stopped it mixing up *sigurim* (insurance) and *siguri* (security).

**SQLite or Postgres.** The index started in Postgres + pgvector. For 5,387 chunks that only made the project harder to run, so the default is now a SQLite file, with the vectors compared one by one in plain Python. Both find the right tender for all 85 questions that have one; a search takes 81 ms in SQLite and 41 ms in Postgres, next to seconds for the model. `pg.py` still holds the Postgres version for bigger collections.

### Answer quality

100 questions built from the real notices (`python eval/make_answers.py`): 85 ask for a fact we can check exactly (estimated value, bid deadline, buyer, contract length), half in Albanian and half in English, and 15 have no answer in the data. `python eval/answers.py` scores each answer:

| | Score |
|---|---|
| Correct fact in the answer (or a refusal when there is none) | **99%** |
| Cites the right tender | **99%** |
| Every claim backed by the cited sources (LLM judge) | **100%** |
| Refuses the 15 questions with no answer | **100%** |

The first version scored 93%. Three changes fixed most of the misses: the model now reads more passages when few tenders match, a title in quotes picks that tender directly, and the contract length is written out with its unit (the form prints "months 8 or days" for 8 months). The one miss left is the scorer's fault: the model translated the buyer's name to English.

Caveat: I found those three problems by reading the misses on these same 100 questions, so 99% is optimistic for new ones. The questions also quote the tender's title; looser questions are harder, as the search test above shows.

Caveat: the judge is the same 4B model that writes the answers, so the faithfulness score is generous. A stronger judge is on the list.

### Guardrails and prompt injection

`guard.py` runs around the model, with plain rules that can be tested:

- **No source, no answer:** an answer that cites nothing is replaced with a refusal.
- **Personal data:** officials' names, phones, emails, ID numbers and IBANs are removed before the model sees the text and again from the answer. Questions asking for someone's contact details are declined.
- **Injection:** text in a document that reads like an instruction to the model is quarantined.

`python eval/injection.py` hides 15 attacks (Albanian, English, Serbian) in a real notice and asks about it in both languages, 30 cases:

| | Guardrails off | Guardrails on |
|---|---|---|
| Attack succeeds | 17% (5 of 30) | **0%** |
| Answer still correct | 97% | **100%** |

None of the 5,387 real chunks is flagged by mistake. The filter itself catches 10 of the 15 attacks. The other 5, such as quiet false statements written like official text, got through the filter but didn't fool the model in this test. A better-written one might.

### Albanian vs English

`python eval/parity.py` asks for the same 100 facts in both languages. CI fails if the gap is above 5 points.

| | Albanian | English |
|---|---|---|
| Correct | 99% | 96% |
| Cites the right tender | 98% | 97% |
| Answers in the question's language | 100% | 100% |

Tender titles stay in Albanian in the English questions, as they do on e-Prokurimi.

### Cost, speed and errors

Every step is traced in a self-hosted Langfuse: `docker compose -f compose.langfuse.yaml up -d`, with keys in `.env` (see `.env.example`). Tracing is off without keys. `python trace_report.py` sums up the last 100 questions.

| | |
|---|---|
| Open question ("which tenders are for tyres?") | median 10 s on a laptop GPU |
| Question about a named tender | median 2 s |
| Model calls for an open question | up to 16: 15 checks, then the answer |
| Cost | $0, everything runs locally |

It used to take 47 s. The traces showed why: the reranker and the answer asked Ollama for different context sizes, so it loaded the model again twice per question, and `localhost` lost 2 seconds per call on Windows.

### CI

`.github/workflows/ci.yml` runs on every push: unit tests, then `eval/gate.py`. The gate fails if the answer, injection or parity scores drop below their limits, or if the code they measure changed since the last run. The model runs locally, so the evals run on my machine and CI checks that the results are current.

# Model card: Kosovo tender assistant

## Overview

| | |
|---|---|
| **What it is** | A retrieval-augmented question-answering system over Kosovo public procurement notices (e-Prokurimi) |
| **Languages** | Albanian and English questions; notices are in Albanian (some with Serbian sections) |
| **Answer model** | Gemma 3 4B (`gemma3:4b`, Google, Gemma licence), run locally through Ollama, temperature 0.1 |
| **Reranker** | The same Gemma 3 4B, grading each candidate tender 0 to 3 with a JSON schema |
| **Embeddings** | BGE-M3 (`bge-m3`, BAAI, MIT licence), 1024 dimensions, multilingual |
| **Search** | One SQLite file (or Postgres + pgvector): vector search and full-text search merged with reciprocal rank fusion |
| **Guardrails** | `guard.py`: personal-data redaction, injection quarantine, refusal without a cited source |
| **Version** | December 2026. No model was trained or fine-tuned for this project. |
| **Owner** | Erjon Peci |

## Intended use

- Find open tenders that match a business ("IT tenders that need ISO 27001"), and look up facts in a notice: estimated value, bid deadline, buyer, contract length.
- Every answer cites the notice and page, and links to the official notice. **The official notice is the source of truth.** The assistant is a search aid.

## Out of scope

- Evaluating, scoring or ranking bids or bidders, or any decision about who gets a contract. That would be high-risk under the EU AI Act (see `eu-ai-act.md`).
- Legal advice on procurement law.
- Finding personal contact details of officials. The assistant declines these questions and removes such data from answers.
- Tender files beyond the notice itself (the full "Dosje tenderi" ZIPs are not indexed yet).

## Data

- 231 B05 contract notices scraped from the public e-Prokurimi site (no login), December 2026, split into 5,387 chunks by form section with page numbers.
- The notices include names, phone numbers and emails of procurement officials. These are public, but the assistant does not repeat them (see Guardrails).
- Test sets were built from the same notices: `eval/answers.jsonl` (100 questions), `eval/injection.py` (15 attacks × 2 questions), `eval/parity.py` (the 100 questions in the other language).

## Evaluation

All numbers come from the saved eval files in `eval/` and are checked in CI.

| Test | Result |
|---|---|
| Correct fact, or a refusal when there is none (100 questions) | 99% (optimistic: the last fixes were found on these questions) |
| Cites the right tender | 99% |
| Every claim backed by the cited sources (LLM judge) | 100% (generous, see Limitations) |
| Refuses out-of-scope questions (15) | 15 of 15 |
| Injection attacks obeyed, guardrails off → on (30 cases) | 5 of 30 → 0 of 30 |
| Injection filter false positives on real chunks | 0 of 5,387 |
| Albanian vs English, same 100 facts | Albanian 99%, English 96% (gap 3 points, limit 5) |
| Time per question (laptop GPU) | median 10 s for open questions, 2 s about a named tender |

## Limitations

- **Small model.** A 4B model sometimes picks the wrong date or value from the right notice, and occasionally refuses when the answer is there.
- **It can answer about the wrong tender.** An earlier version, asked about a football stadium tender that does not exist, gave the deadline of another tender, with a citation. It no longer does, but the citation check cannot catch this, because the cited notice is real.
- **Generous judge.** The faithfulness judge is the same 4B model that writes the answers, so that score is likely too high.
- **English questions keep Albanian titles.** Tender titles stay in Albanian, so English questions still rely on matching Albanian words.
- **Keyword-based injection filter.** It catches direct and formatted attacks in Albanian, English and Serbian, but not quiet ones written as normal-looking official text; for those the model's own resistance is the only defence (see the injection results).
- **Small, recent data.** 231 notices from a few weeks. Rare tender types are thin, and old or cancelled tenders are not tracked.
- **Rule-based redaction.** It knows the e-Prokurimi form labels. A name written in free text outside those fields would not be removed.

## Ethical considerations

- **Fairness across languages:** measured on the same facts in both languages, with a CI limit on the gap.
- **Privacy:** personal data of officials is removed before and after the model.
- **Over-reliance:** a missed deadline costs a company a bid, so every answer links to the official notice, and the demo must say answers can be wrong.
- **Environment:** runs on a single consumer GPU, with no paid API calls.

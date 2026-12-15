# Plan: live demo on erjon.me

**Agreed with Erjon, 14 December 2026: option A** (same model through the API, free tiers). Deploying still waits for his go-ahead.

Goal: anyone can ask a question on erjon.me and get a cited answer, next to the eval scores. Nothing is deployed until hosting and cost are agreed.

## The problem

Locally it needs a GPU: about 47 s a question (median) on a laptop GPU, with 10 to 15 model calls (reranker plus answer). A free CPU host would take minutes per question, and a GPU server costs money every hour it's on.

## Options

| | A. Same model through an API (recommended) | B. Small always-on server | C. Recorded demo only |
|---|---|---|---|
| **How** | Frontend on erjon.me (Vercel). Backend: FastAPI on a free CPU host (Hugging Face Spaces, Render or Fly). Gemma 3 4B through Google's Gemini API, so the eval numbers still hold. Query embeddings with bge-m3 on CPU. Postgres + pgvector on Supabase or Neon free tier. | Same backend plus Ollama on a rented VPS, CPU only | A page with 20 to 30 real questions and their answers, recorded from the local system, plus the eval dashboards |
| **Speed** | about 5 to 10 s | 2 to 5 min (CPU) unless the reranker is dropped | instant |
| **Monthly cost** | $0 on free tiers; a few dollars at most if paid | about €8 to €15 | $0 |
| **Risks** | Free-tier rate limits (cap: one question at a time per visitor, a daily limit, cached answers); free-tier prompts may be used by the provider | Slow; needs upkeep | Not really interactive |

## What any option must have

- **AI notice** above the box and on each answer: "AI assistant, can make mistakes; check the official notice." (EU AI Act Art. 50, see `eu-ai-act.md`)
- **Guardrails on** (`guard.py`): no personal data, injection quarantine, refusal without a source.
- **Limits**: questions under 300 characters, per-visitor rate limit, a daily cap, and a kill switch.
- **No question logs containing personal data**; tracing on Langfuse Cloud's free tier, or off.
- **Data refresh**: rescrape and reindex once a week (GitHub Action, or by hand at first).
- **Eval scores on the page**, read from `eval/*_summary.json`, so the numbers shown are the ones CI checks.

## Steps for option A

1. Move retrieval and answering behind a small FastAPI app (`/ask` streams the answer and its citations).
2. Add a model switch: Ollama locally, the Gemini API in the demo. Re-run the 100-question eval through the API to confirm the scores match.
3. Load the 231 notices and 5,387 chunks into a free managed Postgres with pgvector.
4. Deploy the backend; add rate limits, a cache and the AI notice.
5. Add a project page and interactive box to erjon.me (portfolio repo), with the eval scores, architecture diagram and a short write-up.
6. Only once it's live: add the skills to the CV.

## Portfolio entry (erjon.me)

This project is its own entry on erjon.me; its code stays in this repo. The portfolio repo (erjonpeci4-g/portfolio) only gets:
- a project card and page: problem, architecture diagram, the scores from `eval/*_summary.json`, and a short write-up;
- the interactive box, which calls this project's own backend URL (option A).

The portfolio is deployed only when Erjon asks.

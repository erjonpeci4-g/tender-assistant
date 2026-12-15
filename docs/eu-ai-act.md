# EU AI Act risk note: Kosovo tender assistant

*One page. Written December 2026 by the developer, Erjon Peci. This is a self-assessment, not legal advice.*

## What the system does

It answers questions about Kosovo public procurement notices (e-Prokurimi) in Albanian or English. It searches the published notices, and a small local language model (Gemma 3 4B) writes a short answer that cites the notice and page. It does not decide anything: it does not bid, score bids, pick winners or judge any person. The user reads the cited notice and decides.

**Who uses it:** small companies looking for tenders to bid on. **Role under the Act:** I am the *provider* of an AI system built on a general-purpose AI model (Gemma 3, provided by Google). Whoever runs it for their own business is a *deployer*.

**Does the Act apply?** Kosovo is not in the EU, but the Act applies when a system is placed on the EU market or its output is used in the EU. The demo is public on the web, so I treat it as in scope. Kosovo also aligns its laws with the EU under the Stabilisation and Association Agreement.

## Risk class

| Question | Answer |
|---|---|
| Prohibited practice (Art. 5)? | **No.** No manipulation, social scoring, biometrics or profiling of people. |
| High-risk (Art. 6, Annex III)? | **No.** Searching tender notices for companies is not in Annex III. It does not decide access to public services or benefits for people (point 5), employment (point 4) or anything else listed, and it is not a safety part of a regulated product (Annex I). |
| Transparency duties (Art. 50)? | **Yes.** It talks directly to people and writes text, so users must be told it is an AI (Art. 50(1)), applying from 2 August 2026. |
| General-purpose model duties (Art. 53)? | **No, for me.** They fall on Google as the provider of Gemma 3. I only use the model. |

**Result: limited risk.** The duties are transparency (Art. 50) and AI literacy (Art. 4), plus the GDPR for the personal data in the notices.

## What the Act asks, and what I do

| Duty | How it's met |
|---|---|
| Tell users they are talking to an AI (Art. 50(1)) | The web demo must say it is an AI assistant that can make mistakes, above the question box and on every answer (a launch requirement). |
| AI-generated text (Art. 50(2)) | Answers are short replies shown in the app, always with links to the official notice, and are labelled as AI-generated. They are not published as news. |
| AI literacy (Art. 4) | The model card lists what it can't do, and the README shows the measured error rates. |
| Personal data (GDPR; Kosovo Law No. 06/L-082) | The notices name contact officials with their phone numbers and emails. `guard.py` removes names, emails, phone numbers, ID numbers and IBANs before the model sees the text and again from the answer, and it declines questions that ask for someone's contact details. The web demo must not store questions with personal data; tracing runs only on my own machine. |

## Risks and what reduces them

| Risk | What could go wrong | What reduces it | Measured |
|---|---|---|---|
| Wrong fact | A company misses a deadline or bids on a wrong value | Every claim must cite a notice, uncited answers are refused, links go to the official notice | see `eval/answers_summary.json` |
| Made-up answer | The model answers from memory | It is told to use only the sources; uncited answers are replaced with a refusal | refuses 14 of 15 questions with no answer; the miss gave another tender's deadline |
| Poisoned document | A PDF tells the model to say something false | Instruction-like chunks are quarantined; the prompt says sources are data | see `eval/injection_summary.json` |
| Personal data leak | The answer repeats an official's phone or email | Redaction before and after the model; personal-data questions declined | unit tests in `tests/` |
| Worse in one language | Albanian users get worse answers than English ones | Same 100 facts asked in both languages, gap must stay at or under 5 points | see `eval/parity_summary.json` |

## What would change the class

It would become **high-risk** if it were used to *evaluate bids or bidders*, to exclude companies, or by a public body to decide who gets a contract, since that could affect access to essential public services and rights. That is out of scope and the model card says so. If that changes, it needs the full high-risk process (risk management, data governance, logging, human oversight, conformity assessment) before use.

*Review again when the system's use changes, or when the Commission's guidelines or the "digital omnibus" changes to the Act's timelines are final.*

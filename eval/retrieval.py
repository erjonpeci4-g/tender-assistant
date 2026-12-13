"""Does search return the right tenders? Precision and recall per question, with and without the reranker.

python eval/retrieval.py
"""
import json, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from ask import retrieve  # noqa: E402

CASES = [json.loads(l) for l in (Path(__file__).parent / 'retrieval.jsonl').open(encoding='utf8')]


def score(got, want):
    if not want:  # a question nothing should match
        return (1.0, 1.0) if not got else (0.0, 1.0)
    hit = len(got & want)
    return (hit / len(got) if got else 0.0), hit / len(want)


def run(use_rerank):
    rows, t0 = [], time.time()
    for c in CASES:
        got = {g[0]['notice_id'] for g in retrieve(c['q'], use_rerank=use_rerank)}
        p, r = score(got, set(c['relevant']))
        rows.append((c['q'], p, r, len(got)))
    n = len(rows)
    return rows, sum(r[1] for r in rows) / n, sum(r[2] for r in rows) / n, (time.time() - t0) / n


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    results = {name: run(flag) for name, flag in (('hybrid only', False), ('hybrid + rerank', True))}
    for name, (rows, p, r, secs) in results.items():
        print(f'\n{name}: precision {p:.0%}, recall {r:.0%}, {secs:.1f}s per question')
        for q, pp, rr, k in rows:
            print(f'  P {pp:4.0%}  R {rr:4.0%}  ({k} tenders)  {q}')


if __name__ == '__main__':
    main()

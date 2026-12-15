"""Cost, speed and errors from the Langfuse traces of recent questions.

python trace_report.py            -> summary of the last 100 questions traced
"""
import json, os, statistics, sys
from collections import Counter

import requests

import trace_llm  # noqa: F401  (loads .env)


def get(path, **params):
    r = requests.get(os.environ['LANGFUSE_HOST'] + path, params=params, timeout=30,
                     auth=(os.environ['LANGFUSE_PUBLIC_KEY'], os.environ['LANGFUSE_SECRET_KEY']))
    r.raise_for_status()
    return r.json()['data']


def pct(xs, p):
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(p * len(xs)))], 1) if xs else None


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    roots = [o for o in get('/api/public/observations', type='CHAIN', name='question', limit=100)]
    trace_ids = {o['traceId'] for o in roots}
    obs = [o for t in trace_ids for o in get('/api/public/observations', limit=100, traceId=t)]
    gens = [o for o in obs if o['type'] == 'GENERATION']
    tokens = Counter()
    for g in gens:
        tokens[g['traceId']] += (g.get('usageDetails') or {}).get('total', 0)
    cost = Counter()
    for g in gens:
        cost[g['traceId']] += g.get('calculatedTotalCost') or sum((g.get('costDetails') or {}).values())
    blocked = Counter((o.get('output') or {}).get('blocked') for o in obs if o['type'] == 'GUARDRAIL')
    report = {
        'questions': len(roots),
        'seconds_p50': pct([o['latency'] for o in roots if o.get('latency')], 0.5),
        'seconds_p95': pct([o['latency'] for o in roots if o.get('latency')], 0.95),
        'answer_seconds_p50': pct([g['latency'] for g in gens if g['name'] == 'answer' and g.get('latency')], 0.5),
        'tokens_per_question': round(statistics.mean(tokens.values())) if tokens else 0,
        'model_calls_per_question': round(len(gens) / max(1, len(roots)), 1),
        'actual_cost_usd': 0.0,
        'api_equivalent_usd_per_1000_questions': round(1000 * statistics.mean(cost.values()), 2) if cost else 0,
        'error_rate': round(sum(o['level'] == 'ERROR' for o in roots) / max(1, len(roots)), 3),
        'guardrail_blocks': {k: v for k, v in blocked.items() if k},
    }
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()

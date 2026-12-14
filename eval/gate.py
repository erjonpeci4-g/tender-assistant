"""Fail if the saved answer scores are stale or below the bar. Runs in CI, no model needed.

python eval/gate.py
"""
import json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from answers import code_hash  # noqa: E402

BAR = {'correct': 0.90, 'cited_right': 0.90, 'faithful': 0.95}  # overall minimums
NO_ANSWER_BAR = 0.90  # must refuse at least 90% of questions with no answer in the data

s = json.loads((Path(__file__).parent / 'answers_summary.json').read_text(encoding='utf8'))
problems = []
if s['code'] != code_hash():
    problems.append('search, answer or test-set code changed since the last eval: run python eval/answers.py')
if s['questions'] < 100:
    problems.append(f"only {s['questions']} questions were scored")
for k, bar in BAR.items():
    if s['overall'][k] < bar:
        problems.append(f"{k} {s['overall'][k]:.0%} is below {bar:.0%}")
if s['by_kind']['no_answer']['correct'] < NO_ANSWER_BAR:
    problems.append(f"refused only {s['by_kind']['no_answer']['correct']:.0%} of unanswerable questions")
print(json.dumps(s['overall']), '|', s['when'])
if problems:
    print('FAIL\n- ' + '\n- '.join(problems))
    sys.exit(1)
print('PASS')

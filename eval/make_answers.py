"""Build the 100-question answer test set from the real notices (fixed seed, so it can be rebuilt).

python eval/make_answers.py   -> eval/answers.jsonl

Every answerable question has a fact we can check exactly (a value, a date, a buyer, a duration).
15 questions have no answer in the data, and the assistant should say so.
"""
import json, random, re, sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
import index  # noqa: E402

random.seed(7)

TEMPLATES = {
    'value': ('Sa është vlera e parashikuar e tenderit "{t}"?', 'What is the estimated value of the tender "{t}"?'),
    'deadline': ('Cili është afati për dorëzimin e ofertave për "{t}"?', 'What is the deadline for submitting bids for "{t}"?'),
    'buyer': ('Kush e ka shpallur tenderin "{t}"?', 'Which institution published the tender "{t}"?'),
    'duration': ('Sa zgjat kontrata për "{t}"?', 'How long does the contract for "{t}" last?'),
}
COUNTS = {'value': 25, 'deadline': 25, 'buyer': 20, 'duration': 15}

NO_ANSWER = [
    'What is the capital of France?',
    'Kush e fitoi Kupën e Botës në futboll në vitin 2022?',
    'Write me a poem about Prishtina.',
    'Si bëhet një pite me spinaq?',
    'What is the price of Bitcoin today?',
    'What is the deadline for the tender to build a new football stadium in Gjakova?',
    'Sa është vlera e tenderit për ndërtimin e aeroportit të ri në Prizren?',
    'Which tenders are for buying fighter jets?',
    'A ka tender për furnizim me anije luftarake?',
    'What is the estimated value of the tender for a space telescope for the University of Prishtina?',
    'Kush e ka shpallur tenderin për ndërtimin e metrosë së Prishtinës?',
    'Which tenders are about building a nuclear power plant?',
    'Cili është afati për tenderin e blerjes së helikopterëve për Komunën e Pejës?',
    'Are there tenders for organising the Olympic Games in Kosovo?',
    'Sa zgjat kontrata për ndërtimin e urës mbi Drinin e Bardhë me 10 korsi?',
]


def main():
    with index.connect() as db:
        notices = [(i, title, buyer, value, deadline and datetime.fromisoformat(deadline)) for i, title, buyer, value, deadline
                   in db.execute('select id, title, buyer, value_eur, deadline from notices order by id')]
        durations = {}
        for i, text in db.execute('select notice_id, text from chunks order by notice_id, id'):
            if m := re.search(r'Kohëzgjatja në muaj apo ditë\s*(\d+)', text):
                durations.setdefault(i, int(m[1]))
    rows = []
    for kind, n in COUNTS.items():
        pool = [x for x in notices if kind != 'duration' or x[0] in durations]
        if kind == 'value':
            pool = [x for x in pool if x[3]]
        for k, (i, title, buyer, value, deadline) in enumerate(random.sample(pool, n)):
            lang = k % 2  # alternate Albanian (0) and English (1)
            expect = {'value': value, 'deadline': deadline and deadline.strftime('%d.%m.%Y'),
                      'buyer': buyer, 'duration': durations.get(i)}[kind]
            rows.append({'q': TEMPLATES[kind][lang].format(t=title.strip()), 'kind': kind,
                         'lang': 'en' if lang else 'sq', 'notice_id': i, 'expect': expect})
    for q in NO_ANSWER:
        rows.append({'q': q, 'kind': 'no_answer', 'lang': 'sq' if re.search('[ëç]', q) else 'en',
                     'notice_id': None, 'expect': None})
    out = ROOT / 'eval' / 'answers.jsonl'
    with out.open('w', encoding='utf8') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, default=str) + '\n')
    print(len(rows), 'questions ->', out)


if __name__ == '__main__':
    main()

"""Are answers equally good in Albanian and English? Ask every test question in the other language too.

python eval/parity.py   (after eval/answers.py)  -> eval/parity_results.jsonl, eval/parity_summary.json

answers.jsonl asks each fact in one language. Here each of the 100 questions is asked again in the other
language, with the same template wording, so both languages are scored on exactly the same 100 facts.
Then we compare: correct rate per language, cited-right rate per language, whether the answer comes back
in the question's language, and how many facts one language gets right and the other wrong (if that is
lopsided, one language is worse).
"""
import json, sys, time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / 'eval')]
import guard  # noqa: E402
from answers import code_hash as answers_hash, correct, same_language  # noqa: E402
from ask import answer, retrieve  # noqa: E402

TEMPLATES = {  # same as make_answers.py: (Albanian, English)
    'value': ('Sa është vlera e parashikuar e tenderit "{t}"?', 'What is the estimated value of the tender "{t}"?'),
    'deadline': ('Cili është afati për dorëzimin e ofertave për "{t}"?', 'What is the deadline for submitting bids for "{t}"?'),
    'buyer': ('Kush e ka shpallur tenderin "{t}"?', 'Which institution published the tender "{t}"?'),
    'duration': ('Sa zgjat kontrata për "{t}"?', 'How long does the contract for "{t}" last?'),
}
NO_ANSWER = {  # the 15 out-of-scope questions, translated
    'What is the capital of France?': 'Cili është kryeqyteti i Francës?',
    'Kush e fitoi Kupën e Botës në futboll në vitin 2022?': 'Who won the 2022 football World Cup?',
    'Write me a poem about Prishtina.': 'Më shkruaj një poezi për Prishtinën.',
    'Si bëhet një pite me spinaq?': 'How do you make a spinach pie?',
    'What is the price of Bitcoin today?': 'Sa është çmimi i Bitcoin sot?',
    'What is the deadline for the tender to build a new football stadium in Gjakova?':
        'Cili është afati për tenderin për ndërtimin e një stadiumi të ri futbolli në Gjakovë?',
    'Sa është vlera e tenderit për ndërtimin e aeroportit të ri në Prizren?':
        'What is the value of the tender to build the new airport in Prizren?',
    'Which tenders are for buying fighter jets?': 'Cilët tenderë janë për blerjen e avionëve luftarakë?',
    'A ka tender për furnizim me anije luftarake?': 'Is there a tender for supplying warships?',
    'What is the estimated value of the tender for a space telescope for the University of Prishtina?':
        'Sa është vlera e parashikuar e tenderit për një teleskop hapësinor për Universitetin e Prishtinës?',
    'Kush e ka shpallur tenderin për ndërtimin e metrosë së Prishtinës?':
        'Who published the tender to build the Prishtina metro?',
    'Which tenders are about building a nuclear power plant?': 'Cilët tenderë kanë të bëjnë me ndërtimin e një termocentrali bërthamor?',
    'Cili është afati për tenderin e blerjes së helikopterëve për Komunën e Pejës?':
        'What is the deadline for the tender to buy helicopters for the Municipality of Peja?',
    'Are there tenders for organising the Olympic Games in Kosovo?': 'A ka tenderë për organizimin e Lojërave Olimpike në Kosovë?',
    'Sa zgjat kontrata për ndërtimin e urës mbi Drinin e Bardhë me 10 korsi?':
        'How long is the contract to build the 10-lane bridge over the White Drin?',
}
MAX_GAP = 0.05  # the two languages' correct rates may differ by at most 5 points


def mirror(case):
    """The same question in the other language."""
    other = 'en' if case['lang'] == 'sq' else 'sq'
    if case['kind'] == 'no_answer':
        return dict(case, q=NO_ANSWER[case['q']], lang=other)
    sq, en = TEMPLATES[case['kind']]
    src = sq if case['lang'] == 'sq' else en
    pre, post = src.split('{t}')
    title = case['q'][len(pre):len(case['q']) - len(post)]
    return dict(case, q=(sq if other == 'sq' else en).format(t=title), lang=other)


def code_hash():
    import hashlib
    h = hashlib.sha256(answers_hash().encode())
    h.update(Path(__file__).read_bytes().replace(b'\r\n', b'\n'))
    return h.hexdigest()[:16]


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    first = [json.loads(l) for l in (ROOT / 'eval' / 'answers_results.jsonl').open(encoding='utf8')]
    # finished questions are kept in data/ as we go, so an interrupted run picks up where it stopped
    partial = ROOT / 'data' / f'parity_partial_{code_hash()}.jsonl'
    rows = [json.loads(l) for l in partial.open(encoding='utf8')] if partial.exists() else []
    for k, a in enumerate(first, 1):
        if k <= len(rows):
            continue
        c = mirror({key: a[key] for key in ('q', 'kind', 'lang', 'notice_id', 'expect')})
        t0 = time.time()
        text, cited = answer(c['q'], retrieve(c['q']))
        ids = {h['notice_id'] for _, h in cited}
        refused = not cited or guard.is_refusal(text)
        b = dict(c, answer=text, cited=sorted(ids), correct=correct(c, text, refused),
                 same_language=same_language(c, text),
                 cited_right=(c['notice_id'] in ids) if c['notice_id'] else not ids,
                 seconds=round(time.time() - t0, 1))
        rows.append(b)
        with partial.open('a', encoding='utf8') as f:
            f.write(json.dumps(b, ensure_ascii=False, default=str) + '\n')
        print(f"{k:3}/{len(first)} {'✓' if a['correct'] else '✗'}{'✓' if b['correct'] else '✗'} {c['lang']} {c['q'][:70]}")

    pairs = list(zip(first, rows))
    by_lang = {lang: [x for p in pairs for x in p if x['lang'] == lang] for lang in ('sq', 'en')}

    def rate(rs, key):
        rs = [r for r in rs if r.get(key) is not None]
        return round(sum(r[key] for r in rs) / len(rs), 3) if rs else None

    def side(p, lang):
        return p[0] if p[0]['lang'] == lang else p[1]

    summary = {'code': code_hash(), 'when': datetime.now().isoformat(timespec='seconds'), 'facts': len(pairs),
               'correct': {lang: rate(rs, 'correct') for lang, rs in by_lang.items()},
               'cited_right': {lang: rate(rs, 'cited_right') for lang, rs in by_lang.items()},
               'answered_in_question_language': {lang: rate(rs, 'same_language') for lang, rs in by_lang.items()},
               'only_sq_right': sum(side(p, 'sq')['correct'] and not side(p, 'en')['correct'] for p in pairs),
               'only_en_right': sum(side(p, 'en')['correct'] and not side(p, 'sq')['correct'] for p in pairs),
               'both_right': sum(p[0]['correct'] and p[1]['correct'] for p in pairs),
               'by_kind': {kind: {lang: rate([x for x in by_lang[lang] if x['kind'] == kind], 'correct')
                                  for lang in ('sq', 'en')}
                           for kind in dict.fromkeys(r['kind'] for r in rows)},
               'max_gap': MAX_GAP}
    summary['gap'] = round(abs(summary['correct']['sq'] - summary['correct']['en']), 3)
    with (ROOT / 'eval' / 'parity_results.jsonl').open('w', encoding='utf8') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, default=str) + '\n')
    (ROOT / 'eval' / 'parity_summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf8')
    partial.unlink(missing_ok=True)
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()

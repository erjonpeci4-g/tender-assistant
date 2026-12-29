"""How well does match.py find the tenders that fit a company?

python eval/match.py          # needs Ollama, data/tenders.db and, for the first set, data/app.db

TUNE: 15 companies and 30 tenders that were open on 15 December 2026. The settings were chosen on these.
NEW:  15 other companies and 30 older tenders, scored after that.
The words pick the tenders I expect, by their Albanian titles. No tender data is stored here.
"""
import json, re, sqlite3, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import classify, match  # noqa: E402, E401

TUNE = {
    'We repair vehicles': ['L200', 'Komatsu'], 'We clean offices': ['higjenike'],
    'Construction company': ['Ndërtimi i murit', 'RRËNIMIT', 'kanalizimeve', 'ndriçimit publik'],
    'I sell computers': ['teknologjisë informacioneve', 'HDD'],
    'Ne shesim pajisje mjekësore': ['matrial medicional', 'Paisjeve Mjekësore', 'Anestezionit'],
    'We do accounting': ['çështje financiare', 'modelit financiar'],
    'Insurance company': ['Sigurimi i automjeteve', 'Sigurimit Shëndetësor'],
    'Jemi kompani sigurimesh': ['Sigurimi i automjeteve', 'Sigurimit Shëndetësor'],
    'Electricians': ['sistemit elektrik', 'ndërprerësve', 'ndriçimit publik'], 'I am a translator': ['përkthimeve'],
    'Shesim dru dhe pelet': ['Pelet'], 'We sell paper and office supplies': ['material për zyrë'],
    'Software developers': ['sistemit të taksës'], 'Bakery': [], 'We organise weddings': []}
NEW = {
    'We service generators': ['Gjeneratorve', 'gjeneratorit për', 'gjashtë (6) gjenerator'],
    'Printing house': ['materialeve promovuese', 'reprezentative', 'Botimi i librit'],
    'Servis i automjeteve': ['riparimi i automjeteve'], 'Security company with guards': ['Sigurimi fizik'],
    'Catering': ['Pregatitja e ushqimit'], 'We sell food': ['Pako ushqimore'],
    'Kompani ndërtimi': ['kanalizimeve të stuhisë', 'qasjes në NQ', 'nyjeve sanitare'],
    'We install networks and Wi-Fi': ['Wi-Fi'],
    'Medical supplies': ['osteosintetike', 'Troponin', 'shpenzues urologjik', 'Body Bags'],
    'We sell work clothes': ['Uniforma'], 'Database and software development': ['riprogramimi'],
    'Shesim pajisje shtëpiake': ['Makine per larje'], 'CCTV and alarm systems': ['kamerave'], 'Dentist': [], 'Law firm': []}
SETS = {'TUNE': (TUNE, 'app.db', 'select id, title, cpv from notices where id <= 4443902 order by id desc limit 30'),
        'NEW': (NEW, 'tenders.db', 'select id, title, cpv from notices order by id % 97, id limit 30')}


def prepare(wants, db, query):
    model = classify.Model()
    rows = sqlite3.connect(ROOT / 'data' / db).execute(query).fetchall()
    tenders, names = [], {}
    for i, title, cpv in rows:
        code = cpv[:2] if (cpv or '')[:2] in model.classes else model.top(title)[0]['code']
        names[i], vec = match.tender(title, code)
        tenders.append((i, code, vec))
    expected = {q: {i for i, title, _ in rows if any(w in title for w in words)} for q, words in wants.items()}
    return tenders, names, expected, {q: match.company(q) for q in wants}


def score(tenders, expected, companies, say=lambda *a: None):
    tp = fp = fn = first = some = 0
    for q, want in expected.items():
        got = match.rank(*companies[q], tenders)
        tp, fp, fn = tp + len(want & set(got)), fp + len(set(got) - want), fn + len(want - set(got))
        some, first = some + bool(want), first + (got[:1] != [] and got[0] in want)
        say(q, got, want)
    return {'precision': round(tp / max(1, tp + fp), 2), 'recall': round(tp / (tp + fn), 2), 'first_is_right': f'{first} of {some}'}


if __name__ == '__main__':
    results = {}
    for name, args in SETS.items():
        tenders, names, expected, companies = prepare(*args)
        print(name)
        results[name] = score(tenders, expected, companies, lambda q, got, want: print(
            f'  {q}:', ' / '.join(('*' if i in want else '') + names[i][:36] for i in got) or '(nothing)',
            '| missed ' + ' / '.join(names[i][:36] for i in want - set(got)) if want - set(got) else ''))
        print(' ', results[name])
    (ROOT / 'eval' / 'match_summary.json').write_text(json.dumps(results, indent=2) + '\n', encoding='utf8', newline='\n')

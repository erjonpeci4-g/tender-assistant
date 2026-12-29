"""Finds the open tenders that fit a company, from one sentence about what the company does.

Every tender gets a short English title and the meaning (embedding) of that title with its category. One quick call to
the language model puts the company in the same 25 categories. Tenders are ranked by how close the meanings are, and the
company's main category counts extra. Letting the model judge each tender was slower and much worse when I tried it.
Scores: eval/match.py.
"""
import json, re
from operator import mul
from pathlib import Path

import ask, index

CATEGORIES = json.loads((Path(__file__).resolve().parent / 'app' / 'categories.json').read_text(encoding='utf8'))
CLOSE, GAP = 0.52, 0.04            # how close a tender must be, and how far it may be behind the best one
SAME_CATEGORY = 0.1                # added when the tender is in the company's main category

TRANSLATE = """Translate the title of a public tender in Kosovo from Albanian into short, plain English that says what is being bought.
Keep names of places, machines and models. Leave out lot numbers, reference numbers and words like "re-tender".

Words that are easy to get wrong:
sigurim = insurance, sigurimi i automjeteve = vehicle insurance, sigurim fizik = security guards, objekt = building,
rrënim = demolition, material shpenzues = consumables, puthitës = seals, pjesë rezervë = spare parts,
ujëra të bardha = rainwater, ujëra të zeza = sewage, brosha = brooches, varëse = pendants,
mirëmbajtje higjienike = cleaning, gërsheta = packing rope, klingerit = gasket sheets, trajtim = treatment,
asfaltim = paving, furnizim = supply, riparim = repair, orendi = furniture, veshmbathje = clothing

Examples:
Furnizim me dru zjarri për nevojat e shkollave - Ritender -> Firewood for schools
Riparimi i rrugës Drenas-Komoran -> Repair of the Drenas-Komoran road
Sigurimi i punëtorëve nga aksidentet -> Accident insurance for workers

Reply with the English title only."""

COMPANY = """You get what a company does, in English or Albanian. Say it in plain English in a few words, as the work it does or the goods it sells.
Then choose the one to three categories of public tenders that are this company's normal work, most fitting first.
If none is, give an empty list.

Categories:
""" + '\n'.join(f'{c} {names[0]}' for c, names in sorted(CATEGORIES.items())) + """

Examples:
We fix cars -> Vehicle repair and parts, ["50", "34"]
Shesim bukë -> Bread and bakery goods, ["15"]
Lawyer -> Legal services, ["74"]"""
COMPANY_FORMAT = {'type': 'object', 'required': ['work', 'categories'], 'properties': {
    'work': {'type': 'string', 'maxLength': 80},
    'categories': {'type': 'array', 'maxItems': 3, 'items': {'type': 'string', 'enum': sorted(CATEGORIES)}}}}


def chat(system, user, limit, **more):
    return ask.chat({'model': ask.CHAT_MODEL, 'stream': False, **more,
                     'options': {'temperature': 0, 'num_ctx': ask.CONTEXT, 'num_predict': limit},
                     'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]}).strip()


def english(title):
    title = re.sub(r'["“”„«»]', '', title).strip()
    out = chat(TRANSLATE, title.capitalize() if title.isupper() else title, 60)
    out = re.sub(r'["“”*]', '', out.split('\n')[0]).strip(' .')
    return out[:1].upper() + out[1:]


def meaning(texts):
    return [index.unit(v) for v in index.embed(texts)]


def tender(title, code):
    """The English title and what the ranking compares with."""
    plain = english(title)
    return plain, meaning([f'{plain} ({CATEGORIES[code][0]})'])[0]


def company(text):
    """What the company does, in English, its categories, and the two meanings to compare with."""
    try:
        me = json.loads(chat(COMPANY, text, 80, format=COMPANY_FORMAT))
    except ValueError:  # cut off in the middle
        me = {'work': text, 'categories': []}
    return me['categories'], meaning([text, me['work']])


def rank(categories, meanings, tenders):
    """tenders: (id, category, meaning). Returns the ids of the close ones, closest first."""
    score = {}
    for i, code, vec in tenders:
        near = sum(sum(map(mul, m, vec)) for m in meanings) / len(meanings)
        score[i] = near + SAME_CATEGORY * (categories[:1] == [code])
    best = max(score.values(), default=0)
    return [i for i in sorted(score, key=score.get, reverse=True) if score[i] >= max(CLOSE, best - GAP)]

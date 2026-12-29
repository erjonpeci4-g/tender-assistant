"""Embed chunks with bge-m3 (local, via Ollama) and store them in one SQLite file, data/tenders.db.

python index.py      -> fills it from data/notices.jsonl and data/chunks.jsonl (only new chunks are embedded)

No server to run: the vectors are compared one by one in plain Python, which is fast enough for thousands of chunks.
pg.py holds the same index in Postgres + pgvector, for when there are many more.
"""
import heapq, json, math, re, sqlite3, time
from array import array
from contextlib import contextmanager
from datetime import datetime
from operator import mul
from pathlib import Path

import requests

DATA = Path(__file__).parent / 'data'
DB = DATA / 'tenders.db'
OLLAMA = 'http://127.0.0.1:11434'  # not localhost: Windows tries IPv6 first and loses 2 seconds a call
EMBED_MODEL = 'bge-m3'  # 1024 dims, multilingual, works for Albanian

SCHEMA = """
create table if not exists notices (
  id integer primary key, code text, title text, buyer text, contract_type text, cpv text,
  procedure text, value_eur real, deadline text, published text, url text);
create table if not exists chunks (
  id text primary key, notice_id integer references notices(id), page integer, text text, embedding blob);
create virtual table if not exists words using fts5 (
  text, content='chunks', tokenize="unicode61 remove_diacritics 0");
"""
COLUMNS = ['id', 'notice_id', 'page', 'text', 'title', 'buyer', 'deadline', 'value_eur', 'url', 'cpv', 'score']
try:
    from math import sumprod
except ImportError:  # Python 3.11
    def sumprod(a, b):
        return sum(map(mul, a, b))


@contextmanager
def connect():
    db = sqlite3.connect(DB, timeout=30)
    db.row_factory = sqlite3.Row
    try:
        with db:
            db.executescript(SCHEMA)
            yield db
    finally:
        db.close()


def floats(blob):
    v = array('f')
    v.frombytes(blob)
    return v


def unit(v):
    """Length 1, so a plain dot product is the cosine similarity."""
    size = math.sqrt(sumprod(v, v)) or 1
    return [x / size for x in v]


def embed(texts, tries=3):
    for t in range(tries):  # Ollama can fail once while it swaps models on the GPU
        r = requests.post(f'{OLLAMA}/api/embed', json={'model': EMBED_MODEL, 'input': texts}, timeout=600)
        if r.ok:
            return r.json()['embeddings']
        time.sleep(2 * (t + 1))
    r.raise_for_status()


def words_query(q):
    """Every word must appear, and a "quoted title" must appear word for word."""
    parts = [' '.join(re.findall(r'\w+', quoted or plain)) if quoted else re.findall(r'\w+', plain)
             for quoted, plain in re.findall(r'["“„]([^"”“]*)["”“]|([^"“„”]+)', q)]
    terms = [t for p in parts for t in ([p] if isinstance(p, str) else p) if t]
    return ' '.join(f'"{t}"' for t in terms)


_vectors = {}  # rowid -> (notice id, vector); chunks never change, so each is read from the file once


def load(db):
    for r in db.execute('select rowid, notice_id, embedding from chunks where rowid > ?', (max(_vectors, default=0),)):
        _vectors[r['rowid']] = (r['notice_id'], floats(r['embedding']))


def read(db, rowids):
    rows = {r['rowid']: r for r in db.execute(
        f"""select c.rowid, c.id, c.notice_id, c.page, c.text, n.title, n.buyer, n.deadline, n.value_eur, n.url, n.cpv
            from chunks c join notices n on n.id = c.notice_id where c.rowid in ({','.join('?' * len(rowids))})""", rowids)}
    return [{c: rows[i][c] for c in COLUMNS[:-1]} for i in rowids]


def search(vec, q, open_only=False, k=40):
    """Top k chunks. Vector search finds meaning, full-text finds exact words (codes, names, CPV numbers).
    Reciprocal rank fusion merges the two lists without tuning weights."""
    with connect() as db:
        load(db)
        now = datetime.now().isoformat(' ', 'seconds')
        allowed = {i for i, in db.execute('select id from notices where not ? or deadline > ?', (open_only, now))}
        v = unit(vec)
        near = heapq.nlargest(40, ((sumprod(v, e), -i) for i, (n, e) in _vectors.items() if n in allowed))
        terms = words_query(q)
        exact = [i for i, n in db.execute(
            'select w.rowid, c.notice_id from words w join chunks c on c.rowid = w.rowid where words match ? '
            'order by bm25(words), w.rowid', (terms,)) if n in allowed][:40] if terms else []
        score = {}
        for ranked in ([-i for _, i in near], exact):
            for place, i in enumerate(ranked, 1):
                score[i] = score.get(i, 0) + 1 / (60 + place)
        best = sorted(score, key=lambda i: (-score[i], i))[:k]
        return [dict(r, score=score[i]) for i, r in zip(best, read(db, best))]


def closest(vec, notice_id, k):
    """The k chunks of one tender that are closest in meaning to the question."""
    with connect() as db:
        load(db)
        v = unit(vec)
        near = heapq.nlargest(k, ((sumprod(v, e), -i) for i, (n, e) in _vectors.items() if n == notice_id))
        return read(db, [-i for _, i in near])


def fix(s):
    """Some notices are stored double-encoded on the site (PĂ‹R instead of PËR). Undo that."""
    if not isinstance(s, str) or not any(m in s for m in ('Ă', 'Ã', 'Ä')):
        return s
    for enc in ('cp1250', 'cp1252'):
        try:
            return s.encode(enc).decode('utf8')
        except UnicodeError:
            pass
    return s


def date(s, fmt):
    try:
        return datetime.strptime(s, fmt)
    except (TypeError, ValueError):
        return None


def add(notices, chunks, say=lambda done, total: None):
    """Puts tenders and their chunks in the index. Only new chunks are embedded."""
    with connect() as db:
        for n in notices:
            deadline, published = date(n.get('deadline'), '%d.%m.%Y %H:%M'), date(n.get('published'), '%d.%m.%Y')
            db.execute(f"insert or ignore into notices values ({','.join('?' * 11)})",
                       (n['id'], n.get('code'), fix(n.get('title')), fix(n.get('buyer')), n.get('contract_type'),
                        fix(n.get('cpv')), fix(n.get('procedure')), n.get('value_eur'), deadline and str(deadline),
                        published and str(published.date()), n['url']))
        have = {i for i, in db.execute('select id from chunks')}
        todo = [c for c in chunks if c['id'] not in have]
        for k in range(0, len(todo), 32):
            batch = todo[k:k + 32]
            for c, v in zip(batch, embed([fix(c['text']) for c in batch])):
                row = db.execute('insert into chunks values (?,?,?,?,?)', (c['id'], c['notice_id'], c['page'], fix(c['text']),
                                                                           array('f', unit(v)).tobytes())).lastrowid
                db.execute('insert into words (rowid, text) values (?,?)', (row, fix(c['text'])))
            db.commit()
            say(min(k + 32, len(todo)), len(todo))


def main():
    notices = [json.loads(l) for l in (DATA / 'notices.jsonl').open(encoding='utf8')]
    chunks = [json.loads(l) for l in (DATA / 'chunks.jsonl').open(encoding='utf8')]
    add(notices, chunks, lambda done, total: print(f'{done}/{total}', end='\r'))
    print('\ndone')


if __name__ == '__main__':
    main()

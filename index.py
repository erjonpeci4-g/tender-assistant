"""Embed chunks with bge-m3 (local, via Ollama) and store them in Postgres + pgvector.

python index.py      -> fills the notices and chunks tables (only new chunks are embedded)
"""
import json, re, time
from datetime import datetime
from pathlib import Path

import psycopg
import requests

DATA = Path(__file__).parent / 'data'
DB = 'postgresql://tender:tender@localhost:5442/tender'
OLLAMA = 'http://localhost:11434'
EMBED_MODEL = 'bge-m3'  # 1024 dims, multilingual, works for Albanian

SCHEMA = """
create extension if not exists vector;
create table if not exists notices (
  id bigint primary key, code text, title text, buyer text, contract_type text, cpv text,
  procedure text, value_eur double precision, deadline timestamp, published date, url text);
create table if not exists chunks (
  id text primary key, notice_id bigint references notices(id), page int, text text,
  embedding vector(1024),
  tsv tsvector generated always as (to_tsvector('simple', text)) stored);
create index if not exists chunks_tsv on chunks using gin (tsv);
create index if not exists chunks_vec on chunks using hnsw (embedding vector_cosine_ops);
"""


def embed(texts, tries=3):
    for t in range(tries):  # Ollama can fail once while it swaps models on the GPU
        r = requests.post(f'{OLLAMA}/api/embed', json={'model': EMBED_MODEL, 'input': texts}, timeout=600)
        if r.ok:
            return r.json()['embeddings']
        time.sleep(2 * (t + 1))
    r.raise_for_status()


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


def main():
    notices = [json.loads(l) for l in (DATA / 'notices.jsonl').open(encoding='utf8')]
    chunks = [json.loads(l) for l in (DATA / 'chunks.jsonl').open(encoding='utf8')]
    with psycopg.connect(DB) as db:
        db.execute(SCHEMA)
        for n in notices:
            db.execute(
                """insert into notices values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   on conflict (id) do nothing""",
                (n['id'], n.get('code'), fix(n.get('title')), fix(n.get('buyer')), n.get('contract_type'), fix(n.get('cpv')),
                 fix(n.get('procedure')), n.get('value_eur'), date(n.get('deadline'), '%d.%m.%Y %H:%M'),
                 date(n.get('published'), '%d.%m.%Y'), n['url']))
        have = {r[0] for r in db.execute('select id from chunks')}
        todo = [c for c in chunks if c['id'] not in have]
        print(f'{len(todo)} chunks to embed')
        for k in range(0, len(todo), 32):
            batch = todo[k:k + 32]
            for c, v in zip(batch, embed([fix(c['text']) for c in batch])):
                db.execute('insert into chunks (id, notice_id, page, text, embedding) values (%s,%s,%s,%s,%s)',
                           (c['id'], c['notice_id'], c['page'], fix(c['text']), str(v)))
            db.commit()
            print(f'{min(k + 32, len(todo))}/{len(todo)}', end='\r')
    print('\ndone')


if __name__ == '__main__':
    main()

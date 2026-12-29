"""Optional: the same index in Postgres + pgvector instead of the built-in SQLite file, for bigger collections.

docker compose up -d
python pg.py                                  # copies data/tenders.db into Postgres
STORE=postgres python ask.py "question"       # searches there
python pg.py --compare                        # do both find the same tenders?
"""
import json, sys, time
from pathlib import Path

import psycopg

import index

DB = 'postgresql://tender:tender@localhost:5442/tender'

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

SEARCH = """
with v as (
  select c.id, row_number() over (order by c.embedding <=> %(vec)s::vector) r
  from chunks c join notices n on n.id = c.notice_id
  where (not %(open)s or n.deadline > now())
  order by c.embedding <=> %(vec)s::vector limit 40),
t as (
  select c.id, row_number() over (order by ts_rank(c.tsv, q) desc) r
  from chunks c join notices n on n.id = c.notice_id, websearch_to_tsquery('simple', %(q)s) q
  where c.tsv @@ q and (not %(open)s or n.deadline > now())
  order by ts_rank(c.tsv, q) desc limit 40)
select c.id, c.notice_id, c.page, c.text, n.title, n.buyer, n.deadline, n.value_eur, n.url, n.cpv,
       coalesce(1.0/(60+v.r),0) + coalesce(1.0/(60+t.r),0) score
from chunks c join notices n on n.id = c.notice_id
left join v on v.id = c.id left join t on t.id = c.id
where v.id is not null or t.id is not null
order by score desc limit %(k)s
"""


def search(vec, q, open_only=False, k=40):
    with psycopg.connect(DB) as db:
        rows = db.execute(SEARCH, {'vec': str(vec), 'q': q, 'open': open_only, 'k': k}).fetchall()
    return [dict(zip(index.COLUMNS, r)) for r in rows]


def copy():
    with index.connect() as a, psycopg.connect(DB) as b:
        b.execute(SCHEMA)
        for r in a.execute('select * from notices'):
            b.execute(f"insert into notices values ({','.join(['%s'] * 11)}) on conflict (id) do nothing", tuple(r))
        have = {i for i, in b.execute('select id from chunks')}
        for r in a.execute('select id, notice_id, page, text, embedding from chunks').fetchall():
            if r['id'] not in have:
                b.execute('insert into chunks (id, notice_id, page, text, embedding) values (%s,%s,%s,%s,%s)',
                          (r['id'], r['notice_id'], r['page'], r['text'], str(list(index.floats(r['embedding'])))))
        print(b.execute('select count(*) from chunks').fetchone()[0], 'chunks in Postgres')


def compare():
    """The 15 tenders each store hands to the reranker, on the 100 test questions."""
    first = lambda hits: list(dict.fromkeys(h['notice_id'] for h in hits))[:15]
    cases = [json.loads(l) for l in (Path(__file__).parent / 'eval' / 'answers.jsonl').open(encoding='utf8')]
    shared, right, t = [], {'sqlite': 0, 'postgres': 0}, {'sqlite': 0, 'postgres': 0}
    for c in cases:
        vec, got = index.embed([c['q']])[0], {}
        for name, find in (('sqlite', index.search), ('postgres', search)):
            t0 = time.time()
            got[name] = first(find(vec, c['q']))
            t[name] += time.time() - t0
            right[name] += c['notice_id'] in got[name]
        shared.append(len(set(got['sqlite']) & set(got['postgres'])) / 15)
    asked = sum(c['notice_id'] is not None for c in cases)
    print(f'same tenders: {sum(shared) / len(shared):.1%}')
    for name in right:
        print(f'{name}: right tender among the 15 for {right[name]} of {asked}, {t[name] / len(cases) * 1000:.0f} ms a search')


if __name__ == '__main__':
    compare() if '--compare' in sys.argv else copy()

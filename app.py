"""Kosovo Tenders: an assistant for the newest public tenders.

python start.py      # sets everything up, then runs this

Say what your company does and it finds the tenders that fit (match.py). Open a tender and ask about it: the answer
comes from its notice, with the same code as ask.py. Buyers file many tenders under "various services", where nobody
looks, so when the official category is not one of the 25 the app knows, the classifier picks one from the title.
Each start reads the newest tenders from e-Prokurimi into data/app.db, one request per second; nothing is bundled with
the app. data/tenders.db, which the evals use, is not touched.
"""
import json, os, re, sys, threading
from array import array
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ['TRACE'] = '0'
import requests  # noqa: E402

import ask, chunk, classify, guard, index, match, scrape  # noqa: E402, E401

HERE = Path(__file__).resolve().parent
PORT = 8012
NEWEST = 30  # tenders to read on a start
MAX_CHARS = 300
FILES = {'/': ('app/page.html', 'text/html; charset=utf-8'), '/font': ('app/fonts/inter-tight.woff2', 'font/woff2'),
         '/crest': ('app/crest.svg', 'image/svg+xml')}
PLAIN = 'create table if not exists plain (id integer primary key, english text, meaning blob)'
# A framework contract has its length on a line of its own and leaves the usual line empty, which ask.py reads as
# "not recorded". So the empty line goes, and questions about the length also look for the other line.
LENGTH = re.compile(r'how long|length|duration|zgjat|sa kohë', re.I)
LENGTH_LINE = 'Kohëzgjatja e kontratës publike kornizë: në muaj'
NO_LENGTH = re.compile(r'Kohëzgjatja në muaj[ \t]*apo ditë[ \t]*\(nga dhënia e kontratës\)')
CITED = re.compile(r'\\?\[([\d,\s]+)\]')
AGAIN = re.compile(r'(\[[\d,]+\])(?:(?:\s|,|\band\b|\bdhe\b)*\1)+')  # [1], [1] and [1]
OPENER = re.compile(r'^(?:according to|based on|sipas|bazuar në)\s+(?:the\s+)?(?:provided\s+)?'
                    r'(?:sources?|notices?|documents?|dokument\w*|njoftim\w*)(?:\s+provided|\s+të dhën\w*)?\s*(?:\[1\])?\s*,\s*', re.I)
INTRO = re.compile(r'\A\s*(?:[^\n]*:\s*\n\s*)+(?=(?:[*•-]|\d+\.)\s)')  # "Here is a list of the documents:"

index.DB = index.DATA / 'app.db'
loading = {'done': 0, 'total': 0, 'busy': True, 'error': ''}
one_at_a_time = threading.Lock()  # there is one model
classifier, sorted_by, meanings = None, {}, {}  # notice id -> its category, and what its title means


def load():
    """Reads the newest tenders that are not in the index yet."""
    try:
        understand()  # if the last run was stopped half-way
        with index.connect() as db:
            have = {i for i, in db.execute('select id from notices')}
        new = [i for i in scrape.notice_ids()[:NEWEST] if i not in have]
        loading['total'] = len(new)
        for i in new:
            try:
                n = scrape.notice(i)
                if n.get('title'):
                    index.add([n], chunk.chunks(n))
                    understand()
            except requests.RequestException as e:
                if e.request is not None and e.request.url.startswith(index.OLLAMA):
                    raise
                print(i, 'skipped:', e, file=sys.stderr)
            loading['done'] += 1
    except requests.RequestException as e:
        ours = e.request is not None and e.request.url.startswith(index.OLLAMA)
        loading['error'] = 'ollama' if ours else 'portal'
    finally:
        loading['busy'] = False


def understand():
    """Gives every tender without one an English title and the meaning of that title."""
    with index.connect() as db:
        db.execute(PLAIN)
        todo = db.execute('select id, title, cpv from notices where id not in (select id from plain)').fetchall()
        for r in todo:
            english, meaning = match.tender(r['title'], category(r['title'], r['cpv'])['code'])
            db.execute('insert into plain values (?,?,?)', (r['id'], english, array('f', meaning).tobytes()))
            db.commit()


def category(title, cpv):
    """The buyer's own category if it is on the board, else the classifier's best guesses."""
    official = (cpv or '')[:2]
    if official in classifier.classes:
        return {'code': official, 'by': 'buyer', 'guesses': []}
    guesses = classifier.top(title)
    return {'code': guesses[0]['code'], 'by': 'ai', 'guesses': guesses}


def state():
    """Every tender that is still open, newest first."""
    with index.connect() as db:
        db.execute(PLAIN)
        rows = db.execute('select n.id, title, buyer, deadline, value_eur, url, cpv, english, meaning from notices n join plain p on p.id = n.id '
                          'where deadline > ? order by published desc, n.id desc', (datetime.now().isoformat(' ', 'seconds'),)).fetchall()
    for r in rows:
        if r['id'] not in sorted_by:
            sorted_by[r['id']], meanings[r['id']] = category(r['title'], r['cpv']), index.floats(r['meaning'])
    return dict(loading, categories=match.CATEGORIES,
                tenders=[{k: r[k] for k in ('id', 'title', 'english', 'buyer', 'deadline', 'value_eur', 'url')}
                         | {k: sorted_by[r['id']][k] for k in ('code', 'by')} for r in rows])


def find(text):
    """The open tenders that fit a company, closest first."""
    tenders = [(t['id'], t['code'], meanings[t['id']]) for t in state()['tenders']]
    with one_at_a_time:
        return {'ids': match.rank(*match.company(text), tenders)}


def by_tender(text, cited):
    """The model cites passages. The page shows tenders, so [1, 2] from one tender becomes one number."""
    tenders, number = [], {}
    for n, h in cited:
        t = next((t for t in tenders if t['id'] == h['notice_id']), None)
        if t is None:
            t = {k: h[k] for k in ('title', 'buyer', 'deadline', 'value_eur', 'url')} | {'id': h['notice_id'], 'passages': []}
            tenders.append(t)
        number[n] = tenders.index(t) + 1
        t['passages'].append({'page': h['page'], 'text': h['text'].split('\n', 1)[-1]})  # the first line repeats the title
    text = CITED.sub(lambda m: '[' + ','.join(map(str, sorted({number[int(n)] for n in re.findall(r'\d+', m[1])
                                                               if int(n) in number}))) + ']', text).replace('[]', '')
    text = AGAIN.sub(r'\1', re.sub(r'\(\s*((?:\[[\d,]+\](?:\s|,|and|dhe)*)+)\)', r'\1', text)).strip()
    if len(tenders) == 1:  # its notice is right there, so a number and "according to the notices" say nothing
        text = re.sub(r'^here[’\']s [^\n]*:\s*\n+', '', text, flags=re.I)
        text = re.sub(r'\s*\[1\]', '', OPENER.sub('', text)).strip()
        text = text[:1].upper() + text[1:]
    return {'answer': text, 'tenders': tenders}


def passages(q, tender):
    """The 12 passages of one tender that are closest to the question."""
    length = LENGTH.search(q)
    found = index.closest(ask.embed([f'{q} {LENGTH_LINE}' if length else q])[0], tender, 12)
    if length and any(LENGTH_LINE in p['text'] for p in found):
        found = [dict(p, text=NO_LENGTH.sub('', p['text'])) for p in found]
    return [found] if found else []


def respond(q, tender, lang=None):
    """Answers a question from one tender's notice."""
    if lang == 'en' and not guard.SQ_WORDS.search(q):  # "Any fees?" is too short to tell the language from
        q += ' (answer in English)'
    elif lang == 'sq' and guard.lang(q) == 'sq':  # else it sometimes starts in English
        q += ' (përgjigju vetëm në shqip)'
    with one_at_a_time:
        # a question about personal data is refused either way, so don't search first
        groups = [] if guard.asks_for_personal_data(q) else passages(q, tender)
        said = by_tender(*ask.answer(q, groups))
    answer = INTRO.sub('', said['answer'])
    return {'answer': answer, 'passages': length_proof(q, answer, groups) or [p for t in said['tenders'] for p in t['passages']]}


def length_proof(q, answer, groups):
    """The model often cites the wrong page for a framework contract's length. Show the line that has it."""
    for p in (p for g in groups for p in g if LENGTH.search(q)):
        line = re.search(re.escape(LENGTH_LINE) + r'\s*(\d+)', p['text'])
        if line and re.search(rf'\b{line[1]}\b', answer):
            return [{'page': p['page'], 'text': guard.redact(p['text'].split('\n', 1)[-1])[0]}]


class Handler(BaseHTTPRequestHandler):
    def reply(self, body, kind='application/json', status=200):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode('utf8')
        self.send_response(status)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        """Only this computer's own page may use the app, not another site open in the browser."""
        if self.headers.get('Host', '').rsplit(':', 1)[0] in ('127.0.0.1', 'localhost'):
            return True
        self.reply({'error': f'Open the app at http://127.0.0.1:{PORT}'}, status=400)

    def do_GET(self):
        if not self.local():
            return
        if self.path == '/state':
            return self.reply(state())
        if self.path not in FILES:
            return self.reply({'error': 'not found'}, status=404)
        name, kind = FILES[self.path]
        self.reply((HERE / name).read_bytes(), kind)

    def do_POST(self):
        """/match: what a company does -> tender ids. /ask: a question about one tender -> the answer and its passages.
        Errors are short codes; the page says them in its language."""
        body = self.rfile.read(min(int(self.headers.get('Content-Length') or 0), 10_000))
        if not self.local():
            return
        if self.path not in ('/match', '/ask') or self.headers.get('Content-Type') != 'application/json':
            return self.reply({'error': 'not found'}, status=404)
        try:
            body = json.loads(body)
            text = ' '.join(str(body['text' if self.path == '/match' else 'question']).split())
            tender = int(body['tender']) if self.path == '/ask' else None
        except (ValueError, KeyError, TypeError):
            return self.reply({'error': 'unreadable'}, status=400)
        if not 2 < len(text) <= MAX_CHARS:
            return self.reply({'error': 'question'}, status=400)
        try:
            self.reply(find(text) if tender is None else respond(text, tender, body.get('lang')))
        except requests.RequestException:
            self.reply({'error': 'ollama'}, status=503)
        except ConnectionError:
            pass  # the page was closed
        except Exception as e:
            print(repr(e), file=sys.stderr)
            self.reply({'error': 'broken'}, status=500)

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = sys.platform != 'win32'  # on Windows this would let two copies share the port


if __name__ == '__main__':
    index.DATA.mkdir(exist_ok=True)
    try:
        server = Server(('127.0.0.1', PORT), Handler)
    except OSError:
        sys.exit(f'Another program is using port {PORT}. Close it, then run this again.')
    classifier = classify.Model()
    threading.Thread(target=load, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass

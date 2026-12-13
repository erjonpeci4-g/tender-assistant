"""Collect Kosovo public tender notices and their PDFs from e-Prokurimi.

python scrape.py --limit 40          # newest 40 contract notices (B05)
Writes data/notices.jsonl and data/pdf/<notice id>/<file>.pdf
"""
import argparse, json, re, time
from pathlib import Path
from urllib.parse import unquote, urljoin

import requests
from bs4 import BeautifulSoup

SITE = 'https://e-prokurimi.rks-gov.net'
BASE = SITE + '/SPIN_PROD/application/ipn/DocumentManagement/'
DATA = Path(__file__).parent / 'data'
WAIT = 1.0  # seconds between requests, to be polite to a public site

FIELDS = {  # caption span id suffix -> our field name
    'uiNaruciteljCaption': 'buyer',
    'uiBrojObjaveCaption': 'code',
    'uiNaslovCaption': 'title',
    'uiVrstaObjaveCaption': 'notice_type',
    'uiVrstaUgovoraCaption': 'contract_type',
    'uiCpvCaption': 'cpv',
    'uiVrstaPostupkaCaption': 'procedure',
    'uiProcijenjenaVrijednostCaption': 'value_eur',
    'uiRokZaDostavuPonudaCaption': 'deadline',
    'uiDatumObjaveCaption': 'published',
}

s = requests.Session()
s.headers['User-Agent'] = 'Mozilla/5.0 (tender-assistant research project)'


def soup(content):
    # The site says utf-8 but sends Windows-1252 (ë, ç)
    return BeautifulSoup(content, 'html.parser', from_encoding='windows-1252')


def get(url, **kw):
    time.sleep(WAIT)
    r = s.get(url, timeout=60, **kw)
    r.raise_for_status()
    return r


def notice_ids(kind='B05'):
    """Notice ids of one type from the public list, newest first."""
    page = soup(get(BASE + 'NewPreglediDokumenataFrm.aspx').content)
    ids = []
    for head in page.find_all(string=re.compile(rf'^\s*{kind} ')):
        group = head.parent.find_next_sibling('ul')  # each <h2> type heading is followed by its own list
        if group is None:
            continue
        for a in group.find_all('a', href=re.compile(r'DokumentPodaciFrm\.aspx\?id=\d+')):
            i = int(a['href'].split('id=')[1])
            if i not in ids:
                ids.append(i)
    return ids


def notice(i):
    url = BASE + f'DokumentPodaciFrm.aspx?id={i}'
    r = get(url)
    page = soup(r.content)
    n = {'id': i, 'url': url}
    for span in page.select('span[id$=Caption]'):
        key = FIELDS.get(span['id'].split('_')[-1])
        if not key:
            continue
        cells = span.find_parent('td').find_next_siblings('td')
        if cells:
            n[key] = ' '.join(cells[0].get_text(' ', strip=True).split())
    if 'value_eur' in n:
        v = re.sub(r'[^\d.]', '', n['value_eur'].replace(',', ''))
        n['value_eur'] = float(v) if v else None

    # Every PDF button on the page posts back and answers with window.open(<file url>)
    form = {x['name']: x.get('value', '') for x in page.select('input[type=hidden]') if x.get('name')}
    n['pdfs'] = []
    for a in page.select('a[id$=uiOpenDocumentPdf], a[id$=uiOpenDocument]'):
        m = re.search(r'PostBackOptions\("([^"]+)"', a.get('href', ''))
        if not m:
            continue
        target = m.group(1)
        time.sleep(WAIT)
        x = s.post(url, data=dict(form, __EVENTTARGET=target, __EVENTARGUMENT=''), timeout=60)
        m = re.search(r"window\.open\('([^']+)'", x.text)
        if not m:
            continue
        link = urljoin(SITE, m.group(1))
        name = unquote(re.search(r'fileName=([^&]+)', link).group(1))
        if not name.lower().endswith('.pdf'):
            continue
        out = DATA / 'pdf' / str(i) / re.sub(r'[^\w .()-]', '_', name)
        if not out.exists():
            f = get(link)
            if not f.content.startswith(b'%PDF'):
                continue
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(f.content)
        n['pdfs'].append(str(out.relative_to(DATA)))
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=40)
    ap.add_argument('--kind', default='B05')
    a = ap.parse_args()
    DATA.mkdir(exist_ok=True)
    path = DATA / 'notices.jsonl'
    done = {json.loads(l)['id'] for l in path.open(encoding='utf8')} if path.exists() else set()
    ids = [i for i in notice_ids(a.kind) if i not in done][: a.limit]
    print(f'{len(ids)} new {a.kind} notices')
    with path.open('a', encoding='utf8') as f:
        for k, i in enumerate(ids, 1):
            try:
                n = notice(i)
            except requests.RequestException as e:
                print(i, 'failed:', e)
                continue
            f.write(json.dumps(n, ensure_ascii=False) + '\n')
            f.flush()
            print(f"{k}/{len(ids)} {i} {n.get('title', '')[:60]} ({len(n['pdfs'])} pdf)")


if __name__ == '__main__':
    main()

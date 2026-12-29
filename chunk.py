"""Turn notice PDFs into searchable chunks.

python chunk.py   -> data/chunks.jsonl

B05 notices use one fixed form, numbered like "II.1.3)". A chunk is one numbered
section (small neighbours merged, long ones split), keeping its page for the citation.
Every chunk starts with the notice title and buyer, so it still makes sense on its own.
"""
import json, re
from pathlib import Path

import pypdf

DATA = Path(__file__).parent / 'data'
MAX, MIN = 1200, 200  # characters per chunk
SECTION = re.compile(r'^(?:NENI [IVX]+:|[IVX]+\.\d+(?:\.\d+)*\))', re.M)
PAGE_HEAD = re.compile(r'^B\d\d\s+Njoftim.*?\d+ / \d+\s*$', re.M)


def clean(t):
    t = re.sub(r'[-□■☐☑☒]', ' ', t)  # checkbox glyphs from the form
    t = PAGE_HEAD.sub('', t)
    t = re.sub(r'[ \t]+', ' ', t)
    return re.sub(r'\n\s*\n+', '\n', t).strip()


def sections(pdf):
    """(page, text) pieces, cut at every numbered heading."""
    out = []
    for page_no, page in enumerate(pypdf.PdfReader(pdf).pages, 1):
        text = clean(page.extract_text() or '')
        cuts = [m.start() for m in SECTION.finditer(text)]
        if not cuts or cuts[0] > 0:
            cuts = [0] + cuts
        for a, b in zip(cuts, cuts[1:] + [len(text)]):
            piece = text[a:b].strip()
            if piece:
                out.append((page_no, piece))
    return out


def pack(pieces):
    """Merge short neighbours on the same page, split anything too long."""
    chunks, carry = [], None  # a short piece (often a bare heading) joins the piece after it
    for page, text in pieces:
        if carry:
            page, text = carry[0], carry[1] + '\n' + text
            carry = None
        if len(text) < MIN:
            carry = (page, text)
        else:
            chunks.append((page, text))
    if carry:
        if chunks:
            chunks[-1] = (chunks[-1][0], chunks[-1][1] + '\n' + carry[1])
        else:
            chunks.append(carry)
    out = []
    for page, text in chunks:
        while len(text) > MAX:
            cut = text.rfind('\n', 0, MAX)
            cut = cut if cut > MIN else MAX
            out.append((page, text[:cut].strip()))
            text = text[cut:].strip()
        out.append((page, text))
    return out


def card(n):
    """One chunk with the notice's details, so filters and simple questions work."""
    rows = [('Titulli', 'title'), ('Blerësi', 'buyer'), ('Kodi', 'code'), ('Lloji i kontratës', 'contract_type'),
            ('FPP', 'cpv'), ('Procedura', 'procedure'), ('Vlera e parashikuar (EUR)', 'value_eur'),
            ('Afati për oferta', 'deadline'), ('Publikuar', 'published')]
    return '\n'.join(f'{label}: {n[k]}' for label, k in rows if n.get(k) not in (None, ''))


def chunks(n):
    """Everything searchable about one notice: its details, then its PDFs."""
    head = f"{n.get('title', '')} ({n.get('buyer', '')})"
    rows = [(0, card(n))]
    for rel in n['pdfs']:
        try:
            rows += pack(sections(DATA / rel))
        except Exception as e:  # a broken PDF shouldn't stop the run
            print(n['id'], rel, 'unreadable:', e)
    return [{'id': f"{n['id']}-{k}", 'notice_id': n['id'], 'page': page, 'text': f'{head}\n{text}'}
            for k, (page, text) in enumerate(rows)]


def main():
    notices = [json.loads(l) for l in (DATA / 'notices.jsonl').open(encoding='utf8')]
    total = 0
    with (DATA / 'chunks.jsonl').open('w', encoding='utf8') as f:
        for n in notices:
            for c in chunks(n):
                f.write(json.dumps(c, ensure_ascii=False) + '\n')
                total += 1
    print(f'{total} chunks from {len(notices)} notices')


if __name__ == '__main__':
    main()

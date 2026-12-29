"""Builds dist/kosovo-tenders.zip with only what someone needs to run the app. No tender data goes in.

python make_zip.py
"""
import zipfile
from pathlib import Path

HERE = Path(__file__).parent
FILES = ['start.py', 'app.py', 'match.py', 'classify.py', 'ask.py', 'guard.py', 'index.py', 'chunk.py', 'scrape.py', 'trace_llm.py',
         'app/page.html', 'app/crest.svg', 'app/categories.json', 'app/requirements.txt', 'app/fonts/inter-tight.woff2', 'app/fonts/OFL.txt',
         *[f'app/model/{f}' for f in ('info.json', 'vocabulary.json', 'idf.bin', 'weights.bin')]]

out = HERE / 'dist' / 'kosovo-tenders.zip'
out.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
    for f in FILES:
        data = (HERE / f).read_bytes()
        if f == 'guard.py':  # the example in a comment is a real office number; the file itself is hashed for the evals
            data = data.replace(b'+383 38 600 551', b'+383 38 000 000')
        z.writestr(f'kosovo-tenders/{f}', data)
print(out, f'{out.stat().st_size / 1024:.0f} KB')

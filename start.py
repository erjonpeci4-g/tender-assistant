"""Sets everything up and opens the page. Run it again any time; the setup is only slow the first time.

python start.py
"""
import shutil, subprocess, sys, threading, time, urllib.request, venv, webbrowser, json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENV = HERE / '.venv-app'
PY = ENV / ('Scripts/python.exe' if sys.platform == 'win32' else 'bin/python')
URL = 'http://127.0.0.1:8012'
OLLAMA = 'http://127.0.0.1:11434'


def get(url):
    try:
        return urllib.request.urlopen(url, timeout=3).read()
    except OSError:
        return None


def packages():
    done, wanted = ENV / 'installed.txt', (HERE / 'app' / 'requirements.txt').read_text()
    if PY.exists() and done.exists() and done.read_text() == wanted:
        return
    print('Installing the Python packages...')
    if not PY.exists():
        venv.create(ENV, with_pip=True)
    if subprocess.run([PY, '-m', 'pip', '--version'], capture_output=True).returncode:
        subprocess.run([PY, '-m', 'ensurepip'], check=True, capture_output=True)
    subprocess.run([PY, '-m', 'pip', 'install', '-q', '--disable-pip-version-check', '-r', HERE / 'app' / 'requirements.txt'], check=True)
    done.write_text(wanted)


def models():
    if get(OLLAMA) is None:
        if not shutil.which('ollama'):
            sys.exit('Ollama is missing. Install it from https://ollama.com/download, then run this again.')
        print('Starting Ollama...')
        subprocess.Popen(['ollama', 'serve'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(30):
            time.sleep(1)
            if get(OLLAMA) is not None:
                break
        else:
            sys.exit('Ollama did not start. Open it yourself, then run this again.')
    have = {m['name'] for m in json.loads(get(OLLAMA + '/api/tags'))['models']}
    for name, size in [('gemma3:4b', '3.4 GB'), ('bge-m3:latest', '1.2 GB')]:
        if name not in have:
            print(f'Downloading the model {name} ({size})...')
            subprocess.run(['ollama', 'pull', name], check=True)


def open_page():
    for _ in range(60):
        if get(URL) is not None:
            print(f'Ready: {URL}  (press Ctrl+C here to stop)')
            return webbrowser.open(URL)
        time.sleep(1)


if __name__ == '__main__':
    if sys.version_info < (3, 11):
        sys.exit('This needs Python 3.11 or newer: https://www.python.org/downloads')
    if get(URL) is not None:
        print(f'Already running: {URL}')
        webbrowser.open(URL)
        sys.exit()
    try:
        packages()
        models()
        threading.Thread(target=open_page, daemon=True).start()
        subprocess.run([PY, '-X', 'utf8', HERE / 'app.py'])
    except subprocess.CalledProcessError as e:
        sys.exit(f'This step failed: {" ".join(map(str, e.cmd))}')
    except KeyboardInterrupt:
        pass

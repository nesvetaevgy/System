"""One Windows entry point for the Docker journal."""
import argparse
import ctypes
import http.client
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parent
WEB = ROOT / 'backend'
HOST = '127.0.0.1'
URL = 'http://localhost/'
HEALTH = '/health/'
READY = b'journal-ready'
HTTP_TIMEOUT = 6
APP = 'school-journal'
TUNNEL = APP + '-ngrok'
OWNER = 'journal.root=' + str(ROOT)
FLAGS = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def command(*args):
    return subprocess.check_output(args, cwd=ROOT, creationflags=FLAGS, text=True, encoding='utf8').strip()


def require_branch(mode):
    if command('git', 'branch', '--show-current') != mode:
        raise RuntimeError(f'Для этого запуска нужна ветка {mode}.')
    if mode == 'main' and command('git', 'status', '--porcelain'):
        raise RuntimeError('Для запуска из main нужна чистая ветка main.')


def build(mode):
    require_branch(mode)
    image = APP + ':' + mode
    # Stage only versioned application sources. Never hand a working database to BuildKit.
    with tempfile.TemporaryDirectory(prefix='journal-build-') as directory:
        names = command('git', 'ls-files', '-z', '--', 'Dockerfile', '.dockerignore',
                        'devops/container.py', 'proxy/conf/nginx.conf', 'backend', 'frontend')
        for name in names.rstrip('\0').split('\0'):
            source = ROOT / name
            if source.is_file() and not source.is_symlink():
                dest = Path(directory) / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, dest)
        subprocess.run(['docker', 'build', '-t', image, directory], cwd=ROOT, creationflags=FLAGS, check=True)
    require_branch(mode)
    return command('docker', 'image', 'inspect', '--format', '{{.Id}}', image)


def owned(name):
    return command('docker', 'ps', '-aq', '--filter', 'label=' + OWNER,
                   '--filter', 'name=^/' + name + '$')


def remove(name):
    ident = owned(name)
    if ident:
        command('docker', 'stop', ident)
        if owned(name) == ident:
            command('docker', 'rm', ident)


def stop_tunnel():
    remove(TUNNEL)


def stop():
    stop_tunnel()
    remove(APP)


def start_services(mode='dev'):
    for path in ('db.sqlite3', '.journal-password', '.django-secret-key'):
        if not (WEB / path).is_file():
            raise RuntimeError('Проверьте базу, ключ и пароль журнала. Отсутствует ' + path)
    # Local networking is independent of the source branch. The gateway still requires main.
    branch = command('git', 'branch', '--show-current') if mode == 'dev' else 'main'
    if branch not in ('dev', 'main'):
        raise RuntimeError('Для локального запуска нужна ветка dev или main.')
    image = build(branch)
    if owned(TUNNEL):
        raise RuntimeError('Сначала закройте туннель командой run.py stop-tunnel.')
    current = owned(APP)
    if current:
        state = command('docker', 'inspect', '--format', '{{.Image}} {{.State.Running}} {{index .Config.Labels "journal.mode"}}', current)
        if state == f'{image} true {mode}':
            wait_ready(mode)
            return current
        remove(APP)
    ports = ['-p', '127.0.0.1:80:80', '-p', '127.0.0.1:8000:8001'] if mode == 'dev' else ['-p', '127.0.0.1:8088:8088']
    programs = ROOT.parent / 'Школа' / 'Рабочие программы'
    templates = []
    if mode == 'dev' and programs.is_dir():
        templates = ['--mount', f'type=bind,source={programs},target=/programs,readonly']
    scans = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'SchoolJournal' / 'Scans'
    scans.mkdir(parents=True, exist_ok=True)
    ident = command('docker', 'run', '-d', '--name', APP, '--label', OWNER,
                    '--label', 'journal.mode=' + mode, '--init', '--security-opt=no-new-privileges',
                    '--mount', f'type=bind,source={scans},target=/scans',
                    '-e', 'JOURNAL_SCANNER=1', '-e', 'JOURNAL_PAPER_DIR=/scans',
                    '--mount', f'type=bind,source={WEB},target=/state', *templates, '-e', 'JOURNAL_MODE=' + mode, *ports, image)
    wait_ready(mode)
    return ident


def wait_ready(mode):
    deadline = time.monotonic() + 60
    while True:
        try:
            if mode == 'main':
                verify_gateway()
            else:
                check_http(80)
            return
        except (ConnectionError, TimeoutError, http.client.HTTPException, RuntimeError) as error:
            if time.monotonic() >= deadline:
                raise RuntimeError('Журнал не готов. Проверьте Docker Desktop и порты.') from error
            time.sleep(.5)


def start_local():
    container = start_services()
    # Only the interactive browser runs on Windows. The relay exits with this dev container.
    subprocess.Popen([WEB / '.venv/Scripts/python.exe', '-B', '-X', 'utf8', '-m',
                      'interface.desktop_reader', container], cwd=WEB, creationflags=FLAGS,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def launch():
    start_local()
    os.startfile(URL)


def check_http(port):
    connection = http.client.HTTPConnection(HOST, port, timeout=HTTP_TIMEOUT)
    try:
        connection.request('GET', HEALTH)
        response = connection.getresponse()
        expected_proxy = 'local-v1' if port == 80 else None
        if (response.status == 200 and response.getheader('X-Journal-Proxy') == expected_proxy
                and response.read(len(READY) + 1) == READY):
            return True
    except ConnectionRefusedError:
        raise
    except TimeoutError as error:
        raise RuntimeError(f'Сервер на порту {port} не ответил за {HTTP_TIMEOUT} секунд. Повторите запуск.') from error
    except (http.client.HTTPException, OSError, ValueError):
        pass
    finally:
        connection.close()
    raise RuntimeError(f'На порту {port} получен неожиданный ответ. Проверьте запуск Django и nginx.')


def launch_once():
    # Keep the lock only while starting services, never while showing an error.
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    mutex = kernel.CreateMutexW(None, False, 'Local\\SchoolJournalStartup')
    if not mutex:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if ctypes.get_last_error() != 183:  # ERROR_ALREADY_EXISTS
            launch()
    finally:
        kernel.CloseHandle(mutex)


def verify_gateway():
    # Verify both closed anonymous access and HTTPS enforcement before the tunnel starts.
    for scheme, path, status in (
        ('http', HEALTH, 403),
        ('https', HEALTH, 200),
        ('https', '/interface/get_journal', 401),
        ('https', '/interface/papers', 401),
        ('https', '/mediafiles/probe.jpg', 401),
        ('https', '/interface/backup', 404),
        ('https', '/admin/', 404),
    ):
        connection = http.client.HTTPConnection(HOST, 8088, timeout=HTTP_TIMEOUT)
        try:
            headers = {'Host': 'probe.ngrok-free.dev', 'X-Forwarded-Proto': scheme}
            connection.request('GET', path, headers=headers)
            response = connection.getresponse()
            if response.getheader('X-Journal-Proxy') != 'public-v1':
                raise RuntimeError('На порту 8088 нет ожидаемого прокси журнала.')
            if response.status != status:
                raise RuntimeError(f'Порт 8088, {path}: ожидался HTTP {status}, получен {response.status}.')
            if status == 200 and response.read(len(READY) + 1) != READY:
                raise RuntimeError('На порту 8088 не обнаружен шлюз журнала.')
        finally:
            connection.close()


def tunnel(domain):
    require_branch('main')
    if domain and not re.fullmatch(r'[a-z0-9-]+\.ngrok-free\.(dev|app)', domain):
        raise ValueError('Укажите только домен ngrok без https и пути.')
    config = Path(os.environ['LOCALAPPDATA']) / 'ngrok/ngrok.yml'
    if not config.is_file():
        raise RuntimeError('Настройте ngrok по инструкции в README.md.')
    ident = start_services('main')
    require_branch('main')
    verify_gateway()
    args = ['docker', 'run', '--rm', '-it', '--name', TUNNEL, '--label', OWNER,
            '--network', 'container:' + ident, '--log-driver', 'none',
            '--mount', f'type=bind,source={config},target=/ngrok.yml,readonly',
            'ngrok/ngrok:3', 'http', '127.0.0.1:8088', '--config=/ngrok.yml', '--inspect=false']
    if domain:
        args.append('--url=https://' + domain)
    try:
        subprocess.run(args, cwd=ROOT, check=True)
    except KeyboardInterrupt:
        stop_tunnel()


def powershell(script):
    subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                    "$ErrorActionPreference='Stop';" + script], cwd=ROOT, check=True)


def shortcut():
    powershell(r"""
    $root = (Get-Location).Path
    $desktop = [Environment]::GetFolderPath('DesktopDirectory')
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut((Join-Path $desktop 'Журнал.lnk'))
    $link.TargetPath = Join-Path $root 'backend\.venv\Scripts\pythonw.exe'
    $link.Arguments = '"' + (Join-Path $root 'run.py') + '"'
    $link.WorkingDirectory = $root
    $link.IconLocation = (Join-Path $root 'journal.ico') + ',0'
    $link.Description = 'Открыть электронный журнал'
    $link.Save()
    """)


def main():
    parser = argparse.ArgumentParser(description='Электронный журнал')
    parser.add_argument('action', nargs='?', default='open',
                        choices=['open', 'start', 'stop', 'shortcut', 'ngrok', 'stop-tunnel'])
    parser.add_argument('--domain', help='Назначенный домен ngrok')
    args = parser.parse_args()
    actions = {'open': launch_once, 'start': start_local, 'stop': stop, 'stop-tunnel': stop_tunnel,
               'shortcut': shortcut, 'ngrok': lambda: tunnel(args.domain)}
    actions[args.action]()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as error:
        import sys
        if sys.stderr is None:
            ctypes.windll.user32.MessageBoxW(None, str(error), 'Журнал', 0x10)
        else:
            print(error, file=sys.stderr)
        raise SystemExit(1)

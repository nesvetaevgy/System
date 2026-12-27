"""Windows desktop entry point for the local journal."""
import argparse
import re
import shutil
import ctypes
import http.client
import os
from pathlib import Path
import socket
import subprocess
import time


ROOT = Path(__file__).resolve().parent
WEB = ROOT / 'backend'
PROXY = ROOT / 'proxy'
INDEX = ROOT / 'frontend' / 'build' / 'index.html'
HOST = '127.0.0.1'
URL = f'http://{HOST}/'
HEALTH = '/health/'
READY = b'journal-ready'
HTTP_TIMEOUT = 6
STARTUP_TIMEOUT = 30


def port_free(port):
    # Windows can take over two seconds to refuse a loopback connection.
    # Test availability directly instead of inferring it from an HTTP timeout.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            probe.bind((HOST, port))
        except OSError:
            return False
        return True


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
        return False
    except TimeoutError as error:
        raise RuntimeError(f'Сервер на порту {port} не ответил за {HTTP_TIMEOUT} секунд. Повторите запуск.') from error
    except (http.client.HTTPException, OSError, ValueError):
        pass
    finally:
        connection.close()
    raise RuntimeError(f'На порту {port} получен неожиданный ответ. Проверьте запуск Django и nginx.')


def ready(port):
    return not port_free(port) and check_http(port)


def ensure_service(port, command, directory):
    if ready(port):
        return
    process = subprocess.Popen(command, cwd=directory, creationflags=subprocess.CREATE_NO_WINDOW,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + STARTUP_TIMEOUT
    delay = 0.05
    while time.monotonic() < deadline:
        if ready(port):
            return
        if process.poll() is not None:
            break
        # Detect a fast nginx start early without busy polling during Django startup.
        time.sleep(delay)
        delay = min(delay * 2, 0.25)
    raise RuntimeError(f'Не удалось запустить {command[0].name} на порту {port}. См. раздел запуска в README.md.')


def start_services():
    if not INDEX.is_file():
        raise RuntimeError('Отсутствует frontend/build/index.html. Соберите интерфейс журнала.')
    if not (WEB / 'db.sqlite3').is_file():
        raise RuntimeError('Не найдена база журнала backend/db.sqlite3.')
    if not (WEB / '.journal-password').is_file():
        raise RuntimeError('Сначала настройте пароль журнала по инструкции в README.md.')
    python = WEB / '.venv' / 'Scripts' / 'python.exe'
    ensure_service(8000, [
        python, '-X', 'utf8', '-m', 'waitress', f'--listen={HOST}:8000',
        '--max-request-body-size=16777216', 'web.wsgi:application',
    ], WEB)
    ensure_service(80, [PROXY / 'nginx.exe'], PROXY)


def launch():
    start_services()
    os.startfile(URL)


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
    if domain and not re.fullmatch(r'[a-z0-9-]+\.ngrok-free\.(dev|app)', domain):
        raise ValueError('Укажите только домен ngrok без https и пути.')
    executable = shutil.which('ngrok.exe') or Path(os.environ['LOCALAPPDATA']) / 'Programs/ngrok/ngrok.exe'
    if not Path(executable).is_file():
        raise RuntimeError('Установите ngrok из Microsoft Store.')
    start_services()
    verify_gateway()
    command = [executable, 'http', '127.0.0.1:8088', '--inspect=false']
    if domain:
        command.append('--url=https://' + domain)
    # A running tunnel owns this mutex until the console closes.
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel.CreateMutexW(None, False, 'Local\\SchoolJournalTunnel')
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if ctypes.get_last_error() == 183:
            raise RuntimeError('Туннель журнала уже запущен.')
        subprocess.run(command, check=True)
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))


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


def stop_tunnel():
    powershell(r"""
    $python = Join-Path (Get-Location).Path 'backend\.venv\Scripts\python.exe'
    foreach ($agent in Get-CimInstance Win32_Process -Filter "Name='ngrok.exe'") {
        if ($agent.CommandLine -notlike '*http 127.0.0.1:8088 --inspect=false*') { continue }
        $runner = Get-CimInstance Win32_Process -Filter "ProcessId=$($agent.ParentProcessId)"
        if ($runner.CommandLine -notmatch 'run\.py"?\s+ngrok(\s|$)') { continue }
        $venv = Get-CimInstance Win32_Process -Filter "ProcessId=$($runner.ParentProcessId)"
        if ($runner.ExecutablePath -eq $python -or $venv.ExecutablePath -eq $python) {
            Stop-Process -Id $agent.ProcessId
        }
    }
    """)


def stop():
    stop_tunnel()
    # Only stop services identified by both the journal probe and their executable.
    if ready(80):
        subprocess.run([PROXY / 'nginx.exe', '-s', 'quit'], cwd=PROXY, check=True)
    if ready(8000):
        powershell(r"""
        $listener = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 8000 -State Listen
        $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
        $parent = Get-CimInstance Win32_Process -Filter "ProcessId=$($proc.ParentProcessId)"
        $python = Join-Path (Get-Location).Path 'backend\.venv\Scripts\python.exe'
        if (($parent.ExecutablePath -ne $python -and $proc.ExecutablePath -ne $python) -or
            $proc.CommandLine -notlike '*-m waitress *web.wsgi:application*') { throw 'Unknown server' }
        Stop-Process -Id $proc.ProcessId
        """)


def main():
    parser = argparse.ArgumentParser(description='Электронный журнал')
    parser.add_argument('action', nargs='?', default='open',
                        choices=['open', 'start', 'stop', 'shortcut', 'ngrok', 'stop-tunnel'])
    parser.add_argument('--domain', help='Назначенный домен ngrok')
    args = parser.parse_args()
    actions = {'open': launch_once, 'start': start_services, 'stop': stop, 'stop-tunnel': stop_tunnel,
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

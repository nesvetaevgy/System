"""Windows desktop entry point for the local journal."""
import ctypes
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import time


ROOT = Path(__file__).resolve().parent
WEB = ROOT / 'backend'
PROXY = ROOT / 'prx'
INDEX = ROOT / 'frontend' / 'build' / 'index.html'
HOST = '127.0.0.1'
URL = f'http://{HOST}/'
API = '/interface/get_all_subjects'
HTTP_TIMEOUT = 6
STARTUP_TIMEOUT = 30
MAX_RESPONSE_SIZE = 65536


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


def matches_journal(response, path):
    if response.status != 200:
        return False
    content = response.read(MAX_RESPONSE_SIZE + 1)
    if len(content) > MAX_RESPONSE_SIZE:
        return False
    if path == '/':
        return content == INDEX.read_bytes()
    if path != API:
        return False
    data = json.loads(content)
    return isinstance(data, dict) and data.get('ok') is True and isinstance(data.get('result'), list)


def check_http(port, path):
    connection = http.client.HTTPConnection(HOST, port, timeout=HTTP_TIMEOUT)
    try:
        connection.request('GET', path)
        if matches_journal(connection.getresponse(), path):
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


def ready(port, path):
    return not port_free(port) and check_http(port, path)


def ensure_service(port, path, command, directory):
    if ready(port, path):
        return
    process = subprocess.Popen(command, cwd=directory, creationflags=subprocess.CREATE_NO_WINDOW,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + STARTUP_TIMEOUT
    delay = 0.05
    while time.monotonic() < deadline:
        if ready(port, path):
            return
        if process.poll() is not None:
            break
        # Detect a fast nginx start early without busy polling during Django startup.
        time.sleep(delay)
        delay = min(delay * 2, 0.25)
    raise RuntimeError(f'Не удалось запустить {command[0].name} на порту {port}. См. раздел запуска в README.md.')


def launch():
    if not INDEX.is_file():
        raise RuntimeError('Отсутствует frontend/build/index.html. Соберите интерфейс журнала.')
    if not (WEB / 'db.sqlite3').is_file():
        raise RuntimeError('Не найдена база журнала backend/db.sqlite3.')
    python = WEB / '.venv' / 'Scripts' / 'python.exe'
    ensure_service(8000, API, [python, '-X', 'utf8', 'manage.py', 'runserver', f'{HOST}:8000', '--noreload'], WEB)
    ensure_service(80, '/', [PROXY / 'nginx.exe'], PROXY)
    # nginx already answered on this port. Only the proxy route remains to check.
    if not check_http(80, API):
        raise RuntimeError('Нет соединения с журналом через nginx.')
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


if __name__ == '__main__':
    try:
        launch_once()
    except Exception as error:
        ctypes.windll.user32.MessageBoxW(None, str(error), 'Журнал', 0x10)

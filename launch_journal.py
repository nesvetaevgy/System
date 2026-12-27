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


def ready(port, path):
    if port_free(port):
        return False
    connection = http.client.HTTPConnection(HOST, port, timeout=6)
    try:
        connection.request('GET', path)
        response = connection.getresponse()
        content = response.read(65536)
        if response.status == 200:
            if path == '/' and content == INDEX.read_bytes():
                return True
            if path == API:
                data = json.loads(content)
                if isinstance(data, dict) and data.get('ok') is True and isinstance(data.get('result'), list):
                    return True
    except ConnectionRefusedError:
        return False
    except TimeoutError as error:
        raise RuntimeError(f'Сервер на порту {port} не ответил за 6 секунд. Повторите запуск.') from error
    except (http.client.HTTPException, OSError, ValueError):
        pass
    finally:
        connection.close()
    raise RuntimeError(f'На порту {port} получен неожиданный ответ. Проверьте запуск Django и nginx.')


def ensure_service(port, path, command, directory):
    if ready(port, path):
        return
    process = subprocess.Popen(command, cwd=directory, creationflags=subprocess.CREATE_NO_WINDOW,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if ready(port, path):
            return
        if process.poll() is not None:
            break
        time.sleep(0.25)
    raise RuntimeError(f'Не удалось запустить {command[0].name} на порту {port}. См. раздел запуска в README.md.')


def launch():
    if not INDEX.is_file():
        raise RuntimeError('Отсутствует frontend/build/index.html. Соберите интерфейс журнала.')
    if not (WEB / 'db.sqlite3').is_file():
        raise RuntimeError('Не найдена база журнала backend/db.sqlite3.')
    python = WEB / '.venv' / 'Scripts' / 'python.exe'
    ensure_service(8000, API, [python, '-X', 'utf8', 'manage.py', 'runserver', f'{HOST}:8000', '--noreload'], WEB)
    ensure_service(80, '/', [PROXY / 'nginx.exe'], PROXY)
    if not ready(80, API):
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

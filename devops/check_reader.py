"""Exercise the Windows reader through a disposable, offline dev container."""
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

from playwright.async_api import BrowserType

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from interface import desktop_reader, dnevnik

launch = BrowserType.launch_persistent_context


async def offline(self, user_data_dir, **kwargs):
    assert user_data_dir == profile and kwargs['channel'] == 'chrome'
    kwargs['headless'] = True
    ctx = await launch(self, profile, **kwargs)
    await ctx.route('**/*', lambda route: route.fulfill(
        status=200 if route.request.url == 'https://dnevnik.ru/' else 403,
        content_type='text/html; charset=utf-8',
        body='<script>const n = Number(localStorage.visits || 0) + 1; localStorage.visits = n;</script>'
             '<h1>Журнал 7А · Предмет 2026/27</h1><table><tr><th>ФИО</th><th>01.09.2026 · Р/У</th>'
             '</tr><tr><td>Тест Первый</td><td><script>document.write(n + 2)</script></td></tr></table>'))
    return ctx


CHECK = """
import sys, time, uuid
from interface.desktop_reader import request
owner = str(uuid.uuid4())
result = request(owner, 'sync')
for _ in range(50):
    if result['status'] != 'busy':
        break
    time.sleep(.5)
    result = request(owner, 'status')
assert result['status'] == 'ready', result.get('message')
assert result['tables'][0]['lessons'][0]['rows'][0]['marks'] == [sys.argv[1]]
assert request(str(uuid.uuid4()), 'status')['status'] == 'error'
assert request(owner, 'apply')['status'] == 'error'
assert request(owner, 'close') == {}
"""


if __name__ == '__main__':
    container = subprocess.check_output([
        'docker', 'run', '--rm', '-d', '--network', 'none', '-e', 'JOURNAL_MODE=dev',
        'school-journal:dev', 'sleep', '90',
    ], text=True).strip()
    with tempfile.TemporaryDirectory() as tmp, patch.object(BrowserType, 'launch_persistent_context', offline), \
            patch.object(dnevnik, 'chrome_profile', return_value=Path(tmp) / 'test-profile') as get_profile:
        profile = get_profile.return_value
        worker = threading.Thread(target=desktop_reader.desktop, args=(container,), daemon=True)
        try:
            worker.start()
            for expected in ('3', '4'):
                subprocess.run(['docker', 'exec', container, 'python', '-B', '-c', CHECK, expected], check=True)
                reader = dnevnik._reader
                reader.stopping.set()
                reader.join(timeout=10)
                assert not reader.is_alive()
        finally:
            subprocess.run(['docker', 'stop', container], check=True, stdout=subprocess.DEVNULL)
            worker.join(timeout=10)
        assert not worker.is_alive()
        print('Reader OK')

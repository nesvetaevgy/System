"""Exercise the Windows reader through a disposable, offline dev container."""
import subprocess
import sys
import threading
from pathlib import Path
from unittest.mock import patch

from playwright.async_api import Browser, BrowserType

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from interface import desktop_reader

launch, context = BrowserType.launch, Browser.new_context


async def headless(self, **kwargs):
    kwargs['headless'] = True
    return await launch(self, **kwargs)


async def offline(self, **kwargs):
    ctx = await context(self, **kwargs)
    await ctx.route('**/*', lambda route: route.fulfill(
        content_type='text/html; charset=utf-8',
        body='<h1>Журнал 7А · Предмет 2026/27</h1><table><tr><th>ФИО</th><th>01.09.2026 · Р/У</th>'
             '</tr><tr><td>Тест Первый</td><td>4</td></tr></table>'))
    return ctx


CHECK = """
import time, uuid
from interface.desktop_reader import request
owner = str(uuid.uuid4())
result = request(owner, 'sync')
for _ in range(50):
    if result['status'] != 'busy':
        break
    time.sleep(.5)
    result = request(owner, 'status')
assert result['status'] == 'ready', result.get('message')
assert result['tables'][0]['lessons'][0]['rows'][0]['marks'] == ['4']
assert request(str(uuid.uuid4()), 'status')['status'] == 'error'
assert request(owner, 'apply')['status'] == 'error'
assert request(owner, 'close') == {}
"""


if __name__ == '__main__':
    container = subprocess.check_output([
        'docker', 'run', '--rm', '-d', '--network', 'none', '-e', 'JOURNAL_MODE=dev',
        'school-journal:dev', 'sleep', '90',
    ], text=True).strip()
    with patch.object(BrowserType, 'launch', headless), patch.object(Browser, 'new_context', offline):
        worker = threading.Thread(target=desktop_reader.desktop, args=(container,), daemon=True)
        try:
            worker.start()
            subprocess.run(['docker', 'exec', container, 'python', '-B', '-c', CHECK], check=True)
        finally:
            subprocess.run(['docker', 'stop', container], check=True, stdout=subprocess.DEVNULL)
            worker.join(timeout=10)
        assert not worker.is_alive()
        print('Reader OK')

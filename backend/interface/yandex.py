"""Temporary, teacher-operated browser for the official CSV export only."""
import asyncio
import json
import re
import threading
from time import monotonic
from urllib.parse import urlsplit

from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from playwright.async_api import Error as BrowserError, async_playwright

START = 'https://education.yandex.ru/uchebnik'
LOCAL = {'127.0.0.1', '::1'}
ORIGINS = {'http://127.0.0.1', 'http://localhost', 'http://127.0.0.1:8000', 'http://localhost:8000'}
EXPORT = re.compile(r'^Скачать\s+CSV$', re.I)
MAX_BYTES = 8 * 1024 * 1024


def allowed(url):
    address = urlsplit(url)
    return address.scheme == 'https' and address.netloc in {
        'education.yandex.ru', 'uchebnik.yandex.ru', 'education.yandex.com',
    } and not re.search(r'/(?:login|auth|passport|captcha)(?:/|$)', address.path, re.I)


async def export_csv(context):
    candidates = []
    for page in context.pages:
        if not allowed(page.url):
            continue
        for frame in page.frames:
            if not allowed(frame.url):
                continue
            controls = frame.get_by_role('button', name=EXPORT).or_(frame.get_by_role('link', name=EXPORT))
            for control in await controls.all():
                if await control.is_visible() and await control.is_enabled():
                    candidates.append((page, frame, control))
    if not candidates:
        return None
    if len(candidates) != 1:
        return {'status': 'error', 'message': 'Оставьте открытым один журнал Учебника и повторите загрузку.'}
    page, frame, button = candidates[0]
    if not allowed(page.url) or not allowed(frame.url):
        return None
    async with page.expect_download(timeout=30000) as pending:
        await button.click(timeout=5000)
    download = await pending.value
    try:
        name = download.suggested_filename
        path = await download.path()
        if not name.lower().endswith('.csv') or not path or path.stat().st_size > MAX_BYTES:
            return {'status': 'error', 'message': 'Ожидался файл CSV до 8 МБ. Проверьте период выгрузки.'}
        return {'status': 'ready', 'name': name, 'text': path.read_text(encoding='utf-8-sig')}
    finally:
        await download.delete()


class ExportWindow(threading.Thread):
    def __init__(self, owner):
        super().__init__(daemon=True, name='yandex-export')
        self.owner = owner
        self.last_request = monotonic()
        self.state = {'status': 'waiting'}
        self.generation = 1

    def run(self):
        try:
            asyncio.run(self.serve())
        except (BrowserError, OSError):
            pass
        finally:
            with lock:
                self.state = {'status': 'closed'}

    async def serve(self):
        async with async_playwright() as driver:
            try:
                browser = await driver.chromium.launch(channel='chrome', headless=False)
            except BrowserError:
                browser = await driver.chromium.launch(channel='msedge', headless=False)
            async with browser:
                context = await browser.new_context(accept_downloads=True, no_viewport=True)
                page = await context.new_page()
                await page.goto(START, wait_until='commit', timeout=30000)
                while context.pages and browser.is_connected():
                    with lock:
                        age = monotonic() - self.last_request
                        if age > 3600:
                            break
                        if age > 45:
                            self.state = {'status': 'idle'}
                        requested = self.state['status'] == 'waiting'
                        generation = self.generation
                    if requested:
                        try:
                            result = await asyncio.wait_for(export_csv(context), timeout=55)
                        except (TimeoutError, BrowserError, OSError, UnicodeError):
                            result = {'status': 'error', 'message': 'Не удалось скачать CSV. Проверьте журнал или выберите файл вручную.'}
                        with lock:
                            if result and generation == self.generation:
                                self.state = result
                        result = None
                    await asyncio.sleep(.8)
                await context.close()


lock = threading.Lock()
window = None


def dispatch(owner, action):
    global window
    with lock:
        if action == 'start' and (not window or not window.is_alive() or window.state['status'] == 'closed'):
            window = ExportWindow(owner)
            window.start()
        elif not window or window.owner != owner:
            return {'status': 'error', 'message': 'Закройте окно Учебника другой вкладки и повторите загрузку.'}
        elif action in ('cancel', 'start'):
            window.generation += 1
            window.state = {'status': 'waiting' if action == 'start' else 'idle'}
        window.last_request = monotonic()
        result = window.state
        if result['status'] in ('ready', 'error'):
            window.state = {'status': 'idle'}
        return result


@never_cache
@require_POST
def yandex_export(request):
    owner = request.headers.get('X-Export-Session', '')
    if (request.META.get('REMOTE_ADDR') not in LOCAL
            or request.headers.get('X-Real-IP', '127.0.0.1') not in LOCAL
            or request.headers.get('Origin') not in ORIGINS
            or not re.fullmatch(r'[a-f0-9-]{36}', owner)
            or request.content_type != 'application/json'):
        return JsonResponse({'error': 'Откройте журнал локально.'}, status=403)
    try:
        action = json.loads(request.body)['action']
        if action not in ('start', 'status', 'cancel'):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        return JsonResponse({'error': 'Некорректный запрос.'}, status=400)
    return JsonResponse(dispatch(owner, action))

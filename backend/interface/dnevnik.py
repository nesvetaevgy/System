"""A local browser, isolated from the teacher's own profile. No credentials in Django."""
import asyncio
import json
import os
import re
import threading
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from playwright.async_api import Error as BrowserError, async_playwright

from . import desktop_reader

START_PAGE = 'https://dnevnik.ru/'
READER = Path(__file__).with_name('read_journal.js')
IDLE_SECONDS = 8 * 60 * 60
LOCAL = {'127.0.0.1', '::1'}
ORIGINS = {'http://127.0.0.1', 'http://localhost', 'http://127.0.0.1:8000', 'http://localhost:8000'}


class DiaryError(Exception):
    pass


def allowed_page(url):
    parsed = urlsplit(url)
    return parsed.scheme == 'https' and parsed.netloc in {
        'dnevnik.ru', 'www.dnevnik.ru', 'schools.dnevnik.ru', 'school.dnevnik.ru',
        'journal.dnevnik.ru',
    }


def journal_url(url):
    parsed = urlsplit(url)
    return allowed_page(url) and parsed.path.lower() in {
        '/marks.aspx', '/journal.aspx', '/journals.aspx', '/marks', '/journal',
    } and bool(parsed.query) and not re.search(
        r'(?:delete|remove|save|edit|logout|redirect|returnurl|action)', parsed.query, re.I
    )


async def extract(page, script, discover, timeout):
    """Wait for actual dated columns, not just the first layout table."""
    loop = asyncio.get_running_loop()
    start = loop.time()
    deadline = start + timeout
    previous = None
    links = set()
    while True:
        tables = []
        if allowed_page(page.url):
            for frame in page.frames:
                if not allowed_page(frame.url):
                    continue
                try:
                    data = await frame.evaluate(script, discover)
                    tables.extend(data['tables'])
                    links.update(url for url in data['links'] if journal_url(url))
                except BrowserError:
                    continue  # The frame navigated while the journal was rendering.
        populated = any(column['rows'] for table in tables for column in table['lessons'])
        if tables and tables == previous and (populated or loop.time() - start >= 2):
            return tables, links
        if page.is_closed() or asyncio.get_running_loop().time() >= deadline:
            return tables, links
        previous = tables
        await asyncio.sleep(.45)


async def navigate(page, url):
    response = await page.goto(url, wait_until='domcontentloaded', timeout=20000)
    if response and response.status >= 400:
        raise DiaryError(f'HTTP {response.status}')


async def scan(context, progress):
    script = READER.read_text(encoding='utf-8')
    pages = [page for page in context.pages if allowed_page(page.url)]
    if not pages:
        return None
    progress('Проверяем открытые вкладки…')
    tables, warnings, links, opened = [], [], set(), set()
    results = await asyncio.gather(*(extract(page, script, True, 6 if journal_url(page.url) else 2)
                                     for page in pages))
    for page, (found, urls) in zip(pages, results):
        tables.extend(found)
        links.update(urls)
        if found:
            opened.add(page.url.split('#')[0])
        elif journal_url(page.url):
            links.add(page.url)

    slots = asyncio.Semaphore(3)
    completed = 0

    async def read_link(url):
        async with slots:
            for attempt in range(2):
                page = await context.new_page()
                try:
                    await navigate(page, url)
                    is_list = urlsplit(url).path.lower() == '/journals.aspx'
                    found, linked = await extract(page, script, is_list, 3 if is_list else 12)
                    if found or linked - {url}:
                        return found, linked
                except (BrowserError, DiaryError):
                    pass
                finally:
                    if not page.is_closed():
                        await page.close()
                if attempt == 0:
                    await asyncio.sleep(.8)
            return [], set()

    async def tracked(url):
        nonlocal completed
        result = await read_link(url)
        completed += 1
        progress(f'Проверено ссылок: {completed} из {len(pending)}')
        return result

    failed = 0
    for _ in range(2):
        pending = sorted(links - opened)
        if not pending:
            break
        if len(pending) > 60:
            warnings.append('Проверены первые 60 ссылок. Откройте другие журналы в отдельных вкладках.')
            pending = pending[:60]
        completed = 0
        opened.update(pending)
        links.clear()
        results = await asyncio.gather(*(tracked(url) for url in pending))
        for found, linked in results:
            tables.extend(found)
            links.update(linked)
            if not found and not linked:
                failed += 1
    if failed:
        warnings.append(f'Не удалось прочитать журналов: {failed}. Откройте их вручную и повторите загрузку.')
    if not tables:
        if failed:
            raise DiaryError('Журналы по ссылкам не загрузились. Откройте таблицу с оценками в окне Дневник.ру.')
        return None
    from .homework import collect
    await collect(context, tables, warnings)
    return {'tables': tables, 'warnings': warnings}


def chrome_profile():
    root = os.environ.get('LOCALAPPDATA')
    if not root or not Path(root).is_absolute():
        raise DiaryError('Не найдена папка локального профиля Windows.')
    return Path(root) / 'SchoolJournal' / 'DnevnikChrome'


class Reader(threading.Thread):
    """Keep Playwright's event loop running even between short HTTP requests."""

    def __init__(self, owner):
        super().__init__(daemon=True, name='dnevnik-reader')
        self.owner = owner
        self.last_request = monotonic()
        self.state = {'status': 'busy', 'message': 'Открываем браузер…'}
        self.stopping = threading.Event()
        self.requested = threading.Event()
        self.release = threading.Event()
        self.requested.set()

    def progress(self, message):
        self.state = {'status': 'busy', 'message': message}

    async def open_home(self, page):
        try:
            await navigate(page, START_PAGE)
        except DiaryError as exc:
            # Keep Chrome available for manual sign-in, without retrying a denied request.
            self.requested.clear()
            self.state = {'status': 'error', 'message': (
                f'Дневник.ру вернул {exc}. Откройте журнал в окне Chrome и повторите загрузку.'
            )}

    def run(self):
        try:
            asyncio.run(self.serve())
        except DiaryError as exc:
            self.state = {'status': 'error', 'message': str(exc)}
        except (BrowserError, OSError):
            self.state = {'status': 'error', 'message': 'Не удалось открыть Дневник.ру. Повторите подключение.'}
        finally:
            self.stopping.set()

    async def refresh(self, context):
        try:
            while True:
                report = await scan(context, self.progress)
                if report:
                    self.state = {'status': 'ready', **report}
                    return
                self.progress('Откройте журнал или список журналов в Дневник.ру. Если сайт запросит вход, авторизуйтесь.')
                await asyncio.sleep(2)
        except (BrowserError, DiaryError, ValueError, TypeError, KeyError) as exc:
            self.state = {'status': 'error', 'message': str(exc) if isinstance(exc, DiaryError)
                          else 'Страница закрылась или обновилась. Повторите загрузку.'}

    async def serve(self):
        async with async_playwright() as playwright:
            try:
                context = await playwright.chromium.launch_persistent_context(
                    chrome_profile(), channel='chrome', headless=False,
                    accept_downloads=False, no_viewport=True,
                )
            except BrowserError:
                raise DiaryError('Не удалось открыть профиль Дневник.ру. Проверьте установку Chrome '
                                 'и закройте предыдущее окно импорта.') from None
            async with context:
                page = context.pages[0] if context.pages else await context.new_page()
                await self.open_home(page)
                loop = asyncio.get_running_loop()
                expires = loop.time() + IDLE_SECONDS
                task = None
                try:
                    while not self.stopping.is_set() and context.pages:
                        if self.release.is_set():
                            if task:
                                task.cancel()
                                await asyncio.gather(task, return_exceptions=True)
                                task = None
                            with _lock:
                                self.release.clear()
                                self.state = {'status': 'idle'}
                                if self.owner:
                                    self.progress('Обновляем журналы…')
                        with _lock:
                            if (not self.release.is_set() and self.requested.is_set()
                                    and (not task or task.done())):
                                self.requested.clear()
                                task = asyncio.create_task(self.refresh(context))
                                expires = loop.time() + IDLE_SECONDS
                        # A forcibly closed tab may not deliver its pagehide request.
                        abandoned = self.state['status'] == 'busy' and monotonic() - self.last_request > 90
                        if abandoned:
                            with _lock:
                                if monotonic() - self.last_request > 90:
                                    self.detach()
                        if loop.time() > expires:
                            break
                        await asyncio.sleep(.2)
                finally:
                    if task:
                        task.cancel()
                        await asyncio.gather(task, return_exceptions=True)

    def detach(self):
        # Stop collecting data but keep the isolated window signed in.
        self.owner = None
        self.requested.clear()
        self.release.set()
        self.state = {'status': 'idle'}


_lock = threading.Lock()
_reader = None


def dispatch(owner, action):
    global _reader
    with _lock:
        if action == 'sync' and (not _reader or _reader.stopping.is_set()):
            _reader = Reader(owner)
            _reader.start()
        elif action == 'sync' and _reader.owner is None:
            _reader.owner = owner
            _reader.progress('Обновляем журналы…')
            _reader.requested.set()
        elif not _reader or _reader.owner != owner:
            raise DiaryError('Сеанс недоступен. Проверьте, не открыт ли он в другой вкладке журнала.')
        elif action == 'close':
            _reader.detach()
            return {}
        elif _reader.stopping.is_set() and _reader.state['status'] not in ('ready', 'error'):
            raise DiaryError('Окно закрыто. Нажмите синхронизацию ещё раз.')
        elif action == 'sync' and _reader.state['status'] != 'busy':
            _reader.progress('Обновляем журналы…')
            _reader.requested.set()
        _reader.last_request = monotonic()
        if _reader.release.is_set():
            return {'status': 'busy', 'message': 'Обновляем журналы…'}
        return _reader.state


@never_cache
@require_POST
def dnevnik(request):
    from data.diary_import import Conflict, apply_changes, import_lessons
    from .homework import stage, resolve

    owner = request.headers.get('X-Diary-Session', '')
    if (request.META.get('REMOTE_ADDR') not in LOCAL
            or request.headers.get('X-Real-IP', '127.0.0.1') not in LOCAL
            or request.headers.get('Origin') not in ORIGINS
            or not re.fullmatch(r'[a-f0-9-]{36}', owner)
            or request.content_type != 'application/json'):
        return JsonResponse({'error': 'Откройте журнал локально на 127.0.0.1.'}, status=403)
    try:
        payload = json.loads(request.body)
        action = payload['action']
        if action not in ('sync', 'status', 'close', 'apply'):
            raise ValueError
        if action == 'apply':
            if 'lessons' in payload or 'themes' in payload or 'removals' in payload or 'tasks' in payload:
                result = import_lessons(payload.get('lessons', []), payload['changes'],
                                        payload.get('themes'), payload.get('removals'),
                                        resolve(owner, payload.get('tasks', [])))
            else:
                result = apply_changes(payload['changes'])
        elif os.environ.get('JOURNAL_MODE'):
            result = desktop_reader.request(owner, action)
        else:
            result = dispatch(owner, action)
        if action != 'apply':
            result = stage(owner, action, result)
        return JsonResponse({'ok': True, 'result': result})
    except (ValueError, KeyError, TypeError):
        return JsonResponse({'error': 'Проверьте выбранные изменения.'}, status=400)
    except (DiaryError, Conflict) as exc:
        return JsonResponse({'error': str(exc)}, status=409)

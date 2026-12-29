"""Download bounded homework attachments in Chrome. Only opaque handles reach React."""
import asyncio
import base64
from copy import deepcopy
import re
from secrets import token_hex
from urllib.parse import unquote, urlsplit

from playwright.async_api import Error as BrowserError

EXTENSION = r'\.(?:pdf|docx?|xlsx?|pptx?|odt|ods|txt|csv|png|jpe?g|zip)'

FETCH = """async ([url, credentials]) => {
    const response = await fetch(url, {credentials, redirect: 'error',
        signal: AbortSignal.timeout(6000), referrerPolicy: 'no-referrer'})
    if (!response.ok || /html|javascript|xml$|json/i.test(response.headers.get('content-type') || ''))
        return null
    const reader = response.body.getReader()
    let data = ''
    while (true) {
        const {done, value} = await reader.read()
        if (done) return btoa(data)
        if (value.length + data.length > 5242880) { await reader.cancel(); return null }
        for (let i = 0; i < value.length; i += 8192)
            data += String.fromCharCode(...value.subarray(i, i + 8192))
    }
}"""


async def fetch_cdn(context, url):
    # File links work as navigation but need not allow cross-origin fetch.
    # Supply a blank, same-origin document locally. Never render remote file bytes.
    page = await context.new_page()
    try:
        origin = 'https://' + urlsplit(url).netloc + '/'
        await page.route(origin, lambda route: route.fulfill(
            content_type='text/html', body='<!doctype html><title>Загрузка ДЗ</title>'), times=1)
        await page.goto(origin, timeout=3000)
        return await page.evaluate(FETCH, [url, 'omit'])
    finally:
        await page.close()


async def collect(context, tables, warnings):
    from .dnevnik import allowed_page
    pages = [p for p in context.pages if allowed_page(p.url)]
    remaining = 20 * 1024 * 1024
    seen = {}
    deadline = asyncio.get_running_loop().time() + 35
    for table in tables:
        for lesson in table['lessons']:
            links = lesson.pop('attachments', None)
            if links is None:
                continue
            lesson['files'] = []
            for item in links:
                try:
                    url = item['url']
                    parts = urlsplit(url)
                    cdn = (re.fullmatch(r'b[0-9]{1,2}\.csdnevnik\.ru', parts.netloc)
                           and re.fullmatch(r'/[a-f0-9]{32}' + EXTENSION, parts.path, re.I))
                    direct = ((allowed_page(url) or parts.netloc == 'files.dnevnik.ru')
                              and re.match(r'^/(?:files?|download|attachments?|getfile)(?:[/.]|$)', parts.path, re.I))
                    name = item['name']
                    if not re.search(r'\.\w{2,5}$', name):
                        name = unquote(parts.path.split('/')[-1])
                    name = re.sub(r'[^\w .()\-]', '_', name).strip(' .')[-80:]
                    if (not pages or parts.scheme != 'https' or not (cdn or direct)
                            or re.search(r'delete|remove|edit|logout|redirect|action|returnurl', unquote(url), re.I)
                            or not re.search(EXTENSION + '$', name, re.I)
                            or (cdn and not name.lower().endswith('.' + parts.path.split('.')[-1].lower()))
                            or remaining <= 0 or len(seen) >= 32 or asyncio.get_running_loop().time() > deadline):
                        raise ValueError
                    if url not in seen:
                        page = next((p for p in pages if urlsplit(p.url).netloc == parts.netloc), pages[0])
                        seen[url] = (await fetch_cdn(context, url) if cdn
                                     else await page.evaluate(FETCH, [url, 'include']))
                    data = seen[url]
                    if not data or len(data) > remaining:
                        raise ValueError
                    if not any(f['data'] == data for f in lesson['files']):
                        remaining -= len(data)
                        lesson['files'].append({'name': name, 'data': data})
                except (ValueError, BrowserError, TypeError):
                    if 'Некоторые вложения ДЗ недоступны.' not in warnings:
                        warnings.append('Некоторые вложения ДЗ недоступны.')


def stage(owner, action, report):
    from django.core.cache import cache
    key = 'homework:' + owner
    if action in ('sync', 'close'):
        cache.delete(key)
    if report.get('status') != 'ready':
        return report
    result = deepcopy(report)
    tasks = {}
    for table in result['tables']:
        for lesson in table['lessons']:
            files = lesson.pop('files', [])
            task = lesson.pop('task', '')
            if task or files or lesson.pop('emptyHomework', False):
                token = token_hex(16)
                tasks[token] = (table['group'], table['subject'], lesson['date'], task, files)
                lesson['assignment'] = {'token': token, 'text': task, 'names': [f['name'] for f in files]}
    cache.set(key, tasks, 1800)
    return result


def resolve(owner, rows):
    from django.core.cache import cache
    from data.diary_import import check
    from data.models import Class, Subject
    if not rows:
        return []
    check(isinstance(rows, list) and len(rows) <= 366)
    saved = cache.get('homework:' + owner, {})
    groups = dict(Class.objects.values_list('pk', 'title'))
    subjects = dict(Subject.objects.values_list('pk', 'title'))
    seen = set()
    result = []
    for row in rows:
        token = row['token']
        check(token in saved and token not in seen)
        seen.add(token)
        group, subject, day, task, files = saved[token]
        def norm(value):
            return re.sub(r'[\s«»"\-–]', '', value.casefold())
        check(day == row['date'] and norm(group) == norm(groups[row['group']]))
        check(re.search(r'(?<!\w)' + re.escape(subjects[row['subject']]) + r'(?!\w)', subject, re.I))
        result.append(dict(row, text=task, files=[
            (file['name'], base64.b64decode(file['data'], validate=True)) for file in files]))
    return result

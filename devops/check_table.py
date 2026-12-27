"""Проверка рабочей сборки через локальный nginx с полностью подменённым API."""

import http.client
import os
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from datetime import date, timedelta
from unittest import TestCase

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
os.environ['DJANGO_SECRET_KEY'] = secrets.token_urlsafe(64)
os.environ['DJANGO_SETTINGS_MODULE'] = 'web.settings'
from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.wsgi import get_wsgi_application
from waitress import create_server

ORIGIN = 'http://127.0.0.1:18084'
PASSWORD = secrets.token_urlsafe(24)


def setUpModule():
    global tmp, server, proxy
    tmp = tempfile.TemporaryDirectory()
    base = Path(tmp.name)
    settings.DATABASES['default']['NAME'] = ':memory:'
    settings.MEDIA_ROOT = base / 'media'
    settings.JOURNAL_PASSWORD_FILE = base / 'key'
    settings.JOURNAL_PASSWORD_FILE.write_text(make_password(PASSWORD))
    settings.CSRF_TRUSTED_ORIGINS = [ORIGIN]
    server = create_server(get_wsgi_application(), host='127.0.0.1', port=18085)
    threading.Thread(target=server.run, daemon=True).start()
    for folder in ('conf', 'logs', 'temp'):
        (base / folder).mkdir()
    config = (ROOT / 'proxy/conf/nginx.conf').read_text()
    for old, new in ((':8000', ':18085'), (':8088', ':18086'), (':80;', ':18084;')):
        config = config.replace(old, new)
    (base / 'conf/nginx.conf').write_text(config)
    proxy = subprocess.Popen([ROOT / 'proxy/nginx.exe'], cwd=base, creationflags=subprocess.CREATE_NO_WINDOW)
    time.sleep(1)
    if proxy.poll() is not None:
        raise RuntimeError('Test nginx did not start')
    import unittest
    unittest.addModuleCleanup(stop_services)

    for url, status in [('/health/',200), ('/',302), ('/login/',200), ('/interface/get_journal',401), ('/admin/',404), ('/mediafiles/demo',401)]:
        c = http.client.HTTPConnection('127.0.0.1',18086,timeout=5)
        c.request('GET',url,headers={'Host':'test.ngrok-free.dev','X-Forwarded-Proto':'https'})
        r = c.getresponse()
        if r.status != status:
            raise AssertionError((url, r.status))
        c.close()


def stop_services():
    subprocess.run([ROOT / 'proxy/nginx.exe', '-s','quit'], cwd=tmp.name, check=True)
    proxy.wait(timeout=10)
    server.close()
    tmp.cleanup()


def snapshot():
    students = [
        {'pk': pk, 'fields': {
            'class_pk': 1, 'subjects_pk': [1], 'lastname': 'Тест', 'firstname': str(pk),
        }} for pk in range(1, 51)
    ]
    lessons = [
        {'pk': pk, 'fields': {
            'class_pk': 1, 'subject_pk': 1, 'quarter': 1, 'graphs_pk': [pk],
            'date': (date(2026, 9, 1) + timedelta(days=pk - 1)).isoformat(),
            'files_pk': [], 'tasks': [], 'puncts': [],
        }} for pk in range(1, 41)
    ]
    return {
        'allSubjects': [{'pk': 1, 'fields': {'title': 'Предмет', 'classes_pk': [1]}}],
        'allClasses': [{'pk': 1, 'fields': {'title': '7А'}}],
        'allStudents': students, 'allLessons': lessons, 'allFiles': {},
        'allGraphs': {item['pk']: {'label': 'Р/У', 'scores': {}, 'weight': 1, 'files_pk': []}
                      for item in lessons},
    }


class TableTest(TestCase):
    def test_table(self):
        data = snapshot()
        errors, writes = [], []

        def intercept(route):
            request = route.request
            if request.url in (ORIGIN + '/login/', ORIGIN + '/logout/'):
                return route.continue_()
            if request.method == 'GET':
                if request.url == ORIGIN + '/interface/get_journal':
                    return route.fulfill(json={'ok': True, 'result': data})
                if request.url in (ORIGIN + '/', ORIGIN + '/favicon.png') or request.url.startswith(ORIGIN + '/static/'):
                    return route.continue_()
            if request.method == 'POST' and request.url == ORIGIN + '/interface/update_score_score':
                writes.append(request.post_data_json)
                score = {'pk': 1, 'fields': {'student_pk': 1, 'score': '5', 'note': ''}}
                return route.fulfill(json={'ok': True, 'result': [{'graph_pk': 1, 'score': score}]})
            errors.append('Непредусмотренный запрос')
            route.abort()

        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel='chrome')
            context = browser.new_context(has_touch=True, service_workers='block')
            context.route('**/*', intercept)
            context.add_init_script("localStorage.setItem('schoolYear', '2026')")
            page = context.new_page()
            page.on('pageerror', lambda error: errors.append(error.name))
            page.goto(ORIGIN)
            for width in (1440, 390, 320):
                page.set_viewport_size({'width': width, 'height': 640})
                expect(page.locator('h1')).to_have_text('Вход в журнал')
                self.assertTrue(page.locator('.emblem img').evaluate('img => img.naturalWidth > 0'))
                self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                expect(page.get_by_role('button', name='Войти')).to_be_in_viewport()
            page.locator('#password').fill('incorrect')
            page.locator('#password').press('Enter')
            expect(page.get_by_role('alert')).to_be_visible()
            expect(page.locator('#password')).to_have_value('')
            page.locator('#password').fill(PASSWORD)
            page.locator('button[type=submit]').click()
            table = page.locator('#table')
            expect(table.locator('.table-score')).to_have_count(2000)
            for width in (1440, 480, 390, 320):
                page.set_viewport_size({'width': width, 'height': 720})
                # React switches navigation after the media query change event.
                expect(page.locator('.mobile-filters')).to_have_count(int(width <= 960))
                self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                for end in (False, True):
                    with self.subTest(width=width, end=end):
                        x, y, offset = table.evaluate("""(table, end) => {
                            table.scrollTo(end ? table.scrollWidth : 0, end ? table.scrollHeight : 0)
                            const rows = table.querySelectorAll('.table-student')
                            const columns = table.querySelectorAll('.table-scores')
                            const cells = columns[end ? columns.length - 1 : 0].children
                            const top = node => node.getBoundingClientRect().top
                            const offsets = Array.from(rows, (row, i) => Math.abs(top(row) - top(cells[i])))
                            return [table.scrollLeft, table.scrollTop, Math.max(...offsets)]
                        }""", end)
                        self.assertEqual((x > 0, y > 0), (end, end))
                        self.assertLessEqual(offset, 1)

            cell = table.locator('.table-score').first
            cell.tap()
            expect(page.locator('.score-picker')).to_be_visible()
            page.get_by_text('Отмена', exact=True).tap()
            page.set_viewport_size({'width':1440,'height':720})
            cell.fill('4')
            cell.press('Escape')
            expect(cell).to_have_value('')
            self.assertFalse(writes)
            cell.fill('5')
            cell.press('Enter')
            expect(table.locator('.mean').first).to_have_text('5,00')
            self.assertEqual(writes, [{'lesson_pk': 1, 'graph_pk': 1, 'student_pk': 1, 'value': '5'}])
            data.update(allLessons=[], allGraphs={})
            page.reload()
            expect(page.locator('.no-lessons')).to_be_visible()
            page.locator('.logout').click()
            expect(page.locator('#password')).to_be_visible()
            self.assertFalse(errors)
            browser.close()


if __name__ == '__main__':
    import unittest
    unittest.main()

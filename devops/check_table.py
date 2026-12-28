"""Проверка Docker-образа с вымышленными данными и полностью подменённым API."""
import http.client
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
from datetime import date, timedelta
from unittest import TestCase, addModuleCleanup

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'backend'))
os.environ['DJANGO_SECRET_KEY'] = secrets.token_urlsafe(64)
os.environ['DJANGO_SETTINGS_MODULE'] = 'web.settings'
from django.contrib.auth.hashers import make_password
from run import build

ORIGIN = 'http://127.0.0.1:18084'
PASSWORD = secrets.token_urlsafe(24)


def probe(port, path, status, scheme='https'):
    headers = {'Host': 'test.ngrok-free.dev', 'X-Forwarded-Proto': scheme} if port == 18086 else {}
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
    try:
        c.request('GET', path, headers=headers)
        response = c.getresponse()
        if response.status != status:
            raise AssertionError((path, response.status, status))
        if path == '/health/' and status == 200 and response.read() != b'journal-ready':
            raise AssertionError('Unexpected server')
    finally:
        c.close()


def setUpModule():
    tmp = tempfile.TemporaryDirectory()
    addModuleCleanup(tmp.cleanup)
    base = Path(tmp.name)
    (base / '.django-secret-key').write_text(secrets.token_urlsafe(64))
    (base / '.journal-password').write_text(make_password(PASSWORD))
    (base / 'db.sqlite3').touch()
    image = build('dev')
    for mode, port, target in [('dev', 18084, 80), ('main', 18086, 8088)]:
        # Simulate both proxy modes without opening a tunnel or publishing admin.
        ident = subprocess.check_output([
            'docker', 'run', '--rm', '-d', '--init', '-p', f'127.0.0.1:{port}:{target}',
            '--mount', f'type=bind,source={base},target=/state,readonly',
            '-e', 'JOURNAL_MODE=' + mode, image,
        ], text=True).strip()
        addModuleCleanup(subprocess.run, ['docker', 'stop', ident], check=False)
        deadline = time.monotonic() + 60
        while True:
            try:
                probe(port, '/health/', 200)
                break
            except (OSError, http.client.HTTPException, AssertionError):
                if time.monotonic() >= deadline:
                    raise
                time.sleep(.5)
        for path, status in [('/', 302), ('/login/', 200), ('/interface/get_journal', 401),
                             ('/admin/', 404), ('/mediafiles/demo', 401)]:
            probe(port, path, status)
    probe(18086, '/health/', 403, 'http')
    for path in ('/interface/dnevnik', '/interface/yandex_export'):
        probe(18086, path, 404)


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
        'allSubjects': [{'pk': 1, 'fields': {'title': 'Информатика', 'classes_pk': [1]}}],
        'allClasses': [{'pk': 1, 'fields': {'title': '7А'}}],
        'allStudents': students, 'allLessons': lessons, 'allFiles': {},
        'allGraphs': {item['pk']: {'label': 'Р/У', 'scores': {}, 'weight': 1, 'files_pk': []}
                      for item in lessons},
    }


class TableTest(TestCase):
    def test_table(self):
        data = snapshot()
        data['allGraphs'][39]['label'] = 'К/Р'
        data['allGraphs'][40]['label'] = 'ИК/Р'
        data['allLessons'][0]['fields'].update(
            theme_fact='Тема', theme='', description='', homework='',
            puncts=[{'title': 'Становимся по рассадке', 'checked': True}],
        )
        data['allGraphs'][1]['scores'] = {2: {'score': '+2', 'note': ''}, 3: {'score': '-1', 'note': ''}}
        errors, writes = [], []

        def intercept(route):
            request = route.request
            if request.url in (ORIGIN + '/login/', ORIGIN + '/logout/'):
                return route.continue_()
            if request.url == ORIGIN + '/interface/dnevnik':
                action = request.post_data_json['action']
                self.assertIn(action, ('sync', 'close'))
                result = {'status': 'ready', 'warnings': [], 'tables': [{
                    'group': '7А', 'subject': 'Информатика', 'lessons': [{
                        'date': '2026-09-01', 'label': 'Р/У',
                        'rows': [{'name': 'Тест 1', 'marks': ['4'], 'attendance': ''}],
                    }, {
                        'date': '2026-10-12', 'label': '12.10', 'theme': 'Дроби',
                        'rows': [{'name': 'Тест 1', 'marks': ['3'], 'attendance': ''}],
                    }, {
                        'date': '2026-10-13', 'label': '13.10', 'theme': 'Сложение', 'rows': [],
                    }],
                }]}
                return route.fulfill(json={'ok': True, 'result': result if action == 'sync' else {}})
            if request.method == 'GET':
                if request.url == ORIGIN + '/interface/get_catalog':
                    return route.fulfill(json={'ok': True, 'result': {
                        key: data[key] for key in ('allSubjects', 'allClasses', 'allStudents')}})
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
            browser = pw.chromium.launch(channel='chrome', ignore_default_args=['--hide-scrollbars'])
            context = browser.new_context(has_touch=True, service_workers='block')
            context.route('**/*', intercept)
            context.add_init_script("localStorage.setItem('schoolYear', '2026')")
            page = context.new_page()
            page.clock.set_fixed_time('2026-10-10T12:00:00')
            page.on('pageerror', lambda error: errors.append(error.name))
            page.goto(ORIGIN)
            for width in (1440, 390, 320):
                page.set_viewport_size({'width': width, 'height': 640})
                expect(page.locator('h1')).to_have_text('Вход в журнал')
                self.assertTrue(page.locator('h1 img').evaluate('img => img.naturalWidth > 0'))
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
            expect(table.locator('.table-lesson[data-control]')).to_have_count(2)
            expect(table.locator('.today[data-control]')).to_have_count(1)
            self.assertTrue(table.evaluate("""table => {
                const controls = [...table.querySelectorAll('.table-lesson[data-control]')]
                return controls.every(col => {
                    const edge = getComputedStyle(col, '::after')
                    return edge.borderWidth === '2px' && edge.inset === '0px' &&
                        edge.borderImageSource.includes('linear-gradient') &&
                        edge.backgroundImage === 'none' && getComputedStyle(col).backgroundImage === 'none'
                }) && getComputedStyle(controls[0].firstElementChild).backgroundColor !==
                    getComputedStyle(controls[1].firstElementChild).backgroundColor
            }"""))
            expect(page.locator('.csv-trigger')).to_have_text('Яндекс Учебник')
            for button in ('.csv-trigger', '.diary-sync'):
                self.assertTrue(page.locator(button).evaluate("""async el => {
                    const icon = new Image()
                    icon.src = getComputedStyle(el, '::before').backgroundImage.slice(5, -2)
                    await icon.decode()
                    return icon.naturalWidth >= 16
                }"""))
            for width, height in [(1440, 720), (1024, 420), (720, 320), (480, 720), (390, 720), (320, 640)]:
                page.set_viewport_size({'width': width, 'height': height})
                # React switches navigation after the media query change event.
                expect(page.locator('.mobile-filters')).to_have_count(int(width <= 960))
                self.assertTrue(page.locator('.top-actions button').evaluate_all(
                    'buttons => buttons.every(b => b.scrollWidth <= b.clientWidth)'))
                self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                self.assertTrue(page.evaluate('document.documentElement.scrollHeight <= innerHeight'))
                self.assertTrue(table.evaluate('el => el.clientHeight > 100 && el.getBoundingClientRect().bottom <= innerHeight'))
                self.assertEqual(table.evaluate("el => getComputedStyle(el, '::-webkit-scrollbar').width"),
                                 '12px' if width <= 960 else '16px')
                self.assertEqual(table.evaluate("el => getComputedStyle(el).scrollbarColor"), 'auto')
                bar = 12 if width <= 960 else 16
                self.assertEqual(table.evaluate('el => [el.offsetWidth-el.clientWidth, el.offsetHeight-el.clientHeight]'),
                                 [bar, bar])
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
                        self.assertTrue(table.evaluate("""(table, end) => {
                            const i = end ? 49 : 0
                            const nodes = ['.table-student', '.table-student_number', '.mean', '.tail-row']
                                .map(selector => table.querySelectorAll(selector)[i])
                            const cells = Array.from(table.querySelectorAll('.table-scores'), col => col.children[i])
                            return [...nodes, ...cells].every(node =>
                                getComputedStyle(node).backgroundColor === 'rgb(251, 231, 194)' &&
                                Math.abs(node.getBoundingClientRect().top - nodes[0].getBoundingClientRect().top) <= 1)
                        }""", end))
                        self.assertEqual(page.evaluate('[scrollX, scrollY]'), [0, 0])

            page.locator('.help-button').tap()
            expect(page.locator('.journal-help')).to_be_visible()
            page.locator('.journal-help button').tap()
            expect(page.locator('.journal-help')).not_to_be_visible()
            page.locator('.csv-trigger').tap()
            expect(page.locator('.csv-dialog input[type=file]')).to_be_visible()
            page.locator('.csv-dialog header button').tap()
            cell = table.locator('.table-score').first
            cell.tap()
            expect(page.locator('.score-picker')).to_be_visible()
            page.get_by_text('Отмена', exact=True).tap()
            page.set_viewport_size({'width':1440,'height':720})
            cell.focus()
            for key, index in [('ArrowUp', 0), ('ArrowDown', 1), ('ArrowRight', 51),
                               ('ArrowUp', 50), ('ArrowLeft', 0)]:
                page.keyboard.press(key)
                expect(table.locator('.table-score').nth(index)).to_be_focused()
            cell.fill('4')
            cell.press('Escape')
            expect(cell).to_have_value('')
            self.assertFalse(writes)
            cell.fill('5')
            cell.press('Enter')
            expect(table.locator('.mean').first).to_have_text('5,00')
            page.locator('.diary-sync').click()
            expect(table.locator('.score-hint')).to_have_text('4')
            expect(cell).to_have_value('5')
            expect(table.locator('.mean').first).to_have_text('5,00')
            for width in (1440, 320):
                page.set_viewport_size({'width': width, 'height': 640})
                heading, first, second = page.locator('.diary-dates > *').evaluate_all(
                    'items => items.map(item => item.getBoundingClientRect().toJSON())')
                self.assertGreaterEqual(first['top'], heading['bottom'])
                self.assertGreaterEqual(second['top'], first['bottom'])
                self.assertEqual(first['left'], second['left'])
            expect(page.get_by_text('Подтвердить', exact=True)).to_be_in_viewport()
            page.get_by_role('checkbox', name='12.10 · Дроби').check()
            expect(table.locator('.pending-lesson .table-graph_label')).to_have_text('ОТВ')
            expect(table.locator('.pending-lesson .table-lesson_date')).to_be_in_viewport()
            expect(table.locator('.pending-lesson .score-hint')).to_have_text('3')
            page.get_by_role('button', name='Отметить все изменения').click()
            expect(table.locator('.pending-lesson')).to_have_count(2)
            expect(table.locator('.mean').first).to_have_text('5,00')
            page.get_by_text('Не подтверждать').click()
            expect(table.locator('.pending-lesson')).to_have_count(0)
            expect(table.locator('.score-hint')).to_have_count(0)
            expect(cell).to_have_value('5')
            self.assertEqual(writes, [{'lesson_pk': 1, 'graph_pk': 1, 'student_pk': 1, 'value': '5'}])
            table.evaluate('el => el.scrollTo(0, 0)')
            page.locator('.table-lesson_date').first.click()
            page.locator('.learn-toggle').click()
            progress = page.locator('.lesson-track > span')
            expect(progress).to_be_visible()
            self.assertIn('linear-gradient', progress.evaluate('el => getComputedStyle(el).backgroundImage'))
            header = page.locator('.lesson-yokes > .points-row')
            self.assertLess(header.evaluate('el => el.clientHeight'), 36)
            expect(page.locator('.points-total')).to_have_text(['+2', '-1'])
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

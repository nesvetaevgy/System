"""Проверка Docker-образа с вымышленными данными и полностью подменённым API."""
import http.client
import re
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
from zipfile import ZipFile
from datetime import date, timedelta
from unittest import TestCase, addModuleCleanup
from xml.etree import ElementTree

from playwright.sync_api import expect, sync_playwright
from docx import Document

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'backend'))
os.environ['DJANGO_SECRET_KEY'] = secrets.token_urlsafe(64)
os.environ['DJANGO_SETTINGS_MODULE'] = 'web.settings'
from django.contrib.auth.hashers import make_password
from run import build

ORIGIN = 'http://127.0.0.1:18084'
BEFORE_CONTROL = 'На следующем занятии будет контрольная работа. Рекомендуется провести практическую работу'
AFTER_CONTROL = 'Рекомендуется провести работу над ошибками'
PASSWORD = secrets.token_urlsafe(24)
STAFF_PASSWORD = secrets.token_urlsafe(24)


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
    base = Path(tmp.name) / 'state'
    base.mkdir()
    programs = base.parent / 'programs'
    programs.mkdir()
    doc = Document()
    table = doc.add_table(rows=6, cols=5)
    table.cell(1, 2).merge(table.cell(1, 4)).text = '6В'
    for col, label in enumerate(['План', 'Факт', 'Примечание'], 2):
        table.cell(2, col).text = label
    for i, topic in enumerate(['Программная тема', 'Текущая работа', 'После работы'], 3):
        table.cell(i, 0).text = str(i - 2)
        table.cell(i, 1).text = topic
        table.cell(i, 2).text = '03.09' if i == 5 else '02.09'
    doc.save(programs / 'Информатика 6.docx')
    (base / '.django-secret-key').write_text(secrets.token_urlsafe(64))
    (base / '.journal-password').write_text(make_password(PASSWORD))
    (base / 'db.sqlite3').touch()
    branch = subprocess.check_output(['git', 'branch', '--show-current'], cwd=ROOT, text=True).strip()
    if branch not in ('dev', 'main'):
        raise RuntimeError('Для проверки нужна ветка dev или main.')
    image = build(branch)
    # This directory is temporary and never points at the working journal.
    subprocess.run(['docker', 'run', '--rm', '-i', '--network', 'none',
                    '--mount', f'type=bind,source={base},target=/state', image,
                    'python', 'manage.py', 'shell', '-c', """
import sys
from django.core.management import call_command
from django.contrib.auth import get_user_model
call_command('migrate', interactive=False, verbosity=0)
get_user_model().objects.create_superuser('catalog_test', password=sys.stdin.read())
"""], input=STAFF_PASSWORD, text=True, check=True)
    for mode, port, target in [('dev', 18084, 80), ('main', 18086, 8088)]:
        # Simulate both proxy modes without opening a tunnel or publishing admin.
        ident = subprocess.check_output([
            'docker', 'run', '--rm', '-d', '--init', '-p', f'127.0.0.1:{port}:{target}',
            '--mount', f'type=bind,source={base},target=/state' + (',readonly' if mode == 'main' else ''),
            '--mount', f'type=bind,source={programs},target=/programs,readonly',
            '-e', 'JOURNAL_MODE=' + mode, image,
        ], text=True).strip()
        addModuleCleanup(subprocess.run, ['docker', 'stop', ident], check=False)
        if mode == 'dev':
            TableTest.synthetic_container = ident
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
    for path in ('/interface/dnevnik', '/interface/yandex_export', '/interface/change_catalog', '/interface/catalog_access',
                 '/interface/graph_analysis'):
        probe(18086, path, 404)
    for name in ('export_access', 'backup', 'materials', 'performance', 'programs', 'analysis', 'ktp'):
        probe(18086, '/interface/' + name, 401)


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
    def check_report_window(self, page):
        dialog = page.get_by_role('dialog')
        region = dialog.locator('.report-scroll')
        expect(region.locator('tbody tr').first).to_be_visible()
        for width, height in [(1440, 900), (320, 640), (640, 320)]:
            page.set_viewport_size({'width': width, 'height': height})
            for long in (False, True):
                # Stress only layout; restore the real synthetic report before downloading.
                metrics = region.evaluate("""(area, long) => {
                    const dialog = area.closest('dialog')
                    const body = area.querySelector('.report-body')
                    const grid = body.querySelector('.report-grid')
                    const additions = []
                    if (long) {
                        for (let i = 0; i < 3; i++) {
                            const extra = grid.cloneNode(true)
                            const rows = extra.querySelector('tbody')
                            for (let n = 0; n < 30; n++) rows.append(rows.rows[0].cloneNode(true))
                            body.append(extra)
                            additions.push(extra)
                        }
                    }
                    const buttons = [...dialog.querySelectorAll('header button, footer button')]
                    const positions = () => buttons.map(b => b.getBoundingClientRect().top)
                    const before = positions()
                    area.scrollTo(100000, 100000)
                    const rect = dialog.getBoundingClientRect()
                    const result = {
                        fits: rect.top >= 0 && rect.bottom <= innerHeight && rect.left >= 0 &&
                            rect.right <= innerWidth && area.clientHeight > 40,
                        fixed: dialog.scrollTop === 0 && positions().every((y,i) => y === before[i]),
                        visible: buttons.every(b => {
                            const r = b.getBoundingClientRect()
                            return document.elementFromPoint(r.x+r.width/2, r.y+r.height/2) === b
                        }),
                        scrolled: !long || area.scrollTop > 0,
                        horizontal: area.scrollWidth <= area.clientWidth || area.scrollLeft > 0,
                        single: ![...body.querySelectorAll('*')].some(e =>
                            e.scrollHeight > e.clientHeight && ['auto','scroll'].includes(getComputedStyle(e).overflowY)),
                        styled: getComputedStyle(area, '::-webkit-scrollbar').width === (innerWidth <= 960 ? '12px' : '16px')
                    }
                    area.scrollTo(0, 0)
                    additions.forEach(el => el.remove())
                    return result
                }""", long)
                self.assertTrue(all(metrics.values()), (width, height, long, metrics))
        page.set_viewport_size({'width': 1440, 'height': 720})

    def test_catalog(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel='chrome')
            page = browser.new_page(viewport={'width': 1440, 'height': 720}, service_workers='block')
            page.route('**/*', lambda route: route.continue_() if route.request.url.startswith(ORIGIN + '/')
                       else route.abort())
            page.goto(ORIGIN)
            page.locator('#password').fill(PASSWORD)
            page.locator('button[type=submit]').click()

            def click(label):
                page.get_by_role('button', name=label, exact=True).click()

            def fill_field(label, value):
                field = page.get_by_label(label, exact=True)
                expect(field).to_be_visible()
                for width, text in [(320, 'Ш' * int(field.get_attribute('maxlength'))), (1440, value)]:
                    page.set_viewport_size({'width': width, 'height': 640})
                    field.fill(text)
                    expect(field).to_have_value(text)
                    self.assertTrue(field.evaluate("""el => {
                        const style = getComputedStyle(el)
                        const input = el.getBoundingClientRect(), label = el.closest('label').getBoundingClientRect()
                        return style.fontSize === '16px' && style.paddingLeft === '12px' &&
                            style.paddingRight === '12px' && style.paddingTop === '8px' &&
                            style.paddingBottom === '8px' && input.left >= label.left && input.right <= label.right &&
                            input.left >= 0 && input.right <= innerWidth
                    }"""), (label, width))

            def title(value):
                fill_field('Название', value)
                click('Сохранить')

            click('Добавить предмет')
            title('Тест')
            page.get_by_label('Имя пользователя').fill('catalog_test')
            page.get_by_label('Пароль', exact=True).fill(STAFF_PASSWORD)
            click('Войти и сохранить')
            page.get_by_role('button', name='Тест', exact=True).click(button='right')
            click('Переименовать')
            title('Информатика')
            expect(page.get_by_role('button', name='Информатика')).to_be_visible()
            click('Добавить класс')
            title('6А')
            page.get_by_role('button', name='6А').click(button='right')
            click('Переименовать')
            title('6В')
            expect(page.get_by_role('button', name='6В')).to_be_visible()
            click('Добавить ученика')
            fill_field('Фамилия', 'Пример')
            fill_field('Имя', 'Тест')
            fill_field('Отчество', 'Тестович')
            click('Сохранить')
            row = page.locator('.table-student')
            expect(row).to_contain_text('Пример Тест')
            row.click(button='right')
            click('Редактировать')
            fill_field('Фамилия', 'Пример')
            fill_field('Имя', 'Новый')
            fill_field('Отчество', 'Примерович')
            click('Сохранить')
            expect(row).to_contain_text('Пример Новый')
            click('Добавить класс')
            title('11 ДО')
            expect(row).to_have_count(0)
            click('Добавить ученика')
            page.locator('.catalog-form select').select_option(index=1)
            click('Сохранить')
            expect(row).to_contain_text('Пример Новый')
            row.click(button='right')
            click('Заморозить')
            expect(row).to_have_attribute('data-frozen', 'true')
            expect(page.locator('.sheet-status')).to_contain_text('Всего: 1, активных: 0')
            page.reload()
            expect(row).to_have_attribute('data-frozen', 'true')
            click('6В')
            expect(row).not_to_have_attribute('data-frozen', 'true')
            subprocess.run(['docker', 'exec', self.synthetic_container, 'python', 'manage.py', 'shell', '-c', """
from datetime import date
from data.models import Class, Student, Subject, FinalGrade, Lesson
year = date.today().year - (date.today().month < 9)
group, pupil, subject = Class.objects.get(title='6В'), Student.objects.get(), Subject.objects.get()
FinalGrade.objects.create(class_pk=group, subject_pk=subject, student_pk=pupil, year=year, period='q1', grade=2)
Lesson.objects.create(class_pk=group, subject_pk=subject, date=date(year, 9, 2), quarter=1,
                      theme='', theme_fact='Другая тема', last_lesson=False)
lesson = Lesson.objects.create(class_pk=group, subject_pk=subject, date=date(year, 9, 2), quarter=1,
                               theme='Текущая работа', first_lesson=False, last_lesson=False)
Lesson.objects.create(class_pk=group, subject_pk=subject, date=date(year, 9, 2), quarter=1,
                      theme='После работы', transfer_reason='Перемена расписания', first_lesson=False)
lesson.graphs_pk.create(label='П/Р')
for grade in '45545':
    lesson.graphs_pk.create(label='ОТВ').scores_pk.create(student_pk=pupil, score=grade)
"""], check=True)
            page.reload()
            click('1 четверть')
            expect(page.locator('.mean').first).to_have_text('4,60')
            header = page.locator('.table-graph_label').filter(has_text='ОТВ').first
            header.click()
            include = page.get_by_role('checkbox', name='Учитывать в анализе контрольных работ')
            topic = page.get_by_role('checkbox', name='Программная тема')
            include.click()
            expect(page.get_by_text('Не заполнено поле «Тема по программе»: 02.09.')).to_be_visible()
            expect(page.get_by_role('checkbox', name='Другая тема')).to_have_count(0)
            page.locator('#dialog-big').get_by_label('Закрыть').click()
            page.locator('.table-lesson_date').first.click()
            program_topic = page.get_by_placeholder('Тема по программе', exact=True)
            program_topic.fill('Программная тема')
            with page.expect_response('**/interface/update_lesson_theme') as saved:
                program_topic.blur()
            self.assertTrue(saved.value.ok)
            page.locator('#dialog-big').get_by_label('Закрыть').click()
            header.click()
            expect(topic).to_be_visible()
            expect(page.get_by_role('checkbox', name='Текущая работа')).to_have_count(0)
            expect(page.get_by_role('checkbox', name='После работы')).to_have_count(0)
            expect(page.get_by_role('checkbox', name='Другая тема')).to_have_count(0)
            topic.click()
            expect(topic).to_be_checked()
            page.locator('#dialog-big').get_by_label('Закрыть').click()
            header.click()
            expect(topic).to_be_checked()
            page.locator('#dialog-big').get_by_label('Закрыть').click()
            click('Отчеты')
            click('Анализ контрольных работ')
            click('Предпросмотр')
            report = page.locator('.performance')
            expect(report.locator('tbody tr')).to_have_count(1)
            expect(report.locator('tbody td').nth(9)).to_have_text('1) Программная тема')
            self.check_report_window(page)
            with page.expect_download() as analysis:
                click('Скачать XLSX')
            with ZipFile(analysis.value.path()) as book:
                cells = ElementTree.fromstring(book.read('xl/worksheets/sheet1.xml')).findall('.//{*}row')[-1]
                self.assertEqual(cells[4].findtext('{*}v'), '1')
                self.assertEqual(cells[9].findtext('{*}is/{*}t'), '1) Программная тема')
            page.get_by_role('dialog').get_by_label('Закрыть').click()
            expect(page.locator('.top-actions > .admin-link:last-child')).to_be_visible()
            click('Выгрузить материалы')
            expect(page.get_by_role('combobox', name='Четверть', exact=True)).to_have_value('q1')
            with page.expect_download() as quarter:
                click('Скачать ZIP')
            with ZipFile(quarter.value.path()) as materials:
                self.assertEqual(len(materials.namelist()), 3)
            click('Отчеты')
            expect(page.locator('.report-menu button')).to_have_text(
                ['Успеваемость', 'Выполнение программ', 'Анализ контрольных работ', 'КТП'])
            click('Выполнение программ')
            report = page.locator('.performance')
            expect(report.locator('select').nth(1)).to_have_value('q1')
            click('Предпросмотр')
            expect(report.locator('tbody tr')).to_have_count(2)
            self.check_report_window(page)
            expect(report.locator('tbody tr').first.locator('td')).to_have_text(
                ['1', '6В', '3', '3', '100%', 'П/Р - 1;ОТВ - 5'])
            page.set_viewport_size({'width': 320, 'height': 640})
            self.assertTrue(report.evaluate('el => el.scrollWidth <= el.clientWidth'))
            report.locator('select').nth(2).select_option(index=1)
            expect(report.get_by_text('Скачать XLSX')).to_be_disabled()
            click('Предпросмотр')
            expect(report.locator('tbody tr')).to_have_count(1)
            def check_pdf():
                with page.expect_download() as pdf:
                    click('Скачать PDF')
                self.assertTrue(pdf.value.path().read_bytes().startswith(b'%PDF-'))

            check_pdf()
            with page.expect_download() as downloaded:
                click('Скачать XLSX')
            with ZipFile(downloaded.value.path()) as book:
                cells = ElementTree.fromstring(book.read('xl/worksheets/sheet1.xml')).findall('.//{*}row')[-1]
                self.assertEqual([c.findtext('{*}v') or c.findtext('{*}is/{*}t') for c in cells],
                                 ['1', '6В', '3', '3', '1.0', 'П/Р - 1;ОТВ - 5'])
                self.assertEqual(cells[4].findtext('{*}f'), 'D7/C7')
            page.get_by_role('dialog').get_by_label('Закрыть').click()
            page.set_viewport_size({'width': 1440, 'height': 720})
            click('Отчеты')
            click('КТП')
            click('Предпросмотр')
            expect(report.locator('tbody tr')).to_have_count(3)
            self.check_report_window(page)
            expect(report.locator('select')).to_have_count(2)
            bands = report.locator('select').last
            expect(bands.locator('option')).to_have_text(['6 классы', '7–9 классы', '10–11 классы'])
            bands.select_option('7-9')
            expect(report.get_by_text('Скачать DOCX')).to_be_disabled()
            bands.select_option('6')
            click('Предпросмотр')
            page.set_viewport_size({'width': 320, 'height': 640})
            report.get_by_label('Подтверждаю').check()
            self.assertTrue(report.evaluate('el => el.scrollWidth <= el.clientWidth'))
            with page.expect_download() as plan:
                click('Скачать DOCX')
            table = Document(plan.value.path()).tables[0]
            self.assertEqual(table.cell(3, 3).text, '02.09')
            self.assertEqual(table.cell(5, 4).text, 'Перемена расписания')
            page.get_by_role('dialog').get_by_label('Закрыть').click()
            page.set_viewport_size({'width': 1440, 'height': 720})
            click('Отчеты')
            click('Успеваемость')
            report = page.locator('.performance')
            expect(report.locator('select').nth(2)).to_have_value('0')
            click('Предпросмотр')
            expect(report.locator('tbody tr')).to_have_count(1)
            expect(report.locator('tbody')).to_contain_text('6В')
            expect(report.locator('tbody td').nth(12)).to_have_text('5')
            self.check_report_window(page)
            with page.expect_download() as graded:
                click('Скачать DOCX')
            def docx_row(download):
                with ZipFile(download.path()) as document:
                    xml = document.read('word/document.xml')
                    self.assertNotIn('Пример Новый'.encode(), xml)
                    row = ElementTree.fromstring(xml).findall('.//{*}tr')[1]
                    return [''.join(c.itertext()) for c in row.findall('{*}tc')]

            self.assertEqual(docx_row(graded.value)[12:], ['5', '100', '100', '100'])
            check_pdf()
            report.locator('select').nth(1).select_option('q2')
            click('Предпросмотр')
            expect(report.locator('.missing')).to_have_text('1')
            report.locator('select').nth(1).select_option('s1')
            expect(report.get_by_text('Скачать DOCX')).to_be_disabled()
            click('Предпросмотр')
            expect(report.locator('tbody')).to_contain_text('11 ДО')
            expect(report.get_by_role('status')).to_contain_text('нет активных учеников')
            expect(report.locator('tbody td').nth(2)).to_have_text('0')
            expect(report.locator('tbody td').nth(11)).to_have_text('0')
            page.set_viewport_size({'width': 320, 'height': 640})
            self.assertTrue(report.evaluate('el => el.scrollWidth <= el.clientWidth'))
            with page.expect_download() as downloaded:
                click('Скачать DOCX')
            values = docx_row(downloaded.value)
            self.assertEqual(values[0], '11 ДО')
            self.assertEqual(values[2:], ['0'] * 10 + ['—'] * 4)
            page.get_by_role('dialog').get_by_label('Закрыть').click()
            page.set_viewport_size({'width': 1440, 'height': 720})
            click('11 ДО')
            page.set_viewport_size({'width': 320, 'height': 640})
            row.click()
            click('Разморозить')
            expect(row).not_to_have_attribute('data-frozen', 'true')
            expect(page.locator('.sheet-status')).to_contain_text('Всего: 1, активных: 1')
            click('Отчеты')
            click('Успеваемость')
            click('Предпросмотр')
            expect(report.locator('tbody td').nth(2)).to_have_text('1')
            expect(report.locator('.missing')).to_have_text('1')
            page.get_by_role('dialog').get_by_label('Закрыть').click()
            for label in ('Добавить предмет', 'Добавить класс', 'Добавить ученика'):
                button = page.get_by_role('button', name=label, exact=True)
                expect(button).to_have_css('font-weight', '400')
                expect(button).to_have_css('font-size', '18px')
            page.set_viewport_size({'width': 1440, 'height': 720})
            plus = page.get_by_role('button', name='Добавить класс', exact=True)
            expect(plus).to_be_visible()
            self.assertTrue(plus.evaluate("""el => {
                const gap = el.getBoundingClientRect().left - el.previousElementSibling.getBoundingClientRect().right
                return gap >= 0 && gap <= 20
            }"""))
            for surname in ('Участник', 'Сторонний'):
                click('Добавить ученика')
                fill_field('Фамилия', surname)
                fill_field('Имя', 'Тест')
                fill_field('Отчество', 'Тестович')
                click('Сохранить')
                expect(row.filter(has_text=surname)).to_be_visible()
            click('Добавить занятие')
            editor = page.locator('#dialog-big')
            editor.get_by_placeholder('Описание занятия').fill('Материалы тестового урока')
            editor.get_by_placeholder('Описание занятия').blur()
            editor.get_by_label('Прикрепить файл', exact=True).set_input_files(
                {'name': 'demo.txt', 'mimeType': 'text/plain', 'buffer': b'example'})
            expect(editor.get_by_role('link', name='demo.txt')).to_be_visible()
            editor.get_by_text('+ Дополнительное задание', exact=True).click()
            extra = editor.get_by_placeholder('Дополнительное задание')
            extra.fill('Дополнительный пример')
            extra.blur()
            editor.get_by_label('Файл из материалов занятия').select_option(label='demo.txt')
            page.route('**/interface/memo_profile', lambda route: route.fulfill(json={'ok': True, 'result': {
                'teacher': 'Тестовый Учитель', 'school': 'Школа', 'director': 'Директор', 'signature': 'Подпись'}}))
            for i, surname in enumerate(('Пример', 'Участник'), 1):
                picker = editor.get_by_label(f'Ученик №{i}')
                picker.select_option(value=picker.locator('option').filter(has_text=surname).get_attribute('value'))
                reason = editor.get_by_label(f'Причина №{i}')
                reason.fill(f'Тестовая причина {i}')
                reason.blur()
            choices = editor.get_by_label('Включить в докладную')
            expect(choices).to_have_count(2)
            expect(editor.get_by_text('Написать докладную')).to_be_disabled()
            choices.first.click()
            expect(choices.first).to_be_checked()
            editor.get_by_label('Режим обучения').click()
            expect(page.locator('#orbit-title')).to_contain_text('Юниверс')
            expect(choices.first).to_be_checked()
            expect(choices.last).not_to_be_checked()
            branch = editor.locator('.orbit-map .branch')
            def press(label):
                branch.get_by_role('button', name=label, exact=True).click()

            def pupil(label):
                picker = branch.locator('select')
                picker.select_option(value=picker.locator('option').filter(has_text=label).get_attribute('value'))

            def confirm_event(label):
                with page.expect_response('**/interface/lesson_event') as event:
                    press(label)
                self.assertTrue(event.value.ok)
                expect(branch.get_by_text('Как продолжим занятие?')).to_be_visible()

            expect(branch.get_by_text('Как продолжим занятие?')).to_be_visible()
            expect(editor.get_by_text('Получаем д/з', exact=True)).to_have_count(0)
            buttons = branch.locator('.branch-forks button')
            expect(buttons).to_have_text(['Отмена по уважительной причине', 'Отмена по неуважительной причине',
                                          'Нарушение дисциплины'])
            for width in (320, 1440):
                page.set_viewport_size({'width': width, 'height': 720})
                expect(buttons.first).to_be_visible()
                gaps = branch.evaluate('''el => {
                    const done = el.querySelector('.branch-done').getBoundingClientRect()
                    const [first, second, last] = [...el.querySelectorAll('.branch-forks button')].map(b => b.getBoundingClientRect())
                    const nextRow = second.top > first.top ? second : last
                    return [first.top - done.bottom, nextRow.top - first.bottom]
                }''')
                self.assertEqual(gaps, [7, 7])
                page.locator('#desktop').evaluate('el => Promise.all(el.getAnimations().map(a => a.finished))')
                self.assertTrue(buttons.evaluate_all('''els => els.every(el =>
                    el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight &&
                    el.getBoundingClientRect().right <= innerWidth && el.getBoundingClientRect().left >= 0)'''))
            expect(branch.get_by_text('Забирает классный руководитель')).to_have_count(0)
            def undo_event(text):
                branch.locator('.orbit-hint').filter(has_text=text).get_by_text('Отменить решение', exact=True).click()
                confirm_event('Подтвердить отмену решения')

            page.set_viewport_size({'width': 320, 'height': 520})
            area = editor.locator('.orbit-map')
            def reveal(label, action):
                area.evaluate('el => el.scrollTop = 0')
                branch.get_by_role('button', name=label, exact=True).evaluate('el => el.click()')
                expect(branch.get_by_role('button', name=action, exact=True)).to_be_in_viewport(ratio=1)
                self.assertEqual(page.evaluate('window.scrollY'), 0)

            reveal('Отмена по неуважительной причине', 'Подтвердить отмену')
            expect(branch.get_by_text('Вернуться к узлу')).to_be_in_viewport(ratio=1)
            reveal('Вернуться к узлу', 'Нарушение дисциплины')
            reveal('Нарушение дисциплины', 'Вернуться к узлу')
            pupil('Сторонний')
            expect(branch.get_by_text('Подтвердить устное предупреждение')).to_be_in_viewport(ratio=1)
            confirm_event('Подтвердить устное предупреждение')
            press('Нарушение дисциплины')
            pupil('Сторонний')
            expect(branch.get_by_text('Подтвердить замечание · −1 Р/У')).to_be_in_viewport(ratio=1)
            expect(branch.get_by_text('Вернуться к узлу')).to_be_in_viewport(ratio=1)
            page.set_viewport_size({'width': 1440, 'height': 720})
            branch.get_by_placeholder('Причина', exact=True).fill('Проверка отмены')
            confirm_event('Подтвердить замечание · −1 Р/У')
            expect(choices).to_have_count(3)
            undo_event('Проверка отмены')
            expect(choices).to_have_count(2)
            undo_event('Сторонний')
            press('Нарушение дисциплины')
            pupil('Пример')
            confirm_event('Подтвердить устное предупреждение')
            press('Нарушение дисциплины')
            pupil('Пример')
            confirm_event('Подтвердить имеющееся замечание')
            expect(choices).to_have_count(2)
            expect(choices.first).to_be_checked()
            progress = editor.get_by_role('progressbar')
            done = branch.get_by_role('button', name='Выполнено', exact=True)
            self.assertIn('linear-gradient', done.evaluate('el => getComputedStyle(el).backgroundImage'))
            expect(done).to_have_css('color', 'rgb(255, 255, 255)')
            area = editor.locator('.orbit-map')
            expect(branch.locator('.branch-forks')).to_have_css('border-top-style', 'none')
            expect(branch.locator('.branch-question')).to_have_css('margin-top', '20px')
            done.hover()
            page.mouse.down()
            expect(done).to_have_css('color', 'rgb(255, 255, 255)')
            self.assertIn('linear-gradient', done.evaluate('el => getComputedStyle(el).backgroundImage'))
            page.mouse.move(1, 1)
            page.mouse.up()
            for completed in range(20):
                if editor.get_by_role('button', name='Задания', exact=True).count():
                    break
                if editor.locator('[aria-current=step]').inner_text().endswith('Отмечаем присутствие'):
                    expect(editor.get_by_text('Если не отмечены с утра', exact=True)).to_be_visible()
                area.evaluate('el => el.scrollTop = 0')
                done.evaluate('el => el.click()')
                expect(progress).to_have_attribute('aria-valuenow', str(completed + 1))
            expect(editor.get_by_role('checkbox', name='Получаем д/з', exact=True)).to_have_count(0)
            expect(area.locator('[data-stop="graphs"] + [data-stop="Проверяем д/з"]')).to_have_count(1)
            expect(editor.get_by_placeholder('Описание занятия')).to_be_in_viewport(ratio=0.95)
            self.assertGreater(area.evaluate('el => el.scrollTop'), 0)
            self.assertEqual(page.evaluate('window.scrollY'), 0)
            saved_progress = progress.get_attribute('aria-valuenow')
            expect(editor.get_by_role('button', name='Описание занятия', exact=True)).to_have_count(0)
            conduct = editor.get_by_role('button', name='Проводим занятие', exact=True)
            expect(conduct.locator('b')).to_have_css('background-color', 'rgb(255, 223, 113)')
            expect(editor.get_by_placeholder('Описание занятия')).to_have_value('Материалы тестового урока')
            conduct.click()
            expect(editor.get_by_placeholder('Описание занятия')).to_have_count(0)
            conduct.click()
            description = editor.get_by_placeholder('Описание занятия')
            expect(description).to_be_in_viewport()
            description.focus()
            page.wait_for_timeout(500)
            manual = area.evaluate('el => {el.scrollTop -= 16; return el.scrollTop}')
            description.press('End')
            description.press('Space')
            description.press('Backspace')
            description.blur()
            self.assertEqual(area.evaluate('el => el.scrollTop'), manual)
            editor.get_by_role('button', name='Задания', exact=True).click()
            editor.get_by_text('+ Добавить задание').click()
            editor.get_by_role('button', name='Задание 1 · Открыть').click()
            task = editor.get_by_placeholder('Задание', exact=True)
            task.fill('Пример задания')
            task.blur()
            fast = editor.get_by_label('Быстрое самостоятельное выполнение задания')
            fast.select_option(index=1)
            bonus = editor.get_by_role('button', name='Дополнительное задание', exact=True)
            expect(bonus).to_have_count(0)
            editor.get_by_text('Подтвердить выполнение', exact=True).click()
            bonus.click()
            expect(area).to_contain_text('Дополнительный пример')
            expect(area.get_by_role('link', name='demo.txt')).to_be_visible()
            editor.get_by_text('Завершить', exact=True).click()
            confirm_event('Выполнено')
            editor.get_by_role('button', name='Графы журнала').click()
            editor.get_by_role('button', name='ОТВ', exact=True).click()
            score = page.locator('#table .table-score').first
            page.evaluate('''() => {
                window.voices = []
                document.addEventListener('playing', e => voices.push(e.target.dataset.grade), true)
            }''')
            sound = page.get_by_label('Звук Пеппы')
            sound.click()
            score.fill('5')
            score.press('Enter')
            page.wait_for_timeout(850)
            self.assertEqual(page.evaluate('voices'), [])
            sound.click()
            for index, grade in enumerate('2354', 1):
                score.fill(grade)
                score.press('Enter')
                page.wait_for_function('n => voices.length >= n', arg=index, timeout=4000)
                self.assertEqual(page.evaluate('voices.join("")'), '2354'[:index])
            expect(editor.get_by_role('link', name='demo.txt')).to_be_visible()
            choices.last.click()
            expect(choices.last).to_be_checked()
            choices.last.click()
            expect(choices.last).not_to_be_checked()
            editor.get_by_label('Причина №1').fill('Уточнение 1')
            editor.get_by_label('Причина №1').blur()
            editor.get_by_text('← К редактору').click()
            editor.get_by_label('Закрыть').click()
            page.reload()
            page.locator('.table-lesson_date').last.click()
            expect(editor.get_by_label('Причина №1')).to_have_value('Уточнение 1')
            expect(task).to_have_value('Пример задания')
            expect(score).to_have_value('4')
            expect(choices.first).to_be_checked()
            expect(choices.last).not_to_be_checked()
            editor.get_by_label('Режим обучения').click()
            expect(progress).to_have_attribute('aria-valuenow', saved_progress)
            expect(branch).not_to_contain_text('Сторонний')
            self.assertEqual(branch.inner_text().count('−1 Р/У'), 1)
            expect(editor.get_by_role('button', name='Задание 1 · Пример задания')).to_contain_text('✓')
            editor.get_by_text('Написать докладную').click()
            memo = page.get_by_role('dialog', name='Черновик докладной')
            expect(memo).to_be_visible()
            expect(memo.locator('textarea')).to_have_count(1)
            expect(memo.locator('textarea')).to_have_value('Уточнение 1')
            expect(editor.locator('a[href$=".docx"]')).to_have_count(0)
            with page.expect_download() as document:
                memo.get_by_text('Скачать DOCX').click()
            memo.get_by_text('Закрыть').click()
            expect(editor.locator('a[href$=".docx"]')).to_have_count(1)
            press('Нарушение дисциплины')
            pupil('Пример')
            confirm_event('Подтверждаю составление докладной')
            press('Нарушение дисциплины')
            pupil('Пример')
            expect(branch.get_by_text('Подтвердить передачу')).to_be_disabled()
            branch.get_by_label('Школьные правила').check()
            confirm_event('Подтвердить передачу')
            undo_event('Передача директору')
            undo_event('Докладная')
            undo_event('Уточнение 1')
            expect(choices).to_have_count(2)
            expect(choices.first).to_be_checked()
            expect(editor.locator('a[href$=".docx"]')).to_have_count(1)
            expect(branch).to_contain_text('Запись отменена')
            expect(score).to_have_value('4')
            reports = editor.get_by_role('checkbox', name='Пишем докладные', exact=True)
            review = editor.get_by_role('checkbox', name='Проверяем сданные работы', exact=True)
            for _ in range(12):
                expect(review).to_have_count(0)
                if reports.count():
                    break
                done.click()
            expect(reports).to_have_attribute('aria-current', 'step')
            expect(editor.get_by_role('checkbox', name='Прощаемся', exact=True)).to_be_checked()
            done.click()
            expect(review).to_be_in_viewport()
            done.click()
            expect(review).to_be_checked()
            expect(branch).to_contain_text('Все пункты пройдены')
            editor.get_by_text('← К редактору').click()
            editor.get_by_label('Закрыть').click()
            click('Выгрузить материалы')
            semester = page.get_by_role('combobox', name='Семестр', exact=True)
            expect(semester.locator('option')).to_have_count(2)
            selected = semester.input_value()
            semester.select_option('s2' if selected == 's1' else 's1')
            expect(page.get_by_text('В этом периоде пока нет занятий.')).to_be_visible()
            semester.select_option(selected)
            for width in (320, 1440):
                page.set_viewport_size({'width': width, 'height': 720})
                for label in ('С', 'По'):
                    field = page.get_by_label(label, exact=True)
                    expect(field).to_be_visible()
                    expect(field).to_have_css('padding', '8px 12px')
                    self.assertTrue(field.evaluate("""el => {
                        const rect = el.getBoundingClientRect()
                        return rect.left >= 0 && rect.right <= innerWidth &&
                            el.scrollWidth <= el.clientWidth && !!el.textContent
                    }"""))
                    field.click()
                    calendar = page.get_by_role('dialog', name='Выбор даты')
                    expect(calendar).to_be_in_viewport(ratio=1)
                    expect(calendar.locator('.calendar-grid button:disabled')).to_have_count(41)
                    calendar.locator('.calendar-grid button:enabled').click()
                    expect(calendar).to_have_count(0)
            with page.expect_download() as downloaded:
                click('Скачать ZIP')
            with ZipFile(downloaded.value.path()) as materials:
                self.assertEqual(materials.read(next(p for p in materials.namelist() if p.endswith('.docx'))),
                                 document.value.path().read_bytes())
                self.assertEqual(materials.read(next(p for p in materials.namelist() if p.endswith('demo.txt'))), b'example')
                self.assertFalse(any(p.endswith('.html') for p in materials.namelist()))
                text = materials.read(next(p for p in materials.namelist() if p.endswith('/Занятие.txt'))).decode()
                self.assertIn('Материалы тестового урока', text)
                with ZipFile(document.value.path()) as doc:
                    body = ''.join(ElementTree.fromstring(doc.read('word/document.xml')).itertext())
                self.assertIn('Пример Новый — Уточнение 1', text)
                self.assertIn('Участник Тест — Тестовая причина 2', text)
                self.assertIn('Пример Новый: Уточнение 1', body)
                self.assertNotIn('Участник Тест', body)
                self.assertNotIn('Тестовая причина 2', body)
                self.assertNotIn('Сторонний', text + body)
                memo_name = next(p for p in materials.namelist() if p.endswith('.docx')).split('/')[-1]
                self.assertIn('Докладная: сформирована\n' + memo_name, text)
                self.assertEqual(text.count(memo_name), 1)
                self.assertNotIn('demo.txt', text)
                self.assertIn('Файлы занятия:\n\nДомашнее задание:', text)
                self.assertIn('Файлы ДЗ:\n\nПлохая работа на уроке:', text)
            for label in ('Отмена по неуважительной причине', 'Отмена по уважительной причине'):
                click('Добавить занятие')
                editor.get_by_label('Режим обучения').click()
                press(label)
                branch.get_by_label('Причина отмены').fill(label)
                press('Подтвердить отмену')
                expect(branch).to_contain_text('Ход занятия остановлен')
                editor.get_by_text('← К редактору').click()
                editor.get_by_label('Закрыть').click()
            click('Добавить занятие')
            reminder = editor.get_by_role('button', name=re.compile('^Сорванное занятие'))
            expect(reminder).to_have_count(1)
            reminder.click()
            expect(editor.get_by_placeholder('Фактическая тема')).to_have_value('Отмена: Отмена по неуважительной причине')
            editor.get_by_label('Режим обучения').click()
            undo_event('Отмена по неуважительной причине')
            press('Отмена по уважительной причине')
            branch.get_by_label('Причина отмены').fill('Изменено')
            press('Подтвердить отмену')
            expect(branch).to_contain_text('Ход занятия остановлен')
            page.reload()
            page.locator('.table-lesson_date').last.click()
            expect(reminder).to_have_count(0)
            editor.get_by_label('Закрыть').click()
            # Remote navigation has no admin link or import controls.
            for width, height in [(320, 720), (844, 390)]:
                page.set_viewport_size({'width': width, 'height': height})
                self.assertTrue(page.locator('.top-actions').evaluate("""bar => {
                    const local = [...bar.children].filter(el => !el.matches('.file-action'))
                    const buttons = [...bar.querySelectorAll('.file-action')]
                    try {
                        local.forEach(el => el.remove())
                        return buttons.length === 3 && buttons.every(el => {
                            const r = el.getBoundingClientRect()
                            return r.width > 0 && r.left >= 0 && r.right <= innerWidth && r.bottom <= innerHeight
                        })
                    } finally { bar.prepend(...local) }
                }"""))
            page.set_viewport_size({'width': 1440, 'height': 720})
            click('Резервная копия')
            for width in (320, 1440):
                page.set_viewport_size({'width': width, 'height': 720})
                self.assertTrue(page.locator('.backup-form').evaluate("""form => {
                    const box = form.getBoundingClientRect()
                    return form.scrollWidth <= form.clientWidth && [...form.querySelectorAll('button')].every(b =>
                        b.getBoundingClientRect().right <= box.right - 9)
                }"""))
            with page.expect_download() as downloaded:
                click('Сохранить')
            archive = downloaded.value
            self.assertTrue(archive.suggested_filename.startswith('journal-'))
            for label, long_name in [('11 ДО', '11ШШШШШШ'), ('Информатика', 'Ш' * 16)]:
                page.get_by_role('button', name=label, exact=True).click(button='right')
                click('Переименовать')
                title(long_name)
                item = page.get_by_role('button', name=long_name, exact=True)
                item.click(button='right')
                header = page.locator('.win98:has(.catalog-form) > header')
                expect(header).to_be_visible()
                self.assertTrue(header.evaluate("""el => {
                    const range = document.createRange()
                    range.selectNodeContents(el.firstChild)
                    return el.scrollWidth <= el.clientWidth && range.getBoundingClientRect().right <
                        el.querySelector('button').getBoundingClientRect().left
                }"""))
                click('Удалить')
                confirm = page.get_by_role('dialog', name='Подтверждение удаления')
                expect(confirm).to_contain_text('архив')
                confirm.get_by_text('Отмена', exact=True).click()
                expect(item).to_be_visible()
                click('Удалить')
                confirm.get_by_text('Удалить', exact=True).click()
                expect(item).to_have_count(0)
                page.reload()
                expect(page.get_by_role('button', name='Добавить предмет')).to_be_visible()
                expect(item).to_have_count(0)
            for action in ('Отмена', 'Заменить данные'):
                click('Резервная копия')
                with page.expect_file_chooser() as picker:
                    click('Восстановить')
                picker.value.set_files({'name': archive.suggested_filename, 'mimeType': 'application/zip',
                                        'buffer': archive.path().read_bytes()})
                expect(page.get_by_role('dialog')).to_contain_text('копией от')
                click(action)
                if action == 'Отмена':
                    expect(page.get_by_role('button', name='Информатика')).to_have_count(0)
            page.locator('#password').fill(PASSWORD)
            page.locator('button[type=submit]').click()
            expect(page.get_by_role('button', name='Информатика')).to_be_visible()
            expect(page.get_by_role('button', name='11 ДО')).to_be_visible()
            browser.close()

    def check_editor(self, page, table):
        page.set_viewport_size({'width': 1440, 'height': 720})
        editor = page.locator('#dialog-big')
        control = table.locator('.table-lesson.today')
        header = control.locator('.table-graph_label')
        header.click()
        expect(editor.locator('.label')).to_have_css('font-weight', '700')
        expect(editor.locator('.label')).to_have_css('font-size', '12px')
        name = editor.get_by_label('Название графы')
        original = name.input_value()
        gradient = control.locator('.table-score-wrapper:not([data-wait])').first.evaluate(
            'el => getComputedStyle(el).backgroundImage')
        expect(editor).to_have_css('background-image', gradient)
        for label in ('ОТВ', 'ВКР', 'КР', 'К/Р', 'ИК/Р', original):
            name.fill(label)
            name.blur()
            expect(header).to_have_text(label)
            expect(editor).to_have_css('background-image', 'none' if label == 'ОТВ' else gradient)
        editor.get_by_label('Закрыть').click()
        control.locator('.table-lesson_date').click()
        expect(editor.get_by_text(AFTER_CONTROL)).to_be_visible()
        expect(editor.get_by_text(BEFORE_CONTROL)).to_have_count(0)
        expect(editor).to_have_attribute('data-control', 'true')
        expect(editor).to_have_css('background-image', gradient)
        expect(editor.locator('.input-date')).to_have_css('font-weight', '700')
        expect(editor.locator('.input-date')).to_have_css('font-size', '12px')
        for field in ('Фактическая тема', 'Тема по программе'):
            expect(editor.get_by_placeholder(field)).to_have_css('font-weight', '400')
        expect(editor.locator('.work-heading')).to_have_css('font-size', '13px')
        expect(editor.locator('.work-heading')).to_have_css('font-weight', '700')
        expect(editor.get_by_placeholder('Причина переноса')).to_be_visible()
        homework = editor.get_by_placeholder('Домашнее задание')
        files = editor.get_by_role('group', name='Файлы домашнего задания')
        self.assertTrue(homework.evaluate("el => el.nextElementSibling.matches('.lesson-files')"))
        upload = files.get_by_label('Прикрепить файл домашнего задания')
        upload.set_input_files({'name': 'task.pdf', 'mimeType': 'application/pdf', 'buffer': b'test'})
        expect(files.get_by_role('link')).to_have_attribute('href', '/mediafiles/task.pdf')
        expect(editor.locator('.lesson-files').first.get_by_role('link')).to_have_count(0)
        files.get_by_label('Удалить файл task.pdf').click()
        expect(files.get_by_role('link')).to_have_count(0)
        button = editor.locator('.task-add')
        expect(button).to_have_css('background-image', 'none')
        button.hover()
        expect(button).to_have_css('background-image', 'none')
        description = editor.get_by_placeholder('Описание занятия')
        height = description.evaluate('el => el.clientHeight')
        self.assertGreater(height, 90)
        text = 'Описание занятия. ' * 100
        description.fill(text)
        self.assertGreater(description.evaluate('el => el.clientHeight'), height)
        with page.expect_response(ORIGIN + '/interface/update_lesson_description'):
            description.press('Tab')
        editor.get_by_label('Закрыть').click()
        control.locator('.table-lesson_date').click()
        expect(description).to_have_value(text)
        for i in (1, 2):
            picker = editor.get_by_label(f'Ученик №{i}')
            picker.focus()
            picker.press('Enter')
            page.keyboard.press('Home')
            page.keyboard.press('Enter')
            note = editor.get_by_label(f'Причина №{i}')
            expect(note).to_be_visible()
            expect(editor.get_by_label(f'Ученик №{i}')).to_be_focused()
            note.fill(f'Причина {i}')
            note.blur()
        choices = editor.get_by_label('Включить в докладную')
        for choice in (choices.first, choices.last):
            choice.click()
            expect(choice).to_be_checked()
        editor.get_by_text('Написать докладную').click()
        memo = page.get_by_role('dialog', name='Черновик докладной')
        expect(memo.locator('textarea')).to_have_count(2)
        expect(memo).to_contain_text('неподобающем поведении учеников 7А класса')
        memo.locator('textarea').last.fill('Изменённая причина')
        with page.expect_download() as download:
            memo.get_by_text('Скачать DOCX').click()
        with ZipFile(download.value.path()) as doc:
            xml = doc.read('word/document.xml').decode()
            self.assertIn('Тест 1: Причина 1', xml)
            self.assertIn('Тест 2: Изменённая причина', xml)
            self.assertNotIn('Причина 2', xml)
        memo.get_by_text('Закрыть').click()
        expect(editor.get_by_role('link', name='Докладная.docx')).to_be_visible()
        editor.get_by_label('Закрыть').click()

    def check_control_hints(self, page, data):
        sample = snapshot()
        lessons = sample['allLessons'][:8]
        sample['allGraphs'][2]['label'] = 'КР'
        sample['allGraphs'][4]['label'] = 'ИК/Р'
        for lesson in lessons[:4]:
            lesson['fields']['puncts'] = [{'title': 'Становимся по рассадке', 'checked': True}]
        lessons[2]['fields']['puncts'] = [{'title': title, 'checked': True} for title in (
            'Становимся по рассадке', 'Достаем нужное', 'Садимся', 'Отмечаем присутствие',
            'Получаем предыдущее д/з', 'Проверяем д/з', 'Записываем дату и тему', 'Напомнить о тетрадях', 'Момент информации', 'Проводим занятие',
            'Подводим итоги', 'Выставляем оценки', 'Проверка парт')]
        lessons[2]['fields']['homework'] = 'Задача 1'
        lessons[4]['fields']['theme_fact'] = 'Урок отменён'
        for day, lesson in enumerate(lessons[5:], 1):
            lesson['fields'].update(quarter=2, date=f'2026-11-{day:02}')
        lessons[5]['fields']['description'] = 'Карантин'
        data.update(allLessons=lessons, allGraphs=sample['allGraphs'])
        page.reload()
        editor = page.locator('#dialog-big')

        def check(day, *messages):
            page.get_by_role('button', name=day, exact=True).click()
            expect(editor).to_be_visible()
            expect(editor.locator('.lesson-warning')).to_have_count(len(messages))
            for message in messages:
                hint = editor.locator('.lesson-warning').filter(has_text=message)
                expect(hint.get_by_text(message, exact=True)).to_be_visible()
                expect(hint).to_have_css('font-weight', '400')
                expect(hint).to_have_css('font-size', '13px')
                expect(hint).to_have_css('background-color', 'rgb(229, 244, 255)' if message == AFTER_CONTROL
                                         else 'rgb(255, 242, 217)')
                expect(hint.locator('svg')).to_be_visible()
            if len(messages) == 2:
                self.assertEqual(len(set(editor.locator('.lesson-warning svg').evaluate_all(
                    'icons => icons.map(icon => icon.innerHTML)'))), 2)
            editor.get_by_label('Закрыть').click()

        for day in ('01.09', '02.09', '04.09'):
            page.get_by_role('button', name=day, exact=True).click()
            editor.get_by_label('Режим обучения').click()
            expect(editor.get_by_text('Тетради и пеналы, телефоны убираем' if day == '01.09' else
                                      'Только ручки, все остальное убираем, а портфели закрываем',
                                      exact=True)).to_be_visible()
            editor.get_by_text('← К редактору').click()
            editor.get_by_label('Закрыть').click()

        for width in (320, 1440):
            page.set_viewport_size({'width': width, 'height': 640})
            page.get_by_role('button', name='03.09', exact=True).click()
            editor.get_by_label('Режим обучения').click()
            expect(editor.get_by_role('progressbar')).to_have_attribute('aria-valuenow', '12')
            expect(editor.get_by_role('checkbox', name='Проверяем д/з', exact=True)).to_be_checked()
            expect(editor.get_by_role('checkbox', name='Проверяем сданные работы', exact=True)).to_be_checked()
            expect(editor.get_by_text('Проверяем парты', exact=True)).to_have_count(1)
            expect(editor.get_by_role('checkbox', name='Получаем д/з', exact=True)).to_have_count(0)
            expect(editor.get_by_role('button', name='Задаем д/з', exact=True)).to_have_count(1)
            expect(editor.get_by_placeholder('Домашнее задание')).to_be_in_viewport(ratio=0.95)
            expect(editor.get_by_role('group', name='Файлы домашнего задания')).to_be_in_viewport()
            self.assertGreater(editor.locator('.orbit-map').evaluate('el => el.scrollTop'), 0)
            self.assertEqual(page.evaluate('window.scrollY'), 0)
            editor.get_by_text('← К редактору').click()
            editor.get_by_label('Закрыть').click()

        check('01.09', BEFORE_CONTROL)
        check('03.09', BEFORE_CONTROL, AFTER_CONTROL)
        check('05.09')
        for _ in range(2):
            page.get_by_role('button', name='2 четверть', exact=True).click()
            check('01.11')
            check('02.11', AFTER_CONTROL)
            check('03.11')
            page.get_by_role('button', name='1 четверть', exact=True).click()
            check('05.09')

    def test_table(self):
        data = snapshot()
        data['allGraphs'][39]['label'] = 'К/Р'
        data['allGraphs'][40]['label'] = 'ИК/Р'
        data['allLessons'][-1]['fields'].update(description='', theme='', theme_fact='', homework='')
        data['allGraphs'][37]['scores'] = {4: {'score': '+', 'note': ''}}
        data['allGraphs'][39]['scores'] = {i + 3: {'score': str(i), 'note': ''} for i in range(1, 6)}
        data['allGraphs'][38]['scores'] = {i + 4: {'score': mark, 'note': ''}
                                          for i, mark in enumerate(['Б', 'Н', 'П', 'О', '-'])}
        data['allLessons'][0]['fields'].update(
            theme_fact='Тема', theme='', description='', homework='',
            puncts=[{'title': title, 'checked': True} for title in ('Становимся по рассадке', 'Отмечаем присутствие', 'Задаём домашнее задание')],
        )
        data['allGraphs'][1]['scores'] = {2: {'score': '+2', 'note': ''}, 3: {'score': '-1', 'note': ''}}
        data['allGraphs'][1]['scores'].update({pk: {'score': '+2', 'note': ''} for pk in range(4, 16)})
        expected_points = ['+2', '-1'] + ['+2'] * 12
        errors, writes = [], []
        homework_only = False

        remarks = {}
        columns = {'ОТВ': 101, 'П/Р': 102, 'Р/Т': 103, 'Д/Р': 104}

        def intercept(route):
            request = route.request
            if request.url in (ORIGIN + '/interface/create_lesson_graph', ORIGIN + '/interface/delete_lesson_graph'):
                label = request.post_data_json['graph_label']
                pk = columns[label]
                result = dict(pk=pk, fields=dict(label=label, scores={}, weight=1, files_pk=[]))
                return route.fulfill(json={'ok': True, 'result': pk if 'delete_' in request.url else result})
            if request.url == ORIGIN + '/interface/delete_lesson_file':
                self.assertEqual(request.post_data_json, {'file_pk': 74, 'lesson_pk': 1})
                return route.fulfill(json={'ok': True, 'result': None})
            if request.url == ORIGIN + '/interface/upload_lesson_files':
                if b'extra-material' in request.post_data_buffer:
                    return route.fulfill(json={'ok': True, 'result': [
                        {'pk': 80 + i, 'fields': {'file': f'extra-{i}.pdf'}} for i in range(12)]})
                if b'lesson-material' in request.post_data_buffer:
                    return route.fulfill(json={'ok': True, 'result': [{'pk': 74, 'fields': {'file': 'lesson.pdf'}}]})
                self.assertIn(b'word/document.xml', request.post_data_buffer)
                return route.fulfill(json={'ok': True, 'result': [{'pk': 73, 'fields': {'file': 'Докладная.docx'}}]})
            if request.url == ORIGIN + '/interface/upload_homework_files':
                return route.fulfill(json={'ok': True, 'result': [{'pk': 71, 'fields': {'file': 'task.pdf'}}]})
            if request.url == ORIGIN + '/interface/delete_homework_file':
                self.assertEqual(request.post_data_json['file_pk'], 71)
                return route.fulfill(json={'ok': True, 'result': None})
            if request.url == ORIGIN + '/interface/memo_profile':
                return route.fulfill(json={'ok': True, 'result': dict(teacher='Тестовый Учитель', school='Школа',
                                                                      director='Директор', signature='Подпись')})
            if request.url == ORIGIN + '/interface/change_penalty':
                params = request.post_data_json
                pk = params['student_pk']
                entry = remarks.setdefault(pk, dict(pk=pk, student_id=pk, cancelled=False, note='', in_memo=False))
                if params['action'] in ('memo', 'note'):
                    entry['in_memo' if params['action'] == 'memo' else 'note'] = params['value']
                return route.fulfill(json={'ok': True, 'result': entry})
            if request.url == ORIGIN + '/interface/graph_analysis':
                return route.fulfill(json={'ok': True, 'result': dict(included=False, topics=[], selected=[])})
            if request.url in (ORIGIN + '/interface/update_lesson_description', ORIGIN + '/interface/update_graph_label'):
                return route.fulfill(json={'ok': True, 'result': None})
            if request.url in (ORIGIN + '/login/', ORIGIN + '/logout/', ORIGIN + '/interface/memo_docx'):
                return route.continue_()
            if request.url == ORIGIN + '/interface/dnevnik':
                action = request.post_data_json['action']
                if action == 'apply':
                    self.assertEqual(request.post_data_json['tasks'], [
                        dict(lesson=1, group=1, subject=1, date='2026-09-01', token='example')])
                    return route.fulfill(json={'ok': True, 'result': {
                        'changes': [], 'lessons': [], 'removed': [],
                        'tasks': {'1': {'homework': 'Решить', 'files': {'72': 'example.pdf'}}}}})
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
                if homework_only:
                    result['tables'][0]['lessons'] = [dict(date='2026-09-01', label='', rows=[],
                        assignment=dict(token='example', text='Решить', names=['example.pdf']))]
                return route.fulfill(json={'ok': True, 'result': result if action == 'sync' else {}})
            if request.method == 'GET':
                if request.url == ORIGIN + '/mediafiles/lesson.pdf':
                    return route.fulfill(body=b'lesson-material', content_type='application/pdf',
                                         headers={'Content-Disposition': 'attachment; filename=lesson.pdf'})
                if request.url == ORIGIN + '/mediafiles/example.pdf':
                    return route.fulfill(body=b'%PDF-test', content_type='application/pdf',
                                         headers={'Content-Disposition': 'attachment; filename=example.pdf'})
                if request.url == ORIGIN + '/interface/get_catalog':
                    return route.fulfill(json={'ok': True, 'result': {
                        key: data[key] for key in ('allSubjects', 'allClasses', 'allStudents')}})
                if request.url == ORIGIN + '/interface/get_journal':
                    return route.fulfill(json={'ok': True, 'result': data})
                if request.url in (ORIGIN + '/', ORIGIN + '/favicon.png') or request.url.startswith(ORIGIN + '/static/'):
                    return route.continue_()
            if request.method == 'POST' and request.url in (
                ORIGIN + '/interface/update_lesson_date', ORIGIN + '/interface/delete_lesson',
            ):
                writes.append(request.post_data_json)
                return route.fulfill(json={'ok': True, 'result': None})
            if request.method == 'POST' and request.url == ORIGIN + '/interface/update_score_score':
                writes.append(request.post_data_json)
                score = {'pk': 1, 'fields': {'student_pk': 1, 'score': writes[-1]['value'], 'note': ''}}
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
            expect(page.locator('.window-title .brand')).to_have_text('Журнал')
            self.assertNotRegex(page.locator('#navigation > .window-title').inner_text(), r'\d{4}')
            self.assertTrue(table.evaluate("""table => {
                const controls = [...table.querySelectorAll('.table-lesson[data-control]')]
                return controls.every(col => {
                    const edge = getComputedStyle(col, '::after')
                    const cells = [...col.querySelectorAll('[data-control-column] .table-score-wrapper')]
                    return edge.borderImageSource === 'none' && cells.length === 50 &&
                        cells.every(cell => getComputedStyle(cell).backgroundImage.includes('linear-gradient')) &&
                        (col.matches('.today') ? edge.borderWidth === '2px' : edge.content === 'none')
                }) && getComputedStyle(controls[0].firstElementChild).backgroundColor !==
                    getComputedStyle(controls[1].firstElementChild).backgroundColor
            }"""))
            expect(table.locator('.table-graph:not([data-control-column]) .table-score-wrapper').first).to_have_css(
                'background-image', 'none')
            expect(table.locator('[data-control-column] .table-score[value=""]').first).to_have_css(
                'background-color', 'rgba(0, 0, 0, 0)')
            def check_contrast(items, count):
                colors = items.evaluate_all(r"""items => items.map(el => {
                    const luminance = color => color.match(/\d+/g).slice(0, 3).map(n => n / 255)
                        .map(n => n <= .04045 ? n / 12.92 : ((n + .055) / 1.055) ** 2.4)
                        .reduce((sum, n, i) => sum + n * [.2126, .7152, .0722][i], 0)
                    const {color, backgroundColor} = getComputedStyle(el)
                    const a = luminance(color), b = luminance(backgroundColor)
                    return [backgroundColor, (Math.max(a,b) + .05) / (Math.min(a,b) + .05)]
                })""")
                self.assertEqual(len(set(bg for bg, ratio in colors)), count)
                self.assertGreaterEqual(min(ratio for bg, ratio in colors), 4.5)

            def check_grades(items):
                palette = {'2': 'rgb(255, 96, 61)', '3': 'rgb(255, 202, 8)',
                           '4': 'rgb(113, 202, 34)', '5': 'rgb(0, 0, 128)'}
                grades = items.evaluate_all("""els => els.map(el => {
                    const {color, backgroundColor, textShadow} = getComputedStyle(el)
                    return [el.value, color, backgroundColor, textShadow]
                })""")
                self.assertEqual({value for value, *_ in grades}, set('12345'))
                for value, color, bg, shadow in grades:
                    self.assertEqual(bg, palette['2' if value == '1' else value])
                    self.assertEqual(color, 'rgb(255, 255, 255)' if value in ('2', '5') else 'rgb(0, 0, 0)')
                    self.assertEqual(shadow, 'none')

            def check_marks(items):
                colors = items.evaluate_all('els => els.map(el => [el.value, getComputedStyle(el).color])')
                self.assertIn(('Н', 'rgb(255, 96, 61)'), [tuple(pair) for pair in colors])
                for value, color in colors:
                    self.assertEqual(color, 'rgb(255, 96, 61)' if value in ('Н', '-') else blue)

            check_grades(table.locator('[data-control] .table-score:is(.red,.yellow,.green,.blue)'))
            means = table.locator('.mean > span:is(.red,.yellow,.green,.blue)')
            expect(means).to_have_count(5)
            expect(table.locator('.mean > span.yellow')).to_have_css('background-color', 'rgb(255, 202, 8)')
            for mean in means.all():
                dark = mean.get_attribute('class') in ('yellow', 'green')
                expect(mean).to_have_css('color', 'rgb(0, 0, 0)' if dark else 'rgb(255, 255, 255)')
                expect(mean).to_have_css('text-shadow', 'none')
            check_contrast(table.locator('.table-scores').first.locator('.table-score:is(.blue,.yellow)'), 2)
            blue = table.locator('.table-score.blue').first.evaluate('el => getComputedStyle(el).backgroundColor')
            self.assertEqual(blue, 'rgb(0, 0, 128)')
            marks = table.locator('.table-score:is(.reason,.no-reason,.late)')
            expect(marks).to_have_count(5)
            check_marks(marks)
            expect(table.locator('.table-score[value="+"]')).to_have_css('color', blue)
            self.assertTrue(table.locator('.students-heading').evaluate("""header => {
                const range = document.createRange()
                range.selectNodeContents(header.querySelector('span').nextSibling)
                const gap = header.querySelector('.catalog-add').getBoundingClientRect().left -
                    range.getBoundingClientRect().right
                return gap > 0 && gap <= 10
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
                self.assertTrue(table.evaluate('el => el.clientHeight > 100 && el.getBoundingClientRect().bottom <= innerHeight'),
                                (width, height, table.evaluate('el => el.clientHeight')))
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
            check_grades(page.locator('.score-keys').first.locator('button'))
            check_marks(page.locator('.score-keys').last.locator('button'))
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
            page.locator('.peppa-button').click()
            portrait = page.locator('aside.win98 canvas')
            expect(portrait).to_be_visible()
            portrait.click(position={'x': 2, 'y': 2})
            expect(portrait).to_have_attribute('aria-pressed', 'false')
            cell.focus()
            portrait.click()
            expect(cell).to_be_focused()
            expect(portrait).to_have_attribute('aria-pressed', 'true')
            page.evaluate('''() => {
                window.sounds = []
                document.addEventListener('playing', ({target}) => {
                    sounds.push([target.src.split('/').pop(), target.muted, target.volume,
                                 Array.from(document.querySelectorAll('audio')).filter(a => !a.paused).length])
                }, true)
            }''')
            for index, grade in enumerate('2345', 1):
                cell.fill(grade)
                cell.press('Enter')
                expect(table.locator('.mean').first).to_have_text(grade + ',00')
                page.wait_for_function('n => sounds.length >= n', arg=index, timeout=4000)
                self.assertEqual(page.evaluate('sounds.at(-1)'), [f'peppa-{grade}.wav', False, 0.28, 1])
                expect(portrait).to_be_visible()
                expect(portrait).to_have_attribute('aria-pressed', 'true')
            portrait.tap()
            expect(portrait).to_have_attribute('aria-pressed', 'false')
            portrait.click()
            expect(portrait).to_have_attribute('aria-pressed', 'true')
            page.get_by_label('Закрыть Пеппу').click()
            page.locator('.peppa-button').click()
            expect(portrait).to_have_attribute('aria-pressed', 'false')
            page.emulate_media(reduced_motion='reduce')
            expect(portrait).to_have_attribute('aria-disabled', 'true')
            page.emulate_media(reduced_motion='no-preference')
            expect(portrait).to_have_attribute('aria-disabled', 'false')
            page.get_by_label('Закрыть Пеппу').click()
            expect(portrait).to_have_count(0)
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
            self.assertEqual(writes, [{'lesson_pk': 1, 'graph_pk': 1, 'student_pk': 1, 'value': grade}
                                      for grade in '2345'])
            self.check_editor(page, table)
            homework_only = True
            page.locator('.diary-sync').click()
            expect(page.get_by_text('01.09 · Решить · example.pdf')).to_be_visible()
            page.get_by_text('Подтвердить', exact=True).click()
            expect(page.locator('.diary-review')).to_have_count(0)
            table.evaluate('el => el.scrollTo(0, 0)')
            page.locator('.table-lesson_date').first.click()
            expect(page.get_by_placeholder('Домашнее задание')).to_have_value('Решить')
            files = page.get_by_role('group', name='Файлы домашнего задания')
            link = files.get_by_role('link', name='example.pdf')
            expect(link).to_have_attribute('href', '/mediafiles/example.pdf')
            with page.expect_download() as downloaded:
                link.click()
            self.assertEqual(downloaded.value.path().read_bytes(), b'%PDF-test')
            expect(page.locator('#dialog-big')).to_have_css('background-image', 'none')
            expect(page.locator('.task-add')).to_have_css('background-image', 'none')
            page.locator('.learn-toggle').click()
            expect(page.locator('#orbit-title')).to_contain_text('Юниверс')
            expect(table.locator('.table-lesson')).to_have_count(1)
            expect(page.locator('.orbit-map')).to_be_in_viewport()
            page.set_viewport_size({'width': 1440, 'height': 820})
            portrait = page.locator('.orbit-portrait canvas')
            expect(portrait).to_be_visible()
            expect(page.locator('canvas')).to_have_count(1)
            materials = page.locator('.orbit-files')
            expect(materials.get_by_role('link', name='example.pdf')).to_have_count(0)
            materials.get_by_label('Прикрепить файл').set_input_files(
                {'name': 'lesson.pdf', 'mimeType': 'application/pdf', 'buffer': b'lesson-material'})
            with page.expect_download() as download:
                materials.get_by_role('link', name='lesson.pdf').click()
            self.assertEqual(download.value.path().read_bytes(), b'lesson-material')
            short_height = materials.bounding_box()['height']
            materials.get_by_label('Прикрепить файл').set_input_files([
                {'name': f'extra-{i}.pdf', 'mimeType': 'application/pdf', 'buffer': b'extra-material'}
                for i in range(12)])
            expect(materials.get_by_role('link')).to_have_count(13)
            self.assertGreater(materials.bounding_box()['height'], short_height)
            panels = page.locator('.orbit-side > *')
            expect(page.locator('#app')).to_have_css('background-color', 'rgb(255, 255, 255)')
            expect(page.locator('.orbit-map')).to_have_css('box-shadow', 'none')
            for width, height in ((1440, 820), (1024, 600)):
                page.set_viewport_size({'width': width, 'height': height})
                boxes = panels.evaluate_all('els => els.map(el => el.getBoundingClientRect().toJSON())')
                self.assertEqual(len(boxes), 3)
                for box in boxes:
                    self.assertGreater(box['height'], 60)
                    self.assertLessEqual(box['bottom'], height)
                    self.assertLessEqual(box['right'], width)
                route = page.locator('.orbit-stop').first.bounding_box()
                self.assertGreaterEqual(min(box['left'] for box in boxes), route['x'] + route['width'],
                                        (width, route, page.locator('.orbit-map').evaluate(
                                            'el => [el.clientWidth, el.offsetWidth, getComputedStyle(el).paddingRight]')))
                self.assertLessEqual(table.evaluate('el => el.getBoundingClientRect().right'), route['x'])
                scroll_edge = page.locator('.orbit-map').evaluate('el => el.getBoundingClientRect().left + el.clientWidth')
                self.assertLessEqual(max(box['right'] for box in boxes) + 8, scroll_edge)
                for first, second in zip(boxes, boxes[1:]):
                    self.assertLess(first['bottom'], second['top'])
            sheet = page.locator('.sheet')
            points = page.locator('.orbit-points')
            def check_pair():
                expect(points).to_be_in_viewport(ratio=1)
                self.assertLess(sheet.evaluate('el => el.getBoundingClientRect().bottom'), points.bounding_box()['y'])
                expect(points.locator('.points-total')).to_have_text(expected_points)
                names = points.locator('.points-list .points-row > span:first-child')
                expect(names.first).to_have_css('font-size', table.locator('.table-student_fullname').first.evaluate(
                    'el => getComputedStyle(el).fontSize'))
                scroll = points.locator('.lesson-yokes')
                scroll.evaluate('el => el.scrollTop = el.scrollHeight')
                self.assertGreater(scroll.evaluate('el => el.scrollTop'), 0)
                expect(names.last).to_be_in_viewport()
                expect(scroll.locator(':scope > .points-row')).to_be_in_viewport()
            check_pair()
            page.set_viewport_size({'width': 1440, 'height': 820})
            page.get_by_role('button', name='Графы журнала').click()
            initial = sheet.bounding_box()['width']
            for count, label in enumerate(columns, 2):
                page.locator('.orbit-detail').get_by_role('button', name=label, exact=True).click()
                expect(table.locator('.table-graph')).to_have_count(count)
                self.assertGreater(sheet.bounding_box()['width'], initial + 35 * (count - 1))
                self.assertEqual(table.evaluate('el => el.scrollWidth - el.clientWidth'), 0)
                check_pair()
            page.set_viewport_size({'width': 320, 'height': 640})
            page.locator('.orbit-tabs').get_by_text('Журнал').click()
            check_pair()
            table.evaluate('el => el.scrollLeft = el.scrollWidth')
            self.assertGreater(table.evaluate('el => el.scrollLeft'), 0)
            expect(table.locator('.table-graph_label').last).to_be_in_viewport()
            self.assertGreaterEqual(table.locator('.table-lesson_date span').bounding_box()['x'],
                                    table.locator('#table_students').evaluate('el => el.getBoundingClientRect().right'))
            page.locator('.orbit-tabs').get_by_text('Карта').click()
            page.set_viewport_size({'width': 1024, 'height': 600})
            for count, label in enumerate(reversed(columns)):
                page.locator('.orbit-detail').get_by_role('button', name=label, exact=True).click()
                expect(table.locator('.table-graph')).to_have_count(len(columns) - count)
            self.assertEqual(sheet.bounding_box()['width'], initial)
            check_pair()
            portrait.click()
            expect(portrait).to_have_attribute('aria-pressed', 'true')
            cell.fill('4')
            cell.press('Enter')
            expect(cell).to_have_value('4')
            expect(portrait).to_have_attribute('aria-pressed', 'true')
            page.get_by_role('button', name='Задаем д/з').click()
            expect(page.get_by_placeholder('Домашнее задание')).to_have_value('Решить')
            expect(link).to_be_visible()
            self.assertEqual(boxes, panels.evaluate_all('els => els.map(el => el.getBoundingClientRect().toJSON())'))
            expect(files.get_by_role('link')).to_have_count(1)
            page.set_viewport_size({'width': 320, 'height': 640})
            tabs = page.locator('.orbit-tabs')
            tabs.get_by_text('Журнал').click()
            self.assertLessEqual(portrait.evaluate('el => el.getBoundingClientRect().bottom'),
                                 table.evaluate('el => el.getBoundingClientRect().top'))
            expect(cell).to_be_in_viewport()
            header = page.locator('.lesson-yokes > .points-row')
            self.assertLess(header.evaluate('el => el.clientHeight'), 36)
            expect(page.locator('.points-total')).to_have_text(expected_points)
            check_contrast(page.locator('.points-total'), 2)
            tabs.get_by_text('Файлы').click()
            scroll = materials.locator('.report-scroll')
            scroll.evaluate('el => el.scrollTop = el.scrollHeight')
            expect(materials.get_by_role('link', name='extra-11.pdf')).to_be_in_viewport()
            expect(materials.get_by_label('Прикрепить файл')).to_be_in_viewport()
            scroll.evaluate('el => el.scrollTop = 0')
            expect(materials.get_by_role('link', name='lesson.pdf')).to_be_in_viewport()
            materials.get_by_label('Удалить файл lesson.pdf').click()
            expect(materials.get_by_role('link', name='lesson.pdf')).to_have_count(0)
            tabs.get_by_text('Замечания').click()
            expect(page.get_by_label('Ученик №1')).to_be_in_viewport()
            tabs.get_by_text('Карта').click()
            expect(page.locator('.orbit-map')).to_be_in_viewport()
            expect(link).to_be_visible()
            page.get_by_label('Закрыть Пеппу').click()
            expect(portrait).to_have_count(0)
            page.locator('.peppa-button').click()
            expect(portrait).to_be_visible()
            progress = page.locator('.lesson-track > span')
            expect(progress).to_be_visible()
            self.assertIn('linear-gradient', progress.evaluate('el => getComputedStyle(el).backgroundImage'))
            page.locator('.learn-toggle').click()
            for width in (320, 1440):
                page.set_viewport_size({'width': width, 'height': 640})
                page.get_by_label('Дата занятия', exact=True).click()
                calendar = page.locator('.calendar98')
                expect(calendar).to_be_in_viewport(ratio=1)
                expect(calendar.get_by_label('01.09.2026')).to_be_focused()
                page.keyboard.press('ArrowRight')
                expect(calendar.get_by_label('02.09.2026')).to_be_focused()
                calendar.get_by_label('Следующий месяц').click()
                expect(calendar.get_by_label('Месяц', exact=True)).to_have_value('9')
                page.keyboard.press('Escape')
                expect(calendar).not_to_be_attached()
                page.get_by_label('Удалить занятие').click()
                confirm = page.locator('.confirm98')
                expect(confirm).to_be_in_viewport(ratio=1)
                expect(confirm.get_by_text('Отмена')).to_be_focused()
                confirm.get_by_text('Отмена').click()
                expect(confirm).not_to_be_attached()
                self.assertEqual(len(writes), 5)
            page.get_by_label('Дата занятия', exact=True).click()
            page.locator('.calendar98').get_by_label('Следующий месяц').click()
            page.locator('.calendar98').get_by_label('11.10.2026').click()
            expect(page.locator('.input-date')).to_contain_text('11.10.2026')
            self.assertEqual(writes[-1], {'lesson_pk': 1, 'value': '2026-10-11'})
            page.get_by_label('Удалить занятие').click()
            page.locator('.confirm98').get_by_text('Удалить', exact=True).click()
            expect(page.locator('#dialog-big')).not_to_be_attached()
            self.assertEqual(writes[-1], {'lesson_pk': 1, 'pk': 1})
            data['allLessons'][-1]['fields']['theme_fact'] = 'Карантин'
            page.reload()
            expect(table.locator('.table-student')).to_have_count(50)
            expect(table.locator('[data-wait]')).to_have_count(0)
            self.check_control_hints(page, data)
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

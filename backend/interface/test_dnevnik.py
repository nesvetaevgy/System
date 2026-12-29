from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from uuid import uuid4

from django.test import SimpleTestCase
from playwright.async_api import async_playwright

from .dnevnik import DiaryError, Reader, dispatch, journal_url, scan

from .test_support import SignedInJournal


class BrowserEndpointTests(SignedInJournal, SimpleTestCase):
    def post(self, action, **headers):
        return self.client.post('/interface/dnevnik', {'action': action}, content_type='application/json',
                                HTTP_X_DIARY_SESSION=str(uuid4()), **headers)

    @patch('interface.dnevnik.dispatch')
    def test_only_local_browser_can_connect(self, dispatch):
        self.assertEqual(self.post('open').status_code, 403)
        self.assertEqual(self.post('open', HTTP_ORIGIN='https://invalid.example').status_code, 403)
        self.assertEqual(self.post('open', HTTP_ORIGIN='http://127.0.0.1', HTTP_X_REAL_IP='192.0.2.1').status_code, 403)
        self.assertEqual(self.post('save', HTTP_ORIGIN='http://127.0.0.1').status_code, 400)
        dispatch.assert_not_called()
        dispatch.return_value = {}
        response = self.post('sync', HTTP_ORIGIN='http://127.0.0.1')
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response['Cache-Control'])

    def test_links_are_restricted(self):
        self.assertTrue(journal_url('https://schools.dnevnik.ru/marks.aspx?group=1'))
        self.assertFalse(journal_url('https://schools.dnevnik.ru.example.org/marks.aspx?group=1'))
        self.assertFalse(journal_url('https://schools.dnevnik.ru/marks.aspx?action=delete'))
        self.assertFalse(journal_url('https://login.dnevnik.ru/login'))

    def test_reconnect_keeps_window_but_discards_previous_results(self):
        reader = Reader('first')
        reader.state = {'status': 'ready', 'tables': [{}]}
        with patch('interface.dnevnik._reader', reader), patch.object(Reader, 'start') as start:
            with self.assertRaises(DiaryError):
                dispatch('second', 'sync')
            dispatch('first', 'close')
            self.assertFalse(reader.stopping.is_set())
            self.assertNotIn('tables', reader.state)
            self.assertEqual(dispatch('second', 'sync')['status'], 'busy')
            self.assertTrue(reader.requested.is_set())
            self.assertEqual(reader.owner, 'second')
            with self.assertRaises(DiaryError):
                dispatch('first', 'status')
            start.assert_not_called()


class JournalBrowserTests(IsolatedAsyncioTestCase):
    """Run the actual reader in a browser with all network requests intercepted."""

    async def asyncSetUp(self):
        playwright = await async_playwright().start()
        self.addAsyncCleanup(playwright.stop)
        browser = await playwright.chromium.launch(channel='chrome', headless=True)
        self.addAsyncCleanup(browser.close)
        self.context = await browser.new_context()
        self.pages = {}
        await self.context.route('**/*', lambda route: route.fulfill(
            content_type='text/html; charset=utf-8', body=self.pages.get(route.request.url, '')
        ))

    async def show(self, path, html):
        url = 'https://schools.dnevnik.ru/' + path
        self.pages[url] = html
        page = await self.context.new_page()
        await page.goto(url)

    async def test_homework_uses_authorized_page_and_skips_foreign_files(self):
        await self.context.route('**/files/task.pdf', lambda route: route.fulfill(
            content_type='application/pdf', body=b'%PDF-test'))
        await self.show('marks.aspx?group=4', '''
            <h1>7А · Алгебра</h1>
            <table><tr><th>Дата</th><th>Тема</th><th>Домашнее задание</th></tr>
            <tr><td>01.09.2026</td><td>Счёт</td><td>Задача
            <a href="/files/task.pdf">task.pdf</a>
            <a href="https://invalid.example/files/bad.pdf">bad.pdf</a></td></tr></table>''')
        result = await scan(self.context, lambda _: None)
        lesson = result['tables'][0]['lessons'][0]
        self.assertEqual(lesson['task'], 'Задача')
        self.assertEqual([item['name'] for item in lesson['files']], ['task.pdf'])
        self.assertTrue(result['warnings'])

    async def test_homework_controls_are_not_assignments(self):
        label = '+ ДЗ к след. \u2068уроку\u2069'
        await self.show('marks.aspx?group=4', f'''
            <h1>7А · Алгебра</h1>
            <table><tr><th>Дата</th><th>Тема</th><th>Домашнее задание</th></tr>
            <tr><td>01.09.2026</td><td>Счёт</td><td><button>{label}</button>
            <a href="/v2/r/test/homework?work=1">Решить 2 + 3</a><button>Изменить</button></td></tr>
            <tr><td>02.09.2026</td><td>Тема</td><td><div><span>+</span> ДЗ к след.&nbsp;
            <bdi>\u200eуроку\u200f</bdi></div><button>Добавить</button></td></tr>
            <tr><td>03.09.2026</td><td>Тема</td><td>Объяснить «{label}»<br>Пример C++</td></tr></table>''')
        report = await scan(self.context, lambda _: None)
        first, empty, quoted = report['tables'][0]['lessons']
        self.assertEqual(first['task'], 'Решить 2 + 3')
        self.assertNotIn('task', empty)
        self.assertTrue(empty['emptyHomework'])
        self.assertEqual(quoted['task'], 'Объяснить «+ ДЗ к след. уроку»\nПример C++')
        self.assertFalse(report['warnings'])

    async def test_plan_cdn_without_cors_and_homework_card(self):
        url = 'https://b4.csdnevnik.ru/' + 'a' * 32 + '.pdf?lesson_id=11&homework_id=12'
        requests = []

        async def respond(route):
            requests.append(route.request.url)
            await route.fulfill(content_type='application/pdf', body=b'%PDF-test')

        await self.show('journal', f'''
            <title>7 А, Алгебра</title>
            <table><tr><th>№</th><th>Дата</th><th>Тема урока</th>
            <th>Домашнее задание к следующему уроку</th></tr>
            <tr><td>1</td><td>01.09.2026</td><td>Счёт</td><td>Решить
            <a href="/v2/r/test/homework?school=1&work=12"><img></a>
            <a href="{url}">Пример <span>.pdf</span></a><a href="{url}">Пример.pdf</a>
            <div>+ ДЗ к след. \u2068уроку\u2069</div></td></tr>
            <tr><td>2</td><td>02.09.2026</td><td>Итог</td><td>+ ДЗ к след. уроку</td></tr></table>''')
        await self.context.route('**/*', respond)
        report = await scan(self.context, lambda _: None)
        first, second = report['tables'][0]['lessons']
        self.assertEqual(requests, [url])
        self.assertEqual(first['task'], 'Решить')
        self.assertEqual(first['files'], [{'name': 'Пример.pdf', 'data': 'JVBERi10ZXN0'}])
        self.assertNotIn('task', second)
        self.assertFalse(report['warnings'])
        self.assertEqual(len(self.context.pages), 1)

    async def test_home_opens_once_and_keeps_window_after_denial(self):
        page = await self.context.new_page()
        requests = []

        async def deny(route):
            requests.append(route.request.url)
            await route.fulfill(status=403, content_type='text/html', body='Denied')

        await page.route('**/*', deny)
        reader = Reader('test')
        await reader.open_home(page)
        self.assertEqual(requests, ['https://dnevnik.ru/'])
        self.assertFalse(page.is_closed())
        self.assertFalse(reader.requested.is_set())
        self.assertIn('HTTP 403', reader.state['message'])

    async def test_open_tabs_and_date_headers(self):
        await self.show('marks.aspx?group=1', '''
            <h1>Журнал 7 «А» · Алгебра 2026/27</h1>
            <table><tr><th rowspan="2">№</th><th rowspan="2">Фамилия и имя</th>
              <th colspan="2">Сентябрь</th><th rowspan="2">Средний балл</th></tr>
              <tr><th>01</th><th>03</th></tr>
              <tr><td>1</td><td>Тест Первый</td><td>5</td><td>н</td><td>5</td></tr>
              <tr><td>2</td><td>Тест Второй</td><td>4 / 5</td><td></td><td>4.5</td></tr>
            </table>''')
        await self.show('marks.aspx?group=2', '''
            <h1>8Б · История</h1><table><tr><th>Ученик</th><th>15.10.2026</th></tr>
            <tr><td>Тест Имя</td><td>3</td></tr></table>''')
        result = await scan(self.context, lambda _: None)
        first, second = result['tables']
        self.assertEqual((first['group'], second['group']), ('7А', '8Б'))
        self.assertEqual([col['date'] for col in first['lessons']], ['2026-09-01', '2026-09-03'])
        self.assertEqual(first['lessons'][0]['rows'][1]['marks'], ['4', '5'])
        self.assertEqual(first['lessons'][1]['rows'][0]['attendance'], 'н')
        self.assertEqual(second['lessons'][0]['date'], '2026-10-15')

    async def test_roster_includes_empty_cells_and_control_header_stays_on_first_date(self):
        await self.show('marks.aspx?group=7', '''
            <h1>7А · История</h1>
            <table><tr><th rowspan="2">ФИО</th><th colspan="2">ИКР</th></tr>
            <tr><th>01.09.2026</th><th>02.09.2026</th></tr>
            <tr><td>Тест Первый</td><td>Б и 5</td><td>Б4</td></tr>
            <tr><td>Тест Второй</td><td></td><td></td></tr></table>''')
        table = (await scan(self.context, lambda _: None))['tables'][0]
        self.assertEqual(table['roster'], ['Тест Первый', 'Тест Второй'])
        first, second = table['lessons']
        self.assertIn('ИКР', first['label'])
        self.assertNotIn('ИКР', second['label'])
        for column, grade in [(first, '5'), (second, '4')]:
            self.assertEqual(column['rows'][0]['marks'], [grade])
            self.assertEqual(column['rows'][0]['attendance'], '')

    async def test_topics_in_headers_and_dated_plans(self):
        await self.show('marks.aspx?group=1', '''
            <h1>7А · Алгебра</h1>
            <table><tr><th>ФИО</th><th title="Тема урока: + Ответ на вопрос">01.09.2026</th>
            <th data-topic="Дроби +">02.09.2026 · Р/У</th></tr>
            <tr><td>Тест Первый</td><td>5</td><td>4</td></tr></table>
            <table><tr><th>Дата урока</th><th>Тема занятия</th></tr>
            <tr><td>03.09.2026</td><td>Уравнения <button>+</button></td></tr>
            <tr><td>04.09.2026</td><td>a + b в C++</td></tr>
            <tr><td>05.09.2026</td><td>+</td></tr></table>''')
        marks, plan = (await scan(self.context, lambda _: None))['tables']
        self.assertEqual([row['theme'] for row in marks['lessons']], ['Ответ на вопрос', 'Дроби'])
        self.assertNotIn('Ответ', marks['lessons'][0]['label'])
        self.assertEqual([row['theme'] for row in plan['lessons']], ['Уравнения', 'a + b в C++'])

    async def test_math_heading_with_table_caption(self):
        await self.show('marks.aspx?group=6', '''
            <h1>Математика</h1><table><caption>6 «А»</caption>
            <tr><th>ФИО</th><th>15.10.2026 · Ответ</th></tr>
            <tr><td>Тест Имя</td><td>5</td></tr></table>''')
        table = (await scan(self.context, lambda _: None))['tables'][0]
        self.assertEqual(table['group'], '6А')
        self.assertIn('Математика', table['subject'])

    async def test_discovery_waits_for_delayed_journal(self):
        await self.show('list', '<a href="/marks.aspx?group=1">7А</a>')
        self.pages['https://schools.dnevnik.ru/marks.aspx?group=1'] = '''
            <table><tr><td>Загрузка</td></tr></table>
            <script>setTimeout(() => document.body.innerHTML = `<h1>7А</h1>
            <table><tr><th>ФИО</th><th>2026-10-15</th></tr>
            <tr><td>Тест Имя</td><td>4</td></tr></table>`, 750)</script>'''
        self.assertEqual(len((await scan(self.context, lambda _: None))['tables']), 1)
        self.assertEqual(len(self.context.pages), 1)

    async def test_distinct_work_types_on_one_date(self):
        await self.show('marks.aspx?group=3', '''
            <h1>Журнал 9В</h1>
            <table><tr><th rowspan="2">Ученик</th><th colspan="2">01.11.2026</th>
              <th>01.11.2026</th></tr>
              <tr><th>Ответ</th><th>Д/Р</th><th>К/Р</th></tr>
              <tr><td>Тест Имя</td><td>5</td><td>4</td><td>3</td></tr>
            </table>''')
        lessons = (await scan(self.context, lambda _: None))['tables'][0]['lessons']
        self.assertEqual([lesson['rows'][0]['marks'] for lesson in lessons], [['5'], ['4'], ['3']])

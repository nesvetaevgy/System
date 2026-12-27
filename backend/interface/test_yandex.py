from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from uuid import uuid4

from django.test import SimpleTestCase
from playwright.async_api import async_playwright

from .yandex import START, allowed, export_csv

from .test_support import SignedInJournal


class ExportTests(SignedInJournal, SimpleTestCase):
    def test_local_only(self):
        def request(**headers):
            return self.client.post('/interface/yandex_export', {'action': 'start'},
                                    content_type='application/json', HTTP_X_EXPORT_SESSION=str(uuid4()), **headers)

        with patch('interface.yandex.dispatch', return_value={'status': 'waiting'}) as dispatch:
            self.assertEqual(request().status_code, 403)
            self.assertEqual(request(HTTP_ORIGIN='https://invalid.example').status_code, 403)
            self.assertEqual(request(HTTP_ORIGIN='http://127.0.0.1', HTTP_X_REAL_IP='192.0.2.1').status_code, 403)
            response = request(HTTP_ORIGIN='http://127.0.0.1')
            self.assertEqual(response.status_code, 200)
            self.assertIn('no-store', response['Cache-Control'])
            dispatch.assert_called_once()

    def test_domains(self):
        self.assertTrue(allowed(START))
        self.assertFalse(allowed('https://passport.yandex.ru/'))
        self.assertFalse(allowed('https://education.yandex.ru/login'))
        self.assertFalse(allowed('https://education.yandex.ru.example.org/'))


class SyntheticBrowserTests(IsolatedAsyncioTestCase):
    async def test_export_only_and_reuse(self):
        async with async_playwright() as driver:
            browser = await driver.chromium.launch(channel='msedge', headless=True)
            async with browser:
                context = await browser.new_context(accept_downloads=True)
                await context.route('**/*', lambda route: route.fulfill(content_type='text/html', body="""
                    <meta charset="utf-8">
                    <button onclick="window.changed=true">Изменить</button>
                    <a download="test.csv" href="data:text/csv;charset=utf-8,a%2Cb">Скачать CSV</a>
                """))
                page = await context.new_page()
                await page.goto('https://example.org/')
                self.assertIsNone(await export_csv(context))
                await page.goto(START)
                for _ in range(2):
                    self.assertEqual(await export_csv(context),
                                     {'status': 'ready', 'name': 'test.csv', 'text': 'a,b'})
                self.assertIsNone(await page.evaluate('window.changed'))
                await page.evaluate('document.body.append(document.querySelector("a").cloneNode(true))')
                self.assertEqual((await export_csv(context))['status'], 'error')
                await context.close()

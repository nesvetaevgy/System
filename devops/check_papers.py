"""End-to-end test. Always create a fresh container and synthetic journal."""
import secrets
import subprocess
import tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from paper_demo import NAME, ORIGIN, launch

def check(password):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome')
        page = browser.new_page(**pw.devices['Pixel 7'], service_workers='block')
        page.route('**/*', lambda r: r.continue_() if r.request.url.startswith(ORIGIN + '/') else r.abort())
        page.set_default_timeout(7000)
        page.on('pageerror', lambda e: print('js', str(e)[:120]))
        page.goto(ORIGIN)
        page.locator('#password').fill(password)
        page.locator('button[type=submit]').click()
        page.locator('.table-lesson_date').first.click()
        page.get_by_label('Режим обучения').click()
        page.get_by_text('Проверить работы', exact=True).click()
        dlg = page.locator('dialog.papers')
        expect(dlg.get_by_text('Начать')).to_be_visible()
        expect(dlg.get_by_text('Сопряжение телефона')).to_have_count(0)
        expect(dlg.get_by_text('Не подключён', exact=False)).to_have_count(0)
        from PIL import Image, ImageDraw, ImageFont
        from io import BytesIO
        from zipfile import ZipFile

        def click(label):
            dlg.get_by_role('button', name=label, exact=True).click()

        def upload(text, turn=0):
            photo = Image.new('RGB', (1100, 1450), '#272727')
            draw = ImageDraw.Draw(photo)
            draw.rectangle((65, 65, 1035, 1385), fill='#ededed')
            draw.multiline_text((120, 140), text, font=ImageFont.truetype('arial.ttf', 62), fill='black', spacing=60)
            data = BytesIO()
            photo.rotate(turn, expand=True).save(data, format='JPEG', quality=95)
            dlg.locator('input[capture]').set_input_files(dict(name='test.jpg', mimeType='image/jpeg', buffer=data.getvalue()))

        def enter():
            page.locator('.table-lesson_date').first.click()
            page.get_by_label('Режим обучения').click()
            page.get_by_text('Проверить работы', exact=True).click()

        def select(name):
            dlg.locator('select').select_option(label=name)

        def checkline(text):
            expect(dlg.get_by_text('Подтвердить текст')).to_be_visible(timeout=35000)
            dlg.locator('textarea').first.fill(text)
            click('Подтвердить текст')
            expect(dlg.get_by_text('Подтвердить текст')).to_have_count(1)
            expect(dlg.locator('summary').last).to_contain_text('Проверен')
        if dlg.get_by_text('Удалить снимки и сбросить сессию').count():
            raise RuntimeError('Expected an empty pilot')
        for attempt in range(2):
            if attempt:
                click('Завершить')
                page.get_by_text('Проверить работы', exact=True).click()
            with page.expect_file_chooser() as picker:
                click('Начать')
            assert picker.value.element.get_attribute('capture') == 'environment'
            expect(dlg.get_by_text('Идентификатор ученика')).to_be_visible()
            expect(dlg.get_by_text('Загрузить фото')).to_be_visible()
        assert 'Отсутствует' not in dlg.inner_text()
        upload('Пример Тест')
        expect(dlg.locator('select')).to_have_value('1', timeout=15000)
        click('Подтвердить ученика')
        expect(dlg.get_by_text('Снять страницу')).to_be_visible()
        doc = 'Mathematics Test\n1. 123\n2. 45\n3. 60\n4. 408\n5. 567'
        upload(doc, 90)
        expect(dlg.locator('.paper-sheet')).to_have_count(1)
        upload(doc, 90)
        expect(dlg.get_by_role('status')).to_contain_text('уже загружен')
        page.context.set_offline(True)
        click('Обновить')
        expect(dlg.get_by_role('status')).to_contain_text('Связь потеряна')
        page.context.set_offline(False)
        page.reload()
        enter()
        expect(dlg.locator('.paper-sheet')).to_have_count(1)
        expect(dlg.get_by_text('Границы и поворот')).to_be_visible(timeout=35000)
        click('Границы и поворот')
        click('Применить границы')
        expect(dlg.get_by_text('Применить границы')).to_have_count(0)
        checkline('1. 123\n2. 45\nПример Тест')
        upload(doc + '7', 180)
        expect(dlg.locator('.paper-sheet')).to_have_count(2)
        expect(dlg.locator('.paper-sheet').last.get_by_text('Подтвердить текст')).to_be_visible(timeout=35000)
        dlg.locator('.paper-sheet').last.locator('textarea').fill('3. 7')
        dlg.locator('.paper-sheet').last.get_by_text('Подтвердить текст').click()
        expect(dlg.locator('summary').last).to_contain_text('Проверен')
        click('Следующий ученик')
        select('Участник Тест')
        click('Подтвердить ученика')
        expect(dlg.get_by_text('Снять страницу')).to_be_visible()
        upload(doc + '9')
        checkline('1. 6/8')
        click('Следующий ученик')
        select('Пропуск Тест')
        click('Пропустить')
        expect(dlg.get_by_text('Пропущены · Пропуск Тест')).to_be_visible()
        dlg.get_by_label('Ключи, критерии и шкала без ФИО').fill('1. 123')
        click('Сформировать архив')
        expect(dlg.locator('a')).to_be_visible(timeout=18000)
        assert dlg.evaluate('e=>e.scrollWidth<=e.clientWidth')
        with page.expect_download() as down:
            dlg.locator('a').click()
        with ZipFile(down.value.path()) as z:
            assert len(z.namelist()) == 6
            assert sum((z.read(n).startswith(b'%PDF') for n in z.namelist())) == 2
            assert any((len(__import__('json').loads(z.read(n))['pages']) == 2 for n in z.namelist() if '/' in n and n.endswith('.json')))
            assert 'Пример' in z.read('Список.json').decode()
        dlg.get_by_label('Проверил ответы и критерии', exact=False).check()
        with page.expect_download() as down:
            click('Скачать ответы и ключи')
        with ZipFile(down.value.path()) as z:
            assert len(z.namelist()) == 3 and (not any(('Пример' in z.read(n).decode() for n in z.namelist())))
        print('Paper pilot OK')
        page = browser.new_page(viewport={'width': 1280, 'height': 820}, service_workers='block')
        page.route('**/*', lambda r: r.continue_() if r.request.url.startswith(ORIGIN + '/') else r.abort())
        page.goto(ORIGIN)
        page.locator('#password').fill(password)
        page.locator('button[type=submit]').click()
        enter()
        dlg = page.locator('dialog.papers')
        expect(dlg.get_by_text('Сопряжение телефона')).to_be_visible()
        dlg.locator('summary').first.click()
        dlg.get_by_text('Показать QR').click()
        qr = dlg.locator('img[alt="QR для телефона"]')
        expect(qr).to_be_visible()
        blob = qr.screenshot()
        link = subprocess.check_output(['docker', 'exec', '-i', NAME, 'python', '-c', 'import cv2 as c,numpy as n,sys;print(c.QRCodeDetector().detectAndDecode(c.imdecode(n.frombuffer(sys.stdin.buffer.read(),n.uint8),0))[0])'], input=blob).decode().strip()
        print('QR recognized', link.startswith(ORIGIN + '/#paper='))
        if not link.startswith(ORIGIN + '/#paper='):
            raise RuntimeError('QR')
        other = browser.new_page(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, service_workers='block')
        other.route('**/*', lambda r: r.continue_() if r.request.url.startswith(ORIGIN + '/') else r.abort())
        other.set_default_timeout(8000)
        other.goto(link)
        other.locator('#password').fill(password)
        other.locator('button[type=submit]').click()
        expect(other.locator('.papers')).to_be_visible()
        expect(other.locator('.papers progress')).to_be_visible()
        expect(other.get_by_text('Сопряжение телефона')).to_have_count(0)
        dlg.get_by_text('Обновить', exact=True).click()
        expect(dlg.get_by_text('Телефон · Подключён', exact=False)).to_be_visible()
        dlg.get_by_text('Отвязать', exact=True).click()
        expect(dlg.get_by_text('Телефон · Не подключён', exact=False)).to_be_visible()
        print('pair ok')
if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as directory:
        password = secrets.token_urlsafe(32)
        ident = launch(Path(directory) / 'state', password)
        try:
            check(password)
        finally:
            subprocess.run(['docker', 'rm', '-f', ident], check=True)

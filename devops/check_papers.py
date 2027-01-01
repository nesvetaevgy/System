"""End-to-end test. Always create a fresh container and synthetic journal."""
import secrets
from zipfile import ZipFile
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
        page.add_init_script("""
            window.streams = []
            navigator.mediaDevices.getUserMedia = async ({video, audio}) => {
                if (window.deny) throw new DOMException('Denied', 'NotAllowedError')
                if (video.facingMode.ideal !== 'environment' || audio !== false) throw Error()
                const sheet = document.createElement('canvas')
                sheet.width = 1100
                sheet.height = 1450
                const ctx = sheet.getContext('2d')
                window.drawSheet = (n) => {
                    ctx.fillStyle = '#333'
                    ctx.fillRect(0,0,1100,1450)
                    ctx.fillStyle = '#ededed'
                    ctx.fillRect(65,65,970,1320)
                    ctx.fillStyle = '#000'
                    ctx.font = '62px Arial'
                    ;['Mathematics Test','1. 123','2. 45','3. 60','4. 408','5. '+n].forEach(
                        (text,i) => ctx.fillText(text,125,210+i*120))
                }
                const stream = sheet.captureStream(0)
                window.drawSheet(0)
                const draw = window.drawSheet
                window.drawSheet = n => new Promise(resolve => {
                    const player = document.querySelector('.paper-camera video')
                    player.requestVideoFrameCallback(() => resolve(true))
                    draw(n)
                    stream.getVideoTracks()[0].requestFrame()
                })
                window.streams.push(stream)
                return stream
            }
        """)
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
        def click(label):
            dlg.get_by_role('button', name=label, exact=True).click()

        def enter():
            page.locator('.table-lesson_date').first.click()
            page.get_by_label('Режим обучения').click()
            page.get_by_text('Проверить работы', exact=True).click()

        def shoot(number):
            expect(dlg.get_by_text(f'Стр. {number}', exact=True)).to_be_visible()
            expect(dlg.get_by_label('Снять страницу')).to_be_enabled()
            page.evaluate('(n) => window.drawSheet(n)', number)
            click('Снять страницу')
            expect(dlg.get_by_text(f'Стр. {number + 1}', exact=True)).to_be_visible(timeout=12000)

        def review(name, count):
            dlg.locator('.paper-list button').filter(has_text=name).click()
            sheets = dlg.locator('.paper-sheet')
            expect(sheets).to_have_count(count)
            for i in range(count):
                sheet = sheets.nth(i)
                expect(sheet.get_by_text('Подтвердить текст')).to_be_visible(timeout=60000)
                sheet.locator('textarea').fill('1. 123\n2. 3/4\nПример Тест')
                sheet.get_by_text('Подтвердить текст').click()
                expect(sheet.locator('summary')).to_contain_text('Проверен')
            click('К списку')

        assert 'Отсутствует' not in dlg.inner_text()
        expect(dlg.get_by_text('К/Р · 15.09.26', exact=False)).to_be_visible()
        expect(dlg.get_by_text('Нужно проверить')).to_be_visible()
        click('Начать')
        expect(dlg.locator('select')).to_have_value('1')
        click('Сканировать')
        expect(dlg.get_by_text('Стр. 1')).to_be_visible()
        shoot(1)
        click('Снять страницу')
        expect(dlg.get_by_role('status')).to_contain_text('уже загружен')
        shoot(2)
        assert page.evaluate('window.streams.length') == 1
        page.reload()
        enter()
        click('Продолжить съёмку')
        expect(dlg.get_by_text('Стр. 3')).to_be_visible()
        expect(dlg.get_by_label('Снять страницу')).to_be_enabled()
        click('Закончить')
        expect(dlg.locator('select')).to_have_value('2')
        dlg.locator('select').select_option(label='Пропуск Тест')
        assert page.evaluate('window.streams.every(s=>!s.active)')
        click('Пропустить')
        expect(dlg.locator('select')).to_have_value('2')
        page.evaluate('window.deny=true')
        click('Сканировать')
        expect(dlg.get_by_role('status')).to_contain_text('Нет доступа')
        expect(dlg.get_by_text('Загрузить фото')).to_be_visible()
        page.evaluate('window.deny=false')
        click('Повторить подключение')
        expect(dlg.get_by_label('Снять страницу')).to_be_enabled()
        page.evaluate('window.drawSheet(9)')
        page.context.set_offline(True)
        click('Снять страницу')
        expect(dlg.get_by_role('status')).to_contain_text('Связь потеряна')
        expect(dlg.get_by_text('Стр. 1')).to_be_visible()
        page.context.set_offline(False)
        click('Повторить загрузку')
        expect(dlg.get_by_text('Стр. 2')).to_be_visible()
        click('Закончить')
        expect(dlg.get_by_text('Готово · 2')).to_be_visible()
        assert page.evaluate('window.streams.every(s=>!s.active)')
        review('Пример', 2)
        review('Участник', 1)
        click('К архиву')
        dlg.get_by_label('Ключи, критерии и шкала без ФИО').fill('1. 123')
        click('Сформировать архив')
        expect(dlg.locator('a').first).to_be_visible(timeout=18000)
        assert dlg.evaluate('e=>e.scrollWidth<=e.clientWidth')
        snapshot = page.request.get(ORIGIN + '/interface/get_journal').json()['result']
        files = snapshot['allFiles']
        graph = snapshot['allGraphs']['1']['files_pk']
        assert sorted(files[str(k)]['file'].split('.')[-1] for k in graph) == ['jpg']*3 + ['json']*2 + ['pdf']*2
        assert not snapshot['allGraphs']['2']['files_pk']
        assert not snapshot['allLessons'][0]['fields']['homework_files_pk']
        assert len(snapshot['allLessons'][0]['fields']['files_pk']) == 1
        with page.expect_download() as down:
            dlg.locator('a').first.click()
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
        dlg.get_by_text('Сопряжение телефона').click()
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
        expect(other.get_by_text('Архив сохранён в файлах занятия')).to_be_visible()
        expect(other.get_by_text('Сопряжение телефона')).to_have_count(0)
        dlg.locator('summary').filter(has_text='Сессия').click()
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

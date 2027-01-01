"""End-to-end test. Always create a fresh container and synthetic journal."""
from io import BytesIO
from http.client import HTTPConnection
from http.cookies import SimpleCookie
import json
import time
from urllib.parse import quote, urlencode
from docx import Document
from PIL import Image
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
                    ctx.save()
                    if (n === 2) {
                        ctx.translate(sheet.width, sheet.height)
                        ctx.rotate(Math.PI)
                    }
                    ctx.fillStyle = n === 2 ? '#ededed' : '#333'
                    ctx.fillRect(0,0,1100,1450)
                    ctx.fillStyle = '#ededed'
                    ctx.fillRect(65,65,970,1320)
                    ctx.fillStyle = '#000'
                    ctx.font = '62px Arial'
                    ;['Mathematics Test','1. 123','2. 45','3. 60','4. 408','5. '+n].forEach(
                        (text,i) => ctx.fillText(text,125,210+i*120))
                    ctx.restore()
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
            node = page.locator('[data-stop="Выставляем оценки"] .orbit-node')
            if node.get_attribute('aria-expanded') == 'false':
                node.click()
            page.get_by_text('Проверить работы', exact=True).click()

        def shoot(number, seed=None):
            expect(dlg.get_by_text(f'Стр. {number}', exact=True)).to_be_visible()
            expect(dlg.get_by_label('Снять страницу')).to_be_enabled()
            page.evaluate('(n) => window.drawSheet(n)', seed or number)
            click('Снять страницу')
            expect(dlg.get_by_text(f'Стр. {number + 1}', exact=True)).to_be_visible(timeout=12000)

        def check_camera():
            expect(dlg.get_by_label('Снять страницу')).to_be_enabled()
            assert dlg.evaluate("""el => {
            const video = el.querySelector('video')
            const frame = video.getBoundingClientRect()
            const controls = el.querySelector('.camera-controls')
            const children = [...controls.querySelector('.camera-actions').children]
            const boxes = children.map(node => node.getBoundingClientRect())
            const head = el.querySelector('header').getBoundingClientRect()
            return getComputedStyle(video).objectFit === 'cover' &&
                getComputedStyle(el).boxShadow === 'none' &&
                getComputedStyle(controls).backgroundColor === 'rgba(0, 0, 0, 0)' &&
                Math.abs(frame.left) < 1 && Math.abs(frame.top) < 1 &&
                Math.abs(frame.width - innerWidth) < 1 && Math.abs(frame.height - innerHeight) < 1 &&
                children.length === 3 && head.top > 0 && head.left >= 0 && head.right <= innerWidth &&
                boxes.every((b,i) => b.top > head.bottom && b.bottom <= innerHeight &&
                    b.left >= 0 && b.right <= innerWidth && (!i || b.left >= boxes[i-1].right)) &&
                Math.abs(boxes[1].width - boxes[1].height) < 1 &&
                !controls.querySelector('[role=status]') && !controls.querySelector(':scope > button')
        }""")
            expect(dlg.get_by_text('Загрузить', exact=True)).to_be_visible()

        assert 'Отсутствует' not in dlg.inner_text()
        expect(dlg.get_by_text('К/Р · 15.09.26', exact=False)).to_be_visible()
        expect(dlg.get_by_text('Нужно проверить')).to_be_visible()
        click('Начать')
        expect(dlg.locator('select')).to_have_value('1')
        assert dlg.locator('.paper-actions').evaluate("""el => {
            const boxes = [...el.children].map(n=>n.getBoundingClientRect())
            return boxes.every(b=>b.left>=0 && b.right<=innerWidth && b.bottom<=innerHeight)
        }""")
        click('Сканировать')
        expect(dlg.get_by_text('Стр. 1')).to_be_visible()
        for width, height in [(320, 568), (844, 390), (390, 844)]:
            page.set_viewport_size({'width': width, 'height': height})
            page.wait_for_timeout(250)
            check_camera()
        shoot(1)
        check_camera()
        click('Снять страницу')
        expect(dlg.get_by_role('status')).to_contain_text('уже загружен')
        shoot(2)
        expect(dlg.get_by_text('В очереди', exact=False)).to_have_count(0, timeout=18000)
        check_camera()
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
        click('Пропустить остальных')
        expect(dlg.get_by_text('К архиву →')).to_be_visible()
        dlg.locator('select').select_option(value='2')
        expect(dlg.locator('select')).to_have_value('2')
        page.evaluate('window.deny=true')
        assert dlg.locator('.paper-actions').evaluate("""el => {
            const boxes = [...el.children].map(n=>n.getBoundingClientRect())
            return boxes.every(b=>b.left>=0 && b.right<=innerWidth && b.bottom<=innerHeight)
        }""")
        click('Сканировать')
        expect(dlg.get_by_role('status')).to_contain_text('Нет доступа')
        expect(dlg.get_by_text('Загрузить')).to_be_visible()
        page.evaluate('window.deny=false')
        click('Повторить подключение')
        expect(dlg.get_by_label('Снять страницу')).to_be_enabled()
        page.evaluate("""() => {
            const original = XMLHttpRequest.prototype.send
            window.sent = []
            window.hold = true
            XMLHttpRequest.prototype.send = function(data) {
                const upload = data instanceof FormData && data.get('action') === 'upload'
                if (upload) window.sent.push(data.get('capture'))
                if (upload && window.hold) window.release = () => {
                    window.hold = false
                    original.call(this, data)
                }
                else original.call(this, data)
            }
        }""")
        shoot(1, 9)
        shoot(2, 10)
        assert page.evaluate('window.sent.length === 1 && window.hold')
        click('Закончить')
        expect(dlg.get_by_text('Осталось отправить 2')).to_be_visible()
        assert page.evaluate('window.streams.every(s=>!s.active)')
        page.context.set_offline(True)
        page.evaluate('window.release()')
        expect(dlg.get_by_role('status')).to_contain_text('Связь потеряна')
        page.context.set_offline(False)
        click('Повторить загрузку')
        expect(dlg.get_by_text('Готово · 2')).to_be_visible(timeout=20000)
        assert page.evaluate('window.sent.length === 3 && window.sent[0] === window.sent[1] && window.sent[1] !== window.sent[2]')
        assert page.evaluate('window.streams.every(s=>!s.active)')
        click('К архиву →')
        expect(dlg.get_by_text('Ключи и система оценивания')).to_be_visible(timeout=18000)
        assert not dlg.locator('textarea').count()
        status = page.request.get(ORIGIN + '/interface/get_journal').json()['result']
        assert len(status['allGraphs']['1']['files_pk']) == 2
        assert not any(p['title']=='Выставляем оценки' and p['checked'] for p in status['allLessons'][0]['fields']['puncts'])
        dlg.get_by_label('Добавить файлы').set_input_files([
            dict(name='keys.txt', mimeType='text/plain', buffer='1. 999'.encode()),
            dict(name='scale.txt', mimeType='text/plain', buffer='Шкала 1–5'.encode()),
            dict(name='extra.pdf', mimeType='application/pdf', buffer=b'%PDF-1.4')])
        expect(dlg.get_by_text('scale.txt')).to_be_visible()
        dlg.get_by_label('Заменить').first.set_input_files(dict(name='correct.txt', mimeType='text/plain', buffer=b'1. 123'))
        expect(dlg.get_by_text('correct.txt')).to_be_visible()
        click('К проверке →')
        expect(dlg.get_by_text('Материалы для проверки')).to_be_visible()
        expect(dlg.get_by_role('alert')).to_contain_text('extra.pdf')
        with page.expect_download() as handoff:
            dlg.get_by_text('Скачать общий DOCX').click()
        combined = Document(handoff.value.path())
        text = ' '.join(p.text for p in combined.paragraphs)
        assert '1. 123' in text and 'Шкала 1–5' in text and '999' not in text and 'Пример' not in text
        assert len(combined.inline_shapes) == 4
        page.reload()
        enter()
        click('Продолжить проверку')
        assert dlg.evaluate('e=>e.scrollWidth<=e.clientWidth')
        snapshot = page.request.get(ORIGIN + '/interface/get_journal').json()['result']
        files = snapshot['allFiles']
        graph = snapshot['allGraphs']['1']['files_pk']
        assert sorted(files[str(k)]['file'].split('.')[-1] for k in graph) == ['docx','docx','pdf','txt','txt','txt','zip']
        assert any(p['title']=='Выставляем оценки' and p['checked'] for p in snapshot['allLessons'][0]['fields']['puncts'])
        assert not snapshot['allGraphs']['2']['files_pk']
        assert not snapshot['allLessons'][0]['fields']['homework_files_pk']
        assert not snapshot['allLessons'][0]['fields']['files_pk']
        with page.expect_download() as down:
            dlg.locator('a').first.click()
        with ZipFile(down.value.path()) as z:
            names = [n for n in z.namelist() if n.endswith('.jpg')]
            ids = sorted({n.split('/')[0] for n in names})
            assert len(ids) == 2 and all(i.startswith('student-') and i[8:].isdigit() for i in ids)
            assert names == [f'{i}/{n:03}.jpg' for i in ids for n in (1,2)] and len(z.namelist()) == 4
            photos = [z.read(n) for n in names]
            assert len(set(photos)) == 4
        with page.expect_download() as down:
            dlg.get_by_text('Скачать DOCX', exact=True).click()
        document = Document(down.value.path())
        assert len(document.inline_shapes) == 4
        headings = document.paragraphs[::2]
        assert [p.text for p in headings] == [f'{i} · Стр. {n}' for i in ids for n in (1,2)]
        assert all(p.paragraph_format.page_break_before for p in headings[1:])
        for shape, photo in zip(document.inline_shapes, photos):
            rid = shape._inline.graphic.graphicData.pic.blipFill.blip.embed
            assert document.part.related_parts[rid].blob == photo
            with Image.open(BytesIO(photo)) as im:
                assert abs(shape.width / shape.height - im.width / im.height) < .001
                print("scan size OK", im.size, flush=True)
                assert im.width > 900 and im.height > 1200
                assert im.convert("L").crop((0,0,im.width,im.height//3)).histogram()[0] > 100
        office = Path(r'C:\Program Files\LibreOffice\program\soffice.com')
        if office.exists():
            from pypdf import PdfReader
            with tempfile.TemporaryDirectory() as tmp:
                source = Path(tmp) / 'scans.docx'
                down.value.save_as(source)
                subprocess.run([str(office), '-env:UserInstallation=' + (Path(tmp)/'profile').as_uri(),
                                '--headless','--convert-to','pdf','--outdir',tmp,str(source)], check=True, timeout=60)
                pdf = PdfReader(BytesIO(source.with_suffix('.pdf').read_bytes()))
                print('DOCX pages OK', len(pdf.pages), flush=True)
                assert len(pdf.pages) == 4
                for page_pdf in pdf.pages:
                    images = [args[0] for args, op in page_pdf.get_contents().operations if op == b'Do']
                    assert len(images) == 1
                    assert page_pdf['/Resources']['/XObject'][images[0]]['/Subtype'] == '/Image'
                print('DOCX render OK')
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
        expect(other.get_by_text('Сохранённые работы')).to_be_visible()
        expect(other.get_by_text('Сопряжение телефона')).to_have_count(0)
        dlg.locator('summary').filter(has_text='Сессия').click()
        dlg.get_by_text('Обновить', exact=True).click()
        expect(dlg.get_by_text('Телефон · Подключён', exact=False)).to_be_visible()
        dlg.get_by_text('Отвязать', exact=True).click()
        expect(dlg.get_by_text('Телефон · Не подключён', exact=False)).to_be_visible()
        print('pair ok')


def check_gateway(state, password):
    """Reuse only the disposable scan fixture, after stopping its local writer."""
    scans = state / 'paper'
    assert scans.is_dir()
    ident = subprocess.check_output([
        'docker', 'run', '-d', '--rm', '--init', '-p', '127.0.0.1:18097:8088',
        '--mount', f'type=bind,source={state},target=/state',
        '--mount', f'type=bind,source={scans},target=/scans',
        '-e', 'JOURNAL_MODE=main', '-e', 'JOURNAL_SCANNER=1', '-e', 'JOURNAL_PAPER_DIR=/scans', NAME
    ], text=True).strip()
    try:
        host = 'scanner.ngrok-free.dev'
        cookies = SimpleCookie()

        def request(path, expected, fields=None, guest=False, origin='https://' + host):
            headers = {'Host': host, 'X-Forwarded-Proto': 'https'}
            if not guest:
                headers['Cookie'] = '; '.join(k + '=' + v.value for k, v in cookies.items())
            if fields is not None:
                headers.update({'Origin': origin, 'Content-Type': 'application/x-www-form-urlencoded'})
            conn = HTTPConnection('127.0.0.1', 18097, timeout=15)
            try:
                conn.request('GET' if fields is None else 'POST', path,
                             None if fields is None else urlencode(fields), headers)
                response = conn.getresponse()
                assert response.status == expected, (expected, response.status)
                assert response.getheader('X-Journal-Proxy') == 'public-v1'
                for key, value in response.getheaders():
                    if key.lower() == 'set-cookie' and path != '/logout/':
                        assert 'secure' in value.lower()
                        cookies.load(value)
                return response.read()
            finally:
                conn.close()

        for _ in range(60):
            try:
                request('/health/', 200)
                break
            except (OSError, AssertionError):
                time.sleep(.5)
        request('/login/', 200)
        api = '/interface/papers'
        form = dict(action='status', lesson=1, graph=1)
        request(api, 401, form, guest=True)
        request('/login/', 302, dict(password=password, csrfmiddlewaretoken=cookies['csrftoken'].value))
        assert cookies['__Host-journal']['httponly']
        assert json.loads(request('/interface/get_journal', 200))['result']['scanner']
        request(api, 403, form)
        form.update(csrfmiddlewaretoken=cookies['csrftoken'].value)
        request(api, 403, form, origin='https://other.ngrok-free.dev')
        session = json.loads(request(api, 200, form))
        assert len(session['files']) == 2
        photo = dict(form, action='image', page=session['works']['1']['pages'][0]['id'], raw='1')
        assert request(api, 200, photo).startswith(bytes.fromhex('ffd8'))
        request(api, 401, photo, guest=True)
        for item in session['files']:
            url = '/mediafiles/' + quote(item['fields']['file'])
            request(url, 401, guest=True)
            assert request(url, 200).startswith(b'PK')
        for url in ('/interface/backup', '/admin/', '/mediafiles/../paper/session.json'):
            request(url, 404)
        before = json.loads(request('/interface/get_journal', 200))['result']
        scores = request('/interface/get_all_scores', 200)
        changed = json.loads(request(api, 200, dict(form, action='edit', version=session['version'])))
        assert changed['works'] == session['works'] and not changed['files']
        saved = json.loads(request(api, 200, dict(form, action='archive', version=changed['version'])))
        assert len(saved['files']) == 2 and saved['criteria'] == session['criteria']
        fresh = json.loads(request(api, 200, dict(form, action='restart', version=saved['version'])))
        assert not fresh['works'] and not fresh['files']
        after = json.loads(request('/interface/get_journal', 200))['result']
        assert scores == request('/interface/get_all_scores', 200)
        assert set(before['allGraphs']['1']['files_pk']) < set(after['allGraphs']['1']['files_pk'])
        print('Session restart OK')
        request('/logout/', 302, form)
        request(api, 401, photo)
        print('Public scanner gateway OK')
    finally:
        subprocess.run(['docker', 'stop', ident], check=True)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as directory:
        password = secrets.token_urlsafe(32)
        ident = launch(Path(directory) / 'state', password)
        try:
            check(password)
        finally:
            subprocess.run(['docker', 'rm', '-f', ident], check=True)
        check_gateway(Path(directory) / 'state', password)

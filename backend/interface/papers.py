"""Single-process, local-only paper sessions. Raw images never enter MEDIA_ROOT."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
import os
import re
import secrets
import shutil
import threading
import time
from zipfile import ZipFile, ZIP_DEFLATED

from django.conf import settings
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.db import transaction
from django.http import Http404, HttpResponse, JsonResponse
from django.views.decorators.http import require_POST
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader

from data.models import File, Lesson, Score, Student
from data.services import LESSON_MARKS, records

lock = threading.RLock()
worker = ThreadPoolExecutor(max_workers=1)
jobs = set()


def enabled(request):
    return (os.getenv('JOURNAL_MODE') == 'dev' and os.getenv('JOURNAL_SCANNER') == '1'
            and not request.public_journal and request.journal_token
            and request.headers.get('X-Journal-Gateway') == 'local')


def check(condition, message='Обновите список и повторите действие.'):
    if not condition:
        raise ValueError(message)


def present(lesson):
    absent = Score.objects.filter(graph__in=lesson.graphs_pk.all(), score__in=LESSON_MARKS).values_list(
        'student_pk_id', flat=True)
    rows = Student.roster(lesson.class_pk_id, lesson.subject_pk_id, lesson.date)
    return {str(s.pk): f'{s.lastname} {s.firstname}' for s in
            rows.exclude(pk__in=absent).order_by('lastname', 'firstname')}


def load(root):
    path = root / 'session.json'
    if path.exists():
        return json.loads(path.read_text('utf8'))
    return dict(version=0, current='', works={}, skipped=[], paused=False, files=[], keys='')


def save(root, state):
    tmp = root / 'next.json'
    tmp.write_text(json.dumps(state, ensure_ascii=False), 'utf8')
    tmp.replace(root / 'session.json')


def locate(state, key):
    for work in state['works'].values():
        for page in work['pages']:
            if page['id'] == key:
                return work, page
    raise ValueError('Снимок не найден.')


def process(root, key, generation, points, rotation):
    from . import paper_vision
    try:
        try:
            photo, result = paper_vision.process((root / key).read_bytes(), points, rotation)
        except Exception:
            original = paper_vision.decode((root / key).read_bytes())
            photo = paper_vision.jpeg(original)
            result = dict(problems=['Сохранён полный кадр без распознавания'], lines=[], automatic=True,
                          rotation=0, orientation=True, points=[[0, 0], [1, 0], [1, 1], [0, 1]],
                          size=list(original.shape[1::-1]))
        with lock:
            state = load(root)
            try:
                _, page = locate(state, key)
            except ValueError:
                return
            if page['generation'] == generation:
                if photo:
                    (root / (key + '.jpg')).write_bytes(photo)
                page.update(result, busy=False)
                save(root, state)
    finally:
        with lock:
            jobs.discard((root, key, generation))


def resume(root, state):
    # Earlier versions skipped OCR on edge-to-edge photos. Retry these drafts once.
    changed = False
    for work in state['works'].values():
        for page in work['pages']:
            if (not state['files'] and not page['busy'] and page['problems']
                    and not page.get('automatic') and not page.get('reviewed')):
                page.update(busy=True, generation=secrets.token_hex(8), points=None, rotation=None)
                changed = True
            job = (root, page['id'], page['generation'])
            if page['busy'] and job not in jobs:
                jobs.add(job)
                worker.submit(process, *job, page.get('points'), page.get('rotation'))
    if changed:
        save(root, state)


def build_zip(root, state, roster, anonymous=False):
    out = BytesIO()
    results = {}
    index = {}
    with ZipFile(out, 'w', ZIP_DEFLATED) as archive:
        for student, work in state['works'].items():
            key = work['id']
            check(student in roster and work['pages'], 'Сверьте присутствие и страницы работ.')
            index[key] = roster[student]
            pdf = BytesIO()
            canvas = Canvas(pdf, invariant=1)
            pages = []
            for i, page in enumerate(work['pages'], 1):
                check(not page['busy'], 'Ещё идёт обработка страниц.')
                if anonymous:
                    lines = [dict(number=line['number'], answer=line['answer'], uncertain=line['uncertain'])
                             for line in page['lines'] if line['number'] and
                             re.fullmatch(r'[\d\s+*/=().,^%:<>−-]{1,120}', line['answer'])]
                else:
                    lines = page['lines']
                    path = root / (page['id'] + '.jpg')
                    results[f'{key}-{i:03d}.jpg'] = path
                    scan = ImageReader(str(path))
                    width, height = scan.getSize()
                    scale = 842 / max(width, height)
                    canvas.setPageSize((width * scale, height * scale))
                    canvas.drawImage(scan, 0, 0, width * scale, height * scale)
                    canvas.showPage()
                pages.append(dict(page=i, lines=lines, warnings=page['problems'],
                                  orientation_uncertain=bool(page.get('orientation')),
                                  manual_review=bool(page['problems'] or page.get('orientation'))
                                  or not lines or len(lines) != len(page['lines'])
                                  or any(line['uncertain'] for line in lines)))
            name = f'{key}.json'
            results[name] = json.dumps(dict(work=key, pages=pages), ensure_ascii=False, indent=2).encode()
            archive.writestr(f'{key}/{name}', results[name])
            if not anonymous:
                canvas.save()
                results[f'{key}.pdf'] = pdf.getvalue()
                archive.writestr(f'{key}/{key}.pdf', results[f'{key}.pdf'])
        check(index, 'Нет работ.')
        if not anonymous:
            archive.writestr('Список.json', json.dumps(index, ensure_ascii=False, indent=2))
        if state['keys']:
            archive.writestr('Критерии.txt', state['keys'])
    return out.getvalue(), results


def attach(root, state, lesson, graph, roster):
    content, results = build_zip(root, state, roster)
    created = []
    try:
        with transaction.atomic():
            for owner, name, data in [(lesson, f'Работы-{lesson.pk}-{graph.pk}.zip', content),
                                      *((graph, n, v) for n, v in results.items())]:
                attachment = File.objects.create(file=ContentFile(data if isinstance(data, bytes) else data.read_bytes(), name=name))
                created.append(attachment)
                owner.files_pk.add(attachment)
            state['files'] = records(created)
    except Exception:
        for f in created:
            f.file.delete(save=False)
        raise


def pairing(request, root, action):
    import qrcode
    device = request.get_signed_cookie('paper_device', default='', salt=request.journal_salt, max_age=2592000)
    path = root.parent / 'device'
    if action == 'qr':
        code = secrets.token_urlsafe(24)
        cache.set('pair:' + code, str(root), 120)
        png = BytesIO()
        qrcode.make(request.build_absolute_uri('/') + '#paper=' + root.name + ':' + code).save(png, format='PNG')
        return HttpResponse(png.getvalue(), content_type='image/png')
    if action == 'unpair':
        path.unlink(missing_ok=True)
        cache.delete('paper-online')
    if action == 'pair':
        key = 'pair:' + request.POST['code']
        check(cache.get(key) == str(root), 'Откройте новый QR-код.')
        cache.delete(key)
        device = secrets.token_urlsafe(32)
        path.write_text(sha256(device.encode()).hexdigest())
    if device and path.exists() and secrets.compare_digest(path.read_text(), sha256(device.encode()).hexdigest()):
        cache.set('paper-online', True, 18)
    return device


@require_POST
def papers(request):
    if not enabled(request):
        raise Http404
    try:
        with lock:
            return dispatch(request)
    except (ValueError, KeyError, IndexError, TypeError, OSError, Lesson.DoesNotExist) as exc:
        text = str(exc) if type(exc) is ValueError and str(exc)[:1] in 'АБВГДЕЖЗИКЛМНОПРСТУФХЦЧШЩЭЮЯ' else 'Проверьте снимок и выбранную графу.'
        return JsonResponse({'error': text}, status=400)


def dispatch(request):
    from . import paper_vision
    p = request.POST
    action = p['action']
    lesson = Lesson.objects.get(pk=int(p['lesson']), class_pk__archived_at=None, subject_pk__archived_at=None)
    graph = lesson.graphs_pk.filter(pk=int(p['graph'])).first()
    check(graph and graph.lesson_set.count() == 1)
    roster = present(lesson)
    root = settings.STATE_DIR / 'paper' / f'{lesson.pk}-{graph.pk}'
    root.mkdir(exist_ok=True, parents=True)
    state = load(root)
    device = pairing(request, root, action)
    if isinstance(device, HttpResponse):
        return device
    if action == 'image':
        _, page = locate(state, p['page'])
        raw = p.get('raw') == '1'
        data = (root / (page['id'] + ('' if raw else '.jpg'))).read_bytes()
        return HttpResponse(paper_vision.jpeg(paper_vision.decode(data)) if raw else data, content_type='image/jpeg')
    if action == 'export':
        check(state['files'])
        content, _ = build_zip(root, state, roster, True)
        return HttpResponse(content, content_type='application/zip')
    if action == 'upload':
        photo = request.FILES['photo']
        check(photo.size <= 16*1024*1024, 'Снимок больше 16 МБ.')
        data = photo.read()
        paper_vision.decode(data)
    works = state['works']
    student = p.get('student', '')
    if action not in ('status', 'pair', 'unpair'):
        check(int(p['version']) == state['version'], 'Сессия изменилась. Обновите список.')
        check(not state['files'] or action == 'clear', 'Архив уже сохранён.')
        check(not state['paused'] or action in ('resume', 'clear'), 'Сначала продолжите сканирование.')
        if action in ('bind', 'skip', 'move'):
            check(student in roster)
            if student in state['skipped']:
                state['skipped'].remove(student)
        if action == 'bind':
            previous = state['current']
            if previous and previous != student:
                check(not works[previous]['pages'])
                del works[previous]
            works.setdefault(student, dict(id=secrets.token_hex(6), pages=[]))
            state['current'] = student
        elif action == 'move':
            old = p.get('from', state['current'])
            check(not state['current'] or old == state['current'])
            check(old in works and student not in works, 'У ученика уже есть работа.')
            works[student] = works.pop(old)
            if state['current']:
                state['current'] = student
        elif action == 'release':
            old = state['current']
            check(old and old == student and not works[old]['pages'])
            del works[old]
            state['current'] = ''
        elif action in ('skip', 'next'):
            if action == 'skip':
                if state['current'] and student != state['current']:
                    check(not works[state['current']]['pages'])
                    del works[state['current']]
                check(not works.get(student, {}).get('pages'))
                works.pop(student, None)
                state['skipped'].append(student)
            else:
                check(works[state['current']]['pages'], 'Снимите хотя бы одну страницу.')
            state['current'] = ''
        elif action == 'upload':
            check(student == state['current'] and student in roster)
            key = sha256(data).hexdigest()
            check(not (root / key).exists(), 'Этот снимок уже загружен.')
            check(shutil.disk_usage(root).free > len(data) + 64 * 1024**2, 'Недостаточно места для снимка.')
            pages = works[student]['pages']
            (root / key).write_bytes(data)
            pages.append(dict(id=key, busy=True, generation=secrets.token_hex(8), lines=[], problems=[]))
        elif action in ('delete', 'adjust', 'review', 'up'):
            work, page = locate(state, p['page'])
            pages = work['pages']
            if action == 'delete':
                pages.remove(page)
                if not pages:
                    owner = next(k for k, value in works.items() if value is work)
                    del works[owner]
                    if state['current'] == owner:
                        state['current'] = ''
            elif action == 'up':
                i = pages.index(page)
                check(i > 0)
                pages[i-1], pages[i] = page, pages[i-1]
            elif action == 'adjust':
                points = json.loads(p['points'])
                turn = int(p['rotation'])
                check(turn in range(4) and len(points) == 4)
                paper_vision.rectify(paper_vision.decode((root / page['id']).read_bytes()), points)
                page.update(points=points, rotation=turn, reviewed=False, busy=True, generation=secrets.token_hex(8))
            else:
                check(not page['busy'])
                text = p['text'].strip()
                check(len(text) <= 16000)
                if text != '\n'.join(line['text'] for line in page['lines']):
                    lines = []
                    for s in text.splitlines():
                        m = re.match(r'^(\d{1,3})[.):]\s*(.+)', s)
                        lines.append(dict(text=s, number=m[1] if m else '', answer=m[2] if m else '',
                                          uncertain=not m, manual=True))
                    page.setdefault('original', page['lines'])
                    page['lines'] = lines
                page['reviewed'] = True
        elif action == 'archive':
            check(not state['current'] and set(roster) == set(works) | set(state['skipped']),
                  'Завершите работы или пропустите оставшихся.')
            check(len(p['keys']) <= 12000)
            check(not any(name.casefold() in p['keys'].casefold() for name in roster.values()),
                  'Уберите имена учеников из критериев.')
            state['keys'] = p['keys']
            attach(root, state, lesson, graph, roster)
        elif action == 'clear':
            state = dict(version=state['version'], current='', works={}, skipped=[], paused=False, files=[], keys='')
        elif action in ('pause', 'resume'):
            state['paused'] = action == 'pause'
        else:
            raise ValueError()
        state['version'] += 1
        save(root, state)
        if action in ('clear', 'delete'):
            for file in root.iterdir():
                if re.fullmatch(r'[a-f0-9]{64}(\.jpg)?', file.name) and (action == 'clear' or file.stem == page['id']):
                    file.unlink(missing_ok=True)
    resume(root, state)
    response = JsonResponse(dict(state, roster=roster, connected=bool(cache.get('paper-online'))))
    if action == 'pair':
        response.set_signed_cookie('paper_device', device, salt=request.journal_salt, max_age=2592000,
                                   httponly=True, samesite='Strict')
    return response

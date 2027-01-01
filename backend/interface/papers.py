"""Single-process, local-only paper sessions. Raw images never enter MEDIA_ROOT."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import threading
from zipfile import ZipFile

from django.conf import settings
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.db import transaction
from django.http import Http404, HttpResponse, JsonResponse
from django.views.decorators.http import require_POST
from PIL import Image

from . import paper_keys
from data.models import Lesson, Score, Student
from data.services import LESSON_MARKS

lock = threading.RLock()
worker = ThreadPoolExecutor(max_workers=1)
jobs = set()


def enabled(request):
    if os.getenv('JOURNAL_SCANNER') != '1' or not request.journal_token or settings.DEBUG:
        return False
    gateway = request.headers.get('X-Journal-Gateway')
    if request.public_journal:
        # web.access already verified host, origin and the signed public session.
        return os.getenv('JOURNAL_MODE') == 'main' and gateway == 'public' and request.is_secure()
    return os.getenv('JOURNAL_MODE') == 'dev' and gateway == 'local'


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
            result = dict(problems=['Сохранён полный кадр'], automatic=True,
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
                page.update(result, busy=False, failed=False, deferred=False)
                save(root, state)
    except Exception:
        with lock:
            state = load(root)
            try:
                _, page = locate(state, key)
            except ValueError:
                return
            if page['generation'] == generation:
                page.update(busy=False, failed=True, problems=['Не удалось обработать страницу'])
                save(root, state)
    finally:
        with lock:
            jobs.discard((root, key, generation))


def resume(root, state):
    for work in state['works'].values():
        for page in work['pages']:
            job = (root, page['id'], page['generation'])
            if page['busy'] and not page.get('deferred') and job not in jobs:
                jobs.add(job)
                worker.submit(process, *job, page.get('points'), page.get('rotation'))


def start_processing(state):
    pages = [page for work in state['works'].values() for page in work['pages']]
    check(pages, 'Нет снимков.')
    check(not any(p.get('failed') for p in pages), 'Повторите обработку страницы.')
    for page in pages:
        if page.get('deferred'):
            page.update(deferred=False, busy=True)
    state['packing'] = any(p['busy'] for p in pages)
    return state['packing']


def exports(root, state):
    output = BytesIO()
    with ZipFile(output, 'w') as archive:
        for student, work in sorted(state['works'].items(), key=lambda item: int(item[0])):
            for i, page in enumerate(work['pages'], 1):
                archive.write(root / (page['id'] + '.jpg'), f'student-{int(student)}/{i:03}.jpg')
    return {'zip': output.getvalue()}


def save_materials(root, state, lesson, graph, request, action):
    created = []
    previous = (root / 'session.json').read_bytes()
    try:
        materials = exports(root, state) if action == 'archive' else {}
        with transaction.atomic():
            if action == 'archive':
                for extension, data in materials.items():
                    name = f'Работы-{lesson.pk}-{graph.pk}.{extension}'
                    state['files'].append(paper_keys.attach(graph, ContentFile(data, name=name), created))
                state['photos'] = True
            elif action == 'keys':
                paper_keys.update_keys(graph, state, request, created)
            else:
                paper_keys.finalize(graph, lesson, state)
            state['version'] += 1
            save(root, state)
    except Exception:
        for f in created:
            f.file.delete(save=False)
        if (root / 'session.json').read_bytes() != previous:
            save(root, json.loads(previous))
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
    except (ValueError, Image.DecompressionBombError, SyntaxError, KeyError, IndexError, TypeError, OSError, Lesson.DoesNotExist) as exc:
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
    root = Path(os.getenv('JOURNAL_PAPER_DIR', settings.STATE_DIR / 'paper')) / f'{lesson.pk}-{graph.pk}'
    root.mkdir(exist_ok=True, parents=True)
    state = load(root)
    device = pairing(request, root, action)
    if isinstance(device, HttpResponse):
        return device
    if action == 'image':
        _, page = locate(state, p['page'])
        raw = p.get('raw') == '1' or page.get('deferred')
        data = (root / (page['id'] + ('' if raw else '.jpg'))).read_bytes()
        return HttpResponse(paper_vision.jpeg(paper_vision.decode(data)) if raw else data, content_type='image/jpeg')
    if action == 'upload':
        photo = request.FILES['photo']
        check(photo.size <= 16*1024*1024, 'Снимок больше 16 МБ.')
        data = photo.read()
        # Validate image headers only. Keep the exact original for the archive worker.
        with Image.open(BytesIO(data)) as source:
            check(source.format in ('JPEG', 'PNG', 'WEBP') and min(source.size) >= 240
                  and source.width * source.height <= 24000000, 'Нужен снимок JPG, PNG или WebP до 24 Мп.')
            source.verify()
    works = state['works']
    student = p.get('student', '')
    capture = p.get('capture', '')
    if action == 'upload' and capture:
        check(bool(re.fullmatch('[a-f0-9-]{32,36}', capture)))
        for page in works.get(student, {}).get('pages', []):
            if page.get('capture') == capture:
                check(page['id'] == sha256(data).hexdigest())
                action = 'status'
                break
    operation = p.get('operation')
    if operation and action in ('bind', 'finish'):
        check(bool(re.fullmatch('[a-f0-9]{32}', operation)))
        if state.get('last_operation') == [operation, student, action]:
            action = 'status'
        else:
            state['last_operation'] = [operation, student, action]
    if action not in ('status', 'pair', 'unpair'):
        check(int(p['version']) == state['version'], 'Сессия изменилась. Обновите список.')
        if state['files']:
            check(action in ('clear', 'restart', 'edit', 'keys', 'finalize'), 'Архив уже сохранён.')
        else:
            check(action not in ('restart', 'edit', 'keys', 'finalize'))
        check(not state['paused'] or action in ('resume', 'clear'), 'Сначала продолжите сканирование.')
        if action in ('bind', 'skip', 'move'):
            check(student in roster)
            if student in state['skipped']:
                state['skipped'].remove(student)
        if action == 'skip_rest':
            check(not state['current'])
            state['skipped'] = [k for k in roster if k not in works]
        elif action == 'bind':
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
        elif action == 'finish':
            check(state['current'] == student and student in works)
            if not works[student]['pages']:
                del works[student]
            state['current'] = ''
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
            check(not any(page['id'] == key for work in works.values() for page in work['pages']),
                  'Этот снимок уже загружен.')
            check(shutil.disk_usage(root).free > len(data) + 64 * 1024**2, 'Недостаточно места для снимка.')
            pages = works[student]['pages']
            temp = root / (key + '.part')
            with temp.open('wb') as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            temp.replace(root / key)
            pages.append(dict(id=key, capture=capture, deferred=True, busy=False,
                              generation=secrets.token_hex(8), problems=[]))
        elif action == 'retry':
            _, page = locate(state, p['page'])
            check(page.get('failed'))
            page.update(failed=False, busy=True, generation=secrets.token_hex(8), problems=[])
        elif action in ('delete', 'adjust', 'up'):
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
                check(all(len(xy) == 2 and all(0 <= v <= 1 for v in xy) for xy in points))
                page.update(points=points, rotation=turn, deferred=True, busy=False, failed=False, generation=secrets.token_hex(8))
        elif action in ('archive', 'keys', 'finalize'):
            if action == 'archive':
                check(not state['current'] and set(roster) == set(works) | set(state['skipped']),
                      'Завершите работы или пропустите оставшихся.')
            if action == 'archive' and start_processing(state):
                action = 'prepare'
            else:
                save_materials(root, state, lesson, graph, request, action)
        elif action == 'edit':
            state.update(files=[], finished=False, warnings=[])
            state.pop('combined', None)
        elif action in ('clear', 'restart'):
            if action == 'restart':
                root.rename(root.with_name(root.name + '-saved-' + secrets.token_hex(8)))
                root.mkdir()
            state = dict(version=state['version'], current='', works={}, skipped=[], paused=False, files=[], keys='')
        elif action in ('pause', 'resume'):
            state['paused'] = action == 'pause'
        else:
            raise ValueError()
        if action not in ('archive', 'keys', 'finalize'):
            state['version'] += 1
            save(root, state)
        if action in ('clear', 'delete'):
            for file in root.iterdir():
                if re.fullmatch(r'[a-f0-9]{64}(\.jpg)?', file.name) and (action == 'clear' or file.stem == page['id']):
                    file.unlink(missing_ok=True)
    resume(root, state)
    # Keep historical annotations on disk only.
    for work in state['works'].values():
        for page in work['pages']:
            for field in ('lines', 'original', 'reviewed'):
                page.pop(field, None)
    response = JsonResponse(dict(state, roster=roster, connected=bool(cache.get('paper-online'))))
    if action == 'pair':
        response.set_signed_cookie('paper_device', device, salt=request.journal_salt, max_age=2592000,
                                   secure=request.public_journal, httponly=True, samesite='Strict')
    return response

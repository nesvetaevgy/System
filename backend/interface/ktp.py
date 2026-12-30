"""Local, read-only reconciliation of the journal with a working programme."""
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256
import json
import re
from zipfile import BadZipFile

from django.core.exceptions import PermissionDenied
from django.http import HttpResponse, JsonResponse
from django.utils.timezone import localdate
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from lxml.etree import XMLSyntaxError

from data.models import Class, FinalGrade, Lesson, Subject
from .ktp_document import Program, key, template
from .programs import cancellation_fields
from .report_documents import DOCX

FINAL = 'обобщение и систематизация знаний'
URGENT = 'Необходимость срочного проведения (только по освоенным темам)'
CHANGE = 'Перемена расписания'
ORDER = re.compile(r'(?:отмена\s+)?(?:по\s+)?приказ[ау]?\s*№\s*(\d+[\w/-]*)[.]?', re.I)


def stamp(day):
    return day.strftime('%d.%m')


def reason(lesson):
    return (lesson.transfer_reason or '').strip()


def order_number(lesson):
    values = [reason(lesson), lesson.description, lesson.theme_fact, lesson.theme]
    return {m[1] for value in values if (m := ORDER.fullmatch(value.strip()))}


def planned_date(line, year):
    if not re.fullmatch(r'\d{2}\.\d{2}', line.plan):
        return None
    day, month = map(int, line.plan.split('.'))
    try:
        return date(year + (month < 9), month, day)
    except ValueError:
        return None


def reconcile(lines, lessons, skip, year):
    missing, finals, checks, rows = [], [], [], []
    if skip:
        lessons = [l for l in lessons if stamp(l.date) != '01.09']
    cancelled = defaultdict(list)
    given = []
    for lesson in lessons:
        if cancellation_fields(lesson):
            cancelled[stamp(lesson.date)].append(lesson)
            if not order_number(lesson):
                missing.append(f'{stamp(lesson.date)} · {lesson.theme or "Без темы"}')
        else:
            given.append(lesson)

    by_topic = defaultdict(list)
    for i, line in enumerate(lines):
        by_topic[key(line.topic)].append(i)
    counts = Counter(key(l.theme) for l in given)
    repeats = Counter((l.date, key(l.theme)) for l in given)
    plans = [planned_date(line, year) for line in lines]
    start = lessons[0].date if lessons else None
    end = lessons[-1].date if lessons else None
    used = set()
    cursor = -1
    for lesson in given:
        topic, fact = key(lesson.theme), stamp(lesson.date)
        label = f'{fact} · {lesson.theme or "Без темы по программе"}'
        final = topic == FINAL or key(lesson.theme_fact) == FINAL
        issues = finals if final else checks
        candidates = by_topic.get(topic, []) if topic else []
        if repeats[lesson.date, topic] > 1:
            issues.append(label + ' — возможный дубль')
            continue
        if counts[topic] > 1 and len(candidates) != counts[topic]:
            issues.append(label + ' — разное число повторений темы')
            continue
        if len(candidates) > 1:
            candidates = [i for i in candidates if lines[i].plan == fact or lines[i].fact == fact]
        fallback = False
        if final and not candidates:
            if any(fact in line.fact.split() or (line.fact and
                   (key(line.topic).startswith('итоговая контрольная') or key(line.topic) == FINAL))
                   for line in lines):
                finals.append(label + ' — в плане уже есть дата или итоговая, проверьте вручную')
                continue
            following = cursor + 1
            if cursor < 0:
                following = next((i for i, line in enumerate(lines) if line.plan == fact), -1)
            if 0 <= following < len(lines) and not lines[following].fact:
                candidates = [following]
                fallback = True
        if len(candidates) != 1:
            issues.append(label + ' — нет однозначной строки плана')
            continue
        i = candidates[0]
        line = lines[i]
        plan = line.plan
        if i <= cursor or i in used or (skip and plan == '01.09'):
            issues.append(label + ' — проверьте порядок тем или исключённую дату')
            continue
        if not plans[i]:
            checks.append(label + ' — неверная дата плана')
            continue
        if line.fact and line.fact != fact:
            issues.append(f'{label} — в документе уже указано {line.fact}')
            continue
        if fallback and counts[key(line.topic)]:
            finals.append(label + ' — следующая строка нужна для другой темы')
            continue
        cursor = i
        used.add(i)
        note = ''
        verify = final or not start <= plans[i] <= end
        if plan != fact:
            why = reason(lesson)
            original = cancelled.get(plan, [])
            if len(original) > 1 or (original and len(order_number(original[0])) != 1):
                checks.append(label + ' — уточните отмену ' + plan)
                continue
            if original:
                cancelled_topic = key(original[0].theme)
                if cancelled_topic and 'theme' not in cancellation_fields(original[0]) and cancelled_topic != topic:
                    checks.append(label + ' — в дату плана отменена другая тема')
                    continue
                number = next(iter(order_number(original[0])))
                if why and key(why) != 'смещено' and order_number(lesson) != {number}:
                    checks.append(label + ' — причины расходятся')
                    continue
                note = 'Отмена по приказу №' + number
                verify = True
            elif key(why) in (key(CHANGE), key(URGENT)):
                note = CHANGE if key(why) == key(CHANGE) else URGENT
                verify = True
            elif key(why) in ('', 'смещено'):
                note = 'Смещено'
            else:
                checks.append(label + ' — уточните причину переноса: ' + why)
                continue
        if line.note and line.note != note:
            issues.append(label + ' — в документе есть другое примечание: ' + line.note)
            continue
        if final and not line.fact:
            finals.append(f'{label} — подтвердите строку №{line.number} ({line.topic})')
        rows.append(dict(index=i, number=line.number, topic=line.topic, plan=plan, fact=fact,
                         note=note, verify=verify, unchanged=line.fact == fact and line.note == note))

    for i, line in enumerate(lines):
        if (i not in used and lessons and plans[i] and start <= plans[i] <= end
                and not line.fact and not (skip and line.plan == '01.09')):
            checks.append(f'№{line.number} · {line.plan} · {line.topic} — нет подтверждённого факта')
    if not lessons:
        checks.append('Нет занятий до сегодняшнего дня за выбранный период.')
    return dict(rows=rows, missing=missing, finals=finals, checks=checks)


def preview(params):
    year, subject_id, group_id = (int(params[k]) for k in ('year', 'subject', 'group'))
    period = params['period']
    if not (1 <= year < 9999 and period in dict(FinalGrade.PERIODS)
            and 0 < subject_id < 2**63 and 0 < group_id < 2**63):
        raise ValueError
    subject = Subject.objects.get(pk=subject_id, archived_at=None)
    group = subject.classes_pk.get(pk=group_id, archived_at=None)
    senior = FinalGrade.uses_semesters(group.title)
    if senior != period.startswith('s'):
        raise ValueError
    n = int(period[1])
    quarters = (2*n-1, 2*n) if senior else (n,)
    path = template(subject.title, group.title)
    source = path.read_bytes()
    program = Program(source, group.title)
    lessons = list(Lesson.objects.filter(
        subject_pk=subject, class_pk=group, quarter__in=quarters, date__lte=localdate(),
        date__gte=date(year, 9, 1), date__lt=date(year + 1, 9, 1)
    ).only('date', 'theme', 'theme_fact', 'description', 'transfer_reason').order_by('date', 'pk'))
    skip = params.get('skip') == '1'
    data = reconcile(program.lines, lessons, skip, year)
    data['title'] = f'{path.name} · {group.title} · {dict(FinalGrade.PERIODS)[period]}'
    signature = [subject_id, group_id, year, period, skip, data]
    data['version'] = sha256(source + json.dumps(signature, sort_keys=True).encode()).hexdigest()
    return program, data


@never_cache
@require_POST
def ktp(request):
    if request.public_journal or not request.journal_token:
        raise PermissionDenied
    params = request.POST
    try:
        program, data = preview(params)
    except (KeyError, Subject.DoesNotExist, Class.DoesNotExist, ValueError, OSError, BadZipFile, XMLSyntaxError):
        return JsonResponse({'error': 'Проверьте класс, период и файл DOCX в папке «Школа/Рабочие программы». '
                             'Нужна одна таблица с колонками План, Факт и Примечание для класса.'}, status=400)
    if 'version' not in params:
        return JsonResponse(data)
    if params['version'] != data['version']:
        return JsonResponse({'error': 'Данные изменились. Обновите предпросмотр.'}, status=409)
    confirmed = set(params.getlist('confirm'))
    changes = [(r['index'], r['fact'], r['note']) for r in data['rows']
               if not r['unchanged'] and (not r['verify'] or str(r['index']) in confirmed)]
    return HttpResponse(program.export(changes), content_type=DOCX,
                        headers={'Content-Disposition': 'attachment; filename="ktp.docx"'})

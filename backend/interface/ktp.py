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

from data.models import Lesson, Subject
from .ktp_document import Program, class_key, key, template
from .programs import cancellation_fields
from .report_documents import DOCX

FINAL = 'обобщение и систематизация знаний'
ORDER = re.compile(r'№[\s\u200b\u200e\u200f\u2066-\u2069]*(\d+[\w/–‑-]*)')


def stamp(day):
    return day.strftime('%d.%m')


def reason(lesson):
    return (lesson.transfer_reason or '').strip()


def order_number(lesson):
    # Order evidence is for review only. Never copy it to the notes column.
    values = [reason(lesson), lesson.theme, lesson.theme_fact, lesson.description]
    return {number for value in values if 'приказ' in value.casefold() or value == reason(lesson)
            or value in (lesson.theme, lesson.theme_fact) and 'отмен' in value.casefold()
            for number in ORDER.findall(value)}


def planned_date(line, year):
    if not re.fullmatch(r'\d{2}\.\d{2}', line.plan):
        return None
    day, month = map(int, line.plan.split('.'))
    try:
        return date(year + (month < 9), month, day)
    except ValueError:
        return None


def reconcile(lines, lessons, year):
    missing, finals, checks, rows = [], [], [], []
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
        if line.number and line.plan != '01.09':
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
            following = next((j for j in range(cursor + 1, len(lines))
                              if lines[j].number and not lines[j].fact and lines[j].plan != '01.09'), -1)
            if cursor < 0:
                following = next((i for i, line in enumerate(lines) if line.number and line.plan == fact), -1)
            if 0 <= following < len(lines) and not lines[following].fact:
                candidates = [following]
                fallback = True
        if len(candidates) != 1:
            issues.append(label + ' — нет однозначной строки плана')
            continue
        i = candidates[0]
        line = lines[i]
        plan = line.plan
        if i <= cursor or i in used or plan == '01.09':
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
        note = line.note
        verify = final or not start <= plans[i] <= end
        if plan != fact:
            original = cancelled.get(plan, [])
            if len(original) > 1:
                checks.append(label + ' — несколько отмен на дату плана')
                continue
            why = reason(lesson)
            if original:
                source = original[0]
                if 'theme' not in cancellation_fields(source) and key(source.theme) not in ('', topic):
                    checks.append(label + ' — в дату плана отменена другая тема')
                    continue
                if why and reason(source) and key(reason(source)) != key(why):
                    checks.append(label + ' — причины расходятся')
                    continue
                why = why or reason(source)
                verify = True
            note = why or line.note
            verify = verify or bool(why and key(why) != 'смещено')
        if line.note and line.note != note:
            issues.append(label + ' — в документе есть другое примечание: ' + line.note)
            continue
        if final and not line.fact:
            finals.append(f'{label} — подтвердите строку №{line.number} ({line.topic})')
        rows.append(dict(index=i, number=line.number, topic=line.topic, plan=plan, fact=fact,
                         note=note, verify=verify, unchanged=line.fact == fact and line.note == note))

    for i, line in enumerate(lines):
        if (i not in used and lessons and plans[i] and start <= plans[i] <= end
                and not line.fact and line.number and line.plan != '01.09'):
            checks.append(f'№{line.number} · {line.plan} · {line.topic} — нет подтверждённого факта')
    if not lessons:
        checks.append('Нет занятий до сегодняшнего дня за учебный год.')
    return dict(rows=rows, missing=missing, finals=finals, checks=checks)


def preview(params):
    year, subject_id = (int(params[k]) for k in ('year', 'subject'))
    band = params['band']
    if not (1 <= year < 9999 and 0 < subject_id < 2**63):
        raise ValueError
    subject = Subject.objects.get(pk=subject_id, archived_at=None)
    path = template(subject.title, band)
    source = path.read_bytes()
    program = Program(source)
    low, high = int(band.split('-')[0]), int(band.split('-')[-1])
    groups = defaultdict(list)
    for group in subject.classes_pk.filter(archived_at=None):
        code = class_key(group.title)
        grade = re.match(r'\d+', code)
        if grade and low <= int(grade[0]) <= high:
            groups[code].append(group.pk)

    lessons = defaultdict(list)
    ids = [pk for code in program.classes for pk in groups.get(code, [])]
    for lesson in Lesson.objects.filter(
        subject_pk=subject, class_pk_id__in=ids, date__lte=localdate(),
        date__gt=date(year, 9, 1), date__lt=date(year + 1, 9, 1)
    ).only('class_pk', 'date', 'theme', 'theme_fact', 'description', 'transfer_reason').order_by('date', 'pk'):
        lessons[lesson.class_pk_id].append(lesson)

    data = dict(title=path.name, tables=program.tables, missing=[], finals=[], checks=[])
    for code in sorted(groups.keys() - program.classes.keys()):
        data['checks'].append(f'{code.upper()} — нет отдельной колонки в документе')
    for table in program.tables:
        for col, name in enumerate(table['groups']):
            code = class_key(name)
            if not low <= int(re.match(r'\d+', code)[0]) <= high:
                raise ValueError
            if len(groups[code]) != 1:
                data['checks'].append(f'{name} — нет однозначной связи с предметом')
                continue
            result = reconcile(program.classes[code], lessons[groups[code][0]], year)
            for category in ('missing', 'finals', 'checks'):
                data[category].extend(f'{name} · {value}' for value in dict.fromkeys(result[category]))
            for row in result['rows']:
                if not row['unchanged']:
                    cell = table['rows'][row['index']]['values'][col]
                    cell['change'] = dict(id=f"{code}:{row['index']}", fact=row['fact'],
                                          note=row['note'], verify=row['verify'])
    signature = [subject_id, year, band, data]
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
    except (KeyError, Subject.DoesNotExist, ValueError, OSError, BadZipFile, XMLSyntaxError):
        return JsonResponse({'error': 'Проверьте предмет, группу классов и исходный DOCX в папке «Школа/Рабочие программы».'}, status=400)
    if 'version' not in params:
        return JsonResponse(data)
    if params['version'] != data['version']:
        return JsonResponse({'error': 'Данные изменились. Обновите предпросмотр.'}, status=409)
    confirmed = set(params.getlist('confirm'))
    changes = []
    for table in data['tables']:
        for index, row in enumerate(table['rows']):
            for name, value in zip(table['groups'], row['values']):
                change = value.get('change')
                if change and (not change['verify'] or change['id'] in confirmed):
                    changes.append((class_key(name), index, change['fact'], change['note']))
    return HttpResponse(program.export(changes), content_type=DOCX,
                        headers={'Content-Disposition': 'attachment; filename="ktp.docx"'})

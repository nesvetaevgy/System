"""Local control-work analysis. Never infer a topic selection from grades."""
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256
import json

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.utils.timezone import localdate
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from data.models import Freeze, Graph, Lesson, Student, Subject, class_order
from .analysis_sheet import xlsx
from .performance import teacher_name
from .programs import MIME, is_given


def version(data):
    return sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def schedule(group, subject, year, quarter):
    today = localdate()
    return [lesson for lesson in Lesson.objects.filter(
        class_pk=group, subject_pk=subject, quarter=quarter, date__gte=date(year, 9, 1),
        date__lt=date(year + 1, 9, 1)).order_by('date', 'pk') if is_given(lesson, today)]


def marked(lessons):
    # The through-table order is also the left-to-right order in the journal snapshot.
    links = Lesson.graphs_pk.through.objects.filter(
        lesson_id__in=[l.pk for l in lessons], graph__in_analysis=True
    ).select_related('graph').order_by('pk')
    result = defaultdict(list)
    for link in links:
        result[link.lesson_id].append(link.graph)
    return result


def position(item):
    # Both flags are on by default. Never use creation IDs as a timetable.
    return item.date, int(item.last_lesson) - int(item.first_lesson)


def options(lessons, links, lesson, graph):
    if lesson not in lessons:
        return [], 'Занятие отменено или ещё не проведено.'
    if links[lesson.pk]:
        ids = list(lesson.graphs_pk.through.objects.filter(lesson=lesson).order_by('pk')
                   .values_list('graph_id', flat=True))
        if any(g.pk in ids[:ids.index(graph.pk)] for g in links[lesson.pk]):
            return [], 'Между отмеченными работами нет занятий.'

    current = position(lesson)
    previous = max((position(item) for item in lessons if position(item) < current and links[item.pk]),
                   default=None)
    # Only ties at either boundary can change which topics belong to the work.
    for boundary in (current, previous):
        if boundary is None:
            continue
        day = [item for item in lessons if item.date == boundary[0]]
        if len(day) > 1 and (any(item.first_lesson and item.last_lesson for item in day)
                             or sum(position(item) == boundary for item in day) > 1
                             or sum(item.first_lesson for item in day) > 1
                             or sum(item.last_lesson for item in day) > 1):
            return [], 'Уточните порядок занятий в один день.'

    topics = {}
    missing = []
    for item in sorted(lessons, key=position):
        if position(item) >= current or (previous and position(item) <= previous):
            continue
        topic = ' '.join(item.theme.split())
        if topic:
            topics.setdefault(topic.casefold(), topic)
        else:
            missing.append(item.date.strftime('%d.%m'))
    notice = 'Не заполнено поле «Тема по программе»: ' + ', '.join(missing) + '.' if missing else ''
    return list(topics.values()), notice


def editor_state(lesson, graph):
    year = lesson.date.year - (lesson.date.month < 9)
    lessons = schedule(lesson.class_pk_id, lesson.subject_pk_id, year, lesson.quarter)
    topics, notice = options(lessons, marked(lessons), lesson, graph)
    state = dict(included=graph.in_analysis, selected=graph.problem_topics, topics=topics, notice=notice)
    return {**state, 'version': version(state)}


@never_cache
@require_POST
@transaction.atomic
def graph_analysis(request):
    if request.public_journal or not request.journal_token:
        raise PermissionDenied
    try:
        p = json.loads(request.body)
        if not isinstance(p, dict) or not all(type(p[k]) is int and 0 < p[k] < 2**63
                                              for k in ('graph_pk', 'lesson_pk')):
            raise ValueError
        graph = Graph.objects.get(pk=p['graph_pk'])
        lesson = graph.lesson_set.get()
        if (lesson.pk != p['lesson_pk'] or lesson.class_pk.archived_at or lesson.subject_pk.archived_at
                or not lesson.subject_pk.classes_pk.filter(pk=lesson.class_pk_id).exists()):
            raise ValueError
        state = editor_state(lesson, graph)
        if 'included' in p or 'selected' in p:
            if p.get('version') != state['version']:
                return JsonResponse({'error': 'Обновите графу.'}, status=409)
            if 'included' in p:
                if type(p['included']) is not bool or 'selected' in p:
                    raise ValueError
                graph.in_analysis = p['included']
                graph.save(update_fields=['in_analysis'])
            else:
                values = p['selected']
                if (not graph.in_analysis or not isinstance(values, list)
                        or not all(isinstance(t, str) and t in state['topics'] for t in values)
                        or len(set(values)) != len(values)):
                    raise ValueError
                graph.problem_topics = [t for t in state['topics'] if t in values]
                graph.save(update_fields=['problem_topics'])
            state = editor_state(lesson, graph)
        return JsonResponse({'ok': True, 'result': state})
    except (ValueError, KeyError, Graph.DoesNotExist, Lesson.DoesNotExist, Lesson.MultipleObjectsReturned):
        return JsonResponse({'error': 'Проверьте связь графы с занятием и выбор тем.'}, status=400)


def group_row(group, subject, year, quarter, notes):
    lessons = schedule(group, subject, year, quarter)
    links = marked(lessons)
    candidates = [l for l in lessons if links[l.pk]]
    if not candidates:
        notes.append(f'{group.title}: нет отмеченных проведённых работ.')
        return
    lesson = candidates[-1]
    graph = links[lesson.pk][-1]
    label = f'{group.title}, {lesson.date:%d.%m.%Y}, {Graph.display_label(graph.label)}'
    if sum(l.date == lesson.date for l in candidates) > 1 or graph.lesson_set.count() != 1:
        notes.append(label + ': уточните дату или связь работы с занятием. Строка не сформирована.')
        return
    topics, notice = options(lessons, links, lesson, graph)
    selected = [t for t in topics if t in graph.problem_topics]
    if notice or len(selected) != len(graph.problem_topics):
        notes.append(label + ': ' + (notice or 'список тем изменился, проверьте выбор в графе.'))
    if not selected:
        notes.append(label + ': проблемные темы не заполнены.')
    frozen = Freeze.objects.filter(group=group, start__lte=lesson.date).filter(
        Q(end=None) | Q(end__gt=lesson.date)).values('student_id')
    students = Student.roster(group.pk, subject.pk).exclude(pk__in=frozen).order_by('lastname', 'firstname', 'pk')
    roster = {s.pk: f'{s.lastname} {s.firstname}' for s in students}
    grades = {}
    for pk, score in graph.scores_pk.values_list('student_pk_id', 'score'):
        if score not in ('1', '2', '3', '4', '5'):
            continue
        if pk not in roster or score == '1' or (pk in grades and grades[pk] != score):
            notes.append(label + ': проверьте состав на дату работы, единицы и противоречивые оценки. Строка пропущена.')
            return
        grades[pk] = score
    counts = Counter(grades.values())
    total, written = len(roster), len(grades)
    if written < total or not written:
        notes.append(f'{label}: без числовой оценки — {total - written}. Проверьте состав на дату работы.')

    def names(mark):
        return ', '.join(name for pk, name in roster.items() if grades.get(pk) == mark)

    twos = str(counts['2']) + (': ' + names('2') if counts['2'] else '')
    lowest = next((names(mark) for mark in ('2', '3', '4') if counts[mark]), '')
    problems = '\n'.join(f'{i}) {text}' for i, text in enumerate(selected, 1)) or 'Не заполнено'
    return [group.title, total, written, counts['5'], counts['4'], counts['3'], twos,
            percent(written, total), percent(counts['4'] + counts['5'], written),
            problems, lowest, f'{lesson.date:%d.%m.%Y} · {Graph.display_label(graph.label)}']


def percent(n, d):
    if not d:
        return '—'
    hundredths = (20000 * n + d) // (2 * d)
    return f'{hundredths // 100},{hundredths % 100:02d}%'


@never_cache
@require_POST
@transaction.atomic
def analysis(request):
    if request.public_journal or not request.journal_token:
        raise PermissionDenied
    p = request.POST
    try:
        year, subject_id, selected = (int(p[k]) for k in ('year', 'subject', 'group'))
        if not (1 <= year < 9999 and 0 < subject_id < 2**63 and 0 <= selected < 2**63
                and p['period'] in ('q1', 'q2', 'q3', 'q4')):
            raise ValueError
        quarter = int(p['period'][1])
        subject = Subject.objects.get(pk=subject_id, archived_at=None)
        groups = subject.classes_pk.filter(archived_at=None).order_by(*class_order())
        if selected:
            groups = groups.filter(pk=selected)
        if not groups:
            raise ValueError
    except (KeyError, ValueError, Subject.DoesNotExist):
        return JsonResponse({'error': 'Проверьте предмет, класс и четверть.'}, status=400)
    notes = []
    rows = [row for group in groups if (row := group_row(group, subject, year, quarter, notes))]
    teacher = teacher_name(notes)
    title = f'{subject.title} · {quarter} четверть · {year}/{year + 1}'
    data = dict(title=title, teacher=teacher, rows=rows, notes=notes)
    stamp = version(data)
    if 'version' not in p:
        return JsonResponse({**data, 'version': stamp})
    if not rows or p['version'] != stamp or p.get('format') != 'xlsx':
        return JsonResponse({'error': 'Проверьте работы и обновите предпросмотр.'}, status=409)
    return HttpResponse(xlsx(data), content_type=MIME,
                        headers={'Content-Disposition': 'attachment; filename="analysis.xlsx"'})

import json
from collections import Counter
from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count

from data.models import Class, Lesson, Student, Subject
from data.services import LESSON_MARKS


class Command(BaseCommand):
    help = 'Сводка журнала в JSON без личных данных учеников. Только чтение.'

    def add_arguments(self, parser):
        parser.add_argument('report', choices=['catalog', 'summary', 'lessons', 'rosters', 'programs'], nargs='?', default='summary')
        parser.add_argument('--class-id', type=int)
        parser.add_argument('--subject-id', type=int)
        parser.add_argument('--quarter', type=int, choices=range(1, 5))
        parser.add_argument('--since', type=date.fromisoformat)
        parser.add_argument('--until', type=date.fromisoformat)
        parser.add_argument('--limit', type=int, default=50)
        parser.add_argument('--offset', type=int, default=0)

    def handle(self, *args, **options):
        report = options['report']
        since, until = options['since'], options['until']
        if since and until and since > until:
            raise CommandError('--since должен быть не позже --until')
        limit, offset = options['limit'], options['offset']
        if not 1 <= limit <= 200 or offset < 0:
            raise CommandError('Допустимы --limit 1..200 и --offset >= 0')
        filters = {
            'class_pk_id': options['class_id'], 'subject_pk_id': options['subject_id'],
            'quarter': options['quarter'], 'date__gte': since, 'date__lte': until,
        }
        filters = {key: value for key, value in filters.items() if value is not None}
        lessons = Lesson.objects.filter(**filters)
        if report == 'catalog':
            if filters:
                raise CommandError('Для фильтрации используйте summary или lessons')
            result = {
                'classes': list(Class.objects.order_by('title').values('id', 'title')),
                'subjects': list(Subject.objects.order_by('title').values('id', 'title')),
            }
        elif report == 'programs':
            if not options['class_id']:
                raise CommandError('Укажите --class-id')
            from django.utils.timezone import localdate
            from interface.programs import CANCELLED, cancellation_fields, is_given
            today = localdate()
            periods = {}
            for lesson in lessons.only('date', 'quarter', 'subject_pk', 'class_pk', 'theme',
                                       'theme_fact', 'description', 'transfer_reason'):
                year = lesson.date.year - (lesson.date.month < 9)
                key = (year, lesson.subject_pk_id, lesson.quarter)
                counts = periods.setdefault(key, Counter())
                counts['plan'] += 1
                fields = cancellation_fields(lesson)
                counts.update(fields)
                counts['cancelled'] += bool(fields)
                counts['given'] += is_given(lesson, today)
                counts['whole_label'] += bool(CANCELLED.fullmatch(lesson.theme.strip()))
                counts['empty_program'] += not lesson.theme.strip()
            result = {'periods': [dict(year=y, subject=s, quarter=q, **counts)
                                  for (y, s, q), counts in sorted(periods.items())]}
        elif report == 'rosters':
            if not options['class_id']:
                raise CommandError('Укажите --class-id')
            result = roster_summary(options['class_id'])
        elif report == 'lessons':
            rows = lessons.values('id', 'date', 'class_pk_id', 'subject_pk_id', 'quarter').annotate(
                graphs=Count('graphs_pk', distinct=True),
                score_entries=Count('graphs_pk__scores_pk'),
            ).order_by('-date', '-id')
            result = {'total': lessons.count(), 'lessons': list(rows[offset:offset + limit])}
        else:
            result = summarize(lessons)
        return json.dumps({'report': report, **result}, default=str, ensure_ascii=False)


def roster_summary(group):
    def identity(student):
        return tuple(' '.join(value.casefold().split()) for value in (
            student.lastname, student.firstname, student.patronymic))

    people = list(Student.objects.only('class_pk', 'firstname', 'lastname', 'patronymic'))
    names = Counter(identity(s) for s in people)
    subjects = {}
    members = set()
    for subject in Subject.objects.all():
        ids = set(Student.roster(group, subject).values_list('pk', flat=True))
        if ids or subject.classes_pk.filter(pk=group).exists():
            subjects[subject.title] = len(ids)
            members.update(ids)
    return {'distinct_ids': len(members), 'subjects': subjects,
            'same_name_other_id': sum(s.pk in members and names[identity(s)] > 1 for s in people),
            'unassigned': sum(s.class_pk_id == group and s.pk not in members for s in people)}


def summarize(lessons):
    field = 'graphs_pk__scores_pk__score'
    counts = lessons.values(field).annotate(total=Count('graphs_pk__scores_pk'))
    grades, marks = Counter(), Counter()
    other = 0
    for row in counts:
        value = row[field]
        if value in ('2', '3', '4', '5'):
            grades[value] += row['total']
        elif value and value.upper() in LESSON_MARKS:
            marks[value.upper()] += row['total']
        elif value:
            other += row['total']
    total = sum(grades.values())
    points = sum(int(grade) * count for grade, count in grades.items())
    return {
        'lessons': lessons.count(),
        'graphs': lessons.aggregate(total=Count('graphs_pk'))['total'],
        'grades': grades,
        'average_grade': round(points / total, 2) if total else None,
        'marks_by_cell': marks,
        'other_nonempty_cells': other,
    }

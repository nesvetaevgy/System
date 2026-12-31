from django.db import transaction
from django.db.models import IntegerField, Value
from .models import Freeze, class_order

from .models import Class, Enrollment, File, FinalGrade, Graph, Lesson, LessonEvent, LessonPenalty, Score, Student, Subject, WorkWeight


LESSON_FIELDS = (
    'id', 'class_pk_id', 'subject_pk_id', 'quarter', 'date', 'theme', 'theme_fact',
    'transfer_reason', 'themes_repeat', 'description', 'tasks', 'homework', 'pick_notebooks',
    'change_notebooks', 'first_lesson', 'last_lesson', 'puncts',
)


def records_by_id(index):
    return [{'pk': pk, 'fields': fields} for pk, fields in index.items()]


def catalog():
    subjects = {
        pk: {'title': title, 'classes_pk': []}
        for pk, title in Subject.objects.filter(archived_at=None).values_list('pk', 'title')
    }
    classes = {pk: {'title': title} for pk, title in
               Class.objects.filter(archived_at=None).order_by(*class_order()).values_list('pk', 'title')}
    for pk, group in Subject.classes_pk.through.objects.values_list('subject_id', 'class_id').iterator():
        if pk in subjects and group in classes:
            subjects[pk]['classes_pk'].append(group)
    students = {
        pk: {'firstname': first, 'lastname': last, 'patronymic': middle, 'class_pk': group, 'subjects_pk': []}
        for pk, first, last, middle, group in Student.objects.order_by('lastname', 'firstname')
        .values_list('pk', 'firstname', 'lastname', 'patronymic', 'class_pk_id')
    }
    primary = Student.subjects_pk.through.objects.values_list(
        'student_id', 'subject_id', Value(None, output_field=IntegerField()))
    extra = Enrollment.objects.values_list('student_id', 'subject_id', 'group_id')
    for pk, subject, group in primary.union(extra, all=True).iterator():
        if group is None:
            students[pk]['subjects_pk'].append(subject)
        else:
            students[pk].setdefault('enrollments', []).append([group, subject])
    for pk, group, start, end in Freeze.objects.values_list('student_id', 'group_id', 'start', 'end'):
        students[pk].setdefault('freezes', []).append([group, start.isoformat(), end.isoformat() if end else None])
    return {
        'allSubjects': records_by_id(subjects),
        'allClasses': records_by_id(classes),
        'allStudents': records_by_id(students),
    }


def lesson_records():
    lessons = {}
    for fields in Lesson.objects.order_by('date', 'pk').values(*LESSON_FIELDS).iterator():
        pk = fields.pop('id')
        fields['class_pk'] = fields.pop('class_pk_id')
        fields['subject_pk'] = fields.pop('subject_pk_id')
        fields.update(graphs_pk=[], files_pk=[], homework_files_pk=[], penalties=[])
        lessons[pk] = fields
    if not lessons:
        return []
    for event in LessonEvent.objects.order_by('pk').values('lesson_id', 'pk', 'kind', 'step', 'student_id', 'note', 'penalty_id').iterator():
        lessons[event.pop('lesson_id')].setdefault('events', []).append(event)
    for entry in LessonPenalty.objects.order_by('pk').values('lesson_id', 'pk', 'student_id', 'note', 'cancelled', 'in_memo').iterator():
        lessons[entry.pop('lesson_id')]['penalties'].append(entry)
    for pk, graph_pk in Lesson.graphs_pk.through.objects.order_by('pk').values_list('lesson_id', 'graph_id').iterator():
        lessons[pk]['graphs_pk'].append(graph_pk)
    for relation in ('files_pk', 'homework_files_pk'):
        for pk, file_pk in getattr(Lesson, relation).through.objects.values_list('lesson_id', 'file_id').iterator():
            lessons[pk][relation].append(file_pk)
    return records_by_id(lessons)


def cell_fields(score, note):
    return {'score': score, 'note': note}


def final_grades(catalog_data, lessons, graphs):
    """Derive period grades from the same cells as the table, without additional queries."""
    seniors = {row['pk'] for row in catalog_data['allClasses']
               if FinalGrade.uses_semesters(row['fields']['title'])}
    rosters = {}
    for student in catalog_data['allStudents']:
        fields = student['fields']
        for subject in fields['subjects_pk']:
            rosters.setdefault((fields['class_pk'], subject), set()).add(student['pk'])
        for pair in fields.get('enrollments', []):
            rosters.setdefault(tuple(pair), set()).add(student['pk'])

    def columns():
        for lesson in lessons:
            fields = lesson['fields']
            group, subject = fields['class_pk'], fields['subject_pk']
            roster = rosters.get((group, subject))
            if not roster:
                continue
            day, quarter = fields['date'], fields['quarter']
            year = day.year - (day.month < 9)
            period = f's{(quarter + 1) // 2}' if group in seniors else f'q{quarter}'
            key = f'{year}:{group}:{subject}:{period}'
            for pk in fields['graphs_pk']:
                yield key, roster, pk

    return grades_for_columns(columns(), graphs)


def grades_for_columns(columns, graphs):
    """Apply the table's exact weighted threshold to each period and student."""
    totals = {}
    for key, roster, pk in columns:
        graph = graphs[pk]
        weight = round(graph['weight'] * 10)
        if weight <= 0:
            continue
        for student, cell in graph['scores'].items():
            score = cell['score'].strip()
            if student not in roster or score not in {'1', '2', '3', '4', '5'}:
                continue
            points, total = totals.get((key, student), (0, 0))
            totals[key, student] = points + int(score) * weight, total + weight

    grades = {}
    for (key, student), (points, total) in totals.items():
        whole, remainder = divmod(points, total)
        grades.setdefault(key, {})[student] = whole + (remainder * 10 >= total * 6)
    return grades


def graph_records(linked=None):
    # A shared graph has one dictionary entry, regardless of lesson count.
    if linked is None:
        linked = Lesson.graphs_pk.through.objects.values('graph_id')
    weights = WorkWeight.defaults()
    graphs = {
        pk: {
            'label': Graph.display_label(label),
            'has_criteria': bool(critics),
            'analysis_protected': included or bool(topics),
            'weight': float(WorkWeight.for_label(label, weights)),
            'note': note,
            'files_pk': [],
            'scores': {},
        }
        for pk, label, note, critics, included, topics in Graph.objects.filter(pk__in=linked).values_list(
            'pk', 'label', 'note', 'critics', 'in_analysis', 'problem_topics')
    }
    if not graphs:
        return {}
    for pk, file_pk in Graph.files_pk.through.objects.values_list('graph_id', 'file_id').iterator():
        if pk in graphs:
            graphs[pk]['files_pk'].append(file_pk)
    cells = Score.objects.filter(graph__in=linked).values_list(
        'graph__pk', 'student_pk_id', 'score', 'note'
    ).order_by('pk')
    for graph_pk, student_pk, value, note in cells.iterator():
        graphs[graph_pk]['scores'][student_pk] = cell_fields(value, note)
    return graphs


@transaction.atomic
def journal():
    data = catalog()
    lessons = lesson_records()
    graphs = graph_records() if any(row['fields']['graphs_pk'] for row in lessons) else {}
    return {
        **data,
        'allLessons': lessons,
        'allGraphs': graphs,
        'finalGrades': final_grades(data, lessons, graphs),
        'allFiles': {pk: {'file': path} for pk, path in File.objects.values_list('pk', 'file')},
    }

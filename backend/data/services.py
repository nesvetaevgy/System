from datetime import date, timedelta
from json import loads

from django.core.exceptions import ValidationError
from django.core.serializers import serialize
from django.db import transaction
from django.db.models import Count, F, Prefetch

from .snapshot import cell_fields, journal as journal
from .models import class_order
from .models import Class, File, Freeze, Graph, Lesson, LessonPenalty, Score, Student, Subject, WorkWeight


INHERITED_MARKS = {'Н', 'П', 'Д', '-'}
LESSON_MARKS = INHERITED_MARKS | {'Б', 'О'}
MAX_FILES = 32


def records(objects):
    return loads(serialize('json', objects))


def created_record(instance, **relations):
    """Serialize a new object without re-reading its known many-to-many links."""
    fields = [field.name for field in instance._meta.concrete_fields]
    result = loads(serialize('json', [instance], fields=fields))[0]
    result['fields'].update(relations)
    return result


def indexed(objects):
    return {item['pk']: item['fields'] for item in records(objects)}


def get_all_subjects():
    subjects = Subject.objects.filter(archived_at=None).prefetch_related(
        Prefetch('classes_pk', queryset=Class.objects.filter(archived_at=None)))
    return loads(serialize('json', subjects, fields=('title', 'classes_pk')))


def get_all_classes():
    return records(Class.objects.filter(archived_at=None).order_by(*class_order()))


def get_all_students():
    return records(Student.objects.order_by('lastname', 'firstname').prefetch_related('subjects_pk'))


def get_all_lessons():
    return records(Lesson.objects.order_by('date').prefetch_related('graphs_pk', 'files_pk', 'homework_files_pk'))


def get_all_graphs():
    graphs = indexed(Graph.objects.prefetch_related('scores_pk', 'files_pk'))
    weights = WorkWeight.defaults()
    for fields in graphs.values():
        fields['weight'] = float(WorkWeight.for_label(fields['label'], weights))
        fields['label'] = Graph.display_label(fields['label'])
    return graphs


def get_all_scores():
    return indexed(Score.objects.all())


def get_all_files():
    return indexed(File.objects.all())


def save_field(instance, field, value):
    setattr(instance, field, value)
    instance.clean()
    instance.save(update_fields=[field])


def toggle_lesson(lesson_pk, field):
    updated = Lesson.objects.filter(pk=lesson_pk).update(**{field: ~F(field)})
    if not updated:
        raise Lesson.DoesNotExist


def upload_files(owner, files, relation='files_pk'):
    created = []
    for index in range(MAX_FILES):
        key = f'file_{index}'
        if key in files:
            attachment = File.objects.create(file=files[key])
            getattr(owner, relation).add(attachment)
            created.append(attachment)
    return records(created)


@transaction.atomic
def delete_file(file_pk, relation, owner_pk=None):
    attachment = File.objects.select_for_update().filter(pk=file_pk).first()
    if not attachment:
        raise ValidationError('Файл не найден.')
    owners = getattr(attachment, relation)
    links = owners.all() if owner_pk is None else owners.filter(pk=owner_pk)
    if links.count() != 1:
        raise ValidationError('Проверьте принадлежность файла.')
    owners.remove(links.get())
    if attachment.lesson_set.exists() or attachment.graph_set.exists() or attachment.homework_lessons.exists():
        return
    attachment.delete()
    transaction.on_commit(lambda: attachment.file.delete(save=False))


def applies_to_graph(mark, label):
    return not (label == 'Д/Р' and mark.upper() in {'Н', 'Д'})


def score_record(score):
    return {
        'model': Score._meta.label_lower,
        'pk': score.pk,
        'fields': {'student_pk': score.student_pk_id, **cell_fields(score.score, score.note)},
    }


def create_scores(entries):
    """Insert (graph, student, value) rows and their M2M links together."""
    scores = Score.objects.bulk_create([
        Score(student_pk_id=student_pk, score=value) for _, student_pk, value in entries
    ])
    links = Graph.scores_pk.through
    links.objects.bulk_create([
        links(graph_id=graph_pk, score_id=score.pk)
        for (graph_pk, _, _), score in zip(entries, scores)
    ])
    return scores


def save_imported_scores(updates, inserts, check):
    """Call inside the import transaction, with the source-specific conflict check."""
    if updates:
        owners = Score.objects.filter(pk__in=[cell.pk for cell in updates]).annotate(total=Count('graph'))
        check(not owners.exclude(total=1).exists())
        Score.objects.bulk_update(updates, ['score'])
    if inserts:
        create_scores(inserts)


@transaction.atomic
def update_score_score(lesson_pk, graph_pk, student_pk, value):
    lesson = Lesson.objects.select_for_update().only('class_pk', 'subject_pk', 'date').get(pk=lesson_pk)
    mark = value.upper()
    targets = lesson.graphs_pk.all()
    if mark not in LESSON_MARKS:
        targets = targets.filter(pk=graph_pk)
    columns = dict(targets.values_list('pk', 'label'))
    if int(graph_pk) not in columns:
        raise Graph.DoesNotExist
    if not Student.roster(lesson.class_pk_id, lesson.subject_pk_id, lesson.date).filter(pk=student_pk).exists():
        raise ValidationError('Ученик не входит в группу занятия.')
    student_pk = int(student_pk)
    ids = [pk for pk, label in columns.items() if applies_to_graph(mark, label)]
    if Graph.objects.filter(pk__in=ids).annotate(owners=Count('lesson')).exclude(owners=1).exists():
        raise ValidationError('Графа связана с несколькими занятиями.')
    existing = Score.objects.filter(graph__in=ids, student_pk_id=student_pk).annotate(graph_id=F('graph__pk'))
    by_graph = {score.graph_id: score for score in existing}
    if by_graph:
        if Score.objects.filter(pk__in=[s.pk for s in by_graph.values()]).annotate(
            owners=Count('graph')
        ).exclude(owners=1).exists():
            raise ValidationError('Оценка связана с несколькими графами.')
        Score.objects.filter(pk__in=[score.pk for score in by_graph.values()]).update(score=value)
        for score in by_graph.values():
            score.score = value
    missing = [pk for pk in ids if pk not in by_graph]
    if missing:
        created = create_scores([(pk, student_pk, value) for pk in missing])
        by_graph.update(zip(missing, created))
    return [{'graph_pk': pk, 'score': score_record(by_graph[pk])} for pk in ids]


@transaction.atomic
def update_score_note(graph_pk, student_pk, value):
    graph = Graph.objects.only('pk').get(pk=graph_pk)
    lesson = graph.lesson_set.only('class_pk', 'subject_pk', 'date').get()
    if not Student.roster(lesson.class_pk_id, lesson.subject_pk_id, lesson.date).filter(pk=student_pk).exists():
        raise ValidationError('Ученик не входит в группу занятия.')
    student = Student(pk=student_pk)
    score, created = graph.scores_pk.get_or_create(student_pk=student, defaults={'note': value})
    if not created:
        save_field(score, 'note', value)
    return score_record(score)


@transaction.atomic
def add_penalties(lesson_pk, rows):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 500:
        raise ValidationError('Проверьте количество начислений.')
    lesson = Lesson.objects.select_for_update().only('class_pk', 'subject_pk', 'date').filter(pk=lesson_pk).first()
    if not lesson:
        raise ValidationError('Занятие не найдено.')
    roster = set(Student.roster(lesson.class_pk_id, lesson.subject_pk_id, lesson.date)
                 .values_list('pk', flat=True))
    entries = []
    for row in rows:
        if (not isinstance(row, dict) or type(row.get('student_pk')) is not int
                or row['student_pk'] not in roster or not isinstance(row.get('note'), str)
                or len(row['note']) > 2000):
            raise ValidationError('Проверьте ученика и примечание.')
        entries.append(LessonPenalty(lesson=lesson, student_id=row['student_pk'], note=row['note'].strip()))
    return [dict(pk=e.pk, student_id=e.student_id, note=e.note, cancelled=False, in_memo=e.in_memo)
            for e in LessonPenalty.objects.bulk_create(entries)]


@transaction.atomic
def change_penalty(lesson_pk, student_pk, action, entry_pk=None, value=None):
    lesson = Lesson.objects.select_for_update().only('class_pk', 'subject_pk', 'date').filter(pk=lesson_pk).first()
    if not lesson or not Student.roster(lesson.class_pk_id, lesson.subject_pk_id, lesson.date).filter(pk=student_pk).exists():
        raise ValidationError('Ученик не входит в группу занятия.')
    entries = LessonPenalty.objects.filter(lesson=lesson, student_id=student_pk)
    if action == 'select' and entry_pk is None:
        entry = entries.filter(cancelled=False).first() or LessonPenalty.objects.create(
            lesson=lesson, student_id=student_pk)
    elif action == 'add' and entry_pk is None:
        entry = LessonPenalty.objects.create(lesson=lesson, student_id=student_pk)
    else:
        entry = entries.select_for_update().filter(pk=entry_pk).first()
        if not entry:
            raise ValidationError('Начисление не найдено.')
        if action == 'note' and isinstance(value, str) and len(value) <= 2000:
            entry.note = value
            entry.save(update_fields=['note'])
        elif action == 'memo' and type(value) is bool and not entry.cancelled:
            entry.in_memo = value
            entry.save(update_fields=['in_memo'])
        elif action == 'replace' and type(value) is int and 0 < value < 2**63:
            if (entry.cancelled or not Student.roster(lesson.class_pk_id, lesson.subject_pk_id, lesson.date).filter(pk=value).exists()
                    or LessonPenalty.objects.filter(lesson=lesson, student_id=value, cancelled=False).exists()):
                raise ValidationError('Проверьте выбранного ученика.')
            entry.student_id = student_pk = value
            entry.in_memo = False
            entry.save(update_fields=['student', 'in_memo'])
        elif action in ('cancel', 'restore'):
            entry.cancelled = action == 'cancel'
            entry.in_memo = False
            entry.save(update_fields=['cancelled', 'in_memo'])
        else:
            raise ValidationError('Проверьте действие и длину примечания.')
    return dict(pk=entry.pk, student_id=student_pk, note=entry.note, cancelled=entry.cancelled, in_memo=entry.in_memo)


def create_lesson(subject_pk, class_pk, quarter, copy_lesson_pk=None):
    fields = {'date': date.today() + timedelta(days=1)}
    if copy_lesson_pk:
        fields = Lesson.objects.values(
            'date', 'theme', 'description', 'tasks', 'homework', 'change_notebooks'
        ).get(pk=copy_lesson_pk)
        for task in fields['tasks']:
            task.pop('independent', None)
            task.pop('fileId', None)
            task.pop('recipient_ids', None)
            if 'student_fullname' in task:
                task['student_fullname'] = ''
    lesson = Lesson.objects.create(
        subject_pk=Subject.objects.get(pk=subject_pk),
        class_pk=Class.objects.get(pk=class_pk),
        quarter=quarter,
        **fields,
    )
    return created_record(lesson, graphs_pk=[], files_pk=[], homework_files_pk=[])


@transaction.atomic
def create_lesson_graph(lesson_pk, graph_label):
    lesson = Lesson.objects.select_for_update().only('pk', 'class_pk', 'date').get(pk=lesson_pk)
    marks = {}
    # Prefer the newest non-homework column when older data disagrees.
    rows = lesson.graphs_pk.filter(scores_pk__isnull=False).order_by('pk').values_list(
        'label', 'scores_pk__student_pk_id', 'scores_pk__score'
    )
    for label, student_pk, value in rows:
        if value.upper() in INHERITED_MARKS and applies_to_graph(value, label):
            if label != 'Д/Р' or student_pk not in marks:
                marks[student_pk] = value
    graph = lesson.graphs_pk.create(label=graph_label)
    blocked = set(Freeze.blocked(lesson.class_pk_id, lesson.date)) if marks else set()
    entries = [(graph.pk, pk, value) for pk, value in marks.items()
               if pk not in blocked and applies_to_graph(value, graph_label)]
    scores = create_scores(entries) if entries else []
    result = created_record(graph, scores_pk=[score.pk for score in scores], files_pk=[])
    result['fields']['weight'] = float(WorkWeight.for_label(graph.label))
    result['fields']['scores'] = {
        score.student_pk_id: cell_fields(score.score, '') for score in scores
    }
    return result


def delete_lesson_graph(lesson_pk, graph_label):
    lesson = Lesson.objects.only('pk').get(pk=lesson_pk)
    if Graph.display_label(graph_label) == 'ИК/Р':
        matches = list(lesson.graphs_pk.filter(label__in=['ИКР', 'ИК/Р'])[:2])
        if len(matches) != 1:
            raise ValidationError('Проверьте графы итоговой работы.')
        graph = matches[0]
    else:
        graph = lesson.graphs_pk.get(label=graph_label)
    graph_pk = graph.pk
    graph.delete()
    return graph_pk


@transaction.atomic
def lesson_event(params):
    from .models import LessonEvent
    from interface.programs import cancellation_fields

    def require(ok):
        if not ok:
            raise ValidationError('Проверьте состояние занятия.')

    require(isinstance(params, dict))
    pk, student = params.get('lesson_pk'), params.get('student_id')
    kind, step, note = (params.get(k, '') for k in ('kind', 'step', 'note'))
    require(type(pk) is int and 0 < pk < 2**63 and isinstance(kind, str))
    require(isinstance(step, str) and 0 < len(step) <= 180 and isinstance(note, str) and len(note) <= 2000)
    note = note.strip()
    lesson = Lesson.objects.select_for_update().filter(pk=pk).first()
    require(lesson is not None)
    previous = list(LessonEvent.objects.filter(lesson=lesson).order_by('pk'))
    active = [e for e in previous if not e.kind.startswith('undo_')]
    require(type(params.get('version')) is int and 2 * len(previous) - len(active) == params['version'])
    previous = active
    if kind == 'undo':
        target = params.get('target')
        require(type(target) is int and params.get('confirmed') is True)
        decision = next((e for e in previous if e.pk == target), None)
        require(decision is not None and decision.kind != 'task')
        result = {}
        if decision.student_id:
            require(not any(e.student_id == decision.student_id and e.pk > target for e in previous))
        if decision.kind in ('cancel', 'missed', 'taken'):
            marker = 'Отмена: ' + decision.note
            matches = [name for name in ('theme_fact', 'description')
                       if getattr(lesson, name).partition('\n')[0] == marker]
            require(len(matches) == 1)
            field = matches[0]
            result[field] = getattr(lesson, field).partition('\n')[2]
            Lesson.objects.filter(pk=pk).update(**result)
        if decision.kind == 'new_remark':
            penalty = LessonPenalty.objects.filter(pk=decision.penalty_id, lesson=lesson,
                student_id=decision.student_id, cancelled=False, note=decision.note, in_memo=False).first()
            if penalty:
                penalty.cancelled = True
                penalty.save(update_fields=['cancelled'])
                result['cancelled'] = penalty.pk
        decision.kind = 'undo_' + decision.kind
        decision.save(update_fields=['kind'])
        return dict(result, undone=target)
    require(not cancellation_fields(lesson))
    require(not any(e.kind in ('interrupt', 'cancel', 'missed', 'taken') for e in previous))
    result = {}
    penalty = None
    if kind == 'task':
        require(student is None and note and any(t.get('uuid') == note for t in lesson.tasks))
        require(not any(e.kind == 'task' and e.note == note for e in previous))
    elif kind in ('cancel', 'missed', 'taken', 'interrupt'):
        require(student is None)
        if kind != 'interrupt':
            require(note and len(note) <= 110 and len(note.splitlines()) == 1)
            require(not any(e.kind == 'task' for e in previous))
            require(not any(row.get('checked') for row in lesson.puncts))
            require(not lesson.graphs_pk.filter(scores_pk__score__in=list('12345')).exists())
            field = 'theme_fact' if not lesson.theme_fact.strip() else 'description'
            result[field] = 'Отмена: ' + note
            if field == 'description' and lesson.description:
                result[field] += '\n' + lesson.description
            Lesson.objects.filter(pk=pk).update(**result)
    else:
        require(type(student) is int and 0 < student < 2**63)
        require(Student.roster(lesson.class_pk_id, lesson.subject_pk_id, lesson.date).filter(pk=student).exists())
        history = [e for e in previous if e.student_id == student]
        require(not any(e.kind in ('left', 'director') for e in history))
        stages = ('warn', 'remark', 'memo', 'director')
        if kind != 'left':
            require(kind in stages and stages.index(kind) == len(history))
        if kind in ('remark', 'memo', 'director'):
            entries = LessonPenalty.objects.filter(lesson=lesson, student_id=student, cancelled=False)
            require(entries.count() <= 1)
            penalty = entries.first()
            if kind == 'remark':
                require(note)
                if penalty:
                    require(penalty.note.strip() == note)
                else:
                    penalty = LessonPenalty.objects.create(lesson=lesson, student_id=student, note=note)
                    kind = 'new_remark'
                result['penalty'] = dict(pk=penalty.pk, student_id=student, note=penalty.note,
                                         cancelled=False, in_memo=penalty.in_memo)
            else:
                require(penalty and penalty.pk == history[-1].penalty_id and penalty.note.strip())
                require(penalty.in_memo if kind == 'memo' else params.get('adult') is True)
    event = LessonEvent.objects.create(lesson=lesson, kind=kind, step=step, student_id=student,
                                       penalty=penalty, note=note)
    result['event'] = dict(pk=event.pk, kind=kind, step=step, student_id=student, note=note, penalty_id=event.penalty_id)
    return result

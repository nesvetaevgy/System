import importlib
import json
from datetime import date
from io import StringIO

from django.apps import apps
from django.core.management import call_command, CommandError
from django.test import TestCase

from .models import Class, Lesson, Student, Subject


class JournalTests(TestCase):
    def test_confirmed_pairs_are_local_and_keep_history(self):
        from .management.commands.unify_sixth import reconcile
        from .models import Enrollment, FinalGrade, Freeze, LessonPenalty
        group, other = (Class.objects.create(title=t) for t in ('6А', '6В'))
        info, math = (Subject.objects.create(title=t) for t in ('Информатика', 'Математика'))
        for subject in (info, math):
            subject.classes_pk.add(group, other)

        def pupil(cls, subject, name):
            person = Student.objects.create(class_pk=cls, firstname=name, lastname='Тест', contacts=[])
            person.subjects_pk.add(subject)
            return person

        keep, old = (pupil(group, subject, 'Пример') for subject in (info, math))
        stranger = pupil(other, math, 'Пример')
        extra = Class.objects.create(title='Группа')
        math.classes_pk.add(extra)
        link = Enrollment.objects.create(student=old, group=extra, subject=math)
        for subject in (info, math, math):
            pupil(group, subject, 'Совпадение')
        for person, subject, mark in ((keep, info, '5'), (old, math, 'Н')):
            Freeze.objects.create(student=person, group=group, start=date(2026, 9, 3))
            lesson = Lesson.objects.create(subject_pk=subject, class_pk=group, quarter=1,
                date=date(2026, 9, 1), tasks=[{'recipient_ids': {'Пример': person.pk}}])
            lesson.graphs_pk.create(label='ОТВ').scores_pk.create(student_pk=person, score=mark, note='тест')
        penalty = LessonPenalty.objects.create(student=old, lesson=lesson, cancelled=True)
        final = FinalGrade.objects.create(student_pk=old, subject_pk=math, class_pk=group, year=2026, period='q1', grade=4)
        self.assertEqual(reconcile(group, info, math)[0], 1)
        self.assertTrue(Student.objects.filter(pk=old.pk).exists())
        count, review = reconcile(group, info, math, True)
        self.assertEqual((count, len(review)), (1, 1))
        self.assertEqual(reconcile(group, info, math, True)[0], 0)
        for record in (link, penalty, final, lesson):
            record.refresh_from_db()
        self.assertEqual((link.student_id, penalty.student_id, final.student_pk_id), (keep.pk,) * 3)
        self.assertEqual(lesson.tasks[0]['recipient_ids']['Пример'], keep.pk)
        self.assertEqual(Freeze.objects.get().student_id, keep.pk)
        self.assertEqual(Student.roster(other, math).get(), stranger)
        self.assertEqual(Student.objects.filter(firstname='Совпадение').count(), 3)
        for row in Lesson.objects.all():
            score = row.graphs_pk.get().scores_pk.get()
            self.assertEqual((score.student_pk_id, score.score, score.note),
                             (keep.pk, '5' if row.subject_pk == info else 'Н', 'тест'))

    def test_defaults_are_independent(self):
        group = Class()
        group.desks[0]['lastname'] = 'X'
        self.assertEqual(group.desks[1]['lastname'], '')
        self.assertEqual(Class().desks[0]['lastname'], '')
        self.assertEqual((len(group.desks), len(group.comps)), (31, 14))
        self.assertIsNot(Lesson().tasks, Lesson().tasks)

    def test_merge_math_groups_into_base_class(self):
        migration = importlib.import_module('data.migrations.0012_merge_math_groups')
        base = Class.objects.create(title='6А')
        duplicate = Class.objects.create(title='6А (м)')
        subject = Subject.objects.create(title='Математика')
        subject.classes_pk.add(duplicate)
        student = Student.objects.create(
            class_pk=duplicate, lastname='PRIVATE', contacts=[],
        )
        student.subjects_pk.add(subject)
        lesson = Lesson.objects.create(
            class_pk=duplicate, subject_pk=subject, date=date(2026, 9, 1), quarter=1,
        )

        class Connection:
            alias = 'default'

        class SchemaEditor:
            connection = Connection()

        migration.merge_math_groups(apps, SchemaEditor())

        self.assertFalse(Class.objects.filter(pk=duplicate.pk).exists())
        self.assertEqual(Student.objects.get(pk=student.pk).class_pk, base)
        self.assertEqual(Lesson.objects.get(pk=lesson.pk).class_pk, base)
        self.assertEqual(list(subject.classes_pk.filter(pk=base.pk)), [base])
        # A second run without the duplicate class is a no-op.
        migration.merge_math_groups(apps, SchemaEditor())
        self.assertEqual(Class.objects.filter(title='6А').count(), 1)

    def report(self, *args):
        output = StringIO()
        call_command('journal_report', *args, stdout=output)
        self.assertNotIn('PRIVATE', output.getvalue())
        return json.loads(output.getvalue())

    def test_report(self):
        group = Class.objects.create(title='7А')
        subject = Subject.objects.create(title='Предмет')
        student = Student.objects.create(class_pk=group, lastname='PRIVATE', contacts=[])
        lesson = Lesson.objects.create(
            class_pk=group, subject_pk=subject, date=date(2026, 9, 1), quarter=1, theme='PRIVATE',
        )
        for value in ['5', '4', 'б', 'Б', '', '+']:
            graph = lesson.graphs_pk.create(label='ОТВ')
            graph.scores_pk.create(student_pk=student, score=value, note='PRIVATE')
        summary = self.report('summary', '--class-id', str(group.pk), '--until', '2026-09-01')
        self.assertEqual(summary['grades'], {'4': 1, '5': 1})
        self.assertEqual(summary['average_grade'], 4.5)
        self.assertEqual(summary['marks_by_cell'], {'Б': 2})
        self.assertEqual(summary['other_nonempty_cells'], 1)
        self.assertIsNone(self.report('summary', '--quarter', '2')['average_grade'])
        self.assertEqual(self.report('lessons')['lessons'][0]['score_entries'], 6)
        self.assertEqual(self.report('lessons', '--offset', '1')['lessons'], [])
        self.assertEqual(self.report('catalog')['classes'][0]['id'], group.pk)
        with self.assertRaises(CommandError):
            self.report('lessons', '--limit', '201')


    def test_map_events(self):
        from .services import lesson_event
        from .snapshot import lesson_records
        from .models import LessonPenalty
        from django.core.exceptions import ValidationError
        group = Class.objects.create(title='6Д')
        subject = Subject.objects.create(title='Тест')
        subject.classes_pk.add(group)
        pupil = Student.objects.create(class_pk=group, firstname='Тест', lastname='Пример', contacts=[])
        pupil.subjects_pk.add(subject)
        lesson = Lesson.objects.create(subject_pk=subject, class_pk=group, quarter=1, date=date.today())
        params = dict(lesson_pk=lesson.pk, student_id=pupil.pk, step='Начало')
        def send(kind, version, **kw):
            return lesson_event(dict(params, kind=kind, version=version, **kw))
        with self.assertRaises(ValidationError):
            send('remark', 0, note='Тест')
        send('warn', 0)
        send('remark', 1, note='Тест')
        with self.assertRaises(ValidationError):
            send('remark', 1, note='Тест')
        with self.assertRaises(ValidationError):
            send('memo', 2)
        self.assertEqual(LessonPenalty.objects.count(), 1)
        LessonPenalty.objects.update(in_memo=True)
        send('memo', 2)
        with self.assertRaises(ValidationError):
            send('director', 3)
        send('director', 3, adult=True)
        self.assertEqual(len(lesson_records()[0]['fields']['events']), 4)
        score = lesson.graphs_pk.create(label='ОТВ').scores_pk.create(student_pk=pupil, score='5')
        with self.assertRaises(ValidationError):
            send('missed', 4, student_id=None, note='Тест')
        send('interrupt', 4, student_id=None)
        score.refresh_from_db()
        self.assertEqual(score.score, '5')
        other = Lesson.objects.create(subject_pk=subject, class_pk=group, quarter=1, date=date.today())
        params.update(lesson_pk=other.pk, student_id=None)
        send('missed', 0, note='Причина')
        other.refresh_from_db()
        self.assertEqual(other.theme_fact, 'Отмена: Причина')
        with self.assertRaises(ValidationError):
            send('missed', 1, note='Причина')

        def undo(target, version):
            return send('undo', version, target=target, confirmed=True)
        event = lesson_records()[-1]['fields']['events'][0]
        undo(event['pk'], 1)
        other.refresh_from_db()
        self.assertEqual(other.theme_fact, '')
        other.theme_fact = 'Тема'
        other.description = 'Исходный текст'
        other.save()
        target = send('cancel', 2, note='Перенос')['event']['pk']
        undo(target, 3)
        other.refresh_from_db()
        self.assertEqual(other.description, 'Исходный текст')
        with self.assertRaises(ValidationError):
            undo(target, 4)
        params['student_id'] = pupil.pk
        warning = send('warn', 4)['event']['pk']
        remark = send('remark', 5, note='Пример')['event']['pk']
        with self.assertRaises(ValidationError):
            undo(warning, 6)
        undo(remark, 6)
        self.assertTrue(LessonPenalty.objects.get(lesson=other).cancelled)
        self.assertFalse(LessonPenalty.objects.get(lesson=lesson).cancelled)
        prior = LessonPenalty.objects.create(lesson=other, student=pupil, note='Ранее')
        linked = send('remark', 7, note='Ранее')['event']['pk']
        undo(linked, 8)
        prior.refresh_from_db()
        self.assertFalse(prior.cancelled)

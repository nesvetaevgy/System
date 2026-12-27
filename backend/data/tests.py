import importlib
import json
from datetime import date
from io import StringIO

from django.apps import apps
from django.core.management import call_command, CommandError
from django.test import TestCase

from .models import Class, Lesson, Student, Subject


class JournalTests(TestCase):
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

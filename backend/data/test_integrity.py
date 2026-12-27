from datetime import date

from django.test import TestCase

from .diary_import import Conflict, apply_changes
from .models import Class, Graph, Lesson, Score, Student, Subject, WorkWeight
from .snapshot import journal


class JournalIntegrityTests(TestCase):
    def setUp(self):
        self.group = Class.objects.create(title='10А')
        self.subject = Subject.objects.create(title='Тест')
        self.subject.classes_pk.add(self.group)
        self.student = Student.objects.create(class_pk=self.group, contacts=[])
        self.student.subjects_pk.add(self.subject)
        self.lesson = Lesson.objects.create(subject_pk=self.subject, class_pk=self.group,
                                            quarter=1, date=date(2026, 9, 1))

    def change(self, label, graph=None, before=''):
        return dict(lesson=self.lesson.pk, group=self.group.pk, subject=self.subject.pk,
                    date=self.lesson.date.isoformat(), label=label, graph=graph,
                    cells=[dict(student=self.student.pk, before=before, value='5')])

    def test_late_conflict_rolls_back_new_columns_then_allows_retry(self):
        existing = self.lesson.graphs_pk.create(label='A')
        other = self.lesson.graphs_pk.create(label='B')
        shared = existing.scores_pk.create(student_pk=self.student, score='3')
        other.scores_pk.add(shared)
        changes = [self.change('C'), self.change('A', existing.pk, '3')]
        # A shared cell is rejected after the batch has created its new columns.
        with self.assertRaises(Conflict):
            apply_changes(changes)
        self.assertFalse(Graph.objects.filter(label='C').exists())
        self.assertEqual(self.lesson.graphs_pk.count(), 2)
        self.assertEqual(Score.objects.get().score, '3')

        other.scores_pk.remove(shared)
        apply_changes(changes)
        self.assertEqual(existing.scores_pk.get().score, '5')
        self.assertEqual(self.lesson.graphs_pk.get(label='C').scores_pk.get().score, '5')
        with self.assertRaises(Conflict):
            apply_changes(changes)
        self.assertEqual(Score.objects.count(), 2)
        self.assertEqual(self.lesson.graphs_pk.count(), 3)

    def test_duplicate_student_in_new_column_rejects_entire_batch(self):
        duplicate = self.change('B')
        duplicate['cells'].append(dict(student=self.student.pk, before='', value='2'))
        with self.assertRaises(Conflict):
            apply_changes([self.change('A'), duplicate])
        self.assertFalse(Graph.objects.exists())
        self.assertFalse(Score.objects.exists())

    def test_semester_grade_uses_unrounded_mean_and_current_weights(self):
        self.lesson.graphs_pk.create(label='A').scores_pk.create(student_pk=self.student, score='4')
        second = Lesson.objects.create(class_pk=self.group, subject_pk=self.subject,
                                       date=date(2026, 12, 1), quarter=2)
        second.graphs_pk.create(label='B').scores_pk.create(student_pk=self.student, score='5')
        key = f'2026:{self.group.pk}:{self.subject.pk}:s1'
        WorkWeight.objects.create(label='A', weight='4.1')
        WorkWeight.objects.create(label='B', weight='6.1')
        # 4.598... displays as 4.60, but the grade must still be four.
        self.assertEqual(journal()['finalGrades'], {key: {self.student.pk: 4}})
        WorkWeight.objects.filter(label='A').update(weight='4.0')
        WorkWeight.objects.filter(label='B').update(weight='6.0')
        self.assertEqual(journal()['finalGrades'], {key: {self.student.pk: 5}})
        WorkWeight.objects.filter(label__in=['A', 'B']).update(weight=0)
        self.assertEqual(journal()['finalGrades'], {})

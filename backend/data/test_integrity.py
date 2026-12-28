from datetime import date

from django.test import TestCase

from .diary_import import Conflict, apply_changes, import_lessons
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

    def test_cleanup_removes_only_selected_attendance_columns(self):
        extra = self.lesson.graphs_pk.create(label='ОТВ')
        extra.scores_pk.create(student_pk=self.student, score='Б')
        row = dict(self.change('ОТВ', extra.pk), before={str(self.student.pk): 'Б'})
        result = import_lessons([], [self.change('ИК/Р')], removals=[row])
        self.assertEqual(result['removed'], [extra.pk])
        self.assertEqual(self.lesson.graphs_pk.get().label, 'ИК/Р')
        self.assertEqual(Score.objects.get().score, '5')

    def test_cleanup_rolls_back_on_grades_notes_shared_graphs_and_stale_marks(self):
        extra = self.lesson.graphs_pk.create(label='ОТВ')
        cell = extra.scores_pk.create(student_pk=self.student, score='Н')
        row = dict(self.change('ОТВ', extra.pk), before={str(self.student.pk): 'Н'})
        for value, note in [('5', ''), ('П', ''), ('Н', 'Заметка')]:
            cell.score, cell.note = value, note
            cell.save()
            with self.assertRaises(Conflict):
                import_lessons([], [self.change('ИК/Р')], removals=[row])
            self.assertEqual(self.lesson.graphs_pk.count(), 1)
        cell.note = ''
        cell.save()
        other = Lesson.objects.create(subject_pk=self.subject, class_pk=self.group,
                                      quarter=1, date=date(2026, 9, 2))
        other.graphs_pk.add(extra)
        with self.assertRaises(Conflict):
            import_lessons([], [self.change('ИК/Р')], removals=[row])
        self.assertEqual(self.lesson.graphs_pk.get(), extra)

    def test_missing_lesson_with_marks_is_atomic_and_not_duplicated(self):
        row = dict(lesson=-1, group=self.group.pk, subject=self.subject.pk, date='2026-09-10', quarter=1)
        mark = dict(self.change('A'), **row)
        with self.assertRaises(Conflict):
            import_lessons([row], [mark, self.change('B', before='4')])
        self.assertEqual(Lesson.objects.count(), 1)
        result = import_lessons([row], [mark, dict(mark, label='B')])
        lesson = Lesson.objects.get(pk=result['lessons'][0]['pk'])
        self.assertEqual(lesson.date, date(2026, 9, 10))
        self.assertEqual(lesson.graphs_pk.count(), 2)
        self.assertEqual(lesson.graphs_pk.get(label='A').scores_pk.get().score, '5')
        with self.assertRaises(Conflict):
            import_lessons([row], [mark])
        self.assertEqual(Lesson.objects.count(), 2)

    def test_legacy_control_column_is_reused_and_keeps_its_weight(self):
        old = self.lesson.graphs_pk.create(label='ИКР')
        WorkWeight.objects.update_or_create(label='ИКР', defaults={'weight': 2})
        self.assertEqual(WorkWeight.for_label('ИК/Р'), 2)
        self.assertEqual(journal()['allGraphs'][old.pk]['label'], 'ИК/Р')
        apply_changes([self.change('ИК/Р', old.pk)])
        self.assertEqual(old.scores_pk.get().score, '5')
        with self.assertRaises(Conflict):
            apply_changes([self.change('ИК/Р')])
        self.assertEqual(self.lesson.graphs_pk.count(), 1)

    def test_program_topics_preserve_actual_topic_and_conflicts_rollback(self):
        self.lesson.theme_fact = 'Фактическая'
        self.lesson.save()
        topic = dict(lesson=self.lesson.pk, group=self.group.pk, subject=self.subject.pk,
                     date='2026-09-01', theme='Дроби')
        new = dict(topic, lesson=-1, date='2026-09-02', quarter=1, theme='Уравнения')
        for invalid in ('', ' ', 'x' * 129):
            with self.assertRaises(Conflict):
                import_lessons([], [], [dict(topic, theme=invalid)])
        with self.assertRaises(Conflict):
            import_lessons([new], [self.change('A', before='3')], [topic])
        self.lesson.refresh_from_db()
        self.assertEqual(self.lesson.theme, '')
        saved = import_lessons([new], [], [topic])
        self.assertEqual(saved['lessons'][0]['fields']['theme'], 'Уравнения')
        with self.assertRaises(Conflict):
            import_lessons([], [], [dict(topic, theme='Другое')])
        self.lesson.refresh_from_db()
        self.assertEqual((self.lesson.theme, self.lesson.theme_fact), ('Дроби', 'Фактическая'))
        updated = dict(topic, before='Дроби', theme='Сложение дробей')
        import_lessons([], [], [updated])
        with self.assertRaises(Conflict):
            import_lessons([], [], [dict(updated, theme='Устаревшая')])
        self.lesson.refresh_from_db()
        self.assertEqual((self.lesson.theme, self.lesson.theme_fact), ('Сложение дробей', 'Фактическая'))

    def test_empty_lesson_requires_valid_unique_date_and_group(self):
        row = dict(lesson=-1, group=self.group.pk, subject=self.subject.pk, date='2026-09-03', quarter=1)
        for bad in [dict(row, quarter=0), dict(row, group=-1), dict(row, date='2026-09-01')]:
            with self.assertRaises(Conflict):
                import_lessons([bad], [])
        with self.assertRaises(Conflict):
            import_lessons([row, dict(row, lesson=-2)], [])
        self.assertEqual(import_lessons([row], [])['changes'], [])
        self.assertEqual(Lesson.objects.count(), 2)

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

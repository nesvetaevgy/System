import secrets
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils.timezone import localdate

from data import services
from data.diary_import import apply_changes, Conflict
from data.models import Class, Enrollment, Freeze, Lesson, Student, Subject
from data.snapshot import catalog
from .test_support import SignedInJournal


class CatalogTests(SignedInJournal, TestCase):
    def send(self, action, status=200, **values):
        response = self.client.post('/interface/change_catalog', {'action': action, **values},
                                    content_type='application/json')
        self.assertEqual(response.status_code, status)
        if status == 200:
            return response.json()['result']['pk']

    def setUp(self):
        super().setUp()
        password = secrets.token_urlsafe(24)
        self.user = get_user_model().objects.create_superuser('test', password=password)
        self.send('subject', title='Тест', status=403)
        self.assertEqual(self.client.post('/interface/catalog_access',
                                         {'username': 'test', 'password': password}).status_code, 200)
        self.subject = self.send('subject', title='Тест')
        self.group = self.send('class', title='11А', subject=self.subject)
        self.pair = dict(group=self.group, subject=self.subject)
        self.names = dict(lastname='Ученик', firstname='Тест')
        self.pk = self.send('student', **self.names, **self.pair)

    def test_permissions_validation_and_identity(self):
        self.send('student', **self.names, **self.pair, status=400)
        self.send('class', title='   ', subject=self.subject, status=400)
        self.send('class', title='11а', subject=self.subject, status=400)
        self.send('subject', title='x'*17, status=400)
        self.send('student', pk=self.pk, group=0, subject=self.subject, **self.names, status=400)
        self.send('subject', pk=self.subject, title='Тест 2')
        self.send('class', pk=self.group, title='10В')
        self.send('student', pk=self.pk, **self.pair, firstname='Другой', lastname='Тест')
        self.assertEqual(Subject.objects.get(title='Тест 2').classes_pk.get(title='10В').pk, self.group)
        self.assertEqual(Student.objects.get(firstname='Другой').pk, self.pk)
        self.user.is_superuser = False
        self.user.save()
        self.send('freeze', pk=self.pk, status=403, **self.pair)
        self.assertFalse(Freeze.objects.exists())

    def test_archive_preserves_history_and_links(self):
        from django.contrib import admin
        lesson = Lesson.objects.create(subject_pk_id=self.subject, class_pk_id=self.group, quarter=1, date=localdate())
        graph = lesson.graphs_pk.create(label='ОТВ')
        score = graph.scores_pk.create(student_pk_id=self.pk, score='5')
        for kind, model, pk, title, key in [
            ('class', Class, self.group, '11А', 'allClasses'),
            ('subject', Subject, self.subject, 'Тест', 'allSubjects'),
        ]:
            action = 'archive_' + kind
            self.send(action, pk=pk, title=title, status=400)
            self.send(action, pk=pk, title='Старое', confirmed=True, status=400)
            self.assertEqual(len(catalog()[key]), 1)
            self.send(action, pk=pk, title=title, confirmed=True)
            self.assertEqual(catalog()[key], [])
            if kind == 'class':
                self.assertEqual(catalog()['allSubjects'][0]['fields']['classes_pk'], [])
            self.assertTrue(Student.roster(self.group, self.subject).filter(pk=self.pk).exists())
            self.assertEqual(lesson.graphs_pk.get().scores_pk.get(pk=score.pk).score, '5')
            self.send('enroll', pk=self.pk, status=400, **self.pair)
            admin.site._registry[model].restore(None, model.objects.filter(pk=pk))
            self.assertEqual(catalog()[key][0]['pk'], pk)
            self.assertEqual(catalog()['allSubjects'][0]['fields']['classes_pk'], [self.group])
        self.user.is_superuser = False
        self.user.save()
        self.send('archive_class', pk=self.group, title='11А', confirmed=True, status=403)
        self.assertIsNone(Class.objects.get(pk=self.group).archived_at)

    def test_task_history_and_frozen_awards(self):
        from data.task_points import update_tasks
        lesson = Lesson.objects.create(subject_pk_id=self.subject, class_pk_id=self.group, quarter=1,
                                       date=localdate(), tasks=[dict(student_fullname='Ученик Тест', yokes={'ОТВ': '+1'})])
        self.send('student', pk=self.pk, **self.pair, lastname='Другой', firstname='Тест')
        lesson.refresh_from_db()
        self.assertEqual(lesson.tasks[0]['recipient_ids'], {'Ученик Тест': self.pk})
        self.send('freeze', pk=self.pk, **self.pair)
        with self.assertRaises(ValidationError):
            update_tasks(lesson.pk, [dict(student_fullname='Другой Тест', yokes={'ОТВ': '+2'})])
        with self.assertRaises(ValidationError):
            update_tasks(lesson.pk, [])
        lesson.refresh_from_db()
        self.assertEqual(lesson.tasks[0]['yokes']['ОТВ'], '+1')

    def test_group_scope_and_history(self):
        group = self.send('class', title='6В', subject=self.subject)
        other = self.send('subject', title='Другой', group=self.group)
        self.send('link', pk=group, subject=other)
        self.send('enroll', pk=self.pk, group=self.group, subject=other)
        for _ in range(2):
            self.send('enroll', pk=self.pk, group=group, subject=self.subject)
        self.assertEqual((Student.objects.count(), Enrollment.objects.count()), (1, 1))
        self.assertEqual([x['pk'] for x in catalog()['allClasses']], [group, self.group])
        day = localdate()
        def lesson_for(group):
            lesson = Lesson.objects.create(subject_pk_id=self.subject, class_pk_id=group, quarter=1, date=day)
            return lesson, lesson.graphs_pk.create(label='ОТВ')
        lesson, graph = lesson_for(self.group)
        second, column = lesson_for(group)
        services.update_score_score(lesson.pk, graph.pk, self.pk, '5')
        for _ in range(2):
            self.send('freeze', pk=self.pk, **self.pair)
        self.assertEqual(Freeze.objects.count(), 1)
        self.assertFalse(Student.roster(self.group, other, day).exists())
        services.update_score_score(second.pk, column.pk, self.pk, '4')
        for value in ('2', 'Н', '+1'):
            with self.assertRaises(ValidationError):
                services.update_score_score(lesson.pk, graph.pk, self.pk, value)
        with self.assertRaises(ValidationError):
            services.change_penalty(lesson.pk, self.pk, 'select')
        from data.yandex_import import apply_grades
        homework = lesson.graphs_pk.create(label='Д/Р')
        with self.assertRaises(ValidationError):
            apply_grades(dict(lesson_pk=lesson.pk, graph=homework.pk, date=day.isoformat(), label='Д/Р',
                              cells=[dict(student=self.pk, before='', value='4')], **self.pair))
        self.assertFalse(homework.scores_pk.exists())
        homework.scores_pk.create(student_pk_id=self.pk, score='Н')
        self.assertFalse(services.create_lesson_graph(lesson.pk, 'Р/У')['fields']['scores'])
        change = dict(lesson=lesson.pk, graph=graph.pk, date=day.isoformat(), label='ОТВ',
                      cells=[dict(student=self.pk, before='5', value='3')], **self.pair)
        with self.assertRaises(Conflict):
            apply_changes([change])
        with patch('data.catalog.localdate', return_value=day + timedelta(days=1)):
            self.send('thaw', pk=self.pk, **self.pair)
        with self.assertRaises(Conflict):
            apply_changes([change])
        self.assertEqual(graph.scores_pk.get().score, '5')
        self.assertEqual(column.scores_pk.get().score, '4')
        lesson.date = day + timedelta(days=1)
        lesson.save()
        services.update_score_score(lesson.pk, graph.pk, self.pk, '3')
        self.assertEqual(graph.scores_pk.get().score, '3')

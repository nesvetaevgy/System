from datetime import date
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from xml.etree import ElementTree
from zipfile import ZipFile

from django.test import TestCase

from data.models import Class, Enrollment, Lesson, Student, Subject
from .programs import MIME
from .test_support import SignedInJournal


class ProgramTests(SignedInJournal, TestCase):
    @patch('interface.programs.localdate', return_value=date(2026, 10, 1))
    def test_delivery(self, _today):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(self.settings(JOURNAL_PASSWORD_FILE=root / 'password'))
        subject = Subject.objects.create(title='А & Б')
        other = Subject.objects.create(title='Другой')
        a, b, outsider = [Class.objects.create(title=t) for t in ['6А', '11 ДО', '7Б']]
        subject.classes_pk.add(a, b)
        other.classes_pk.add(a)
        pupil = Student.objects.create(firstname='Тест', lastname='Пример', class_pk=a, contacts=[])
        pupil.subjects_pk.add(subject)
        for group in [a, b]:
            Enrollment.objects.create(student=pupil, group=group, subject=subject)
        stranger = Student.objects.create(firstname='Тест', lastname='Пример', class_pk=outsider, contacts=[])

        def post(**changes):
            params = dict(year=2026, subject=subject.pk, period='q1', group=0)
            return self.client.post('/interface/programs', {**params, **changes})

        def lesson(day, group=a, course=subject, **values):
            return Lesson.objects.create(subject_pk=course, class_pk=group, date=date(2026, 9, day),
                                         quarter=1, **values)

        lesson(1, theme='Карантин')
        lesson(2, theme='Переносимая тема (оТмЕнА)').graphs_pk.create(label='КР')
        moved = lesson(3, theme='Переносимая тема', theme_fact='Иная тема', transfer_reason='Ремонт')
        self.assertEqual(post(group=a.pk).json()['rows'][0][2:], [3, 1, '33%', ''])
        graph = moved.graphs_pk.create(label='ИКР')
        for mark in '22Н':
            graph.scores_pk.create(student_pk=pupil, score=mark)
        lesson(3, theme='Переносимая тема').graphs_pk.add(graph)
        for mark in '+-Н':
            lesson(4).graphs_pk.create(label='ОТВ').scores_pk.create(student_pk=pupil, score=mark)
        empty = lesson(5, theme_fact='Заполнено').graphs_pk.create(label='КР')
        for student in (pupil, stranger):
            empty.scores_pk.create(student_pk=student, score='5')
        lesson(6, course=other, theme='Другое')
        practice = lesson(7, b, theme='Практикум').graphs_pk.create(label='П/Р')
        Lesson.objects.create(subject_pk=subject, class_pk=b, date=date(2026, 10, 2), quarter=1,
                              theme='Будущее')
        data = post().json()
        self.assertEqual(data['rows'], [[1, '6А', 8, 6, '75%', 'ИК/Р - 1;ОТВ - 3;КР - 1'], [2, '11 ДО', 2, 1, '50%', 'П/Р - 1']])
        for message in ['дубль', 'повторная ссылка', 'переноса', 'учтено по расписанию']:
            self.assertIn(message, str(data['notes']))
        self.assertEqual(post(group=b.pk).json()['rows'][0][1:], data['rows'][1][1:])
        self.assertEqual(post(period='q2').json()['rows'][0][2:], [0, 0, '—', ''])
        self.assertEqual(post(group=outsider.pk).status_code, 400)
        self.assertEqual(post(period='s1').status_code, 400)
        # Only explicit cancellation markers matter in the actual topic.
        Lesson.objects.filter(pk=moved.pk).update(theme_fact='Раздел (ОТМЕНА)')
        self.assertEqual(post().json()['rows'][0][3], 5)
        Lesson.objects.filter(pk=moved.pk).update(theme_fact='Новая тема')
        graph.scores_pk.clear()
        for grade in '255':
            practice.scores_pk.create(student_pk=pupil, score=grade)
        self.assertEqual(post().json(), data)
        response = post(version=data['version'])
        self.assertEqual(response['Content-Type'], MIME)
        with ZipFile(BytesIO(response.content)) as book:
            sheet = ElementTree.fromstring(book.read('xl/worksheets/sheet1.xml'))
            self.assertNotIn('Пример', ''.join(sheet.itertext()))
            self.assertIn('А & Б', ''.join(sheet.itertext()))
            self.assertEqual([f.text for f in sheet.findall('.//{*}f')], ['D7/C7', 'D8/C8'])
            self.assertEqual(sheet.findtext('.//{*}c[@r="E7"]/{*}v'), '0.75')
        self.assertEqual(sheet.findtext('.//{*}c[@r="F8"]/{*}is/{*}t'), 'П/Р - 1')
        self.assertTrue(post(version=data['version'], format='pdf').content.startswith(b'%PDF'))
        lesson(8, theme='Без оценок')
        self.assertEqual(post(version=data['version']).status_code, 409)

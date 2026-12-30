from datetime import date
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from xml.etree import ElementTree
from zipfile import ZipFile

from django.test import TestCase

from data.models import Class, Enrollment, Freeze, Lesson, Student, Subject
from .test_support import SignedInJournal


class AnalysisTests(SignedInJournal, TestCase):
    def setUp(self):
        super().setUp()
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(self.settings(JOURNAL_PASSWORD_FILE=root / 'password'))
        self.enterContext(patch('interface.analysis.localdate', return_value=date(2026, 9, 20)))
        self.subject = Subject.objects.create(title='Тест')
        self.group = Class.objects.create(title='6А')
        self.other = Class.objects.create(title='6В')
        self.subject.classes_pk.add(self.group, self.other)
        self.people = []
        for n in range(7):
            pupil = Student.objects.create(lastname=f'Пример{n}', firstname='Тест', class_pk=self.group, contacts=[])
            pupil.subjects_pk.add(self.subject)
            Enrollment.objects.create(student=pupil, group=self.group, subject=self.subject)
            self.people.append(pupil)
        Freeze.objects.create(student=self.people[-1], group=self.group, start=date(2026, 9, 3))
        Freeze.objects.create(student=self.people[0], group=self.group, start=date(2026, 9, 19))

    def lesson(self, day, topic='', quarter=1, **fields):
        return Lesson.objects.create(subject_pk=self.subject, class_pk=self.group, quarter=quarter,
                                     date=date(2026, 9, day), theme=topic, **fields)

    def report(self, **params):
        values = dict(year=2026, subject=self.subject.pk, group=0, period='q1')
        return self.client.post('/interface/analysis', {**values, **params})

    def edit(self, graph, **data):
        return self.client.post('/interface/graph_analysis', dict(lesson_pk=graph.lesson_set.get().pk,
                                graph_pk=graph.pk, **data), content_type='application/json')

    def test_window_and_export(self):
        self.lesson(1, 'Старая')
        first = self.lesson(2, 'Первая').graphs_pk.create(label='КР', in_analysis=True)
        self.assertEqual(self.edit(first).json()['result']['topics'], ['Старая'])
        self.lesson(3, 'Пропуск', description='оТмена')
        self.lesson(4, 'План', theme_fact='Факт', transfer_reason='Перенос')
        self.lesson(5, ' план ')
        self.lesson(6, 'Не здесь', quarter=2)
        self.lesson(6, 'Текст & <тема>')
        self.lesson(7, '  ', theme_fact='Только факт')
        current = self.lesson(8, 'Сама контрольная').graphs_pk.create(label='ОТВ')
        self.lesson(9, 'Позже').graphs_pk.create(label='КР')
        self.lesson(10, 'Отмена').graphs_pk.create(label='КР', in_analysis=True)
        self.lesson(21).graphs_pk.create(label='КР', in_analysis=True)
        state = self.edit(current).json()['result']
        state = self.edit(current, version=state['version'], included=True).json()['result']
        self.assertEqual(state['topics'], ['План', 'Текст & <тема>'])
        self.assertEqual(state['notice'], 'Не заполнено поле «Тема по программе»: 07.09.')
        self.assertEqual(self.edit(current, version=state['version'], selected=['Факт']).status_code, 400)
        self.edit(current, version=state['version'], selected=state['topics'])
        self.assertEqual(self.edit(current).json()['result']['selected'], state['topics'])
        for pupil, value in zip(self.people, ['2', '2', '5', '4', 'Н', '']):
            current.scores_pk.create(student_pk=pupil, score=value)
        current.scores_pk.create(student_pk=self.people[0], score='2')
        data = self.report().json()
        self.assertEqual(len(data['rows']), 1)
        row = data['rows'][0]
        self.assertEqual(row[:6], ['6А', 6, 4, 1, 1, 0])
        self.assertEqual(row[6], '2: Пример0 Тест, Пример1 Тест')
        self.assertEqual(row[7:11], ['66,67%', '50,00%', '1) План\n2) Текст & <тема>', row[6][3:]])
        with ZipFile(BytesIO(self.report(version=data['version'], format='xlsx').content)) as book:
            cells = ElementTree.fromstring(book.read('xl/worksheets/sheet1.xml')).findall('.//{*}row')[-1]
            self.assertEqual(cells[7].findtext('{*}f'), 'C4/B4')
            self.assertEqual(cells[8].findtext('{*}v'), '0.5')
            self.assertEqual(cells[9].findtext('{*}is/{*}t'), row[9])
        current.scores_pk.create(student_pk=self.people[0], score='4')
        self.assertEqual(self.report(version=data['version'], format='xlsx').status_code, 409)
        self.assertEqual(self.report().json()['rows'], [])

    def test_strict_boundaries_on_same_date(self):
        self.lesson(1, 'До предыдущей')
        self.lesson(2, 'После предыдущей', first_lesson=False)
        self.lesson(2, 'Предыдущая', last_lesson=False).graphs_pk.create(label='КР', in_analysis=True)
        self.lesson(3, 'После текущей', first_lesson=False)
        lesson = self.lesson(3, 'Контрольная', first_lesson=False, last_lesson=False)
        current = lesson.graphs_pk.create(label='КР', in_analysis=True)
        self.lesson(3, 'До текущей', last_lesson=False)
        self.lesson(4, 'Позже')
        state = self.edit(current).json()['result']
        self.assertEqual(state['topics'], ['После предыдущей', 'До текущей'])
        self.assertEqual(self.edit(current, version=state['version'], selected=['Контрольная']).status_code, 400)
        second = lesson.graphs_pk.create(label='КР2', in_analysis=True)
        self.assertEqual(self.edit(second).json()['result']['topics'], [])
        self.lesson(3, 'Неизвестный порядок')
        state = self.edit(current).json()['result']
        self.assertEqual(state['topics'], [])
        self.assertIn('порядок', state['notice'])

    def test_lowest_in_preview_and_xlsx(self):
        graph = self.lesson(7).graphs_pk.create(label='КР', in_analysis=True)
        for marks, expected in [
            ('5555Н', ''), ('Н', ''),
            ('4545Н', 'Пример0 Тест, Пример2 Тест'),
            ('5343Н', 'Пример1 Тест, Пример3 Тест'),
            ('2523Н', 'Пример0 Тест, Пример2 Тест'),
        ]:
            with self.subTest(marks=marks):
                graph.scores_pk.clear()
                for pupil, mark in zip(self.people, [*marks, '']):
                    graph.scores_pk.create(student_pk=pupil, score=mark)
                data = self.report().json()
                row = data['rows'][0]
                self.assertEqual(row[10], expected)
                self.assertEqual(row[2], len(marks) - 1)
                self.assertEqual(row[3], marks.count('5'))
                if marks == '5555Н':
                    self.assertEqual(row[7:9], ['66,67%', '100,00%'])
                with ZipFile(BytesIO(self.report(version=data['version'], format='xlsx').content)) as book:
                    sheet = ElementTree.fromstring(book.read('xl/worksheets/sheet1.xml'))
                    cell = sheet.find(".//{*}c[@r='K4']")
                    self.assertEqual(cell.findtext('{*}is/{*}t'), row[10])

    def test_order_and_empty(self):
        self.assertFalse(self.report().json()['rows'])
        lesson = self.lesson(7)
        lesson.graphs_pk.create(label='КР', in_analysis=True).scores_pk.create(student_pk=self.people[0], score='5')
        graph = lesson.graphs_pk.create(label='ВКР', in_analysis=True)
        row = self.report().json()['rows'][0]
        self.assertEqual(row[2], 0)
        self.assertEqual(row[8:11], ['—', 'Не заполнено', ''])
        for pupil in self.people[:2]:
            graph.scores_pk.create(student_pk=pupil, score='4')
        self.assertEqual(self.report().json()['rows'][0][10], 'Пример0 Тест, Пример1 Тест')
        self.lesson(7).graphs_pk.create(label='ПР', in_analysis=True)
        self.assertFalse(self.report().json()['rows'])

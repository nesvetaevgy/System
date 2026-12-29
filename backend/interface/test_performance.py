from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import ZipFile

from django.test import TestCase

from data.models import Class, Enrollment, FinalGrade, Freeze, Lesson, Student, Subject
from .performance import MIME, indicators
from .test_support import SignedInJournal


class PerformanceTests(SignedInJournal, TestCase):
    def test_examples(self):
        self.assertEqual(indicators([5]*3 + [4]*9), [4.25, 100, 100, 73])
        self.assertEqual(indicators([1, 2, 2, 3, 4, 5]), [2.83, 50, 33.33, 39.33])
        self.assertEqual(indicators([]), ['—']*4)

    def test_snapshot(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(self.settings(JOURNAL_PASSWORD_FILE=root / 'password'))
        (root / '.memo.json').write_text('{"teacher":"Учитель <А>"}', encoding='utf8')
        subject = Subject.objects.create(title='А & Б')
        other = Subject.objects.create(title='В')
        a, b, senior = [Class.objects.create(title=t) for t in ['6А', '6В', '11 ДО']]
        subject.classes_pk.add(a, b, senior)
        other.classes_pk.add(a)
        params = dict(year=2026, subject=subject.pk, period='q1', group=0)

        def post(**changes):
            return self.client.post('/interface/performance', {**params, **changes})

        for grade in (2, 2, 5, None):
            pupil = Student.objects.create(firstname='Тест', lastname='Пример', class_pk=a, contacts=[])
            pupil.subjects_pk.add(subject, other)
            if grade:
                FinalGrade.objects.create(class_pk=a, subject_pk=subject, student_pk=pupil,
                                          grade=grade, year=2026, period='q1')
        for group in (a, b, senior):
            Enrollment.objects.create(student=pupil, group=group, subject=subject)
        Freeze.objects.create(student=pupil, group=a, start='2026-09-10')
        for course, group, period, year in [(other, a, 'q1', 2026), (subject, a, 'q2', 2026),
                                            (subject, senior, 's1', 2026), (subject, a, 'q1', 2025)]:
            FinalGrade.objects.create(class_pk=group, subject_pk=course, student_pk=pupil,
                                      grade=4, year=year, period=period)
        preview = post().json()
        self.assertEqual(preview['rows'], [
            ['6А', '1-я четверть', 4, 1, 0, 0, 2, 0, 0, 0, 0, 1, 3, 33.33, 33.33, 44],
            ['6В', '1-я четверть', 1, 0, 0, 0, 0, 0, 0, 0, 0, 1, *(['—']*4)]])
        self.assertIn('заморожены', preview['notes'][0])
        self.assertIn('других группах', preview['notes'][1])
        self.assertEqual(post(period='s1').json()['rows'][0][-4:], [4, 100, 100, 64])
        self.assertEqual(post(group=a.pk).json()['rows'], preview['rows'][:1])
        for bad in [dict(period='q5'), dict(group=senior.pk), dict(subject=other.pk, group=b.pk)]:
            self.assertEqual(post(**bad).status_code, 400)
        for day, topic in [(1, 'Отмена'), (2, 'Дроби')]:
            Lesson.objects.create(subject_pk=subject, class_pk=a, date=f'2026-09-0{day}', quarter=1,
                                  theme_fact=topic, transfer_reason='Смещено')
        with ZipFile(BytesIO(post(version=preview['version']).content)) as archive:
            self.assertEqual(archive.read('mimetype').decode(), MIME)
            xml = archive.read('content.xml')
            self.assertNotIn('Пример'.encode(), xml)
            rows = ElementTree.fromstring(xml).findall('.//{*}table-row')
            self.assertEqual(rows[1][0][0].text, preview['title'])
            self.assertEqual(len(rows), 8)
            for actual, expected in zip(rows[4::2], preview['rows']):
                self.assertEqual([cell[0].text for cell in actual], [str(v).replace('.', ',') for v in expected])
        FinalGrade.objects.create(student_pk=pupil, class_pk=a, subject_pk=subject,
                                  year=2026, period='q1', grade=5)
        self.assertEqual(post(version=preview['version']).status_code, 409)

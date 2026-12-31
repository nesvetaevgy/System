import re

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django_jsonform.models.fields import JSONField


def default_desks():
    return [{'lastname': ''} for _ in range(3 * 2 * 5 + 1)]


def default_comps():
    return [{'lastname': ''} for _ in range(8 + 5 + 1)]


def class_order():
    from django.db.models.functions import Cast, Lower, Trim
    title = Trim('title')
    return (
        models.Case(models.When(title__regex=r'^\s*[0-9]', then=0), default=1),
        Cast(title, models.IntegerField()),
        Lower(models.Func(title, models.Value('0123456789 -–«»"'), function='LTRIM')),
        'title', 'pk',
    )


class Class(models.Model):
    class Meta:
        verbose_name = 'класс'
        verbose_name_plural = 'Классы'

    title = models.CharField(max_length=8)
    archived_at = models.DateTimeField('В архиве с', null=True, editable=False)
    desks = models.JSONField(default=default_desks)
    comps = models.JSONField(default=default_comps)
    schedule = models.CharField(max_length=8, blank=True)

    def __str__(self):
        return self.title


class Subject(models.Model):
    class Meta:
        verbose_name = 'предмет'
        verbose_name_plural = 'Предметы'
        ordering = (models.F('sort_order').asc(nulls_last=True), 'title', 'pk')

    title = models.CharField(max_length=16)
    archived_at = models.DateTimeField('В архиве с', null=True, editable=False)
    sort_order = models.PositiveIntegerField(
        'Порядок', null=True, blank=True,
        help_text='Меньшие номера идут первыми. Без номера — в конце по алфавиту.',
    )
    classes_pk = models.ManyToManyField(to=Class)

    def __str__(self):
        return self.title


class Student(models.Model):
    class Meta:
        verbose_name = 'ученик'
        verbose_name_plural = 'Ученики'

    subjects_pk = models.ManyToManyField(to=Subject)
    class_pk = models.ForeignKey(to=Class, on_delete=models.CASCADE)
    lastname = models.CharField(max_length=16)
    firstname = models.CharField(max_length=16)
    patronymic = models.CharField(max_length=16, blank=True)
    description = models.TextField(blank=True)
    his_egely = models.BooleanField(default=False)
    his_lovely = models.BooleanField(default=False)
    his_dumby = models.BooleanField(default=False)
    his_risky = models.BooleanField(default=False)
    contacts = JSONField(schema={
        'type': 'list',
        'items': {
            'type': 'dict',
            'keys': {
                'title': {
                    'type': 'string',
                    'title': "Сервис",
                    'choices': [
                        "Макс",
                        "Вконакте",
                        "Телеграм",
                        "Телефон"
                    ]
                },
                'href': {
                    'type': 'string',
                    'format': 'uri',
                    'title': "Ссылка"
                }
            }
        }
    })

    def __str__(self):
        return f"{self.class_pk.title} {self.lastname} {self.firstname}"


    @classmethod
    def roster(cls, group, subject, day=None):
        primary = models.Q(class_pk_id=group, subjects_pk=subject)
        extra = models.Q(enrollments__group_id=group, enrollments__subject_id=subject)
        rows = cls.objects.filter(primary | extra).distinct()
        if day is not None:
            rows = rows.exclude(pk__in=Freeze.blocked(group, day))
        return rows


class Freeze(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    group = models.ForeignKey(Class, on_delete=models.CASCADE)
    start = models.DateField()
    end = models.DateField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('group', 'student'), condition=models.Q(end=None),
                                                name='one_active_freeze')]

    @classmethod
    def blocked(cls, group, day):
        periods = models.Q(end=None) | models.Q(start__lte=day, end__gt=day)
        return cls.objects.filter(periods, group_id=group).values_list('student_id', flat=True)


class Enrollment(models.Model):
    student = models.ForeignKey(Student, related_name='enrollments', on_delete=models.CASCADE)
    group = models.ForeignKey(Class, verbose_name='Класс', on_delete=models.CASCADE)
    subject = models.ForeignKey(Subject, verbose_name='Предмет', on_delete=models.CASCADE)

    class Meta:
        verbose_name = 'дополнительная группа'
        verbose_name_plural = 'Дополнительные классы и группы'
        constraints = [models.UniqueConstraint(fields=('student', 'group', 'subject'), name='unique_enrollment')]

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.group_id and self.subject_id and not Subject.objects.filter(
            pk=self.subject_id, classes_pk=self.group_id
        ).exists():
            raise ValidationError('Сначала добавьте этот класс к предмету.')

    def __str__(self):
        return f'{self.group} · {self.subject}'


def weight_field(**kwargs):
    return models.DecimalField('Вес', max_digits=3, decimal_places=1,
                               validators=[MinValueValidator(0), MaxValueValidator(10)], **kwargs)


class WorkWeight(models.Model):
    label = models.CharField('Вид работы', max_length=8, unique=True)
    weight = weight_field(default=1)

    class Meta:
        verbose_name = 'вес вида работы'
        verbose_name_plural = 'Веса видов работ'
        ordering = ('label',)

    def __str__(self):
        return self.label

    @staticmethod
    def key(label):
        label = label.strip().upper()
        return {'ПР': 'П Р', 'C/Р': 'С/Р'}.get(label, label)

    def clean(self):
        self.label = self.key(self.label)

    @classmethod
    def defaults(cls):
        return dict(cls.objects.values_list('label', 'weight'))

    @classmethod
    def for_label(cls, label, defaults=None):
        weights = cls.defaults() if defaults is None else defaults
        key = cls.key(label)
        if key in ('ИКР', 'ИК/Р'):
            return weights.get(key, weights.get('ИК/Р' if key == 'ИКР' else 'ИКР', 1))
        return weights.get(key, 1)


class FinalGrade(models.Model):
    PERIODS = [(f'q{i}', f'{i} четверть') for i in range(1, 5)] + [('s1', '1 семестр'), ('s2', '2 семестр')]
    class_pk = models.ForeignKey(Class, on_delete=models.CASCADE, verbose_name='Класс')
    subject_pk = models.ForeignKey(Subject, on_delete=models.CASCADE, verbose_name='Предмет')
    student_pk = models.ForeignKey(Student, on_delete=models.CASCADE, verbose_name='Ученик')
    year = models.PositiveSmallIntegerField('Начало учебного года')
    period = models.CharField('Период', max_length=2, choices=PERIODS)
    grade = models.PositiveSmallIntegerField('Итог', choices=[(i, str(i)) for i in range(1, 6)])

    class Meta:
        verbose_name = 'итоговая оценка'
        verbose_name_plural = 'Итоговые оценки'
        constraints = [
            models.UniqueConstraint(fields=('class_pk', 'subject_pk', 'student_pk', 'year', 'period'),
                                    name='unique_student_period_grade'),
        ]

    @staticmethod
    def uses_semesters(title):
        return bool(re.match(r'^1[01](?!\d)', title.strip()))

    def __str__(self):
        return f'{self.student_pk} · {self.get_period_display()} · {self.grade}'


class Score(models.Model):
    class Meta:
        verbose_name = 'оценка'
        verbose_name_plural = 'Оценки'

    student_pk = models.ForeignKey(to=Student, on_delete=models.CASCADE)
    score = models.CharField(max_length=1, blank=True)
    note = models.TextField(blank=True)
    # Legacy column kept for compatibility with existing databases; calculation uses WorkWeight.
    weight = weight_field(null=True, blank=True, help_text='Пусто — использовать вес графы.')

    def __str__(self):
        return f'{self.student_pk} · {self.score or "—"} (№{self.pk})'


class File(models.Model):
    class Meta:
        verbose_name = 'файл'
        verbose_name_plural = 'Файлы'

    file = models.FileField()

    def __str__(self):
        return self.file.name


class Graph(models.Model):
    @staticmethod
    def display_label(label):
        return 'ИК/Р' if label == 'ИКР' else label

    class Meta:
        verbose_name = 'графа'
        verbose_name_plural = 'Графы'

    label = models.CharField(max_length=8)
    scores_pk = models.ManyToManyField(to=Score, blank=True)
    files_pk = models.ManyToManyField(to=File, blank=True)
    critics = models.JSONField(default=list, blank=True)
    in_analysis = models.BooleanField(default=False, editable=False)
    problem_topics = models.JSONField(default=list, editable=False)
    note = models.TextField(blank=True)
    # Legacy column kept for compatibility with existing databases; weight comes from WorkWeight.
    weight = weight_field()

    def save(self, *args, **kwargs):
        if self._state.adding and self.weight is None:
            self.weight = 1
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.label} · №{self.pk}'


class Lesson(models.Model):
    class Meta:
        verbose_name = 'занятие'
        verbose_name_plural = 'Занятия'

    subject_pk = models.ForeignKey(to=Subject, on_delete=models.CASCADE)
    class_pk = models.ForeignKey(to=Class, on_delete=models.CASCADE)
    quarter = models.SmallIntegerField()
    graphs_pk = models.ManyToManyField(to=Graph, blank=True)
    date = models.DateField()
    theme = models.CharField(max_length=128, blank=True)
    transfer_reason = models.TextField('Возможная причина переноса', blank=True, null=True)
    theme_fact = models.CharField(max_length=128, blank=True)
    themes_repeat = models.TextField(blank=True) # deprecated
    description = models.TextField(blank=True)
    files_pk = models.ManyToManyField(to=File, blank=True)
    tasks = models.JSONField(default=list)
    homework = models.TextField(blank=True)
    homework_files_pk = models.ManyToManyField(File, blank=True, related_name='homework_lessons',
                                                verbose_name='Файлы домашнего задания')
    pick_notebooks = models.BooleanField(default=False)
    change_notebooks = models.BooleanField(default=False)
    first_lesson = models.BooleanField(default=True)
    last_lesson = models.BooleanField(default=True)
    puncts = models.JSONField(default=list)

    def __str__(self):
        return f'{self.date:%d.%m.%Y} · {self.class_pk} · {self.subject_pk}'


class LessonPenalty(models.Model):
    """One teacher-entered minus point. Undo keeps its own observation."""
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE)
    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    note = models.TextField(blank=True, max_length=2000)
    cancelled = models.BooleanField(default=False)
    in_memo = models.BooleanField(default=False, db_default=False, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)


class Theme(models.Model):
    class Meta:
        verbose_name = 'тема'
        verbose_name_plural = 'Темы'

    subject_pk = models.ForeignKey(to=Subject, on_delete=models.CASCADE)
    class_number = models.CharField(max_length=2)
    number = models.SmallIntegerField()
    title = models.CharField(max_length=128)
    hours_total = models.FloatField()
    hours_control = models.FloatField(default=0, blank=True)
    hours_practice = models.FloatField(default=0, blank=True)
    resource = models.CharField(max_length=64, blank=True)

    def __str__(self):
        return self.title


class LessonEvent(models.Model):
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE)
    student = models.ForeignKey(Student, null=True, on_delete=models.PROTECT)
    penalty = models.ForeignKey(LessonPenalty, null=True, on_delete=models.SET_NULL)
    step = models.CharField(max_length=180)
    kind = models.CharField(max_length=20)
    note = models.TextField(blank=True)

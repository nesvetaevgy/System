import re

from django import forms
from django.contrib import admin
from django.db.models import Count, Exists, F, OuterRef, Q
from django.urls import reverse
from django.utils.html import format_html

from .models import Class, Enrollment, File, Graph, Lesson, Score, Student, Subject, Theme, WorkWeight, class_order

admin.site.site_url = 'http://127.0.0.1/'


@admin.register(WorkWeight)
class WorkWeightAdmin(admin.ModelAdmin):
    list_display = ('label', 'weight')
    list_editable = ('weight',)


LABELS = {
    'title': 'Название', 'class_pk': 'Класс', 'classes_pk': 'Классы', 'subject_pk': 'Предмет',
    'subjects_pk': 'Предметы', 'lastname': 'Фамилия', 'firstname': 'Имя', 'patronymic': 'Отчество',
    'description': 'Описание', 'contacts': 'Контакты', 'schedule': 'Расписание', 'desks': 'Парты',
    'comps': 'Компьютеры', 'date': 'Дата', 'quarter': 'Четверть', 'theme': 'Тема по программе',
    'theme_fact': 'Фактическая тема', 'graphs_pk': 'Графы', 'scores_pk': 'Оценки', 'files_pk': 'Файлы',
    'student_pk': 'Ученик', 'score': 'Оценка', 'note': 'Заметка', 'label': 'Обозначение',
    'homework': 'Домашнее задание', 'file': 'Файл', 'tasks': 'Задания', 'puncts': 'Пункты урока',
    'first_lesson': 'Первое занятие', 'last_lesson': 'Последнее занятие',
    'pick_notebooks': 'Сбор тетрадей', 'change_notebooks': 'Обмен тетрадями',
    'class_number': 'Параллель', 'number': 'Номер', 'hours_total': 'Всего часов',
    'hours_control': 'Контрольные часы', 'hours_practice': 'Практические часы', 'resource': 'Ресурс',
    'critics': 'Критерии',
}


class LocalizedFilter:
    def __init__(self, field, *args, **kwargs):
        super().__init__(field, *args, **kwargs)
        self.title = LABELS.get(field.name, self.title)


class JournalChoices(LocalizedFilter, admin.AllValuesFieldListFilter):
    pass


class RelatedFilter(LocalizedFilter, admin.RelatedOnlyFieldListFilter):
    pass


class JournalAdmin(admin.ModelAdmin):
    def changelist_view(self, request, extra_context=None):
        context = {'title': self.model._meta.verbose_name_plural, **(extra_context or {})}
        return super().changelist_view(request, context)


    list_per_page = 40
    save_on_top = True
    empty_value_display = '—'

    def get_search_results(self, request, queryset, search_term):
        # SQLite LIKE ignores case only for ASCII. Escape user text before Unicode matching.
        if not search_term or not self.search_fields:
            return queryset, False
        for word in search_term.split():
            condition = Q()
            for field in self.search_fields:
                if field == '=pk':
                    if word.isascii() and word.isdecimal() and len(word) <= 18:
                        condition |= Q(pk=int(word))
                else:
                    condition |= Q(**{field + '__iregex': re.escape(word)})
            queryset = queryset.filter(condition)
        return queryset, True

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name in LABELS:
            kwargs['label'] = LABELS[db_field.name]
        return super().formfield_for_dbfield(db_field, request, **kwargs)


class ClassForm(forms.ModelForm):
    subjects = forms.ModelMultipleChoiceField(
        label='Предметы', queryset=Subject.objects.all(), required=False,
        widget=forms.CheckboxSelectMultiple, help_text='Выберите, в каких журналах показывать класс.')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.initial['subjects'] = list(self.instance.subject_set.values_list('pk', flat=True))


class CatalogAdmin(JournalAdmin):
    actions = ['restore']
    list_filter = (('archived_at', admin.EmptyFieldListFilter),)

    @admin.action(permissions=['change'], description='Вернуть из архива в журнал')
    def restore(self, request, queryset):
        queryset.filter(archived_at__isnull=False).update(archived_at=None)


@admin.register(Class)
class ClassAdmin(CatalogAdmin):
    form = ClassForm
    list_display = ('name', 'pupils', 'subjects')
    search_fields = ('title',)
    def get_ordering(self, request):
        return class_order()

    fieldsets = (
        (None, {'fields': ('title', 'subjects', 'schedule')}),
        ('Рассадка', {'classes': ('collapse',), 'fields': ('desks', 'comps')}),
    )

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        if 'subjects' in form.base_fields:
            form.base_fields['subjects'].disabled = not request.user.has_perm('data.change_subject')
        return form

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        if request.user.has_perm('data.change_subject') and 'subjects' in form.changed_data:
            form.instance.subject_set.set(form.cleaned_data['subjects'])

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            size=Count('student', distinct=True) + Count('enrollment__student', distinct=True,
                filter=~Q(enrollment__student__class_pk=F('pk')))
        ).prefetch_related('subject_set')

    @admin.display(description='Класс', ordering='title')
    def name(self, obj):
        return obj.title

    @admin.display(description='Ученики', ordering='size')
    def pupils(self, obj):
        return format_html('<a href="{}?group={}">Список ({})</a>',
                           reverse('admin:data_student_changelist'), obj.pk, obj.size)

    @admin.display(description='Предметы')
    def subjects(self, obj):
        return ', '.join(item.title for item in obj.subject_set.all())


@admin.register(Subject)
class SubjectAdmin(CatalogAdmin):
    search_fields = ('title',)
    list_display = ('name', 'sort_order', 'groups')
    list_editable = ('sort_order',)
    filter_horizontal = ('classes_pk',)

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related('classes_pk')

    @admin.display(description='Предмет', ordering='title')
    def name(self, obj):
        return obj.title

    @admin.display(description='Классы')
    def groups(self, obj):
        return ', '.join(group.title for group in obj.classes_pk.all())


class StudentForm(forms.ModelForm):
    class Meta:
        model = Student
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if 'contacts' in self.fields:
            self.fields['contacts'].required = False

    def clean_contacts(self):
        return self.cleaned_data['contacts'] or []


class GroupFilter(admin.SimpleListFilter):
    title = 'Класс'
    parameter_name = 'group'

    def lookups(self, request, model_admin):
        return Class.objects.order_by(*class_order()).values_list('pk', 'title')

    def queryset(self, request, queryset):
        if self.value():
            if not self.value().isdecimal() or len(self.value()) > 18:
                return queryset.none()
            return queryset.filter(Q(class_pk=self.value()) | Q(enrollments__group=self.value())).distinct()
        return queryset


class SubjectFilter(admin.SimpleListFilter):
    title = 'Предмет'
    parameter_name = 'subject'

    def lookups(self, request, model_admin):
        return Subject.objects.values_list('pk', 'title')

    def queryset(self, request, queryset):
        subject = self.value()
        group = request.GET.get('group')
        if not subject:
            return queryset
        if any(value and (not value.isdecimal() or len(value) > 18) for value in (subject, group)):
            return queryset.none()
        if group:
            return queryset.filter(pk__in=Student.roster(group, subject))
        return queryset.filter(Q(subjects_pk=subject) | Q(enrollments__subject=subject)).distinct()


class NameMatchFilter(admin.SimpleListFilter):
    title = 'Проверка записей'
    parameter_name = 'same_name'

    def lookups(self, request, model_admin):
        return [('1', 'Одинаковые ФИО, разные ID')]

    def queryset(self, request, queryset):
        if self.value() == '1':
            others = Student.objects.filter(**{
                field: OuterRef(field) for field in ('firstname', 'lastname', 'patronymic')
            }).exclude(pk=OuterRef('pk'))
            return queryset.filter(Exists(others))
        return queryset


class EnrollmentInline(admin.TabularInline):
    model = Enrollment
    extra = 1


@admin.register(Student)
class StudentAdmin(JournalAdmin):
    inlines = (EnrollmentInline,)
    form = StudentForm
    list_display = ('name', 'id', 'group', 'subjects')
    search_fields = ('lastname', 'firstname', 'patronymic', 'class_pk__title', 'enrollments__group__title', '=pk')
    search_help_text = 'Фамилия, имя или класс'
    ordering = ('lastname', 'firstname')
    list_filter = (GroupFilter, NameMatchFilter, SubjectFilter)
    filter_horizontal = ('subjects_pk',)
    fieldsets = (
        (None, {'fields': (('lastname', 'firstname'), 'patronymic', 'class_pk', 'subjects_pk')}),
        ('Дополнительно', {'classes': ('collapse',), 'fields': ('description', 'contacts')}),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('class_pk').prefetch_related(
            'subjects_pk', 'enrollments__group', 'enrollments__subject').distinct()

    @admin.display(description='Ученик', ordering='lastname')
    def name(self, obj):
        return f'{obj.lastname} {obj.firstname}'

    @admin.display(description='Класс', ordering='class_pk__title')
    def group(self, obj):
        return ', '.join(dict.fromkeys([obj.class_pk.title, *(e.group.title for e in obj.enrollments.all())]))

    @admin.display(description='Предметы')
    def subjects(self, obj):
        return ', '.join([*(item.title for item in obj.subjects_pk.all()), *map(str, obj.enrollments.all())])


@admin.register(Lesson)
class LessonAdmin(JournalAdmin):
    list_display = ('lesson', 'topic', 'term')
    search_fields = ('theme', 'theme_fact', 'class_pk__title', 'subject_pk__title')
    list_filter = (('class_pk', RelatedFilter), ('subject_pk', RelatedFilter), ('quarter', JournalChoices))
    date_hierarchy = 'date'
    ordering = ('-date', '-pk')
    list_select_related = ('subject_pk', 'class_pk')
    autocomplete_fields = ('graphs_pk', 'files_pk', 'homework_files_pk')
    exclude = ('themes_repeat', 'tasks', 'puncts')

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name == 'quarter':
            return forms.TypedChoiceField(label='Четверть', choices=[(n, n) for n in range(1, 5)], coerce=int)
        return super().formfield_for_dbfield(db_field, request, **kwargs)

    @admin.display(description='Дата · Класс · Предмет', ordering='date')
    def lesson(self, obj):
        return str(obj)

    @admin.display(description='Тема')
    def topic(self, obj):
        return obj.theme_fact or obj.theme

    @admin.display(description='Четверть', ordering='quarter')
    def term(self, obj):
        return obj.quarter


@admin.register(Graph)
class GraphAdmin(JournalAdmin):
    exclude = ('note', 'weight')
    list_display = ('column', 'lessons')
    list_filter = (('lesson__class_pk', RelatedFilter), ('lesson__subject_pk', RelatedFilter))
    search_fields = ('label', 'lesson__theme', 'lesson__class_pk__title', '=pk')
    autocomplete_fields = ('scores_pk', 'files_pk')
    ordering = ('-pk',)

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related('lesson_set__class_pk', 'lesson_set__subject_pk')

    @admin.display(description='Графа', ordering='label')
    def column(self, obj):
        return str(obj)

    @admin.display(description='Занятия')
    def lessons(self, obj):
        return ', '.join(map(str, obj.lesson_set.all()))


@admin.register(Score)
class ScoreAdmin(JournalAdmin):
    exclude = ('note', 'weight')
    list_display = ('pupil', 'grade', 'columns')
    list_filter = (('student_pk__class_pk', RelatedFilter), ('score', JournalChoices))
    autocomplete_fields = ('student_pk',)
    search_fields = ('student_pk__lastname', 'student_pk__firstname', 'graph__label', '=pk')
    ordering = ('-pk',)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('student_pk__class_pk').prefetch_related('graph_set')

    @admin.display(description='Ученик', ordering='student_pk__lastname')
    def pupil(self, obj):
        return obj.student_pk

    @admin.display(description='Оценка', ordering='score')
    def grade(self, obj):
        return obj.score

    @admin.display(description='Графы')
    def columns(self, obj):
        return ', '.join(map(str, obj.graph_set.all()))


@admin.register(File)
class FileAdmin(JournalAdmin):
    search_fields = ('file',)


@admin.register(Theme)
class ThemeAdmin(JournalAdmin):
    search_fields = ('title', 'subject_pk__title')
    list_filter = (('subject_pk', RelatedFilter), ('class_number', JournalChoices))
    ordering = ('class_number', 'number')

# Merge "6А (м)" style classes into their base class ("6А").
# Students, lessons, final grades and subject links move to the base class;
# the duplicate class record is then removed. Student records themselves are
# kept separate: each keeps its own subjects, so per-subject rosters in the
# merged class stay as they were.

import re

from django.db import migrations


def merge_math_groups(apps, schema_editor):
    Class = apps.get_model('data', 'Class')
    Student = apps.get_model('data', 'Student')
    Lesson = apps.get_model('data', 'Lesson')
    FinalGrade = apps.get_model('data', 'FinalGrade')
    Subject = apps.get_model('data', 'Subject')

    for duplicate in list(Class.objects.using(schema_editor.connection.alias).all()):
        match = re.fullmatch(r'(.+?)\s*\(м\)', duplicate.title.strip())
        if not match:
            continue
        base = (
            Class.objects.using(schema_editor.connection.alias)
            .filter(title=match.group(1).strip())
            .first()
        )
        if not base or base.pk == duplicate.pk:
            continue
        for subject in Subject.objects.using(schema_editor.connection.alias).filter(classes_pk=duplicate):
            subject.classes_pk.add(base)
        Student.objects.using(schema_editor.connection.alias).filter(class_pk=duplicate).update(class_pk=base)
        Lesson.objects.using(schema_editor.connection.alias).filter(class_pk=duplicate).update(class_pk=base)
        FinalGrade.objects.using(schema_editor.connection.alias).filter(class_pk=duplicate).update(class_pk=base)
        duplicate.delete(using=schema_editor.connection.alias)


class Migration(migrations.Migration):

    dependencies = [
        ('data', '0011_periods_and_work_weights'),
    ]

    operations = [
        migrations.RunPython(merge_math_groups, migrations.RunPython.noop),
    ]

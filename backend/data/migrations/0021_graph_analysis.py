from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('data', '0020_homework_files')]
    operations = [
        migrations.AddField(model_name='graph', name='in_analysis',
                            field=models.BooleanField(default=False, editable=False)),
        migrations.AddField(model_name='graph', name='problem_topics',
                            field=models.JSONField(default=list, editable=False)),
    ]
